"""Regression coverage for distinct solver, demand, and checker telemetry."""

from types import SimpleNamespace

from backend.solver.acceptance_metrics import (
    apply_canonical_demand_metrics,
    apply_independent_hard_constraint_count,
)


def test_canonical_demand_does_not_double_count_solver_reported_missing_periods():
    result = {
        # Hierarchical legacy total: 334 missing periods + 14 incomplete stages.
        "hard_violations": 348,
        "failed_stages": 14,
        "demand_report": {
            "total_unscheduled_periods": 334,
            "total_excess_periods": 0,
            "total_unmapped_periods": 0,
            "total_duplicate_periods": 0,
        },
    }
    canonical = SimpleNamespace(
        total_unscheduled_periods=334,
        total_excess_periods=0,
        total_unmapped_periods=0,
        total_duplicate_periods=0,
        total_candidate_assignment_periods=1408,
        total_valid_covered_periods=1408,
        total_exempt_periods=0,
        total_assigned_periods=1408,
        overall_completion_rate=80.8,
        is_complete=False,
        to_dict=lambda: {"total_unscheduled_periods": 334},
    )

    apply_canonical_demand_metrics(result, canonical)
    apply_independent_hard_constraint_count(result, 0)

    assert result["solver_reported_issue_count"] == 348
    assert result["solver_non_demand_findings"] == 0
    assert result["failed_solver_stages"] == 14
    assert result["demand_unscheduled_periods"] == 334
    assert result["demand_integrity_violations"] == 0
    assert result["conflict_checker_hard_violations"] == 0
    assert result["hard_constraint_violations"] == 334
    assert result["hard_violations"] == 334
