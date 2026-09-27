from pydantic import BaseModel, Field, ConfigDict, model_validator
from typing import Optional, Union, Any


class RoomBase(BaseModel):
    code: str = Field(..., json_schema_extra={"example": "604"})
    room_type: str = Field("classroom", json_schema_extra={"example": "computer_lab"})
    type: Optional[str] = Field(None, json_schema_extra={"example": "computer_lab"})
    capacity: int = Field(60, ge=1, le=500)
    floor: Optional[Union[str, int]] = Field("6", json_schema_extra={"example": "6"})
    block: str = Field("U-Block", json_schema_extra={"example": "U-Block"})
    gpu_capable: bool = Field(False, json_schema_extra={"example": False})
    is_available: bool = Field(True, json_schema_extra={"example": True})

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @model_validator(mode="before")
    @classmethod
    def sync_type_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "type" in data and "room_type" not in data:
                data["room_type"] = data["type"]
            elif "room_type" in data and not data.get("type"):
                data["type"] = data["room_type"]
            if "floor" in data and data["floor"] is not None:
                data["floor"] = str(data["floor"])
        elif hasattr(data, "room_type"):
            # SQLAlchemy model instance
            setattr(data, "type", getattr(data, "room_type", "classroom"))
        return data


class RoomCreate(RoomBase):
    dept_id: Optional[int] = None


class RoomUpdate(BaseModel):
    code: Optional[str] = None
    room_type: Optional[str] = None
    type: Optional[str] = None
    capacity: Optional[int] = None
    floor: Optional[Union[str, int]] = None
    block: Optional[str] = None
    gpu_capable: Optional[bool] = None
    is_available: Optional[bool] = None

    model_config = ConfigDict(from_attributes=True)


class RoomResponse(RoomBase):
    id: int
    dept_id: Optional[int] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

