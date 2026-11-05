from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List


class SectionBase(BaseModel):
    name: str = Field(..., json_schema_extra={"example": "II AIML-A"})
    label: str = Field("A", json_schema_extra={"example": "A"})
    year_level: int = Field(2, ge=1, le=4, json_schema_extra={"example": 2})
    strength: int = Field(60, ge=1, le=200)
    is_active: bool = Field(True, json_schema_extra={"example": True})
    whatsapp_chat_id: Optional[str] = Field(None, max_length=64, description="WAHA WhatsApp group chat ID for section timetable updates")


class SectionCreate(SectionBase):
    branch_id: int = Field(1, description="Branch ID")
    academic_year_id: int = Field(1, description="Academic year ID")


class SectionUpdate(BaseModel):
    name: Optional[str] = None
    label: Optional[str] = None
    year_level: Optional[int] = None
    strength: Optional[int] = None
    branch_id: Optional[int] = None
    academic_year_id: Optional[int] = None
    is_active: Optional[bool] = None
    whatsapp_chat_id: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class SectionResponse(SectionBase):
    id: int
    branch_id: int
    academic_year_id: int
    branch_code: Optional[str] = "AIML"

    model_config = ConfigDict(from_attributes=True)

