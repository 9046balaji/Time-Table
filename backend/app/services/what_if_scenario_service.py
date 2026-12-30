"""Execution and independent validation for room availability what-if runs."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.room import Room
from app.models.section import Section
from app.models.timetable import TimetableVersion
from app.services.durable_solve_jobs import canonical_hash


def _preview_status(screen_passed, gate):
    if not screen_passed or gate.get("status") == "REJECTED":
        return "REJECTED", "FAIL"
    if gate.get("status") != "VALIDATED":
        return "NOT_EVALUATED", "NOT_EVALUATED"
    return "PREVIEW", "PASS"


async def execute_room_unavailable(
    db: AsyncSession,
    *,
    institution_id: int,
    snapshot: dict[str, Any],
    cancel_check,
) -> dict[str, Any]:
    """Run local repair against one immutable version snapshot; never persist timetable rows."""
    from app.services.timetable_service import TimetableService
    from backend.solver.conflict_checker import ConflictChecker
    from backend.solver.csat_solver import CPSATSolver

    version_id = int(snapshot["baseline_version_id"])
    room_id = int(snapshot["disruption"]["target_id"])
    version = (await db.execute(select(TimetableVersion).where(
        TimetableVersion.id == version_id,
        TimetableVersion.institution_id == institution_id,
    ))).scalar_one_or_none()
    room = (await db.execute(select(Room).where(
        Room.id == room_id,
        Room.institution_id == institution_id,
    ))).scalar_one_or_none()
    if version is None or room is None:
        raise ValueError("Baseline or room target is no longer available in this institution")

    baseline = await TimetableService.get_version_timetable(
        db, version_id=version_id, section_name="ALL", bypass_cache=True,
    )
    current_entries = baseline.get("entries") or []
    if int(baseline.get("version_id") or 0) != version_id or not current_entries:
        raise ValueError("The selected baseline version could not be loaded")
    baseline_sha256 = canonical_hash(current_entries)
    if baseline_sha256 != snapshot.get("baseline_sha256"):
        raise ValueError("Baseline timetable changed after this scenario was queued")
    if not any(int(row.get("room_id") or 0) == room_id
               or str(row.get("room") or "").strip().casefold() == str(room.code).strip().casefold()
               for row in current_entries):
        raise ValueError("The selected room is no longer assigned in the baseline")
    if await cancel_check():
        return {"status": "CANCELLED"}

    all_rooms = (await db.execute(select(Room).where(
        Room.institution_id == institution_id,
    ).order_by(Room.id))).scalars().all()
    rooms = [item for item in all_rooms if item.is_available]
    sections = (await db.execute(select(Section).where(
        Section.institution_id == institution_id,
    ))).scalars().all()
    room_by_id = {int(item.id): item for item in all_rooms}
    section_by_id = {int(item.id): item for item in sections}
    for entry in current_entries:
        entry_room = room_by_id.get(int(entry.get("room_id") or 0))
        entry_section = section_by_id.get(int(entry.get("section_id") or 0))
        if entry_room:
            entry["room_type"] = entry_room.room_type
            entry["room_capacity"] = int(entry_room.capacity or 0)
        if entry_section:
            entry["student_count"] = int(entry_section.strength or 0)
        entry["subject_type"] = str(entry.get("entry_type") or "L")
    available_rooms = [{
        "id": int(item.id), "code": str(item.code), "room_type": str(item.room_type or "classroom"),
        "capacity": int(item.capacity or 0), "gpu_capable": bool(item.gpu_capable),
    } for item in rooms]
    started_at = datetime.now(timezone.utc)
    from time import monotonic
    from app.services.repair_inputs import load_repair_inputs
    inputs = await load_repair_inputs(db, version_id, current_entries, available_rooms,
                                      deadline=monotonic() + 4.0, unavailable_rooms=[room.code])
    solver = CPSATSolver()
    candidate = await asyncio.to_thread(
        solver.solve_local_repair,
        current_entries=current_entries,
        available_rooms=available_rooms,
        disrupted_room_code=str(room.code),
        time_slots=inputs.time_slots if inputs else None,
        validation_context=inputs.acceptance_context if inputs else None,
    )
    if await cancel_check():
        return {"status": "CANCELLED"}

    candidate_entries = candidate.get("entries")
    if not isinstance(candidate_entries, list) or len(candidate_entries) != len(current_entries):
        raise ValueError("Local repair returned an incomplete candidate")
    if [row.get("id") for row in candidate_entries] != [row.get("id") for row in current_entries]:
        raise ValueError("Local repair changed baseline entry identity or ordering")
    for entry in candidate_entries:
        entry_room = room_by_id.get(int(entry.get("room_id") or 0))
        entry_section = section_by_id.get(int(entry.get("section_id") or 0))
        if entry_room:
            entry["room_type"] = entry_room.room_type
            entry["room_capacity"] = int(entry_room.capacity or 0)
        if entry_section:
            entry["student_count"] = int(entry_section.strength or 0)
        entry["subject_type"] = str(entry.get("entry_type") or "L")
    checker = ConflictChecker()
    baseline_report = checker.detect(current_entries, check_extended_rules=True)
    candidate_report = checker.detect(candidate_entries, check_extended_rules=True)
    baseline_hard = int(getattr(baseline_report, "total_hard_violations", 0) or 0) + int(
        getattr(baseline_report, "room_type_clashes", 0) or 0
    )
    candidate_hard = int(getattr(candidate_report, "total_hard_violations", 0) or 0) + int(
        getattr(candidate_report, "room_type_clashes", 0) or 0
    )

    moved = []
    affected_target_count = 0
    unresolved_target_count = 0
    disabled_room_assignments = 0
    for before, after in zip(current_entries, candidate_entries):
        after_room_all = str(after.get("room") or after.get("room_code") or "").strip()
        if (int(after.get("room_id") or 0) == room_id
                or after_room_all.casefold() == str(room.code).strip().casefold()):
            disabled_room_assignments += 1
        before_room_id = int(before.get("room_id") or 0)
        before_room = str(before.get("room") or "").strip()
        if before_room_id != room_id and before_room.casefold() != str(room.code).strip().casefold():
            continue
        affected_target_count += 1
        after_room = str(after.get("room") or after.get("room_code") or "").strip()
        if not after_room or after_room.casefold() == str(room.code).strip().casefold():
            unresolved_target_count += 1
            continue
        moved.append({
            "entry_id": int(before.get("id") or 0),
            "section": str(before.get("section") or ""),
            "subject": str(before.get("subject") or ""),
            "from_room": str(room.code),
            "to_room": after_room,
            "from_day": str(before.get("day") or ""),
            "from_period": int(before.get("period") or 0),
            "to_day": str(after.get("day") or ""),
            "to_period": int(after.get("period") or 0),
        })

    checker_unmeasured = (
        int(getattr(candidate_report, "capacity_unevaluated_items", 0) or 0)
        + int(getattr(candidate_report, "candidate_coordinate_unevaluated_items", 0) or 0)
        + int(getattr(candidate_report, "custom_rule_unevaluated_items", 0) or 0)
    )
    accepted = (
        candidate_hard == 0 and checker_unmeasured == 0
        and unresolved_target_count == 0 and disabled_room_assignments == 0
        and affected_target_count > 0
    )
    gate = inputs.check(current_entries, candidate_entries) if inputs else {"status": "NOT_EVALUATED"}
    candidate_status, validation_status = _preview_status(accepted, gate)
    outcome = {
        "accepted": False,
        "preview_only": True,
        "repair_validation": gate,
        "result_kind": "what_if_room_unavailable",
        "scenario_name": str(snapshot.get("scenario_name") or "Room availability scenario"),
        "baseline_version_id": version_id,
        "baseline_version_label": str(version.version_label),
        "disruption": {"kind": "room_unavailable", "target_id": room_id, "target_code": str(room.code)},
        "candidate_status": candidate_status,
        "validation_status": validation_status,
        "validation": {
            "checker": "ConflictChecker",
            "check_extended_rules": True,
            "scope": "Preview only. See repair_validation for the independent version-bound gate.",
            "baseline_hard_violations": baseline_hard,
            "candidate_hard_violations": candidate_hard,
            "candidate_unmeasured_items": checker_unmeasured,
            "unresolved_target_entries": unresolved_target_count,
            "assignments_to_disabled_room": disabled_room_assignments,
            "hard_violation_semantics": "rule-level counts; not deduplicated",
        },
        "metrics_status": "MEASURED",
        "baseline_metrics": {"entry_count": len(current_entries), "hard_violations": baseline_hard},
        "candidate_metrics": {"entry_count": len(candidate_entries), "hard_violations": candidate_hard},
        "diff": {
            "target_entries": affected_target_count,
            "relocated_entries": len(moved),
            "unresolved_entries": unresolved_target_count,
            "moves": moved,
        },
        "solver": {
            "algorithm": "CPSATSolver.solve_local_repair",
            "runtime_seconds": float(candidate.get("runtime_seconds") or 0),
            "reported_status": str(candidate.get("status") or "UNKNOWN"),
        },
        "baseline_sha256": baseline_sha256,
        "persistence_status": "NOT_ATTEMPTED",
        "publishable": False,
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
    return {"status": "COMPLETED", "outcome": outcome, "started_at": started_at,
            "baseline_sha256": baseline_sha256, "evidence_status": "validated" if validation_status == "PASS" else "rejected",
            "result_sha256": canonical_hash(outcome)}
