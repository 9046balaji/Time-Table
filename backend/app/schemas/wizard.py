from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
from typing import List, Dict, Any, Optional, Literal


MAX_WIZARD_CONTINUOUS_SLOTS = 12  # Solver technical ceiling, not an institutional duration.


class CourseAssignmentInput(BaseModel):
    section_name: Optional[str] = Field(None, json_schema_extra={"example": "SEC-A"})
    section_id: Optional[str] = Field(None)
    subject_code: str = Field(..., json_schema_extra={"example": "DS"})
    subject_name: str = Field(..., json_schema_extra={"example": "Data Structures"})
    subject_type: str = Field("L", json_schema_extra={"example": "L"})  # L, P, T
    faculty_name: str = Field(..., json_schema_extra={"example": "Dr. A. Faculty"})  # Primary faculty
    co_faculty: List[str] = Field(default_factory=list, json_schema_extra={"example": ["P. Girija", "K. Nikhitha"]})  # Lab co-instructors
    weekly_hours: int = Field(3, ge=1, le=30)
    continuous_slots: int = Field(1, ge=1, le=MAX_WIZARD_CONTINUOUS_SLOTS, strict=True, json_schema_extra={"example": 2})

    @model_validator(mode="after")
    def _check_duration(self):
        if self.continuous_slots > self.weekly_hours:
            raise ValueError("Continuous periods cannot exceed weekly demand.")
        return self

    @field_validator("subject_type")
    @classmethod
    def _validate_subject_type(cls, value: str) -> str:
        norm = str(value or "L").strip().upper()
        if norm not in {"L", "P", "T", "IDP", "LIB", "SL", "EL", "MENTOR", "COUNSELLING"}:
            return norm or "L"
        return norm

    model_config = ConfigDict(from_attributes=True, extra="allow")


class TimetableGenerationRequest(BaseModel):
    branch: Optional[str] = Field(None, json_schema_extra={"example": "CSE"})
    year_level: Optional[str] = Field(None, json_schema_extra={"example": "IV Year"})
    # Section IDs are the canonical generation selector. Name selection stays
    # available for older clients only when each requested name is unambiguous.
    section_ids: List[int] = Field(default_factory=list, max_length=500)
    sections: List[str] = Field(default_factory=list, max_length=500)
    preferred_block: Optional[str] = Field(None, json_schema_extra={"example": "MAIN"})
    max_daily_teaching_hours: int = Field(5, ge=1, le=8)
    max_classes_per_teacher_per_day: int = Field(5, ge=1, le=8)
    solver_timeout_seconds: Optional[int] = Field(None, ge=1, le=1800)
    rooms: Optional[List[Dict[str, Any]]] = Field(None, description="Optional custom room pool to override default building block list")
    assignments: List[CourseAssignmentInput] = Field(default_factory=list)
    use_hierarchical: bool = Field(False, description="Enable hierarchical two-phase decomposition")
    solver_mode: Optional[Literal["boolean", "interval_v2", "two_stage"]] = Field(
        None,
        description="Optional solver execution mode ('boolean', 'interval_v2', or 'two_stage'). Defaults to 'two_stage' for >20-section physical-room runs.",
    )
    linearization_level: int = Field(2, description="CP-SAT linearization level (0, 1, 2)")
    enforce_ltp_bundling: bool = Field(True, description="Enforce 100% pedagogical L-T-P bundling")
    p1_lab_priority: bool = Field(True, description="Prioritize 2-Hour Practical Labs in Period 1")
    gpu_lab_routing: bool = Field(True, description="Route GPU-intensive practical courses to configured GPU Labs")
    generation_mode: str = Field("incremental", description="'incremental' to check & lock existing sections, 'fresh' for isolated version")
    is_incremental: bool = Field(True, description="Check and lock already generated sections in target version to prevent clashes")
    target_version_id: Optional[int] = Field(None, description="Existing timetable version ID to build incrementally upon (defaults to latest active)")
    branch_new_version: bool = Field(False, description="If True, branches to a new revision version; if False, updates target version in-place")
    publish_if_complete: bool = Field(False, description="If True and all active sections are scheduled, marks the version current")
    defer_room_assignment: bool = Field(
        False,
        description=(
            "Save a separate class-complete draft with no room IDs. Requires fresh generation; "
            "physical room rules remain deferred and the draft cannot be published."
        ),
    )
    provisional_class_coverage: bool = Field(
        False,
        description=(
            "Explicitly generate against the selected live section-subject period demand when signed policy or "
            "exact faculty mappings are incomplete. Requires fresh roomless mode; policy and staffing remain "
            "unverified, and the resulting draft cannot be published."
        ),
    )
    provisional_use_known_faculty: bool = Field(
        False,
        description=(
            "In provisional roomless class-coverage mode, constrain only the exact lead-faculty mapping "
            "already stored on each selected section-component row. Unmapped rows remain unscheduled by "
            "faculty and staffing stays unverified; no same-subject fallback or co-faculty pool is inferred."
        ),
    )
    provisional_persist_known_faculty: bool = Field(
        False,
        description=(
            "In provisional roomless class-coverage mode, persist exact source-mapped subject leads on "
            "L/T/P periods and mapped practical co-faculty. Staffing remains unverified and the draft "
            "remains nonpublishable. Requires provisional_use_known_faculty."
        ),
    )
    institution_id: Optional[int] = Field(None, description="Target institution ID; authenticated tenant context is authoritative")

    @field_validator("section_ids")
    @classmethod
    def _validate_section_ids(cls, values: List[int]) -> List[int]:
        if any(type(value) is not int or value < 1 for value in values):
            raise ValueError("section_ids must contain positive integer institution section IDs")
        if len(values) != len(set(values)):
            raise ValueError("section_ids must not contain duplicate IDs")
        return values

    @field_validator("sections")
    @classmethod
    def _normalize_section_names(cls, values: List[str]) -> List[str]:
        normalized = [str(value).strip() for value in values]
        if any(not value for value in normalized):
            raise ValueError("sections must not contain blank names")
        if len(normalized) != len(set(normalized)):
            raise ValueError("sections must not contain duplicate names")
        return normalized

    @model_validator(mode="after")
    def _validate_section_selector(self):
        if self.section_ids and self.sections:
            raise ValueError("Provide section_ids or sections, not both")
        return self

    @field_validator("linearization_level")
    @classmethod
    def _validate_linearization(cls, value: int) -> int:
        if value not in (0, 1, 2):
            raise ValueError("linearization_level must be 0, 1, or 2")
        return value

    @field_validator("generation_mode")
    @classmethod
    def _validate_generation_mode(cls, value: str) -> str:
        norm = str(value or "incremental").strip().lower()
        if norm not in {"incremental", "fresh"}:
            raise ValueError("generation_mode must be 'incremental' or 'fresh'")
        return norm

    model_config = ConfigDict(from_attributes=True)


class WorkingVersionSummary(BaseModel):
    version_id: Optional[int] = None
    version_label: str = "Draft"
    total_sections: int = 0
    scheduled_sections: List[Dict[str, Any]] = Field(default_factory=list)
    available_sections: List[str] = Field(default_factory=list)
    pending_sections: List[str] = Field(default_factory=list)
    total_entries: int = 0
    is_current: bool = False
    notes: Optional[str] = None
    institution_timezone: Optional[str] = Field(None, description="Institution IANA timezone identifier")
    created_at_local: Optional[str] = Field(None, description="Version creation date & time in the institution's local timezone")
    updated_at_local: Optional[str] = Field(None, description="Version last update date & time in the institution's local timezone")
    created_at_ist: Optional[str] = Field(None, description="Version creation date & time in Indian 12-hour format")
    updated_at_ist: Optional[str] = Field(None, description="Version last update date & time in Indian 12-hour format")
    section_timestamps: Dict[str, str] = Field(default_factory=dict, description="Map of section name to Indian 12-hour creation timestamp")

    model_config = ConfigDict(from_attributes=True)


class WizardGenerationResponse(BaseModel):
    status: str
    solver_status: Optional[str] = Field(None, description="Raw solver status: OPTIMAL, FEASIBLE, PARTIAL, INFEASIBLE, TIMEOUT")
    validation_status: Optional[str] = Field(None, description="Authoritative validation status: VALIDATED, REJECTED, FAILED, BYPASSED")
    publication_status: Optional[str] = Field(None, description="Version publication status: PUBLISHED, DRAFT, FAILED, NOT_APPLICABLE")
    room_assignment_status: Optional[str] = Field(
        None, description="ASSIGNED for normal generation or PENDING for a class-complete room-pending draft"
    )
    class_coverage_status: Optional[str] = Field(
        None, description="COMPLETE only when canonical section/subject demand is exactly met"
    )
    academic_policy_status: Optional[str] = Field(
        None, description="APPROVED, UNVERIFIED, or NOT_APPLICABLE; independent of class-period coverage"
    )
    staffing_status: Optional[str] = Field(
        None, description="STAFFED, PENDING, or UNVERIFIED; independent of class-period coverage"
    )
    staffing_findings: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Per-component instructor mapping/workload findings; never counted as missing class periods",
    )
    persistence_status: str = Field("NOT_ATTEMPTED", description="NOT_ATTEMPTED, COMMITTED or FAILED; independent of solver feasibility")
    persistence_error: Optional[str] = Field(None, description="Safe summary when a candidate was not committed")
    session_contract_status: str = Field(
        "UNAVAILABLE_LEGACY",
        description="UNAVAILABLE_LEGACY until wizard output and persistence carry a verified P04 session snapshot",
    )
    session_contract_unavailable_reasons: List[str] = Field(
        default_factory=list,
        description="Explicit P04 inputs/integration gaps; not academic policy approval",
    )
    warnings: List[str] = Field(default_factory=list, description="Non-fatal post-commit notices or candidate outcome details")
    runtime_seconds: float
    entries_count: int
    candidate_entries_count: Optional[int] = Field(None, description="Solver candidate rows before persistence, including locked and newly generated rows")
    hard_violations: int
    hard_conflict_free: bool = Field(False, description="True only when ConflictChecker and hard-veto agents report zero hard violations")
    demand_complete: bool = Field(False, description="True only when all requested curriculum demand is scheduled")
    hard_constraint_violations: Optional[int] = Field(
        None, description="Independent hard-rule failures, including exact demand completeness and checker conflicts"
    )
    conflict_checker_hard_violations: Optional[int] = Field(
        None, description="Room, faculty, and section conflicts reported by ConflictChecker"
    )
    solver_reported_issue_count: Optional[int] = Field(
        None, description="Legacy aggregate reported by the solver before canonical demand reconciliation"
    )
    solver_non_demand_findings: Optional[int] = Field(
        None, description="Solver findings remaining after its prior demand count and failed stages are separated"
    )
    failed_solver_stages: Optional[int] = Field(None, description="Hierarchical solver stages without a complete candidate")
    hard_veto_agent_findings: Optional[int] = Field(
        None, description="Finding count reported by hard-veto agents during independent acceptance"
    )
    demand_integrity_violations: Optional[int] = Field(
        None, description="Excess, unmapped, or duplicate candidate assignment periods"
    )
    soft_violations: int
    message: str
    version_id: Optional[int] = None
    version_label: Optional[str] = None
    generation_mode: str = Field("incremental", description="Generation mode used: 'incremental' or 'fresh'")
    locked_sections_count: int = Field(0, description="Number of previously scheduled sections protected against clashes")
    locked_sections: List[str] = Field(default_factory=list, description="Names of previously scheduled sections locked")
    locked_sections_info: Optional[List[Dict[str, Any]]] = Field(default_factory=list, description="Detailed info of locked sections with slots and creation timestamps")
    newly_scheduled_sections: List[str] = Field(default_factory=list, description="Sections newly scheduled in this run")
    total_version_sections: int = Field(0, description="Total sections present in the updated timetable version")
    warm_start_hints_count: Optional[int] = Field(None, description="Number of generic CP-SAT warm-start hints; not a Laya model count")
    warm_start_hints_source: Optional[str] = Field(None, description="Reported source of CP-SAT warm-start hints")
    laya_hints_count: Optional[int] = Field(None, deprecated=True, description="Deprecated compatibility alias; count does not establish Laya model use")
    institution_timezone: Optional[str] = Field(None, description="Institution IANA timezone identifier")
    created_at_local: Optional[str] = Field(None, description="Generation run timestamp in the institution's local timezone")
    version_created_at_local: Optional[str] = Field(None, description="Target timetable version creation timestamp in the institution's local timezone")
    version_updated_at_local: Optional[str] = Field(None, description="Target timetable version last update timestamp in the institution's local timezone")
    created_at_ist: Optional[str] = Field(None, description="Generation run timestamp in Indian 12-hour format")
    version_created_at_ist: Optional[str] = Field(None, description="Target timetable version creation timestamp in Indian 12-hour format")
    version_updated_at_ist: Optional[str] = Field(None, description="Target timetable version last update timestamp in Indian 12-hour format")
    section_timestamps: Optional[Dict[str, str]] = Field(default_factory=dict, description="Per-section Indian 12-hour creation timestamps under this version")
    agent_audit: Optional[Dict[str, Any]] = Field(None, description="15-Agent Consensus Audit summary")
    unscheduled_demand: Optional[int] = Field(0, description="Total unscheduled curriculum contact periods across all sections")
    completion_rate: Optional[float] = Field(100.0, description="Curriculum demand fulfillment percentage")
    is_complete: Optional[bool] = Field(True, description="True only if every required academic period is scheduled with zero hard violations")
    demand_report: Optional[Dict[str, Any]] = Field(
        None,
        description="Canonical section/subject/component demand ledger with required, covered, missing, excess, unmapped and duplicate periods.",
    )
    demand_stage_trace: Optional[Dict[str, Any]] = Field(
        None,
        description="Observational hashes and period deltas across source, wizard, solver-ledger and API acceptance demand stages.",
    )
    candidate_assignment_periods: Optional[int] = Field(None, description="All solver candidate period rows before validation")
    valid_demand_covered_periods: Optional[int] = Field(None, description="Candidate rows credited once against exact canonical demand")
    excess_assignment_periods: Optional[int] = Field(None, description="Candidate periods beyond exact required demand")
    unmapped_assignment_periods: Optional[int] = Field(None, description="Candidate periods without a unique exact demand identity")
    duplicate_assignment_periods: Optional[int] = Field(None, description="Repeated assignment IDs or occupied period identities")
    persisted_entry_count: Optional[int] = Field(None, description="Rows actually persisted; zero for rejected candidates")
    constraint_matrix: Optional[Dict[str, Any]] = Field(None, description="Independent hard/soft rule evaluation used by the pre-commit acceptance gate")
    solver_diagnostics: Optional[Dict[str, Any]] = Field(
        None,
        description="P08 solver telemetry and verified provenance; not an independent acceptance result",
    )
    excel_file_name: Optional[str] = Field(None, description="Generated production Excel file name")
    executive_synthesis: Optional[Dict[str, Any]] = Field(None, description="Explainable AI executive synthesis fusing 7-agent consensus, diurnal rhythm, and compliance certification")
    entries: List[Dict[str, Any]] = Field(description="Solver candidate rows; these are not saved unless persistence_status is COMMITTED")

    model_config = ConfigDict(from_attributes=True)


