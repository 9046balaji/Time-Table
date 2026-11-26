"""Keep solver execution telemetry separate from hard-rule acceptance metrics."""
from __future__ import annotations

from typing import Any, Dict


def _demand_issue_count(report: Dict[str, Any]) -> int:
    return sum(int(report.get(key) or 0) for key in (
        "total_unscheduled_periods", "total_excess_periods",
        "total_unmapped_periods", "total_duplicate_periods",
        "unexplained_demand_reductions",
    ))


def apply_canonical_demand_metrics(result: Dict[str, Any], demand_report: Any) -> None:
    """Replace the solver's aggregate with canonical, non-duplicated metrics.

    Some solver paths already include demand deficits and failed stages in the
    legacy ``hard_violations`` total. Preserve that input as
    ``solver_reported_issue_count`` and expose its residual separately. The
    public hard-violation count is then rebuilt from exact demand and the
    independent checker result, which is applied once that checker runs.
    """
    previous_report = result.get("demand_report") or {}
    previous_demand_issues = _demand_issue_count(previous_report)
    solver_reported_issue_count = int(result.get("hard_violations") or 0)
    failed_stages = int(result.get("failed_stages") or 0)

    unscheduled = int(demand_report.total_unscheduled_periods)
    excess = int(demand_report.total_excess_periods)
    unmapped = int(demand_report.total_unmapped_periods)
    duplicates = int(demand_report.total_duplicate_periods)
    reductions = int(getattr(demand_report, "unexplained_demand_reductions", 0) or 0)
    demand_issues = unscheduled + excess + unmapped + duplicates + reductions

    result["solver_reported_issue_count"] = solver_reported_issue_count
    result["solver_non_demand_findings"] = max(
        0, solver_reported_issue_count - previous_demand_issues - failed_stages,
    )
    result["failed_solver_stages"] = failed_stages
    result["demand_unscheduled_periods"] = unscheduled
    result["demand_integrity_violations"] = excess + unmapped + duplicates + reductions
    result["conflict_checker_hard_violations"] = 0
    result["hard_constraint_violations"] = demand_issues
    result["hard_violations"] = demand_issues
    result["demand_report"] = demand_report.to_dict()


def apply_independent_hard_constraint_count(result: Dict[str, Any], count: int) -> None:
    """Add conflict-checker findings to exact demand failures exactly once."""
    hard_constraints = max(0, count)
    demand_issues = int(result.get("demand_unscheduled_periods") or 0) + int(
        result.get("demand_integrity_violations") or 0
    )
    result["conflict_checker_hard_violations"] = hard_constraints
    result["hard_constraint_violations"] = hard_constraints + demand_issues
    result["hard_violations"] = hard_constraints + demand_issues
