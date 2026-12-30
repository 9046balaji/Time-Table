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
import logging
import time
from typing import List, Dict, Any, Optional, Tuple

from sqlalchemy import func, select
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

logger = logging.getLogger(__name__)


def normalize_code(value: Any) -> str:
    """Normalise a section/room/subject code for lookup (case, spaces, dashes)."""
    return str(value or "").replace(" ", "").replace("-", "").upper()


async def _bind_calendar_snapshot_to_time_slots(
    db: AsyncSession, *, institution_id: int, snapshot: Dict[str, Any]
) -> Dict[str, Any]:
    """Materialize an exact one-shift calendar and bind snapshot rows to TimeSlot IDs."""
    from datetime import time as datetime_time
    from app.services.wizard_generation_provenance import (
        build_period_config_snapshot,
        verify_period_config_snapshot,
    )
    from app.services.version_calendar_slots import ensure_version_calendar_time_slots

    if (
        not verify_period_config_snapshot(snapshot)
        or snapshot.get("schema_version") != 1
        or snapshot.get("institution_id") != institution_id
    ):
        raise ValueError("A verified single-shift calendar snapshot for this tenant is required.")
    academic_year_id = snapshot.get("academic_year_id")
    shift_code = str(snapshot.get("shift_code") or "").strip().upper()
    if type(academic_year_id) is not int or academic_year_id < 1 or not shift_code:
        raise ValueError("Calendar snapshot must identify one academic year and shift.")

    teaching_rows = list(snapshot.get("teaching_slots") or [])
    slot_ids = await ensure_version_calendar_time_slots(
        db,
        institution_id=institution_id,
        academic_year_id=academic_year_id,
        shift_code=shift_code,
        teaching_slots=teaching_rows,
    )
    bound_teaching = []
    for row in teaching_rows:
        coordinate = (str(row.get("day") or "").strip().upper()[:3], int(row["period"]))
        slot_id = slot_ids.get(coordinate)
        if slot_id is None:
            raise ValueError(f"Could not bind calendar teaching slot {coordinate} to tenant TimeSlot data.")
        bound_teaching.append({**row, "id": int(slot_id), "shift_id": shift_code})

    from app.models.time_slot import TimeSlot
    bound_breaks = []
    for row in snapshot.get("blocked_intervals") or []:
        start = row.get("start_time")
        end = row.get("end_time")
        start_at = start if isinstance(start, datetime_time) else datetime_time.fromisoformat(str(start))
        end_at = end if isinstance(end, datetime_time) else datetime_time.fromisoformat(str(end))
        day = str(row.get("day") or "").strip().upper()[:3]
        label = str(row.get("slot_name") or "").strip()
        existing = (await db.execute(select(TimeSlot).where(
            TimeSlot.institution_id == institution_id,
            TimeSlot.academic_year_id == academic_year_id,
            TimeSlot.shift_code == shift_code,
            TimeSlot.day == day,
            TimeSlot.period.is_(None),
            TimeSlot.start_time == start_at,
            TimeSlot.end_time == end_at,
        ))).scalars().first()
        if existing is None:
            existing = TimeSlot(
                institution_id=institution_id,
                academic_year_id=academic_year_id,
                shift_code=shift_code,
                day=day,
                period=None,
                slot_label=label[:20],
                start_time=start_at,
                end_time=end_at,
                is_blocked=True,
            )
            db.add(existing)
            await db.flush()
        elif not existing.is_blocked or str(existing.slot_label or "").strip() != label:
            raise ValueError("Existing blocked calendar interval differs from the selected snapshot.")
        bound_breaks.append({**row, "id": int(existing.id), "shift_id": shift_code})

    bound = build_period_config_snapshot(
        institution_id=institution_id,
        academic_year_id=academic_year_id,
        shift_code=shift_code,
        calendar_status=str(snapshot.get("calendar_status") or "CONFIGURED"),
        teaching_slots=bound_teaching,
        blocked_intervals=bound_breaks,
    )
    if not verify_period_config_snapshot(bound):
        raise ValueError("Bound calendar snapshot failed its integrity check.")
    return bound


async def resolve_lookup_maps(
    db: AsyncSession,
    institution_id: Optional[int] = None,
    version_id: Optional[int] = None,
    period_config_snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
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
    if period_config_snapshot is not None:
        ids = {
            int(row["id"])
            for row in period_config_snapshot.get("teaching_slots", [])
            if isinstance(row, dict) and row.get("id") is not None
        }
        if not ids:
            raise ValueError("Selected period snapshot has no bound teaching-slot IDs")
        slots = (await db.execute(select(TimeSlot).where(
            TimeSlot.institution_id == int(scoped_tenant),
            TimeSlot.id.in_(sorted(ids)),
        ))).scalars().all()
        if len(slots) != len(ids):
            raise ValueError("Selected period snapshot references missing or foreign-tenant teaching slots")
    elif version_id is not None and scoped_tenant:
        from app.services.version_calendar_scope import resolve_all_version_calendar_slots
        slots = await resolve_all_version_calendar_slots(
            db, institution_id=int(scoped_tenant), version_id=int(version_id)
        )
    else:
        slot_stmt = tenant_query(TimeSlot).where(
            TimeSlot.academic_year_id.is_(None),
        )
        slots = (await db.execute(slot_stmt)).scalars().all()
    faculty = (await db.execute(tenant_query(Faculty))).scalars().all()

    sub_map = {}
    for s in subjects:
        if s.code:
            norm = normalize_code(s.code)
            sub_map[norm] = s.id
            clean = normalize_code(s.code.split("(")[0])
            if clean not in sub_map:
                sub_map[clean] = s.id

    shifts_by_slot: Dict[int, str] = {}
    available_shifts: set[str] = set()
    slot_map: Dict[Tuple[Any, ...], int] = {}
    multi_shift_calendar = False
    if version_id is not None and scoped_tenant:
        version = (await db.execute(select(TimetableVersion).where(
            TimetableVersion.id == int(version_id),
            TimetableVersion.institution_id == int(scoped_tenant),
        ))).scalar_one_or_none()
        snapshot = getattr(version, "period_config_snapshot", None)
        calendars = snapshot.get("shift_calendars") if (
            isinstance(snapshot, dict) and snapshot.get("schema_version") == 2
        ) else None
        available_shifts = {
            str(shift or "").strip().upper() for shift in calendars
        } if isinstance(calendars, dict) else {
            str(getattr(slot, "shift_code", None) or "REGULAR").strip().upper()
            for slot in slots
        }
        multi_shift_calendar = len(available_shifts) > 1
    section_profiles = []
    if scoped_tenant:
        from app.models.campus import SectionProfile
        section_profiles = (await db.execute(select(SectionProfile).where(
            SectionProfile.institution_id == int(scoped_tenant),
            SectionProfile.section_id.in_([int(section.id) for section in sections]),
        ))).scalars().all() if sections else []
    single_shift_fallback = next(iter(available_shifts)) if len(available_shifts) == 1 else ""
    section_shift_by_id = {
        int(profile.section_id): str(profile.shift_code or "").strip().upper()
        for profile in section_profiles
        if str(profile.shift_code or "").strip()
    }
    section_shift_by_name = {
        normalize_code(section.name): section_shift_by_id.get(int(section.id), single_shift_fallback)
        for section in sections
    }
    for slot in slots:
        if slot.period is None:
            continue
        coordinate = (str(slot.day).upper()[:3], int(slot.period))
        shift = str(getattr(slot, "shift_code", None) or single_shift_fallback or "REGULAR").strip().upper()
        shifts_by_slot[int(slot.id)] = shift
        key = (shift, *coordinate) if multi_shift_calendar else coordinate
        if key in slot_map:
            raise ValueError(f"Ambiguous time-slot coordinate in selected calendar: {key}")
        slot_map[key] = int(slot.id)

    return {
        "sections": {normalize_code(s.name): s.id for s in sections},
        "section_by_id": {int(s.id): str(s.name) for s in sections},
        "section_year_by_id": {int(s.id): int(s.year_level) for s in sections if s.year_level is not None},
        "section_academic_year_by_id": {int(s.id): int(s.academic_year_id) for s in sections if s.academic_year_id is not None},
        "section_shift_by_id": section_shift_by_id,
        "section_shift_by_name": section_shift_by_name,
        "rooms": {normalize_code(r.code): r.id for r in rooms},
        "room_by_id": {int(r.id): str(r.code) for r in rooms},
        "subjects": sub_map,
        "subject_by_id": {int(s.id): str(s.code) for s in subjects},
        "subject_by_name": {normalize_code(s.full_name): int(s.id) for s in subjects if s.full_name},
        "subject_name_by_id": {int(s.id): str(s.full_name) for s in subjects},
        "slots": slot_map,
        "slot_by_id": {int(s.id): (str(s.day).upper()[:3], int(s.period)) for s in slots if s.period is not None},
        "slot_shift_by_id": shifts_by_slot,
        "available_shifts": available_shifts,
        "multi_shift_calendar": multi_shift_calendar,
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


def _slot_key(entry: Dict[str, Any], maps: Optional[Dict[str, Any]] = None) -> Optional[tuple]:
    """Resolve a shift-aware coordinate, failing closed on missing or conflicting shift identity."""
    day = str(entry.get("day") or "").upper()[:3]
    period = entry.get("period")
    if not day or period is None or isinstance(period, bool):
        return None
    try:
        normalized_period = int(period)
    except (TypeError, ValueError):
        return None
    if maps is None:
        return (day, normalized_period)

    requested_shift = str(entry.get("shift_code") or entry.get("shift_id") or "").strip().upper()
    source_slot_id = entry.get("time_slot_id")
    source_shift = None
    if source_slot_id is not None:
        try:
            source_shift = maps.get("slot_shift_by_id", {}).get(int(source_slot_id))
        except (TypeError, ValueError):
            raise ValueError("Candidate contains an invalid source time-slot ID")
    section_shift = None
    raw_section_id = entry.get("section_id")
    if raw_section_id is not None:
        try:
            section_shift = maps.get("section_shift_by_id", {}).get(int(raw_section_id))
        except (TypeError, ValueError):
            raise ValueError("Candidate contains an invalid section ID")
    if section_shift is None and entry.get("section"):
        section_shift = maps.get("section_shift_by_name", {}).get(normalize_code(entry.get("section")))
    expected_shift = source_shift or section_shift
    if requested_shift and expected_shift and requested_shift != expected_shift:
        raise ValueError(
            f"Candidate shift {requested_shift} conflicts with its saved section/entry shift {expected_shift}"
        )
    shift = requested_shift or expected_shift
    available = maps.get("available_shifts", set())
    if shift and available and shift not in available:
        raise ValueError(f"Candidate shift {shift!r} is not present in the selected version calendar")
    if maps.get("multi_shift_calendar"):
        if not shift:
            raise ValueError("Multi-shift timetable writes require an explicit or section-bound shift_code")
        return (shift, day, normalized_period)
    if shift and available and shift not in available:
        raise ValueError(f"Candidate shift {shift!r} is not present in the selected version calendar")
    return (day, normalized_period)


async def _recover_committed_solver_run_version(
    *, institution_id: int, solver_run_id: int, candidate_sha256: str,
    expected_entries: int,
) -> Optional[Dict[str, Any]]:
    """Confirm a commit after an acknowledgement error using a fresh DB session."""
    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as verify_db:
        verify_db.info["institution_id"] = institution_id
        version = (await verify_db.execute(select(TimetableVersion).where(
            TimetableVersion.institution_id == institution_id,
            TimetableVersion.solver_run_id == solver_run_id,
        ).order_by(TimetableVersion.id.desc()))).scalars().first()
        if version is None:
            logger.warning("No committed timetable version found for solver run %s after acknowledgement failure", solver_run_id)
            return None
        snapshot = version.constraint_config_snapshot or {}
        stored_candidate_hash = snapshot.get("publication_candidate_sha256") if isinstance(snapshot, dict) else None
        if stored_candidate_hash != candidate_sha256:
            logger.warning("Committed solver-run version %s has no matching candidate digest", solver_run_id)
            return None
        entries_written = await verify_db.scalar(select(func.count()).select_from(TimetableEntry).where(
            TimetableEntry.institution_id == institution_id,
            TimetableEntry.timetable_version_id == int(version.id),
        ))
        if (entries_written or 0) != expected_entries:
            logger.error(
                "Committed solver-run version %s has %s rows; expected %s after acknowledgement failure",
                solver_run_id, entries_written or 0, expected_entries,
            )
            return None
        return {
            "status": "draft",
            "persistence_status": "COMMITTED",
            "publication_status": "DRAFT",
            "warnings": ["Database commit was confirmed after the client acknowledgement failed."],
            "version_id": int(version.id),
            "version_label": version.version_label,
            "entries_written": entries_written or 0,
            "unresolved": 0,
            "hard_violations": 0,
            "canonical_session_count": None,
            "session_contract_sha256": None,
        }


async def _invalidate_version_cache_after_commit(
    version_id: int,
    institution_id: Optional[int] = None,
) -> List[str]:
    """Report cache invalidation failure without misreporting a committed write."""
    try:
        await RedisCacheManager.invalidate_version_cache(
            version_id, institution_id=institution_id
        )
    except Exception:
        return ["Mutation committed; cache invalidation failed and needs retry."]
    return []


def _repair_faculty_ids(entry: Dict[str, Any], maps: Dict[str, Any]) -> Optional[List[int]]:
    """Resolve the candidate's complete faculty identity list, preserving order."""
    if entry.get("faculty_ids") is not None:
        try:
            result = [int(fid) for fid in entry["faculty_ids"] if fid is not None]
        except (TypeError, ValueError):
            raise ValueError("Repair candidate contains an invalid faculty ID.")
        return list(dict.fromkeys(result))
    if entry.get("faculty") is None:
        return None
    raw = entry["faculty"]
    names = [part.strip() for part in raw.split(",") if part.strip()] if isinstance(raw, str) else [str(part).strip() for part in raw if str(part).strip()] if isinstance(raw, list) else []
    from backend.solver.conflict_checker import faculty_identity_key
    resolved = []
    for name in names:
        fid = maps["faculty_by_name"].get(normalize_code(name)) or maps["faculty_by_key"].get(faculty_identity_key(name))
        if fid is None:
            raise ValueError(f"Repair candidate contains an unknown faculty member: {name}.")
        if fid not in resolved:
            resolved.append(fid)
    return resolved


def _resolve_room_id(entry: Dict[str, Any], maps: Dict[str, Any]) -> Optional[int]:
    """Resolve room PK via canonical room code first; only use numeric room_id as PK when unmapped."""
    room_code = entry.get("room") or entry.get("roomCode")
    if room_code is not None:
        mapped = maps["rooms"].get(normalize_code(room_code))
        if mapped is not None:
            return mapped
    raw_id = entry.get("room_id")
    if isinstance(raw_id, int) and not isinstance(raw_id, bool):
        return raw_id
    if raw_id is not None:
        mapped = maps["rooms"].get(normalize_code(raw_id))
        if mapped is not None:
            return mapped
        if str(raw_id).isdigit():
            return int(raw_id)
    return None


def _repair_semantic_state(entry: Dict[str, Any], maps: Dict[str, Any]) -> tuple:
    """Return fields whose change constitutes a timetable mutation."""
    faculty_ids = _repair_faculty_ids(entry, maps)
    room_key = _resolve_room_id(entry, maps)
    subject = entry.get("subject_id") or entry.get("subject") or entry.get("subject_code") or entry.get("subjectCode")
    try:
        subject_key = int(subject) if subject is not None and str(subject).isdigit() else maps["subjects"].get(normalize_code(subject))
    except (TypeError, ValueError):
        subject_key = maps["subjects"].get(normalize_code(subject))
    if subject_key is None:
        subject_key = maps.get("subject_by_name", {}).get(normalize_code(subject))
    return (
        _slot_key(entry, maps),
        room_key,
        subject_key,
        str(entry.get("entry_type") or "L").strip().upper(),
        tuple(faculty_ids) if faculty_ids is not None else None,
    )


async def _validate_repair_acceptance(
    db: AsyncSession,
    version_id: int,
    entries: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Fail closed unless full hard-rule and canonical demand evidence accepts the candidate."""
    from app.core.tenant_context import current_institution_id
    from app.models.section_subject import SectionSubject
    from backend.solver.demand_ledger import CurriculumDemandLedger

    institution_id = (db.info.get("institution_id") if db is not None else None) or current_institution_id()
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("Repair rejected: authenticated tenant scope is unavailable for acceptance validation.")
    from app.services.repair_inputs import load_repair_inputs
    from app.services.tool_registry import ToolRegistry
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver

    evidence = await load_repair_inputs(
        db, version_id, entries, await ToolRegistry.get_rooms(db),
        deadline=time.monotonic() + 30,
    )
    if evidence is None:
        raise ValueError("Repair rejected: verified version calendar or curriculum is unavailable.")
    matrix_context = {**evidence.acceptance_context, "time_slots": evidence.time_slots}
    sections = (await db.execute(select(Section).where(
        Section.institution_id == institution_id, Section.is_active.is_(True),
        Section.academic_year_id == matrix_context["academic_year_id"],
    ))).scalars().all()
    requirements = (await db.execute(select(SectionSubject).where(
        SectionSubject.institution_id == institution_id,
        SectionSubject.section_id.in_([row.id for row in sections]),
    ))).scalars().all()
    if not sections or not requirements:
        raise ValueError("Repair rejected: canonical tenant curriculum demand is unavailable.")

    section_by_id = {int(row.id): row for row in sections}
    canonical_demands = []
    for requirement in requirements:
        section = section_by_id.get(int(requirement.section_id))
        subject = await db.get(Subject, requirement.subject_id)
        if section is None or subject is None or subject.institution_id != institution_id:
            raise ValueError("Repair rejected: tenant curriculum demand contains an unknown section or subject.")
        for activity, slots_needed in (("L", requirement.lecture_slots_needed),
                                       ("T", requirement.tutorial_slots_needed),
                                       ("P", requirement.lab_slots_needed)):
            if int(slots_needed or 0) > 0:
                canonical_demands.append({
                    "institution_id": institution_id,
                    "academic_year": str(section.academic_year_id),
                    "section_id": section.id,
                    "subject_id": subject.id,
                    "subject_code": subject.code,
                    "gpu_required": bool(subject.gpu_required),
                    "subject_name": subject.full_name,
                    "subject_type": activity,
                    "slots_needed": int(slots_needed),
                    "continuous_slots": requirement.lab_consecutive_override if activity == "P" and requirement.lab_consecutive_override else 1,
                })
    # The digest-bound source already specifies exact weekly quantities.
    # Do not apply legacy institutional quotas a second time. Require the
    # independent component, calendar and hard-rule checks on both reads.
    approved_quantities = bool(matrix_context.get("credits_source_manifest"))
    if approved_quantities and evidence.check(entries, entries)["status"] != "VALIDATED":
        raise ValueError("Repair rejected: approved component or calendar validation failed.")
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        apply_academic_normalizations=not approved_quantities,
        sections=[{"id": row.id, "name": row.name, "year_level": row.year_level,
                   "academic_year": str(row.academic_year_id)} for row in sections],
        section_subjects=canonical_demands,
        institution_id=institution_id,
    )
    validation_entries = []
    for raw in evidence.occupied_rows(entries):
        item = dict(raw)
        item["subject_type"] = matrix_context.get("source_components", {}).get(
            str(item.get("id")), item.get("entry_type") or item.get("subject_type"))
        # Reconcile against the original curriculum component, not the
        # scheduling label. Retain entry_type for the independent matrix.
        if approved_quantities and (str(item.get("section_id")), str(item.get("subject_id")), item.get("entry_type")) in evidence.required_demand:
            item["activity_type"] = (item["subject_type"] if item["subject_type"] in ("L","T","P")
                                     else "L")
        section = section_by_id.get(int(item["section_id"])) if item.get("section_id") is not None else None
        if section is None:
            section = next((row for row in sections if normalize_code(row.name) == normalize_code(item.get("section"))), None)
        if section is None:
            raise ValueError("Repair rejected: candidate includes a section outside the authenticated institution.")
        item["institution_id"] = institution_id
        item["section_id"] = section.id
        item["academic_year"] = str(section.academic_year_id)
        validation_entries.append(item)
    demand_report = ledger.reconcile_solution(validation_entries)
    if not demand_report.is_complete:
        raise ValueError(
            "Repair rejected: curriculum demand is incomplete or non-canonical "
            f"({demand_report.total_unscheduled_periods} missing, "
            f"{demand_report.total_excess_periods} excess, "
            f"{demand_report.total_unmapped_periods} unmapped, "
            f"{demand_report.total_duplicate_periods} duplicate)."
        )

    from backend.solver.repair_resources import accessibility_pair
    rooms_by_code = {normalize_code(r.get("code")): r for r in (matrix_context.get("rooms") or ()) if r.get("code")}
    for item in validation_entries:
        rm = rooms_by_code.get(normalize_code(item.get("room")))
        if rm is not None:
            req_acc, is_acc = accessibility_pair(item, rm, matrix_context)
            if req_acc and is_acc is not True:
                raise ValueError(
                    f"Repair rejected: entry {item.get('id')} requires an accessible room, "
                    f"but room {rm.get('code') or rm.get('id')} is inaccessible or unverified."
                )

    checker = ConflictChecker()
    conflicts = checker.detect(validation_entries)
    if conflicts.total_hard_violations:
        raise ValueError(f"Repair rejected: candidate has {conflicts.total_hard_violations} hard-rule violation(s).")
    audit_rows = LearnedLNSRepairSolver._expanded_for_audit(validation_entries, context=matrix_context)
    if not audit_rows:
        raise ValueError("Repair rejected: candidate cannot be bound to the version calendar.")
    checker = ConflictChecker(time_slots=evidence.time_slots, allow_dynamic_calendar=True)
    matrix = checker.generate_constraint_satisfaction_matrix(
        audit_rows,
        demand_ledger=demand_report,
        context=matrix_context,
    )
    if not isinstance(matrix, dict) or matrix.get("is_valid") is not True:
        rules = matrix.get("rules", {}) if isinstance(matrix, dict) else {}
        failed = sorted(code for code, rule in rules.items() if rule.get("category") == "HARD" and rule.get("status") == "FAIL")
        unknown = sorted(code for code, rule in rules.items() if rule.get("category") == "HARD" and rule.get("status") == "NOT_EVALUATED")
        raise ValueError(f"Repair rejected: independent hard-rule acceptance failed (failed={failed}, unevaluated={unknown}).")
    return {"demand": demand_report.to_dict(), "matrix": matrix, "hard_violations": 0}


async def _park_repair_rooms(db, rows, destinations):
    """Release occupied room and section-slot keys under existing row locks, without committing.

    Preserves NOT NULL on time_slot_id, uq_entry_section_slot, uq_physical_room_slot_per_version,
    row IDs, and dependent TimetableEntryFaculty rows.
    """
    from app.models.time_slot import TimeSlot

    moving = [
        row for row in rows
        if row.id in destinations and (row.time_slot_id, row.room_id) != destinations[row.id]
    ]
    if not moving:
        return

    # Phase 1: park room_id (nullable) so physical room uniqueness never blocks slot moves.
    room_parked = [row for row in moving if row.room_id is not None]
    if room_parked:
        for row in room_parked:
            row.room_id = None
        await db.flush()

    # Phase 2: resolve same-section time_slot_id moves safely (chains + disjoint cycles).
    time_moving = [row for row in moving if row.time_slot_id != destinations[row.id][0]]
    if time_moving:
        by_section: Dict[Any, List[Any]] = {}
        for row in rows:
            by_section.setdefault(row.section_id, []).append(row)

        for section_id, sec_rows in by_section.items():
            sec_moving = [r for r in sec_rows if r.id in destinations and r.time_slot_id != destinations[r.id][0]]
            if not sec_moving:
                continue
            occupied_by = {r.time_slot_id: r for r in sec_rows}
            remaining = {r.id: r for r in sec_moving}

            # Move chain tails first (destination slot currently unoccupied).
            progressed = True
            while progressed and remaining:
                progressed = False
                batch = []
                for rid, r in list(remaining.items()):
                    dest_slot = destinations[rid][0]
                    if dest_slot not in occupied_by:
                        batch.append((r, dest_slot))
                        occupied_by.pop(r.time_slot_id, None)
                        occupied_by[dest_slot] = r
                        del remaining[rid]
                        progressed = True
                if batch:
                    for r, dest_slot in batch:
                        r.time_slot_id = dest_slot
                    await db.flush()

            # Break remaining disjoint cycles using one spare institutional time_slot_id.
            # Query ALL occupied slots of this section in this version (not just locked_rows)
            # so spare_slot can never collide with an unchanged row on uq_entry_section_slot.
            if remaining:
                inst_id = sec_moving[0].institution_id
                ver_id = sec_moving[0].timetable_version_id
                db_used_slots = (
                    await db.execute(
                        select(TimetableEntry.time_slot_id).where(
                            TimetableEntry.institution_id == inst_id,
                            TimetableEntry.timetable_version_id == ver_id,
                            TimetableEntry.section_id == section_id,
                        )
                    )
                ).scalars().all()
                used_slots = set(db_used_slots) | {r.time_slot_id for r in sec_rows}
                spare_rows = (
                    await db.execute(
                        select(TimeSlot.id)
                        .where(
                            TimeSlot.institution_id == inst_id,
                            ~TimeSlot.id.in_(used_slots) if used_slots else True,
                        )
                        .order_by(TimeSlot.id)
                    )
                ).scalars().all()
                spare_slot = spare_rows[0] if spare_rows else None
                while remaining:
                    if spare_slot is None:
                        raise ValueError(
                            f"Repair rejected: cyclic section time-slot swap for section {section_id} "
                            "has no spare institutional time_slot_id to preserve uq_entry_section_slot."
                        )
                    start_row = next(iter(remaining.values()))
                    cycle = []
                    cur = start_row
                    seen = set()
                    while cur.id not in seen and cur.id in remaining:
                        seen.add(cur.id)
                        cycle.append(cur)
                        dest_slot = destinations[cur.id][0]
                        nxt = occupied_by.get(dest_slot)
                        if nxt is None or nxt.id not in remaining:
                            break
                        cur = nxt
                    # Park cycle head into spare_slot, shift backwards, then place head at final dest.
                    head = cycle[0]
                    head_old_slot = head.time_slot_id
                    head_dest_slot = destinations[head.id][0]
                    head.time_slot_id = spare_slot
                    await db.flush()
                    freed = head_old_slot
                    for node in reversed(cycle[1:]):
                        prev_slot = node.time_slot_id
                        node.time_slot_id = freed
                        await db.flush()
                        freed = prev_slot
                    head.time_slot_id = head_dest_slot
                    await db.flush()
                    for node in cycle:
                        occupied_by[destinations[node.id][0]] = node
                        del remaining[node.id]

    # Phase 3: restore final room_id for every moving row (caller flushes after field updates).
    for row in moving:
        row.time_slot_id, row.room_id = destinations[row.id]


async def apply_timetable_change(
    db: AsyncSession,
    session_id: int,
    entries: List[Dict[str, Any]],
    version_id: Optional[int] = None,
    reason: str = "agent_repair",
    *,
    commit: bool = True,
    approved_workflow_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Persist a candidate schedule onto existing timetable_entries rows.

    This is the single mutation path for agent repairs. Approving a repair
    without calling it means the schedule was never actually updated. With
    ``commit=False`` the caller owns the surrounding transaction and must
    commit the mutation and its durable workflow outcome together.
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
    version_id = resolved_v
    from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
    await assert_legacy_mutation_supported(db, version_id)
    from app.services.advisory_lock_manager import AdvisoryLockManager
    await AdvisoryLockManager.acquire_version_lock_now(db, version_id)

    before = await TimetableService.get_version_timetable(
        db, version_id=version_id, section_name="ALL", bypass_cache=True
    )
    before_entries = before.get("entries", [])
    maps = await resolve_lookup_maps(db, version_id=version_id)
    before_by_id = {int(item["id"]): item for item in before_entries if item.get("id") is not None}
    candidate_by_id: Dict[int, Dict[str, Any]] = {}
    for index, entry in enumerate(entries):
        try:
            entry_id = int(entry.get("id"))
        except (TypeError, ValueError):
            raise ValueError(f"Repair entry #{index} has no valid database entry ID; no changes were applied.")
        if entry_id in candidate_by_id:
            raise ValueError("Repair candidate contains duplicate database entry IDs; no changes were applied.")
        candidate_by_id[entry_id] = entry
    if not before_by_id or set(candidate_by_id) != set(before_by_id):
        raise ValueError("Repair rejected: candidate must preserve the exact full source entry identity set.")

    before_violations = ConflictChecker().detect(before_entries).total_hard_violations
    changed_ids = []
    source_states = {}
    expected_tokens = {}
    for entry_id, entry in candidate_by_id.items():
        source = before_by_id[entry_id]
        if normalize_code(entry.get("section")) != normalize_code(source.get("section")):
            raise ValueError(f"Repair rejected: entry {entry_id} changed its section identity.")
        candidate_state = _repair_semantic_state(entry, maps)
        source_state = _repair_semantic_state(source, maps)
        source_states[entry_id] = source_state
        if candidate_state != source_state:
            changed_ids.append(entry_id)
            token = entry.get("expected_version", entry.get("version_token"))
            if token is None:
                raise ValueError(f"Repair rejected: entry {entry_id} is missing its source OCC version token.")
            if type(token) is not int or token < 1:
                raise ValueError(f"Repair rejected: entry {entry_id} has an invalid source OCC version token.")
            expected_tokens[entry_id] = token
    if not changed_ids:
        raise ValueError("Repair rejected: candidate makes no timetable changes.")

    # Validate the complete schedule and canonical demand before acquiring
    # locks. Any missing or unknown hard-rule evidence fails closed.
    acceptance = await _validate_repair_acceptance(db, version_id, entries)
    candidate_violations = int(acceptance["hard_violations"])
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
        slot_key = _slot_key(entry, maps)
        if slot_key is None or maps["slots"].get(slot_key) is None:
            raise ValueError(f"Repair entry #{index} has an invalid or unmapped time slot; no changes were applied.")
        if entry.get("room") not in (None, "") and maps["rooms"].get(normalize_code(entry.get("room"))) is None:
            raise ValueError(f"Repair entry #{index} has an unknown room; no changes were applied.")
        valid_entries.append(entry)

    target_ids = list(changed_ids)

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
    row_map: dict[int, TimetableEntry] = {int(r.id): r for r in locked_rows}
    if len(row_map) != len(target_ids):
        raise ValueError("Repair candidate contains an entry outside the selected source version; no changes were applied.")
    for index, entry in enumerate(valid_entries):
        if int(entry["id"]) not in row_map:
            continue
        expected_section_id = maps["sections"].get(normalize_code(entry.get("section")))
        if row_map[int(entry["id"])].section_id != expected_section_id:
            raise ValueError(f"Repair entry #{index} does not match its database section; no changes were applied.")
        if getattr(row_map[int(entry["id"])], "version_token", None) != expected_tokens[int(entry["id"])]:
            raise ValueError(f"OCC Conflict on entry {entry['id']}: source version token is stale.")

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
        workflow_approval = False
        if approved_workflow_id:
            from app.core.tenant_context import current_institution_id
            from app.models.agent_workflow import (
                AgentWorkflowCandidateSnapshot,
                AgentWorkflowCheckpoint,
            )
            from app.services.agent_workflow_store import _sha256
            workflow_tenant_id = db.info.get("institution_id") or current_institution_id()

            approved_checkpoint = (await db.execute(
                select(AgentWorkflowCheckpoint).where(
                    AgentWorkflowCheckpoint.institution_id == workflow_tenant_id,
                    AgentWorkflowCheckpoint.workflow_id == approved_workflow_id,
                    AgentWorkflowCheckpoint.session_id == session_id,
                    AgentWorkflowCheckpoint.status == "approved",
                    AgentWorkflowCheckpoint.approval_status == "approved",
                    AgentWorkflowCheckpoint.base_timetable_version_id == version_id,
                ).with_for_update()
            )).scalar_one_or_none()
            approved_snapshot = None
            if approved_checkpoint is not None:
                approved_snapshot = (await db.execute(
                    select(AgentWorkflowCandidateSnapshot).where(
                        AgentWorkflowCandidateSnapshot.institution_id == workflow_tenant_id,
                        AgentWorkflowCandidateSnapshot.id == approved_checkpoint.candidate_snapshot_id,
                        AgentWorkflowCandidateSnapshot.workflow_id == approved_workflow_id,
                    )
                )).scalar_one_or_none()
            workflow_approval = bool(
                approved_checkpoint is not None
                and approved_snapshot is not None
                and approved_snapshot.candidate_sha256 == approved_checkpoint.candidate_sha256
                and approved_snapshot.candidate_sha256 == _sha256(entries)
                and approved_snapshot.base_timetable_version_id == version_id
            )

        if already_approved or workflow_approval:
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
            if commit:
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

    destinations = {}
    for entry_id in target_ids:
        candidate = candidate_by_id[entry_id]
        slot_id = maps["slots"][_slot_key(candidate, maps)]
        room_id = _resolve_room_id(candidate, maps)
        if room_id is None and row_map[entry_id].room_id is not None:
            raise ValueError("Repair candidate room could not be resolved; no changes were applied.")
        destinations[entry_id] = (slot_id, room_id)
    await _park_repair_rooms(db, locked_rows, destinations)

    for entry in entries:
        entry_id = entry.get("id")
        if not entry_id or int(entry_id) not in row_map:
            continue  # unchanged rows are not rewritten or version-bumped
        entry_id = int(entry_id)
        row = row_map[entry_id]
        candidate_state = _repair_semantic_state(entry, maps)
        source_state = source_states[entry_id]
        slot_key = _slot_key(entry, maps)
        if not entry_id or slot_key is None:
            await db.rollback()
            raise ValueError("Repair candidate changed after preflight; no changes were applied.")
        slot_id = maps["slots"].get(slot_key)
        if slot_id is None:
            await db.rollback()
            raise ValueError("Repair time-slot mapping changed after preflight; no changes were applied.")
        if candidate_state[0] != source_state[0]:
            row.time_slot_id = slot_id
        if candidate_state[1] != source_state[1]:
            room_raw = entry.get("room") or entry.get("roomCode") or entry.get("room_id")
            room_id = _resolve_room_id(entry, maps)
            if room_id is None:
                await db.rollback()
                raise ValueError("Repair candidate room could not be resolved; no changes were applied.")
            row.room_id = room_id
            row.raw_room_text = str(entry.get("room") or entry.get("roomCode") or room_raw)

        sub_raw = entry.get("subject_id") or entry.get("subject") or entry.get("subject_code") or entry.get("subjectCode")
        if candidate_state[2] != source_state[2]:
            if sub_raw is None:
                await db.rollback()
                raise ValueError("Repair candidate subject could not be resolved; no changes were applied.")
            clean_sub = str(sub_raw).split("(")[0].strip()
            sub_id = maps["subjects"].get(normalize_code(sub_raw)) or maps["subjects"].get(normalize_code(clean_sub))
            if sub_id is None:
                sub_id = maps.get("subject_by_name", {}).get(normalize_code(sub_raw))
            if sub_id is None:
                await db.rollback()
                raise ValueError("Repair candidate subject could not be resolved; no changes were applied.")
            row.subject_id = sub_id
            row.raw_subject_text = str(sub_raw)
        if candidate_state[3] != source_state[3] and entry.get("entry_type"):
            row.entry_type = str(entry.get("entry_type"))

        # Faculty sync if present in candidate entry
        new_fac_ids: Optional[List[int]] = None
        if candidate_state[4] != source_state[4]:
            new_fac_ids = _repair_faculty_ids(entry, maps)

        if new_fac_ids is not None:
            row.faculty_ids = new_fac_ids
            existing_facs = (
                await db.execute(
                    select(TimetableEntryFaculty).where(
                        TimetableEntryFaculty.timetable_entry_id == row.id
                    )
                )
            ).scalars().all()
            existing_roles = {int(ef.faculty_id): ef.role_type for ef in existing_facs}
            if existing_facs:
                for ef in existing_facs:
                    await db.delete(ef)
                await db.flush()

            old_lead_id = next((fid for fid, role in existing_roles.items() if role == "LEAD"), None)
            for idx, fid in enumerate(new_fac_ids):
                role = existing_roles.get(fid)
                if role is None:
                    role = "LEAD" if idx == 0 and (old_lead_id is None or fid != old_lead_id) else "CO_INSTRUCTOR"
                db.add(
                    TimetableEntryFaculty(
                        timetable_entry_id=row.id,
                        faculty_id=fid,
                        role_type=role,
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
    verified_ids = {int(item["id"]) for item in verify.get("entries", []) if item.get("id") is not None}
    if verified_ids != set(before_by_id):
        await db.rollback()
        raise ValueError("Repair rejected: persisted candidate changed the full source entry identity set.")
    try:
        after_acceptance = await _validate_repair_acceptance(db, version_id, verify.get("entries", []))
    except Exception:
        await db.rollback()
        raise
    after_violations = int(after_acceptance["hard_violations"])

    # Persist notification intent beside the mutation. Background asyncio tasks
    # can be lost on worker/process shutdown; the existing change-set API lets
    # the authorized UI retry delivery from this durable PENDING record.
    from app.core.tenant_context import current_institution_id
    from app.models.notification import TimetableChangeSet
    institution_id = db.info.get("institution_id") or current_institution_id()
    if type(institution_id) is not int or institution_id < 1:
        await db.rollback()
        raise ValueError("Repair rejected: authenticated institution scope is required for the notification outbox.")
    change_set = TimetableChangeSet(
        institution_id=institution_id,
        version_id=version_id,
        trigger_source="apply_timetable_change",
        before_entries=before_entries,
        after_entries=verify.get("entries", []),
        status="PENDING",
    )
    db.add(change_set)
    await db.flush()
    change_set_id = int(change_set.id)

    # Keep the required mutation audit in the same transaction. If audit
    # creation fails, the entry update rolls back instead of succeeding while
    # the caller receives an error after commit.
    await ToolRegistry.log_action(
        db,
        session_id,
        "apply_timetable_change",
        {"version_id": version_id, "reason": reason, "candidate_count": len(entries)},
        {
            "updated": updated,
            "skipped": skipped,
            "hard_violations_after": after_violations,
            "change_set_id": change_set_id,
            "notification_status": "PENDING",
        },
        int((time.time() - started) * 1000),
        commit=False,
    )
    # SR-08: Non-blocking durable repair telemetry under FORCE RLS (savepoint-isolated).
    try:
        from app.services.solver_execution import record_execution
        await record_execution(
            db,
            {
                "requested_solver": "REPAIR",
                "actual_executed_solver": "APPLY_TIMETABLE_CHANGE",
                "selection_reason": reason or "DURABLE_REPAIR_APPLY",
                "fallback_reason": None,
                "optimality_scope": "NONE",
                "soft_penalty": "NOT_EVALUATED",
                "elapsed_seconds": max(0.0, time.time() - started),
            },
            solver_status="FEASIBLE",
            validation_status="VALIDATED",
            persistence_status="COMMITTED" if commit else "STAGED",
            path="repair",
        )
    except Exception:
        pass
    if commit:
        await db.commit()
    cache_warning = None
    if commit:
        try:
            await RedisCacheManager.invalidate_version_cache(
                version_id, institution_id=institution_id
            )
        except Exception:
            cache_warning = "Mutation committed; cache invalidation failed and needs retry."
    return {
        "status": "applied",
        "updated": updated,
        "skipped": skipped,
        "hard_violations_before": before_violations,
        "hard_violations_after": after_violations,
        "change_set_id": change_set_id,
        "notification_status": "PENDING",
        "warnings": [cache_warning] if cache_warning else [],
        "commit_deferred": not commit,
    }


async def publish_schedule(
    db: AsyncSession,
    session_id: int,
    entries: List[Dict[str, Any]],
    version_label: str,
    source_version_id: Optional[int] = None,
    notes: str = "",
    session_contract_snapshot: Optional[Dict[str, Any]] = None,
    solver_run_id: Optional[int] = None,
    period_config_snapshot: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Save a validated candidate as a new draft version with its audit record.

    This historical tool name does not activate the version. The separate
    authorized publication workflow remains responsible for activation.
    """
    from app.services.tool_registry import ToolRegistry
    from app.services.class_coverage_draft import (
        is_provisional_class_coverage_version,
        is_room_pending_version,
    )

    started = time.time()
    from app.core.tenant_context import current_institution_id
    early_institution_id = (db.info.get("institution_id") if db is not None else None) or current_institution_id()
    if db is None or not early_institution_id:
        raise ValueError("Refusing to publish without an authenticated tenant scope.")
    pending_source = None
    if source_version_id is not None:
        pending_source = (await db.execute(select(TimetableVersion).where(
            TimetableVersion.id == source_version_id,
            TimetableVersion.institution_id == early_institution_id,
        ))).scalar_one_or_none()
        if pending_source is None:
            raise ValueError("Source timetable version is unavailable in the authenticated tenant.")
        from app.services.wizard_generation_provenance import verify_period_config_snapshot
        source_period_snapshot = pending_source.period_config_snapshot
        if (
            not verify_period_config_snapshot(source_period_snapshot)
            or source_period_snapshot.get("institution_id") != int(early_institution_id)
            or source_period_snapshot.get("academic_year_id") != int(pending_source.academic_year_id)
        ):
            raise ValueError(
                "Refusing to create a timetable version from a source without a verified, matching "
                "year/shift calendar snapshot. Generate or repair the source calendar first."
            )
        selected_period_snapshot = source_period_snapshot
        if is_provisional_class_coverage_version(pending_source):
            raise ValueError(
                "Provisional class-coverage draft cannot be published; it requires an approved-policy, "
                "staffing, and full-validation generation before publication."
            )
        if is_room_pending_version(pending_source):
            missing_rooms = await db.scalar(select(func.count()).select_from(TimetableEntry).where(
                TimetableEntry.institution_id == early_institution_id,
                TimetableEntry.timetable_version_id == source_version_id,
                TimetableEntry.room_id.is_(None),
            ))
            if (missing_rooms or 0) > 0:
                raise ValueError(
                    "Room-pending class draft cannot be published; assign physical rooms to every entry "
                    "and pass the full hard-constraint validation first."
                )
    elif period_config_snapshot is not None:
        selected_period_snapshot = await _bind_calendar_snapshot_to_time_slots(
            db,
            institution_id=int(early_institution_id),
            snapshot=period_config_snapshot,
        )
        # When an institution uses template calendar rows (academic_year_id IS NULL,
        # e.g. imported from a portable config package), binding clones them into
        # year-scoped TimeSlot rows with new IDs. Rebind candidate entry time_slot_id
        # values only when the source and bound slots match identically on
        # (shift, day, period, start_time, end_time).
        if session_contract_snapshot is None:
            _bound_by_key: Dict[Tuple[str, str, int, str, str], int] = {}
            for _row in selected_period_snapshot.get("teaching_slots") or []:
                if isinstance(_row, dict) and _row.get("id") is not None and _row.get("period") is not None:
                    _k = (
                        str(_row.get("shift_id") or "").strip().upper(),
                        str(_row.get("day") or "").strip().upper()[:3],
                        int(_row["period"]),
                        str(_row.get("start_time") or ""),
                        str(_row.get("end_time") or ""),
                    )
                    _bound_by_key[_k] = int(_row["id"])
            _slot_rebind: Dict[int, int] = {}
            for _row in period_config_snapshot.get("teaching_slots") or []:
                if isinstance(_row, dict) and _row.get("id") is not None and _row.get("period") is not None:
                    _src_id = int(_row["id"])
                    _k = (
                        str(_row.get("shift_id") or selected_period_snapshot.get("shift_code") or "").strip().upper(),
                        str(_row.get("day") or "").strip().upper()[:3],
                        int(_row["period"]),
                        str(_row.get("start_time") or ""),
                        str(_row.get("end_time") or ""),
                    )
                    _dst_id = _bound_by_key.get(_k)
                    if _dst_id is not None and _dst_id != _src_id:
                        _slot_rebind[_src_id] = _dst_id
            if _slot_rebind:
                entries = [
                    {**e, "time_slot_id": _slot_rebind[int(e["time_slot_id"])]}
                    if isinstance(e, dict) and e.get("time_slot_id") is not None and int(e["time_slot_id"]) in _slot_rebind
                    else e
                    for e in entries
                ]
    else:
        selected_period_snapshot = None
    if selected_period_snapshot is None:
        await db.rollback()
        raise ValueError(
            "Refusing to create a timetable version without a source version or a verified "
            "year/shift calendar snapshot."
        )
    candidate_academic_year_id = (
        int(pending_source.academic_year_id)
        if pending_source is not None
        else int(selected_period_snapshot["academic_year_id"])
    )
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
    institution_id = int(early_institution_id)
    candidate_sha256 = None
    if solver_run_id is not None:
        from app.models.solver_run import SolverRun
        from backend.solver.diagnostics import canonical_snapshot_sha256

        solver_run = (await db.execute(select(SolverRun).where(
            SolverRun.id == solver_run_id,
            SolverRun.institution_id == institution_id,
        ).with_for_update())).scalar_one_or_none()
        if solver_run is None:
            raise ValueError("Refusing to publish against an unknown or foreign-tenant solver run.")
        candidate_sha256 = canonical_snapshot_sha256(entries)
        existing_run_version = (await db.execute(select(TimetableVersion).where(
            TimetableVersion.institution_id == institution_id,
            TimetableVersion.solver_run_id == solver_run_id,
        ).order_by(TimetableVersion.id.desc()).with_for_update())).scalars().first()
        if existing_run_version is not None:
            if is_provisional_class_coverage_version(existing_run_version):
                raise ValueError(
                    "Provisional class-coverage draft cannot be published; it requires an approved-policy, "
                    "staffing, and full-validation generation before publication."
                )
            if is_room_pending_version(existing_run_version) and any(
                entry.get("room_id") is None and not entry.get("room") for entry in entries
            ):
                raise ValueError(
                    "Room-pending class draft cannot be published; assign physical rooms to every entry "
                    "and pass the full hard-constraint validation first."
                )
            stored_snapshot = existing_run_version.constraint_config_snapshot or {}
            stored_candidate_hash = stored_snapshot.get("publication_candidate_sha256") if isinstance(stored_snapshot, dict) else None
            if stored_candidate_hash != candidate_sha256:
                raise ValueError("Solver run already has a committed version for a different candidate.")
            committed_entries = await db.scalar(select(func.count()).select_from(TimetableEntry).where(
                TimetableEntry.institution_id == institution_id,
                TimetableEntry.timetable_version_id == int(existing_run_version.id),
            ))
            if (committed_entries or 0) != len(entries):
                raise ValueError("Solver run has a committed version with an unexpected entry count.")
            return {
                "status": "draft",
                "persistence_status": "COMMITTED",
                "publication_status": "DRAFT",
                "warnings": ["Recovered the already committed solver-run version; no duplicate was written."],
                "version_id": int(existing_run_version.id),
                "version_label": existing_run_version.version_label,
                "entries_written": committed_entries or 0,
                "unresolved": 0,
                "hard_violations": 0,
                "canonical_session_count": None,
                "session_contract_sha256": None,
            }
    if canonical_snapshot is not None:
        if canonical_snapshot.calendar.institution_id != institution_id:
            raise ValueError("Canonical calendar institution differs from the authenticated tenant.")
        if any(session.institution_id != institution_id for session in canonical_snapshot.sessions):
            raise ValueError("Canonical teaching-session institution differs from the authenticated tenant.")
    if candidate_academic_year_id is None:
        raise ValueError("Refusing to publish without an explicit academic-year calendar scope.")
    section_rows = (await db.execute(
        select(Section).where(
            Section.institution_id == institution_id,
            Section.is_active.is_(True),
            Section.academic_year_id == candidate_academic_year_id,
        )
    )).scalars().all()
    snapshot_shifts = (
        {str(shift).strip().upper() for shift in selected_period_snapshot.get("shift_calendars", {})}
        if selected_period_snapshot.get("schema_version") == 2
        else {str(selected_period_snapshot.get("shift_code") or "").strip().upper()}
    )
    from app.models.campus import SectionProfile
    from app.services.solver_scope import load_configured_shift_codes, resolve_section_shifts
    section_profiles = (await db.execute(select(SectionProfile).where(
        SectionProfile.institution_id == institution_id,
        SectionProfile.section_id.in_([int(row.id) for row in section_rows]),
    ))).scalars().all() if section_rows else []
    resolved_shifts, invalid_profiles, unresolved_sections, duplicate_section_ids, _ = resolve_section_shifts(
        section_rows, section_profiles, (),
    )
    if duplicate_section_ids:
        raise ValueError(
            f"Refusing to publish: active sections have duplicate shift profiles: {duplicate_section_ids}."
        )
    if not invalid_profiles and unresolved_sections:
        configured_shift_codes = await load_configured_shift_codes(db, institution_id, candidate_academic_year_id)
        resolved_shifts, invalid_profiles, unresolved_sections, duplicate_section_ids, _ = resolve_section_shifts(
            section_rows, section_profiles, configured_shift_codes,
        )
    missing_shift_sections = [
        item["section_id"] for item in (invalid_profiles + unresolved_sections)
    ]
    if missing_shift_sections:
        raise ValueError(
            f"Refusing to publish: active sections are missing explicit shift profiles: {missing_shift_sections}."
        )
    section_rows = [
        row for row in section_rows
        if resolved_shifts.get(int(row.id)) in snapshot_shifts
    ]
    scoped_section_ids = {int(row.id) for row in section_rows}
    section_subject_rows = (await db.execute(
        select(SectionSubject).where(
            SectionSubject.institution_id == institution_id,
            SectionSubject.section_id.in_(scoped_section_ids),
        )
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
                    "section_name": str(next((s.name for s in section_rows if s.id == row.section_id), "")),
                    "subject_id": row.subject_id,
                    "subject_code": subject.code,
                    "gpu_required": bool(subject.gpu_required),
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
    from datetime import date
    from app.services.academic_policy_compiler import (
        compile_approved_policy_snapshot,
        resolve_policy_scope_dimensions,
    )
    policy_year_ids = {int(row.academic_year_id) for row in section_rows if row.academic_year_id is not None}
    if len(policy_year_ids) != 1:
        raise ValueError("Refusing to publish: policy compilation requires a single academic-year scope.")
    policy_year_id = next(iter(policy_year_ids))
    if policy_year_id != candidate_academic_year_id:
        raise ValueError("Refusing to publish: candidate calendar and curriculum academic years differ.")
    policy_programs, policy_components = await resolve_policy_scope_dimensions(
        db, section_rows, validation_entries,
    )
    try:
        approved_policy_snapshot = await compile_approved_policy_snapshot(
            db,
            institution_id=institution_id,
            academic_year_id=policy_year_id,
            as_of=date.today(),
            section_ids={int(row.id) for row in section_rows},
            year_levels={int(row.year_level) for row in section_rows if row.year_level is not None},
            program_codes=policy_programs,
            components=policy_components,
        )
    except Exception as exc:
        # Keep the writer's public contract stable: policy compilation is part
        # of the independent hard-rule publication gate, and its diagnostics
        # should explain why that gate cannot pass.
        raise ValueError(
            "Refusing to publish: the independent hard-constraint matrix "
            f"cannot be evaluated because approved policy compilation failed: {exc}"
        ) from exc
    from app.services.academic_policy_solver_bridge import (
        policy_topic_execution_coverage,
        relief_faculty_map_from_policy_execution_snapshot,
    )
    # Policy executability must be judged against the same calendar used to
    # resolve candidate entries. Tenant-wide TimeSlots can include other years
    # and shifts, whose coordinates do not make this version's policy windows
    # schedulable.
    maps = await resolve_lookup_maps(
        db,
        institution_id=institution_id,
        version_id=source_version_id,
        period_config_snapshot=(selected_period_snapshot if source_version_id is None else None),
    )
    institution_calendar_coordinates = set(maps["slot_by_id"].values())
    source_constraint_snapshot = (
        pending_source.constraint_config_snapshot
        if source_version_id is not None and pending_source is not None
        and isinstance(pending_source.constraint_config_snapshot, dict)
        else {}
    )
    policy_execution_inputs = source_constraint_snapshot.get("policy_execution_inputs_v1", {})
    try:
        eligible_faculty_by_id = relief_faculty_map_from_policy_execution_snapshot(
            policy_execution_inputs,
            approved_policy_sha256=approved_policy_snapshot.policy_sha256,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            "Refusing to publish because the source draft's immutable RELIEF execution manifest is invalid: "
            f"{exc}"
        ) from exc
    # Reconstruct the same tenant-scoped eligibility inputs used by the
    # wizard. TAS coverage depends on physical room compatibility/capacity and
    # the selected sections' canonical strengths; omitting them made a valid
    # approved joint-session policy appear unwired at publication time.
    available_rooms = (await db.execute(select(Room).where(
        Room.institution_id == institution_id,
        Room.is_available.is_(True),
    ))).scalars().all()
    policy_rooms = [
        {
            "code": str(room.code),
            "room_type": str(room.room_type or ""),
            "capacity": int(room.capacity) if room.capacity is not None else None,
            "gpu_capable": bool(room.gpu_capable),
        }
        for room in available_rooms
    ]
    topic_coverage = policy_topic_execution_coverage(
        approved_policy_snapshot,
        section_ids={int(row.id) for row in section_rows},
        section_names={str(row.name) for row in section_rows},
        section_ids_by_name={str(row.name): int(row.id) for row in section_rows},
        section_years_by_id={int(row.id): int(row.year_level) for row in section_rows
                             if row.year_level is not None},
        section_subjects=canonical_demands,
        rooms=policy_rooms,
        section_enrollments_by_id={
            int(row.id): int(row.strength)
            for row in section_rows
            if row.strength is not None
        },
        eligible_faculty_by_id=eligible_faculty_by_id,
        calendar_coordinates=institution_calendar_coordinates,
    )
    if topic_coverage["blockers"]:
        raise ValueError(
            "Refusing to publish because approved policy topics lack complete solver and independent-evaluator coverage: "
            f"{topic_coverage['blockers']}"
        )
    for row in validation_entries:
        section_row = section_by_id.get(row.get("section_id")) or section_by_name.get(normalize_code(row.get("section")))
        if section_row is not None:
            row["academic_year_id"] = int(section_row.academic_year_id)
    # Scope validation calendar strictly to this candidate's bound slots and
    # blocked intervals. Loading tenant-wide TimeSlots collides when an
    # institution holds template (academic_year_id IS NULL) and year-bound
    # slots or multiple academic years with the same shift_code.
    _pub_slot_ids: set[int] = set()
    for sid in (maps.get("slot_by_id") or {}).keys():
        if isinstance(sid, int) or (isinstance(sid, str) and sid.isdigit()):
            _pub_slot_ids.add(int(sid))
    if isinstance(selected_period_snapshot, dict):
        for _row in selected_period_snapshot.get("blocked_intervals") or []:
            if isinstance(_row, dict) and _row.get("id") is not None:
                _rid = _row["id"]
                if isinstance(_rid, int) or (isinstance(_rid, str) and _rid.isdigit()):
                    _pub_slot_ids.add(int(_rid))
        for _cal in (selected_period_snapshot.get("shift_calendars") or {}).values():
            if isinstance(_cal, dict):
                for _row in _cal.get("blocked_intervals") or []:
                    if isinstance(_row, dict) and _row.get("id") is not None:
                        _rid = _row["id"]
                        if isinstance(_rid, int) or (isinstance(_rid, str) and _rid.isdigit()):
                            _pub_slot_ids.add(int(_rid))
    if _pub_slot_ids:
        _pub_ts_rows = (
            await db.execute(
                select(TimeSlot).where(
                    TimeSlot.institution_id == institution_id,
                    TimeSlot.id.in_(sorted(_pub_slot_ids)),
                )
            )
        ).scalars().all()
    else:
        _pub_ts_rows = (
            await db.execute(
                select(TimeSlot).where(
                    TimeSlot.institution_id == institution_id,
                    TimeSlot.academic_year_id == candidate_academic_year_id,
                    TimeSlot.shift_code.in_(sorted(snapshot_shifts)),
                )
            )
        ).scalars().all()
    _pub_time_slots = [
        {
            "day": str(ts.day),
            "period": int(ts.period) if ts.period is not None else None,
            "start_time": ts.start_time.strftime("%H:%M:%S") if ts.start_time else None,
            "end_time": ts.end_time.strftime("%H:%M:%S") if ts.end_time else None,
            "is_blocked": bool(ts.is_blocked),
            "shift_id": str(getattr(ts, "shift_code", "") or "REGULAR").strip().upper(),
        }
        for ts in _pub_ts_rows
    ]
    _pub_use_dynamic = bool(_pub_time_slots) and (
        any(str(ts.get("day") or "").upper() == "SUN" for ts in _pub_time_slots)
        or any(int(ts.get("period") or 0) > 8 for ts in _pub_time_slots)
        or len({str(ts.get("day") or "").upper() for ts in _pub_time_slots}) != 6
        or any(str(ts.get("shift_id") or "") not in {"", "REGULAR"} for ts in _pub_time_slots)
    )
    publication_matrix = ConflictChecker(
        allow_dynamic_calendar=_pub_use_dynamic,
        time_slots=_pub_time_slots if _pub_use_dynamic else None,
    ).generate_constraint_satisfaction_matrix(
        validation_entries,
        demand_ledger=demand_report,
        context={
            "approved_policy_snapshot": approved_policy_snapshot,
            "time_slots": _pub_time_slots if _pub_use_dynamic else None,
            "allow_dynamic_calendar": _pub_use_dynamic,
            "section_years_by_id": {
                int(row.id): int(row.year_level)
                for row in section_rows
                if row.year_level is not None
            },
            "section_ids_by_name": {
                str(row.name): int(row.id)
                for row in section_rows
            },
            "credits_source_manifest": topic_coverage.get("credits_source_manifest"),
            "relief_source_manifest": topic_coverage.get("relief_source_manifest"),
        },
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
    # Drafts derived from a timetable must resolve coordinates against that
    # version's immutable calendar snapshot, never whichever tenant slot row
    # happened to be loaded last. Initial legacy imports retain global REGULAR.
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
        slot_key = _slot_key(entry, maps)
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
                    "institution_id": institution_id,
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

    from app.models.academic_year import AcademicYear
    source = None
    if source_version_id is not None:
        source_stmt = select(TimetableVersion).where(
            TimetableVersion.id == source_version_id,
            TimetableVersion.institution_id == institution_id,
        )
        source = (await db.execute(source_stmt)).scalar_one_or_none()
        if source is None:
            await db.rollback()
            raise ValueError("Source timetable version is unavailable in the authenticated tenant.")
        target_academic_year_id = int(source.academic_year_id)
    else:
        target_academic_year_id = int(selected_period_snapshot["academic_year_id"])
        year_exists = await db.scalar(select(AcademicYear.id).where(
            AcademicYear.institution_id == institution_id,
            AcademicYear.id == target_academic_year_id,
        ).limit(1))
        if year_exists is None:
            await db.rollback()
            raise ValueError("Refusing to publish: selected calendar academic year is unavailable in this tenant.")
    if canonical_snapshot is not None:
        if source is None:
            await db.rollback()
            raise ValueError("Canonical session draft requires an existing source timetable version in this tenant.")
        if any(session.academic_year_id != int(source.academic_year_id) for session in canonical_snapshot.sessions):
            await db.rollback()
            raise ValueError("Canonical session academic year differs from the source timetable version.")
        section_binding_by_id = {
            binding.section_id: binding for binding in canonical_snapshot.entity_bindings.sections
        }
        for session in canonical_snapshot.sessions:
            for section_id in session.participating_section_ids:
                binding = section_binding_by_id.get(section_id)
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
        academic_year_id=target_academic_year_id,
        version_label=version_label,
        is_current=False,
        solver_run_id=int(solver_run_id) if solver_run_id is not None else None,
        source="agent",
        period_config_snapshot=selected_period_snapshot,
        notes=notes or f"Published by agent session {session_id}",
        constraint_config_snapshot={
            "approved_policy_sha256": approved_policy_snapshot.policy_sha256,
            "approved_policy_provenance": approved_policy_snapshot.provenance,
            "institution_id": int(institution_id),
            "academic_year_id": policy_year_id,
            **({"publication_candidate_sha256": candidate_sha256}
               if candidate_sha256 is not None else {}),
        },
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
        slot_key = _slot_key(entry, maps)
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
        # P06 joins the logical solve outcome to the version in this same
        # transaction. A worker crash after commit can therefore be reconciled
        # from the database without creating a second version.
        from app.services.solve_job_context import current_solve_job_attempt, current_solve_job_id
        solve_job_id = current_solve_job_id()
        if solve_job_id:
            from datetime import datetime, timezone
            from app.models.solve_job import SolveJob, SolveJobEvent
            job = (await db.execute(select(SolveJob).where(
                SolveJob.id == solve_job_id,
                SolveJob.institution_id == institution_id,
            ).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
            if job is None:
                raise ValueError("Durable solve job is unavailable for version commit")
            expected_attempt = current_solve_job_attempt()
            from app.services.durable_solve_jobs import assert_current_attempt
            assert_current_attempt(job, expected_attempt,
                                   allowed_states={"running", "candidate", "validating"})
            if job.cancel_requested:
                raise ValueError("Durable solve job was cancelled before version commit")
            if str(job.status) not in {"running", "candidate", "validating"}:
                raise ValueError("Durable solve job is not in a persistable lifecycle state")
            new_version.solver_run_id = job.solver_run_id
            job.status = "draft"
            job.committed_version_id = committed_version_id
            job.outcome_json = {
                "persistence_status": "COMMITTED", "publication_status": "DRAFT",
                "version_id": committed_version_id, "entries_written": written,
            }
            job.completed_at = datetime.now(timezone.utc)
            job.updated_at = datetime.now(timezone.utc)
            job.lease_expires_at = None
            job.event_sequence += 1
            db.add(SolveJobEvent(
                institution_id=institution_id, job_id=solve_job_id,
                sequence=job.event_sequence, event_type="draft", status="draft",
                payload={"version_id": committed_version_id, "solver_run_id": job.solver_run_id},
                created_at=datetime.now(timezone.utc),
            ))
        await db.commit()
    except Exception:
        await db.rollback()
        # A database may have committed successfully even when the client lost
        # the acknowledgement. The stable run ID and candidate digest let us
        # distinguish that case from a rollback without claiming an unconfirmed
        # version or creating a duplicate on retry.
        if solver_run_id is not None and candidate_sha256 is not None:
            try:
                recovered = await _recover_committed_solver_run_version(
                    institution_id=institution_id,
                    solver_run_id=solver_run_id,
                    candidate_sha256=candidate_sha256,
                    expected_entries=len(entries),
                )
                if recovered is not None:
                    return recovered
            except Exception:
                # Preserve the original transaction error when recovery itself
                # cannot establish the committed outcome.
                logger.exception("Could not confirm solver-run commit after acknowledgement failure")
        raise
    warnings = []
    try:
        await RedisCacheManager.invalidate_version_cache(
            committed_version_id, institution_id=institution_id
        )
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
    expected_version_token: int,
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

    if type(expected_version_token) is not int or expected_version_token < 1:
        raise ValueError("A positive expected_version_token is required")

    from app.core.tenant_context import current_institution_id
    tenant_id = (getattr(db, "info", {}) or {}).get("institution_id") or current_institution_id()
    if type(tenant_id) is not int or tenant_id < 1:
        raise ValueError("Authenticated institution context is required for faculty assignment.")

    # Read the immutable version key first, then serialize every read/check/write
    # on this version. Re-read and lock the row only after taking the version lock.
    version_id = (
        await db.execute(
            select(TimetableEntry.timetable_version_id)
            .where(
                TimetableEntry.institution_id == tenant_id,
                TimetableEntry.id == entry_id,
            )
        )
    ).scalar_one_or_none()
    if version_id is None:
        raise ValueError(f"Timetable entry {entry_id} not found")
    from app.services.advisory_lock_manager import AdvisoryLockManager
    await AdvisoryLockManager.acquire_version_lock_now(db, version_id)
    row = (
        await db.execute(
            select(TimetableEntry)
            .where(
                TimetableEntry.institution_id == tenant_id,
                TimetableEntry.id == entry_id,
                TimetableEntry.timetable_version_id == version_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise ValueError(f"Timetable entry {entry_id} not found")
    if row.version_token != expected_version_token:
        raise ValueError(
            f"OCC Conflict on entry {entry_id}: expected version token {expected_version_token}, "
            f"current token is {row.version_token}."
        )
    from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
    await assert_legacy_mutation_supported(db, int(row.timetable_version_id))

    faculty_rows = (
        await db.execute(select(Faculty).where(
            Faculty.institution_id == tenant_id,
            Faculty.id.in_(faculty_ids),
        ))
    ).scalars().all()
    if len(faculty_rows) != len(set(faculty_ids)):
        missing = sorted(set(faculty_ids) - {int(f.id) for f in faculty_rows})
        raise ValueError(f"Unknown faculty id(s): {missing}")

    names_by_id: Dict[int, str] = {int(f.id): str(f.name) for f in faculty_rows}
    ordered_names = [names_by_id[fid] for fid in faculty_ids]

    current = await TimetableService.get_version_timetable(
        db, version_id=row.timetable_version_id, section_name="ALL", bypass_cache=True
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
                TimetableEntryFaculty.institution_id == tenant_id,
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

    row.version_token = int(row.version_token or 1) + 1
    await ToolRegistry.log_action(
        db,
        session_id,
        "assign_faculty_to_entry",
        {"entry_id": entry_id, "faculty_ids": faculty_ids},
        {"assigned": len(faculty_ids), "faculty": ordered_names,
         "version_token": row.version_token},
        int((time.time() - started) * 1000),
        commit=False,
    )
    await db.commit()
    warnings = await _invalidate_version_cache_after_commit(
        row.timetable_version_id, institution_id=tenant_id
    )
    return {
        "status": "assigned", "entry_id": row.id, "faculty": ordered_names,
        "version_token": row.version_token, "warnings": warnings,
    }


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
    version_id: Optional[int] = None,
    shift_code: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a brand new class slot, refusing any placement that clashes."""
    from app.services.tool_registry import ToolRegistry

    started = time.time()
    if type(version_id) is not int or version_id < 1:
        raise ValueError("A positive timetable version_id is required to create an entry.")
    from app.core.tenant_context import current_institution_id
    institution_id = (db.info.get("institution_id") if db is not None else None) or current_institution_id()
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("Authenticated institution scope is required to create a timetable entry.")
    from app.services.advisory_lock_manager import AdvisoryLockManager
    await AdvisoryLockManager.acquire_version_lock_now(db, version_id)
    from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
    await assert_legacy_mutation_supported(db, version_id)
    maps = await resolve_lookup_maps(
        db, institution_id=institution_id, version_id=version_id
    )

    section_id = maps["sections"].get(normalize_code(section))
    if section_id is None:
        raise ValueError(f"Unknown section: {section}")

    slot_id = maps["slots"].get(_slot_key({
        "section": section,
        "day": day,
        "period": period,
        "shift_code": shift_code,
    }, maps))
    if slot_id is None:
        suffix = f" shift {shift_code}" if shift_code else ""
        raise ValueError(f"Unknown or ambiguous time slot: {day} P{period}{suffix}")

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
        db, version_id=version_id, section_name="ALL", bypass_cache=True
    )
    baseline_entries = current.get("entries", [])
    baseline_violations = ConflictChecker().detect(baseline_entries).total_hard_violations

    proposed = list(baseline_entries) + [
        {
            "id": -1,
            "section": section,
            "day": day.upper()[:3],
            "period": period,
            "shift_code": shift_code or maps.get("section_shift_by_id", {}).get(int(section_id)),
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
        commit=False,
    )
    await db.commit()
    warnings = await _invalidate_version_cache_after_commit(
        version_id, institution_id=institution_id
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
        "warnings": warnings,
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
    from app.core.tenant_context import current_institution_id
    institution_id = (db.info.get("institution_id") if db is not None else None) or current_institution_id()
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("Authenticated institution scope is required to delete a timetable entry.")

    # Resolve the version under the authenticated tenant first, then serialize
    # every schedule-wide validation/mutation on that version. Re-read and row
    # lock only after acquiring the version lock, following repair/assignment.
    version_id = (await db.execute(
        select(TimetableEntry.timetable_version_id).where(
            TimetableEntry.id == entry_id,
            TimetableEntry.institution_id == institution_id,
        )
    )).scalar_one_or_none()
    if version_id is None:
        raise ValueError(f"Timetable entry {entry_id} not found")
    from app.services.advisory_lock_manager import AdvisoryLockManager
    await AdvisoryLockManager.acquire_version_lock_now(db, version_id)

    row = (await db.execute(
        select(TimetableEntry).where(
            TimetableEntry.id == entry_id,
            TimetableEntry.timetable_version_id == version_id,
            TimetableEntry.institution_id == institution_id,
        ).order_by(TimetableEntry.id.asc()).with_for_update()
    )).scalar_one_or_none()
    if row is None:
        raise ValueError(f"Timetable entry {entry_id} not found")

    from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
    await assert_legacy_mutation_supported(db, version_id)

    # Clean up associated faculty records first
    existing_facs = (
        await db.execute(
            select(TimetableEntryFaculty).where(
                TimetableEntryFaculty.timetable_entry_id == row.id,
                TimetableEntryFaculty.institution_id == institution_id,
            ).order_by(TimetableEntryFaculty.id.asc()).with_for_update()
        )
    ).scalars().all()
    for ef in existing_facs:
        await db.delete(ef)
    await db.delete(row)
    await ToolRegistry.log_action(
        db,
        session_id,
        "delete_timetable_entry",
        {"entry_id": entry_id, "version_id": version_id, "reason": reason},
        {"status": "deleted", "entry_id": entry_id},
        int((time.time() - started) * 1000),
        commit=False,
    )
    await db.commit()
    warnings = await _invalidate_version_cache_after_commit(
        version_id, institution_id=institution_id
    )
    return {"status": "deleted", "entry_id": entry_id, "version_id": version_id, "warnings": warnings}

