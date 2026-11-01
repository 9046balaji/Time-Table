from pydantic import BaseModel, Field, ConfigDict, model_validator
from typing import Optional, Any


class SubjectBase(BaseModel):
    code: str = Field(..., json_schema_extra={"example": "DS"})
    name: Optional[str] = Field(None, json_schema_extra={"example": "Data Structures"})
    full_name: Optional[str] = Field(None, json_schema_extra={"example": "Data Structures"})
    type: Optional[str] = Field(None, json_schema_extra={"example": "L"})
    slot_type: str = Field("L", json_schema_extra={"example": "L"})
    lecture_hours: int = Field(3, ge=0, le=25)
    tutorial_hours: int = Field(0, ge=0, le=10)
    lab_hours: int = Field(0, ge=0, le=30)
    weekly_hours: int = Field(3, ge=0, le=40)
    is_lab: bool = Field(False)
    gpu_required: bool = Field(False)
    requires_consecutive: Optional[int] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @model_validator(mode="before")
    @classmethod
    def sync_subject_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "full_name" in data and not data.get("name"):
                data["name"] = data["full_name"]
            elif "name" in data and not data.get("full_name"):
                data["full_name"] = data["name"]
            if "slot_type" in data and not data.get("type"):
                data["type"] = data["slot_type"]
            elif "type" in data and not data.get("slot_type"):
                data["slot_type"] = data["type"]
            if "weekly_hours" not in data or data["weekly_hours"] is None:
                l_h = data.get("lecture_hours", 3) or 0
                t_h = data.get("tutorial_hours", 0) or 0
                p_h = data.get("lab_hours", 0) or 0
                data["weekly_hours"] = l_h + t_h + p_h
        elif hasattr(data, "full_name"):
            setattr(data, "name", getattr(data, "full_name", ""))
            setattr(data, "type", getattr(data, "slot_type", "L"))
            wh = (getattr(data, "lecture_hours", 0) or 0) + (getattr(data, "tutorial_hours", 0) or 0) + (getattr(data, "lab_hours", 0) or 0)
            setattr(data, "weekly_hours", wh if wh > 0 else 3)
        return data


class SubjectCreate(SubjectBase):
    dept_id: Optional[int] = None


class SubjectUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    full_name: Optional[str] = None
    type: Optional[str] = None
    slot_type: Optional[str] = None
    lecture_hours: Optional[int] = None
    tutorial_hours: Optional[int] = None
    lab_hours: Optional[int] = None
    weekly_hours: Optional[int] = None
    is_lab: Optional[bool] = None
    gpu_required: Optional[bool] = None
    requires_consecutive: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


class SubjectResponse(SubjectBase):
    id: int
    dept_id: Optional[int] = None

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

