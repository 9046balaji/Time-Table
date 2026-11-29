"""Pydantic v2 schemas for multi-tenant Institution lifecycle, bootstrap, readiness, and provenance certificates."""

from __future__ import annotations

from datetime import datetime, time
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.multi_campus import BreakWindowInput


class InstitutionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=200)
    short_name: str = Field(..., min_length=2, max_length=50)
    domain: Optional[str] = Field(default=None, max_length=100)
    country: str = Field(default="India", max_length=60)
    timezone: str = Field(default="UTC", max_length=50)
    academic_year_start_month: int = Field(default=7, ge=1, le=12)
    preset_key: str = Field(
        default="CUSTOM",
        description="CUSTOM | INDIAN_AICTE_6X8 | NEP_5X7 | GULF_SUN_THU_PRAYER | DUAL_SHIFT_MORNING_EVENING",
    )
    working_days: List[str] = Field(default_factory=lambda: ["MON", "TUE", "WED", "THU", "FRI"])
    daily_periods: int = Field(default=7, ge=4, le=16)
    period_duration_minutes: int = Field(default=50, ge=25, le=120)
    morning_start: str = Field(default="09:00", pattern=r"^\d{2}:\d{2}(:\d{2})?$")
    breaks: Optional[List[BreakWindowInput]] = None
    per_day_period_caps: Optional[Dict[str, int]] = None
    seed_default_constraints: bool = True


class InstitutionSummary(BaseModel):
    id: int
    name: str
    short_name: str
    domain: Optional[str] = None
    country: Optional[str] = None
    timezone: Optional[str] = None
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
    lab_consecutive_override: Optional[int] = Field(default=None, ge=1, le=4)


class InstitutionBootstrapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_code: str = Field(default="CSE", min_length=1, max_length=20)
    department_name: str = Field(default="Computer Science & Engineering", min_length=2, max_length=150)
    branch_code: str = Field(default="CSE", min_length=1, max_length=20)
    branch_name: str = Field(default="B.Tech CSE", min_length=2, max_length=150)
    academic_year: int = Field(default=2026, ge=2020, le=2100)
    semester: int = Field(default=1, ge=1, le=4)
    academic_label: str = Field(default="2026-27 Sem I", min_length=2, max_length=30)
    campus_code: str = Field(default="MAIN", min_length=1, max_length=30)
    campus_name: str = Field(default="Main Campus", min_length=2, max_length=150)
    building_code: str = Field(default="MAIN-BLK", min_length=1, max_length=30)
    building_name: str = Field(default="Academic Block A", min_length=2, max_length=150)
    rooms: List[BootstrapRoomItem] = Field(default_factory=list)
    faculty: List[BootstrapFacultyItem] = Field(default_factory=list)
    subjects: List[BootstrapSubjectItem] = Field(default_factory=list)
    sections: List[BootstrapSectionItem] = Field(default_factory=list)
    elective_baskets: List[BootstrapElectiveBasketItem] = Field(default_factory=list)
    assignments: List[BootstrapAssignmentItem] = Field(default_factory=list)


class ReadinessDimension(BaseModel):
    key: str
    label: str
    score: int
    max_score: int
    status: str
    detail: str


class InstitutionReadinessReport(BaseModel):
    institution_id: int
    institution_name: str
    short_name: str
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


class ScheduleCertificateResponse(BaseModel):
    institution_id: int
    institution_name: str
    short_name: str
    version_id: int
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
