from datetime import date, time, datetime
from typing import List, Optional, Literal, ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.core.calendar_limits import MAX_CALENDAR_PERIODS


WEEKDAYS = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}


class InstitutionalPatch(BaseModel):
    required_values: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="after")
    def protect_required_values(self):
        for key in self.model_fields_set.intersection(self.required_values):
            value = getattr(self, key)
            if value is None or isinstance(value, str) and not value.strip():
                raise ValueError(f"{key} cannot be null or blank")
        return self


class MasterStateChange(BaseModel):
    id: int = Field(gt=0)
    value: bool
    expected_updated_at: str


class BulkMasterStateRequest(BaseModel):
    entity_type: Literal["rooms", "sections", "combined_cohorts"]
    changes: List[MasterStateChange] = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=200)

    @field_validator("reason", mode="before")
    @classmethod
    def trim_reason(cls, value):
        return value.strip() if isinstance(value, str) else value


class DepartmentCreate(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1)
    head_faculty_id: Optional[int] = None
    program_type: Optional[str] = Field(default=None, max_length=50)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("Department code cannot be blank")
        return normalized

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Department name cannot be blank")
        return normalized


class DepartmentUpdate(InstitutionalPatch):
    required_values = ("code", "name")
    code: Optional[str] = Field(default=None, min_length=1, max_length=20)
    name: Optional[str] = Field(default=None, min_length=1)
    head_faculty_id: Optional[int] = None
    program_type: Optional[str] = Field(default=None, max_length=50)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("Department code cannot be blank")
        return normalized

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Department name cannot be blank")
        return normalized


class DepartmentResponse(DepartmentCreate):
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class BranchCreate(BaseModel):
    dept_id: int
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("Branch code cannot be blank")
        return normalized

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Branch name cannot be blank")
        return normalized


class BranchUpdate(InstitutionalPatch):
    required_values = ("dept_id", "code", "name")
    dept_id: Optional[int] = None
    code: Optional[str] = Field(default=None, min_length=1, max_length=20)
    name: Optional[str] = Field(default=None, min_length=1)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("Branch code cannot be blank")
        return normalized

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Branch name cannot be blank")
        return normalized


class BranchResponse(BranchCreate):
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class AcademicYearCreate(BaseModel):
    year: int = Field(ge=2000, le=2200)
    semester: int = Field(ge=1, le=3)
    label: Optional[str] = Field(default=None, max_length=30)
    is_current: bool = False
    start_date: Optional[date] = None
    end_date: Optional[date] = None

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("Academic year end date must be on or after the start date")
        return self


class AcademicYearUpdate(InstitutionalPatch):
    required_values = ("year", "semester", "is_current")
    year: Optional[int] = Field(default=None, ge=2000, le=2200)
    semester: Optional[int] = Field(default=None, ge=1, le=3)
    label: Optional[str] = Field(default=None, max_length=30)
    is_current: Optional[bool] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("Academic year end date must be on or after the start date")
        return self


class AcademicYearResponse(AcademicYearCreate):
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class CombinedCohortCreate(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    primary_section_id: Optional[int] = None
    primary_section_name: str = Field(min_length=1, max_length=50)
    secondary_section_names: List[str] = Field(min_length=1)
    subject_code: str = Field(min_length=1, max_length=30)
    subject_name: Optional[str] = Field(default=None, max_length=100)
    designated_room_id: Optional[int] = None
    designated_room_code: Optional[str] = Field(default=None, max_length=20)
    room_capacity_needed: int = Field(default=72, ge=1, le=5000)
    is_active: bool = True

    @field_validator("code", "subject_code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("secondary_section_names")
    @classmethod
    def normalize_sections(cls, values: List[str]) -> List[str]:
        normalized = [value.strip() for value in values if value and value.strip()]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Combined cohort sections must be unique")
        return normalized


class CombinedCohortUpdate(InstitutionalPatch):
    required_values = ("code", "primary_section_name", "secondary_section_names", "subject_code", "room_capacity_needed", "is_active")
    code: Optional[str] = Field(default=None, min_length=1, max_length=50)
    primary_section_id: Optional[int] = None
    primary_section_name: Optional[str] = Field(default=None, min_length=1, max_length=50)
    secondary_section_names: Optional[List[str]] = Field(default=None, min_length=1)
    subject_code: Optional[str] = Field(default=None, min_length=1, max_length=30)
    subject_name: Optional[str] = Field(default=None, max_length=100)
    designated_room_id: Optional[int] = None
    designated_room_code: Optional[str] = Field(default=None, max_length=20)
    room_capacity_needed: Optional[int] = Field(default=None, ge=1, le=5000)
    is_active: Optional[bool] = None

    @field_validator("code", "subject_code")
    @classmethod
    def normalize_code(cls, value: Optional[str]) -> Optional[str]:
        return value.strip().upper() if value is not None else None

    @field_validator("secondary_section_names")
    @classmethod
    def normalize_sections(cls, values: Optional[List[str]]) -> Optional[List[str]]:
        if values is None:
            return values
        normalized = [value.strip() for value in values if value and value.strip()]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Combined cohort sections must be unique")
        return normalized


class CombinedCohortResponse(CombinedCohortCreate):
    # Legacy incomplete records must remain readable so administrators can repair
    # them. Minimum membership is enforced on writes, not list serialization.
    secondary_section_names: List[str] = Field(default_factory=list)
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class InstitutionalSlotLockCreate(BaseModel):
    lock_type: str = Field(min_length=1, max_length=50)
    day: str
    period: int = Field(ge=1, le=MAX_CALENDAR_PERIODS)
    target_year_level: Optional[int] = Field(default=None, ge=1)
    description: Optional[str] = Field(default=None, max_length=200)
    is_active: bool = True

    @field_validator("day")
    @classmethod
    def normalize_day(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in WEEKDAYS:
            raise ValueError(f"Day must be one of {', '.join(sorted(WEEKDAYS))}")
        return normalized


class InstitutionalSlotLockUpdate(InstitutionalPatch):
    required_values = ("lock_type", "day", "period", "is_active")
    lock_type: Optional[str] = Field(default=None, min_length=1, max_length=50)
    day: Optional[str] = None
    period: Optional[int] = Field(default=None, ge=1, le=MAX_CALENDAR_PERIODS)
    target_year_level: Optional[int] = Field(default=None, ge=1)
    description: Optional[str] = Field(default=None, max_length=200)
    is_active: Optional[bool] = None

    @field_validator("day")
    @classmethod
    def normalize_day(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        return InstitutionalSlotLockCreate.normalize_day(value)


class InstitutionalSlotLockResponse(InstitutionalSlotLockCreate):
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class TimeSlotCreate(BaseModel):
    academic_year_id: Optional[int] = Field(default=None, gt=0)
    shift_code: str = Field(default="REGULAR", min_length=1, max_length=20)
    day: str
    # Blocked inter-period intervals may use period 0 or None alongside explicit clock bounds.
    period: Optional[int] = Field(default=None, ge=0, le=MAX_CALENDAR_PERIODS)
    slot_label: Optional[str] = Field(default=None, max_length=20)
    start_time: time
    end_time: time
    coordinate_span: int = Field(default=1, ge=1, le=MAX_CALENDAR_PERIODS)
    is_blocked: bool = False

    @field_validator("day")
    @classmethod
    def normalize_day(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in WEEKDAYS:
            raise ValueError(f"Day must be one of {', '.join(sorted(WEEKDAYS))}")
        return normalized

    @model_validator(mode="after")
    def validate_interval(self):
        self.shift_code = self.shift_code.strip().upper()
        if not self.shift_code:
            raise ValueError("Calendar shift code is required")
        if self.start_time.tzinfo is not None or self.end_time.tzinfo is not None:
            raise ValueError("Time slot times must be local wall-clock times without timezone offsets")
        if self.end_time <= self.start_time:
            raise ValueError("Time slot end must be later than its start")
        if self.period in (None, 0) and (not self.is_blocked or not self.slot_label):
            raise ValueError("Break rows (period 0 or no period) require a label and must be marked blocked")
        if self.is_blocked and self.coordinate_span != 1:
            raise ValueError("Coordinate spans apply only to teaching intervals")
        return self


class TimeSlotUpdate(InstitutionalPatch):
    required_values = ("day", "start_time", "end_time", "is_blocked")
    academic_year_id: Optional[int] = Field(default=None, gt=0)
    shift_code: Optional[str] = Field(default=None, min_length=1, max_length=20)
    day: Optional[str] = None
    period: Optional[int] = Field(default=None, ge=0, le=MAX_CALENDAR_PERIODS)
    slot_label: Optional[str] = Field(default=None, max_length=20)
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    coordinate_span: Optional[int] = Field(default=None, ge=1, le=MAX_CALENDAR_PERIODS)
    is_blocked: Optional[bool] = None

    @field_validator("day")
    @classmethod
    def normalize_day(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        return TimeSlotCreate.normalize_day(value)

    @field_validator("shift_code")
    @classmethod
    def normalize_shift(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("Calendar shift code cannot be blank")
        return normalized

class TimeSlotResponse(TimeSlotCreate):
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)
