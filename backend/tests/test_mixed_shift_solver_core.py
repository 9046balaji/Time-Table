"""Focused solver checks for calendars whose shifts reuse day/period labels."""

import pytest

from backend.solver.csat_solver import CPSATSolver, SolverConfig


def _solve(sections, slots, *, assignments=None):
    if assignments is None:
        assignments = [
            {
                "section_id": section["id"],
                "subject_id": f"SUB-{section['id']}",
                "subject_code": f"COURSE{section['id']}",
                "subject_type": "L",
                "total_slots_needed": 1,
                "faculty_name": "Shared Faculty",
            }
            for section in sections
        ]
    return CPSATSolver(SolverConfig(
        timeout_seconds=4,
        use_hierarchical=False,
        allow_dynamic_calendar=True,
    )).solve(
        sections=sections,
        section_subjects=assignments,
        rooms=[{"id": 1, "code": "SHARED-ROOM", "room_type": "classroom", "capacity": 60}],
        time_slots=slots,
        blocked_calendar_intervals=[slot for slot in slots if slot.get("period") is None],
        elective_baskets=[],
        room_profiles={},
        section_profiles={},
        subject_profiles={},
        section_batches={},
        warm_start_hints=[],
    )


@pytest.mark.no_db
def test_duplicate_coordinates_keep_each_section_in_its_shift_calendar():
    sections = [
        {"id": 1, "name": "MORNING-A", "year_level": 1, "shift_code": "MORNING", "student_count": 30},
        {"id": 2, "name": "EVENING-A", "year_level": 1, "shift_code": "EVENING", "student_count": 30},
    ]
    slots = [
        {"id": "M-MON-P1", "day": "MON", "period": 1, "shift_id": "MORNING", "start_time": "08:00", "end_time": "09:00"},
        {"id": "E-MON-P1", "day": "MON", "period": 1, "shift_id": "EVENING", "start_time": "14:00", "end_time": "15:00"},
    ]

    result = _solve(sections, slots)

    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    slot_by_section = {entry["section_id"]: entry["time_slot_id"] for entry in result["entries"]}
    assert slot_by_section == {1: "M-MON-P1", 2: "E-MON-P1"}


@pytest.mark.no_db
def test_section_shift_without_a_calendar_fails_closed_before_domain_fallback():
    sections = [
        {"id": 1, "name": "UNCONFIGURED-A", "year_level": 1, "shift_code": "NIGHT", "student_count": 30},
    ]
    slots = [
        {"id": "M-MON-P1", "day": "MON", "period": 1, "shift_id": "MORNING", "start_time": "08:00", "end_time": "09:00"},
        {"id": "E-MON-P1", "day": "MON", "period": 1, "shift_id": "EVENING", "start_time": "14:00", "end_time": "15:00"},
    ]

    with pytest.raises(ValueError, match="no matching calendar topology"):
        _solve(sections, slots)


@pytest.mark.no_db
def test_cross_shift_room_and_faculty_clash_uses_clock_overlap_not_period_number():
    sections = [
        {"id": 1, "name": "MORNING-A", "year_level": 1, "shift_code": "MORNING", "student_count": 30},
        {"id": 2, "name": "EVENING-A", "year_level": 1, "shift_code": "EVENING", "student_count": 30},
    ]
    slots = [
        {"id": "M-MON-P1", "day": "MON", "period": 1, "shift_id": "MORNING", "start_time": "08:30", "end_time": "09:30"},
        {"id": "E-MON-P1", "day": "MON", "period": 1, "shift_id": "EVENING", "start_time": "09:00", "end_time": "10:00"},
    ]

    result = _solve(sections, slots)

    assert result["status"] in {"INFEASIBLE", "PARTIAL"}
    assert len(result["entries"]) <= 1


@pytest.mark.no_db
def test_lab_span_uses_break_topology_of_its_own_shift():
    sections = [
        {"id": 1, "name": "MORNING-LAB", "year_level": 1, "shift_code": "MORNING", "student_count": 30},
    ]
    assignments = [{
        "section_id": 1,
        "subject_id": "LAB-1",
        "subject_code": "LAB101",
        "subject_type": "P",
        "total_slots_needed": 2,
        "continuous_slots": 2,
        "faculty_name": "Lab Faculty",
    }]
    slots = [
        {"id": "M-P1", "day": "MON", "period": 1, "shift_id": "MORNING", "start_time": "09:00", "end_time": "10:00"},
        {"id": "M-BREAK", "day": "MON", "period": None, "shift_id": "MORNING", "is_blocked": True, "slot_label": "MEAL", "start_time": "10:00", "end_time": "10:20"},
        {"id": "M-P2", "day": "MON", "period": 2, "shift_id": "MORNING", "start_time": "10:20", "end_time": "11:20"},
    ]

    result = _solve(sections, slots, assignments=assignments)

    assert result["status"] in {"INFEASIBLE", "PARTIAL"}
    assert len(result["entries"]) < 2

