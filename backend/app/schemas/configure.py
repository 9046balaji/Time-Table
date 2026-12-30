from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
from typing import List, Dict, Optional, Any, Union


ROOM_TYPES = {
    "classroom",
    "computer_lab",
    "gpu_lab",
    "project_room",
    "seminar_hall",
    "activity_room",
    "virtual_room",
    "external",
}

# Imported records may be retained before their physical classification is
# known. This value is valid for read responses, but not for room writes.
ROOM_RESPONSE_TYPES = ROOM_TYPES | {"unspecified"}


def _normalize_room_type(value: str, allowed_types: set[str]) -> str:
    normalized = value.strip().lower()
    if normalized not in allowed_types:
        raise ValueError(f"Unsupported room type '{value}'")
    return normalized


class FacultyCreate(BaseModel):
    name: str = Field(..., description="Faculty full name with title")
    # Keep bounded request fields aligned with their SQL column widths to fail
    # at validation instead of at persistence on PostgreSQL.
    employee_id: Optional[str] = Field(None, max_length=30, description="Unique institutional ID")
    dept_id: Optional[int] = Field(None, description="Department ID; leave unset for institution-wide faculty")
    designation: str = Field(..., max_length=50, description="Institution-defined academic designation")
    cadre: Optional[str] = Field(None, max_length=60, description="Faculty cadre: CADRE_PROF_DIRECTOR ... CADRE_CONTRACT")
    admin_role: Optional[str] = Field(None, max_length=60, description="Administrative designation: Dean / HoD, etc.")
    relief_hours: int = Field(..., ge=0, le=20, description="Administrative teaching relief hours per week")
    phone: Optional[str] = Field(None, max_length=30, description="Contact Phone Number")
    email: Optional[str] = Field(None, max_length=100, description="Institutional Email Address")
    max_hours_per_week: int = Field(..., ge=1, le=60, description="Institution-approved weekly teaching limit")
    max_daily_classes: int = Field(..., ge=1, le=8, description="Institution-approved daily teaching limit")
    is_external: bool = Field(False, description="Industry or external instructor flag")
    availability: Optional[Dict[str, List[int]]] = Field(
        None,
        description="Optional period allow-list. Omitted/NULL availability is unrestricted and does not assume a fixed calendar length.",
    )
    subject_preferences: Optional[List[str]] = Field(
        default_factory=list,
        description="Ordered subject codes, highest preference first (up to five; saved as advisory evidence and not applied by the solver).",
    )
    subjects_taught: Optional[List[str]] = Field(default_factory=list, description="List of subject codes taught")
    assigned_sections: Optional[List[str]] = Field(default_factory=list, description="List of section names taught")
    current_weekly_hours: Optional[int] = Field(0, description="Computed weekly workload hours")

    @field_validator("designation")
    @classmethod
    def normalize_designation(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Institution-defined faculty designation is required")
        return normalized

    @field_validator("availability")
    @classmethod
    def validate_availability(cls, value: Optional[Dict[str, List[int]]]) -> Optional[Dict[str, List[int]]]:
        if value is None:
            return value
        allowed_days = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        invalid_days = set(value) - allowed_days
        if invalid_days:
            raise ValueError(f"Unsupported availability days: {', '.join(sorted(invalid_days))}")
        for day, periods in value.items():
            if len(periods) != len(set(periods)) or any(period < 1 or period > 16 for period in periods):
                raise ValueError(f"Availability for {day} must contain unique periods from 1 to 16")
        return {day: sorted(periods) for day, periods in value.items()}

    @field_validator("subject_preferences")
    @classmethod
    def validate_subject_preferences(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        if len(value) > 5:
            raise ValueError("At most five ranked subject preferences are supported by the solver")
        normalized: List[str] = []
        seen: set[str] = set()
        for raw_code in value:
            code = raw_code.strip().upper()
            key = code.casefold()
            if not code:
                raise ValueError("Subject preference codes cannot be blank")
            if key in seen:
                raise ValueError("Subject preference codes must be unique")
            seen.add(key)
            normalized.append(code)
        return normalized


class FacultyUpdate(BaseModel):
    name: Optional[str] = None
    employee_id: Optional[str] = Field(None, max_length=30)
    designation: Optional[str] = Field(None, max_length=50)
    cadre: Optional[str] = Field(None, max_length=60)
    admin_role: Optional[str] = Field(None, max_length=60)
    relief_hours: Optional[int] = Field(None, ge=0, le=20)
    phone: Optional[str] = Field(None, max_length=30)
    email: Optional[str] = Field(None, max_length=100)
    max_hours_per_week: Optional[int] = Field(None, ge=1, le=60)
    max_daily_classes: Optional[int] = Field(None, ge=1, le=8)
    is_external: Optional[bool] = None
    availability: Optional[Dict[str, List[int]]] = None
    subject_preferences: Optional[List[str]] = None
    subjects_taught: Optional[List[str]] = None
    assigned_sections: Optional[List[str]] = None

    @model_validator(mode="after")
    def protect_required_values(self):
        required = {"name", "designation", "relief_hours", "max_hours_per_week", "max_daily_classes", "is_external"}
        for key in self.model_fields_set & required:
            value = getattr(self, key)
            if value is None or isinstance(value, str) and not value.strip():
                raise ValueError(f"{key} cannot be null or blank")
        return self

    @field_validator("availability")
    @classmethod
    def validate_availability(cls, value: Optional[Dict[str, List[int]]]) -> Optional[Dict[str, List[int]]]:
        return FacultyCreate.validate_availability(value)

    @field_validator("subject_preferences")
    @classmethod
    def validate_subject_preferences(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return FacultyCreate.validate_subject_preferences(value)


class FacultyResponse(FacultyCreate):
    id: int
    created_at: Optional[Union[datetime, str]] = None
    updated_at: Optional[Union[datetime, str]] = None

    model_config = ConfigDict(from_attributes=True)



class RoomCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=20, description="Room code e.g. 601, 604, AFTF-12")
    dept_id: Optional[int] = Field(None, description="Department ID; leave unset for institution-wide venues")
    room_type: str = Field(..., description="Canonical venue category")
    capacity: int = Field(..., ge=1, le=5000, description="Student seating capacity")
    floor: Optional[str] = Field(None, max_length=10, description="Optional institution-specific floor label")
    block: str = Field(..., min_length=1, max_length=30, description="Institution-specific building or block")
    gpu_capable: bool = Field(False, description="High-GPU compute capable flag")
    is_available: bool = Field(True, description="Maintenance or active availability status")
    aliases: List[str] = Field(default_factory=list, description="Alternate room codes used by imports and solver matching")
    occupied_slots: Optional[int] = Field(0, description="Occupied slots in current schedule")
    session_count: Optional[int] = Field(0, description="Number of scheduled session records")
    utilization_pct: Optional[float] = Field(0.0, description="Weekly utilization percentage")

    @field_validator("block")
    @classmethod
    def normalize_block(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Institution-defined building or block is required")
        return normalized

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("Room code is required")
        return normalized

    @field_validator("room_type")
    @classmethod
    def validate_room_type(cls, value: str) -> str:
        return _normalize_room_type(value, ROOM_TYPES)

    @field_validator("aliases")
    @classmethod
    def normalize_aliases(cls, value: List[str]) -> List[str]:
        normalized = [alias.strip().upper() for alias in value if alias and alias.strip()]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Room aliases must be unique")
        return sorted(set(normalized))



class RoomUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=1, max_length=20)
    room_type: Optional[str] = None
    capacity: Optional[int] = Field(None, ge=1, le=5000)
    floor: Optional[str] = Field(None, max_length=10)
    block: Optional[str] = Field(None, min_length=1, max_length=30)
    gpu_capable: Optional[bool] = None
    is_available: Optional[bool] = None
    aliases: Optional[List[str]] = None

    @model_validator(mode="after")
    def protect_required_values(self):
        required = {"code", "room_type", "capacity", "block", "gpu_capable", "is_available"}
        for key in self.model_fields_set & required:
            value = getattr(self, key)
            if value is None or isinstance(value, str) and not value.strip():
                raise ValueError(f"{key} cannot be null or blank")
        return self

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        normalized = value.strip().upper()
        if not normalized:
            raise ValueError("Room code is required")
        return normalized

    @field_validator("room_type")
    @classmethod
    def validate_room_type(cls, value: Optional[str]) -> Optional[str]:
        return RoomCreate.validate_room_type(value) if value is not None else value

    @field_validator("aliases")
    @classmethod
    def normalize_aliases(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        return RoomCreate.normalize_aliases(value) if value is not None else value


class RoomResponse(RoomCreate):
    id: int
    updated_at: Optional[datetime] = None

    @field_validator("room_type")
    @classmethod
    def validate_room_type(cls, value: str) -> str:
        return _normalize_room_type(value, ROOM_RESPONSE_TYPES)

    model_config = ConfigDict(from_attributes=True)


class SubjectCreate(BaseModel):
    # Keep request validation aligned with subjects.code VARCHAR(30) so an
    # otherwise valid API request cannot fail later as a database truncation.
    code: str = Field(..., min_length=1, max_length=30, description="Course code e.g. DS, AI(P), SFCDS")
    full_name: str = Field(..., min_length=1, description="Complete subject title")
    dept_id: Optional[int] = Field(1, description="Department ID")
    lecture_hours: int = Field(3, ge=0, le=25, description="Lecture hours per week (L)")
    tutorial_hours: int = Field(0, ge=0, le=10, description="Tutorial hours per week (T)")
    lab_hours: int = Field(0, ge=0, le=30, description="Practical lab hours per week (P)")
    is_lab: bool = Field(False, description="Requires practical lab room")
    gpu_required: bool = Field(False, description="Requires High-GPU lab")
    slot_type: str = Field("L", max_length=20, description="L | T | P | LIBRARY | IIC | SL_EL | OE | CRT | IDP | M_H")
    requires_consecutive: Optional[int] = Field(None, ge=1, le=12, description="Consecutive periods preference/requirement (technical ceiling 12)")

    @field_validator("code", "full_name")
    @classmethod
    def validate_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value


class SubjectUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=1, max_length=30)
    full_name: Optional[str] = Field(None, min_length=1)
    lecture_hours: Optional[int] = Field(None, ge=0, le=25)
    tutorial_hours: Optional[int] = Field(None, ge=0, le=10)
    lab_hours: Optional[int] = Field(None, ge=0, le=30)
    is_lab: Optional[bool] = None
    gpu_required: Optional[bool] = None
    slot_type: Optional[str] = Field(None, max_length=20)
    requires_consecutive: Optional[int] = Field(None, ge=1, le=12)

    @field_validator("code", "full_name")
    @classmethod
    def normalize_text(cls, value: Optional[str]) -> Optional[str]:
        return SubjectCreate.validate_nonblank(value) if value is not None else None

    @model_validator(mode="after")
    def validate_update(self):
        required = {"code", "full_name", "lecture_hours", "tutorial_hours", "lab_hours", "is_lab", "gpu_required", "slot_type"}
        for key in self.model_fields_set & required:
            value = getattr(self, key)
            if value is None or isinstance(value, str) and not value.strip():
                raise ValueError(f"{key} cannot be empty")
        return self


class SubjectResponse(SubjectCreate):
    id: int
    updated_at: Optional[datetime] = None
    # Existing catalog rows can contain historical values above the current
    # two-period write limit. Keep them readable so readiness review and edits
    # can surface the legacy value instead of failing the entire list endpoint.
    requires_consecutive: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


class SectionCreate(BaseModel):
    # These are institution-owned configuration values. Requiring them avoids
    # silently assigning new sections to the first branch/year or to a VFSTR
    # sample section when another tenant omits a field.
    branch_id: int = Field(..., gt=0, description="Institution branch ID")
    year_level: int = Field(..., ge=1, description="Positive institution-configured year level")
    label: str = Field(..., description="Section label: A, B, C...")
    name: str = Field(..., description="Full section name")
    strength: int = Field(..., ge=1, description="Positive institution-configured student strength")
    academic_year_id: int = Field(..., gt=0, description="Institution academic year ID")
    is_active: bool = Field(True, description="Active schedule status")
    scheduled_slots: Optional[int] = Field(0, description="Total scheduled slots in active version")
    anchor_room_id: Optional[int] = Field(None, gt=0)
    anchor_room_code: Optional[str] = Field(None, max_length=20)
    shift_code: Optional[str] = Field(None, max_length=20, description="Optional calendar shift code to bind on creation")

    @field_validator("shift_code")
    @classmethod
    def normalize_shift_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip().upper()
        return cleaned or None

    @field_validator("name", "label")
    @classmethod
    def validate_nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 50:
            raise ValueError("Section name and label must contain 1-50 characters")
        return value



class SectionUpdate(BaseModel):
    branch_id: Optional[int] = Field(None, gt=0)
    year_level: Optional[int] = Field(None, ge=1)
    academic_year_id: Optional[int] = Field(None, gt=0)
    label: Optional[str] = None
    name: Optional[str] = None
    strength: Optional[int] = Field(None, ge=1)
    is_active: Optional[bool] = None
    anchor_room_id: Optional[int] = Field(None, gt=0)
    anchor_room_code: Optional[str] = Field(None, max_length=20)

    @field_validator("name", "label")
    @classmethod
    def normalize_text(cls, value: Optional[str]) -> Optional[str]:
        return SectionCreate.validate_nonblank(value) if value is not None else None

    @model_validator(mode="after")
    def validate_update(self):
        for key in self.model_fields_set:
            if key in {"anchor_room_id", "anchor_room_code"}:
                continue
            value = getattr(self, key)
            if value is None or isinstance(value, str) and not value.strip():
                raise ValueError(f"{key} cannot be empty")
        return self


class SectionResponse(SectionCreate):
    year_level: int = Field(..., ge=1, description="Positive institution-configured year level")
    id: int
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class SectionSubjectMapRequest(BaseModel):
    section_id: int
    subject_id: int
    expected_updated_at: Optional[datetime] = Field(
        None,
        description=(
            "Existing assignment revision timestamp for optimistic concurrency checks. "
            "Send this when updating an assignment; omit it when creating one."
        ),
        exclude=True,
    )
    lecture_faculty_id: Optional[int] = None
    tutorial_faculty_id: Optional[int] = None
    lab_lead_faculty_id: Optional[int] = None
    lab_co_faculty_ids: Optional[List[int]] = Field(default_factory=list)
    lecture_slots_needed: int = Field(..., ge=0, le=168)
    tutorial_slots_needed: int = Field(..., ge=0, le=168)
    lab_slots_needed: int = Field(..., ge=0, le=168)
    lab_consecutive_override: Optional[int] = Field(
        default=None,
        ge=1,
        le=12,
        description="Practical block length in periods (bounded by institution AcademicRegulation and calendar continuity; technical ceiling 12, default max 2)",
    )


class SectionSubjectMapResponse(BaseModel):
    id: int
    updated_at: Optional[datetime] = None
    section_id: int
    subject_id: int
    lecture_faculty_id: Optional[int] = None
    tutorial_faculty_id: Optional[int] = None
    lab_lead_faculty_id: Optional[int] = None
    lab_co_faculty_ids: Optional[List[int]] = None
    lecture_slots_needed: int
    tutorial_slots_needed: int
    lab_slots_needed: int
    lab_consecutive_override: Optional[int] = None
    total_slots: int

    model_config = ConfigDict(from_attributes=True)


class SectionSubjectCloneRequest(BaseModel):
    source_section_id: int
    target_section_id: int


class SectionSubjectCloneResponse(BaseModel):
    copied_assignments: int
    total_slots: int

    model_config = ConfigDict(from_attributes=True)


class CSVImportResult(BaseModel):
    success: bool
    imported_count: int
    valid_count: int = 0
    total_rows: int = 0
    errors: List[str] = Field(default_factory=list)
    message: str
    warnings: List[str] = Field(default_factory=list)


class CSVImportPreview(BaseModel):
    entity_type: str
    valid_count: int
    total_rows: int
    accepted_rows: List[int] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)
    can_commit: bool


class CoordinatorProfileSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Optional[str] = Field(default=None, max_length=120)
    employee_id: Optional[str] = Field(default=None, max_length=60)
    designation: Optional[str] = Field(default=None, max_length=120)
    department: Optional[str] = Field(default=None, max_length=120)
    email: Optional[str] = Field(default=None, max_length=254)
    phone: Optional[str] = Field(default=None, max_length=40)
    office_location: Optional[str] = Field(default=None, max_length=160)


class SystemSettingsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: Optional[CoordinatorProfileSettings] = Field(default=None, description="Coordinator profile settings")


class SystemSettingsHistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=0)
    action: str = Field(pattern="^(BASELINE|UPDATE|ROLLBACK)$")
    actor_id: str = Field(min_length=1, max_length=100)
    reason: str = Field(max_length=500)
    snapshot: Dict[str, str]
    previous_hash: str = Field(pattern="^[0-9a-f]{64}$")
    content_hash: str = Field(pattern="^[0-9a-f]{64}$")
    source_revision: Optional[int] = Field(default=None, ge=0)
    created_at: datetime


class SystemSettingsHistoryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_revision: int = Field(ge=0)
    integrity_verified: bool
    truncated: bool
    entries: List[SystemSettingsHistoryEntry]


class SystemSettingsRollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    target_revision: int = Field(ge=0)
    expected_revision: int = Field(ge=0)
    reason: str = Field(min_length=5, max_length=500)


class SystemSettingsRollbackResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: Dict[str, str]
    revision: int = Field(ge=1)
    target_revision: int = Field(ge=0)
    source_revision: int = Field(ge=0)

