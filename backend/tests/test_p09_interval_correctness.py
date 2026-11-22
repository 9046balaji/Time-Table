"""Bounded correctness and parity checks for the opt-in interval formulation."""

import pytest

from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.hybrid_cpsat_solver import HybridCPSATSolver


def _tiny_instance():
    sections = [{"id": 1, "name": "TEST CSE A", "student_count": 40}]
    section_subjects = [{
        "section_id": 1,
        "subject_id": 101,
        "subject_code": "TINY-LECTURE",
        "subject_type": "L",
        "total_slots_needed": 2,
        "faculty_name": "FACULTY-1",
    }]
    rooms = [{"id": 1, "code": "TEST-ROOM", "room_type": "classroom", "capacity": 60}]
    time_slots = [
        {"id": i + 1, "day": day, "period": period, "is_blocked": False}
        for i, (day, period) in enumerate(
            (day, period)
            for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
            for period in range(1, 9)
        )
    ]
    return sections, section_subjects, rooms, time_slots


def _assert_independently_valid(result, sections, rooms):
    assert result.get("is_feasible", result.get("status") in ("OPTIMAL", "FEASIBLE")) is True
    assert result["entries"]
    # The Boolean solver does not include room/section capacity metadata in its
    # result rows. Supply this evidence from the shared synthetic fixture to the
    # independent checker without changing either solver's result contract.
    section_by_id = {str(section["id"]): section for section in sections}
    room_by_id = {str(room["id"]): room for room in rooms}
    independently_checkable_entries = []
    for entry in result["entries"]:
        section = section_by_id[str(entry["section_id"])]
        room = room_by_id[str(entry["room_id"])]
        independently_checkable_entries.append({
            **entry,
            "room_type": room["room_type"],
            "room_capacity": room["capacity"],
            "student_count": section.get("student_count", section.get("strength")),
        })
    report = ConflictChecker().detect(independently_checkable_entries, check_extended_rules=True)
    assert report.total_hard_violations == 0
    assert report.room_clashes == 0
    assert report.faculty_clashes == 0
    assert report.student_clashes == 0
    assert report.capacity_clashes == 0
    assert report.capacity_unevaluated_items == 0


def test_interval_and_boolean_solvers_match_tiny_demand_and_independent_checker():
    sections, section_subjects, rooms, time_slots = _tiny_instance()

    interval = HybridCPSATSolver(timeout_seconds=5).solve(sections, section_subjects, rooms)
    boolean = CPSATSolver(
        config=SolverConfig(algorithm="CP-SAT", timeout_seconds=5, use_hierarchical=False)
    ).solve(sections, section_subjects, rooms, time_slots)

    assert interval["status"] in ("OPTIMAL", "FEASIBLE")
    assert boolean["status"] in ("OPTIMAL", "FEASIBLE")
    assert interval["total_entries"] == boolean["entries_count"] == 2
    assert [entry["subject"] for entry in interval["entries"]] == ["TINY-LECTURE"] * 2
    assert [entry["subject_code"] for entry in boolean["entries"]] == ["TINY-LECTURE"] * 2
    _assert_independently_valid(interval, sections, rooms)
    _assert_independently_valid(boolean, sections, rooms)


def test_zero_demand_is_a_noop_even_without_rooms():
    result = HybridCPSATSolver(timeout_seconds=5).solve(
        [{"id": 1, "name": "TEST CSE A"}],
        [{"section_id": 1, "subject_id": 101, "total_slots_needed": 0}],
        [],
    )

    assert result["status"] in ("OPTIMAL", "FEASIBLE")
    assert result["tasks_count"] == 0
    assert result["total_entries"] == 0


@pytest.mark.parametrize("demand", [1, 3])
def test_interval_rejects_demand_not_divisible_by_continuous_duration(demand):
    with pytest.raises(ValueError, match="not divisible"):
        HybridCPSATSolver(timeout_seconds=5).solve(
            [{"id": 1, "name": "TEST CSE A"}],
            [{
                "section_id": 1,
                "subject_id": 101,
                "subject_type": "P",
                "continuous_slots": 2,
                "total_slots_needed": demand,
            }],
            [{"id": 1, "code": "LAB-1", "room_type": "lab", "capacity": 60}],
        )


def test_interval_rejects_practical_sessions_longer_than_two_periods():
    with pytest.raises(ValueError, match="supported maximum is 2"):
        HybridCPSATSolver(timeout_seconds=5).solve(
            [{"id": 1, "name": "TEST CSE A", "student_count": 40}],
            [{
                "section_id": 1,
                "subject_id": 101,
                "subject_code": "ADVANCED-PROJECT-LAB",
                "subject_type": "P",
                "continuous_slots": 3,
                "total_slots_needed": 3,
            }],
            [{"id": 1, "code": "LAB-1", "room_type": "lab", "capacity": 60}],
        )


def test_interval_advanced_lab_name_does_not_override_two_period_cap():
    result = HybridCPSATSolver(timeout_seconds=5).solve(
        [{"id": 1, "name": "TEST CSE A", "student_count": 40}],
        [{
            "section_id": 1,
            "subject_id": 101,
            "subject_code": "ADVANCED-PROJECT-LAB",
            "subject_type": "P",
            "total_slots_needed": 2,
            "faculty_name": "FACULTY-1",
        }],
        [{"id": 1, "code": "LAB-1", "room_type": "lab", "capacity": 60}],
    )

    assert result["status"] in ("OPTIMAL", "FEASIBLE")
    assert result["total_entries"] == 2
    assert result["entries"][0]["day"] == result["entries"][1]["day"]
    assert abs(result["entries"][0]["period"] - result["entries"][1]["period"]) == 1


def _boolean_lab_instance(demand, periods=None):
    sections = [{"id": 1, "name": "TEST CSE A", "student_count": 20, "year_level": 2}]
    section_subjects = [{
        "section_id": 1, "subject_id": 101, "subject_code": "TINY-LAB",
        "subject_type": "P", "continuous_slots": 2,
        "total_slots_needed": demand, "faculty_name": "FACULTY-1",
    }]
    rooms = [{"id": 1, "code": "LAB-1", "room_type": "lab", "capacity": 40}]
    selected = periods or [(day, period) for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT") for period in range(1, 9)]
    time_slots = [
        {"id": index + 1, "day": day, "period": period, "is_blocked": False}
        for index, (day, period) in enumerate(selected)
    ]
    return sections, section_subjects, rooms, time_slots


def test_boolean_solver_keeps_single_period_lab_at_allowed_start():
    sections, subjects, rooms, slots = _boolean_lab_instance(1)
    result = CPSATSolver(config=SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections, subjects, rooms, slots,
    )
    assert result["entries_count"] == 1
    assert result["entries"][0]["period"] in (1, 3, 4, 6, 7)
    audited = [{**entry, "room_capacity": 40, "student_count": 20} for entry in result["entries"]]
    assert ConflictChecker().detect(audited, check_extended_rules=True).lab_start_period_clashes == 0


def test_boolean_solver_rejects_single_period_lab_at_disallowed_start():
    sections, subjects, rooms, slots = _boolean_lab_instance(1, [("MON", 2)])
    result = CPSATSolver(config=SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections, subjects, rooms, slots,
    )
    assert result["entries_count"] == 0


def test_boolean_solver_returns_two_period_lab_as_consecutive_same_room_session():
    sections, subjects, rooms, slots = _boolean_lab_instance(2)
    result = CPSATSolver(config=SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections, subjects, rooms, slots,
    )
    assert result["entries_count"] == 2
    assert len({entry["room_id"] for entry in result["entries"]}) == 1
    assert len({entry["day"] for entry in result["entries"]}) == 1
    periods = sorted(entry["period"] for entry in result["entries"])
    assert periods[0] in (1, 3, 4, 6, 7)
    assert periods[1] == periods[0] + 1
    audited = [{**entry, "room_capacity": 40, "student_count": 20} for entry in result["entries"]]
    report = ConflictChecker().detect(audited, check_extended_rules=True)
    assert report.lab_start_period_clashes == 0
    assert report.lab_continuity_clashes == 0


def test_boolean_solver_models_odd_lab_demand_as_pair_plus_legal_singleton():
    sections, subjects, rooms, slots = _boolean_lab_instance(3)
    result = CPSATSolver(config=SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        sections, subjects, rooms, slots,
    )
    assert result["entries_count"] == 3
    audited = [{**entry, "room_capacity": 40, "student_count": 20} for entry in result["entries"]]
    report = ConflictChecker().detect(audited, check_extended_rules=True)
    assert report.lab_start_period_clashes == 0
    assert report.lab_continuity_clashes == 0


@pytest.mark.parametrize(
    "subject_type,rooms",
    [
        ("L", []),
        ("P", []),
        ("P", [{"id": 1, "code": "CLASS-1", "room_type": "classroom", "capacity": 60}]),
        ("L", [{"id": 1, "code": "SMALL-1", "room_type": "classroom", "capacity": 20}]),
    ],
)
def test_interval_fails_closed_without_suitable_room(subject_type, rooms):
    with pytest.raises(ValueError, match="No compatible"):
        HybridCPSATSolver(timeout_seconds=5).solve(
            [{"id": 1, "name": "TEST CSE A", "student_count": 40}],
            [{
                "section_id": 1,
                "subject_id": 101,
                "subject_type": subject_type,
                "total_slots_needed": 2 if subject_type == "P" else 1,
                "continuous_slots": 2 if subject_type == "P" else 1,
            }],
            rooms,
        )
