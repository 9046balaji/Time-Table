import pytest

from app.api.v1.wizard_solve import _index_version_slot_ids_by_shift


@pytest.mark.no_db
def test_wizard_persistence_indexes_duplicate_coordinates_by_shift():
    indexed = _index_version_slot_ids_by_shift({
        "morning": {("MON", 1): 101, ("MON", 2): 102},
        "EVENING": {("MON", 1): 201, ("MON", 2): 202},
    })

    assert indexed == {
        ("MORNING", "MON", 1): 101,
        ("MORNING", "MON", 2): 102,
        ("EVENING", "MON", 1): 201,
        ("EVENING", "MON", 2): 202,
    }


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("maps", "message"),
    [
        ({"MORNING": {("MON", 1): 1}, "morning": {("TUE", 1): 2}}, "duplicate persisted calendar shift"),
        ({"MORNING": {("MON", 0): 1}}, "Invalid persisted calendar coordinate"),
        ({"MORNING": {"MON_1": 1}}, "Invalid persisted calendar coordinate"),
    ],
)
def test_wizard_persistence_rejects_ambiguous_shift_slot_maps(maps, message):
    with pytest.raises(ValueError, match=message):
        _index_version_slot_ids_by_shift(maps)
