"""Bounded aggregate diagnostics for timetable demand completeness."""

import pytest

from backend.solver.demand_ledger import CurriculumDemandLedger


def test_demand_report_serializes_complete_unscheduled_totals_by_year_and_component():
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[
            {"id": "y2", "name": "II AIML-A", "year_level": 2},
            {"id": "y3", "name": "III AIML-A", "year_level": 3},
        ],
        section_subjects=[
            {"section_id": "y2", "subject_code": "DS", "subject_type": "L", "slots_needed": 2},
            {"section_id": "y2", "subject_code": "AI(P)", "subject_type": "P", "slots_needed": 2},
            {"section_id": "y3", "subject_code": "OS", "subject_type": "L", "slots_needed": 1},
        ],
        institution_id=7,
        inject_institutional_slots=False,
    )

    report = ledger.reconcile_solution([
        {"institution_id": 7, "section_id": "y2", "subject_code": "DS", "type": "L",
         "day": "MON", "period": 1},
    ]).to_dict()

    assert report["total_unscheduled_periods"] == 4
    assert report["unscheduled_by_year_component"] == [
        {"year_level": 2, "component": "L", "demand_items": 1,
         "normalized_demand_periods": 2, "assigned_periods": 1,
         "unscheduled_periods": 1, "excess_periods": 0},
        {"year_level": 2, "component": "P", "demand_items": 1,
         "normalized_demand_periods": 2, "assigned_periods": 0,
         "unscheduled_periods": 2, "excess_periods": 0},
        {"year_level": 3, "component": "L", "demand_items": 1,
         "normalized_demand_periods": 1, "assigned_periods": 0,
         "unscheduled_periods": 1, "excess_periods": 0},
    ]


@pytest.mark.no_db
def test_demand_report_preserves_all_component_discrepancies_beyond_old_limit():
    count = 144
    sections = [
        {"id": f"synthetic-{index:03d}", "name": f"II SYN-{index:03d}", "year_level": 2}
        for index in range(count)
    ]
    section_subjects = [
        {"section_id": section["id"], "subject_code": "SYN101", "subject_type": "L", "slots_needed": 1}
        for section in sections
    ]

    report = CurriculumDemandLedger.build_from_section_subjects(
        sections=sections,
        section_subjects=section_subjects,
        institution_id=7,
        inject_institutional_slots=False,
    ).reconcile_solution([]).to_dict()

    assert report["discrepancies_count"] == count
    assert len(report["discrepancies"]) == count
    assert {item["section"] for item in report["discrepancies"]} == {section["name"] for section in sections}


@pytest.mark.no_db
def test_unexplained_demand_reduction_blocks_global_section_and_hc04_completeness():
    from backend.solver.conflict_checker import ConflictChecker

    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": "sec-1", "name": "II SYN-A", "year_level": 2}],
        section_subjects=[{
            "section_id": "sec-1", "subject_id": "subject-1",
            "subject_code": "SYN101", "subject_type": "L", "slots_needed": 2,
        }],
        institution_id=7,
        inject_institutional_slots=False,
    )
    # Simulate an unapproved normalization reducing a required 2-period
    # component to 1 period. Scheduling the reduced target must not count as
    # complete coverage of the original requirement.
    ledger.items[0].normalized_solver_demand = 1
    candidate = [{
        "institution_id": 7,
        "section_id": "sec-1",
        "section": "II SYN-A",
        "subject_code": "SYN101",
        "subject_type": "L",
        "entry_type": "L",
        "day": "MON",
        "period": 1,
    }]

    report = ledger.reconcile_solution(candidate)
    assert report.unexplained_demand_reductions == 1
    assert report.is_complete is False
    assert report.section_summaries["II SYN-A"].is_complete is False

    hc04 = ConflictChecker().generate_constraint_satisfaction_matrix(
        candidate, demand_ledger=report
    )["rules"]["HC-04"]
    assert hc04["status"] == "FAIL"
    assert hc04["violations_count"] == 1
    assert "1 unexplained demand reductions" in hc04["evidence"]


@pytest.mark.no_db
def test_documented_upper_year_library_reduction_remains_valid():
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": "sec-3", "name": "III SYN-A", "year_level": 3}],
        section_subjects=[
            {"section_id": "sec-3", "subject_id": "subject-1",
             "subject_code": "SYN101", "subject_type": "L", "slots_needed": 1},
            {"section_id": "sec-3", "subject_id": "library-1",
             "subject_code": "LIBRARY", "subject_type": "LIB", "slots_needed": 2},
        ],
        institution_id=7,
        inject_institutional_slots=False,
    )
    report = ledger.reconcile_solution([{
        "institution_id": 7,
        "section_id": "sec-3",
        "section": "III SYN-A",
        "subject_code": "SYN101",
        "subject_type": "L",
        "entry_type": "L",
        "day": "MON",
        "period": 1,
    }])

    assert report.unexplained_demand_reductions == 0
    assert report.total_normalized_demand == 1
    assert report.is_complete is True
    assert report.section_summaries["III SYN-A"].is_complete is True
