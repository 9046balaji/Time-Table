import math

from app.api.v1.wizard_solve import _BoundedSolverProgressCollector


def test_progress_collector_rejects_missing_and_non_finite_values_and_throttles():
    now = [100.0]
    collector = _BoundedSolverProgressCollector(
        started_at=100.0,
        clock=lambda: now[0],
        max_samples=2,
        min_interval_seconds=1.0,
    )

    collector.record({"objective_value": None, "best_objective_bound": float("nan")})
    collector.record({"objective_value": 10, "best_objective_bound": 8, "relative_gap": 0.2})
    now[0] += 0.5
    collector.record({"objective_value": 9, "best_objective_bound": 8, "relative_gap": 0.1})
    now[0] += 0.5
    collector.record({"objective_value": 8, "best_objective_bound": 8, "relative_gap": 0.0})
    now[0] += 2.0
    collector.record({"objective_value": 7, "best_objective_bound": 7, "relative_gap": 0.0})

    samples = collector.snapshot()
    assert len(samples) == 2
    assert samples[0] == {
        "metrics_source": "CP_SAT_SOLUTION_CALLBACK",
        "elapsed_seconds": 0.0,
        "sample_index": 1,
        "objective_value": 10.0,
        "best_objective_bound": 8.0,
        "relative_gap": 0.2,
    }
    assert samples[1]["objective_value"] == 8.0
    assert math.isfinite(samples[1]["relative_gap"])


def test_progress_collector_can_record_a_bound_without_inventing_an_incumbent():
    collector = _BoundedSolverProgressCollector(
        started_at=0.0,
        clock=lambda: 1.0,
        max_samples=2,
        min_interval_seconds=1.0,
    )

    collector.record({"objective_value": None, "best_objective_bound": 4.0})

    assert collector.snapshot() == [{
        "metrics_source": "CP_SAT_SOLUTION_CALLBACK",
        "elapsed_seconds": 1.0,
        "sample_index": 1,
        "best_objective_bound": 4.0,
    }]
