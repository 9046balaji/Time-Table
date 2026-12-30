"""Regression tests for ISSUE-03: HC-14 LIBRARY policy applicability semantics."""
from datetime import date

from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot
from backend.solver.conflict_checker import ConflictChecker


def _base_context(library_policy):
    policies = {
        "WEEKLY_QUOTAS": {"parameters": {"periods_by_section": {"101": 2}}},
        "LAB_SPAN": {"parameters": {"applicable": False, "not_applicable_reason": "No labs"}},
        "SAT_P8": {"parameters": {"applicable": False, "not_applicable_reason": "No Sat P8"}},
        "MINORS": {"parameters": {"applicable": False, "not_applicable_reason": "No minors"}},
        "TAS": {"parameters": {"applicable": False, "not_applicable_reason": "No joint cohorts"}},
        "COUNSELLING": {"parameters": {"applicable": False, "not_applicable_reason": "No counselling"}},
        "YEAR3_SL": {"parameters": {"applicable": False, "not_applicable_reason": "No year 3"}},
        "YEAR4_SL": {"parameters": {"applicable": False, "not_applicable_reason": "No year 4"}},
        "GPU_ROOMS": {"parameters": {"applicable": False, "not_applicable_reason": "No GPU rooms"}},
        "CREDITS": {"parameters": {"applicable": False, "not_applicable_reason": "Explicit demand"}},
        "BELL_TIMES": {
            "parameters": {
                "working_days": ["MON", "TUE", "WED", "THU", "FRI"],
                "daily_periods": 6,
                "periods": [{"day": d, "period": p} for d in ["MON", "TUE", "WED", "THU", "FRI"] for p in range(1, 7)],
            }
        },
    }
    if library_policy is not None:
        policies["LIBRARY"] = library_policy
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=1,
        academic_year_id=1,
        as_of=date(2026, 7, 1),
        policies=policies,
        policy_sha256="a" * 64,
    )
    return {
        "institution_id": 1,
        "academic_year_id": 1,
        "section_ids": ["101"],
        "section_years_by_id": {101: 2},
        "sections": [{"id": 101, "name": "CSE-A", "strength": 50}],
        "rooms": [{"id": 1, "code": "R-101", "capacity": 60, "room_type": "classroom"}],
        "faculty": [{"id": 1, "name": "Dr. A", "max_hours_per_week": 18, "max_daily_classes": 4}],
        "approved_policy_snapshot": snapshot,
        "working_days": ["MON", "TUE", "WED", "THU", "FRI"],
        "daily_periods": 6,
    }


def _slot(subject_code="CS101", day="MON", period=1):
    return {
        "institution_id": 1,
        "academic_year_id": 1,
        "section_id": 101,
        "section_record_id": 101,
        "section": "CSE-A",
        "subject_code": subject_code,
        "subject_type": "LIB" if "LIB" in subject_code else "L",
        "faculty_id": 1,
        "faculty": "Dr. A",
        "room_id": 1,
        "room": "R-101",
        "day": day,
        "period": period,
    }


def test_hc14_not_applicable_approved_exemption_passes_matrix():
    ctx = _base_context({"parameters": {"applicable": False, "not_applicable_reason": "No library hours"}})
    slots = [_slot("CS101", "MON", 1), _slot("CS102", "TUE", 2)]
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(slots, context=ctx)
    hc14 = matrix["rules"]["HC-14"]
    assert hc14["status"] == "NOT_APPLICABLE"
    assert hc14["violations_count"] == 0


def test_hc14_missing_policy_is_not_evaluated_and_blocks_matrix():
    ctx = _base_context(None)
    slots = [_slot("CS101", "MON", 1), _slot("CS102", "TUE", 2)]
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(slots, context=ctx)
    hc14 = matrix["rules"]["HC-14"]
    assert hc14["status"] == "NOT_EVALUATED"
    assert matrix["is_valid"] is False


def test_hc14_unapproved_exemption_without_reason_fails():
    ctx = _base_context({"parameters": {"applicable": False}})
    slots = [_slot("CS101", "MON", 1), _slot("CS102", "TUE", 2)]
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(slots, context=ctx)
    hc14 = matrix["rules"]["HC-14"]
    assert hc14["status"] == "FAIL"
    assert matrix["is_valid"] is False


def test_hc14_applicable_library_satisfied_and_violated():
    ctx = _base_context({
        "parameters": {
            "required_periods_by_section": {"101": 1},
            "allowed_days": ["WED"],
            "allowed_periods": [3, 4],
        }
    })
    ok_slots = [_slot("CS101", "MON", 1), _slot("LIB101", "WED", 3)]
    ok_matrix = ConflictChecker().generate_constraint_satisfaction_matrix(ok_slots, context=ctx)
    assert ok_matrix["rules"]["HC-14"]["status"] == "PASS"

    bad_slots = [_slot("CS101", "MON", 1), _slot("LIB101", "MON", 2)]
    bad_matrix = ConflictChecker().generate_constraint_satisfaction_matrix(bad_slots, context=ctx)
    assert bad_matrix["rules"]["HC-14"]["status"] == "FAIL"
