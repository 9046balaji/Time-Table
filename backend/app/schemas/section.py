from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List


class SectionBase(BaseModel):
    name: str = Field(..., json_schema_extra={"example": "SEC-A"})
    label: str = Field(..., json_schema_extra={"example": "A"})
    year_level: int = Field(..., ge=1, json_schema_extra={"example": 2})
    strength: int = Field(..., ge=1)
    is_active: bool = Field(True, json_schema_extra={"example": True})
    whatsapp_chat_id: Optional[str] = Field(None, max_length=64, description="WAHA WhatsApp group chat ID for section timetable updates")


class SectionCreate(SectionBase):
    branch_id: int = Field(..., gt=0, description="Institution branch ID")
    academic_year_id: int = Field(..., gt=0, description="Institution academic year ID")


class SectionUpdate(BaseModel):
    name: Optional[str] = None
    label: Optional[str] = None
    year_level: Optional[int] = Field(None, ge=1)
    strength: Optional[int] = Field(None, ge=1)
    branch_id: Optional[int] = Field(None, gt=0)
    academic_year_id: Optional[int] = Field(None, gt=0)
    is_active: Optional[bool] = None
    whatsapp_chat_id: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class SectionResponse(SectionBase):
    id: int
    branch_id: int
    academic_year_id: int
    branch_code: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

