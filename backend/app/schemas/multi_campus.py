"""Pydantic schemas for Phase 3 Multi-Campus Hierarchy, Dynamic TimeGrid & Shifts."""

from datetime import datetime, time
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


ALL_WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
VALID_WEEKDAYS_SET = set(ALL_WEEKDAYS)
DEGREE_LEVELS = Literal["UG", "PG", "INTEGRATED", "DIPLOMA", "DOCTORAL"]
INTERVAL_TYPES = Literal[
    "TEACHING_PERIOD",
    "INSTITUTIONAL_BREAK",
    "MEAL_INTERVAL",
    "PRAYER_INTERVAL",
    "ASSEMBLY_INTERVAL",
]
DELIVERY_MODALITIES = Literal[
    "THEORY",
    "LABORATORY",
    "INTEGRATED_THEORY_LAB",
    "PROJECT_CAPSTONE",
    "SEMINAR",
    "SELF_LEARNING",
]
TIMEGRID_PRESETS = Literal[
    "INDIAN_AICTE_6X8",
    "INTERNATIONAL_5X7_MWF",
    "MIDDLE_EAST_SUN_THU",
    "DUAL_SHIFT_MORNING_EVENING",
    "CUSTOM",
]


def _norm_code(value: str) -> str:
    return value.strip().upper()


class CampusCreate(BaseModel):
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=150)
    timezone: Optional[str] = Field(default=None, max_length=50)
    address: Optional[str] = Field(default=None, max_length=255)
    is_default: bool = False
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def norm_code(cls, v: str) -> str:
        return _norm_code(v)


class CampusResponse(CampusCreate):
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class BuildingCreate(BaseModel):
    campus_id: int = Field(gt=0)
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=150)
    floors_count: int = Field(default=1, ge=1, le=50)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def norm_code(cls, v: str) -> str:
        return _norm_code(v)


class BuildingResponse(BuildingCreate):
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class ProgramCreate(BaseModel):
    dept_id: Optional[int] = Field(default=None, gt=0)
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=150)
    degree_level: DEGREE_LEVELS = "UG"
    duration_years: int = Field(default=4, ge=1, le=8)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def norm_code(cls, v: str) -> str:
        return _norm_code(v)


class ProgramResponse(ProgramCreate):
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class AcademicRegulationCreate(BaseModel):
    program_id: Optional[int] = Field(default=None, gt=0)
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=150)
    min_weekly_periods: int = Field(default=20, ge=1, le=80)
    max_weekly_periods: int = Field(default=48, ge=1, le=96)
    default_lab_block_size: int = Field(default=2, ge=1, le=4)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def norm_code(cls, v: str) -> str:
        return _norm_code(v)

    @model_validator(mode="after")
    def validate_bounds(self):
        if self.min_weekly_periods > self.max_weekly_periods:
            raise ValueError("min_weekly_periods cannot exceed max_weekly_periods")
        return self


class AcademicRegulationResponse(AcademicRegulationCreate):
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class CalendarShiftCreate(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=100)
    start_time: time = time(8, 15)
    end_time: time = time(16, 0)
    is_default: bool = False
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def norm_code(cls, v: str) -> str:
        return _norm_code(v)

    @model_validator(mode="after")
    def validate_times(self):
        if self.end_time <= self.start_time:
            raise ValueError("Shift end_time must be after start_time")
        return self


class CalendarShiftResponse(CalendarShiftCreate):
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class PeriodConfigSlotInput(BaseModel):
    shift_id: str = Field(default="REGULAR", min_length=1, max_length=20)
    day: str
    period: int = Field(ge=0, le=16)
    slot_label: Optional[str] = Field(default=None, max_length=20)
    start_time: time
    end_time: time
    is_blocked: bool = False
    block_reason: Optional[str] = Field(default=None, max_length=50)
    interval_type: INTERVAL_TYPES = "TEACHING_PERIOD"

    @field_validator("shift_id")
    @classmethod
    def norm_shift(cls, v: str) -> str:
        return _norm_code(v)

    @field_validator("day")
    @classmethod
    def norm_day(cls, v: str) -> str:
        d = v.strip().upper()
        if d not in VALID_WEEKDAYS_SET:
            raise ValueError(f"Day must be one of {', '.join(ALL_WEEKDAYS)}")
        return d

    @model_validator(mode="after")
    def check_bounds(self):
        if self.end_time <= self.start_time:
            raise ValueError("Period end_time must be after start_time")
        return self


class PeriodConfigResponse(BaseModel):
    id: int
    shift_id: str
    day: str
    period: int
    slot_label: Optional[str] = None
    start_time: time
    end_time: time
    duration_minutes: int
    is_blocked: bool
    block_reason: Optional[str] = None
    interval_type: str = "TEACHING_PERIOD"


class BreakWindowInput(BaseModel):
    label: str = Field(min_length=1, max_length=20)
    interval_type: INTERVAL_TYPES = "INSTITUTIONAL_BREAK"
    after_period: int = Field(ge=1, le=15)
    duration_minutes: int = Field(ge=5, le=180)
    days: Optional[List[str]] = None

    @field_validator("days")
    @classmethod
    def norm_days(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return None
        out = [d.strip().upper() for d in v]
        bad = [d for d in out if d not in VALID_WEEKDAYS_SET]
        if bad:
            raise ValueError(f"Unsupported days in break window: {bad}")
        return out


# Backward-compatible name used by institution bootstrap payloads and services.
# The multi-campus schema rename must not make the API router fail at import time.
BreakDefinition = BreakWindowInput


class TimeGridPresetRequest(BaseModel):
    preset_key: TIMEGRID_PRESETS = "CUSTOM"
    shift_code: str = Field(default="REGULAR", min_length=1, max_length=20)
    working_days: Optional[List[str]] = None
    daily_periods: Optional[int] = Field(default=None, ge=1, le=16)
    per_day_period_caps: Optional[Dict[str, int]] = None
    period_duration_minutes: Optional[int] = Field(default=None, ge=20, le=180)
    morning_start: Optional[time] = None
    breaks: Optional[List[BreakWindowInput]] = None
    replace_existing_shift: bool = True
    sync_legacy_time_slots: bool = False

    @field_validator("shift_code")
    @classmethod
    def norm_shift(cls, v: str) -> str:
        return _norm_code(v)

    @field_validator("working_days")
    @classmethod
    def norm_days(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return None
        out = [d.strip().upper() for d in v]
        if not out or len(set(out)) != len(out):
            raise ValueError("working_days must be non-empty and unique")
        bad = [d for d in out if d not in VALID_WEEKDAYS_SET]
        if bad:
            raise ValueError(f"Unsupported weekday(s): {bad}")
        return out


class ElectiveBasketCreate(BaseModel):
    academic_year_id: int = Field(gt=0)
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=100)
    year_level: int = Field(ge=1, le=6)
    slots_per_week: int = Field(default=3, ge=1, le=12)
    subject_ids: List[int] = Field(default_factory=list)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def norm_code(cls, v: str) -> str:
        return _norm_code(v)


class ElectiveBasketResponse(BaseModel):
    id: int
    academic_year_id: int
    code: str
    name: str
    year_level: int
    slots_per_week: int
    subject_ids: List[int] = Field(default_factory=list)
    is_active: bool


class SectionBatchCreate(BaseModel):
    section_id: int = Field(gt=0)
    batch_name: str = Field(min_length=1, max_length=20)
    student_count: int = Field(ge=1, le=300)

    @field_validator("batch_name")
    @classmethod
    def norm_batch(cls, v: str) -> str:
        return _norm_code(v)


class SectionBatchResponse(SectionBatchCreate):
    id: int
    model_config = ConfigDict(from_attributes=True)


class RoomProfileUpsert(BaseModel):
    room_id: int = Field(gt=0)
    campus_id: Optional[int] = Field(default=None, gt=0)
    building_id: Optional[int] = Field(default=None, gt=0)
    equipment_tags: List[str] = Field(default_factory=list)
    is_ada_accessible: bool = True
    allowed_shift_codes: Optional[List[str]] = None

    @field_validator("equipment_tags")
    @classmethod
    def norm_tags(cls, v: List[str]) -> List[str]:
        return sorted({_norm_code(item) for item in v if item.strip()})


class SectionProfileUpsert(BaseModel):
    section_id: int = Field(gt=0)
    campus_id: Optional[int] = Field(default=None, gt=0)
    program_id: Optional[int] = Field(default=None, gt=0)
    regulation_id: Optional[int] = Field(default=None, gt=0)
    shift_code: str = Field(default="REGULAR", min_length=1, max_length=20)

    @field_validator("shift_code")
    @classmethod
    def norm_shift(cls, v: str) -> str:
        return _norm_code(v)


class SubjectProfileUpsert(BaseModel):
    subject_id: int = Field(gt=0)
    delivery_modality: DELIVERY_MODALITIES = "THEORY"
    required_equipment_tags: List[str] = Field(default_factory=list)
    lab_batch_required: bool = False

    @field_validator("required_equipment_tags")
    @classmethod
    def norm_tags(cls, v: List[str]) -> List[str]:
        return sorted({_norm_code(item) for item in v if item.strip()})
