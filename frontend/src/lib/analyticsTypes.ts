import type { TimetableVersionInfo } from '@/lib/types';

export type AnalyticsTab = 'overview' | 'space' | 'faculty' | 'curriculum' | 'welfare' | 'solver';
export type MeasuredNumber = number | null;

export interface ConstraintEvidence {
  constraint: string;
  name: string;
  score: MeasuredNumber;
  violations: MeasuredNumber;
  type: 'Hard' | 'Soft';
  status: string;
}

export interface VenueScatterPoint {
  entry_id: number;
  room_code: string;
  section_name: string;
  subject_code: string;
  capacity: number | null;
  strength: number | null;
  block: string | null;
  fit_status: 'capacity_sufficient' | 'capacity_shortfall' | 'not_measured';
  ratio: number | null;
}

export interface FatigueDay {
  day: string;
  'Observed 1-2h': MeasuredNumber;
  'Observed 3-4h': MeasuredNumber;
  'Observed exactly 5h': MeasuredNumber;
  'Observed over 5h': MeasuredNumber;
}

export interface OccupancySlot { period: number; occupied_rooms: number; total_rooms: number; available_rooms: number; rate: MeasuredNumber; status: 'MEASURED' | 'NOT_MEASURED'; }
export interface OccupancyDay { day: string; slots: OccupancySlot[]; }
export interface RoomTypeMetric { type: string; hours: number; rooms: number; }
export interface BlockMetric { block: string; hours: number; rooms: number; }
export interface BuildingBlockMetric { name: string; classrooms: number; computerLabs: number; gpuLabs: number; totalCapacity: MeasuredNumber; occupancyRate: MeasuredNumber; hours: number; rooms: number; }
export interface GpuVenueMetric { cluster: string; weekly_hours: number; max_capacity: MeasuredNumber; }
export interface FacultyCadreMetric { cadre: string; assigned_hours: MeasuredNumber; relief_hours: number; aicte_cap: MeasuredNumber; recorded_max_hours_per_week: MeasuredNumber; compliance_status: string; total_effective: MeasuredNumber; faculty_count: number; }
export interface DiurnalFacultyMetric { period: string; 'Senior Leadership': MeasuredNumber; 'Faculty / Instructors': MeasuredNumber; }
export interface FacultyLeaderMetric { id: number; name: string; designation: string | null; hours: MeasuredNumber; relief: number; max_cap: MeasuredNumber; recorded_max_hours_per_week: MeasuredNumber; }
export interface LtpMetric { name: string; size: MeasuredNumber; color: string; }
export interface SectionQuotaMetric { section: string; year_level: number; actual_hours: MeasuredNumber; target_quota: MeasuredNumber; compliance: string | null; compliance_status: string; }
export interface ProtectedLockMetric { code: string; name: string; window: string; status: string; satisfied: boolean | null; definition_status: string; }
export interface SpacedRepetitionMetric { pattern: string; count: number; percentage: MeasuredNumber; target: MeasuredNumber; }
export interface CognitiveFlowMetric { period: string; core_theory: MeasuredNumber; active_lab: MeasuredNumber; sl_el_freshness: MeasuredNumber; }
export interface TransitMetric { transition: string; frequency_weekly: number; decoupled_by_lunch: MeasuredNumber; status: string; }
export interface RevisionTrajectoryMetric { version: string; room_clashes: MeasuredNumber; faculty_clashes: MeasuredNumber; total: MeasuredNumber; audit_status: string; }
export interface SolverRunEvidence { id: number; algorithm: string; status: string; runtime_seconds: MeasuredNumber; hard_violations: MeasuredNumber; soft_violations: MeasuredNumber; fitness_score: MeasuredNumber; generation_count: MeasuredNumber; }
export interface SolverRunEventEvidence { sequence: number; event_type: string; status: string; at: string | null; payload: Record<string, unknown>; }

export interface IdleGapEvidence {
  cohort: string;
  reference_baseline: number | null;
  observed_idle_gaps: number | null;
  comparison_status: string;
}

export interface AnalyticsOverview {
  version_id: number | null;
  version_label: string;
  total_students: number;
  total_sections: number;
  total_faculty: number;
  total_rooms: number;
  available_rooms: number;
  total_subjects: number;
  scheduled_slots: MeasuredNumber;
  scheduled_periods: MeasuredNumber;
  occupancy_rate: MeasuredNumber;
  total_clashes: MeasuredNumber;
  room_clashes: MeasuredNumber;
  faculty_clashes: MeasuredNumber;
  zero_clash_gate: boolean | null;
  clash_audit_status: string;
  aicte_compliance_rate: MeasuredNumber;
  aicte_compliance_status: string;
  key_ratios: {
    student_faculty_ratio: string | null;
    avg_seat_utilization: string | null;
    weekly_total_periods: MeasuredNumber;
    sl_el_protected_hours: MeasuredNumber;
  };
}

export interface AnalyticsDashboardPayload {
  version_id: number | null;
  generated_at: string;
  source_as_of: string | null;
  metric_definition_version: string;
  domain_status: Record<string, 'MEASURED' | 'PARTIAL' | 'NOT_MEASURED'>;
  overview: AnalyticsOverview;
  space: {
    total_venues: number;
    available_venues: number;
    unavailable_venues: number;
    room_assignment_coverage: {
      scheduled_entries: number;
      room_assigned_entries: number;
      roomless_entries: number;
      coverage_rate: number | null;
      status: 'MEASURED' | 'PARTIAL' | 'NOT_MEASURED';
    };
    scatter_fit: VenueScatterPoint[];
    scatter_fit_total: number;
    occupancy_heatmap: OccupancyDay[];
    room_types: RoomTypeMetric[];
    blocks: BlockMetric[];
    building_blocks: BuildingBlockMetric[];
    gpu_cluster_load: GpuVenueMetric[];
  };
  faculty: {
    aicte_cap_compliance: FacultyCadreMetric[];
    daily_fatigue_histogram: FatigueDay[];
    diurnal_teaching_curve: DiurnalFacultyMetric[];
    top_faculty_leaderboard: FacultyLeaderMetric[];
    faculty_radar_scores: Array<{ subject: string; score: number; benchmark: number }>;
    faculty_assignment_coverage: {
      normalized_assignment_entries: number;
      legacy_assignment_entries: number;
      unassigned_teaching_entries: number;
      unassigned_teaching_rows: Array<{
        entry_id: number;
        section: string;
        subject: string;
        entry_type: string;
        day: string | null;
        period: number | null;
      }>;
      status: string;
    };
  };
  curriculum: {
    ltp_composition: LtpMetric[];
    ltp_source: string;
    section_quota_tracker: SectionQuotaMetric[];
    protected_locks: ProtectedLockMetric[];
    spaced_repetition: SpacedRepetitionMetric[];
  };
  welfare: {
    cognitive_flow: CognitiveFlowMetric[];
    idle_gaps_comparison: IdleGapEvidence[];
    campus_transit_burden: TransitMetric[];
  };
  solver: {
    revision_trajectory: RevisionTrajectoryMetric[];
    constraint_radar: ConstraintEvidence[];
    solver_convergence: Array<{ time_sec: number; integer_objective: number; best_lp_bound: number }>;
    solver_run_events: SolverRunEventEvidence[];
    agent_decisions: Array<{ agent: string; decisions: number; type: string }>;
    solver_convergence_status: string;
    agent_decisions_status: string;
    solver_run: SolverRunEvidence | null;
  };
}

export interface AnalyticsAuditRun {
  audit_run_key: string;
  timetable_version_id: number;
  status: 'complete' | 'partial' | 'failed';
  checker_name: string;
  checker_version: string;
  policy_sha256: string;
  source_sha256: string;
  evidence_sha256: string;
  rule_coverage: { required: string[]; evaluated: string[]; complete: boolean };
  summary: {
    entry_count?: number;
    hard_violations?: number | null;
    room_clashes?: number | null;
    faculty_clashes?: number | null;
    validator_status?: string;
    zero_clash_gate?: boolean | null;
  };
  started_at: string;
  completed_at: string;
}

export interface AnalyticsAuditHistory {
  latest: AnalyticsAuditRun | null;
  runs: AnalyticsAuditRun[];
}

export interface AnalyticsComparisonMetric {
  baseline: number | null;
  candidate: number | null;
  delta: number | null;
  status: 'comparable' | 'not_measured' | 'not_comparable';
  reason: string | null;
}

export interface AnalyticsVersionComparison {
  baseline_version_id: number;
  baseline_version_label: string;
  candidate_version_id: number;
  candidate_version_label: string;
  metrics: Record<string, AnalyticsComparisonMetric>;
  context: {
    academic_year: 'same' | 'different';
    policy: 'same' | 'different' | 'unknown';
    solver_algorithm: 'same' | 'different' | 'unknown';
    solver_parameters: 'same' | 'different' | 'unknown';
    master_data_basis: 'current_shared_tenant_snapshot';
  };
  comparison_status: 'comparable' | 'partial';
}

export type AnalyticsVersion = TimetableVersionInfo;

export function isAnalyticsTab(value: string | null | undefined): value is AnalyticsTab {
  return value === 'overview' || value === 'space' || value === 'faculty'
    || value === 'curriculum' || value === 'welfare' || value === 'solver';
}
