from pydantic import BaseModel, Field, ConfigDict, field_validator
from typing import List, Dict, Optional, Any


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


class FacultyCreate(BaseModel):
    name: str = Field(..., description="Faculty full name with title")
    employee_id: Optional[str] = Field(None, description="Unique institutional ID")
    dept_id: Optional[int] = Field(1, description="Department ID")
    designation: str = Field("Assistant Professor", description="Professor | Associate Professor | Assistant Professor")
    cadre: Optional[str] = Field(None, description="Faculty cadre: CADRE_PROF_DIRECTOR ... CADRE_CONTRACT")
    admin_role: Optional[str] = Field(None, description="Administrative designation: Dean / HoD, etc.")
    relief_hours: int = Field(0, ge=0, le=20, description="Administrative teaching relief hours per week")
    phone: Optional[str] = Field("N/A", description="Contact Phone Number")
    email: Optional[str] = Field(None, description="Institutional Email Address")
    max_hours_per_week: int = Field(16, ge=1, le=30, description="Weekly hours limit")
    max_daily_classes: int = Field(5, ge=1, le=8, description="Max classes allowed per day")
    is_external: bool = Field(False, description="Industry or external instructor flag")
    availability: Optional[Dict[str, List[int]]] = Field(
        default_factory=lambda: {
            "MON": [1, 2, 3, 4, 5, 6, 7, 8],
            "TUE": [1, 2, 3, 4, 5, 6, 7, 8],
            "WED": [1, 2, 3, 4, 5, 6, 7, 8],
            "THU": [1, 2, 3, 4, 5, 6, 7, 8],
            "FRI": [1, 2, 3, 4, 5, 6, 7, 8],
            "SAT": [1, 2, 3, 4, 5, 6, 7, 8],
        },
        description="Availability grid: {'MON': [1,2,3...], ...}"
    )
    subjects_taught: Optional[List[str]] = Field(default_factory=list, description="List of subject codes taught")
    assigned_sections: Optional[List[str]] = Field(default_factory=list, description="List of section names taught")
    current_weekly_hours: Optional[int] = Field(0, description="Computed weekly workload hours")

    @field_validator("availability")
    @classmethod
    def validate_availability(cls, value: Optional[Dict[str, List[int]]]) -> Optional[Dict[str, List[int]]]:
        if value is None:
            return value
        allowed_days = {"MON", "TUE", "WED", "THU", "FRI", "SAT"}
        invalid_days = set(value) - allowed_days
        if invalid_days:
            raise ValueError(f"Unsupported availability days: {', '.join(sorted(invalid_days))}")
        for day, periods in value.items():
            if len(periods) != len(set(periods)) or any(period < 1 or period > 8 for period in periods):
                raise ValueError(f"Availability for {day} must contain unique periods from 1 to 8")
        return {day: sorted(periods) for day, periods in value.items()}


class FacultyUpdate(BaseModel):
    name: Optional[str] = None
    employee_id: Optional[str] = None
    designation: Optional[str] = None
    cadre: Optional[str] = None
    admin_role: Optional[str] = None
    relief_hours: Optional[int] = Field(None, ge=0, le=20)
    phone: Optional[str] = None
    email: Optional[str] = None
    max_hours_per_week: Optional[int] = Field(None, ge=1, le=30)
    max_daily_classes: Optional[int] = Field(None, ge=1, le=8)
    is_external: Optional[bool] = None
    availability: Optional[Dict[str, List[int]]] = None
    subjects_taught: Optional[List[str]] = None
    assigned_sections: Optional[List[str]] = None

    @field_validator("availability")
    @classmethod
    def validate_availability(cls, value: Optional[Dict[str, List[int]]]) -> Optional[Dict[str, List[int]]]:
        return FacultyCreate.validate_availability(value)


class FacultyResponse(FacultyCreate):
    id: int
    created_at: Optional[Any] = None
    updated_at: Optional[Any] = None

    model_config = ConfigDict(from_attributes=True)



class RoomCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=20, description="Room code e.g. 601, 604, AFTF-12")
    dept_id: Optional[int] = Field(1, description="Department ID")
    room_type: str = Field("classroom", description="Canonical venue category")
    capacity: int = Field(60, ge=1, le=500, description="Student seating capacity")
    floor: Optional[str] = Field("6", max_length=10, description="Floor tag: 6, 5, AFTF, AFF, NB")
    block: str = Field("U-Block", min_length=1, max_length=30, description="Canonical campus building or block")
    gpu_capable: bool = Field(False, description="High-GPU compute capable flag")
    is_available: bool = Field(True, description="Maintenance or active availability status")
    aliases: List[str] = Field(default_factory=list, description="Alternate room codes used by imports and solver matching")
    occupied_slots: Optional[int] = Field(0, description="Occupied slots in current schedule")
    session_count: Optional[int] = Field(0, description="Number of scheduled session records")
    utilization_pct: Optional[float] = Field(0.0, description="Weekly utilization percentage")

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
        normalized = value.strip().lower()
        if normalized not in ROOM_TYPES:
            raise ValueError(f"Unsupported room type '{value}'")
        return normalized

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
    capacity: Optional[int] = Field(None, ge=1, le=500)
    floor: Optional[str] = Field(None, max_length=10)
    block: Optional[str] = Field(None, min_length=1, max_length=30)
    gpu_capable: Optional[bool] = None
    is_available: Optional[bool] = None
    aliases: Optional[List[str]] = None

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

    model_config = ConfigDict(from_attributes=True)


class SubjectCreate(BaseModel):
    code: str = Field(..., description="Course code e.g. DS, AI(P), SFCDS")
    full_name: str = Field(..., description="Complete subject title")
    dept_id: Optional[int] = Field(1, description="Department ID")
    lecture_hours: int = Field(3, ge=0, le=25, description="Lecture hours per week (L)")
    tutorial_hours: int = Field(0, ge=0, le=10, description="Tutorial hours per week (T)")
    lab_hours: int = Field(0, ge=0, le=30, description="Practical lab hours per week (P)")
    is_lab: bool = Field(False, description="Requires practical lab room")
    gpu_required: bool = Field(False, description="Requires High-GPU lab")
    slot_type: str = Field("L", description="L | T | P | LIBRARY | IIC | SL_EL | OE | CRT | IDP | M_H")
    requires_consecutive: Optional[int] = Field(None, description="2 or 3 period continuous block lock")


class SubjectUpdate(BaseModel):
    code: Optional[str] = None
    full_name: Optional[str] = None
    lecture_hours: Optional[int] = None
    tutorial_hours: Optional[int] = None
    lab_hours: Optional[int] = None
    is_lab: Optional[bool] = None
    gpu_required: Optional[bool] = None
    slot_type: Optional[str] = None
    requires_consecutive: Optional[int] = None


class SubjectResponse(SubjectCreate):
    id: int

    model_config = ConfigDict(from_attributes=True)


class SectionCreate(BaseModel):
    branch_id: int = Field(1, description="Branch ID")
    year_level: int = Field(2, ge=1, le=4, description="Year level: 1, 2, 3, 4")
    label: str = Field("A", description="Section label: A, B, C...")
    name: str = Field("II AIML-A", description="Full section name")
    strength: int = Field(60, ge=1, le=120, description="Student strength")
    academic_year_id: int = Field(1, description="Academic year ID")
    is_active: bool = Field(True, description="Active schedule status")
    scheduled_slots: Optional[int] = Field(0, description="Total scheduled slots in active version")



class SectionUpdate(BaseModel):
    branch_id: Optional[int] = None
    year_level: Optional[int] = None
    academic_year_id: Optional[int] = None
    label: Optional[str] = None
    name: Optional[str] = None
    strength: Optional[int] = None
    is_active: Optional[bool] = None


class SectionResponse(SectionCreate):
    id: int

    model_config = ConfigDict(from_attributes=True)


class SectionSubjectMapRequest(BaseModel):
    section_id: int
    subject_id: int
    lecture_faculty_id: Optional[int] = None
    tutorial_faculty_id: Optional[int] = None
    lab_lead_faculty_id: Optional[int] = None
    lab_co_faculty_ids: Optional[List[int]] = Field(default_factory=list)
    lecture_slots_needed: int = 3
    tutorial_slots_needed: int = 0
    lab_slots_needed: int = 0


class SectionSubjectMapResponse(BaseModel):
    id: int
    section_id: int
    subject_id: int
    lecture_faculty_id: Optional[int] = None
    tutorial_faculty_id: Optional[int] = None
    lab_lead_faculty_id: Optional[int] = None
    lab_co_faculty_ids: Optional[List[int]] = None
    lecture_slots_needed: int
    tutorial_slots_needed: int
    lab_slots_needed: int
    total_slots: int

    model_config = ConfigDict(from_attributes=True)


class CSVImportResult(BaseModel):
    success: bool
    imported_count: int
    errors: List[str] = Field(default_factory=list)
    message: str


class SystemSettingsPayload(BaseModel):
    profile: Optional[Dict[str, Any]] = Field(default=None, description="Coordinator profile settings")
    academic_policies: Optional[Dict[str, Any]] = Field(default=None, description="Academic workload policies")
    solver_config: Optional[Dict[str, Any]] = Field(default=None, description="CP-SAT solver engine defaults")
    soft_constraint_weights: Optional[Dict[str, int]] = Field(default=None, description="Soft constraint weights SC-01..12")
    webhooks: Optional[Dict[str, Any]] = Field(default=None, description="Outbound system webhooks")
    whatsapp: Optional[Dict[str, Any]] = Field(default=None, description="Automated WhatsApp substitute dispatch settings")
    exam: Optional[Dict[str, Any]] = Field(default=None, description="Exam timetabling shift & seating rules")
    maintenance: Optional[Dict[str, Any]] = Field(default=None, description="Venue maintenance blackout thresholds")
    theme: Optional[Dict[str, Any]] = Field(default=None, description="Visual branding & PDF watermark controls")

