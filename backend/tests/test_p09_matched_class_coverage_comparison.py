from backend.solver.class_coverage_comparison import run_matched_class_coverage_comparison
from backend.solver.genetic_algorithm import GeneticAlgorithmOptimizer


def test_production_cpsat_and_ga_share_class_coverage_acceptance():
    result = run_matched_class_coverage_comparison(
        seed=19,
        cp_sat_timeout_seconds=15,
        ga_population_size=60,
        ga_generations=120,
        ga_mutation_rate=0.18,
    )

    assert result["benchmark_completed"] is True
    assert result["fixture"]["demand_calendar_sha256"]
    assert result["fixture"]["required_periods"] == 12
    assert result["comparability"]["demand_calendar"] == "MATCHED_IDENTICAL_FIXTURE"

    cp_sat = result["CP-SAT"]
    assert cp_sat["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    assert cp_sat["class_only_acceptance"] is True
    assert cp_sat["required_periods"] == cp_sat["covered_periods"] == 12
    assert cp_sat["missing_periods"] == cp_sat["excess_periods"] == 0
    assert cp_sat["unmapped_periods"] == cp_sat["duplicate_periods"] == 0
    assert cp_sat["section_time_overlap"]["overlapping_section_slots"] == 0
    assert len(cp_sat["section_components"]) == 6
    assert all(
        item["required_periods"] == item["covered_periods"] == 2
        and item["missing_periods"] == item["excess_periods"] == item["duplicate_periods"] == 0
        for item in cp_sat["section_components"]
    )

    ga = result["GeneticAlgorithm"]
    assert ga["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    assert ga["class_only_acceptance"] is True
    assert ga["required_periods"] == ga["covered_periods"] == 12
    assert ga["missing_periods"] == ga["excess_periods"] == 0
    assert ga["duplicate_periods"] == 0
    assert ga["section_time_overlap"]["overlapping_section_slots"] == 0
    assert ga["worker_validation_status"] == "DEMAND_VALIDATED"
    assert ga["worker_accepted"] is False
    assert ga["worker_is_complete"] is True
    assert result["class_only_ga_output_roomless"] is True
    assert result["comparability"]["ga_room_representation"] == "INTERNAL_PER_SECTION_SENTINEL_NOT_RETURNED"
    assert len(ga["section_components"]) == 6
    assert all(item["required_periods"] == item["covered_periods"] == 2
               and item["duplicate_periods"] == 0
               for item in ga["section_components"])

    for candidate in (cp_sat, ga):
        assert candidate["physical_room_validation"] == "NOT_EVALUATED"
        assert candidate["publishable"] is False


def test_ga_generation_repairs_collisions_without_changing_demand_gene_identity():
    initial = [
        {"section_id": 4, "section": "II X", "subject_id": "S1", "subject_code": "L1",
         "subject_type": "L", "day": "MON", "period": 1, "room": "VIRTUAL"},
        {"section_id": 4, "section": "II X", "subject_id": "S1", "subject_code": "L1",
         "subject_type": "L", "day": "MON", "period": 1, "room": "VIRTUAL"},
        {"section_id": 4, "section": "II X", "subject_id": "S2", "subject_code": "P2",
         "subject_type": "P", "day": "MON", "period": 1, "room": "VIRTUAL"},
        {"section_id": 4, "section": "II X", "subject_id": "S2", "subject_code": "P2",
         "subject_type": "P", "day": "MON", "period": 1, "room": "VIRTUAL"},
    ]
    allowed = [("MON", period) for period in range(1, 5)]
    before_ids = [(row["section_id"], row["subject_id"], row["subject_code"], row["subject_type"])
                  for row in initial]

    result = GeneticAlgorithmOptimizer(
        population_size=12, generations=8, mutation_rate=1.0,
    ).optimize(initial, available_coordinates=allowed, output_roomless=True)
    entries = result["optimized_entries"]
    after_ids = [(row["section_id"], row["subject_id"], row["subject_code"], row["subject_type"])
                 for row in entries]

    assert result["class_coordinates_unique"] is True
    assert len(entries) == len(initial) == 4
    assert after_ids == before_ids
    assert len({(row["section_id"], row["day"], row["period"]) for row in entries}) == 4
    assert all(not any(key in row for key in ("room", "room_code", "room_id")) for row in entries)


def test_ga_refuses_to_return_duplicate_rows_when_section_demand_exceeds_available_coordinates():
    initial = [{"section_id": 4, "section": "II X", "subject_id": f"S{n}",
                "day": "MON", "period": 1} for n in range(4)]
    result = GeneticAlgorithmOptimizer(population_size=4, generations=1).optimize(
        initial, available_coordinates=[("MON", 1), ("MON", 2), ("MON", 3)]
    )

    assert result["status"] == "INFEASIBLE_CLASS_COORDINATES"
    assert result["optimized_entries"] == []
    assert result["is_validated"] is False
