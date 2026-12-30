from pydantic import BaseModel, Field, ConfigDict, model_validator, field_validator
from typing import Optional, Union, Any, List
from app.schemas.configure import ROOM_RESPONSE_TYPES, ROOM_TYPES


class RoomBase(BaseModel):
    code: str = Field(..., min_length=1, max_length=20, json_schema_extra={"example": "604"})
    room_type: str = Field(..., json_schema_extra={"example": "computer_lab"})
    type: Optional[str] = Field(None, json_schema_extra={"example": "computer_lab"})
    capacity: int = Field(..., ge=1, le=5000)
    floor: Optional[Union[str, int]] = Field(None, json_schema_extra={"example": "6"})
    block: str = Field(..., min_length=1, max_length=30, json_schema_extra={"example": "U-Block"})
    gpu_capable: bool = Field(False, json_schema_extra={"example": False})
    is_available: bool = Field(True, json_schema_extra={"example": True})
    aliases: List[str] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @field_validator("block")
    @classmethod
    def normalize_block(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Institution-defined building or block is required")
        return normalized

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

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("floor")
    @classmethod
    def validate_floor_storage_width(cls, value: Optional[Union[str, int]]) -> Optional[Union[str, int]]:
        # Keep request validation aligned with rooms.floor VARCHAR(10); a
        # longer location label must not reach the database write path.
        if value is not None and len(str(value)) > 10:
            raise ValueError("Floor must contain at most 10 characters")
        return value

    @field_validator("room_type")
    @classmethod
    def validate_room_type(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ROOM_TYPES:
            raise ValueError(f"Unsupported room type '{value}'")
        return normalized

    @field_validator("aliases")
    @classmethod
    def normalize_aliases(cls, value: List[str]) -> List[str]:
        normalized = [alias.strip().upper() for alias in value if alias and alias.strip()]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Room aliases must be unique")
        return sorted(set(normalized))


class RoomCreate(RoomBase):
    dept_id: Optional[int] = None


class RoomUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=1, max_length=20)
    room_type: Optional[str] = None
    type: Optional[str] = None
    capacity: Optional[int] = Field(None, ge=1, le=5000)
    floor: Optional[Union[str, int]] = None
    block: Optional[str] = Field(None, min_length=1, max_length=30)
    gpu_capable: Optional[bool] = None
    is_available: Optional[bool] = None
    aliases: Optional[List[str]] = None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: Optional[str]) -> Optional[str]:
        return value.strip().upper() if value is not None else value

    @field_validator("floor")
    @classmethod
    def validate_floor_storage_width(cls, value: Optional[Union[str, int]]) -> Optional[Union[str, int]]:
        if value is not None and len(str(value)) > 10:
            raise ValueError("Floor must contain at most 10 characters")
        return value

    @field_validator("room_type")
    @classmethod
    def validate_room_type(cls, value: Optional[str]) -> Optional[str]:
        return RoomBase.validate_room_type(value) if value is not None else value

    @field_validator("aliases")
    @classmethod
    def normalize_aliases(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return RoomBase.normalize_aliases(value) if value is not None else value


class RoomResponse(RoomBase):
    id: int
    dept_id: Optional[int] = None

    @field_validator("room_type")
    @classmethod
    def validate_room_type(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ROOM_RESPONSE_TYPES:
            raise ValueError(f"Unsupported room type '{value}'")
        return normalized

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

