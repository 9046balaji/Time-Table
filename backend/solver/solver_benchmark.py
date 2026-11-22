"""Reproducible, synthetic comparison harness for timetable solver formulations.

This is a developer benchmark only. It uses no database, tenant records, or
institutional source data. Objective values across CP-SAT and the GA are not
comparable: the GA consumes a seed schedule and uses a separate fitness score.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import platform
import random
import sys
import time
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, List

# The production modules support both `backend.solver` and `solver` imports.
# Add the backend package root when this module is invoked directly from repo root.
_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.demand_ledger import CurriculumDemandLedger
from backend.solver.genetic_algorithm import GeneticAlgorithmOptimizer
from backend.solver.hybrid_cpsat_solver import HybridCPSATSolver

try:
    import ortools
except ImportError as exc:  # The benchmark cannot run without its solver dependency.
    raise RuntimeError("OR-Tools is required to run the formulation benchmark") from exc


def _synthetic_input() -> Dict[str, List[Dict[str, Any]]]:
    sections = [{"id": 1, "name": "SYNTH SECTION", "student_count": 24}]
    section_subjects = [{
        "section_id": 1,
        "subject_id": 901,
        "subject_code": "BENCH-LECTURE",
        "subject_type": "L",
        "total_slots_needed": 2,
        "faculty_name": "SYNTH-FACULTY-1",
        "continuous_slots": 1,
    }]
    rooms = [{"id": 1, "code": "BENCH-ROOM", "room_type": "classroom", "capacity": 40}]
    time_slots = [
        {"id": i + 1, "day": day, "period": period, "is_blocked": False,
         "slot_name": f"{day} P{period}"}
        for i, (day, period) in enumerate(
            (day, period)
            for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
            for period in range(1, 9)
        )
    ]
    return {"sections": sections, "section_subjects": section_subjects,
            "rooms": rooms, "time_slots": time_slots}


def _fingerprint(inputs: Dict[str, Any]) -> str:
    canonical = json.dumps(inputs, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _formulation_config(algorithm: str, seed: int, timeout_seconds: int) -> Dict[str, Any]:
    """Return the exact per-formulation configuration passed to its solver."""
    if algorithm == "CP-SAT":
        return {
            "algorithm": "CP-SAT",
            "timeout_seconds": timeout_seconds,
            "use_hierarchical": False,
            "random_seed": seed,
            "num_search_workers": 1,
            "total_sections": 5,
        }
    if algorithm == "HYBRID":
        return {
            "algorithm": "HYBRID",
            "timeout_seconds": timeout_seconds,
            "random_seed": seed,
            "num_search_workers": 1,
        }
    raise ValueError(f"Unsupported formulation benchmark algorithm: {algorithm}")


def _effective_solver_parameters(algorithm: str, seed: int, timeout_seconds: int) -> Dict[str, Any]:
    """Describe the effective CP-SAT parameters applied by each benchmark path."""
    common = {
        "max_time_in_seconds": float(timeout_seconds),
        "num_search_workers": 1,
        "random_seed": seed,
        "cp_model_presolve": True,
        "cp_model_probing_level": 1,
        "linearization_level": 1,
        "search_branching": "PORTFOLIO_SEARCH",
        "log_search_progress": False,
    }
    if algorithm == "HYBRID":
        return common
    if algorithm == "CP-SAT":
        return {
            **common,
            "relative_gap_limit": 0.05,
        }
    raise ValueError(f"Unsupported formulation benchmark algorithm: {algorithm}")


def _callback_search_cap_seconds(algorithm: str, timeout_seconds: int) -> float | None:
    """Return CP-SAT's solution-callback cap, separate from CpSolver parameters."""
    if algorithm == "HYBRID":
        return None
    if algorithm == "CP-SAT":
        # Benchmark CP-SAT config uses total_sections=5 and the one-section fixture.
        return min(float(timeout_seconds), 15.0)
    raise ValueError(f"Unsupported formulation benchmark algorithm: {algorithm}")


_BENCHMARK_SOURCE_FILES = (
    "solver_benchmark.py",
    "csat_solver.py",
    "hybrid_cpsat_solver.py",
    "conflict_checker.py",
    "demand_ledger.py",
)


def _benchmark_source_manifest() -> Dict[str, str]:
    """Hash code that controls the benchmark, solver formulations, and acceptance checks."""
    source_root = Path(__file__).resolve().parent
    return {
        name: hashlib.sha256((source_root / name).read_bytes()).hexdigest()
        for name in _BENCHMARK_SOURCE_FILES
    }


def _benchmark_source_fingerprint() -> str:
    manifest = _benchmark_source_manifest()
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _comparison_case_fingerprint(
    inputs: Dict[str, Any], seed: int, timeout_seconds: int,
    source_fingerprint: str | None = None,
) -> str:
    """Bind a paired run to its input, solver settings, and implementation source."""
    source_fingerprint = source_fingerprint or _benchmark_source_fingerprint()
    run_spec = {
        "input_sha256": _fingerprint(inputs),
        "seed": seed,
        "timeout_seconds": timeout_seconds,
        "formulation_configs": {
            algorithm: _formulation_config(algorithm, seed, timeout_seconds)
            for algorithm in ("CP-SAT", "HYBRID")
        },
        "effective_solver_parameters": {
            algorithm: _effective_solver_parameters(algorithm, seed, timeout_seconds)
            for algorithm in ("CP-SAT", "HYBRID")
        },
        "source_fingerprint": source_fingerprint,
    }
    canonical = json.dumps(run_spec, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _acceptance(result: Dict[str, Any], inputs: Dict[str, Any]) -> Dict[str, Any]:
    entries = result.get("entries") or result.get("optimized_entries") or []
    sections = {str(row["id"]): row for row in inputs["sections"]}
    rooms = {str(row["id"]): row for row in inputs["rooms"]}
    enriched: List[Dict[str, Any]] = []
    for entry in entries:
        row = dict(entry)
        section = sections.get(str(row.get("section_id", row.get("sectionId", ""))))
        room = rooms.get(str(row.get("room_id", row.get("roomId", ""))))
        if section is None:
            section = next((s for s in inputs["sections"]
                            if str(s["name"]) == str(row.get("section", row.get("sectionName", "")))), None)
        if room is None:
            room = next((r for r in inputs["rooms"]
                         if str(r["code"]) == str(row.get("room", row.get("roomCode", "")))), None)
        if section and room:
            row["room_type"] = room["room_type"]
            row["student_count"] = section["student_count"]
            row["room_capacity"] = room["capacity"]
        enriched.append(row)

    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=copy.deepcopy(inputs["sections"]),
        section_subjects=copy.deepcopy(inputs["section_subjects"]),
        institution_id=1,
        inject_institutional_slots=False,
    )
    demand = ledger.reconcile_solution(enriched)
    clashes = ConflictChecker().detect(enriched, check_extended_rules=True)
    demand_pass = (
        demand.is_complete
        and demand.total_unscheduled_periods == 0
        and demand.total_excess_periods == 0
        and demand.total_unmapped_periods == 0
        and demand.total_duplicate_periods == 0
    )
    hard_pass = (
        clashes.total_hard_violations == 0
        and clashes.custom_rule_unevaluated_items == 0
        and clashes.candidate_coordinate_unevaluated_items == 0
        and clashes.capacity_unevaluated_items == 0
    )
    room_rule_violations = (
        clashes.physical_room_clashes
        + clashes.capacity_clashes
        + clashes.room_type_clashes
    )
    room_assignment_incomplete = any(
        not (entry.get("room_id") or entry.get("roomId") or entry.get("room") or entry.get("roomCode"))
        for entry in enriched
    )
    room_validation_status = (
        "FAIL" if (clashes.physical_room_clashes or clashes.capacity_clashes) else
        "NOT_EVALUATED" if (room_assignment_incomplete or clashes.capacity_unevaluated_items) else
        "FAIL" if clashes.room_type_clashes else
        "PASS"
    )
    feasible = result.get("is_feasible") is True or result.get("status") in {"OPTIMAL", "FEASIBLE"}
    return {
        "entries": len(enriched),
        "solver_feasible": feasible,
        "demand_status": "PASS" if demand_pass else "FAIL",
        # Keep the user's class-period criterion independent from physical
        # room availability. Overall `accepted` below still requires the
        # complete hard-rule validation, including real-room evidence.
        "class_coverage_status": "PASS" if demand_pass else "FAIL",
        "class_coverage_accepted": (feasible and demand_pass),
        "demand_missing": demand.total_unscheduled_periods,
        "demand_excess": demand.total_excess_periods,
        "demand_unmapped": demand.total_unmapped_periods,
        "demand_duplicates": demand.total_duplicate_periods,
        "hard_rule_status": "PASS" if hard_pass else "FAIL",
        "hard_violations": clashes.total_hard_violations,
        "capacity_unevaluated": clashes.capacity_unevaluated_items,
        "room_validation_status": room_validation_status,
        "room_rule_violations": room_rule_violations,
        "accepted": (feasible and demand_pass and hard_pass),
        "schedule_signature": sorted(
            (str(e.get("section_id", e.get("section", ""))),
             str(e.get("subject_id", e.get("subject_code", e.get("subject", "")))),
             str(e.get("day", "")), int(e.get("period", 0)),
             str(e.get("room_id", e.get("room", ""))))
            for e in enriched
        ),
    }


def _measure(callable_) -> tuple[Dict[str, Any], float, int]:
    try:
        import psutil  # type: ignore
    except ImportError:  # Keep the benchmark usable without the optional sampler.
        psutil = None
    process = psutil.Process() if psutil is not None else None
    baseline_rss = process.memory_info().rss if process else 0
    peak_rss = [baseline_rss]
    stop = threading.Event()

    def sample_rss() -> None:
        if process is None:
            return
        while not stop.is_set():
            try:
                peak_rss[0] = max(peak_rss[0], process.memory_info().rss)
            except Exception:
                return
            stop.wait(0.005)

    sampler = threading.Thread(target=sample_rss, daemon=True)
    sampler.start()
    started = time.perf_counter()
    try:
        result = callable_()
        elapsed = time.perf_counter() - started
    finally:
        stop.set()
        sampler.join(timeout=1)
    if process:
        try:
            peak_rss[0] = max(peak_rss[0], process.memory_info().rss)
        except Exception:
            pass
    # Process RSS includes resident memory allocated by native OR-Tools code in
    # this process. It is sampled, so brief peaks between samples may be missed.
    return result, elapsed, max(0, peak_rss[0] - baseline_rss)


def _run_formulation(algorithm: str, inputs: Dict[str, Any], seed: int, timeout_seconds: int) -> Dict[str, Any]:
    local = copy.deepcopy(inputs)
    config = _formulation_config(algorithm, seed, timeout_seconds)
    if algorithm == "CP-SAT":
        solver = CPSATSolver(SolverConfig(**config))
        return solver.solve(**local)
    solver = HybridCPSATSolver(
        timeout_seconds=config["timeout_seconds"], random_seed=config["random_seed"],
        num_search_workers=config["num_search_workers"],
    )
    return solver.solve(**local)


def run_formulation_benchmark(
    seeds: Iterable[int] = (1, 7, 42),
    *,
    timeout_seconds: int = 5,
    repeats_per_seed: int = 2,
) -> Dict[str, Any]:
    """Run equivalent CP-SAT/HYBRID inputs and a clearly non-comparable GA trial."""
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int) or timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be a positive integer")
    if isinstance(repeats_per_seed, bool) or not isinstance(repeats_per_seed, int) or repeats_per_seed <= 0:
        raise ValueError("repeats_per_seed must be a positive integer")
    if isinstance(seeds, (str, bytes)):
        raise ValueError("seeds must be a nonempty iterable of integer seeds")
    try:
        seed_values = list(seeds)
    except TypeError as exc:
        raise ValueError("seeds must be a nonempty iterable of integer seeds") from exc
    if not seed_values or any(isinstance(seed, bool) or not isinstance(seed, int) for seed in seed_values):
        raise ValueError("seeds must be a nonempty iterable of integer seeds")
    seed_list = list(seed_values)

    inputs = _synthetic_input()
    digest = _fingerprint(inputs)
    source_manifest = _benchmark_source_manifest()
    source_fingerprint = hashlib.sha256(
        json.dumps(source_manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    rows: List[Dict[str, Any]] = []
    # Keep one-time model construction/import/allocator costs out of the timed
    # runs. Memory deltas are measured relative to this warmed process baseline.
    warm_seed = seed_list[0] if seed_list else 1
    for warm_algorithm in ("CP-SAT", "HYBRID"):
        _run_formulation(warm_algorithm, inputs, warm_seed, timeout_seconds)
    warm_state = random.getstate()
    random.seed(warm_seed)
    try:
        GeneticAlgorithmOptimizer(population_size=8, generations=3, mutation_rate=0.05).optimize([
            {"section_id": 1, "section": "SYNTH SECTION", "subject_id": 901,
             "subject_code": "BENCH-LECTURE", "subject_type": "L", "type": "L",
             "faculty": ["SYNTH-FACULTY-1"], "faculty_list": ["SYNTH-FACULTY-1"],
             "room_id": 1, "room": "BENCH-ROOM", "day": day, "period": 3,
             "student_count": 24, "room_capacity": 40}
            for day in ("MON", "TUE")
        ])
    finally:
        random.setstate(warm_state)
    for seed in seed_list:
        for repeat in range(repeats_per_seed):
            for algorithm in ("CP-SAT", "HYBRID"):
                result, elapsed, peak_bytes = _measure(
                    lambda algorithm=algorithm, seed=seed: _run_formulation(
                        algorithm, inputs, seed, timeout_seconds
                    )
                )
                rows.append({
                    "algorithm": algorithm,
                    "seed": seed,
                    "repeat": repeat + 1,
                    "input_sha256": digest,
                    "comparison_case_sha256": _comparison_case_fingerprint(
                        inputs, seed, timeout_seconds, source_fingerprint,
                    ),
                    "source_fingerprint": source_fingerprint,
                    "solver_configuration": _formulation_config(
                        algorithm, seed, timeout_seconds,
                    ),
                    "effective_solver_parameters": _effective_solver_parameters(
                        algorithm, seed, timeout_seconds,
                    ),
                    "callback_search_cap_seconds": _callback_search_cap_seconds(
                        algorithm, timeout_seconds,
                    ),
                    "elapsed_seconds": round(elapsed, 6),
                    "sampled_peak_rss_delta_bytes": peak_bytes,
                    "memory_metric_note": (
                        "Sampled process RSS delta includes resident native OR-Tools allocations in this process; "
                        "5 ms sampling may miss brief peaks."
                    ),
                    **_acceptance(result, inputs),
                })
        # GA has a different contract: it mutates a supplied schedule and uses
        # FitnessEvaluator, so it is measured as an optimizer only, not compared
        # with the generative solver objectives. It receives the same demand
        # fixture represented by a valid, deterministic seed candidate.
        seed_schedule = [
            {"section_id": 1, "section": "SYNTH SECTION", "subject_id": 901,
             "subject_code": "BENCH-LECTURE", "subject_type": "L", "type": "L",
             "faculty": ["SYNTH-FACULTY-1"], "faculty_list": ["SYNTH-FACULTY-1"],
             "room_id": 1, "room": "BENCH-ROOM", "day": day, "period": 3,
             "student_count": 24, "room_capacity": 40}
            for day in ("MON", "TUE")
        ]
        for repeat in range(repeats_per_seed):
          state = random.getstate()
          random.seed(seed)
          try:
            ga = GeneticAlgorithmOptimizer(population_size=8, generations=3, mutation_rate=0.05)
            result, elapsed, peak_bytes = _measure(lambda: ga.optimize(copy.deepcopy(seed_schedule)))
          finally:
            random.setstate(state)
          rows.append({
            "algorithm": "GeneticAlgorithm",
            "seed": seed,
            "repeat": repeat + 1,
            "input_sha256": digest,
            "solver_configuration": {
                "algorithm": "GeneticAlgorithm",
                "population_size": 8,
                "generations": 3,
                "mutation_rate": 0.05,
                "timeout_seconds": None,
                "seed_schedule_source": "synthetic fixed two-entry schedule",
            },
            "elapsed_seconds": round(elapsed, 6),
            "sampled_peak_rss_delta_bytes": peak_bytes,
            "memory_metric_note": (
                "Sampled process RSS delta includes resident native OR-Tools allocations in this process; "
                "5 ms sampling may miss brief peaks."
            ),
            "comparison_status": "NON_COMPARABLE_OPTIMIZER_ONLY",
            "comparison_reason": (
                "The GA consumes a prebuilt schedule, has a separate FitnessEvaluator objective, and does not expose "
                "the same demand/calendar solver interface. Its result is independently checked for information only."
            ),
            "fitness_score": result.get("fitness_score"),
            "hard_violations_reported_by_ga": result.get("hard_violations"),
            **_acceptance({"status": "FEASIBLE", "entries": result.get("optimized_entries", [])}, inputs),
          })

    comparable = [row for row in rows if row["algorithm"] in {"CP-SAT", "HYBRID"}]
    determinism: Dict[str, Any] = {}
    for algorithm in ("CP-SAT", "HYBRID", "GeneticAlgorithm"):
        by_seed = [row for row in rows if row["algorithm"] == algorithm]
        signatures_by_seed: Dict[str, List[Any]] = {}
        for row in by_seed:
            signatures_by_seed.setdefault(str(row["seed"]), []).append(row["schedule_signature"])
        determinism[algorithm] = {
            "repeats_per_seed": repeats_per_seed,
            "seed_list": seed_list,
            "check_status": "PASS" if all(len(set(tuple(tuple(v) for v in sig) for sig in sigs)) == 1
                                            for sigs in signatures_by_seed.values()) else "FAIL",
            "signatures_by_seed": signatures_by_seed,
        }
    ending_source_manifest = _benchmark_source_manifest()
    source_integrity_status = "PASS" if ending_source_manifest == source_manifest else "INVALID_SOURCE_CHANGED_DURING_RUN"
    benchmark_valid = (
        source_integrity_status == "PASS"
        and all(row["accepted"] for row in comparable)
    )
    return {
        "schema_version": 1,
        "benchmark_kind": "synthetic_small_instance",
        "input_sha256": digest,
        "source_fingerprint": source_fingerprint,
        "source_manifest": source_manifest,
        "source_integrity_status": source_integrity_status,
        "source_manifest_after_run": ending_source_manifest,
        "benchmark_valid": benchmark_valid,
        "accepted": benchmark_valid,
        "exit_code": 0 if benchmark_valid else 1,
        "input_size": {key: len(value) for key, value in inputs.items()},
        "seed_list": seed_list,
        "environment": {
            "python_version": platform.python_version(),
            "python_implementation": platform.python_implementation(),
            "python_build": platform.python_build(),
            "ortools_version": getattr(ortools, "__version__", "unknown"),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor() or None,
            "logical_cpu_count": os.cpu_count(),
        },
        "comparability": {
            "CP-SAT_vs_HYBRID": "COMPARABLE_SAME_DEMAND_AND_CALENDAR",
            "objective_values": "NOT_COMPARED; solver objectives are not established as equivalent.",
            "GeneticAlgorithm": "NON_COMPARABLE_OPTIMIZER_ONLY",
        },
        "memory_method": (
            "5 ms sampled process RSS delta per invocation after one excluded warm-up per algorithm. "
            "Samples include resident native OR-Tools allocations in this process; subprocesses and brief peaks "
            "between samples are not captured."
        ),
        "runs": rows,
        "summary": {
            algorithm: {
                "runs": len([r for r in comparable if r["algorithm"] == algorithm]),
                "accepted_runs": sum(r["accepted"] for r in comparable if r["algorithm"] == algorithm),
                "mean_elapsed_seconds": round(sum(r["elapsed_seconds"] for r in comparable if r["algorithm"] == algorithm)
                                               / max(1, len([r for r in comparable if r["algorithm"] == algorithm])), 6),
                "max_sampled_peak_rss_delta_bytes": max((r["sampled_peak_rss_delta_bytes"] for r in comparable
                                                          if r["algorithm"] == algorithm), default=0),
            }
            for algorithm in ("CP-SAT", "HYBRID")
        },
        "ga_optimizer_runs": [row for row in rows if row["algorithm"] == "GeneticAlgorithm"],
        "determinism": determinism,
        "limits": [
            "Synthetic one-section results do not predict 44-section runtime or solution quality.",
            "CP-SAT and HYBRID use the same CP-SAT engine with different formulations, not independent solver vendors.",
            "Objective values are omitted from cross-algorithm comparison because objective parity is not established.",
            (
                "Memory is a sampled per-process RSS delta, not an allocator peak. Resident native OR-Tools "
                "allocations in this process are included in samples; subprocesses and brief between-sample peaks "
                "are not captured."
            ),
            "The GA is an optimizer over an initial candidate, not a comparable demand-to-schedule solver path.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", default="1,7,42", help="Comma-separated deterministic solver seeds")
    parser.add_argument("--timeout-seconds", type=int, default=5)
    parser.add_argument("--repeats-per-seed", type=int, default=2)
    parser.add_argument("--output", help="Optional JSON output file")
    args = parser.parse_args()
    report = run_formulation_benchmark(
        [int(value) for value in args.seeds.split(",") if value.strip()],
        timeout_seconds=args.timeout_seconds,
        repeats_per_seed=args.repeats_per_seed,
    )
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as stream:
            stream.write(rendered + "\n")
    print(rendered)
    if report["exit_code"] != 0:
        raise SystemExit(report["exit_code"])


if __name__ == "__main__":
    main()
