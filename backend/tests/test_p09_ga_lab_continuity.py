import pytest
from backend.solver.genetic_algorithm import GeneticAlgorithmOptimizer
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.constraints import ConstraintRules


def test_ga_atomic_lab_repair_enforces_continuity_and_valid_start_periods():
    # Initial entries with lab periods split and placed at invalid starting periods
    initial = [
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS201", "subject_type": "L",
         "day": "MON", "period": 1, "continuous_slots": 1, "span_periods": 1, "room": "VIRTUAL"},
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS201", "subject_type": "L",
         "day": "MON", "period": 3, "continuous_slots": 1, "span_periods": 1, "room": "VIRTUAL"},
        # Lab CS202P with 2 slots colliding at invalid period 2 (morning break)
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS202P", "subject_type": "P",
         "day": "MON", "period": 2, "continuous_slots": 2, "span_periods": 2, "room": "VIRTUAL"},
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS202P", "subject_type": "P",
         "day": "MON", "period": 2, "continuous_slots": 2, "span_periods": 2, "room": "VIRTUAL"},
    ]

    ga = GeneticAlgorithmOptimizer(population_size=15, generations=20, mutation_rate=0.1)
    res = ga.optimize(initial, output_roomless=True, validation_context={"sections": [], "rooms": []})

    assert res["is_validated"] is True
    assert res["validation_passed"] is True
    assert res["hard_violations"] == 0
    assert len(res["optimized_entries"]) == 4

    # Audit with ConflictChecker extended rules
    checker = ConflictChecker()
    entries_for_check = [dict(e, room="VIRTUAL") for e in res["optimized_entries"]]
    report = checker.detect(entries_for_check, check_extended_rules=True)

    assert report.total_hard_violations == 0
    assert report.lab_continuity_clashes == 0
    assert report.lab_start_period_clashes == 0

    # Specifically check the two lab slots
    lab_slots = [e for e in res["optimized_entries"] if e["subject_code"] == "CS202P"]
    assert len(lab_slots) == 2
    assert lab_slots[0]["day"] == lab_slots[1]["day"]
    p1 = min(lab_slots[0]["period"], lab_slots[1]["period"])
    p2 = max(lab_slots[0]["period"], lab_slots[1]["period"])
    assert p2 == p1 + 1
    assert p1 in ConstraintRules.VALID_LAB_START_PERIODS


def test_ga_mutation_preserves_atomic_lab_blocks():
    initial = [
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS201", "subject_type": "L",
         "day": "MON", "period": 1, "continuous_slots": 1, "span_periods": 1, "room": "VIRTUAL"},
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS202P", "subject_type": "P",
         "day": "TUE", "period": 3, "continuous_slots": 2, "span_periods": 2, "room": "VIRTUAL"},
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS202P", "subject_type": "P",
         "day": "TUE", "period": 4, "continuous_slots": 2, "span_periods": 2, "room": "VIRTUAL"},
    ]

    # Run with 100% mutation rate to aggressively exercise lab pair mutation
    ga = GeneticAlgorithmOptimizer(population_size=10, generations=15, mutation_rate=1.0)
    res = ga.optimize(initial, output_roomless=True, validation_context={"sections": [], "rooms": []})

    assert res["is_validated"] is True
    assert res["hard_violations"] == 0

    checker = ConflictChecker()
    report = checker.detect([dict(e, room="VIRTUAL") for e in res["optimized_entries"]], check_extended_rules=True)
    assert report.total_hard_violations == 0
    assert report.lab_continuity_clashes == 0
    assert report.lab_start_period_clashes == 0

    lab_slots = [e for e in res["optimized_entries"] if e["subject_code"] == "CS202P"]
    assert len(lab_slots) == 2
    assert lab_slots[0]["day"] == lab_slots[1]["day"]
    p1 = min(lab_slots[0]["period"], lab_slots[1]["period"])
    p2 = max(lab_slots[0]["period"], lab_slots[1]["period"])
    assert p2 == p1 + 1
    assert p1 in ConstraintRules.VALID_LAB_START_PERIODS


def test_ga_handles_multiple_distinct_labs_in_section():
    initial = [
        # Lab A: 2 periods
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS202P", "subject_type": "P",
         "day": "MON", "period": 1, "continuous_slots": 2, "span_periods": 2, "room": "VIRTUAL"},
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS202P", "subject_type": "P",
         "day": "MON", "period": 1, "continuous_slots": 2, "span_periods": 2, "room": "VIRTUAL"},
        # Lab B: 2 periods
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS204P", "subject_type": "P",
         "day": "MON", "period": 1, "continuous_slots": 2, "span_periods": 2, "room": "VIRTUAL"},
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS204P", "subject_type": "P",
         "day": "MON", "period": 1, "continuous_slots": 2, "span_periods": 2, "room": "VIRTUAL"},
        # Theory lectures: 3 periods
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS201", "subject_type": "L",
         "day": "MON", "period": 1, "continuous_slots": 1, "span_periods": 1, "room": "VIRTUAL"},
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS201", "subject_type": "L",
         "day": "MON", "period": 1, "continuous_slots": 1, "span_periods": 1, "room": "VIRTUAL"},
        {"section_id": "II CS-A", "section": "II CS-A", "subject_code": "CS201", "subject_type": "L",
         "day": "MON", "period": 1, "continuous_slots": 1, "span_periods": 1, "room": "VIRTUAL"},
    ]

    ga = GeneticAlgorithmOptimizer(population_size=20, generations=25, mutation_rate=0.2)
    res = ga.optimize(initial, output_roomless=True, validation_context={"sections": [], "rooms": []})

    assert res["is_validated"] is True
    assert res["hard_violations"] == 0
    assert len(res["optimized_entries"]) == 7

    checker = ConflictChecker()
    report = checker.detect([dict(e, room="VIRTUAL") for e in res["optimized_entries"]], check_extended_rules=True)
    assert report.total_hard_violations == 0
    assert report.lab_continuity_clashes == 0
    assert report.lab_start_period_clashes == 0

