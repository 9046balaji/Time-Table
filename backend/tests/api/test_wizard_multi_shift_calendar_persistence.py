import pytest

from types import SimpleNamespace

from app.api.v1.wizard_solve import (
    _index_version_slot_ids_by_shift,
    _working_days_by_shift_from_calendar_rows,
)


@pytest.mark.no_db
def test_version_slot_id_index_preserves_same_coordinate_across_shifts():
    indexed = _index_version_slot_ids_by_shift({
        "MORNING": {("MON", 1): 101},
        "EVENING": {("MON", 1): 202},
    })

    assert indexed[("MORNING", "MON", 1)] == 101
    assert indexed[("EVENING", "MON", 1)] == 202


@pytest.mark.no_db
def test_wizard_calendar_weekdays_remain_shift_scoped():
    rows = [
        SimpleNamespace(shift_id="MORNING", day="MON"),
        SimpleNamespace(shift_id="MORNING", day="WED"),
        SimpleNamespace(shift_id="EVENING", day="TUE"),
        SimpleNamespace(shift_id="EVENING", day="THU"),
    ]

    assert _working_days_by_shift_from_calendar_rows(
        rows, {"MORNING", "EVENING"}, ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    ) == {"EVENING": ["TUE", "THU"], "MORNING": ["MON", "WED"]}


@pytest.mark.no_db
def test_wizard_calendar_weekdays_fall_back_per_shift_when_unconfigured():
    rows = [SimpleNamespace(shift_id="MORNING", day="SUN")]

    assert _working_days_by_shift_from_calendar_rows(
        rows, {"MORNING", "EVENING"}, ["MON", "TUE", "WED"]
    ) == {"EVENING": ["MON", "TUE", "WED"], "MORNING": ["SUN"]}


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("scoped_maps", "message"),
    [
        ({"morning": {("MON", 1): 1}, "MORNING": {("TUE", 1): 2}}, "duplicate"),
        ({"MORNING": {("MON", True): 1}}, "Invalid persisted calendar coordinate"),
        ({"MORNING": {"MON-1": 1}}, "Invalid persisted calendar coordinate"),
    ],
)
def test_version_slot_id_index_fails_closed_for_ambiguous_input(scoped_maps, message):
    with pytest.raises(ValueError, match=message):
        _index_version_slot_ids_by_shift(scoped_maps)
