"""Pydantic v2 schemas for multi-tenant Institution lifecycle, bootstrap, readiness, and provenance certificates."""

from __future__ import annotations

from datetime import datetime, time
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from app.schemas.multi_campus import (
    ALL_WEEKDAYS,
    BreakWindowInput,
    TIMEGRID_PRESETS,
    VALID_WEEKDAYS_SET,
    normalize_per_day_period_caps,
)


class InstitutionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=200)
    short_name: str = Field(..., min_length=2, max_length=50)
    domain: Optional[str] = Field(default=None, max_length=100)
    country: str = Field(default="India", max_length=60)
    timezone: str = Field(default="UTC", max_length=50)
    academic_year_start_month: StrictInt = Field(default=7, ge=1, le=12)
    preset_key: TIMEGRID_PRESETS = Field(
        default="CUSTOM",
        description="CUSTOM | INDIAN_AICTE_6X8 | INTERNATIONAL_5X7_MWF | MIDDLE_EAST_SUN_THU | DUAL_SHIFT_MORNING_EVENING",
    )
    working_days: Optional[List[str]] = Field(default=None, min_length=1)
    daily_periods: Optional[StrictInt] = Field(default=None, ge=4, le=16)
    period_duration_minutes: Optional[StrictInt] = Field(default=None, ge=25, le=120)
    morning_start: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}(:\d{2})?$")
    breaks: Optional[List[BreakWindowInput]] = None
    per_day_period_caps: Optional[Dict[str, StrictInt]] = None
    defer_timegrid: bool = Field(
        default=False,
        description="Create tenant metadata and constraints without materializing a calendar; configure year/shift calendars after academic periods are bootstrapped.",
    )
    seed_default_constraints: bool = True
    admin_email: Optional[str] = Field(default=None, max_length=150)
    admin_password: Optional[str] = Field(default=None, min_length=8, max_length=128)
    admin_role: str = Field(
        default="ADMIN",
        pattern="^(ADMIN|INSTITUTION_ADMIN|DEPT_COORDINATOR)$",
        max_length=30,
    )

    @field_validator("working_days")
    @classmethod
    def normalize_working_days(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        full_day_names = {
            "MONDAY": "MON",
            "TUESDAY": "TUE",
            "WEDNESDAY": "WED",
            "THURSDAY": "THU",
            "FRIDAY": "FRI",
            "SATURDAY": "SAT",
            "SUNDAY": "SUN",
        }
        normalized = []
        for day in value:
            token = str(day).strip().upper()
            normalized.append(full_day_names.get(token, token))
        if not normalized or any(not day for day in normalized):
            raise ValueError("working_days must contain at least one weekday")
        if len(set(normalized)) != len(normalized):
            raise ValueError("working_days must not contain duplicate weekdays")
        invalid = [day for day in normalized if day not in VALID_WEEKDAYS_SET]
        if invalid:
            raise ValueError(f"Unsupported weekday(s): {invalid}")
        return [day for day in ALL_WEEKDAYS if day in normalized]

    @field_validator("morning_start")
    @classmethod
    def validate_morning_start(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        try:
            time.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("morning_start must be a valid 24-hour time") from exc
        return value

    @field_validator("per_day_period_caps")
    @classmethod
    def normalize_period_caps(cls, value: Optional[Dict[str, StrictInt]]) -> Optional[Dict[str, StrictInt]]:
        return normalize_per_day_period_caps(value)


class InstitutionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    domain: Optional[str] = Field(default=None, max_length=100)
    country: Optional[str] = Field(default=None, max_length=60)
    timezone: Optional[str] = Field(default=None, max_length=50)
    academic_year_start_month: Optional[StrictInt] = Field(default=None, ge=1, le=12)


class InstitutionAdminUserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=3, max_length=150)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(default="ADMIN", pattern="^(ADMIN|INSTITUTION_ADMIN|DEPT_COORDINATOR)$")


class InstitutionSummary(BaseModel):
    id: int
    name: str
    short_name: str
    domain: Optional[str] = None
    country: Optional[str] = None
    timezone: Optional[str] = None
    academic_year_start_month: Optional[int] = 7
    working_days: List[str]
    daily_periods: int
    period_duration_minutes: int
    morning_start: str
    is_active: bool


class BootstrapRoomItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=1, max_length=20)
    room_type: str = Field(default="classroom", max_length=30)
    capacity: int = Field(default=60, ge=1, le=1000)
    block: str = Field(default="MAIN", max_length=30)
    floor: Optional[str] = Field(default=None, max_length=10)
    gpu_capable: bool = False
    equipment_tags: List[str] = Field(default_factory=list)
    allowed_shift_codes: Optional[List[str]] = None
    is_ada_accessible: bool = True


class BootstrapFacultyItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: str = Field(..., min_length=1, max_length=30)
    name: str = Field(..., min_length=1, max_length=120)
    designation: str = Field(default="Assistant Professor", max_length=50)
    max_hours_per_week: int = Field(default=18, ge=1, le=45)
    max_daily_classes: int = Field(default=5, ge=1, le=16)
    email: Optional[str] = Field(default=None, max_length=100)


class BootstrapSubjectItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=1, max_length=30)
    full_name: str = Field(..., min_length=1, max_length=200)
    lecture_hours: int = Field(default=3, ge=0, le=20)
    tutorial_hours: int = Field(default=0, ge=0, le=10)
    lab_hours: int = Field(default=0, ge=0, le=20)
    is_lab: bool = False
    gpu_required: bool = False
    slot_type: str = Field(default="L", max_length=20)
    delivery_modality: str = Field(default="THEORY", max_length=30)
    required_equipment_tags: List[str] = Field(default_factory=list)
    lab_batch_required: bool = False
    requires_consecutive: Optional[int] = Field(default=None, ge=1, le=2)
    credits: Optional[float] = Field(default=None, ge=0, le=20)


class BootstrapBatchItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_name: str = Field(..., min_length=1, max_length=20)
    student_count: int = Field(..., ge=1, le=500)


class BootstrapSectionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year_level: int = Field(default=2, ge=1, le=6)
    label: str = Field(..., min_length=1, max_length=50)
    name: str = Field(..., min_length=1, max_length=50)
    strength: int = Field(default=60, ge=1, le=500)
    shift_code: str = Field(default="REGULAR", max_length=20)
    batches: List[BootstrapBatchItem] = Field(default_factory=list)


class BootstrapElectiveBasketItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=1, max_length=30)
    name: str = Field(..., min_length=1, max_length=100)
    year_level: int = Field(default=3, ge=1, le=6)
    slots_per_week: int = Field(default=3, ge=1, le=15)
    subject_codes: List[str] = Field(default_factory=list)


class BootstrapAssignmentItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_name: str = Field(..., min_length=1, max_length=50)
    subject_code: str = Field(..., min_length=1, max_length=30)
    lecture_slots: int = Field(default=0, ge=0, le=20)
    tutorial_slots: int = Field(default=0, ge=0, le=10)
    lab_slots: int = Field(default=0, ge=0, le=20)
    lecture_faculty_emp_id: Optional[str] = None
    tutorial_faculty_emp_id: Optional[str] = None
    lab_faculty_emp_id: Optional[str] = None
    lab_consecutive_override: Optional[int] = Field(default=None, ge=1, le=2)


class InstitutionBootstrapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # These values identify real tenant configuration. Requiring them prevents
    # omitted client fields from silently creating example CSE/2026 hierarchy.
    department_code: str = Field(..., min_length=1, max_length=20)
    department_name: str = Field(..., min_length=2, max_length=150)
    branch_code: str = Field(..., min_length=1, max_length=20)
    branch_name: str = Field(..., min_length=2, max_length=150)
    academic_year: int = Field(..., ge=2020, le=2100)
    semester: int = Field(..., ge=1, le=4)
    academic_label: str = Field(..., min_length=2, max_length=30)
    campus_code: str = Field(..., min_length=1, max_length=30)
    campus_name: str = Field(..., min_length=2, max_length=150)
    building_code: str = Field(..., min_length=1, max_length=30)
    building_name: str = Field(..., min_length=2, max_length=150)
    rooms: List[BootstrapRoomItem] = Field(default_factory=list)
    faculty: List[BootstrapFacultyItem] = Field(default_factory=list)
    subjects: List[BootstrapSubjectItem] = Field(default_factory=list)
    sections: List[BootstrapSectionItem] = Field(default_factory=list)
    elective_baskets: List[BootstrapElectiveBasketItem] = Field(default_factory=list)
    assignments: List[BootstrapAssignmentItem] = Field(default_factory=list)


class BootstrapConfirmationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payload: InstitutionBootstrapRequest
    preview_token: str = Field(..., min_length=16, max_length=4096)


class BootstrapPlanOperation(BaseModel):
    entity: str
    action: str  # create | update | unchanged | retained | rejected
    key: str
    row_id: Optional[int] = None
    fields: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    persisted: Dict[str, Any] = Field(default_factory=dict)
    code: Optional[str] = None
    field: Optional[str] = None
    message: Optional[str] = None


class BootstrapPreviewResponse(BaseModel):
    status: str
    institution_id: int
    academic_year: int
    semester: int
    source_revision: int
    payload_digest: str
    preview_token: str
    expires_in_seconds: int
    operations: List[BootstrapPlanOperation]
    summary: Dict[str, int]


class ReadinessDimension(BaseModel):
    key: str
    label: str
    score: int
    max_score: int
    status: str
    detail: str


class ShiftReadinessSummary(BaseModel):
    shift_code: str
    gate_status: str
    readiness_score: int
    usable_weekly_slots: int
    blockers: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class InstitutionReadinessReport(BaseModel):
    institution_id: int
    institution_name: str
    short_name: str
    academic_year_id: Optional[int] = None
    shift_code: Optional[str] = None
    aggregate_active_shifts: bool = False
    shift_codes: List[str] = Field(default_factory=list)
    readiness_by_shift: List[ShiftReadinessSummary] = Field(default_factory=list)
    readiness_score: int
    max_score: int = 100
    gate_status: str  # READY | NEEDS_CONFIGURATION | BLOCKED_UNSAT
    operating_days: List[str]
    daily_periods: int
    usable_weekly_slots: int
    counts: Dict[str, int]
    dimensions: List[ReadinessDimension]
    preflight_diagnostics: Dict[str, Any]
    graph_audit: Dict[str, Any]
    blockers: List[str]
    warnings: List[str] = Field(default_factory=list)
    master_data_issues_count: int = 0
    master_data_issues: List[Dict[str, Any]] = Field(default_factory=list)


class ScheduleCertificateResponse(BaseModel):
    institution_id: int
    institution_name: str
    short_name: str
    version_id: int
    academic_year_id: Optional[int] = None
    shift_codes: List[str] = Field(default_factory=list)
    version_label: str
    publication_status: str
    entries_count: int
    operating_days: List[str]
    max_period: int
    hard_violations: int
    soft_violations: int
    is_verified_conflict_free: bool
    conflict_breakdown: Dict[str, int]
    certificate_sha256: str
    verified_at: datetime
