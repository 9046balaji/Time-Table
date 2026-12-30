"""Capacity evidence must come from the configured tenant's master records."""

import pytest

from solver.conflict_checker import ConflictChecker
from solver.independent_reference_validator import validate_schedule_independently


def check(capacity=30, enrollment=35, **overrides):
    entry = {
        "section_id": 7, "section": "X", "subject_code": "Q", "subject_type": "L",
        "room_id": 1, "room": "A", "day": "MON", "period": 1,
        "room_capacity": 100, "section_strength": 1, **overrides,
    }
    context = {
        "sections": [{"id": 7, "name": "X", "student_count": enrollment}],
        "rooms": [{"id": 1, "code": "A", "capacity": capacity}, {"id": 2, "code": "1", "capacity": 99}],
    }
    return (
        validate_schedule_independently([entry], **context),
        ConflictChecker().detect([entry], context=context),
    )


@pytest.mark.parametrize("room", ["A", None])
def test_capacity_overrides_do_not_mask_overflow(room):
    reference, checker = check(room=room)
    assert "CAPACITY_EXCEEDED" in reference.violations
    assert checker.capacity_clashes == 1


@pytest.mark.parametrize("bad", [True, None, 2.5, float("inf"), "NaN", -1])
@pytest.mark.parametrize("field", ["capacity", "enrollment"])
def test_invalid_master_counts_do_not_pass(field, bad):
    reference, checker = check(**{field: bad})
    assert not reference.valid
    assert checker.capacity_unevaluated_items == 1


@pytest.mark.parametrize("overrides", [{"room_id": 999}, {"section_id": 999}, {"room": "VIRTUAL"}])
def test_unknown_or_inconsistent_identity_cannot_pass(overrides):
    reference, checker = check(**overrides)
    assert not reference.valid
    assert checker.capacity_unevaluated_items == 1


def test_exact_fit_is_valid():
    reference, checker = check(capacity="35", enrollment=35.0)
    assert reference.valid
    assert checker.capacity_evaluated_items == 1
    assert not checker.capacity_clashes


def test_legacy_section_name_in_id_still_uses_master_strength():
    reference, checker = check(section_id="X")
    assert "CAPACITY_EXCEEDED" in reference.violations
    assert checker.capacity_clashes == 1


@pytest.mark.parametrize("bad_batch", [None, [], [{"student_count": 18}, {"student_count": "bad"}]])
def test_invalid_batch_evidence_is_not_silently_replaced(bad_batch):
    entry = {
        "section_id": 7, "section": "X", "subject_code": "Q", "subject_type": "P",
        "room_id": 1, "room": "A", "day": "MON", "period": 1,
    }
    context = {
        "sections": [{"id": 7, "name": "X", "student_count": 35}],
        "rooms": [{"id": 1, "code": "A", "capacity": 21}],
        "subject_profiles": {"Q": {"lab_batch_required": True}},
        "section_batches": {7: bad_batch},
    }
    assert not validate_schedule_independently([entry], **context).valid
    assert ConflictChecker().detect([entry], context=context).capacity_unevaluated_items == 1
