"""The P09 harness stays synthetic, reproducible, and truthful about comparability."""

import pytest

from backend.solver import csat_solver
from backend.solver import hybrid_cpsat_solver
from backend.solver import solver_benchmark as benchmark_module
from backend.solver.solver_benchmark import (
    _comparison_case_fingerprint,
    _effective_solver_parameters,
    _formulation_config,
    _synthetic_input,
    _run_formulation,
    _acceptance,
    run_formulation_benchmark,
)


def test_comparison_case_identity_binds_seed_timeout_and_exact_solver_configs():
    inputs = _synthetic_input()
    cp_config = _formulation_config("CP-SAT", seed=17, timeout_seconds=2)
    hybrid_config = _formulation_config("HYBRID", seed=17, timeout_seconds=2)

    assert cp_config["random_seed"] == hybrid_config["random_seed"] == 17
    assert cp_config["timeout_seconds"] == hybrid_config["timeout_seconds"] == 2
    assert cp_config["num_search_workers"] == hybrid_config["num_search_workers"] == 1
    assert cp_config["use_hierarchical"] is False
    assert cp_config["total_sections"] == 5
    fingerprint = _comparison_case_fingerprint(inputs, seed=17, timeout_seconds=2)
    assert fingerprint == _comparison_case_fingerprint(inputs, seed=17, timeout_seconds=2)
    assert fingerprint != _comparison_case_fingerprint(inputs, seed=18, timeout_seconds=2)
    assert fingerprint != _comparison_case_fingerprint(inputs, seed=17, timeout_seconds=3)
    assert fingerprint != _comparison_case_fingerprint(
        inputs, seed=17, timeout_seconds=2, source_fingerprint="different-source"
    )


def test_class_coverage_acceptance_is_separate_from_room_evaluation():
    inputs = {
        "sections": [{
            "id": "sec-1", "name": "II SYN-A", "year_level": 2,
            "student_count": 40,
        }],
        "rooms": [],
        "section_subjects": [{
            "section_id": "sec-1", "subject_id": "subject-1",
            "subject_code": "SYN101", "subject_type": "L", "slots_needed": 1,
        }],
    }
    result = {
        "status": "FEASIBLE",
        "is_feasible": True,
        "entries": [{
            "institution_id": 1, "section_id": "sec-1", "section": "II SYN-A",
            "subject_id": "subject-1", "subject_code": "SYN101", "type": "L",
            "day": "MON", "period": 1, "room_id": None,
        }],
    }

    acceptance = _acceptance(result, inputs)

    assert acceptance["class_coverage_status"] == "PASS"
    assert acceptance["class_coverage_accepted"] is True
    assert acceptance["demand_missing"] == 0
    assert acceptance["room_validation_status"] == "NOT_EVALUATED"
    assert acceptance["accepted"] is False

    incomplete = _acceptance({**result, "entries": []}, inputs)
    assert incomplete["class_coverage_status"] == "FAIL"
    assert incomplete["class_coverage_accepted"] is False
    assert incomplete["demand_missing"] == 1


def test_benchmark_records_effective_cp_sat_parameters_not_only_constructor_config():
    cp_config = _effective_solver_parameters("CP-SAT", seed=17, timeout_seconds=2)
    hybrid_config = _effective_solver_parameters("HYBRID", seed=17, timeout_seconds=2)

    assert cp_config["max_time_in_seconds"] == hybrid_config["max_time_in_seconds"] == 2.0
    assert cp_config["num_search_workers"] == hybrid_config["num_search_workers"] == 1
    assert cp_config["random_seed"] == hybrid_config["random_seed"] == 17
    assert cp_config["cp_model_presolve"] is hybrid_config["cp_model_presolve"] is True
    assert cp_config["cp_model_probing_level"] == hybrid_config["cp_model_probing_level"] == 1
    assert cp_config["linearization_level"] == hybrid_config["linearization_level"] == 1
    assert cp_config["search_branching"] == hybrid_config["search_branching"] == "PORTFOLIO_SEARCH"
    assert cp_config["log_search_progress"] is hybrid_config["log_search_progress"] is False
    assert cp_config["relative_gap_limit"] == 0.05
    assert "stage_search_cap_seconds" not in cp_config
    assert _effective_solver_parameters("CP-SAT", seed=17, timeout_seconds=2)["max_time_in_seconds"] == 2.0
    assert _effective_solver_parameters("CP-SAT", seed=17, timeout_seconds=2)["relative_gap_limit"] == 0.05


def test_cp_sat_reported_effective_parameters_match_flat_solver_runtime(monkeypatch):
    original_solver_type = csat_solver.cp_model.CpSolver
    captured = []

    class CapturingCpSolver:
        def __init__(self):
            self._solver = original_solver_type()
            self.parameters = self._solver.parameters
            captured.append(self)

        def __getattr__(self, name):
            return getattr(self._solver, name)

    monkeypatch.setattr(csat_solver.cp_model, "CpSolver", CapturingCpSolver)
    result = _run_formulation("CP-SAT", _synthetic_input(), seed=17, timeout_seconds=1)
    assert captured
    actual = captured[0].parameters
    expected = _effective_solver_parameters("CP-SAT", seed=17, timeout_seconds=1)
    # End-to-end deadline accounting deducts model-build elapsed time from max_time_in_seconds.
    assert 0.0 < actual.max_time_in_seconds <= expected["max_time_in_seconds"]
    assert actual.num_search_workers == expected["num_search_workers"]
    assert actual.random_seed == expected["random_seed"]
    assert actual.cp_model_presolve is expected["cp_model_presolve"]
    assert actual.cp_model_probing_level == expected["cp_model_probing_level"]
    assert actual.linearization_level == expected["linearization_level"]
    assert actual.search_branching == csat_solver.cp_model.PORTFOLIO_SEARCH
    assert actual.log_search_progress is expected["log_search_progress"]
    assert actual.relative_gap_limit == expected["relative_gap_limit"]
    assert 0.0 < result["solver_diagnostics"]["reproducibility"]["stage_search_cap_seconds"] <= 1.0


def test_hybrid_reported_effective_parameters_match_flat_solver_runtime(monkeypatch):
    original_solver_type = hybrid_cpsat_solver.cp_model.CpSolver
    captured = []

    class CapturingCpSolver:
        def __init__(self):
            self._solver = original_solver_type()
            self.parameters = self._solver.parameters
            captured.append(self)

        def __getattr__(self, name):
            return getattr(self._solver, name)

    monkeypatch.setattr(hybrid_cpsat_solver.cp_model, "CpSolver", CapturingCpSolver)
    result = _run_formulation("HYBRID", _synthetic_input(), seed=17, timeout_seconds=1)
    assert captured
    actual = captured[0].parameters
    expected = _effective_solver_parameters("HYBRID", seed=17, timeout_seconds=1)
    # End-to-end deadline accounting deducts model-build elapsed time from max_time_in_seconds.
    assert 0.0 < actual.max_time_in_seconds <= expected["max_time_in_seconds"]
    assert actual.num_search_workers == expected["num_search_workers"]
    assert actual.random_seed == expected["random_seed"]
    assert actual.cp_model_presolve is expected["cp_model_presolve"]
    assert actual.cp_model_probing_level == expected["cp_model_probing_level"]
    assert actual.linearization_level == expected["linearization_level"]
    assert actual.search_branching == hybrid_cpsat_solver.cp_model.PORTFOLIO_SEARCH
    assert actual.log_search_progress is expected["log_search_progress"]
    assert "relative_gap_limit" not in expected
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}


def test_same_input_solver_benchmark_gates_acceptance_and_reports_limits():
    report = run_formulation_benchmark([17], timeout_seconds=2, repeats_per_seed=2)

    assert report["benchmark_kind"] == "synthetic_small_instance"
    assert len(report["source_fingerprint"]) == 64
    assert report["source_integrity_status"] == "PASS"
    assert report["benchmark_valid"] is True
    assert report["accepted"] is True
    assert report["exit_code"] == 0
    assert report["source_manifest_after_run"] == report["source_manifest"]
    assert {"solver_benchmark.py", "csat_solver.py", "hybrid_cpsat_solver.py",
            "conflict_checker.py", "demand_ledger.py"} == set(report["source_manifest"])
    assert all(len(digest) == 64 for digest in report["source_manifest"].values())
    assert report["comparability"]["CP-SAT_vs_HYBRID"] == "COMPARABLE_SAME_DEMAND_AND_CALENDAR"
    assert "NOT_COMPARED" in report["comparability"]["objective_values"]
    assert report["comparability"]["GeneticAlgorithm"] == "NON_COMPARABLE_OPTIMIZER_ONLY"
    assert len({row["input_sha256"] for row in report["runs"]}) == 1
    for seed in report["seed_list"]:
        paired_rows = [row for row in report["runs"]
                       if row["seed"] == seed and row["algorithm"] in {"CP-SAT", "HYBRID"}]
        assert len({row["comparison_case_sha256"] for row in paired_rows}) == 1
        assert len({row["source_fingerprint"] for row in paired_rows}) == 1
        assert all(row["source_fingerprint"] == report["source_fingerprint"] for row in paired_rows)
        assert all(row["solver_configuration"]["random_seed"] == seed for row in paired_rows)
        assert all(row["solver_configuration"]["timeout_seconds"] == 2 for row in paired_rows)
        assert all(row["effective_solver_parameters"]["num_search_workers"] == 1 for row in paired_rows)
        assert all(row["callback_search_cap_seconds"] == (2.0 if row["algorithm"] == "CP-SAT" else None)
                   for row in paired_rows)

    for algorithm in ("CP-SAT", "HYBRID"):
        assert report["summary"][algorithm]["runs"] == 2
        assert report["summary"][algorithm]["accepted_runs"] == 2
        assert report["determinism"][algorithm]["check_status"] == "PASS"
        assert all(row["demand_status"] == "PASS" for row in report["runs"]
                   if row["algorithm"] == algorithm)
        assert all(row["hard_rule_status"] == "PASS" for row in report["runs"]
                   if row["algorithm"] == algorithm)
        assert all(row["sampled_peak_rss_delta_bytes"] >= 0 for row in report["runs"]
                   if row["algorithm"] == algorithm)

    ga_runs = report["ga_optimizer_runs"]
    assert len(ga_runs) == 2
    assert all(row["comparison_status"] == "NON_COMPARABLE_OPTIMIZER_ONLY" for row in ga_runs)
    assert all("comparison_case_sha256" not in row for row in ga_runs)
    assert all(row["accepted"] for row in ga_runs)


def test_source_manifest_drift_rejects_overall_benchmark_even_when_runs_accept(monkeypatch):
    original_manifest = benchmark_module._benchmark_source_manifest
    calls = 0

    def mutate_manifest_after_benchmark_starts():
        nonlocal calls
        calls += 1
        manifest = original_manifest()
        if calls > 1:
            manifest["csat_solver.py"] = "0" * 64
        return manifest

    monkeypatch.setattr(
        benchmark_module, "_benchmark_source_manifest", mutate_manifest_after_benchmark_starts
    )
    report = run_formulation_benchmark([17], timeout_seconds=1, repeats_per_seed=1)

    assert report["source_integrity_status"] == "INVALID_SOURCE_CHANGED_DURING_RUN"
    assert report["benchmark_valid"] is False
    assert report["accepted"] is False
    assert report["exit_code"] == 1
    assert all(row["accepted"] for row in report["runs"] if row["algorithm"] in {"CP-SAT", "HYBRID"})


def test_cli_exits_nonzero_when_overall_benchmark_is_rejected(monkeypatch):
    monkeypatch.setattr(
        benchmark_module.argparse.ArgumentParser,
        "parse_args",
        lambda self: benchmark_module.argparse.Namespace(
            seeds="17", timeout_seconds=1, repeats_per_seed=1, output=None
        ),
    )
    monkeypatch.setattr(
        benchmark_module, "run_formulation_benchmark", lambda *args, **kwargs: {"exit_code": 1}
    )

    with pytest.raises(SystemExit) as exc_info:
        benchmark_module.main()
    assert exc_info.value.code == 1


def test_benchmark_reports_runtime_identity_and_consistent_sampled_memory_scope():
    report = run_formulation_benchmark([17], timeout_seconds=1, repeats_per_seed=1)

    environment = report["environment"]
    assert environment["python_version"]
    assert environment["python_implementation"]
    assert environment["ortools_version"]
    assert environment["platform"]
    assert environment["logical_cpu_count"] is None or environment["logical_cpu_count"] > 0

    memory_method = report["memory_method"].lower()
    assert "sampled process rss" in memory_method
    assert "samples include resident native or-tools allocations" in memory_method
    assert "subprocesses" in memory_method and "between samples" in memory_method
    assert not any("excludes native ortools" in limit.lower() for limit in report["limits"])
    assert all(
        "includes resident native or-tools allocations" in row["memory_metric_note"].lower()
        for row in report["runs"]
    )


@pytest.mark.parametrize("timeout_seconds", [0, -1, 1.5, True])
def test_benchmark_rejects_nonpositive_or_noninteger_timeouts(timeout_seconds):
    with pytest.raises(ValueError, match="timeout_seconds"):
        run_formulation_benchmark([1], timeout_seconds=timeout_seconds, repeats_per_seed=1)


@pytest.mark.parametrize("repeats_per_seed", [0, -1, 1.5, True])
def test_benchmark_rejects_nonpositive_or_noninteger_repeat_counts(repeats_per_seed):
    with pytest.raises(ValueError, match="repeats_per_seed"):
        run_formulation_benchmark([1], timeout_seconds=1, repeats_per_seed=repeats_per_seed)


@pytest.mark.parametrize("seeds", [[], (), "", "17", ["not-an-integer"], [1.5], [True]])
def test_benchmark_rejects_empty_or_invalid_seed_inputs(seeds):
    with pytest.raises(ValueError, match="seeds"):
        run_formulation_benchmark(seeds, timeout_seconds=1, repeats_per_seed=1)
