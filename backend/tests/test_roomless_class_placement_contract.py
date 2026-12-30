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
        "section_id": 2, "subject_id": 3, "time_slot_id": 4,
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


@pytest.mark.parametrize("activity", [
    "LIB", "LIBRARY", "SL_EL", "SL", "MINORS", "HONORS", "M_H", "COUNSELLING",
    "MENTORING", "CRT", "OE", "OPEN_ELECTIVE", "IKS", "NPTEL", "MOOC", "IIC", "IDP",
])
def test_special_placement_preserves_activity_and_digest(activity):
    snapshot = build_roomless_class_placement_snapshot([(_row(), _candidate(activity_type=activity))])
    verified = verify_roomless_class_placement_snapshot(snapshot, [_read_row()])
    assert verified["publishable"] is False
    assert verified["placements"][0]["component_type"] == activity
    snapshot["placements"][0]["component_type"] = "L"
    with pytest.raises(ValueError):
        verify_roomless_class_placement_snapshot(snapshot, [_read_row()])


@pytest.mark.parametrize("candidate", [
    _candidate(activity_type="", entry_type="L"),
    _candidate(activity_type="INVALID"),
    _candidate(section_subject_record_id=None),
    _candidate(activity_type="UNKNOWN"),
])
def test_roomless_snapshot_rejects_missing_or_unknown_component_identity(candidate):
    with pytest.raises(ValueError):
        build_roomless_class_placement_snapshot([(_row(), candidate)])


@pytest.mark.parametrize("field,value", [
    ("section_id", 99), ("subject_id", 99), ("time_slot_id", 99),
    ("section_id", None), ("subject_id", None), ("time_slot_id", None),
])
def test_roomless_snapshot_binds_candidate_to_flushed_identity(field, value):
    with pytest.raises(ValueError, match=field):
        build_roomless_class_placement_snapshot([(_row(), _candidate(**{field: value}))])


def test_roomless_snapshot_uses_numeric_section_record_id_when_solver_key_is_name():
    candidate = _candidate(section_id="II SYN-A", section_record_id=2)
    snapshot = build_roomless_class_placement_snapshot([(_row(), candidate)])
    assert snapshot["placements"][0]["section_id"] == 2


def test_roomless_snapshot_rejects_mismatched_section_record_id():
    candidate = _candidate(section_id="II SYN-A", section_record_id=99)
    with pytest.raises(ValueError, match="section_id"):
        build_roomless_class_placement_snapshot([(_row(), candidate)])


@pytest.mark.parametrize(("row", "message"), [
    (_row(room_id=99), "physical room assignment"),
    (_row(faculty_ids=[8]), "faculty assignment"),
])
def test_roomless_snapshot_never_accepts_room_or_faculty_bindings(row, message):
    with pytest.raises(ValueError, match=message):
        build_roomless_class_placement_snapshot([(row, _candidate())])


def test_readback_rejects_tampering_and_row_mismatch():
    snapshot = build_roomless_class_placement_snapshot([(_row(), _candidate())])
    changed = dict(snapshot)
    changed["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="digest mismatch"):
        verify_roomless_class_placement_snapshot(changed, [_read_row()])
    with pytest.raises(ValueError, match="time_slot_id mismatch"):
        verify_roomless_class_placement_snapshot(snapshot, [_read_row(time_slot_id=9)])
    with pytest.raises(ValueError, match="roomless class-placement profile"):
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


@pytest.mark.parametrize("field,value", [
    ("publishable", True), ("acceptance_profile", "OPERATIONAL"),
    ("staffing_status", "VERIFIED"), ("room_assignment_status", "ASSIGNED"),
    ("time_basis", "OTHER"), ("schema_version", "other"),
])
def test_roomless_snapshot_rejects_changed_profile_metadata(field, value):
    snapshot = build_roomless_class_placement_snapshot([(_row(), _candidate())])
    snapshot[field] = value
    with pytest.raises(ValueError):
        verify_roomless_class_placement_snapshot(snapshot, [_read_row()])


def test_roomless_snapshot_rejects_duplicate_coordinate_with_distinct_slot_ids():
    first = _row()
    second = _row(entry_id=11)
    second.time_slot_id = 9
    with pytest.raises(ValueError, match="duplicate section/day/period"):
        build_roomless_class_placement_snapshot([
            (first, _candidate()),
            (second, _candidate(day="mon", time_slot_id=9)),
        ])
