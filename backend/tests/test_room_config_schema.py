from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.configure import RoomCreate, RoomResponse, RoomUpdate
from app.schemas.room import (
    RoomCreate as ApiRoomCreate,
    RoomResponse as ApiRoomResponse,
    RoomUpdate as ApiRoomUpdate,
)
from app.services.configure_service import ConfigureService

pytestmark = pytest.mark.no_db


def _room_payload(schema, **overrides):
    values = {
        "code": "TEST",
        "room_type": "classroom",
        "capacity": 60,
        "block": "North Wing",
    }
    values.update(overrides)
    return schema(**values)


@pytest.mark.parametrize("schema", [RoomCreate, ApiRoomCreate])
@pytest.mark.parametrize("field", ["room_type", "capacity", "block"])
def test_room_create_requires_institution_venue_configuration(schema, field):
    values = {"code": "TEST", "room_type": "classroom", "capacity": 60, "block": "North Wing"}
    values.pop(field)

    with pytest.raises(ValidationError):
        schema(**values)


def test_room_create_normalizes_identity_and_aliases():
    room = RoomCreate(
        code=" nb607 ",
        room_type="PROJECT_ROOM",
        capacity=250,
        block="North Wing",
        aliases=[" 607 ", "nb-607"],
    )

    assert room.code == "NB607"
    assert room.room_type == "project_room"
    assert room.aliases == ["607", "NB-607"]


@pytest.mark.parametrize("schema", [RoomCreate, ApiRoomCreate])
def test_room_create_does_not_assume_floor_or_department(schema):
    room = _room_payload(schema)
    assert room.floor is None
    assert room.dept_id is None


@pytest.mark.parametrize("capacity", [0, 5001])
def test_room_capacity_is_consistent_for_create_and_update(capacity):
    with pytest.raises(ValidationError):
        _room_payload(RoomCreate, capacity=capacity)
    with pytest.raises(ValidationError):
        RoomUpdate(capacity=capacity)


def test_room_update_rejects_invalid_type_and_duplicate_aliases():
    with pytest.raises(ValidationError):
        RoomUpdate(room_type="auditorium_unknown")
    with pytest.raises(ValidationError):
        RoomUpdate(aliases=["NB607", "nb607"])


@pytest.mark.parametrize("schema", [RoomResponse, ApiRoomResponse])
def test_room_responses_preserve_unclassified_imported_rooms(schema):
    room = schema(
        id=1,
        code=" n-110 ",
        room_type="UNSPECIFIED",
        capacity=60,
        floor=None,
        block="UNSPECIFIED",
    )

    assert room.code == "N-110"
    assert room.room_type == "unspecified"


@pytest.mark.parametrize("schema", [RoomCreate, RoomUpdate, ApiRoomCreate, ApiRoomUpdate])
def test_room_write_schemas_keep_unclassified_type_rejected(schema):
    with pytest.raises(ValidationError):
        _room_payload(schema, code="N-110", room_type="unspecified")


def test_configure_service_serializes_imported_unclassified_room():
    room = SimpleNamespace(
        id=44,
        dept_id=2,
        code="N-110",
        room_type="unspecified",
        capacity=60,
        floor=None,
        block="UNSPECIFIED",
        gpu_capable=False,
        is_available=True,
        aliases=["n-110"],
        occupied_slots=0,
        session_count=0,
        utilization_pct=0.0,
        updated_at=None,
    )

    response = ConfigureService._room_response(room)

    assert response.id == 44
    assert response.room_type == "unspecified"
    assert response.aliases == ["N-110"]


@pytest.mark.parametrize("schema", [RoomCreate, RoomUpdate, ApiRoomCreate, ApiRoomUpdate])
@pytest.mark.parametrize("capacity", [0, 5001, 10000])
def test_all_room_write_schemas_reject_out_of_range_capacity(schema, capacity):
    with pytest.raises(ValidationError):
        _room_payload(schema, capacity=capacity)


@pytest.mark.parametrize("schema", [RoomCreate, RoomUpdate, ApiRoomCreate, ApiRoomUpdate])
@pytest.mark.parametrize("capacity", [1, 501, 5000])
def test_all_room_write_schemas_accept_capacity_boundaries(schema, capacity):
    assert _room_payload(schema, capacity=capacity).capacity == capacity

