"""V11 acceptance tests for NEW-100 (least-privilege institution metadata update) and ConflictChecker room_capacity parity."""

from __future__ import annotations

import pytest

from solver.conflict_checker import ConflictChecker
from solver.independent_reference_validator import validate_schedule_independently


def test_conflict_checker_derives_omitted_room_capacity_and_section_strength():
    """Both ConflictChecker and independent_reference_validator must catch capacity overflow when omitted on entry."""
    rooms = [{"id": 1, "code": "R101", "capacity": 30, "room_type": "CLASSROOM"}]
    sections = [{"id": 10, "name": "SEC-A", "strength": 55}]
    time_slots = [{"id": 1, "day": "MON", "period": 1, "start_time": "09:00", "end_time": "10:00"}]
    entries = [
        {
            "section_id": 10,
            "section": "SEC-A",
            "subject_code": "CS101",
            "subject": "CS101",
            "subject_type": "L",
            "faculty_id": 1,
            "faculty": "Dr. A",
            "room_id": 1,
            "room": "R101",
            "room_code": "R101",
            "room_type": "CLASSROOM",
            "day": "MON",
            "period": 1,
            "start_time": "09:00",
            "end_time": "10:00",
            # Deliberately omit room_capacity / capacity / student_count / section_strength
        }
    ]
    indep = validate_schedule_independently(
        entries, sections=sections, rooms=rooms, time_slots=time_slots
    )
    assert indep.valid is False
    assert indep.to_dict()["violation_counts"].get("CAPACITY_EXCEEDED", 0) == 1

    checker = ConflictChecker(time_slots=time_slots)
    dl = {
        "total_unscheduled_periods": 0, "overall_completion_rate": 100.0,
        "total_normalized_demand": 1, "total_assigned_periods": 1,
        "total_required_periods": 1, "total_scheduled_periods": 1,
        "total_excess_periods": 0, "total_unmapped_periods": 0,
        "total_duplicate_periods": 0, "is_complete": True,
    }
    matrix = checker.generate_constraint_satisfaction_matrix(
        entries,
        demand_ledger=dl,
        context={"rooms": rooms, "sections": sections, "time_slots": time_slots},
    )
    hc05 = matrix["rules"]["HC-05"]
    assert hc05["status"] == "FAIL", hc05
    assert hc05["violations_count"] == 1
    assert hc05["evaluated_items_count"] == 1


@pytest.mark.asyncio
async def test_new100_update_institution_sqlite_path_and_validation(async_db_session):
    from fastapi import HTTPException
    from app.models.institution import Institution
    from app.schemas.institution import InstitutionUpdateRequest
    from app.services.institution_service import InstitutionService

    db = async_db_session
    inst_a = Institution(name="Alpha One", short_name="AL1", domain="alpha1.local", country="IN", timezone="UTC", academic_year_start_month=7)
    inst_b = Institution(name="Beta Two", short_name="BT2", domain="beta2.local", country="US", timezone="UTC", academic_year_start_month=8)
    db.add_all([inst_a, inst_b])
    await db.flush()

    updated = await InstitutionService.update_institution(
        db, inst_a.id, InstitutionUpdateRequest(name="Alpha Renamed", timezone="Asia/Kolkata"),
        actor_user_id="admin@alpha1.local",
    )
    assert updated.name == "Alpha Renamed"
    assert updated.timezone == "Asia/Kolkata"
    assert updated.short_name == "AL1"

    with pytest.raises(HTTPException) as dup_exc:
        await InstitutionService.update_institution(
            db, inst_a.id, InstitutionUpdateRequest(domain="BETA2.LOCAL"),
            actor_user_id="admin@alpha1.local",
        )
    assert dup_exc.value.status_code == 409

    with pytest.raises(HTTPException) as nf_exc:
        await InstitutionService.update_institution(
            db, 999999, InstitutionUpdateRequest(name="Ghost"),
            actor_user_id="admin@alpha1.local",
        )
    assert nf_exc.value.status_code == 404
