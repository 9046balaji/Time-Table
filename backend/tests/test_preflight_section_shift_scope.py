import pytest

from backend.solver.csat_solver import CPSATSolver, SolverConfig


@pytest.mark.no_db
@pytest.mark.parametrize("shift_source", ["section", "profile", "record_profile"])
def test_solver_preflight_rejects_demand_when_explicit_section_shift_has_no_calendar(shift_source):
    section = {"id": 7, "name": "Y2-A", "student_count": 60}
    section_profiles = None
    if shift_source == "section":
        section["shift_code"] = "MORNING"
    elif shift_source == "record_profile":
        section["id"] = "Y2-A"
        section["section_record_id"] = 7
        section_profiles = {7: {"shift_code": "MORNING"}}
    else:
        section_profiles = {7: {"shift_code": "MORNING"}}

    solver = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False))
    try:
        result = solver.solve(
            sections=[section],
            section_subjects=[{
                "section_id": section["id"],
                "subject_id": 11,
                "subject_code": "CS201",
                "subject_name": "Algorithms",
                "subject_type": "L",
                "total_slots_needed": 1,
                "faculty_name": "Faculty A",
            }],
            rooms=[{"id": 21, "code": "R1", "room_type": "classroom", "capacity": 60}],
            # The calendar has one usable slot, but it belongs to EVENING.
            time_slots=[{
                "id": "evening-mon-p1",
                "day": "MON",
                "period": 1,
                "shift_id": "EVENING",
                "start_time": "17:00",
                "end_time": "17:50",
                "is_blocked": False,
            }],
            section_profiles=section_profiles,
            allow_dynamic_calendar=True,
        )
    except ValueError as exc:
        assert "no matching calendar topology" in str(exc)
        return

    assert result["status"] == "INFEASIBLE"
    blocker = next(
        item for item in result["preflight_blockers"]
        if item["proof_code"] == "SECTION_DEMAND_EXCEEDS_WEEKLY_SLOTS"
    )
    assert blocker["required_slots"] == 1
    assert blocker["available_slots"] == 0
    assert blocker["shift_code"] == "MORNING"
