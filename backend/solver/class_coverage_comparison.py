"""Bounded CP-SAT versus production Genetic Algorithm class-coverage probe.

The comparison intentionally evaluates supplied demand, calendar coordinates,
and section-time overlaps only. Physical-room feasibility and solver objective
values are outside this benchmark's acceptance profile.
"""
from __future__ import annotations

from collections import defaultdict
from contextlib import ExitStack
import argparse
import copy
import hashlib
import json
import random
from pathlib import Path
import sys
from typing import Any
from unittest.mock import patch

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.demand_ledger import CurriculumDemandLedger


def _fixture() -> dict[str, list[dict[str, Any]]]:
    sections = [
        {"id": "II SYNTH-A", "name": "II SYNTH-A", "year_level": 2, "student_count": 40},
        {"id": "II SYNTH-B", "name": "II SYNTH-B", "year_level": 2, "student_count": 40},
    ]
    section_subjects = []
    for section_index, section in enumerate(sections):
        for component, code_suffix, periods, span in (
            ("L", "LECT", 2, 1), ("T", "TUT", 2, 1), ("P", "LAB", 2, 2),
        ):
            section_subjects.append({
                "section_id": section["id"],
                "subject_id": f"SYN-{section_index}-{code_suffix}",
                "subject_code": f"BENCH-{section_index}-{code_suffix}",
                "subject_name": f"Synthetic {component} {section_index}",
                "subject_type": component,
                "total_slots_needed": periods,
                "continuous_slots": span,
                "faculty_name": f"SYN-FAC-{section_index}-{component}",
            })
    rooms = []
    for index, section in enumerate(sections):
        rooms.extend([
            {"id": f"SYN-CLASS-{index}", "code": f"SYN-CLASS-{index}",
             "room_type": "classroom", "capacity": 100},
            {"id": f"SYN-LAB-{index}", "code": f"SYN-LAB-{index}",
             "room_type": "computer_lab", "capacity": 100},
        ])
    time_slots = [
        {"id": f"{day}_{period}", "day": day, "period": period, "is_blocked": False,
         "slot_name": f"{day} P{period}"}
        for day in ("MON", "TUE", "WED", "THU", "FRI", "SAT")
        for period in range(1, 9)
    ]
    return {"sections": sections, "section_subjects": section_subjects,
            "rooms": rooms, "time_slots": time_slots}


def _canonical_demand_fingerprint(inputs: dict[str, list[dict[str, Any]]]) -> str:
    payload = {
        "sections": sorted((row["id"], row["name"], row["year_level"]) for row in inputs["sections"]),
        "demand": sorted((
            str(row["section_id"]), str(row["subject_id"]), str(row["subject_code"]),
            str(row["subject_type"]).upper(), int(row["total_slots_needed"]),
            int(row.get("continuous_slots", 1)),
        ) for row in inputs["section_subjects"]),
        "calendar": sorted((str(row["day"]).upper(), int(row["period"]), bool(row.get("is_blocked")))
                           for row in inputs["time_slots"]),
    }
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(body).hexdigest().upper()


def _section_time_overlaps(entries: list[dict[str, Any]]) -> dict[str, Any]:
    occupants: dict[tuple[str, str, int], list[dict[str, Any]]] = defaultdict(list)
    aliases = {"MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
               "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT"}
    malformed = []
    for index, entry in enumerate(entries):
        try:
            raw_day = str(entry.get("day") or "").strip().upper()
            day = aliases.get(raw_day, raw_day[:3])
            period = int(entry.get("period"))
            # Both current solver adapters emit one row per occupied period.
            # `span_periods` is repeated session metadata on those rows (for
            # example, a two-period lab emits period 3 and period 4, each with
            # span_periods=2). Expanding it here double-counts that session and
            # creates false section clashes. Validate this row's coordinate;
            # demand reconciliation separately checks the component period count.
            section = str(entry.get("section") or entry.get("section_id") or "").strip().upper()
            if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"} or not 1 <= period <= 8 or not section:
                raise ValueError("coordinate outside supported class grid")
        except (TypeError, ValueError):
            malformed.append(index)
            continue
        identity = str(entry.get("id") or f"{entry.get('subject_code')}:{index}")
        occupants[(section, day, period)].append({"id": identity, "index": index})
    overlap_slots = [
        {"section": section, "day": day, "period": period,
         "entry_ids": [row["id"] for row in rows]}
        for (section, day, period), rows in sorted(occupants.items()) if len(rows) > 1
    ]
    pair_collisions = sum(len(rows) * (len(rows) - 1) // 2 for rows in occupants.values() if len(rows) > 1)
    return {"overlapping_section_slots": len(overlap_slots), "overlap_pair_collisions": pair_collisions,
            "overlap_examples": overlap_slots[:25], "malformed_entry_indexes": malformed}


def _evaluate_candidate(
    inputs: dict[str, list[dict[str, Any]]], entries: list[dict[str, Any]], solver_status: str,
) -> dict[str, Any]:
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=copy.deepcopy(inputs["sections"]),
        section_subjects=copy.deepcopy(inputs["section_subjects"]),
        institution_id=1,
        inject_institutional_slots=False,
        apply_academic_normalizations=False,
    )
    demand = ledger.reconcile_solution(entries).to_dict()
    overlap = _section_time_overlaps(entries)
    demand_pass = bool(
        demand.get("is_complete") is True
        and demand.get("total_unscheduled_periods") == 0
        and demand.get("total_excess_periods") == 0
        and demand.get("total_unmapped_periods") == 0
        and demand.get("total_duplicate_periods") == 0
    )
    solver_feasible = solver_status in {"OPTIMAL", "FEASIBLE"}
    class_only_accepted = (
        solver_feasible and demand_pass and not overlap["overlapping_section_slots"]
        and not overlap["malformed_entry_indexes"]
    )
    section_components = []
    for section in demand.get("section_details", []):
        for item in section.get("items", []):
            section_components.append({
                "section": section.get("section_name"),
                "subject_code": item.get("subject_code"),
                "component": item.get("activity_type"),
                "required_periods": item.get("normalized_required_periods"),
                "covered_periods": item.get("valid_covered_periods"),
                "missing_periods": item.get("missing_periods"),
                "excess_periods": item.get("excess_periods"),
                "duplicate_periods": item.get("duplicate_periods"),
            })
    return {
        "solver_status": solver_status,
        "candidate_entries": len(entries),
        "solver_feasible": solver_feasible,
        "class_demand_status": "PASS" if demand_pass else "FAIL",
        "class_only_acceptance": class_only_accepted,
        "required_periods": demand.get("total_normalized_demand", 0),
        "covered_periods": demand.get("total_valid_covered_periods", 0),
        "missing_periods": demand.get("total_unscheduled_periods", 0),
        "excess_periods": demand.get("total_excess_periods", 0),
        "unmapped_periods": demand.get("total_unmapped_periods", 0),
        "duplicate_periods": demand.get("total_duplicate_periods", 0),
        "section_components": section_components,
        "section_period_assignments": [
            {"section": str(row.get("section") or row.get("section_id") or ""),
             "day": str(row.get("day") or "").upper(),
             "period": row.get("period"),
             "subject_code": row.get("subject_code"),
             "component": row.get("type") or row.get("entry_type") or row.get("subject_type"),
             "span_periods_metadata": row.get("span_periods", row.get("spanPeriods"))}
            for row in entries
        ],
        "section_time_overlap": overlap,
        "physical_room_validation": "NOT_EVALUATED",
        "publishable": False,
    }


def run_matched_class_coverage_comparison(
    *, seed: int = 19, cp_sat_timeout_seconds: int = 15,
    ga_population_size: int = 60, ga_generations: int = 120, ga_mutation_rate: float = 0.18,
) -> dict[str, Any]:
    """Run production CP-SAT and GA worker paths on identical demand/calendar inputs."""
    inputs = _fixture()
    source = _canonical_demand_fingerprint(inputs)
    warm_hint = [{"section_id": inputs["sections"][0]["id"],
                  "subject_id": inputs["section_subjects"][0]["subject_id"],
                  "room_id": inputs["rooms"][0]["id"], "time_slot_id": "MON_1"}]
    cp_result = CPSATSolver(SolverConfig(
        algorithm="CP-SAT", timeout_seconds=cp_sat_timeout_seconds,
        use_hierarchical=False, class_coverage_only=True,
        inject_institutional_slots=False, minors_honors_scope_mode="section_enrollment",
        random_seed=seed, num_search_workers=1,
    )).solve(
        sections=copy.deepcopy(inputs["sections"]),
        section_subjects=copy.deepcopy(inputs["section_subjects"]),
        rooms=copy.deepcopy(inputs["rooms"]),
        time_slots=copy.deepcopy(inputs["time_slots"]),
        faculty_subject_map={},
        warm_start_hints=warm_hint,
        max_classes_per_teacher_per_day=8,
    )
    cp_entries = [dict(row) for row in cp_result.get("entries", [])]
    cp_metrics = _evaluate_candidate(inputs, cp_entries, str(cp_result.get("status") or "UNKNOWN"))
    cp_metrics["runtime_seconds"] = cp_result.get("runtime_seconds")

    # The production GA adapter takes the same demand and calendar but needs a
    # room field for its legacy chromosome. The virtual token makes the GA's
    # own ConflictChecker ignore physical venue collisions; room data is not
    # included in class-only acceptance or the paired input fingerprint.
    from backend.tasks import solver_tasks
    from app.services.constraint_context_service import ConstraintContextService

    virtual_room = [{"id": "VIRTUAL_CLASS_COVERAGE", "code": "VIRTUAL_CLASS_COVERAGE",
                     "room_type": "virtual", "capacity": 0}]
    prior_random_state = random.getstate()
    try:
        random.seed(seed)
        with ExitStack() as stack:
            stack.enter_context(patch.object(solver_tasks, "_hydrate_constraints", lambda institution_id: None))
            stack.enter_context(patch.object(ConstraintContextService, "get_active_custom_rules", lambda: []))
            stack.enter_context(patch.object(solver_tasks.redis, "Redis", lambda **kwargs: None))
            stack.enter_context(patch.object(solver_tasks.run_solver_task, "update_state", lambda **kwargs: None))
            ga_result = solver_tasks.run_solver_task.run(
                institution_id=1,
                config_dict={"algorithm": "GeneticAlgorithm", "class_coverage_only": True,
                             "population_size": ga_population_size,
                             "generations": ga_generations, "mutation_rate": ga_mutation_rate},
                sections=copy.deepcopy(inputs["sections"]),
                section_subjects=copy.deepcopy(inputs["section_subjects"]),
                rooms=virtual_room,
                time_slots=copy.deepcopy(inputs["time_slots"]),
                faculty_map={},
            )
    finally:
        random.setstate(prior_random_state)
    ga_entries = [dict(row) for row in ga_result.get("entries", [])]
    ga_metrics = _evaluate_candidate(inputs, ga_entries, str(ga_result.get("solver_status") or "UNKNOWN"))
    ga_metrics.update({
        "runtime_seconds": ga_result.get("runtime_seconds"),
        "worker_validation_status": ga_result.get("validation_status"),
        "worker_accepted": ga_result.get("accepted"),
        "worker_is_complete": ga_result.get("is_complete"),
    })

    return {
        "benchmark_kind": "MATCHED_CLASS_COVERAGE_ONLY_CP_SAT_VS_PRODUCTION_GA",
        "fixture": {"sections": len(inputs["sections"]),
                    "demand_components": len(inputs["section_subjects"]),
                    "required_periods": sum(int(row["total_slots_needed"]) for row in inputs["section_subjects"]),
                    "calendar_coordinates": len(inputs["time_slots"]),
                    "demand_calendar_sha256": source},
        "configuration": {
            "seed": seed,
            "cp_sat_timeout_seconds": cp_sat_timeout_seconds,
            "cp_sat_class_coverage_only": True,
            "cp_sat_institutional_injection": False,
            "ga_population_size": ga_population_size,
            "ga_generations": ga_generations,
            "ga_mutation_rate": ga_mutation_rate,
            "physical_room_scoring_in_acceptance": False,
        },
        "comparability": {
            "demand_calendar": "MATCHED_IDENTICAL_FIXTURE",
            "acceptance": "SAME_EXACT_LEDGER_AND_SECTION_TIME_OVERLAP_METRICS",
            "objective_scores": "NOT_COMPARABLE",
            "physical_room_feasibility": "NOT_EVALUATED",
            "ga_room_representation": "INTERNAL_PER_SECTION_SENTINEL_NOT_RETURNED",
            "cp_sat_rooms": "SYNTHETIC_ELIGIBILITY_RESOURCES_ONLY",
        },
        "CP-SAT": cp_metrics,
        "GeneticAlgorithm": ga_metrics,
        "class_only_ga_output_roomless": all(
            not any(key in row for key in ("room", "room_code", "room_id", "room_type", "room_capacity"))
            for row in ga_entries
        ),
        "benchmark_completed": True,
        "source_provenance": {
            "class_coverage_comparison.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest().upper(),
            "csat_solver.py": hashlib.sha256(Path(__file__).with_name("csat_solver.py").read_bytes()).hexdigest().upper(),
            "genetic_algorithm.py": hashlib.sha256(Path(__file__).with_name("genetic_algorithm.py").read_bytes()).hexdigest().upper(),
            "solver_tasks.py": hashlib.sha256(Path(__file__).parents[1].joinpath("tasks", "solver_tasks.py").read_bytes()).hexdigest().upper(),
            "demand_ledger.py": hashlib.sha256(Path(__file__).with_name("demand_ledger.py").read_bytes()).hexdigest().upper(),
        },
        "limitations": [
            "Synthetic two-section probe only; not an institution-ready or real timetable benchmark.",
            "The GA uses internal per-section sentinels only for its legacy fitness checker; class-only returned rows contain no room fields.",
            "Lab session grouping/continuity is not part of this class-only acceptance metric.",
            "No faculty workload, room capacity, room type, combined cohort, approved policy, or publication claims are made.",
            "GA mutation is seeded through Python random state; repeat-run quality and statistical significance are not established.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=19)
    parser.add_argument("--cp-sat-timeout", type=int, default=15)
    parser.add_argument("--ga-population", type=int, default=60)
    parser.add_argument("--ga-generations", type=int, default=120)
    parser.add_argument("--ga-mutation-rate", type=float, default=0.18)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = run_matched_class_coverage_comparison(
        seed=args.seed,
        cp_sat_timeout_seconds=args.cp_sat_timeout,
        ga_population_size=args.ga_population,
        ga_generations=args.ga_generations,
        ga_mutation_rate=args.ga_mutation_rate,
    )
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
