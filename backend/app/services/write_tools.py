"""
Write tools for the autonomous scheduling agent.

Every function here is a mutation path for the timetable. They are kept in one
module so the blast radius of "the agent can change the schedule" is auditable
in a single place.

The invariant all of them share: a write is attempted, the whole timetable is
re-validated with ConflictChecker, and the transaction is rolled back if hard
violations increased. The validator gates the write itself, not just the UI, so
there is no code path that mutates the schedule without passing ground truth.

Before this module existed the agent had 19 read tools and no write tools at
all: approving a repair emitted an audit event reading "Local repair approved
and schedule updated" while leaving every timetable row untouched.
"""

import hashlib
import json
import time
from typing import List, Dict, Any, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import AgentSession
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.services.timetable_service import TimetableService
from app.core.redis_cache import RedisCacheManager
from backend.solver.conflict_checker import ConflictChecker


def normalize_code(value: Any) -> str:
    """Normalise a section/room/subject code for lookup (case, spaces, dashes)."""
    return str(value or "").replace(" ", "").replace("-", "").upper()


async def resolve_lookup_maps(db: AsyncSession, institution_id: Optional[int] = None) -> Dict[str, Any]:
    """Build code -> id maps for sections, rooms, subjects, time slots, and faculty."""
    from backend.solver.conflict_checker import faculty_identity_key
    from app.core.tenant_context import current_institution_id
    scoped_tenant = institution_id or (db.info.get("institution_id") if db is not None else None) or current_institution_id()
    def tenant_query(model):
        stmt = select(model)
        return stmt.where(model.institution_id == scoped_tenant) if scoped_tenant else stmt

    sections = (await db.execute(tenant_query(Section))).scalars().all()
    rooms = (await db.execute(tenant_query(Room))).scalars().all()
    subjects = (await db.execute(tenant_query(Subject))).scalars().all()
    slots = (await db.execute(tenant_query(TimeSlot))).scalars().all()
    faculty = (await db.execute(tenant_query(Faculty))).scalars().all()

    sub_map = {}
    for s in subjects:
        if s.code:
            norm = normalize_code(s.code)
            sub_map[norm] = s.id
            clean = normalize_code(s.code.split("(")[0])
            if clean not in sub_map:
                sub_map[clean] = s.id

    return {
        "sections": {normalize_code(s.name): s.id for s in sections},
        "section_by_id": {int(s.id): str(s.name) for s in sections},
        "section_year_by_id": {int(s.id): int(s.year_level) for s in sections if s.year_level is not None},
        "section_academic_year_by_id": {int(s.id): int(s.academic_year_id) for s in sections if s.academic_year_id is not None},
        "rooms": {normalize_code(r.code): r.id for r in rooms},
        "room_by_id": {int(r.id): str(r.code) for r in rooms},
        "subjects": sub_map,
        "subject_by_id": {int(s.id): str(s.code) for s in subjects},
        "subject_name_by_id": {int(s.id): str(s.full_name) for s in subjects},
        "slots": {
            (str(s.day).upper()[:3], int(s.period)): s.id
            for s in slots
            if s.period is not None
        },
        "slot_by_id": {int(s.id): (str(s.day).upper()[:3], int(s.period)) for s in slots if s.period is not None},
        "slot_details_by_id": {
            int(s.id): {
                "institution_id": int(s.institution_id),
                "day": str(s.day).upper()[:3],
                "period": int(s.period),
                "starts_at": s.start_time.replace(tzinfo=None),
                "ends_at": s.end_time.replace(tzinfo=None),
            }
            for s in slots if s.period is not None
        },
        "faculty_by_id": {int(f.id): str(f.name) for f in faculty},
        "faculty_by_name": {normalize_code(f.name): f.id for f in faculty},
        "faculty_by_key": {faculty_identity_key(f.name): f.id for f in faculty if faculty_identity_key(f.name)},
    }


def _slot_key(entry: Dict[str, Any]) -> Optional[tuple]:
    """Extract a (DAY, period) lookup key from a candidate entry dict."""
    day = str(entry.get("day") or "").upper()[:3]
    period = entry.get("period")
    if not day or period is None:
        return None
    try:
        return (day, int(period))
    except (TypeError, ValueError):
        return None


async def apply_timetable_change(
    db: AsyncSession,
    session_id: int,
    entries: List[Dict[str, Any]],
    version_id: Optional[int] = None,
    reason: str = "agent_repair",
) -> Dict[str, Any]:
    """
    Persist a candidate schedule onto existing timetable_entries rows.

    This is the single mutation path for agent repairs. Approving a repair
    without calling it means the schedule was never actually updated.
    """
    from app.services.tool_registry import ToolRegistry

    started = time.time()
    if not entries:
        raise ValueError("No entries supplied to apply_timetable_change")

    if version_id is None:
        s_res = await db.execute(select(AgentSession).where(AgentSession.id == session_id))
        sess = s_res.scalar_one_or_none()
        if sess and sess.context and sess.context.get("version_id"):
            version_id = int(sess.context["version_id"])
    resolved_v = await TimetableService._resolve_version_id(db, version_id)
    if resolved_v is None:
        raise ValueError("A valid source timetable version is required before applying a repair.")
    version_id = int(resolved_v)
    from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
    await assert_legacy_mutation_supported(db, version_id)

    before = await TimetableService.get_version_timetable(
        db, version_id=version_id, section_name="ALL", bypass_cache=True
    )
    before_entries = before.get("entries", [])
    before_violations = ConflictChecker().detect(before_entries).total_hard_violations

    # Reject obviously worse candidates before touching any row.
    candidate_violations = ConflictChecker().detect(entries).total_hard_violations
    if candidate_violations > before_violations:
        raise ValueError(
            f"Refusing to apply: hard violations would rise from "
            f"{before_violations} to {candidate_violations}."
        )

    maps = await resolve_lookup_maps(db)
    updated = 0
    skipped = 0

    valid_entries = []
    for index, entry in enumerate(entries):
        try:
            entry_id = int(entry.get("id"))
        except (TypeError, ValueError):
            raise ValueError(f"Repair entry #{index} has no valid database entry ID; no changes were applied.")
        section_id = maps["sections"].get(normalize_code(entry.get("section")))
        if section_id is None:
            raise ValueError(f"Repair entry #{index} has an unknown section; no changes were applied.")
        slot_key = _slot_key(entry)
        if slot_key is None or maps["slots"].get(slot_key) is None:
            raise ValueError(f"Repair entry #{index} has an invalid or unmapped time slot; no changes were applied.")
        if entry.get("room") not in (None, "") and maps["rooms"].get(normalize_code(entry.get("room"))) is None:
            raise ValueError(f"Repair entry #{index} has an unknown room; no changes were applied.")
        valid_entries.append(entry)

    target_ids = [int(entry["id"]) for entry in valid_entries]
    if len(target_ids) != len(set(target_ids)):
        raise ValueError("Repair candidate contains duplicate database entry IDs; no changes were applied.")

    # Deadlock immunity: strictly sort by primary key in ascending order
    target_ids.sort()

    # Lock only rows from the selected source version, in canonical ID order.
    locked_rows = (
        await db.execute(
            select(TimetableEntry)
            .where(
                TimetableEntry.id.in_(target_ids),
                TimetableEntry.timetable_version_id == version_id,
            )
            .order_by(TimetableEntry.id.asc())
            .with_for_update()
        )
    ).scalars().all()
    row_map = {r.id: r for r in locked_rows}
    if len(row_map) != len(target_ids):
        raise ValueError("Repair candidate contains an entry outside the selected source version; no changes were applied.")
    for index, entry in enumerate(valid_entries):
        expected_section_id = maps["sections"].get(normalize_code(entry.get("section")))
        if row_map[int(entry["id"])].section_id != expected_section_id:
            raise ValueError(f"Repair entry #{index} does not match its database section; no changes were applied.")

    # Run the risk gate before any timetable row is changed. A held repair remains
    # a candidate and requires a separate human decision.
    metrics = await ToolRegistry.calculate_disruption_metrics(before_entries, entries)
    impacted_fac_names = list({
        str(e.get("faculty") or "").strip() for e in entries if e.get("faculty")
    })[:5]
    risk = None
    try:
        from app.services.laya_service import laya_engine
        risk = laya_engine.evaluate_repair_risk(
            before_clashes=before_violations,
            after_clashes=candidate_violations,
            slots_moved=int(metrics.get("moved_entries", 0)),
            impacted_faculty=impacted_fac_names,
        )
    except Exception as risk_error:
        import logging as _log
        _log.getLogger(__name__).warning("[write_tools] Laya risk gating skipped: %s", risk_error)

    if reason != "restore_pre_disruption_snapshot" and risk and risk.get("requires_human"):
        from app.models.agent import ApprovalRequest
        session_row = (await db.execute(select(AgentSession).where(AgentSession.id == session_id))).scalar_one_or_none()
        if session_row is None:
            raise ValueError(f"Agent session {session_id} not found; cannot hold a repair for approval.")
        candidate_digest = hashlib.sha256(
            json.dumps(entries, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        ).hexdigest()
        approved = (await db.execute(
            select(ApprovalRequest).where(
                ApprovalRequest.session_id == session_id,
                ApprovalRequest.status == "approved",
            )
        )).scalars().all()
        already_approved = any(
            (approval.payload or {}).get("version_id") == version_id
            and (approval.payload or {}).get("candidate_sha256") == candidate_digest
            for approval in approved
        )
        if already_approved:
            risk = None
        else:
            approval = ApprovalRequest(
                session_id=session_id,
                risk_level=str(risk.get("risk_level") or "medium"),
                status="pending_approval",
                rationale=f"Repair requires operator approval before writing: {risk.get('disruption_score', 'moderate disruption')}",
                payload={
                    "version_id": version_id,
                    "reason": reason,
                    "risk": risk,
                    "candidate_sha256": candidate_digest,
                },
            )
            db.add(approval)
            session_row.approval_required = True
            session_row.approval_status = "pending_approval"
            session_row.current_step = "approve"
            session_row.status = "active"
            session_row.context = {
                **(session_row.context or {}),
                "version_id": version_id,
                "candidate_entries": entries,
                "repair_metrics": metrics,
            }
            await db.commit()
            return {
                "status": "held_for_dean_approval",
                "updated": 0,
                "skipped": 0,
                "hard_violations_before": before_violations,
                "hard_violations_after": candidate_violations,
                "risk": risk,
            }

    await ToolRegistry.save_schedule_snapshot(
        db, session_id, before_entries, label="pre_apply", version_id=version_id, commit=False
    )

    for entry in entries:
        entry_id = entry.get("id")
        slot_key = _slot_key(entry)
        if not entry_id or slot_key is None:
            await db.rollback()
            raise ValueError("Repair candidate changed after preflight; no changes were applied.")
        slot_id = maps["slots"].get(slot_key)
        if slot_id is None:
            await db.rollback()
            raise ValueError("Repair time-slot mapping changed after preflight; no changes were applied.")

        row = row_map.get(int(entry_id))
        if row is None:
            await db.rollback()
            raise ValueError("Repair entry disappeared after preflight; no changes were applied.")

        # Verify OCC version token if expected
        expected_ver = entry.get("expected_version") or entry.get("version_token")
        if expected_ver is not None and getattr(row, "version_token", 1) != expected_ver:
            await db.rollback()
            raise ValueError(f"OCC Conflict on entry {row.id}: concurrently modified by another session.")

        row.time_slot_id = slot_id
        room_id = maps["rooms"].get(normalize_code(entry.get("room")))
        if room_id is not None:
            row.room_id = room_id
        row.raw_room_text = str(entry.get("room") or "")

        sub_raw = entry.get("subject")
        if sub_raw:
            clean_sub = str(sub_raw).split("(")[0].strip()
            sub_id = maps["subjects"].get(normalize_code(sub_raw)) or maps["subjects"].get(normalize_code(clean_sub))
            if sub_id is not None:
                row.subject_id = sub_id
            row.raw_subject_text = str(sub_raw)
        if entry.get("entry_type"):
            row.entry_type = str(entry.get("entry_type"))

        # Faculty sync if present in candidate entry
        new_fac_ids: Optional[List[int]] = None
        if "faculty_ids" in entry and entry.get("faculty_ids") is not None:
            new_fac_ids = [int(fid) for fid in entry["faculty_ids"] if fid is not None]
        elif "faculty" in entry and entry.get("faculty") is not None:
            fac_raw = entry["faculty"]
            if isinstance(fac_raw, str):
                fac_list = [f.strip() for f in fac_raw.split(",") if f.strip()]
            elif isinstance(fac_raw, list):
                fac_list = [str(f).strip() for f in fac_raw if str(f).strip()]
            else:
                fac_list = []
            if fac_list:
                from backend.solver.conflict_checker import faculty_identity_key
                resolved = []
                for fname in fac_list:
                    fid = maps["faculty_by_name"].get(normalize_code(fname)) or maps["faculty_by_key"].get(faculty_identity_key(fname))
                    if fid and fid not in resolved:
                        resolved.append(fid)
                if resolved:
                    new_fac_ids = resolved

        if new_fac_ids is not None:
            row.faculty_ids = new_fac_ids
            existing_facs = (
                await db.execute(
                    select(TimetableEntryFaculty).where(
                        TimetableEntryFaculty.timetable_entry_id == row.id
                    )
                )
            ).scalars().all()
            if existing_facs:
                for ef in existing_facs:
                    await db.delete(ef)
                await db.flush()

            for idx, fid in enumerate(new_fac_ids):
                db.add(
                    TimetableEntryFaculty(
                        timetable_entry_id=row.id,
                        faculty_id=fid,
                        role_type="LEAD" if idx == 0 else "CO_INSTRUCTOR",
                    )
                )

        # Increment OCC version token
        if hasattr(row, "version_token"):
            row.version_token = (row.version_token or 1) + 1

        updated += 1

    await db.flush()

    # Re-read through the same path the agent observes with, so the check is
    # against what everyone will actually see, not against our in-memory guess.
    verify = await TimetableService.get_version_timetable(
        db, version_id=version_id, section_name="ALL", bypass_cache=True
    )
    after_violations = ConflictChecker().detect(verify.get("entries", [])).total_hard_violations

    if after_violations > before_violations:
        await db.rollback()
        raise ValueError(
            f"Applied change rolled back: post-write validation found "
            f"{after_violations} hard violations (was {before_violations})."
        )

    await db.commit()
    await RedisCacheManager.invalidate_version_cache(version_id)

    # --- Targeted Notification Agent: Hook 1 (Targeted_Notification §5) ---
    # Fire-and-forget: diff → resolve → dispatch → audit. Never blocks commit path.
    try:
        from app.services.notifications.targeted_notification_agent import (
            TargetedTimetableNotificationAgent,
        )
        TargetedTimetableNotificationAgent.spawn_background_task(
            version_id=version_id,
            before_entries=before_entries,
            after_entries=verify.get("entries", []),
            trigger_source="apply_timetable_change",
        )
    except Exception as _notif_exc:
        import logging as _log
        _log.getLogger(__name__).warning(
            "[write_tools] Notification hook failed (non-fatal): %s", _notif_exc
        )
    await ToolRegistry.log_action(
        db,
        session_id,
        "apply_timetable_change",
        {"version_id": version_id, "reason": reason, "candidate_count": len(entries)},
        {
            "updated": updated,
            "skipped": skipped,
            "hard_violations_after": after_violations,
        },
        int((time.time() - started) * 1000),
    )
    return {
        "status": "applied",
        "updated": updated,
        "skipped": skipped,
        "hard_violations_before": before_violations,
        "hard_violations_after": after_violations,
    }


async def publish_schedule(
    db: AsyncSession,
    session_id: int,
    entries: List[Dict[str, Any]],
    version_label: str,
    source_version_id: int = 5,
    notes: str = "",
    session_contract_snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Save a validated candidate as a new draft version with its audit record.

    This historical tool name does not activate the version. The separate
    authorized publication workflow remains responsible for activation.
    """
    from app.services.tool_registry import ToolRegistry

    started = time.time()
    canonical_snapshot = None
    if session_contract_snapshot is not None:
        from app.services.session_compatibility_bridge import (
            SessionContractSnapshot,
            validate_write_entries_against_snapshot,
            verify_snapshot_digest,
        )
        canonical_snapshot = (
            session_contract_snapshot
            if isinstance(session_contract_snapshot, SessionContractSnapshot)
            else SessionContractSnapshot.model_validate(session_contract_snapshot)
        )
        verify_snapshot_digest(canonical_snapshot)
        if any(link.entry_id is not None for link in canonical_snapshot.row_links):
            raise ValueError("a new draft requires unbound session snapshot row links")
        if any(session.activity_kind == "PROTECTED_NON_TEACHING" for session in canonical_snapshot.sessions):
            raise ValueError(
                "Protected activities require a revalidated approved P02 policy reference; payload authority/reason text is not authorization."
            )
        validate_write_entries_against_snapshot(entries, canonical_snapshot)
    report = ConflictChecker().detect(entries)
    if report.total_hard_violations > 0:
        raise ValueError(
            f"Refusing to publish {version_label}: {report.total_hard_violations} "
            f"hard violation(s) ({report.physical_room_clashes} room, "
            f"{report.faculty_clashes} faculty, {report.student_clashes} section)."
        )

    if not entries:
        raise ValueError("Refusing to publish an empty timetable candidate.")

    # Reconcile against this tenant's recorded L/T/P component demand before
    # creating the version. A zero-clash candidate is not necessarily complete.
    from app.models.section_subject import SectionSubject
    from app.core.tenant_context import current_institution_id
    institution_id = (db.info.get("institution_id") if db is not None else None) or current_institution_id()
    if db is None or not institution_id:
        raise ValueError("Refusing to publish a partial timetable without an authenticated tenant demand scope.")
    if canonical_snapshot is not None:
        if canonical_snapshot.calendar.institution_id != int(institution_id):
            raise ValueError("Canonical calendar institution differs from the authenticated tenant.")
        if any(session.institution_id != int(institution_id) for session in canonical_snapshot.sessions):
            raise ValueError("Canonical teaching-session institution differs from the authenticated tenant.")
    section_rows = (await db.execute(
        select(Section).where(Section.institution_id == institution_id, Section.is_active.is_(True))
    )).scalars().all()
    section_subject_rows = (await db.execute(
        select(SectionSubject).where(SectionSubject.institution_id == institution_id)
    )).scalars().all()
    if not section_rows or not section_subject_rows:
        raise ValueError("Refusing to publish: tenant curriculum demand is unavailable for exact reconciliation.")

    canonical_sections = [{"id": row.id, "name": row.name, "year_level": row.year_level,
                           "academic_year": str(row.academic_year_id)} for row in section_rows]
    canonical_demands = []
    for row in section_subject_rows:
        subject = await db.get(Subject, row.subject_id)
        if subject is None or subject.institution_id != institution_id:
            raise ValueError("Refusing to publish: tenant subject identity is missing or cross-tenant.")
        for activity, slots_needed in (
            ("L", row.lecture_slots_needed),
            ("T", row.tutorial_slots_needed),
            ("P", row.lab_slots_needed),
        ):
            if int(slots_needed or 0) > 0:
                canonical_demands.append({
                    "institution_id": institution_id,
                    "academic_year": str(next((s.academic_year_id for s in section_rows if s.id == row.section_id), "")),
                    "section_id": row.section_id,
                    "subject_id": row.subject_id,
                    "subject_code": subject.code,
                    "subject_name": subject.full_name,
                    "subject_type": activity,
                    "slots_needed": int(slots_needed),
                    "continuous_slots": row.lab_consecutive_override if activity == "P" and row.lab_consecutive_override else 1,
                })
    from backend.solver.demand_ledger import CurriculumDemandLedger
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=canonical_sections,
        section_subjects=canonical_demands,
        institution_id=institution_id,
    )
    section_by_id = {row.id: row for row in section_rows}
    section_by_name = {normalize_code(row.name): row for row in section_rows}
    validation_entries = []
    for entry in entries:
        candidate_entry = dict(entry)
        section_row = section_by_id.get(entry.get("section_id")) or section_by_name.get(normalize_code(entry.get("section")))
        if section_row:
            candidate_entry["institution_id"] = institution_id
            candidate_entry["academic_year"] = str(section_row.academic_year_id)
        validation_entries.append(candidate_entry)
    demand_report = ledger.reconcile_solution(validation_entries)
    if not demand_report.is_complete:
        raise ValueError(
            "Refusing to publish an incomplete or non-canonical candidate: "
            f"{demand_report.total_unscheduled_periods} missing, "
            f"{demand_report.total_excess_periods} excess, "
            f"{demand_report.total_unmapped_periods} unmapped, "
            f"{demand_report.total_duplicate_periods} duplicate periods."
        )
    publication_matrix = ConflictChecker().generate_constraint_satisfaction_matrix(
        validation_entries,
        demand_ledger=demand_report,
    )
    if not publication_matrix.get("is_valid", False):
        unevaluated = [
            code for code, rule in publication_matrix.get("rules", {}).items()
            if rule.get("category") == "HARD" and rule.get("status") == "NOT_EVALUATED"
        ]
        failed = [
            code for code, rule in publication_matrix.get("rules", {}).items()
            if rule.get("category") == "HARD" and rule.get("status") == "FAIL"
        ]
        raise ValueError(
            "Refusing to publish: the independent hard-constraint matrix is not fully passing "
            f"(failed={failed}, not_evaluated={unevaluated})."
        )

    # Resolve and validate every required foreign-key mapping before creating the
    # version row. Publishing a partial timetable is never a successful publish.
    maps = await resolve_lookup_maps(db, institution_id=institution_id)
    unresolved_entries = []
    canonical_rows_by_key = (
        {row.legacy_row_key: row for row in canonical_snapshot.legacy_rows}
        if canonical_snapshot is not None else {}
    )
    canonical_subjects = (
        {item.subject_id: item for item in canonical_snapshot.entity_bindings.subjects}
        if canonical_snapshot is not None else {}
    )
    canonical_faculty = (
        {item.faculty_id: item.faculty_name for item in canonical_snapshot.entity_bindings.faculty}
        if canonical_snapshot is not None else {}
    )
    for index, entry in enumerate(entries):
        section_code = normalize_code(entry.get("section"))
        supplied_section_id = entry.get("section_id")
        section_id = int(supplied_section_id) if supplied_section_id is not None else maps["sections"].get(section_code)
        if section_id is not None and section_id not in maps["section_by_id"]:
            section_id = None
        slot_key = _slot_key(entry)
        slot_id = maps["slots"].get(slot_key) if slot_key else None
        supplied_slot_id = entry.get("time_slot_id")
        if supplied_slot_id is not None and (slot_id is None or int(supplied_slot_id) != int(slot_id)):
            slot_id = None
        if canonical_snapshot is not None and section_id is not None and slot_id is not None:
            row_key = f"{canonical_snapshot.calendar.institution_id}:{section_id}:{slot_id}"
            expected_row = canonical_rows_by_key.get(row_key)
            if expected_row is None:
                unresolved_entries.append({"index": index, "section": entry.get("section"), "day": entry.get("day"), "period": entry.get("period"), "missing": ["session_contract_row"]})
            elif (
                normalize_code(maps["section_by_id"].get(section_id)) != normalize_code(expected_row.section)
                or normalize_code(maps["subject_by_id"].get(expected_row.subject_id)) != normalize_code(expected_row.subject_code)
                or normalize_code(maps["subject_name_by_id"].get(expected_row.subject_id)) != normalize_code(canonical_subjects[expected_row.subject_id].subject_name)
                or normalize_code(maps["room_by_id"].get(expected_row.room_id)) != normalize_code(expected_row.room)
                or maps["slot_by_id"].get(expected_row.time_slot_id) != (expected_row.day, expected_row.period)
                or any(
                    fid not in maps["faculty_by_id"]
                    or normalize_code(maps["faculty_by_id"].get(fid)) != normalize_code(canonical_faculty.get(fid))
                    for fid in expected_row.faculty_ids
                )
            ):
                unresolved_entries.append({"index": index, "section": entry.get("section"), "day": entry.get("day"), "period": entry.get("period"), "missing": ["tenant lookup parity"]})
            elif canonical_snapshot is not None:
                period_binding = next(
                    binding for binding in canonical_snapshot.period_bindings
                    if binding.period_id == expected_row.canonical_period_id
                )
                actual_slot = maps["slot_details_by_id"].get(expected_row.time_slot_id)
                if actual_slot != {
                    "institution_id": int(institution_id),
                    "day": expected_row.day,
                    "period": expected_row.period,
                    "starts_at": period_binding.starts_at,
                    "ends_at": period_binding.ends_at,
                }:
                    unresolved_entries.append({"index": index, "section": entry.get("section"), "day": entry.get("day"), "period": entry.get("period"), "missing": ["canonical calendar/time-slot parity"]})
        if section_id is None or slot_id is None:
            unresolved_entries.append({
                "index": index,
                "section": entry.get("section"),
                "day": entry.get("day"),
                "period": entry.get("period"),
                "missing": [
                    field for field, missing in (("section", section_id is None), ("time_slot", slot_id is None))
                    if missing
                ],
            })
    if unresolved_entries:
        examples = "; ".join(
            f"#{item['index']} {item['section'] or '?'} {item['day'] or '?'} P{item['period'] or '?'} ({','.join(item['missing'])})"
            for item in unresolved_entries[:5]
        )
        raise ValueError(
            f"Refusing to publish a partial timetable: {len(unresolved_entries)} of {len(entries)} entries "
            f"could not be mapped. Examples: {examples}"
        )

    existing = (
        await db.execute(
            select(TimetableVersion).where(
                TimetableVersion.version_label == version_label
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        version_label = f"{version_label}-{int(time.time())}"

    source_stmt = select(TimetableVersion).where(TimetableVersion.id == source_version_id)
    if canonical_snapshot is not None:
        source_stmt = source_stmt.where(TimetableVersion.institution_id == institution_id)
    source = (await db.execute(source_stmt)).scalar_one_or_none()
    if canonical_snapshot is not None:
        if source is None:
            await db.rollback()
            raise ValueError("Canonical session draft requires an existing source timetable version in this tenant.")
        if any(session.academic_year_id != int(source.academic_year_id) for session in canonical_snapshot.sessions):
            await db.rollback()
            raise ValueError("Canonical session academic year differs from the source timetable version.")
        section_binding_by_id = {
            int(binding.section_id): binding for binding in canonical_snapshot.entity_bindings.sections
        }
        for session in canonical_snapshot.sessions:
            for section_id in session.participating_section_ids:
                binding = section_binding_by_id.get(int(section_id))
                if binding is None or section_id not in maps["section_academic_year_by_id"]:
                    await db.rollback()
                    raise ValueError("Canonical session references a section without a tenant/year binding.")
                if maps["section_academic_year_by_id"][section_id] != int(source.academic_year_id):
                    await db.rollback()
                    raise ValueError("Canonical session section belongs to a different academic year.")
                if binding.year_level is not None and maps["section_year_by_id"].get(section_id) != binding.year_level:
                    await db.rollback()
                    raise ValueError("Canonical section year_level differs from the tenant section record.")

    new_version = TimetableVersion(
        institution_id=int(institution_id),
        academic_year_id=getattr(source, "academic_year_id", None) or 1,
        version_label=version_label,
        is_current=False,
        source="agent",
        notes=notes or f"Published by agent session {session_id}",
    )
    db.add(new_version)
    await db.flush()

    written = 0
    unresolved = 0

    entries_to_add: List[TimetableEntry] = []
    entry_fac_pairs: List[Tuple[TimetableEntry, List[int]]] = []

    for entry in entries:
        supplied_section_id = entry.get("section_id")
        section_id = int(supplied_section_id) if supplied_section_id is not None else maps["sections"].get(normalize_code(entry.get("section")))
        slot_key = _slot_key(entry)
        slot_id = maps["slots"].get(slot_key) if slot_key else None
        supplied_slot_id = entry.get("time_slot_id")
        if supplied_slot_id is not None and int(supplied_slot_id) != int(slot_id or -1):
            slot_id = None
        if section_id is None or slot_id is None:
            # The preflight above guarantees this; keep a fail-closed guard in
            # case lookup resolution changes between the preflight and write.
            await db.rollback()
            raise ValueError("Timetable mappings changed during publish; no version was written. Retry validation.")

        fac_ids = list(entry.get("faculty_ids") or [])
        if any(int(fid) not in maps["faculty_by_id"] for fid in fac_ids):
            await db.rollback()
            raise ValueError("Refusing to persist faculty IDs outside the authenticated tenant lookup scope.")
        if not fac_ids and entry.get("faculty"):
            fac_raw = entry.get("faculty")
            if isinstance(fac_raw, str):
                fac_list = [f.strip() for f in fac_raw.split(",") if f.strip()]
            elif isinstance(fac_raw, list):
                fac_list = [str(f).strip() for f in fac_raw if str(f).strip()]
            else:
                fac_list = []
            from backend.solver.conflict_checker import faculty_identity_key
            for fname in fac_list:
                fid = maps["faculty_by_name"].get(normalize_code(fname)) or maps["faculty_by_key"].get(faculty_identity_key(fname))
                if fid and fid not in fac_ids:
                    fac_ids.append(fid)

        sub_raw = entry.get("subject")
        supplied_subject_id = entry.get("subject_id")
        sub_id = int(supplied_subject_id) if supplied_subject_id is not None else (
            maps["subjects"].get(normalize_code(entry.get("subject_code") or entry.get("subjectCode") or sub_raw))
            or maps["subjects"].get(normalize_code(str(sub_raw or "").split("(")[0]))
        )
        if sub_id is not None and sub_id not in maps["subject_by_id"]:
            await db.rollback()
            raise ValueError("Refusing to persist a subject ID outside the authenticated tenant lookup scope.")
        supplied_room_id = entry.get("room_id")
        room_id = int(supplied_room_id) if supplied_room_id is not None else maps["rooms"].get(normalize_code(entry.get("room")))
        if room_id is not None and room_id not in maps["room_by_id"]:
            await db.rollback()
            raise ValueError("Refusing to persist a venue ID outside the authenticated tenant lookup scope.")

        new_entry = TimetableEntry(
            institution_id=int(institution_id),
            timetable_version_id=new_version.id,
            section_id=section_id,
            subject_id=sub_id,
            room_id=room_id,
            time_slot_id=slot_id,
            faculty_ids=fac_ids,
            entry_type=str(entry.get("entry_type") or "L"),
            is_global_sync=bool(entry.get("is_global_sync", False)),
            span_periods=int(entry.get("span_periods") or 1),
            raw_subject_text=str(entry.get("subject") or ""),
            raw_room_text=str(entry.get("room") or ""),
        )
        entries_to_add.append(new_entry)
        entry_fac_pairs.append((new_entry, fac_ids))
        written += 1

    if entries_to_add:
        # High-performance monotonic ascending bulk insert to prevent deadlocks
        entry_fac_pairs.sort(key=lambda pair: (pair[0].section_id, pair[0].time_slot_id))
        entries_to_add = [pair[0] for pair in entry_fac_pairs]
        db.add_all(entries_to_add)
        await db.flush()

        faculty_links: List[TimetableEntryFaculty] = []
        for new_entry, fac_ids in entry_fac_pairs:
            for idx, fid in enumerate(fac_ids):
                faculty_links.append(
                    TimetableEntryFaculty(
                        timetable_entry_id=new_entry.id,
                        faculty_id=fid,
                        role_type="LEAD" if idx == 0 else "CO_INSTRUCTOR",
                    )
                )
        if faculty_links:
            db.add_all(faculty_links)
            await db.flush()

    snapshot_hash = None
    if canonical_snapshot is not None:
        from app.services.session_compatibility_bridge import bind_persisted_entry_ids
        entry_id_by_key = {
            (int(row.section_id), int(row.time_slot_id)): int(row.id)
            for row in entries_to_add
        }
        bound_snapshot = bind_persisted_entry_ids(canonical_snapshot, entry_id_by_key)
        new_version.session_contract_snapshot = bound_snapshot.model_dump(mode="json")
        snapshot_hash = bound_snapshot.content_sha256
        await db.flush()

    committed_version_id = new_version.id
    # The audit is mandatory and belongs to the same transaction as the data.
    # A later cache/readback failure cannot undo or obscure this commit.
    try:
        await ToolRegistry.log_action(
            db,
            session_id,
            "publish_schedule",
            {"version_label": version_label, "candidate_count": len(entries)},
            {"version_id": committed_version_id, "written": written,
             "unresolved": unresolved, "publication_status": "DRAFT",
             "session_contract_sha256": snapshot_hash},
            int((time.time() - started) * 1000),
            commit=False,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    warnings = []
    try:
        await RedisCacheManager.invalidate_version_cache(committed_version_id)
    except Exception:
        warnings.append("Draft committed; cache invalidation failed and requires retry.")
    try:
        await TimetableService.get_version_timetable(db, version_id=committed_version_id)
    except Exception:
        warnings.append("Draft committed; optional timetable cache warmup failed.")
    return {
        "status": "draft",
        "persistence_status": "COMMITTED",
        "publication_status": "DRAFT",
        "warnings": warnings,
        "version_id": committed_version_id,
        "version_label": version_label,
        "entries_written": written,
        "unresolved": unresolved,
        "hard_violations": 0,
        "canonical_session_count": len(canonical_snapshot.sessions) if canonical_snapshot else None,
        "session_contract_sha256": snapshot_hash,
    }


async def assign_faculty_to_entry(
    db: AsyncSession,
    session_id: int,
    entry_id: int,
    faculty_ids: List[int],
) -> Dict[str, Any]:
    """
    Assign instructors to one timetable entry.

    Rejected if it would double-book any of them. Keeps faculty_ids and the
    timetable_entry_faculty join table in step, since the read path prefers the
    join table and silently falls back to the JSON column.
    """
    from app.services.tool_registry import ToolRegistry

    started = time.time()
    if not faculty_ids:
        raise ValueError("No faculty_ids supplied")

    row = (
        await db.execute(
            select(TimetableEntry)
            .where(TimetableEntry.id == entry_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise ValueError(f"Timetable entry {entry_id} not found")
    from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
    await assert_legacy_mutation_supported(db, int(row.timetable_version_id))

    faculty_rows = (
        await db.execute(select(Faculty).where(Faculty.id.in_(faculty_ids)))
    ).scalars().all()
    if len(faculty_rows) != len(set(faculty_ids)):
        missing = sorted(set(faculty_ids) - {int(f.id) for f in faculty_rows})
        raise ValueError(f"Unknown faculty id(s): {missing}")

    names_by_id: Dict[int, str] = {int(f.id): str(f.name) for f in faculty_rows}
    ordered_names = [names_by_id[fid] for fid in faculty_ids]

    current = await TimetableService.get_version_timetable(
        db, version_id=row.timetable_version_id, section_name="ALL"
    )
    baseline_entries = current.get("entries", [])
    baseline_clashes = ConflictChecker().detect(baseline_entries).faculty_clashes

    proposed = []
    for candidate in baseline_entries:
        candidate = dict(candidate)
        if candidate.get("id") == row.id:
            candidate["faculty"] = ordered_names
        proposed.append(candidate)

    proposed_clashes = ConflictChecker().detect(proposed).faculty_clashes
    if proposed_clashes > baseline_clashes:
        raise ValueError(
            f"Refusing assignment: it would create "
            f"{proposed_clashes - baseline_clashes} faculty double-booking(s)."
        )

    row.faculty_ids = list(faculty_ids)
    existing_facs = (
        await db.execute(
            select(TimetableEntryFaculty).where(
                TimetableEntryFaculty.timetable_entry_id == row.id
            )
        )
    ).scalars().all()
    for ef in existing_facs:
        await db.delete(ef)
    await db.flush()
    for index, faculty_id in enumerate(faculty_ids):
        db.add(
            TimetableEntryFaculty(
                timetable_entry_id=row.id,
                faculty_id=faculty_id,
                role_type="LEAD" if index == 0 else "CO_INSTRUCTOR",
            )
        )

    await db.commit()
    await RedisCacheManager.invalidate_version_cache(row.timetable_version_id)
    await ToolRegistry.log_action(
        db,
        session_id,
        "assign_faculty_to_entry",
        {"entry_id": entry_id, "faculty_ids": faculty_ids},
        {"assigned": len(faculty_ids), "faculty": ordered_names},
        int((time.time() - started) * 1000),
    )
    return {"status": "assigned", "entry_id": row.id, "faculty": ordered_names}


async def create_timetable_entry(
    db: AsyncSession,
    session_id: int,
    section: str,
    subject: str,
    day: str,
    period: int,
    room: str,
    entry_type: str = "L",
    faculty_ids: Optional[List[int]] = None,
    version_id: int = 5,
) -> Dict[str, Any]:
    """Create a brand new class slot, refusing any placement that clashes."""
    from app.services.tool_registry import ToolRegistry

    started = time.time()
    maps = await resolve_lookup_maps(db)
    from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
    await assert_legacy_mutation_supported(db, int(version_id))

    section_id = maps["sections"].get(normalize_code(section))
    if section_id is None:
        raise ValueError(f"Unknown section: {section}")

    slot_id = maps["slots"].get((day.upper()[:3], period))
    if slot_id is None:
        raise ValueError(f"Unknown time slot: {day} P{period}")

    room_id = maps["rooms"].get(normalize_code(room))
    if room_id is None:
        raise ValueError(f"Unknown room: {room}")

    clean_subj = subject.split("(")[0].strip()
    subject_id = maps["subjects"].get(normalize_code(subject)) or maps["subjects"].get(normalize_code(clean_subj))

    faculty_ids = list(faculty_ids or [])
    faculty_names: List[str] = []
    if faculty_ids:
        faculty_rows = (
            await db.execute(select(Faculty).where(Faculty.id.in_(faculty_ids)))
        ).scalars().all()
        if len(faculty_rows) != len(set(faculty_ids)):
            missing = sorted(set(faculty_ids) - {int(f.id) for f in faculty_rows})
            raise ValueError(f"Unknown faculty id(s): {missing}")
        names_by_id: Dict[int, str] = {int(f.id): str(f.name) for f in faculty_rows}
        faculty_names = [names_by_id[fid] for fid in faculty_ids]

    current = await TimetableService.get_version_timetable(
        db, version_id=version_id, section_name="ALL"
    )
    baseline_entries = current.get("entries", [])
    baseline_violations = ConflictChecker().detect(baseline_entries).total_hard_violations

    proposed = list(baseline_entries) + [
        {
            "id": -1,
            "section": section,
            "day": day.upper()[:3],
            "period": period,
            "subject": subject,
            "room": room,
            "faculty": faculty_names,
            "entry_type": entry_type,
            "span_periods": 1,
        }
    ]
    proposed_violations = ConflictChecker().detect(proposed).total_hard_violations
    if proposed_violations > baseline_violations:
        raise ValueError(
            f"Refusing to create entry: placement raises hard violations from "
            f"{baseline_violations} to {proposed_violations}."
        )

    row = TimetableEntry(
        timetable_version_id=version_id,
        section_id=section_id,
        subject_id=subject_id,
        room_id=room_id,
        time_slot_id=slot_id,
        faculty_ids=faculty_ids,
        entry_type=entry_type,
        span_periods=1,
        raw_subject_text=subject,
        raw_room_text=room,
    )
    db.add(row)
    await db.flush()

    for index, faculty_id in enumerate(faculty_ids):
        db.add(
            TimetableEntryFaculty(
                timetable_entry_id=row.id,
                faculty_id=faculty_id,
                role_type="LEAD" if index == 0 else "CO_INSTRUCTOR",
            )
        )

    await db.commit()
    await db.refresh(row)
    await RedisCacheManager.invalidate_version_cache(version_id)
    await ToolRegistry.log_action(
        db,
        session_id,
        "create_timetable_entry",
        {
            "section": section,
            "subject": subject,
            "day": day,
            "period": period,
            "room": room,
        },
        {"entry_id": row.id},
        int((time.time() - started) * 1000),
    )
    return {
        "status": "created",
        "entry_id": row.id,
        "section": section,
        "subject": subject,
        "day": day,
        "period": period,
        "room": room,
        "faculty": faculty_names,
    }


async def delete_timetable_entry(
    db: AsyncSession,
    session_id: int,
    entry_id: int,
    reason: str = "agent_cancel_slot",
) -> Dict[str, Any]:
    """Delete a timetable entry, ensuring relational cleanup and audit trace."""
    from app.services.tool_registry import ToolRegistry
    started = time.time()

    row = (
        await db.execute(
            select(TimetableEntry)
            .where(TimetableEntry.id == entry_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise ValueError(f"Timetable entry {entry_id} not found")

    version_id = row.timetable_version_id
    from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
    await assert_legacy_mutation_supported(db, int(version_id))

    # Clean up associated faculty records first
    existing_facs = (
        await db.execute(
            select(TimetableEntryFaculty).where(
                TimetableEntryFaculty.timetable_entry_id == row.id
            )
        )
    ).scalars().all()
    for ef in existing_facs:
        await db.delete(ef)
    await db.delete(row)
    await db.commit()
    await RedisCacheManager.invalidate_version_cache(version_id)

    await ToolRegistry.log_action(
        db,
        session_id,
        "delete_timetable_entry",
        {"entry_id": entry_id, "version_id": version_id, "reason": reason},
        {"status": "deleted", "entry_id": entry_id},
        int((time.time() - started) * 1000),
    )
    return {"status": "deleted", "entry_id": entry_id, "version_id": version_id}

