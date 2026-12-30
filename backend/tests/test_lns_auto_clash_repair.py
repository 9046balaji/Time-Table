"""Regression tests for CPSATSolver.solve_local_repair auto-clash detection."""

from __future__ import annotations

from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig


def _rooms():
    return [
        {"id": 1, "code": "R-101", "room_type": "classroom", "capacity": 60},
        {"id": 2, "code": "R-102", "room_type": "classroom", "capacity": 60},
        {"id": 3, "code": "R-103", "room_type": "classroom", "capacity": 60},
    ]


def test_auto_detects_and_repairs_general_clashes_without_explicit_target():
    entries = [
        {"section": "SEC-A", "subject": "CS101", "subject_type": "L", "day": "MON", "period": 1, "room": "R-101", "faculty": "Dr. A", "student_count": 50},
        {"section": "SEC-B", "subject": "CS102", "subject_type": "L", "day": "MON", "period": 1, "room": "R-101", "faculty": "Dr. B", "student_count": 50},
        {"section": "SEC-C", "subject": "CS103", "subject_type": "L", "day": "MON", "period": 1, "room": "R-101", "faculty": "Dr. C", "student_count": 50},
    ]
    checker = ConflictChecker(operating_days=["SUN", "MON", "TUE", "WED", "THU"], max_period=7, allow_dynamic_calendar=True)
    before = checker.detect(entries)
    assert before.total_hard_violations > 0

    solver = CPSATSolver(SolverConfig(algorithm="CP-SAT", timeout_seconds=10, use_hierarchical=False, allow_dynamic_calendar=True, inject_institutional_slots=False))
    res = solver.solve_local_repair(current_entries=entries, available_rooms=_rooms(), priority_level="BALANCED")

    assert res["moved_count"] >= 2
    assert res["unrepaired_count"] == 0
    assert res["status"] == "FEASIBLE"
    assert res["repair_accepted"] is True
    after = checker.detect(res["entries"])
    assert after.total_hard_violations == 0
    assert res["entries"][0]["room"] == "R-101"  # unaffected anchor preserved


def test_clean_schedule_leaves_entries_untouched():
    entries = [
        {"section": "SEC-A", "subject": "CS101", "subject_type": "L", "day": "MON", "period": 1, "room": "R-101", "faculty": "Dr. A", "student_count": 50},
        {"section": "SEC-B", "subject": "CS102", "subject_type": "L", "day": "MON", "period": 1, "room": "R-102", "faculty": "Dr. B", "student_count": 50},
    ]
    solver = CPSATSolver(SolverConfig(algorithm="CP-SAT", timeout_seconds=10, use_hierarchical=False, allow_dynamic_calendar=True, inject_institutional_slots=False))
    res = solver.solve_local_repair(current_entries=entries, available_rooms=_rooms())
    assert res["moved_count"] == 0
    assert res["unrepaired_count"] == 0
    assert res["status"] == "UNCHANGED"
    assert res["repair_accepted"] is True


def test_impossible_repair_reports_partial_not_optimal():
    # Two clashes on the only room, missing student_count so no valid replacement can be assigned
    import copy
    entries = [
        {"section": "SEC-A", "subject": "CS101", "subject_type": "L", "day": "MON", "period": 1, "room": "R-101", "faculty": "Dr. A"},
        {"section": "SEC-B", "subject": "CS102", "subject_type": "L", "day": "MON", "period": 1, "room": "R-101", "faculty": "Dr. B"},
    ]
    orig_snapshot = copy.deepcopy(entries)
    solver = CPSATSolver(SolverConfig(algorithm="CP-SAT", timeout_seconds=5, use_hierarchical=False, allow_dynamic_calendar=True, inject_institutional_slots=False))
    res = solver.solve_local_repair(current_entries=entries, available_rooms=_rooms()[:1])
    assert res["unrepaired_count"] == 1
    assert res["status"] == "PARTIAL"
    assert res["repair_accepted"] is False
    assert entries == orig_snapshot  # rejected candidate must not mutate original input
