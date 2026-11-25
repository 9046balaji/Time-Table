"""Demand traces expose exact source identities and provisional adjustments."""
from backend.solver.demand_ledger import CurriculumDemandLedger


def test_provisional_source_demand_preserves_identity_and_periods():
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": "III A", "year_level": 3}],
        section_subjects=[{"section_id": "III A", "section_subject_record_id": 42,
                           "subject_code": "LIBRARY", "subject_type": "LIBRARY", "slots_needed": 2}],
        apply_academic_normalizations=False,
    )
    item = ledger.reconcile_solution([]).to_dict()["section_details"][0]["items"][0]
    assert item["section_subject_record_id"] == 42
    assert item["raw_required_periods"] == item["normalized_required_periods"] == 2
    assert item["adjustment_periods"] == 0
    assert item["adjustment_status"] == "SOURCE_UNCHANGED"


def test_legacy_library_reduction_is_visible_and_requires_policy_review():
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        sections=[{"id": "III A", "year_level": 3}],
        section_subjects=[{"section_id": "III A", "section_subject_record_id": 42,
                           "subject_code": "LIBRARY", "subject_type": "LIBRARY", "slots_needed": 2}],
        apply_academic_normalizations=True,
    )
    item = ledger.reconcile_solution([]).to_dict()["section_details"][0]["items"][0]
    assert item["raw_required_periods"] == 2
    assert item["normalized_required_periods"] == 0
    assert item["adjustment_periods"] == -2
    assert item["adjustment_status"] == "POLICY_OR_INJECTION_REVIEW_REQUIRED"
