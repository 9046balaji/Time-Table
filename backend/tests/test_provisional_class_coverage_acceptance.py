import pytest

from backend.app.services.provisional_class_coverage_acceptance import (
    PROFILE,
    ClassCoverageAcceptanceError,
    accept_provisional_class_coverage,
)


def _report(**overrides):
    value = {
        "is_complete": True,
        "total_normalized_demand": 3,
        "total_valid_covered_periods": 3,
        "total_candidate_assignment_periods": 3,
        "total_unscheduled_periods": 0,
        "total_excess_periods": 0,
        "total_unmapped_periods": 0,
        "total_duplicate_periods": 0,
        "section_details": [{
            "section_name": "II AIML-A",
            "normalized_required_periods": 3,
            "valid_covered_periods": 3,
            "missing_periods": 0,
            "is_complete": True,
            "items": [{
                "subject_id": "DS-L", "subject_code": "DS", "activity_type": "L",
                "normalized_required_periods": 3, "valid_covered_periods": 3,
                "missing_periods": 0, "excess_periods": 0, "duplicate_periods": 0,
            }],
        }],
    }
    value.update(overrides)
    return value


def _entries():
    return [
        {"section": "II AIML-A", "day": "MON", "period": 1},
        {"section": "II AIML-A", "day": "MON", "period": 2},
        {"section": "II AIML-A", "day": "TUE", "period": 1},
    ]


def test_accepts_exact_section_demand_and_does_not_claim_readiness():
    matrix = {"rules": {
        "HC-01": {"status": "PASS", "violations_count": 0},
        "HC-05": {"status": "PASS", "violations_count": 0},
        "HC-06": {"status": "PASS", "violations_count": 0},
        "P02-GPU-ROOMS": {"status": "PASS", "violations_count": 0},
    }}
    result = accept_provisional_class_coverage(
        demand_report=_report(), entries=_entries(), constraint_matrix=matrix,
    )

    assert result["acceptance_profile"] == PROFILE
    assert result["class_coverage_status"] == "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND"
    assert result["required_periods"] == result["covered_periods"] == 3
    assert result["sections"] == 1
    assert result["room_assignment_status"] == "OUT_OF_SCOPE"
    assert result["room_rule_status"] == "DEFERRED"
    assert result["academic_policy_status"] == "UNVERIFIED"
    assert result["staffing_status"] == "UNVERIFIED"
    assert result["publishable"] is False
    assert result["constraint_matrix"]["is_valid"] is False
    assert result["constraint_matrix"]["operational_validation_status"] == "NOT_EVALUATED"
    assert all(
        rule["status"] == "DEFERRED"
        for rule in result["constraint_matrix"]["rules"].values()
    )
    # Input is copied so the source diagnostic cannot be rewritten in place.
    assert matrix["rules"]["HC-01"]["status"] == "PASS"


def test_solver_status_demotion_diagnostics_do_not_change_complete_class_coverage():
    from backend.solver.diagnostics import build_status_demotion_reasons

    reasons = build_status_demotion_reasons(
        engine_status="OPTIMAL",
        demand_report={
            "is_complete": False,
            "total_unscheduled_periods": 1,
            "total_excess_periods": 0,
            "total_unmapped_periods": 0,
            "total_duplicate_periods": 0,
        },
        inherited_faculty_consecutive_conflicts=[],
    )
    accepted = accept_provisional_class_coverage(
        demand_report=_report(), entries=_entries(),
    )

    assert isinstance(reasons, dict)
    assert reasons["returned_status"] == "PARTIAL"
    assert reasons["reasons"] == ["DEMAND_LEDGER_INCOMPLETE"]
    assert accepted["class_coverage_status"] == "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND"
    assert accepted["accepted"] is True
    assert accepted["publishable"] is False


def test_rejects_selected_section_missing_from_source_demand_report():
    report = _report()
    entries = _entries()
    with pytest.raises(ClassCoverageAcceptanceError, match="no complete source-demand evidence: II B"):
        accept_provisional_class_coverage(
            demand_report=report,
            entries=entries,
            expected_sections={"II AIML-A", "II B"},
        )


def test_rejects_demand_report_outside_selected_section_scope():
    report = _report(section_details=[
        *_report()["section_details"],
        {
            "section_name": "II B", "normalized_required_periods": 0,
            "valid_covered_periods": 0, "missing_periods": 0, "is_complete": True,
            "items": [{
                "subject_id": "X", "subject_code": "X", "activity_type": "L",
                "normalized_required_periods": 0, "valid_covered_periods": 0,
                "missing_periods": 0, "excess_periods": 0, "duplicate_periods": 0,
            }],
        },
    ])
    entries = _entries()
    with pytest.raises(ClassCoverageAcceptanceError, match="outside the selected scope: II B"):
        accept_provisional_class_coverage(
            demand_report=report,
            entries=entries,
            expected_sections={"II AIML-A"},
        )


@pytest.mark.parametrize("field,value", [
    ("is_complete", False),
    ("total_unscheduled_periods", 1),
    ("total_excess_periods", 1),
    ("total_unmapped_periods", 1),
    ("total_duplicate_periods", 1),
    ("total_valid_covered_periods", 2),
    ("total_candidate_assignment_periods", 4),
])
def test_rejects_non_exact_demand_reconciliation(field, value):
    with pytest.raises(ClassCoverageAcceptanceError):
        accept_provisional_class_coverage(
            demand_report=_report(**{field: value}), entries=_entries(),
        )


def test_rejects_section_level_incomplete_demand_even_if_totals_claim_complete():
    report = _report(section_details=[{
        "section_name": "II AIML-A",
        "normalized_required_periods": 3,
        "valid_covered_periods": 2,
        "missing_periods": 1,
        "is_complete": False,
        "items": [{
            "subject_id": "DS-L", "subject_code": "DS", "activity_type": "L",
            "normalized_required_periods": 3, "valid_covered_periods": 2,
            "missing_periods": 1, "excess_periods": 0, "duplicate_periods": 0,
        }],
    }])
    with pytest.raises(ClassCoverageAcceptanceError, match="Section II AIML-A"):
        accept_provisional_class_coverage(demand_report=report, entries=_entries())


def test_rejects_overlapping_section_periods():
    entries = _entries()
    entries[2] = {"section": "II AIML-A", "day": "MON", "period": 2}
    with pytest.raises(ClassCoverageAcceptanceError, match="Section-time overlap"):
        accept_provisional_class_coverage(demand_report=_report(), entries=entries)


def test_rejects_candidate_row_count_mismatch():
    with pytest.raises(ClassCoverageAcceptanceError, match="row count"):
        accept_provisional_class_coverage(demand_report=_report(), entries=_entries()[:-1])


def test_rejects_candidate_periods_assigned_to_wrong_section():
    entries = [dict(row, section="II B") for row in _entries()]
    with pytest.raises(ClassCoverageAcceptanceError, match="counts by section"):
        accept_provisional_class_coverage(
            demand_report=_report(), entries=entries,
            expected_sections={"II AIML-A"},
        )


def test_rejects_incomplete_component_even_if_section_total_claims_complete():
    report = _report(section_details=[{
        "section_name": "II AIML-A", "normalized_required_periods": 3,
        "valid_covered_periods": 3, "missing_periods": 0, "is_complete": True,
        "items": [{
            "subject_id": "DS-L", "subject_code": "DS", "activity_type": "L",
            "normalized_required_periods": 3, "valid_covered_periods": 2,
            "missing_periods": 1, "excess_periods": 0, "duplicate_periods": 0,
        }],
    }])
    with pytest.raises(ClassCoverageAcceptanceError, match="course component DS"):
        accept_provisional_class_coverage(demand_report=report, entries=_entries())


def test_rejects_zero_demand_and_malformed_slot_identity():
    zero_report = _report(
        total_normalized_demand=0,
        total_valid_covered_periods=0,
        total_candidate_assignment_periods=0,
        section_details=[{
            "section_name": "II AIML-A", "normalized_required_periods": 0,
            "valid_covered_periods": 0, "missing_periods": 0, "is_complete": True,
            "items": [{
                "subject_id": "DS-L", "subject_code": "DS", "activity_type": "L",
                "normalized_required_periods": 0, "valid_covered_periods": 0,
                "missing_periods": 0, "excess_periods": 0, "duplicate_periods": 0,
            }],
        }],
    )
    with pytest.raises(ClassCoverageAcceptanceError, match="zero-demand"):
        accept_provisional_class_coverage(demand_report=zero_report, entries=[_entries()[0]])
    malformed = _entries()
    malformed[0] = {"section": "II AIML-A", "day": "SUN", "period": 1}
    with pytest.raises(ClassCoverageAcceptanceError, match="weekday"):
        accept_provisional_class_coverage(demand_report=_report(), entries=malformed)


def test_accepts_duplicate_display_names_when_stable_section_ids_are_present():
    section_details = []
    for section_id in (101, 202):
        section_details.append({
            "section_id": section_id,
            "section_name": "II CSE-A",
            "normalized_required_periods": 1,
            "valid_covered_periods": 1,
            "missing_periods": 0,
            "is_complete": True,
            "items": [{
                "subject_id": "DS-L", "subject_code": "DS", "activity_type": "L",
                "normalized_required_periods": 1, "valid_covered_periods": 1,
                "missing_periods": 0, "excess_periods": 0, "duplicate_periods": 0,
            }],
        })
    report = _report(
        total_normalized_demand=2,
        total_valid_covered_periods=2,
        total_candidate_assignment_periods=2,
        section_details=section_details,
    )
    entries = [
        {"section_id": 101, "section": "II CSE-A", "day": "MON", "period": 1},
        {"section_record_id": 202, "section_name": "II CSE-A", "day": "MON", "period": 1},
    ]

    accepted = accept_provisional_class_coverage(
        demand_report=report, entries=entries, expected_sections={101, 202},
    )

    assert accepted["accepted"] is True
    assert accepted["sections"] == 2


def test_rejects_name_only_candidate_when_report_label_is_ambiguous():
    section_details = []
    for section_id in (101, 202):
        section_details.append({
            "section_id": section_id,
            "section_name": "II CSE-A",
            "normalized_required_periods": 1,
            "valid_covered_periods": 1,
            "missing_periods": 0,
            "is_complete": True,
            "items": [{
                "subject_id": "DS-L", "subject_code": "DS", "activity_type": "L",
                "normalized_required_periods": 1, "valid_covered_periods": 1,
                "missing_periods": 0, "excess_periods": 0, "duplicate_periods": 0,
            }],
        })
    report = _report(
        total_normalized_demand=2,
        total_valid_covered_periods=2,
        total_candidate_assignment_periods=2,
        section_details=section_details,
    )

    with pytest.raises(ClassCoverageAcceptanceError, match="ambiguous"):
        accept_provisional_class_coverage(
            demand_report=report,
            entries=[
                {"section": "II CSE-A", "day": "MON", "period": 1},
                {"section": "II CSE-A", "day": "TUE", "period": 1},
            ],
            expected_sections={101, 202},
        )


def test_stable_section_id_cannot_be_overridden_by_another_unique_name():
    report = _report(section_details=[{
        "section_id": 101,
        "section_name": "II AIML-A",
        "normalized_required_periods": 3,
        "valid_covered_periods": 3,
        "missing_periods": 0,
        "is_complete": True,
        "items": [{
            "subject_id": "DS-L", "subject_code": "DS", "activity_type": "L",
            "normalized_required_periods": 3, "valid_covered_periods": 3,
            "missing_periods": 0, "excess_periods": 0, "duplicate_periods": 0,
        }],
    }])

    with pytest.raises(ClassCoverageAcceptanceError, match="conflicts"):
        accept_provisional_class_coverage(
            demand_report=report,
            entries=[
                {"section_id": 101, "section": "II B", "day": "MON", "period": 1},
                {"section_id": 101, "section": "II B", "day": "MON", "period": 2},
                {"section_id": 101, "section": "II B", "day": "TUE", "period": 1},
            ],
        )
