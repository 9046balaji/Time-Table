"""Typed, nullable response contract for the Institutional Analytics Observatory."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class AnalyticsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KeyRatios(AnalyticsModel):
    student_faculty_ratio: str | None
    avg_seat_utilization: str | None
    weekly_total_periods: int | None
    sl_el_protected_hours: int | None


class ClashBreakdown(AnalyticsModel):
    room_clashes: int | None
    faculty_clashes: int | None
    quota_clashes: int | None


class AnalyticsOverview(AnalyticsModel):
    version_id: int | None
    version_label: str
    total_students: int
    total_sections: int
    total_faculty: int
    total_rooms: int
    available_rooms: int
    total_subjects: int
    scheduled_slots: int | None
    scheduled_periods: int | None
    occupancy_rate: float | None
    total_clashes: int | None
    room_clashes: int | None
    faculty_clashes: int | None
    zero_clash_gate: bool | None
    clash_audit_status: str
    clash_breakdown: ClashBreakdown
    aicte_compliance_rate: float | None
    aicte_compliance_status: str
    key_ratios: KeyRatios


class VenueFitPoint(AnalyticsModel):
    entry_id: int
    room_code: str
    section_name: str
    subject_code: str | None
    capacity: int | None
    strength: int | None
    block: str | None
    fit_status: Literal["capacity_sufficient", "capacity_shortfall", "not_measured"]
    ratio: float | None


class OccupancySlot(AnalyticsModel):
    period: int
    occupied_rooms: int
    total_rooms: int
    available_rooms: int
    rate: float | None
    status: Literal["MEASURED", "NOT_MEASURED"]


class OccupancyDay(AnalyticsModel):
    day: str
    slots: list[OccupancySlot]


class RoomTypeMetric(AnalyticsModel):
    type: str
    hours: int
    rooms: int


class BlockMetric(AnalyticsModel):
    block: str
    hours: int
    rooms: int


class BuildingBlockMetric(AnalyticsModel):
    name: str
    classrooms: int
    computerLabs: int
    gpuLabs: int
    totalCapacity: int | None
    occupancyRate: float | None
    hours: int
    rooms: int


class GpuVenueMetric(AnalyticsModel):
    cluster: str
    weekly_hours: int
    max_capacity: int | None


class RoomAssignmentCoverage(AnalyticsModel):
    scheduled_entries: int
    room_assigned_entries: int
    roomless_entries: int
    coverage_rate: float | None
    status: Literal["MEASURED", "PARTIAL", "NOT_MEASURED"]


class SpaceAnalytics(AnalyticsModel):
    total_venues: int
    available_venues: int
    unavailable_venues: int
    room_assignment_coverage: RoomAssignmentCoverage
    scatter_fit: list[VenueFitPoint]
    scatter_fit_total: int
    occupancy_heatmap: list[OccupancyDay]
    room_types: list[RoomTypeMetric]
    blocks: list[BlockMetric]
    building_blocks: list[BuildingBlockMetric]
    gpu_cluster_load: list[GpuVenueMetric]


class CadreWorkloadMetric(AnalyticsModel):
    cadre: str
    assigned_hours: float | None
    relief_hours: float
    aicte_cap: float | None
    recorded_max_hours_per_week: float | None
    compliance_status: str
    total_effective: float | None
    faculty_count: int


class FacultyFatigueDay(AnalyticsModel):
    day: str
    model_config = ConfigDict(extra="allow")
    # Legacy chart keys are accepted verbatim by the frontend contract.
    observed_1_2h: int | None = None


class FacultyAssignmentCoverage(AnalyticsModel):
    normalized_assignment_entries: int
    legacy_assignment_entries: int
    unassigned_teaching_entries: int
    unassigned_teaching_rows: list[dict[str, Any]]
    status: str


class DiurnalFacultyMetric(AnalyticsModel):
    period: str
    model_config = ConfigDict(extra="allow")
    senior_leadership: int | None = None


class FacultyLeaderMetric(AnalyticsModel):
    id: int
    name: str
    designation: str | None
    hours: float | None
    relief: float
    max_cap: float | None
    recorded_max_hours_per_week: float | None


class FacultyAnalytics(AnalyticsModel):
    aicte_cap_compliance: list[CadreWorkloadMetric]
    daily_fatigue_histogram: list[dict[str, int | str | None]]
    diurnal_teaching_curve: list[dict[str, int | str | None]]
    top_faculty_leaderboard: list[FacultyLeaderMetric]
    faculty_radar_scores: list[dict[str, str | float]]
    faculty_radar_status: str
    faculty_assignment_coverage: FacultyAssignmentCoverage


class LtpMetric(AnalyticsModel):
    name: str
    size: int | None
    color: str


class SectionQuotaMetric(AnalyticsModel):
    section: str
    year_level: int
    actual_hours: int | None
    target_quota: int | None
    compliance: str | None
    compliance_status: str


class ProtectedLockMetric(AnalyticsModel):
    code: str
    name: str
    window: str
    status: str
    satisfied: bool | None
    definition_status: str


class SpacedRepetitionMetric(AnalyticsModel):
    pattern: str
    count: int
    percentage: float | None
    target: float | None


class CurriculumAnalytics(AnalyticsModel):
    ltp_composition: list[LtpMetric]
    ltp_source: str
    section_quota_tracker: list[SectionQuotaMetric]
    protected_locks: list[ProtectedLockMetric]
    spaced_repetition: list[SpacedRepetitionMetric]


class CognitiveFlowMetric(AnalyticsModel):
    period: str
    core_theory: float | None
    active_lab: float | None
    sl_el_freshness: float | None


class IdleGapMetric(AnalyticsModel):
    cohort: str
    reference_baseline: int | None
    observed_idle_gaps: int | None
    comparison_status: str


class TransitMetric(AnalyticsModel):
    transition: str
    frequency_weekly: int
    decoupled_by_lunch: int | None
    status: str


class WelfareAnalytics(AnalyticsModel):
    cognitive_flow: list[CognitiveFlowMetric]
    idle_gaps_comparison: list[IdleGapMetric]
    campus_transit_burden: list[TransitMetric]


class ConstraintEvidence(AnalyticsModel):
    constraint: str
    name: str
    score: float | None
    violations: int | None
    type: Literal["Hard", "Soft"]
    status: str


class RevisionTrajectoryMetric(AnalyticsModel):
    version: str
    room_clashes: int | None
    faculty_clashes: int | None
    total: int | None
    audit_status: str


class SolverRunEvidence(AnalyticsModel):
    id: int
    algorithm: str
    status: str
    runtime_seconds: float | None
    hard_violations: int | None
    soft_violations: int | None
    fitness_score: float | None
    generation_count: int | None


class SolverRunEventEvidence(AnalyticsModel):
    sequence: int
    event_type: str
    status: str
    at: str | None
    payload: dict[str, Any]


class SolverAnalytics(AnalyticsModel):
    revision_trajectory: list[RevisionTrajectoryMetric]
    constraint_radar: list[ConstraintEvidence]
    solver_convergence: list[dict[str, float]]
    solver_run_events: list[SolverRunEventEvidence]
    agent_decisions: list[dict[str, str | int]]
    solver_convergence_status: str
    agent_decisions_status: str
    solver_run: SolverRunEvidence | None


class AnalyticsDashboard(AnalyticsModel):
    version_id: int | None
    generated_at: str
    source_as_of: str | None
    metric_definition_version: str
    domain_status: dict[str, Literal["MEASURED", "PARTIAL", "NOT_MEASURED"]]
    overview: AnalyticsOverview
    space: SpaceAnalytics
    faculty: FacultyAnalytics
    curriculum: CurriculumAnalytics
    welfare: WelfareAnalytics
    solver: SolverAnalytics


class AnalyticsAuditRunResponse(AnalyticsModel):
    audit_run_key: str
    timetable_version_id: int
    status: Literal["complete", "partial", "failed"]
    checker_name: str
    checker_version: str
    policy_sha256: str
    source_sha256: str
    evidence_sha256: str
    rule_coverage: dict[str, Any]
    summary: dict[str, Any]
    started_at: str
    completed_at: str


class AnalyticsAuditHistory(AnalyticsModel):
    latest: AnalyticsAuditRunResponse | None
    runs: list[AnalyticsAuditRunResponse]


class AnalyticsComparisonMetric(AnalyticsModel):
    baseline: float | int | None
    candidate: float | int | None
    delta: float | int | None
    status: Literal["comparable", "not_measured", "not_comparable"]
    reason: str | None = None


class AnalyticsComparisonContext(AnalyticsModel):
    academic_year: Literal["same", "different"]
    policy: Literal["same", "different", "unknown"]
    solver_algorithm: Literal["same", "different", "unknown"]
    solver_parameters: Literal["same", "different", "unknown"]
    master_data_basis: Literal["current_shared_tenant_snapshot"]


class AnalyticsVersionComparison(AnalyticsModel):
    baseline_version_id: int
    baseline_version_label: str
    candidate_version_id: int
    candidate_version_label: str
    metrics: dict[str, AnalyticsComparisonMetric]
    context: AnalyticsComparisonContext
    comparison_status: Literal["comparable", "partial"]
