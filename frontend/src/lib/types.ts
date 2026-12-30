export interface MasterVersionedRecord {
  updated_at?: string;
  expected_updated_at?: string;
}

export interface MasterReadiness {
  counts: Record<string, number>;
  issues: Array<{
    code: string;
    message: string;
    tab: string;
    entity_id: number | null;
    severity: string;
    current_values?: Record<string, unknown> | null;
    reference_ids?: Record<string, unknown> | null;
    proposed_action?: string | null;
    entity_type?: 'section' | 'course' | 'faculty' | 'venue' | 'assignment' | 'cohort' | 'institution' | string;
    target?: {
      tab?: string;
      entity_type?: string;
      entity_id?: number | null;
      section_id?: number | null;
      course_id?: number | null;
      field?: string | null;
    } | null;
    expected_values?: Record<string, unknown> | null;
    source_evidence?: {
      source?: string;
      rule_code?: string | null;
      compared_fields?: string[];
    } | null;
    decision_status?: 'ACTION_REQUIRED' | 'REVIEW_REQUIRED' | 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED' | string;
  }>;
}

export interface MasterImpact {
  references: Array<{ relationship: string; count: number }>;
  affected_versions: Array<{ id: number; label: string; is_current: boolean }>;
  scope: string;
}

export interface BulkMasterStateChange { id: number; value: boolean; expected_updated_at: string }
export interface BulkMasterStateResult { entity_type: 'rooms' | 'sections' | 'combined_cohorts'; changed_count: number; undo_changes: BulkMasterStateChange[] }

export interface MasterHistoryEntry {
  id: number;
  actor: string | null;
  action: string;
  timestamp: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
}

export interface Section extends MasterVersionedRecord {
  id: number;
  name: string;
  label?: string;
  branch_id?: number;
  branch_code?: string | null;
  branch_name?: string | null;
  year_level?: number | string; // integer from configure API, "2nd Year" string from sections API
  year?: number;                // integer from sections API (/api/v1/sections)
  academic_year_id?: number;
  branch?: string | null;      // compatibility alias for branch_code
  strength: number;
  academic_year?: number | null;
  academic_semester?: number | null;
  academic_year_label?: string | null;
  academic_year_is_current?: boolean;
  shift_code?: string | null;
  whatsapp_chat_id?: string | null;
  is_active?: boolean;
  scheduled_slots?: number;
  anchor_room_id?: number | null;
  anchor_room_code?: string | null;
}

export interface Faculty extends MasterVersionedRecord {
  id: number;
  name: string;
  employee_id?: string;
  designation: string;
  cadre?: string;
  admin_role?: string;
  relief_hours?: number;
  department?: string;
  dept_id?: number;
  phone?: string;
  email?: string;
  max_hours_per_week?: number;
  max_daily_classes?: number;
  is_external?: boolean;
  is_lab_only?: boolean;
  max_hours?: number;
  hours?: number;
  hours_this_week?: number;
  current_weekly_hours?: number;
  subjects_taught?: string[];
  /** Ordered preference codes (best first), saved as advisory evidence; not applied by the solver. */
  subject_preferences?: string[];
  assigned_sections?: string[];
  availability?: Record<string, number[] | Record<string, 'AVAILABLE' | 'PREFERRED' | 'DISCOURAGED' | 'UNAVAILABLE'>> | {
    schema_version: 2;
    global: Record<string, number[] | Record<string, 'AVAILABLE' | 'PREFERRED' | 'DISCOURAGED' | 'UNAVAILABLE'>>;
    scoped: Record<string, Record<string, number[] | Record<string, 'AVAILABLE' | 'PREFERRED' | 'DISCOURAGED' | 'UNAVAILABLE'>>>;
  };
  aliases?: string[];
}

export type FacultyCreateRequest = Pick<Faculty, 'name' | 'designation'> & {
  relief_hours: number;
  max_hours_per_week: number;
  max_daily_classes: number;
} & Partial<Pick<Faculty, 'employee_id' | 'cadre' | 'admin_role' | 'dept_id' | 'phone' | 'email' | 'is_external' | 'subject_preferences' | 'availability'>>;

export interface FacultyScheduleEntry {
  id?: number | string;
  section?: string;
  day: string;
  period: number;
  subject?: string;
  subjectCode?: string;
  subjectName?: string;
  room?: string;
  roomCode?: string;
  faculty?: string[];
  facultyNames?: string[];
  facultyName?: string;
  faculty_ids?: Array<number | string>;
  entry_type?: string;
  span_periods?: number;
  spanPeriods?: number;
  created_at_ist?: string;
  timing?: {
    label: string;
    time: string;
    type: string;
  };
}

export interface SystemSettingsHistoryEntry {
  revision: number;
  action: 'BASELINE' | 'UPDATE' | 'ROLLBACK';
  actor_id: string;
  reason: string;
  snapshot: Record<string, string>;
  previous_hash: string;
  content_hash: string;
  source_revision: number | null;
  created_at: string;
}

export interface SystemSettingsHistoryResponse {
  current_revision: number;
  integrity_verified: boolean;
  truncated: boolean;
  entries: SystemSettingsHistoryEntry[];
}

export interface SystemSettingsRollbackResponse {
  profile: Record<string, string>;
  revision: number;
  target_revision: number;
  source_revision: number;
}

export interface Room extends MasterVersionedRecord {
  id: number;
  code: string;
  dept_id?: number | null;
  room_type?: string;
  type?: string;
  capacity: number;
  floor?: string | number;
  block?: string;
  gpu_capable?: boolean;
  is_available?: boolean;
  aliases?: string[];
  occupied_slots?: number;
  session_count?: number;
  utilization_pct?: number;
}

export type RoomCreateRequest = Pick<Room, 'code' | 'capacity'> & {
  room_type: string;
  block: string;
} & Partial<Pick<Room, 'dept_id' | 'floor' | 'gpu_capable' | 'is_available' | 'aliases'>>;

export interface RoomScheduleEntry {
  id?: number | string;
  day: string;
  period: number;
  subject?: string;
  subjectCode?: string;
  subject_name?: string;
  section?: string;
  faculty?: string[] | string | null;
  entry_type?: string;
  span_periods?: number;
  spanPeriods?: number;
}

export interface Subject extends MasterVersionedRecord {
  id: number;
  code: string;
  full_name: string;
  name?: string;
  lecture_hours: number;
  tutorial_hours: number;
  lab_hours: number;
  is_lab: boolean;
  gpu_required: boolean;
  slot_type: string;
  year_level?: string | number;
  branch?: string;
  requires_consecutive?: number | null;
}

export interface SectionSubjectMapRequest extends MasterVersionedRecord {
  section_id: number;
  subject_id: number;
  lecture_faculty_id?: number | null;
  tutorial_faculty_id?: number | null;
  lab_lead_faculty_id?: number | null;
  lab_co_faculty_ids?: number[] | null;
  lecture_slots_needed: number;
  tutorial_slots_needed: number;
  lab_slots_needed: number;
  lab_consecutive_override?: number | null;
}

export interface SectionSubjectAssignment extends SectionSubjectMapRequest {
  id: number;
  section_name: string;
  subject_code: string;
  subject_name: string;
  lab_co_faculty_ids: number[] | null;
  total_slots: number;
}

export interface SectionSubjectCloneResult {
  copied_assignments: number;
  total_slots: number;
}

export interface DepartmentMaster extends MasterVersionedRecord {
  id: number;
  code: string;
  name: string;
  head_faculty_id?: number | null;
  program_type?: string | null;
}

export interface BranchMaster extends MasterVersionedRecord {
  id: number;
  dept_id: number;
  code: string;
  name: string;
}

export interface AcademicYearMaster extends MasterVersionedRecord {
  id: number;
  year: number;
  semester: number;
  label?: string | null;
  is_current: boolean;
  start_date?: string | null;
  end_date?: string | null;
}

export interface CombinedCohortMaster extends MasterVersionedRecord {
  id: number;
  code: string;
  primary_section_id?: number | null;
  primary_section_name: string;
  secondary_section_names: string[];
  subject_code: string;
  subject_name?: string | null;
  designated_room_id?: number | null;
  designated_room_code?: string | null;
  room_capacity_needed: number;
  is_active: boolean;
}

export interface InstitutionalSlotLockMaster extends MasterVersionedRecord {
  id: number;
  lock_type: string;
  day: string;
  period: number;
  target_year_level?: number | null;
  description?: string | null;
  is_active: boolean;
}

export interface ConfiguredTimeSlot extends MasterVersionedRecord {
  id: number;
  day: string;
  period?: number | null;
  slot_label?: string | null;
  start_time: string;
  end_time: string;
  is_blocked: boolean;
}

export type MasterImportEntity = "faculty" | "rooms" | "subjects" | "sections" | "assignments";

export interface CSVImportPreview {
  entity_type: MasterImportEntity;
  valid_count: number;
  total_rows: number;
  accepted_rows: number[];
  errors: string[];
  can_commit: boolean;
}

export interface CSVImportResult {
  success: boolean;
  imported_count: number;
  valid_count: number;
  total_rows: number;
  errors: string[];
  message: string;
  warnings?: string[];
}

export interface DragDropSwapRequest {
  entry_id: string | number;
  version_id?: number;
  from_day?: string;
  from_period?: number;
  to_day?: string;
  to_period?: number;
  target_day?: string;
  target_period?: number;
  target_room_code?: string;
  room_code?: string;
  section_name?: string;
  faculty_names?: string[];
}

export interface ValidationMoveResult {
  is_valid: boolean;
  conflict_reason?: string;
  hard_violations_count?: number;
}

export interface ClashDetail {
  clash_type: 'ROOM' | 'FACULTY' | 'STUDENT' | 'BREAK';
  day: string;
  period: number;
  periods?: number[];
  period_label?: string;
  duration_hours?: number;
  room?: string;
  faculty?: string;
  room_id?: number;
  section_a: string;
  section_a_id?: number;
  subject_a: string;
  section_b: string;
  section_b_id?: number;
  subject_b: string;
  message: string;
  is_violation?: boolean;
}

export interface ExcelImportFidelity {
  status: 'CANONICAL_ROUNDTRIP' | 'LEGACY_DISPLAY_ONLY';
  roundtrip_metadata_present: boolean;
  warnings: string[];
}

export interface ImportConstraintRule {
  code?: string;
  name?: string;
  type?: string;
  status: 'PASS' | 'FAIL' | 'PARTIAL' | 'NOT_EVALUATED' | 'NOT_APPLICABLE' | 'DEFERRED';
  violations_count: number;
  evidence?: string;
  details?: unknown[];
}

export interface ImportConstraintMatrix {
  is_valid: boolean;
  total_slots: number;
  evaluated_candidate_slots: number;
  total_hard_violations: number;
  hard_rules_summary: {
    total: number;
    passed: number;
    failed: number;
    not_evaluated: number;
    partial: number;
    deferred: number;
  };
  soft_rules_summary: {
    total: number;
    passed: number;
    failed: number;
    not_evaluated: number;
  };
  rules: Record<string, ImportConstraintRule>;
}

export interface ExcelImportCalendarConfiguration {
  status: 'NOT_IMPORTED' | 'IMPORTED' | string;
  warnings: string[];
  preview_only?: boolean;
  scope_status?: 'UNRESOLVED' | string;
  source_format?: string | null;
  academic_year_id?: number | null;
  term?: string | null;
  shift_code?: string | null;
  profiles?: ExcelImportCalendarEvidenceProfile[];
  diagnostics?: ExcelImportCalendarDiagnostic[];
  source_data_status?: Record<string, unknown>;
}

export interface ExcelImportCalendarWindow {
  coordinate: number;
  label?: string;
  start_time: string;
  end_time: string;
  duration_minutes: number;
  days: string[];
  clock_interpretation_provisional?: boolean;
}

export interface ExcelImportCalendarBreakWindow extends ExcelImportCalendarWindow {
  label: string;
}

export interface ExcelImportCalendarOtherWindow extends ExcelImportCalendarWindow {
  label: string;
  interval_type: string;
}

export interface ExcelImportCalendarEvidenceProfile {
  sections: string[];
  working_days: string[];
  period_windows: ExcelImportCalendarWindow[];
  break_windows: ExcelImportCalendarBreakWindow[];
  other_windows?: ExcelImportCalendarOtherWindow[];
}

export interface ExcelImportCalendarDiagnostic {
  code: string;
  severity: string;
  message: string;
  coordinates?: number[];
  overlap_minutes?: number;
  days?: string[];
  sections?: string[];
}

export interface ExcelImportResult {
  filename: string;
  source_fingerprint?: string;
  total_sections: number;
  total_slots: number;
  total_faculty: number;
  total_rooms: number;
  total_subjects: number;
  faculty_mappings: number;
  import_fidelity: ExcelImportFidelity;
  calendar_configuration?: ExcelImportCalendarConfiguration;
  hard_violations: number;
  room_clashes: number;
  physical_room_clashes: number;
  joint_section_slots: number;
  faculty_clashes: number;
  status: 'VALID' | 'NEEDS_FIX';
  clash_details: ClashDetail[];
  constraint_matrix?: ImportConstraintMatrix;
  sections_report: Record<string, unknown>[];
  faculty_report: Record<string, unknown>[];
  rooms_report: Record<string, unknown>[];
  subjects_report: Record<string, unknown>[];
}

export interface SourceImportDatasetReconciliation {
  source: number;
  parsed: number;
  persisted: number;
  readback: number;
  missing: number;
  extra: number;
  field_diff_count: number;
}

export interface SourceImportBatchResult {
  batch_id: number;
  status: 'RECONCILED' | 'IMPORTED' | 'FAILED' | string;
  institution_id: number;
  academic_year_id: number;
  source_fingerprint: string;
  idempotent: boolean;
  counts: Record<string, SourceImportDatasetReconciliation>;
  draft: {
    version_id: number;
    entry_count: number;
    is_current: false;
    published: false;
  };
}

export interface ApprovalMappingsPreviewResult {
  filename: string;
  source_fingerprint: string;
  source_counts: Record<string, number>;
  total_source_records: number;
  write_performed: false;
  proposal_summary: {
    proposal_state: 'PENDING_APPROVAL' | string;
    operational_configuration_applied: false;
    room_proposals: number;
    additional_room_proposals: number;
    room_proposals_unresolved: number;
    approved_room_values: number;
    approved_room_type_values: number;
    approved_floor_values: number;
    approved_physical_room_ids: number;
    approved_faculty_values: number;
    approved_identity_values: number;
    approved_joint_event_values: number;
    pending_demand_and_joint_event_rows: number;
    known_room_collision: {
      occurrence: string;
      proposed_room: string | null;
      options_without_known_overlap: string | null;
      overlap_evidence: string | null;
    } | null;
  };
}

export interface ApprovalMappingsCommitResult {
  batch_id: number;
  status: 'RECONCILED' | 'IMPORTED' | 'FAILED' | string;
  institution_id: number;
  academic_year_id: number;
  source_fingerprint: string;
  source_kind: 'CSE4_SOURCE_BASED_APPROVAL_MAPPINGS' | string;
  proposal_state: 'PENDING_APPROVAL' | string;
  operational_configuration_applied: false;
  idempotent: boolean;
  counts: Record<string, SourceImportDatasetReconciliation>;
  draft: Record<string, unknown>;
  proposal_summary?: ApprovalMappingsPreviewResult['proposal_summary'];
}

export interface GenericWorkbookEvidenceResult {
  batch_id: number;
  status: 'RECONCILED' | 'IMPORTED' | 'FAILED' | string;
  institution_id: number;
  source_fingerprint: string;
  source_filename: string;
  source_kind: 'GENERIC_WORKBOOK_PENDING_EVIDENCE' | string;
  proposal_state: 'PENDING_REVIEW' | string;
  operational_configuration_applied: false;
  readback_complete: boolean;
  field_diff_total: number;
  idempotent: boolean;
  proposed_column_mapping: Record<string, string>;
  counts: Record<string, SourceImportDatasetReconciliation>;
  total_source_rows: number;
  total_readback_rows: number;
  diagnostics: string[];
}

export interface ApprovalMappingsLatestBatchResult {
  batch_id: number;
  status: string;
  institution_id: number;
  academic_year_id: number;
  source_fingerprint: string;
  source_kind: 'CSE4_SOURCE_BASED_APPROVAL_MAPPINGS' | string;
  proposal_state: string;
  operational_configuration_applied: false;
  proposal_summary?: ApprovalMappingsPreviewResult['proposal_summary'];
}

export type ApprovalMappingReviewDecision = 'APPROVED' | 'REJECTED' | 'NEEDS_INFO' | 'PENDING';

export interface ApprovalMappingReviewRecord {
  id: number;
  batch_id: number;
  worksheet: string;
  source_row: number;
  record_key?: string | null;
  payload: Record<string, unknown>;
  decision?: ApprovalMappingReviewDecision | null;
  approved_values: Record<string, string | number | boolean | null>;
  reason?: string | null;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  history?: Array<{
    decision?: string;
    approved_values?: Record<string, string | number | boolean | null>;
    reason?: string;
    reviewed_by?: string;
    reviewed_at?: string;
  }>;
}

export interface ApprovalMappingReviewPage {
  batch_id: number;
  total: number;
  offset: number;
  limit: number;
  operational_configuration_applied: false;
  decision_summary: { pending: number; approved: number; rejected: number; needs_info: number };
  records: ApprovalMappingReviewRecord[];
}

export interface ValidationReport {
  version_id: number;
  version_label: string;
  hard_violations: number;
  soft_violations: number;
  status: 'VALID' | 'NEEDS_FIX';
  faculty_clashes?: number;
  physical_room_clashes?: number;
  joint_section_slots?: number;
  details: ClashDetail[];
}

export interface VersionInfo {
  label: string;
  date: string;
  violations: number;
  current: boolean;
  pending?: boolean;
}

export interface CourseAssignmentInput {
  section_name?: string;
  section_id?: string;
  subject_code: string;
  subject_name: string;
  subject_type: "L" | "P" | "T";
  faculty_name: string;
  co_faculty?: string[];
  weekly_hours: number;
  continuous_slots?: number;
}

export interface WorkingVersionSummary {
  version_id?: number | null;
  version_label?: string | null;
  total_sections: number;
  scheduled_sections: Array<{
    name: string;
    slots_count?: number;
    slots?: number;
    created_at_ist?: string;
    updated_at_ist?: string;
  }>;
  available_sections: string[];
  pending_sections: string[];
  total_entries: number;
  is_current?: boolean;
  notes?: string | null;
  created_at_ist?: string;
  updated_at_ist?: string;
  section_timestamps?: Record<string, string>;
}

export interface TimetableGenerationRequest {
  branch: string;
  year_level: string;
  sections: string[];
  section_ids: number[];
  use_hierarchical?: boolean;
  solver_timeout_seconds?: number | null;
  preferred_block?: string;
  max_daily_teaching_hours: number;
  max_classes_per_teacher_per_day?: number;
  enforce_ltp_bundling?: boolean;
  p1_lab_priority?: boolean;
  gpu_lab_routing?: boolean;
  assignments: CourseAssignmentInput[];
  // Incremental generation controls
  generation_mode?: "incremental" | "fresh";
  is_incremental?: boolean;
  target_version_id?: number | null;
  branch_new_version?: boolean;
  publish_if_complete?: boolean;
  /** Save a class-complete fresh draft while leaving room assignment pending. */
  defer_room_assignment?: boolean;
  /** Evaluate required class-period coverage only; physical room assignment is out of scope. */
  provisional_class_coverage?: boolean;
}

export interface WizardGenerationResponse {
  status: string;
  solver_status?: string | null;
  validation_status?: string | null;
  hard_conflict_free?: boolean;
  demand_complete?: boolean;
  publication_status?: string | null;
  room_assignment_status?: "ASSIGNED" | "PENDING" | "OUT_OF_SCOPE" | string | null;
  class_coverage_status?: "COMPLETE" | "INCOMPLETE" | string | null;
  academic_policy_status?: "APPROVED" | "UNVERIFIED" | string | null;
  staffing_status?: "ASSESSED" | "UNVERIFIED" | string | null;
  staffing_findings?: Array<Record<string, unknown>>;
  acceptance_profile?: string | null;
  persistence_status?: "NOT_ATTEMPTED" | "FAILED" | "COMMITTED" | string;
  persistence_error?: string | null;
  warnings?: string[];
  runtime_seconds: number;
  entries_count: number;
  hard_violations: number | null;
  soft_violations: number | null;
  message: string;
  version_id?: number;
  version_label?: string;
  candidate_entries_count?: number | null;
  persisted_entry_count?: number | null;
  warm_start_hints_count?: number | null;
  warm_start_hints_source?: string | null;
  laya_hints_count?: number;
  generation_mode?: string;
  locked_sections_count?: number;
  locked_sections?: string[];
  locked_sections_info?: Array<{
    name: string;
    slots?: number;
    slots_count?: number;
    created_at_ist?: string;
    status?: string;
  }>;
  newly_scheduled_sections?: string[];
  total_version_sections?: number;
  unscheduled_demand?: number | null;
  completion_rate?: number | null;
  is_complete?: boolean | null;
  created_at_ist?: string;
  version_created_at_ist?: string;
  version_updated_at_ist?: string;
  section_timestamps?: Record<string, string>;
  agent_audit?: {
    critiques_count: number;
    hard_vetoes: number;
    status: string;
    agents_passed?: number;
    consensus?: string;
    total_agents?: number;
    votes?: Array<{
      agent: string;
      vote: string;
      violations: number;
      rationale: string;
    }>;
  };
  excel_file_name?: string;
  executive_synthesis?: Record<string, unknown>;
  entries: Array<{
    section_id: string;
    subject_id: string;
    room_id?: string | null;
    time_slot_id: string;
    section?: string;
    subject?: string;
    room?: string | null;
    faculty?: string;
    day?: string;
    period?: number;
    created_at_ist?: string;
  }>;
}

export type SolveJobStatus =
  | "queued"
  | "running"
  | "candidate"
  | "validating"
  | "draft"
  | "published"
  | "failed"
  | "cancelled";

export interface SolveJobEvent {
  sequence: number;
  type: string;
  status: SolveJobStatus;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface SolveJobSnapshot {
  run_id: string;
  institution_id: number;
  request_kind: "wizard" | "solve_config";
  status: SolveJobStatus;
  input_sha256: string;
  policy_sha256: string;
  source_sha256: string;
  policy_snapshot_status: string;
  event_sequence: number;
  attempt_count: number;
  max_attempts: number;
  cancel_requested: boolean;
  solver_run_id: number | null;
  committed_version_id: number | null;
  outcome: unknown;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  dispatch_warning?: string | null;
}

export interface SolveJobDetail extends SolveJobSnapshot {
  events: SolveJobEvent[];
  next_sequence: number;
}

export function isSolveJobStatus(value: unknown): value is SolveJobStatus {
  return typeof value === "string" && [
    "queued", "running", "candidate", "validating", "draft", "published", "failed", "cancelled",
  ].includes(value);
}

export function isSolveJobSnapshot(value: unknown): value is SolveJobSnapshot {
  if (!value || typeof value !== "object") return false;
  const record = value as Record<string, unknown>;
  return typeof record.run_id === "string" && isSolveJobStatus(record.status)
    && typeof record.event_sequence === "number";
}

export type VersionPublicationStatus =
  | 'PUBLISHED_COMPLETE'
  | 'COMPLETE_READY'
  | 'CLASS_COMPLETE_ROOM_PENDING'
  | 'SCOPED_PARTIAL'
  | 'LEGACY_UNSNAPSHOTTED'
  | 'DRAFT'
  | 'EMPTY';

export interface CutoverCheckItem {
  id: string;
  name: string;
  status: 'PASS' | 'FAIL' | 'WARN';
  blocking: boolean;
  summary: string;
  details?: Record<string, unknown>;
}

export interface CampusMaster {
  id: number;
  code: string;
  name: string;
  timezone?: string | null;
  address?: string | null;
  is_default: boolean;
  is_active: boolean;
}

export interface BuildingMaster {
  id: number;
  campus_id: number;
  code: string;
  name: string;
  floors_count: number;
  is_active: boolean;
}

export interface ProgramMaster {
  id: number;
  dept_id?: number | null;
  code: string;
  name: string;
  degree_level: string;
  duration_years: number;
  is_active: boolean;
}

export interface AcademicRegulationMaster {
  id: number;
  program_id?: number | null;
  code: string;
  name: string;
  min_weekly_periods: number;
  max_weekly_periods: number;
  default_lab_block_size: number;
  max_lab_block_size?: number | null;
  is_active: boolean;
}

export interface CalendarShiftMaster {
  id: number;
  academic_year_id?: number | null;
  code: string;
  name: string;
  start_time: string;
  end_time: string;
  expected_working_days?: string[] | null;
  expected_periods_by_day?: Record<string, number[]> | null;
  is_default: boolean;
  is_active: boolean;
}

export interface PeriodConfigSlot {
  id: number;
  academic_year_id?: number | null;
  shift_id: string;
  day: string;
  period: number;
  slot_label?: string | null;
  start_time: string;
  end_time: string;
  duration_minutes: number;
  coordinate_span?: number;
  is_blocked: boolean;
  block_reason?: string | null;
  interval_type: string;
}

export interface ElectiveBasketMaster {
  id: number;
  academic_year_id: number;
  code: string;
  name: string;
  year_level: number;
  slots_per_week: number;
  subject_ids: number[];
  is_active: boolean;
}

export interface SectionBatchMaster {
  id: number;
  section_id: number;
  batch_name: string;
  student_count: number;
}

export interface CutoverReadinessReport {
  overall_verdict: 'GO' | 'NO-GO';
  passed_count: number;
  failed_count: number;
  warning_count: number;
  total_checks: number;
  checks: CutoverCheckItem[];
  generated_at: string;
}

export interface TimetableVersionInfo {
  id: number;
  version_label: string;
  effective_date?: string;
  hard_violations_count?: number;
  notes?: string;
  source?: string;
  created_at?: string;
  created_at_ist?: string;
  updated_at_ist?: string;
  is_current?: boolean;
  is_active?: boolean;
  slots_count?: number;
  entries_count?: number;
  publication_status?: VersionPublicationStatus;
  sections_covered?: number;
  total_active_sections?: number;
  blank_rooms_count?: number;
  blank_faculty_count?: number;
  has_period_snapshot?: boolean;
  has_constraint_snapshot?: boolean;
  has_session_contract_snapshot?: boolean;
  snapshot_provenance?: string;
  is_room_pending?: boolean;
  can_publish?: boolean;
  publish_block_reasons?: string[];
}

export interface CohortGroupInfo {
  key: string;
  label: string;
  sections_count: number;
  sections: string[];
  section_ids: number[];
  branch_id: number;
  branch_code: string;
  branch_name: string;
  academic_year_id: number;
  academic_year: string;
  year_level: number;
  shift_code: string | null;
}

export interface WizardDefaultsResponse {
  faculty: Array<{ name: string }>;
  sections: Array<string | Section>;
  rooms: Room[];
  curricula: Record<string, CourseAssignmentInput[]>;
  section_curricula?: Record<string, CourseAssignmentInput[]>;
  section_core_counts?: Record<string, number>;
  section_curricula_by_id?: Record<string, CourseAssignmentInput[]>;
  section_core_counts_by_id?: Record<string, number>;
}

export interface ContainerTelemetry {
  name: string;
  role: string;
  status: string;
  cpu?: number | null;
  mem_mb?: number | null;
  uptime?: string | null;
}

export interface LiveRoomTelemetry {
  room_code: string;
  name: string;
  block: string;
  capacity: number;
  headcount: number;
  temp_c: number;
  co2_ppm: number;
  noise_db: number;
  status: string;
}

export interface GhostBookingAlert {
  room_code: string;
  scheduled_section: string;
  detected_headcount: number;
  capacity: number;
  status: string;
  recommendation: string;
}

export interface TelemetrySnapshot {
  timestamp: number;
  status: string;
  system: {
    cpu_percent: number;
    memory_rss_mb: number;
    memory_percent: number;
    threads_count: number;
    uptime_seconds: number;
    os_platform: string;
    containers: ContainerTelemetry[];
  };
  database: {
    status: string;
    pool_size: number;
    pool_active: number;
    pool_idle: number;
    pool_overflow: number;
    cache_hit_ratio: number;
    deadlocks_count: number;
    avg_query_time_ms: number;
    table_counts: {
      sections: number;
      faculty: number;
      rooms: number;
      entries: number;
    };
  };
  redis: {
    status: string;
    used_memory_mb: number;
    hit_ratio: number;
    connected_clients: number;
    p99_latency_ms: number;
    pubsub_channels: number;
  };
  iot_smartclass?: {
    monitored_rooms_count: number;
    active_occupied_rooms: number;
    ghost_bookings_detected: number;
    overcrowded_rooms: number;
    avg_room_co2_ppm: number;
    avg_room_temp_c: number;
    avg_room_humidity_pct: number;
    avg_noise_db: number;
    active_hvac_power_kw: number;
    ghost_alerts: GhostBookingAlert[];
    rooms_live: LiveRoomTelemetry[];
  };
  solver: {
    active_runs_count: number;
    engine: string;
    last_run_fitness: number;
    last_run_seconds: number;
    optimality_gap_percent: number;
    hard_violations: number;
    soft_violations: number;
    boolean_variables_count: number;
    interval_tasks_count: number;
    cdcl_conflict_clauses: number;
    mip_cuts_tightened: number;
    active_search_workers: number;
    status: string;
  };
  agent_society: {
    laya_system_1: {
      model_name: string;
      inference_latency_ms: number;
      confidence_score: number;
      fast_path_ratio_pct: number;
      status: string;
    };
    gemini_system_2: {
      model_name: string;
      time_to_first_token_ms: number;
      token_generation_speed_tps: number;
      tokens_burned_session: number;
      estimated_session_cost_usd: number;
    };
    multi_agent_society: {
      active_agents_count: number;
      ooda_loop_state: string;
      multisig_consensus_approved: number;
      multisig_consensus_vetoed: number;
      occ_locks_acquired: number;
      deadlock_events_avoided: number;
    };
    collaborative_fleet: {
      active_websocket_subscribers: number;
      drag_drop_validation_latency_ms: number;
      mutations_per_minute: number;
    };
  };
}

