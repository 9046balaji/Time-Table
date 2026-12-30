import axios from 'axios';
import { getApiBaseUrl } from '@/lib/api';
import { AUTH_STATE_EVENT, fetchCurrentUser, getAuthToken, setAuthToken } from '@/lib/auth';

export const INSTITUTION_CHANGE_EVENT = 'vfstr-institution-change';
export const ACTIVE_INSTITUTION_STORAGE_KEY = 'tt_active_institution';

export type TimeGridPresetKey =
  | 'INDIAN_AICTE_6X8'
  | 'INTERNATIONAL_5X7_MWF'
  | 'MIDDLE_EAST_SUN_THU'
  | 'DUAL_SHIFT_MORNING_EVENING'
  | 'CUSTOM';

export type IntervalType =
  | 'TEACHING_PERIOD'
  | 'TRANSITION'
  | 'INSTITUTIONAL_BREAK'
  | 'MEAL_INTERVAL'
  | 'PRAYER_INTERVAL'
  | 'ASSEMBLY_INTERVAL';

export type BreakWindowIntervalType = Exclude<IntervalType, 'TEACHING_PERIOD'>;

export interface BreakWindowPayload {
  label: string;
  interval_type: BreakWindowIntervalType;
  after_period: number;
  duration_minutes: number;
  days?: string[];
}

export interface InstitutionSummary {
  id: number;
  name: string;
  short_name: string;
  domain?: string | null;
  country?: string | null;
  timezone?: string | null;
  academic_year_start_month?: number;
  working_days: string[];
  daily_periods: number;
  period_duration_minutes: number;
  morning_start: string | null;
  logo_url?: string | null;
  is_active: boolean;
}

export interface InstitutionCalendarAudit {
  institution_id: number;
  expected_working_days?: string[];
  calendars: Array<{
    academic_year_id: number | null;
    shift_id: string;
    status: string;
    coverage_status?: string;
    period_coverage_status?: string;
    expectation_manifest_status?: string;
    expected_days_source?: string;
    expected_days?: string[] | null;
    expected_periods_by_day?: Record<string, number[]> | null;
    covered_days?: string[];
    missing_days?: string[];
    period_gaps?: Array<{ day: string; missing_periods: number[]; extra_periods: number[] }>;
    invalid_rows?: Array<Record<string, unknown>>;
    invalid_row_count?: number;
    overlap_count?: number;
    teaching_periods_count?: number;
    blocked_intervals_count?: number;
    overlapping_clocks?: Array<{ day: string; first: string; second: string }>;
    intervals?: Array<{
      day: string;
      period: number;
      slot_label: string | null;
      start_time: string;
      end_time: string;
      duration_minutes: number;
      is_blocked: boolean;
    }>;
    intervals_truncated?: boolean;
    [key: string]: unknown;
  }>;
  section_shift_audit?: {
    active_sections_count: number;
    explicitly_profiled_count: number;
    defaulting_to_regular_count: number;
    unprofiled_sections: Array<{ section_id: number; section_name: string; academic_year_id: number | null }>;
    calendar_bindings_truncated?: boolean;
    calendar_bindings?: Array<{
      section_id: number;
      section_name: string;
      academic_year_id: number | null;
      profile_status?: string;
      shift_status?: string;
      calendar_scope?: string;
      calendar_status?: string;
      calendar_availability?: string;
    }>;
  };
  historical_snapshot_audit?: {
    total_versions: number;
    versions_with_period_snapshot?: number;
    versions_missing_period_snapshot_count?: number;
    versions_missing_period_snapshot?: Array<{ version_id: number; version_label: string; source?: string | null }>;
    current_versions?: Record<string, number>;
    archived_versions?: Record<string, number>;
  };
}

export interface InstitutionPresetCatalogItem {
  key: TimeGridPresetKey;
  label: string;
  working_days: string[];
  daily_periods: number;
  period_duration_minutes: number;
  morning_start: string | null;
  shift_codes: string[];
  breaks: BreakWindowPayload[];
}

export interface InstitutionPeriodConfigSlot {
  id: number;
  academic_year_id?: number | null;
  shift_id: string;
  day: string;
  period: number;
  slot_label: string;
  start_time: string;
  end_time: string;
  duration_minutes: number;
  coordinate_span: number;
  is_blocked: boolean;
  block_reason?: string | null;
  interval_type: IntervalType;
}

export interface InstitutionAcademicPeriod {
  id: number;
  year: number;
  semester: number;
  label?: string | null;
  is_current: boolean;
  start_date?: string | null;
  end_date?: string | null;
}

export interface InstitutionConstraintItem {
  id: number;
  institution_id: number;
  constraint_code: string;
  constraint_name: string;
  category: string;
  enforcement: string;
  weight: number;
  is_enabled: boolean;
  params_json: Record<string, any>;
  description?: string | null;
}

export interface InstitutionVersionItem {
  id: number;
  version_label: string;
  source: string;
  is_current: boolean;
  created_at?: string | null;
}

export interface InstitutionCreatePayload {
  name: string;
  short_name: string;
  domain?: string | null;
  country?: string;
  timezone?: string;
  academic_year_start_month?: number;
  preset_key: TimeGridPresetKey;
  working_days: string[];
  daily_periods: number;
  period_duration_minutes: number;
  morning_start?: string | null;
  evening_start?: string | null;
  breaks?: BreakWindowPayload[];
  per_day_period_caps?: Record<string, number>;
  /** Leave calendar and legacy time-slot rows empty until year/shift setup. */
  defer_timegrid?: boolean;
  seed_default_constraints?: boolean;
  admin_email?: string;
  admin_password?: string;
  admin_role?: string;
}

export interface InstitutionUpdatePayload {
  name?: string;
  domain?: string | null;
  country?: string;
  timezone?: string;
  academic_year_start_month?: number;
  logo_url?: string | null;
}

export interface InstitutionBootstrapPayload {
  department_code: string;
  department_name: string;
  branch_code: string;
  branch_name: string;
  academic_year: number;
  semester: number;
  academic_label: string;
  campus_code: string;
  campus_name: string;
  building_code: string;
  building_name: string;
  rooms?: Array<{
    code: string;
    room_type: string;
    capacity: number;
    block: string;
    gpu_capable: boolean;
    equipment_tags?: string[];
    allowed_shift_codes?: string[] | null;
    is_ada_accessible: boolean;
  }>;
  faculty?: Array<{
    employee_id: string;
    name: string;
    designation: string;
    max_hours_per_week: number;
    max_daily_classes: number;
    is_lab_only?: boolean;
  }>;
  subjects?: Array<{
    code: string;
    full_name: string;
    lecture_hours: number;
    tutorial_hours: number;
    lab_hours: number;
    is_lab: boolean;
    gpu_required: boolean;
    slot_type: string;
    delivery_modality: string;
    required_equipment_tags?: string[];
    lab_batch_required: boolean;
    requires_consecutive?: number;
  }>;
  sections?: Array<{
    year_level: number;
    label: string;
    name: string;
    strength: number;
    shift_code: string;
    batches?: Array<{ batch_name: string; student_count: number }>;
  }>;
  elective_baskets?: Array<{
    code: string;
    name: string;
    year_level: number;
    slots_per_week: number;
    subject_codes?: string[];
  }>;
  assignments?: Array<{
    section_name: string;
    subject_code: string;
    lecture_slots: number;
    tutorial_slots: number;
    lab_slots: number;
    lecture_faculty_emp_id?: string | null;
    tutorial_faculty_emp_id?: string | null;
    lab_faculty_emp_id?: string | null;
    lab_consecutive_override?: number | null;
  }>;
}

export interface BootstrapPlanOperation {
  entity: string;
  action: 'create' | 'update' | 'unchanged' | 'retained' | 'rejected';
  key: string;
  row_id?: number | null;
  fields?: Record<string, Record<string, unknown>>;
  code?: string | null;
  message?: string | null;
}

export interface BootstrapPreviewResponse {
  status: 'PREVIEW';
  institution_id: number;
  academic_year: number;
  semester: number;
  source_revision: number;
  payload_digest: string;
  preview_token: string;
  expires_in_seconds: number;
  operations: BootstrapPlanOperation[];
  summary: Record<'create' | 'update' | 'unchanged' | 'retained' | 'rejected', number>;
}

export interface BootstrapApplyResponse {
  status: string;
  saved?: boolean;
  institution_id: number;
  academic_year_id: number;
  counts: Record<string, number>;
  reconciliation: Record<string, unknown>;
  preview_revision?: number;
  readback?: {
    verified: boolean;
    message?: string | null;
    persisted: Array<{ entity: string; key: string; row_id: number; values?: Record<string, unknown> }>;
    unresolved: BootstrapPlanOperation[];
  };
}

export interface ReadinessDimension {
  key: string;
  label: string;
  score: number;
  max_score: number;
  status: string;
  detail: string;
}

export interface MasterDataIssueItem {
  code: string;
  message: string;
  entity: string;
  severity: string;
  target?: string | null;
}

export interface ShiftReadinessSummary {
  shift_code: string;
  gate_status: string;
  readiness_score: number;
  usable_weekly_slots: number;
  blockers: string[];
  warnings: string[];
}

export interface InstitutionReadinessReport {
  institution_id: number;
  institution_name: string;
  short_name: string;
  academic_year_id?: number | null;
  shift_code?: string | null;
  aggregate_active_shifts?: boolean;
  shift_codes?: string[];
  readiness_by_shift?: ShiftReadinessSummary[];
  readiness_score: number;
  max_score: number;
  gate_status: 'READY' | 'NEEDS_CONFIGURATION' | 'BLOCKED_UNSAT' | string;
  operating_days: string[];
  daily_periods: number;
  usable_weekly_slots: number;
  counts: Record<string, number>;
  dimensions: ReadinessDimension[];
  preflight_diagnostics: Record<string, any>;
  graph_audit: Record<string, any>;
  blockers: string[];
  warnings?: string[];
  master_data_issues_count?: number;
  master_data_issues?: MasterDataIssueItem[];
}

export interface AcademicRegulationPayload {
  program_id?: number | null;
  code: string;
  name: string;
  min_weekly_periods: number;
  max_weekly_periods: number;
  default_lab_block_size: number;
  max_lab_block_size?: number | null;
  is_active: boolean;
}

export interface AcademicRegulationItem extends AcademicRegulationPayload {
  id: number;
  updated_at?: string | null;
}

export interface ScheduleCertificateResponse {
  institution_id: number;
  institution_name: string;
  short_name: string;
  version_id: number;
  academic_year_id?: number | null;
  shift_codes?: string[];
  version_label: string;
  publication_status: string;
  entries_count: number;
  operating_days: string[];
  max_period: number;
  hard_violations: number;
  soft_violations: number;
  is_verified_conflict_free: boolean;
  conflict_breakdown: Record<string, number>;
  certificate_sha256: string;
  verified_at: string;
}

export function getActiveInstitutionMeta(): InstitutionSummary | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.localStorage.getItem(ACTIVE_INSTITUTION_STORAGE_KEY);
    return raw ? (JSON.parse(raw) as InstitutionSummary) : null;
  } catch {
    return null;
  }
}

export function setActiveInstitutionMeta(inst: InstitutionSummary | null): void {
  if (typeof window === 'undefined') return;
  try {
    if (inst) {
      window.localStorage.setItem(ACTIVE_INSTITUTION_STORAGE_KEY, JSON.stringify(inst));
    } else {
      window.localStorage.removeItem(ACTIVE_INSTITUTION_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota errors cleanly.
  }
  window.dispatchEvent(new CustomEvent(INSTITUTION_CHANGE_EVENT, { detail: inst }));
}

const instHttp = axios.create({
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' },
});

instHttp.interceptors.request.use((config) => {
  config.baseURL = getApiBaseUrl();
  if (typeof window !== 'undefined') {
    const token = getAuthToken();
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }
  return config;
});

const INST_LIST_TTL_MS = 15_000;
let instListToken: string | null = null;
let instListAt = 0;
let instListCached: { data: InstitutionSummary[] } | null = null;
let instListInflightToken: string | null = null;
let instListInflight: Promise<{ data: InstitutionSummary[] }> | null = null;

function invalidateInstitutionsListCache(): void {
  instListToken = null;
  instListAt = 0;
  instListCached = null;
  instListInflightToken = null;
  instListInflight = null;
}

if (typeof window !== 'undefined') {
  window.addEventListener(AUTH_STATE_EVENT, () => {
    invalidateInstitutionsListCache();
  });
}

export const institutionsApi = {
  currentSession: async () => {
    const res = await fetchCurrentUser(getApiBaseUrl());
    if (!res.ok || !res.data) {
      const err = new Error('Not authenticated') as Error & { response?: { status: number } };
      err.response = { status: res.status };
      throw err;
    }
    return { data: res.data as unknown as { institution_id: number } };
  },
  getPresets: () => instHttp.get<InstitutionPresetCatalogItem[]>('/api/v1/institutions/presets'),
  list: () => {
    const token = getAuthToken();
    if (!token) return instHttp.get<InstitutionSummary[]>('/api/v1/institutions');
    const now = Date.now();
    if (instListCached && instListToken === token && now - instListAt < INST_LIST_TTL_MS) {
      return Promise.resolve(instListCached);
    }
    if (instListInflight && instListInflightToken === token) {
      return instListInflight;
    }
    const reqToken = token;
    const promise = instHttp.get<InstitutionSummary[]>('/api/v1/institutions')
      .then((res) => {
        if (getAuthToken() === reqToken && Array.isArray(res.data)) {
          instListToken = reqToken;
          instListAt = Date.now();
          instListCached = res;
        }
        return res;
      })
      .finally(() => {
        if (instListInflight === promise) {
          instListInflight = null;
          instListInflightToken = null;
        }
      });
    instListInflightToken = reqToken;
    instListInflight = promise;
    return promise;
  },
  get: (institutionId: number) => instHttp.get<InstitutionSummary>(`/api/v1/institutions/${institutionId}`),
  listAcademicYears: (institutionId: number) =>
    instHttp.get<InstitutionAcademicPeriod[]>(`/api/v1/institutions/${institutionId}/academic-years`),
  create: async (payload: InstitutionCreatePayload) => {
    const res = await instHttp.post<{ institution: InstitutionSummary; timegrid: Record<string, any>; constraints_seeded: number; admin_user?: Record<string, any> | null }>(
      '/api/v1/institutions',
      payload,
    );
    invalidateInstitutionsListCache();
    return res;
  },
  update: async (institutionId: number, payload: InstitutionUpdatePayload) => {
    const res = await instHttp.put<InstitutionSummary>(`/api/v1/institutions/${institutionId}`, payload);
    invalidateInstitutionsListCache();
    return res;
  },
  switchSession: async (institutionId: number) => {
    const previous = getAuthToken();
    const res = await instHttp.post<{
      access_token: string;
      token_type: string;
      role: string;
      username: string;
      institution_id: number;
      institution: InstitutionSummary;
    }>(`/api/v1/institutions/${institutionId}/switch-session`);
    if (!previous || previous !== getAuthToken() || !res.data?.access_token ||
        res.data.institution_id !== institutionId || res.data.institution?.id !== institutionId) {
      throw new Error('Session changed or the server returned a different institution. Reload before switching.');
    }
    invalidateInstitutionsListCache();
    setAuthToken(res.data.access_token);
    setActiveInstitutionMeta(res.data.institution);
    return res;
  },
  createAdminUser: (institutionId: number, payload: { email: string; password: string; role?: string }) =>
    instHttp.post<{ id: number; institution_id: number; email: string; role: string; is_active: boolean }>(
      `/api/v1/institutions/${institutionId}/admin-user`,
      payload,
    ),
  listTimeGrid: (institutionId: number, shiftCode?: string, academicYearId?: number) =>
    instHttp.get<InstitutionPeriodConfigSlot[]>(`/api/v1/institutions/${institutionId}/timegrid`, {
      params: { ...(shiftCode ? { shift_code: shiftCode } : {}), ...(academicYearId ? { academic_year_id: academicYearId } : {}) },
    }),
  previewBootstrap: (institutionId: number, payload: InstitutionBootstrapPayload) =>
    instHttp.post<BootstrapPreviewResponse>(
      `/api/v1/institutions/${institutionId}/bootstrap/preview`,
      payload,
    ),
  bootstrap: (institutionId: number, payload: InstitutionBootstrapPayload, previewToken: string) =>
    instHttp.post<BootstrapApplyResponse>(
      `/api/v1/institutions/${institutionId}/bootstrap`,
      { payload, preview_token: previewToken },
    ),
  getReadiness: (
    institutionId: number,
    academicYearId?: number,
    shiftCode?: string,
    aggregateActiveShifts = false,
    institutionWideCalendar = false,
  ) =>
    instHttp.get<InstitutionReadinessReport>(`/api/v1/institutions/${institutionId}/readiness`, {
      params: {
        ...(academicYearId ? { academic_year_id: academicYearId } : {}),
        ...(shiftCode ? { shift_code: shiftCode } : {}),
        ...(aggregateActiveShifts ? { aggregate_active_shifts: true } : {}),
        ...(institutionWideCalendar ? { institution_wide_calendar: true } : {}),
      },
    }),
  getCalendarAudit: (institutionId: number) =>
    instHttp.get<InstitutionCalendarAudit>(`/api/v1/institutions/${institutionId}/calendar-audit`),
  listConstraints: (institutionId: number) =>
    instHttp.get<InstitutionConstraintItem[]>(`/api/v1/institutions/${institutionId}/constraints`),
  updateConstraint: (
    institutionId: number,
    constraintCode: string,
    payload: { enforcement?: string; weight?: number; is_enabled?: boolean; params_json?: Record<string, any> },
  ) => instHttp.put<InstitutionConstraintItem>(`/api/v1/institutions/${institutionId}/constraints/${constraintCode}`, payload),
  listVersions: (institutionId: number) =>
    instHttp.get<InstitutionVersionItem[]>(`/api/v1/institutions/${institutionId}/versions`),
  getCertificate: (institutionId: number, versionId: number, academicYearId?: number, shiftCode?: string) =>
    instHttp.get<ScheduleCertificateResponse>(
      `/api/v1/institutions/${institutionId}/versions/${versionId}/certificate`,
      { params: { ...(academicYearId ? { academic_year_id: academicYearId } : {}), ...(shiftCode ? { shift_code: shiftCode } : {}) } },
    ),
  rollbackConfig: (institutionId: number, versionId: number) =>
    instHttp.post<{
      institution_id: number;
      version_id: number;
      restored_active_rule_count: number;
      constraints_updated: number;
      status: string;
    }>(`/api/v1/institutions/${institutionId}/config/rollback/${versionId}`),
  getConstraintImpact: (code: string) =>
    instHttp.get<{
      code: string;
      enforcement_mode: string;
      is_active: boolean;
      affected_sections: number;
      affected_faculty: number;
      affected_rooms: number;
    }>(`/api/v1/constraints/${encodeURIComponent(code)}/impact`),
  getSectionEffectiveConfig: (institutionId: number, sectionId: number) =>
    instHttp.get<{
      institution_id: number;
      section_id: number;
      section_name: string;
      shift_code?: string | null;
      practical_policy: {
        configured: boolean;
        default_block_size: number | null;
        max_block_size: number | null;
        technical_ceiling: number;
        source: string;
      };
    }>(`/api/v1/institutions/${institutionId}/effective-config/section/${sectionId}`),
  getRuleCatalog: () =>
    instHttp.get<{
      hard_constraints: Array<{ code: string; level: string; can_disable: boolean; meaning: string; historical_alias_note?: string | null }>;
      soft_constraints: Array<{ code: string; level: string; can_disable: boolean; meaning: string; historical_alias_note?: string | null }>;
      policy_topics: Array<{ topic: string; generalized_mechanism: string }>;
    }>('/api/v1/constraints/catalog'),
  getOnboardingDraft: (institutionId: number) =>
    instHttp.get<{ institution_id: number; draft: Record<string, unknown> }>(`/api/v1/institutions/${institutionId}/onboarding-draft`),
  saveOnboardingDraft: (institutionId: number, draft: Record<string, unknown>) =>
    instHttp.put<{ institution_id: number; saved: boolean; draft: Record<string, unknown> }>(`/api/v1/institutions/${institutionId}/onboarding-draft`, draft),
  exportConfigPackage: (institutionId: number) =>
    instHttp.get<Record<string, unknown>>(`/api/v1/institutions/${institutionId}/config-package`),
  dryRunConfigPackage: (institutionId: number, pkg: Record<string, unknown>) =>
    instHttp.post<{
      institution_id: number;
      schema_version: string;
      dry_run: boolean;
      quotas_ignored_for_security: boolean;
      would_create: Record<string, number>;
      would_skip: Record<string, number>;
    }>(`/api/v1/institutions/${institutionId}/config-package/dry-run`, pkg),
  importConfigPackage: (institutionId: number, pkg: Record<string, unknown>) =>
    instHttp.post<{
      institution_id: number;
      schema_version: string;
      dry_run: boolean;
      quotas_ignored_for_security: boolean;
      created: Record<string, number>;
      skipped: Record<string, number>;
    }>(`/api/v1/institutions/${institutionId}/config-package/import`, pkg),
  getEffectiveConfig: (institutionId: number) =>
    instHttp.get<{
      institution_id: number;
      calendar: { working_days: string[]; daily_periods: number; timezone: string; max_continuous_non_blocked_runs: Record<string, number> };
      solver_capabilities: { dynamic_calendar_supported: boolean; legacy_six_day_eight_period_compatible: boolean; technical_max_practical_block_size: number };
      entity_counts: Record<string, number>;
      onboarding_completeness: { checks: Record<string, { mandatory: boolean; ok: boolean; conflicting_scopes?: string[]; available_count?: number; blocked_count?: number; active_count?: number }>; missing_mandatory: string[]; onboarding_draft_present?: boolean; ready_for_generation: boolean };
      activity_definitions?: Array<Record<string, unknown>>;
    }>(`/api/v1/institutions/${institutionId}/effective-config`),
  getCustomActivityDefinitions: (institutionId: number) =>
    instHttp.get<{ institution_id: number; activities: Array<Record<string, unknown>> }>(`/api/v1/institutions/${institutionId}/activity-definitions`),
  saveCustomActivityDefinitions: (institutionId: number, activities: Array<Record<string, unknown>>) =>
    instHttp.put<{ institution_id: number; count: number; activities: Array<Record<string, unknown>> }>(`/api/v1/institutions/${institutionId}/activity-definitions`, activities),
  listRegulations: () =>
    instHttp.get<AcademicRegulationItem[]>('/api/v1/configure/regulations'),
  createRegulation: (payload: AcademicRegulationPayload) =>
    instHttp.post<AcademicRegulationItem>('/api/v1/configure/regulations', payload),
  updateRegulation: (regulationId: number, payload: AcademicRegulationPayload) =>
    instHttp.put<AcademicRegulationItem>(`/api/v1/configure/regulations/${regulationId}`, payload),
  deleteRegulation: (regulationId: number) =>
    instHttp.delete<void>(`/api/v1/configure/regulations/${regulationId}`),
};
