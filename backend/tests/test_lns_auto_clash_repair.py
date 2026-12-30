"""Regression tests for CPSATSolver.solve_local_repair auto-clash detection."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig


def _rooms():
    return [
        {"id": 1, "code": "R-101", "room_type": "classroom", "capacity": 60},
        {"id": 2, "code": "R-102", "room_type": "classroom", "capacity": 60},
        {"id": 3, "code": "R-103", "room_type": "classroom", "capacity": 60},
    ]


def _val_ctx(entries, rooms, days=("SUN", "MON", "TUE", "WED", "THU"), periods=7):
    sec_ids = [str(e["section"]) for e in entries]
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=1,
        as_of=date(2026, 11, 16),
        policies={
            "COUNSELLING": {"version_id": 1, "parameters": {"applicable": False, "not_applicable_reason": "No counselling."}},
            "YEAR3_SL": {"version_id": 2, "parameters": {"applicable": False, "not_applicable_reason": "Synthetic."}},
            "YEAR4_SL": {"version_id": 3, "parameters": {"applicable": False, "not_applicable_reason": "Synthetic."}},
            "CREDITS": {"version_id": 4, "parameters": {"applicable": False, "not_applicable_reason": "Explicit demand."}},
            "LIBRARY": {"version_id": 5, "parameters": {"required_periods_by_section": {s: 0 for s in sec_ids}, "allowed_days": list(days), "allowed_periods": list(range(1, periods + 1))}},
            "SAT_P8": {"version_id": 6, "parameters": {"blocked": False, "day": "SAT", "period": 8}},
            "LAB_SPAN": {"version_id": 7, "parameters": {"max_continuous_periods": 2}},
            "WEEKLY_QUOTAS": {"version_id": 8, "parameters": {"periods_by_section": {s: 1 for s in sec_ids}}},
            "MINORS": {"version_id": 9, "parameters": {"applicable": False, "not_applicable_reason": "No minors."}},
            "GPU_ROOMS": {"version_id": 10, "parameters": {"applicable": False, "not_applicable_reason": "No GPU."}},
            "TAS": {"version_id": 11, "parameters": {"required_joint_sessions": [], "not_applicable_reason": "Single."}},
            "RELIEF": {"version_id": 12, "parameters": {"applicable": False, "not_applicable_reason": "No relief."}},
            "BELL_TIMES": {
                "version_id": 13,
                "parameters": {
                    "working_days": list(days),
                    "daily_periods": periods,
                    "periods": [{"day": d, "period": p} for d in days for p in range(1, periods + 1)],
                },
            },
        },
        policy_sha256="synthetic-lns-policy-digest",
    )
    time_slots = [
        {"id": f"{d}-{p}", "day": d, "period": p, "is_blocked": False}
        for d in days for p in range(1, periods + 1)
    ]
    return {
        "institution_id": 1,
        "academic_year_id": 1,
        "approved_policy_snapshot": snapshot,
        "rooms": rooms,
        "sections": [
            {"id": e["section"], "name": e["section"], "student_count": e.get("student_count", 50)}
            for e in entries
        ],
        "section_subjects": [
            {"section_id": e["section"], "subject_code": e["subject"], "subject_type": e["subject_type"], "total_slots_needed": 1}
            for e in entries
        ],
        "required_demand": {(e["section"], e["subject"], e["subject_type"]): 1 for e in entries},
        "time_slots": time_slots,
        "operating_days": list(days),
        "max_period": periods,
    }


def test_auto_detects_and_repairs_general_clashes_without_explicit_target():
    entries = [
        {"id": 1, "institution_id": 1, "section": "SEC-A", "subject": "CS101", "subject_type": "L", "day": "MON", "period": 1, "room": "R-101", "faculty": "Dr. A", "student_count": 50},
        {"id": 2, "institution_id": 1, "section": "SEC-B", "subject": "CS102", "subject_type": "L", "day": "MON", "period": 1, "room": "R-101", "faculty": "Dr. B", "student_count": 50},
        {"id": 3, "institution_id": 1, "section": "SEC-C", "subject": "CS103", "subject_type": "L", "day": "MON", "period": 1, "room": "R-101", "faculty": "Dr. C", "student_count": 50},
    ]
    checker = ConflictChecker(operating_days=["SUN", "MON", "TUE", "WED", "THU"], max_period=7, allow_dynamic_calendar=True)
    before = checker.detect(entries)
    assert before.total_hard_violations > 0

    rooms = _rooms()
    ctx = _val_ctx(entries, rooms)
    solver = CPSATSolver(SolverConfig(algorithm="CP-SAT", timeout_seconds=10, use_hierarchical=False, allow_dynamic_calendar=True, inject_institutional_slots=False))
    res = solver.solve_local_repair(
        current_entries=entries,
        available_rooms=rooms,
        priority_level="BALANCED",
        time_slots=ctx["time_slots"],
        validation_context=ctx,
    )

    assert res["moved_count"] >= 2
    assert res["unrepaired_count"] == 0
    # Without authoritative RepairInputs/approved policy snapshot, repair fails closed as NOT_EVALUATED.
    assert res["validation_status"] == "NOT_EVALUATED"
    assert res["repair_accepted"] is False
    after = checker.detect(res["entries"])
    assert after.total_hard_violations == 0
    assert res["entries"][0]["room"] == "R-101"  # unaffected anchor preserved


def test_clean_schedule_leaves_entries_untouched():
    entries = [
        {"id": 1, "institution_id": 1, "section": "SEC-A", "subject": "CS101", "subject_type": "L", "day": "MON", "period": 1, "room": "R-101", "faculty": "Dr. A", "student_count": 50},
        {"id": 2, "institution_id": 1, "section": "SEC-B", "subject": "CS102", "subject_type": "L", "day": "MON", "period": 1, "room": "R-102", "faculty": "Dr. B", "student_count": 50},
    ]
    rooms = _rooms()
    ctx = _val_ctx(entries, rooms)
    solver = CPSATSolver(SolverConfig(algorithm="CP-SAT", timeout_seconds=10, use_hierarchical=False, allow_dynamic_calendar=True, inject_institutional_slots=False))
    res = solver.solve_local_repair(
        current_entries=entries,
        available_rooms=rooms,
        time_slots=ctx["time_slots"],
        validation_context=ctx,
    )
    assert res["moved_count"] == 0
    assert res["unrepaired_count"] == 0
    assert res["validation_status"] == "NOT_EVALUATED"
    assert res["repair_accepted"] is False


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
