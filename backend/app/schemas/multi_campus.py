"""Pydantic schemas for Phase 3 Multi-Campus Hierarchy, Dynamic TimeGrid & Shifts."""

from datetime import datetime, time
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator
from app.core.calendar_limits import MAX_CALENDAR_PERIODS


ALL_WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
VALID_WEEKDAYS_SET = set(ALL_WEEKDAYS)
DEGREE_LEVELS = Literal["UG", "PG", "INTEGRATED", "DIPLOMA", "DOCTORAL"]
INTERVAL_TYPES = Literal[
    "TEACHING_PERIOD",
    "TRANSITION",
    "INSTITUTIONAL_BREAK",
    "MEAL_INTERVAL",
    "PRAYER_INTERVAL",
    "ASSEMBLY_INTERVAL",
]
BREAK_INTERVAL_TYPES = Literal[
    "TRANSITION",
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


def normalize_per_day_period_caps(value: Optional[Dict[str, StrictInt]]) -> Optional[Dict[str, StrictInt]]:
    """Normalize and validate request-level weekday caps before service mutation."""
    if value is None:
        return None
    normalized: Dict[str, StrictInt] = {}
    for raw_day, cap in value.items():
        day = _norm_code(str(raw_day))
        if day not in VALID_WEEKDAYS_SET:
            raise ValueError(f"Unsupported weekday in per_day_period_caps: {raw_day!r}")
        if day in normalized:
            raise ValueError(f"Per-day period cap for {day} is configured more than once.")
        if cap < 1 or cap > MAX_CALENDAR_PERIODS:
            raise ValueError(f"Per-day period caps must be between 1 and {MAX_CALENDAR_PERIODS}.")
        normalized[day] = cap
    return normalized


def _normalize_calendar_expectations(
    expected_working_days: Optional[List[str]],
    expected_periods_by_day: Optional[Dict[str, List[StrictInt]]],
) -> tuple[Optional[List[str]], Optional[Dict[str, List[int]]]]:
    """Normalize an optional, explicit weekday/teaching-coordinate manifest."""
    if expected_working_days is None and expected_periods_by_day is None:
        return None, None
    if expected_working_days is None or expected_periods_by_day is None:
        raise ValueError("expected_working_days and expected_periods_by_day must be configured together")

    normalized_days = [str(day).strip().upper() for day in expected_working_days]
    if not normalized_days or len(set(normalized_days)) != len(normalized_days):
        raise ValueError("expected_working_days must be non-empty and unique")
    bad_days = sorted(set(normalized_days) - VALID_WEEKDAYS_SET)
    if bad_days:
        raise ValueError(f"Unsupported expected weekday(s): {bad_days}")
    normalized_days = [day for day in ALL_WEEKDAYS if day in normalized_days]

    normalized_periods: Dict[str, List[int]] = {}
    for raw_day, raw_periods in expected_periods_by_day.items():
        day = str(raw_day).strip().upper()
        if day in normalized_periods:
            raise ValueError(f"Expected periods for {day} are configured more than once")
        if day not in VALID_WEEKDAYS_SET:
            raise ValueError(f"Unsupported weekday in expected_periods_by_day: {raw_day}")
        periods = list(raw_periods)
        if not periods or any(type(period) is not int or not 1 <= period <= MAX_CALENDAR_PERIODS for period in periods):
            raise ValueError(f"Expected periods for {day} must be a non-empty list of period numbers 1–{MAX_CALENDAR_PERIODS}")
        if len(set(periods)) != len(periods):
            raise ValueError(f"Expected periods for {day} must be unique")
        normalized_periods[day] = sorted(periods)

    if set(normalized_periods) != set(normalized_days):
        raise ValueError("expected_periods_by_day must have exactly the configured expected_working_days")
    return normalized_days, {day: normalized_periods[day] for day in normalized_days}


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
    min_weekly_periods: int = Field(default=20, ge=1, le=168)
    max_weekly_periods: int = Field(default=48, ge=1, le=168)
    default_lab_block_size: int = Field(default=2, ge=1, le=12)
    max_lab_block_size: Optional[int] = Field(default=None, ge=1, le=12)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def norm_code(cls, v: str) -> str:
        return _norm_code(v)

    @model_validator(mode="after")
    def validate_bounds(self):
        if self.min_weekly_periods > self.max_weekly_periods:
            raise ValueError("min_weekly_periods cannot exceed max_weekly_periods")
        if self.max_lab_block_size is not None and self.max_lab_block_size < self.default_lab_block_size:
            raise ValueError("max_lab_block_size cannot be less than default_lab_block_size")
        return self


class AcademicRegulationResponse(AcademicRegulationCreate):
    id: int
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class CalendarShiftCreate(BaseModel):
    academic_year_id: Optional[int] = Field(default=None, gt=0)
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
        if (self.start_time.tzinfo is not None) != (self.end_time.tzinfo is not None):
            raise ValueError("Shift start_time and end_time must both be local wall-clock times without timezone offsets")
        if self.start_time.tzinfo is not None or self.end_time.tzinfo is not None:
            raise ValueError("Shift times must be local wall-clock times without timezone offsets")
        if self.end_time <= self.start_time:
            raise ValueError("Shift end_time must be after start_time")
        return self


class CalendarShiftUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def norm_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Shift name cannot be blank")
        return normalized

    @model_validator(mode="after")
    def reject_null_updates(self) -> "CalendarShiftUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one shift metadata field must be updated")
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Updated fields cannot be null")
        if self.is_default is True and self.is_active is False:
            raise ValueError("An inactive shift cannot be the default shift")
        return self


class CalendarShiftResponse(CalendarShiftCreate):
    id: int
    expected_working_days: Optional[List[str]] = None
    expected_periods_by_day: Optional[Dict[str, List[int]]] = None
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)


class PeriodConfigSlotInput(BaseModel):
    academic_year_id: Optional[StrictInt] = Field(default=None, gt=0)
    shift_id: str = Field(default="REGULAR", min_length=1, max_length=20)
    day: str
    # Negative coordinates are storage keys for explicitly blocked intervals;
    # zero is also accepted only for a labelled blocked interval for legacy API
    # compatibility. The solver never treats either as a teaching period.
    period: StrictInt = Field(le=MAX_CALENDAR_PERIODS)
    slot_label: Optional[str] = Field(default=None, max_length=20)
    start_time: time
    end_time: time
    coordinate_span: StrictInt = Field(default=1, ge=1, le=MAX_CALENDAR_PERIODS)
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
        if self.start_time.tzinfo is not None or self.end_time.tzinfo is not None:
            raise ValueError("Period times must be local wall-clock times without timezone offsets")
        if self.end_time <= self.start_time:
            raise ValueError("Period end_time must be after start_time")
        if self.interval_type == "TRANSITION" and (
            not self.is_blocked or self.period > 0 or not (self.slot_label or "").strip()
            or self.coordinate_span != 1
        ):
            raise ValueError(
                "Transition intervals must be labelled, blocked, and stored outside teaching coordinates"
            )
        if self.is_blocked and self.coordinate_span != 1:
            raise ValueError("Coordinate spans apply only to teaching intervals")
        if not self.is_blocked and self.interval_type != "TEACHING_PERIOD":
            raise ValueError("Non-teaching interval types must be marked blocked")
        if self.period <= 0 and (
            not self.is_blocked or not (self.slot_label or "").strip()
        ):
            raise ValueError(
                "Non-teaching calendar intervals require a label and must be marked blocked"
            )
        return self


class PeriodConfigResponse(BaseModel):
    id: int
    academic_year_id: Optional[int] = None
    shift_id: str
    shift_profile_id: Optional[int] = None
    day: str
    period: int
    slot_label: Optional[str] = None
    start_time: time
    end_time: time
    duration_minutes: int
    coordinate_span: int = Field(default=1, ge=1, le=MAX_CALENDAR_PERIODS)
    is_blocked: bool
    block_reason: Optional[str] = None
    interval_type: str = "TEACHING_PERIOD"


class PeriodConfigCalendarReplace(BaseModel):
    """Atomically replace one complete year/shift calendar."""

    academic_year_id: Optional[StrictInt] = Field(default=None, gt=0)
    shift_id: str = Field(min_length=1, max_length=20)
    create_shift: bool = False
    shift_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    expected_working_days: Optional[List[str]] = None
    expected_periods_by_day: Optional[Dict[str, List[StrictInt]]] = None
    rows: List[PeriodConfigSlotInput] = Field(min_length=1, max_length=240)

    @field_validator("shift_id")
    @classmethod
    def norm_shift(cls, value: str) -> str:
        return _norm_code(value)

    @field_validator("shift_name")
    @classmethod
    def norm_shift_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Shift name cannot be blank")
        return normalized

    @model_validator(mode="after")
    def validate_new_shift_name(self) -> "PeriodConfigCalendarReplace":
        if self.create_shift and not self.shift_name:
            raise ValueError("A new shift requires a name")
        if not self.create_shift and self.shift_name is not None:
            raise ValueError("shift_name is only valid when create_shift is true")
        self.expected_working_days, self.expected_periods_by_day = _normalize_calendar_expectations(
            self.expected_working_days, self.expected_periods_by_day,
        )
        return self


class BreakWindowInput(BaseModel):
    label: str = Field(min_length=1, max_length=20)
    interval_type: BREAK_INTERVAL_TYPES = "INSTITUTIONAL_BREAK"
    after_period: StrictInt = Field(ge=1, le=MAX_CALENDAR_PERIODS)
    duration_minutes: StrictInt = Field(ge=5, le=180)
    days: Optional[List[str]] = None

    @field_validator("label")
    @classmethod
    def normalize_label(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Break label cannot be blank")
        return normalized

    @field_validator("days")
    @classmethod
    def norm_days(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return None
        out = [d.strip().upper() for d in v]
        bad = [d for d in out if d not in VALID_WEEKDAYS_SET]
        if bad:
            raise ValueError(f"Unsupported days in break window: {bad}")
        if len(set(out)) != len(out):
            raise ValueError("Break days must not contain duplicates")
        return out


# Backward-compatible name used by institution bootstrap payloads and services.
# The multi-campus schema rename must not make the API router fail at import time.
BreakDefinition = BreakWindowInput


class TimeGridPresetRequest(BaseModel):
    academic_year_id: Optional[StrictInt] = Field(default=None, gt=0)
    preset_key: TIMEGRID_PRESETS = "CUSTOM"
    shift_code: str = Field(default="REGULAR", min_length=1, max_length=20)
    shift_name: Optional[str] = Field(default=None, max_length=100)
    expected_working_days: Optional[List[str]] = None
    expected_periods_by_day: Optional[Dict[str, List[StrictInt]]] = None
    working_days: Optional[List[str]] = None
    daily_periods: Optional[StrictInt] = Field(default=None, ge=1, le=MAX_CALENDAR_PERIODS)
    per_day_period_caps: Optional[Dict[str, StrictInt]] = None
    period_duration_minutes: Optional[StrictInt] = Field(default=None, ge=20, le=180)
    morning_start: Optional[time] = None
    breaks: Optional[List[BreakWindowInput]] = None
    replace_existing_shift: bool = True
    sync_legacy_time_slots: bool = False

    @field_validator("morning_start")
    @classmethod
    def reject_tz_aware_morning_start(cls, v: Optional[time]) -> Optional[time]:
        if v is not None and v.tzinfo is not None:
            raise ValueError("Wall-clock morning_start must not include a timezone offset.")
        return v

    @field_validator("shift_code")
    @classmethod
    def norm_shift(cls, v: str) -> str:
        return _norm_code(v)

    @field_validator("shift_name")
    @classmethod
    def normalize_shift_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            raise ValueError("Shift name cannot be blank")
        return normalized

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
        return [day for day in ALL_WEEKDAYS if day in out]

    @field_validator("per_day_period_caps")
    @classmethod
    def normalize_caps(cls, value: Optional[Dict[str, StrictInt]]) -> Optional[Dict[str, StrictInt]]:
        return normalize_per_day_period_caps(value)

    @model_validator(mode="after")
    def normalize_expectations(self) -> "TimeGridPresetRequest":
        self.expected_working_days, self.expected_periods_by_day = _normalize_calendar_expectations(
            self.expected_working_days, self.expected_periods_by_day,
        )
        if self.expected_working_days is not None and self.working_days is not None:
            if self.expected_working_days != self.working_days:
                raise ValueError("Expected working days must match the preset working_days")
        return self


class ElectiveBasketCreate(BaseModel):
    academic_year_id: int = Field(gt=0)
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=100)
    year_level: int = Field(ge=1)
    slots_per_week: int = Field(default=3, ge=1, le=12)
    subject_ids: List[int] = Field(default_factory=list)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def norm_code(cls, v: str) -> str:
        return _norm_code(v)


class ElectiveBasketUpdate(BaseModel):
    academic_year_id: Optional[int] = Field(default=None, gt=0)
    code: Optional[str] = Field(default=None, min_length=1, max_length=30)
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    year_level: Optional[int] = Field(default=None, ge=1)
    slots_per_week: Optional[int] = Field(default=None, ge=1, le=12)
    subject_ids: Optional[List[int]] = None
    is_active: Optional[bool] = None

    @field_validator("code")
    @classmethod
    def norm_code(cls, v: Optional[str]) -> Optional[str]:
        return _norm_code(v) if v is not None else None

    @model_validator(mode="after")
    def reject_null_updates(self) -> "ElectiveBasketUpdate":
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Updated fields cannot be null")
        return self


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


class SectionBatchUpdate(BaseModel):
    section_id: Optional[int] = Field(default=None, gt=0)
    batch_name: Optional[str] = Field(default=None, min_length=1, max_length=20)
    student_count: Optional[int] = Field(default=None, ge=1, le=300)

    @field_validator("batch_name")
    @classmethod
    def norm_batch(cls, v: Optional[str]) -> Optional[str]:
        return _norm_code(v) if v is not None else None

    @model_validator(mode="after")
    def reject_null_updates(self) -> "SectionBatchUpdate":
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Updated fields cannot be null")
        return self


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

    @field_validator("allowed_shift_codes")
    @classmethod
    def norm_allowed_shifts(cls, values: Optional[List[str]]) -> Optional[List[str]]:
        if values is None:
            return None
        normalized = [_norm_code(value) for value in values]
        if any(not value for value in normalized):
            raise ValueError("Allowed shift codes cannot be blank")
        return sorted(set(normalized))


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


class SectionProfileBulkShiftRequest(BaseModel):
    section_ids: List[int] = Field(min_length=1, max_length=500)
    shift_code: str = Field(min_length=1, max_length=20)

    @field_validator("section_ids")
    @classmethod
    def validate_section_ids(cls, values: List[int]) -> List[int]:
        if any(type(v) is not int or v < 1 for v in values):
            raise ValueError("section_ids must contain positive integers")
        return sorted(set(values))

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
