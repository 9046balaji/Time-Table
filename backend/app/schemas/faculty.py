from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, Dict, Any, List


class FacultyBase(BaseModel):
    name: str = Field(..., json_schema_extra={"example": "Dr. S. Srikantha Reddy"})
    employee_id: Optional[str] = Field(None, json_schema_extra={"example": "EMP0101"})
    designation: str = Field("Assistant Professor", json_schema_extra={"example": "Associate Professor"})
    cadre: Optional[str] = Field(None, json_schema_extra={"example": "CADRE_REGULAR_ASST_PROF"})
    admin_role: Optional[str] = Field(None, json_schema_extra={"example": "Dean / HoD"})
    relief_hours: int = Field(0, ge=0, le=20)
    max_hours_per_week: int = Field(16, ge=1, le=60)
    is_external: bool = False
    availability: Optional[Dict[str, Any]] = None


class FacultyCreate(FacultyBase):
    dept_id: Optional[int] = None


class FacultyUpdate(BaseModel):
    name: Optional[str] = None
    employee_id: Optional[str] = None
    designation: Optional[str] = None
    cadre: Optional[str] = None
    admin_role: Optional[str] = None
    relief_hours: Optional[int] = Field(None, ge=0, le=20)
    max_hours_per_week: Optional[int] = Field(None, ge=1, le=60)
    is_external: Optional[bool] = None
    availability: Optional[Dict[str, Any]] = None


class FacultyResponse(FacultyBase):
    id: int
    dept_id: Optional[int] = None
    hours_this_week: int = 0

    model_config = ConfigDict(from_attributes=True)

