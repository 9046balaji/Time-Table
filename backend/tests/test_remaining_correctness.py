import pytest

from backend.solver.conflict_checker import ConflictChecker
from backend.solver.demand_ledger import CurriculumDemandLedger, DemandItem


def make_ledger(year=None):
    sections = [{'id': 1, 'name': 'II CSE A'}]
    requirements = [{'section_id': 1, 'subject_id': 10, 'subject_code': 'DS',
                     'subject_type': 'L', 'slots_needed': 1, 'academic_year': year}]
    return CurriculumDemandLedger.build_from_section_subjects(sections, requirements)


def test_subject_code_cannot_hide_wrong_subject_id():
    report = make_ledger().reconcile_solution([
        {'section_id': 1, 'subject_code': 'DS', 'subject_id': 999, 'type': 'L'},
    ])
    assert not report.is_complete
    assert report.total_unmapped_periods == 1
    assert report.total_unscheduled_periods == 1


@pytest.mark.parametrize('year', [None, '2025-26'])
def test_required_year_cannot_be_missing_or_conflicting(year):
    report = make_ledger('2026-27').reconcile_solution([
        {'section_id': 1, 'subject_id': 10, 'subject_code': 'DS', 'academic_year': year},
    ])
    assert not report.is_complete
    assert report.total_unmapped_periods == 1


def test_exact_subject_aliases_and_year_are_accepted():
    report = make_ledger('2026-27').reconcile_solution([
        {'section_id': 1, 'subject_id': 10, 'subject_code': 'DS', 'academic_year': '2026-27'},
    ])
    assert report.is_complete


def test_candidate_cannot_self_authorize_an_unmapped_exemption():
    report = make_ledger().reconcile_solution([{
        'section_id': 1,
        'subject_code': 'UNMAPPED',
        'type': 'L',
        'approved_exemption': {
            'approved': True,
            'reason': 'candidate supplied claim',
            'approval_id': 'arbitrary-reference',
        },
    }])

    assert report.total_exempt_periods == 0
    assert report.total_unmapped_periods == 1
    assert report.total_unscheduled_periods == 1
    assert not report.is_complete


def test_trusted_exemption_still_does_not_cover_required_demand():
    report = make_ledger().reconcile_solution([{
        'section_id': 1,
        'subject_code': 'UNMAPPED',
        'type': 'L',
        'approved_exemption': {
            'approved': True,
            'reason': 'approved administrative exception',
            'approval_id': 'approved-42',
        },
    }], approved_exemption_ids={'approved-42'})

    assert report.total_exempt_periods == 1
    assert report.total_valid_covered_periods == 0
    assert report.total_unscheduled_periods == 1
    assert not report.is_complete


def test_multi_reference_section_identity_matches_only_when_all_refs_agree():
    ledger = make_ledger()

    matched = ledger.reconcile_solution([{
        'section_id': 1, 'section': 'II CSE A', 'subject_id': 10,
        'subject_code': 'DS', 'type': 'L', 'day': 'MON', 'period': 1,
    }])
    conflicting = ledger.reconcile_solution([{
        'section_id': 1, 'section': 'II CSE B', 'subject_id': 10,
        'subject_code': 'DS', 'type': 'L', 'day': 'MON', 'period': 1,
    }])

    assert matched.total_assigned_periods == 1
    assert matched.total_unmapped_periods == 0
    assert conflicting.total_assigned_periods == 0
    assert conflicting.total_unmapped_periods == 1


def test_ambiguous_demand_remains_unmapped_until_year_and_session_disambiguate():
    ledger = CurriculumDemandLedger(institution_id=1)
    for year, session in (('2025-26', 'odd'), ('2026-27', 'even')):
        ledger.add_demand_item(DemandItem(
            institution_id=1, section_id=1, section_name='II CSE A', year_level=2,
            subject_id=10, subject_code='DS', subject_name='Data Structures',
            activity_type='L', raw_required_periods=1, normalized_solver_demand=1,
            normalization_reason='test', academic_year=year, session_id=session,
        ))

    ambiguous = ledger.reconcile_solution([{
        'section_id': 1, 'subject_id': 10, 'subject_code': 'DS', 'type': 'L',
    }])
    unique = ledger.reconcile_solution([{
        'section_id': 1, 'subject_id': 10, 'subject_code': 'DS', 'type': 'L',
        'academic_year': '2026-27', 'session_id': 'even',
    }])

    assert ambiguous.total_unmapped_periods == 1
    assert ambiguous.total_assigned_periods == 0
    assert unique.total_unmapped_periods == 0
    assert unique.total_assigned_periods == 1


def test_duplicate_candidate_identity_counts_as_duplicate_after_matching():
    ledger = make_ledger()
    row = {
        'section_id': 1, 'subject_id': 10, 'subject_code': 'DS', 'type': 'L',
        'day': 'MON', 'period': 1,
    }

    report = ledger.reconcile_solution([row, dict(row)])

    assert report.total_assigned_periods == 1
    assert report.total_duplicate_periods == 1
    assert report.total_unmapped_periods == 0


def slot(**metadata):
    return dict(section='II CSE A', subject='DS', type='L', day='MON', period=3, room='601', **metadata)


@pytest.mark.parametrize('extended', [False, True])
def test_explicit_capacity_shortfall_invalidates_extended_checker(extended):
    result = ConflictChecker().detect([slot(room_capacity=66, section_strength=72)], check_extended_rules=extended)
    assert result.capacity_clashes == 1
    assert not result.is_valid
    assert any(d.clash_type == 'CAPACITY' for d in result.details)


@pytest.mark.parametrize('metadata', [{}, {'room_capacity': 66}, {'room_capacity': -1, 'strength': 60}])
def test_missing_or_invalid_capacity_evidence_cannot_pass(metadata):
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix([slot(**metadata)])
    assert matrix['rules']['HC-05']['status'] == 'NOT_EVALUATED'
    assert matrix['rules']['HC-05']['evaluated_items_count'] == 0
    assert not matrix['is_valid']


def test_explicit_capacity_fit_is_evaluated():
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix([slot(room_capacity=66, strength=60)])
    assert matrix['rules']['HC-05']['status'] == 'PASS'
    assert matrix['rules']['HC-05']['evaluated_items_count'] == 1


def test_zero_capacity_is_not_replaced_by_a_default():
    result = ConflictChecker().detect([slot(room_capacity=0, strength=1)], check_extended_rules=True)
    assert result.capacity_clashes == 1
