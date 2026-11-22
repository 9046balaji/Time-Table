import pytest
from pydantic import ValidationError

from app.schemas.configure import RoomCreate, RoomUpdate
from app.schemas.room import RoomCreate as ApiRoomCreate, RoomUpdate as ApiRoomUpdate

pytestmark = pytest.mark.no_db


def test_room_create_normalizes_identity_and_aliases():
    room = RoomCreate(
        code=" nb607 ",
        room_type="PROJECT_ROOM",
        capacity=250,
        aliases=[" 607 ", "nb-607"],
    )

    assert room.code == "NB607"
    assert room.room_type == "project_room"
    assert room.aliases == ["607", "NB-607"]


@pytest.mark.parametrize("capacity", [0, 5001])
def test_room_capacity_is_consistent_for_create_and_update(capacity):
    with pytest.raises(ValidationError):
        RoomCreate(code="TEST", capacity=capacity)
    with pytest.raises(ValidationError):
        RoomUpdate(capacity=capacity)


def test_room_update_rejects_invalid_type_and_duplicate_aliases():
    with pytest.raises(ValidationError):
        RoomUpdate(room_type="auditorium_unknown")
    with pytest.raises(ValidationError):
        RoomUpdate(aliases=["NB607", "nb607"])


@pytest.mark.parametrize("schema", [RoomCreate, RoomUpdate, ApiRoomCreate, ApiRoomUpdate])
@pytest.mark.parametrize("capacity", [0, 5001, 10000])
def test_all_room_write_schemas_reject_out_of_range_capacity(schema, capacity):
    with pytest.raises(ValidationError):
        schema(code="TEST", capacity=capacity)


@pytest.mark.parametrize("schema", [RoomCreate, RoomUpdate, ApiRoomCreate, ApiRoomUpdate])
@pytest.mark.parametrize("capacity", [1, 501, 5000])
def test_all_room_write_schemas_accept_capacity_boundaries(schema, capacity):
    assert schema(code="TEST", capacity=capacity).capacity == capacity

