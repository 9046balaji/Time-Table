from types import SimpleNamespace

import pytest

from app.services.roomless_class_placement_contract import (
    build_roomless_class_placement_snapshot,
    verify_roomless_class_placement_snapshot,
)


def _row(entry_id=10, *, room_id=None, faculty_ids=None):
    return SimpleNamespace(
        id=entry_id, institution_id=1, section_id=2, subject_id=3,
        time_slot_id=4, room_id=room_id, faculty_ids=faculty_ids,
    )


def _candidate(**overrides):
    return {
        "section_subject_record_id": 5, "activity_type": "L",
        "day": "MON", "period": 1, **overrides,
    }


def _read_row(entry_id=10, **overrides):
    return {
        "id": entry_id, "institution_id": 1, "section_id": 2,
        "subject_id": 3, "time_slot_id": 4, "day": "MON", "period": 1,
        "room_id": None, "faculty_ids": [], **overrides,
    }


def test_roomless_snapshot_round_trips_persisted_class_identity():
    snapshot = build_roomless_class_placement_snapshot([(_row(), _candidate())])
    verified = verify_roomless_class_placement_snapshot(snapshot, [_read_row()])
    assert verified["acceptance_profile"] == "PROVISIONAL_CLASS_COVERAGE_ONLY"
    assert verified["room_assignment_status"] == "OUT_OF_SCOPE"
    assert verified["publishable"] is False
    assert verified["placements"][0]["section_subject_id"] == 5


@pytest.mark.parametrize("candidate", [
    _candidate(section_subject_record_id=None),
    _candidate(activity_type="UNKNOWN"),
])
def test_roomless_snapshot_rejects_missing_or_unknown_component_identity(candidate):
    with pytest.raises(ValueError):
        build_roomless_class_placement_snapshot([(_row(), candidate)])


@pytest.mark.parametrize("row", [
    _row(room_id=99),
    _row(faculty_ids=[8]),
])
def test_roomless_snapshot_never_accepts_room_or_faculty_bindings(row):
    with pytest.raises(ValueError, match="no physical room or faculty"):
        build_roomless_class_placement_snapshot([(row, _candidate())])


def test_readback_rejects_tampering_and_row_mismatch():
    snapshot = build_roomless_class_placement_snapshot([(_row(), _candidate())])
    changed = dict(snapshot)
    changed["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="digest mismatch"):
        verify_roomless_class_placement_snapshot(changed, [_read_row()])
    with pytest.raises(ValueError, match="time_slot_id mismatch"):
        verify_roomless_class_placement_snapshot(snapshot, [_read_row(time_slot_id=9)])
    with pytest.raises(ValueError, match="roomless/staffing-unverified"):
        verify_roomless_class_placement_snapshot(snapshot, [_read_row(room_id=99)])


@pytest.mark.parametrize('field,value', [
    ('institution_id', 99), ('section_id', 99), ('subject_id', 99),
    ('day', 'TUE'), ('period', 2),
])
def test_readback_rejects_identity_and_coordinate_mismatch(field, value):
    snapshot = build_roomless_class_placement_snapshot([(_row(), _candidate())])
    with pytest.raises(ValueError, match=f'{field} mismatch'):
        verify_roomless_class_placement_snapshot(snapshot, [_read_row(**{field: value})])


@pytest.mark.parametrize('rows', [[], [_read_row(), _read_row()], [_read_row(entry_id=11)]])
def test_readback_rejects_missing_duplicate_or_unbound_rows(rows):
    snapshot = build_roomless_class_placement_snapshot([(_row(), _candidate())])
    with pytest.raises(ValueError):
        verify_roomless_class_placement_snapshot(snapshot, rows)
