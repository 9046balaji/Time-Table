import axios from 'axios';

declare module 'axios' {
  export interface AxiosRequestConfig {
    metadata?: {
      authSession?: number;
    };
  }
}
import type {
  AnalyticsAuditHistory,
  AnalyticsAuditRun,
  AnalyticsDashboardPayload,
  AnalyticsVersionComparison,
} from '@/lib/analyticsTypes';
import { AUTH_STATE_EVENT, clearAuthToken, getAuthToken } from './auth';
import {
  Section,
  Faculty,
  FacultyCreateRequest,
  Room,
  RoomCreateRequest,
  Subject,
  SectionSubjectAssignment,
  SectionSubjectMapRequest,
  SectionSubjectCloneResult,
  DepartmentMaster,
  BranchMaster,
  AcademicYearMaster,
  CombinedCohortMaster,
  InstitutionalSlotLockMaster,
  ConfiguredTimeSlot,
  CampusMaster,
  BuildingMaster,
  ProgramMaster,
  AcademicRegulationMaster,
  CalendarShiftMaster,
  PeriodConfigSlot,
  ElectiveBasketMaster,
  SectionBatchMaster,
  CSVImportPreview,
  CSVImportResult,
  MasterImportEntity,
  MasterHistoryEntry,
  MasterReadiness,
  MasterImpact,
  BulkMasterStateChange,
  BulkMasterStateResult,
  ValidationReport,
  ExcelImportResult,
  SourceImportBatchResult,
  ApprovalMappingsPreviewResult,
  ApprovalMappingsCommitResult,
  ApprovalMappingsLatestBatchResult,
  ApprovalMappingReviewDecision,
  ApprovalMappingReviewPage,
  GenericWorkbookEvidenceResult,
  TimetableGenerationRequest,
  WizardGenerationResponse,
  DragDropSwapRequest,
  ValidationMoveResult,
  TimetableVersionInfo,
  CutoverReadinessReport,
  CohortGroupInfo,
  WizardDefaultsResponse,
  WorkingVersionSummary,
  SolveJobDetail,
  SolveJobSnapshot,
  SystemSettingsHistoryResponse,
  SystemSettingsRollbackResponse,
} from './types';
import { getActiveVersion } from './persistence';

function resolveVid(vid?: number | string): string | undefined {
  if (vid !== undefined && vid !== null && String(vid).trim() !== '') {
    return String(vid);
  }
  const active = getActiveVersion();
  return active && active.trim() !== '' ? active : undefined;
}


export function getApiBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_API_URL && process.env.NEXT_PUBLIC_API_URL.startsWith('http')) {
    return process.env.NEXT_PUBLIC_API_URL.replace(/\/$/, '');
  }
  if (typeof window !== 'undefined') {
    if (window.location.port === '3000' && !process.env.NEXT_PUBLIC_API_URL) {
      return 'http://127.0.0.1:8000';
    }
    return window.location.origin;
  }
  return process.env.INTERNAL_BACKEND_URL || 'http://backend:8000';
}

export function getWsBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_WS_URL && process.env.NEXT_PUBLIC_WS_URL.startsWith('ws')) {
    return process.env.NEXT_PUBLIC_WS_URL.replace(/\/$/, '');
  }
  if (typeof window !== 'undefined') {
    if (window.location.port === '3000' && !process.env.NEXT_PUBLIC_WS_URL) {
      return 'ws://127.0.0.1:8000';
    }
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${protocol}//${window.location.host}`;
  }
  return process.env.INTERNAL_WS_URL || 'ws://backend:8000';
}

const api = axios.create({
  timeout: 900000, // 15-minute timeout for heavy multi-section constraint optimization
  headers: {
    'Content-Type': 'application/json',
  },
});

// Dynamic Base URL Interceptor
api.interceptors.request.use((config) => {
  if (!config.baseURL || config.baseURL === 'http://localhost:8000') {
    config.baseURL = getApiBaseUrl();
  }
  if (typeof window !== 'undefined') {
    const token = getAuthToken();
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }
  config.metadata = {
    ...config.metadata,
    authSession: authSessionGeneration,
  };
  return config;
});

api.interceptors.response.use(
  (response) => {
    const requestAuthSession = response.config?.metadata?.authSession;
    if (requestAuthSession !== undefined && requestAuthSession !== authSessionGeneration) {
      return Promise.reject(new StaleAuthSessionResponseError());
    }
    return response;
  },
  (error: unknown) => {
    const requestAuthSession = (error as { config?: { metadata?: { authSession?: number } } } | null | undefined)
      ?.config?.metadata?.authSession;
    if (requestAuthSession !== undefined && requestAuthSession !== authSessionGeneration) {
      return Promise.reject(new StaleAuthSessionResponseError());
    }
    if (axios.isAxiosError(error) && error.response?.status === 401 && getAuthToken()) {
      clearAuthToken();
    }
    return Promise.reject(error);
  },
);



// In-memory Request Cache & Promise Deduplication Layer (30s TTL)
interface CacheEntry<T> {
  data: T;
  timestamp: number;
}

const cacheStore = new Map<string, CacheEntry<unknown>>();
const pendingRequests = new Map<string, Promise<unknown>>();
const DEFAULT_TTL_MS = 30000;
let cacheGeneration = 0;
let authSessionGeneration = 0;

function invalidateApiCache(prefix?: string): void {
  cacheGeneration += 1;
  if (!prefix) {
    cacheStore.clear();
    pendingRequests.clear();
    return;
  }
  for (const key of cacheStore.keys()) {
    if (key.startsWith(prefix)) {
      cacheStore.delete(key);
    }
  }
  for (const key of pendingRequests.keys()) {
    if (key.startsWith(prefix)) pendingRequests.delete(key);
  }
}

// Cached GETs are tenant and role dependent because the auth token determines
// the active institution session. Never reuse a prior session's response after
// tenant switching, sign-in, or sign-out.
if (typeof window !== 'undefined') {
  window.addEventListener(AUTH_STATE_EVENT, () => {
    authSessionGeneration += 1;
    invalidateApiCache();
  });
}

class StaleAuthSessionResponseError extends Error {
  constructor() {
    super('The authenticated institution changed while this request was loading. Refresh the data for the active institution.');
    this.name = 'StaleAuthSessionResponseError';
  }
}

async function cachedGet<T>(
  url: string,
  paramsOrTtl?: Record<string, any> | number,
  ttlMs?: number
): Promise<{ data: T }> {
  let params: Record<string, any> | undefined;
  let effectiveTtl = DEFAULT_TTL_MS;

  if (typeof paramsOrTtl === 'number') {
    effectiveTtl = paramsOrTtl;
  } else if (typeof paramsOrTtl === 'object' && paramsOrTtl !== null) {
    params = paramsOrTtl;
    if (typeof ttlMs === 'number') {
      effectiveTtl = ttlMs;
    }
  }

  let fullUrl = url;
  if (params && Object.keys(params).length > 0) {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null && v !== '') {
        qs.append(k, String(v));
      }
    }
    const qsStr = qs.toString();
    if (qsStr) {
      fullUrl += (fullUrl.includes('?') ? '&' : '?') + qsStr;
    }
  }

  const now = Date.now();
  const cached = cacheStore.get(fullUrl);
  if (cached && now - cached.timestamp < effectiveTtl) {
    return { data: cached.data as T };
  }

  if (pendingRequests.has(fullUrl)) {
    return pendingRequests.get(fullUrl) as Promise<{ data: T }>;
  }

  const requestGeneration = cacheGeneration;
  const requestAuthSession = authSessionGeneration;
  let promise: Promise<{ data: T }>;
  promise = api.get<T>(fullUrl).then((res) => {
    if (requestAuthSession !== authSessionGeneration) {
      throw new StaleAuthSessionResponseError();
    }
    if (requestGeneration === cacheGeneration) {
      cacheStore.set(fullUrl, { data: res.data, timestamp: Date.now() });
    }
    if (pendingRequests.get(fullUrl) === promise) pendingRequests.delete(fullUrl);
    return { data: res.data };
  }).catch((err) => {
    if (pendingRequests.get(fullUrl) === promise) pendingRequests.delete(fullUrl);
    throw err;
  });

  pendingRequests.set(fullUrl, promise);
  return promise;
}

export const timetableApi = {
  getSections: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return cachedGet<{ total: number; count: number; items: Section[] }>('/api/v1/sections', vid ? { version_id: vid } : undefined);
  },
  getConfiguredSections: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return cachedGet<Section[]>('/api/v1/configure/sections', vid ? { version_id: vid } : undefined);
  },
  createSection: (data: Partial<Section>) => {
    invalidateApiCache('/api/v1/sections');
    return api.post<Section>('/api/v1/configure/sections', data);
  },
  updateSection: (id: number, data: Partial<Section>) => {
    invalidateApiCache('/api/v1/sections');
    return api.put<Section>(`/api/v1/configure/sections/${id}`, data);
  },
  deleteSection: (id: number) => {
    invalidateApiCache('/api/v1/sections');
    return api.delete(`/api/v1/configure/sections/${id}`);
  },
  getSectionTimetable: (sectionName: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return cachedGet<any>(`/api/v1/timetable${vid ? `/version/${vid}` : ''}`, { section_name: sectionName }, 15000);
  },
  getFaculty: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return cachedGet<Faculty[]>('/api/v1/configure/faculty', vid ? { version_id: vid } : undefined);
  },
  getRooms: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return cachedGet<Room[]>('/api/v1/configure/rooms', vid ? { version_id: vid } : undefined);
  },
  getSubjects: () => cachedGet<Subject[]>('/api/v1/configure/subjects'),
  getWizardDefaults: () => cachedGet<WizardDefaultsResponse>('/api/v1/configure/wizard-defaults'),
  
  createFaculty: (data: FacultyCreateRequest) => {
    invalidateApiCache('/api/v1/configure/faculty');
    return api.post<Faculty>('/api/v1/configure/faculty', data);
  },
  updateFaculty: (id: number, data: Partial<Faculty>) => {
    invalidateApiCache('/api/v1/configure/faculty');
    return api.put<Faculty>(`/api/v1/configure/faculty/${id}`, data);
  },
  deleteFaculty: (id: number) => {
    invalidateApiCache('/api/v1/configure/faculty');
    return api.delete(`/api/v1/configure/faculty/${id}`);
  },

  createRoom: (data: RoomCreateRequest) => {
    invalidateApiCache('/api/v1/configure/rooms');
    return api.post<Room>('/api/v1/configure/rooms', data);
  },
  updateRoom: (id: number, data: Partial<Room>) => {
    invalidateApiCache('/api/v1/configure/rooms');
    return api.put<Room>(`/api/v1/configure/rooms/${id}`, data);
  },
  deleteRoom: (id: number) => {
    invalidateApiCache('/api/v1/configure/rooms');
    return api.delete(`/api/v1/configure/rooms/${id}`);
  },

  createSubject: (data: Partial<Subject>) => {
    invalidateApiCache('/api/v1/configure/subjects');
    return api.post<Subject>('/api/v1/configure/subjects', data);
  },
  updateSubject: (id: number, data: Partial<Subject>) => {
    invalidateApiCache('/api/v1/configure/subjects');
    return api.put<Subject>(`/api/v1/configure/subjects/${id}`, data);
  },
  deleteSubject: (id: number) => {
    invalidateApiCache('/api/v1/configure/subjects');
    return api.delete(`/api/v1/configure/subjects/${id}`);
  },

  batchAssignSectionSubject: (data: SectionSubjectMapRequest) => {
    invalidateApiCache('/api/v1/configure');
    return api.post('/api/v1/configure/assignments', data);
  },
  cloneSectionSubjectAssignments: (sourceSectionId: number, targetSectionId: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<SectionSubjectCloneResult>('/api/v1/configure/assignments/clone', {
      source_section_id: sourceSectionId,
      target_section_id: targetSectionId,
    });
  },
  deleteSectionSubjectAssignment: (assignmentId: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/assignments/${assignmentId}`);
  },
  getSectionSubjectAssignments: (params?: { section_id?: number; subject_id?: number }) => {
    const query = new URLSearchParams();
    if (params?.section_id !== undefined) query.append('section_id', String(params.section_id));
    if (params?.subject_id !== undefined) query.append('subject_id', String(params.subject_id));
    const queryString = query.toString() ? `?${query.toString()}` : '';
    return cachedGet<SectionSubjectAssignment[]>(`/api/v1/configure/assignments${queryString}`);
  },

  getMasterRecordHistory: (entityType: string, entityId: number) => api.get<MasterHistoryEntry[]>('/api/v1/configure/history', { params: { entity_type: entityType, entity_id: entityId } }),
  getMasterReadiness: () => api.get<MasterReadiness>('/api/v1/configure/readiness'),
  getMasterImpact: (entityType: string, entityId: number) => api.get<MasterImpact>('/api/v1/configure/impact', { params: { entity_type: entityType, entity_id: entityId } }),
  bulkMasterState: (entityType: 'rooms' | 'sections' | 'combined_cohorts', changes: BulkMasterStateChange[], reason: string) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<BulkMasterStateResult>('/api/v1/configure/bulk-state', { entity_type: entityType, changes, reason });
  },
  getDepartments: () => cachedGet<DepartmentMaster[]>('/api/v1/configure/departments'),
  createDepartment: (data: Omit<DepartmentMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<DepartmentMaster>('/api/v1/configure/departments', data);
  },
  updateDepartment: (id: number, data: Partial<DepartmentMaster>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<DepartmentMaster>(`/api/v1/configure/departments/${id}`, data);
  },
  deleteDepartment: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/departments/${id}`);
  },
  getBranches: () => cachedGet<BranchMaster[]>('/api/v1/configure/branches'),
  createBranch: (data: Omit<BranchMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<BranchMaster>('/api/v1/configure/branches', data);
  },
  updateBranch: (id: number, data: Partial<BranchMaster>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<BranchMaster>(`/api/v1/configure/branches/${id}`, data);
  },
  deleteBranch: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/branches/${id}`);
  },
  getAcademicYears: () => cachedGet<AcademicYearMaster[]>('/api/v1/configure/academic-years'),
  createAcademicYear: (data: Omit<AcademicYearMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<AcademicYearMaster>('/api/v1/configure/academic-years', data);
  },
  updateAcademicYear: (id: number, data: Partial<AcademicYearMaster>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<AcademicYearMaster>(`/api/v1/configure/academic-years/${id}`, data);
  },
  deleteAcademicYear: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/academic-years/${id}`);
  },
  getCombinedCohorts: () => cachedGet<CombinedCohortMaster[]>('/api/v1/configure/combined-cohorts'),
  createCombinedCohort: (data: Omit<CombinedCohortMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<CombinedCohortMaster>('/api/v1/configure/combined-cohorts', data);
  },
  updateCombinedCohort: (id: number, data: Partial<CombinedCohortMaster>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<CombinedCohortMaster>(`/api/v1/configure/combined-cohorts/${id}`, data);
  },
  deleteCombinedCohort: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/combined-cohorts/${id}`);
  },
  getSlotLocks: () => cachedGet<InstitutionalSlotLockMaster[]>('/api/v1/configure/slot-locks'),
  createSlotLock: (data: Omit<InstitutionalSlotLockMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<InstitutionalSlotLockMaster>('/api/v1/configure/slot-locks', data);
  },
  updateSlotLock: (id: number, data: Partial<InstitutionalSlotLockMaster>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<InstitutionalSlotLockMaster>(`/api/v1/configure/slot-locks/${id}`, data);
  },
  deleteSlotLock: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/slot-locks/${id}`);
  },
  getConfiguredTimeSlots: (academicYearId?: number, shiftCode?: string) =>
    cachedGet<ConfiguredTimeSlot[]>('/api/v1/configure/time-slots', {
      ...(academicYearId ? { academic_year_id: academicYearId } : {}),
      ...(shiftCode ? { shift_code: shiftCode } : {}),
    }),
  createConfiguredTimeSlot: (data: Omit<ConfiguredTimeSlot, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<ConfiguredTimeSlot>('/api/v1/configure/time-slots', data);
  },
  updateConfiguredTimeSlot: (id: number, data: Partial<ConfiguredTimeSlot>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<ConfiguredTimeSlot>(`/api/v1/configure/time-slots/${id}`, data);
  },
  deleteConfiguredTimeSlot: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/time-slots/${id}`);
  },
  getCampuses: () => cachedGet<CampusMaster[]>('/api/v1/configure/campuses'),
  createCampus: (data: Omit<CampusMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<CampusMaster>('/api/v1/configure/campuses', data);
  },
  updateCampus: (id: number, data: Omit<CampusMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<CampusMaster>(`/api/v1/configure/campuses/${id}`, data);
  },
  deleteCampus: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/campuses/${id}`);
  },
  getBuildings: (campusId?: number) =>
    cachedGet<BuildingMaster[]>('/api/v1/configure/buildings', campusId ? { campus_id: campusId } : undefined),
  createBuilding: (data: Omit<BuildingMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<BuildingMaster>('/api/v1/configure/buildings', data);
  },
  updateBuilding: (id: number, data: Omit<BuildingMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<BuildingMaster>(`/api/v1/configure/buildings/${id}`, data);
  },
  deleteBuilding: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/buildings/${id}`);
  },
  getPrograms: () => cachedGet<ProgramMaster[]>('/api/v1/configure/programs'),
  createProgram: (data: Omit<ProgramMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<ProgramMaster>('/api/v1/configure/programs', data);
  },
  updateProgram: (id: number, data: Omit<ProgramMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<ProgramMaster>(`/api/v1/configure/programs/${id}`, data);
  },
  deleteProgram: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/programs/${id}`);
  },
  getRegulations: () => cachedGet<AcademicRegulationMaster[]>('/api/v1/configure/regulations'),
  createRegulation: (data: Omit<AcademicRegulationMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<AcademicRegulationMaster>('/api/v1/configure/regulations', data);
  },
  updateRegulation: (id: number, data: Omit<AcademicRegulationMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<AcademicRegulationMaster>(`/api/v1/configure/regulations/${id}`, data);
  },
  deleteRegulation: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/regulations/${id}`);
  },
  getCalendarShifts: (academicYearId?: number) => cachedGet<CalendarShiftMaster[]>('/api/v1/configure/shifts', academicYearId ? { academic_year_id: academicYearId } : undefined),
  createCalendarShift: (data: Omit<CalendarShiftMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<CalendarShiftMaster>('/api/v1/configure/shifts', data);
  },
  updateCalendarShift: (id: number, data: Partial<Pick<CalendarShiftMaster, 'name' | 'is_default' | 'is_active'>>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<CalendarShiftMaster>(`/api/v1/configure/shifts/${id}`, data);
  },
  deleteCalendarShift: (shiftCode: string, academicYearId?: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/shifts/code/${encodeURIComponent(shiftCode)}`, { params: academicYearId ? { academic_year_id: academicYearId } : undefined });
  },
  getPeriodConfigs: (shiftId?: string, academicYearId?: number) =>
    cachedGet<PeriodConfigSlot[]>('/api/v1/configure/period-configs', { ...(shiftId ? { shift_id: shiftId } : {}), ...(academicYearId ? { academic_year_id: academicYearId } : {}) }),
  replacePeriodConfigCalendar: (data: {
    academic_year_id?: number | null;
    shift_id: string;
    create_shift?: boolean;
    shift_name?: string;
    expected_working_days?: string[];
    expected_periods_by_day?: Record<string, number[]>;
    rows: Array<Pick<PeriodConfigSlot, 'day' | 'period' | 'slot_label' | 'start_time' | 'end_time' | 'coordinate_span' | 'is_blocked' | 'block_reason' | 'interval_type'>>;
  }) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<PeriodConfigSlot[]>('/api/v1/configure/period-configs/calendar', data);
  },
  generateTimeGridFromPreset: (data: {
    academic_year_id?: number | null;
    preset_key: 'INDIAN_AICTE_6X8' | 'INTERNATIONAL_5X7_MWF' | 'MIDDLE_EAST_SUN_THU' | 'DUAL_SHIFT_MORNING_EVENING' | 'CUSTOM';
    shift_code?: string;
    shift_name?: string;
    expected_working_days?: string[];
    expected_periods_by_day?: Record<string, number[]>;
    working_days?: string[];
    daily_periods?: number;
    per_day_period_caps?: Record<string, number>;
    period_duration_minutes?: number;
    morning_start?: string;
    breaks?: Array<{
      label: string;
      interval_type?: 'TRANSITION' | 'INSTITUTIONAL_BREAK' | 'MEAL_INTERVAL' | 'PRAYER_INTERVAL' | 'ASSEMBLY_INTERVAL';
      after_period: number;
      duration_minutes: number;
      days?: string[];
    }>;
    replace_existing_shift?: boolean;
    sync_legacy_time_slots?: boolean;
  }) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<{
      preset_key: string;
      shift_code: string;
      created_period_configs: number;
      synced_legacy_slots: number;
      working_days: string[];
      daily_periods: number;
    }>('/api/v1/configure/time-grids/generate-from-preset', data);
  },
  getElectiveBaskets: () => cachedGet<ElectiveBasketMaster[]>('/api/v1/configure/elective-baskets'),
  createElectiveBasket: (data: Omit<ElectiveBasketMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<ElectiveBasketMaster>('/api/v1/configure/elective-baskets', data);
  },
  updateElectiveBasket: (id: number, data: Partial<Omit<ElectiveBasketMaster, 'id'>>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<ElectiveBasketMaster>(`/api/v1/configure/elective-baskets/${id}`, data);
  },
  deleteElectiveBasket: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/elective-baskets/${id}`);
  },
  getSectionBatches: (sectionId?: number) =>
    cachedGet<SectionBatchMaster[]>('/api/v1/configure/section-batches', sectionId ? { section_id: sectionId } : undefined),
  createSectionBatch: (data: Omit<SectionBatchMaster, 'id'>) => {
    invalidateApiCache('/api/v1/configure');
    return api.post<SectionBatchMaster>('/api/v1/configure/section-batches', data);
  },
  updateSectionBatch: (id: number, data: Partial<Omit<SectionBatchMaster, 'id'>>) => {
    invalidateApiCache('/api/v1/configure');
    return api.put<SectionBatchMaster>(`/api/v1/configure/section-batches/${id}`, data);
  },
  deleteSectionBatch: (id: number) => {
    invalidateApiCache('/api/v1/configure');
    return api.delete(`/api/v1/configure/section-batches/${id}`);
  },
  getRoomProfiles: () => cachedGet<Record<string, unknown>[]>('/api/v1/configure/rooms/profiles'),
  getRoomProfile: (roomId: number) => cachedGet<Record<string, unknown>>(`/api/v1/configure/rooms/${roomId}/profile`),
  upsertRoomProfile: (roomId: number, data: { room_id: number; campus_id?: number | null; building_id?: number | null; equipment_tags: string[]; is_ada_accessible?: boolean; allowed_shift_codes?: string[] | null }) => {
    invalidateApiCache('/api/v1/configure');
    return api.put(`/api/v1/configure/rooms/${roomId}/profile`, data);
  },
  getSectionProfiles: () => cachedGet<Record<string, unknown>[]>('/api/v1/configure/sections/profiles'),
  getSectionProfile: (sectionId: number) => cachedGet<Record<string, unknown>>(`/api/v1/configure/sections/${sectionId}/profile`),
  upsertSectionProfile: (sectionId: number, data: { section_id: number; campus_id?: number | null; program_id?: number | null; regulation_id?: number | null; shift_code?: string }) => {
    invalidateApiCache('/api/v1/configure');
    return api.put(`/api/v1/configure/sections/${sectionId}/profile`, data);
  },
  bulkUpsertSectionShifts: (data: { section_ids: number[]; shift_code: string }) => {
    invalidateApiCache('/api/v1/configure');
    return api.put('/api/v1/configure/sections/profiles/bulk', data);
  },
  getSubjectProfiles: () => cachedGet<Record<string, unknown>[]>('/api/v1/configure/subjects/profiles'),
  getSubjectProfile: (subjectId: number) => cachedGet<Record<string, unknown>>(`/api/v1/configure/subjects/${subjectId}/profile`),
  upsertSubjectProfile: (subjectId: number, data: { subject_id: number; delivery_modality: string; required_equipment_tags: string[]; lab_batch_required?: boolean }) => {
    invalidateApiCache('/api/v1/configure');
    return api.put(`/api/v1/configure/subjects/${subjectId}/profile`, data);
  },

  importCSV: (entityType: string, file: File) => {
    invalidateApiCache('/api/v1/configure');
    const formData = new FormData();
    formData.append('file', file);
    return api.post(`/api/v1/configure/import-csv?entity_type=${entityType}`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  previewCSV: (entityType: MasterImportEntity, file: File) => {
    const formData = new FormData();
    formData.append('file', file);
    return api.post<CSVImportPreview>(`/api/v1/configure/import-csv/preview?entity_type=${entityType}`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  importCSVData: (entityType: MasterImportEntity, file: File) => {
    invalidateApiCache('/api/v1/configure');
    const formData = new FormData();
    formData.append('file', file);
    return api.post<CSVImportResult>(`/api/v1/configure/import-csv?entity_type=${entityType}`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  downloadCSVTemplate: (entityType: MasterImportEntity) => api.get<Blob>(`/api/v1/configure/import-csv/template?entity_type=${entityType}`, { responseType: 'blob' }),
  exportMasterData: () => api.get<Blob>('/api/v1/configure/export-data', { responseType: 'blob' }),

  getVersions: () => cachedGet<TimetableVersionInfo[]>('/api/v1/timetable/versions', undefined, 15000),
  getVersionCalendar: (versionId: number | string) =>
    cachedGet<{
      version_id: number;
      academic_year_id: number;
      status: 'VERIFIED' | 'UNAVAILABLE_LEGACY' | 'UNVERIFIED';
      snapshot: import('./historicalCalendar').PeriodCalendarSnapshot | null;
    }>(`/api/v1/timetable/versions/${versionId}/calendar`, undefined, 60000),
  publishVersion: (versionId: number | string) => {
    invalidateApiCache('/api/v1/timetable');
    invalidateApiCache('/api/v1/validate');
    invalidateApiCache('/api/v1/analytics');
    return api.post(`/api/v1/timetable/versions/${versionId}/publish`);
  },
  getTimetable: (versionId?: number | string, sectionName?: string) => {
    const vid = resolveVid(versionId);
    return cachedGet<any>(`/api/v1/timetable${vid ? `/version/${vid}` : ''}`, { section_name: sectionName }, 15000);
  },
  validate: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return cachedGet<ValidationReport>(`/api/v1/validate${vid ? `/${vid}` : ''}`, undefined, 10000);
  },
  getValidationReport: (versionId: number | string) =>
    cachedGet<any>(`/api/v1/validate/report/${versionId}`, undefined, 10000),
  validateSlotMove: (req: DragDropSwapRequest) =>
    api.post<ValidationMoveResult>('/api/v1/timetable/validate-move', req),
  updateSlotAssignment: (entryId: string | number, newTimeSlotId: number, newRoomId?: number) => {
    invalidateApiCache('/api/v1/timetable');
    invalidateApiCache('/api/v1/validate');
    invalidateApiCache('/api/v1/analytics');
    return api.post('/api/v1/timetable/update-slot', { entry_id: entryId, time_slot_id: newTimeSlotId, room_id: newRoomId });
  },
  deleteSlot: (entryId: string | number, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    invalidateApiCache('/api/v1/timetable');
    invalidateApiCache('/api/v1/validate');
    invalidateApiCache('/api/v1/analytics');
    return api.delete(`/api/v1/timetable/slot/${entryId}${vid ? `?version_id=${vid}` : ''}`);
  },
  deleteVersion: (versionId: number | string) => {
    invalidateApiCache('/api/v1/timetable');
    invalidateApiCache('/api/v1/validate');
    invalidateApiCache('/api/v1/analytics');
    return api.delete(`/api/v1/timetable/versions/${versionId}`);
  },
  batchDeleteVersions: (versionIds: (number | string)[], deletedBy: string = 'Coordinator') => {
    invalidateApiCache('/api/v1/timetable');
    invalidateApiCache('/api/v1/validate');
    invalidateApiCache('/api/v1/analytics');
    return api.post('/api/v1/timetable/versions/batch-delete', { version_ids: versionIds, deleted_by: deletedBy });
  },
  getArchivedVersions: () => {
    return api.get<any[]>('/api/v1/timetable/versions/archived?nocache=1');
  },
  restoreVersion: (backupId: number | string) => {
    invalidateApiCache('/api/v1/timetable');
    invalidateApiCache('/api/v1/validate');
    invalidateApiCache('/api/v1/analytics');
    return api.post(`/api/v1/timetable/versions/${backupId}/restore`);
  },
  batchRestoreVersions: (backupIds: (number | string)[]) => {
    invalidateApiCache('/api/v1/timetable');
    invalidateApiCache('/api/v1/validate');
    invalidateApiCache('/api/v1/analytics');
    return api.post('/api/v1/timetable/versions/batch-restore', { backup_ids: backupIds });
  },
  permanentlyDeleteArchivedVersion: (backupId: number | string) => {
    return api.delete(`/api/v1/timetable/versions/archived/${backupId}/permanent`);
  },
  batchPermanentlyDeleteArchived: (backupIds: (number | string)[]) => {
    return api.post('/api/v1/timetable/versions/archived/batch-permanent-delete', { backup_ids: backupIds });
  },
  createDummyVersions: (names?: string[]) => {
    invalidateApiCache('/api/v1/timetable');
    return api.post<any[]>('/api/v1/timetable/versions/create-dummy', { names: names || ['DUMMY-TEST-V1', 'DUMMY-TEST-V2', 'DUMMY-TEST-V3'] });
  },
  importExcel: (file: File) => {
    invalidateApiCache();
    const formData = new FormData();
    formData.append('file', file);
    return api.post<ExcelImportResult>('/api/v1/import/excel', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  commitGenericWorkbookEvidence: (
    file: File,
    expectedSha256: string,
    proposedColumnMapping: Record<string, string>,
  ) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('expected_sha256', expectedSha256);
    formData.append('proposed_column_mapping', JSON.stringify(proposedColumnMapping));
    const response = api.post<GenericWorkbookEvidenceResult>('/api/v1/import/excel/evidence/commit', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
    invalidateApiCache('/api/v1/import/excel/evidence');
    return response;
  },
  getLatestGenericWorkbookEvidence: () =>
    api.get<GenericWorkbookEvidenceResult | null>('/api/v1/import/excel/evidence/latest'),
  getGenericWorkbookEvidenceBatch: (batchId: number | string) =>
    api.get<GenericWorkbookEvidenceResult>(`/api/v1/import/excel/evidence/batches/${batchId}`),
  reviewGenericWorkbookMapping: (
    batchId: number | string,
    payload: {
      target_entity: 'departments' | 'branches' | 'academic_years' | 'rooms' | 'faculty' | 'subjects' | 'sections' | 'section_subjects';
      target_worksheet: string;
      column_mapping: Record<string, string>;
      approved: boolean;
    },
  ) =>
    api.patch<GenericWorkbookEvidenceResult>(
      `/api/v1/import/excel/evidence/batches/${batchId}/mapping`,
      payload,
    ),
  applyGenericWorkbookBatch: (
    batchId: number | string,
    payload: {
      expected_approval_digest: string;
      expected_mapping_revision: number;
    },
  ) => {
    invalidateApiCache();
    return api.post<GenericWorkbookEvidenceResult>(
      `/api/v1/import/excel/evidence/batches/${batchId}/apply`,
      payload,
    );
  },
  reviewGenericWorkbookMultiSheetMapping: (
    batchId: number | string,
    payload: {
      sheets: Array<{
        worksheet: string;
        target_entity: 'departments' | 'branches' | 'academic_years' | 'rooms' | 'faculty' | 'subjects' | 'sections' | 'section_subjects';
        column_mapping: Record<string, string>;
      }>;
      approved: boolean;
    },
  ) =>
    api.patch<GenericWorkbookEvidenceResult>(
      `/api/v1/import/excel/evidence/batches/${batchId}/multi-sheet-mapping`,
      payload,
    ),
  applyGenericWorkbookMultiSheetBatch: (
    batchId: number | string,
    payload: {
      sheets: Array<{
        worksheet: string;
        target_entity: 'departments' | 'branches' | 'academic_years' | 'rooms' | 'faculty' | 'subjects' | 'sections' | 'section_subjects';
        column_mapping: Record<string, string>;
      }>;
      expected_approval_digest: string;
      expected_mapping_revision: number;
      expected_source_fingerprint?: string;
    },
  ) => {
    invalidateApiCache();
    return api.post<GenericWorkbookEvidenceResult>(
      `/api/v1/import/excel/evidence/batches/${batchId}/apply-multi-sheet`,
      payload,
    );
  },
  commitCollegeBSourceImport: (
    file: File,
    expectedSha256: string,
    defaults: { sectionStrength: number; roomCapacity: number },
  ) => {
    invalidateApiCache();
    const formData = new FormData();
    formData.append('file', file);
    formData.append('institution_name', 'College B');
    formData.append('institution_short_name', 'COLB');
    formData.append('academic_year', '2026');
    formData.append('semester', '1');
    formData.append('department_code', 'CSE');
    formData.append('branch_code', 'CSE');
    formData.append('year_level', '4');
    formData.append('section_strength', String(defaults.sectionStrength));
    formData.append('room_capacity', String(defaults.roomCapacity));
    formData.append('employee_id_prefix', 'COLB-FAC');
    formData.append('expected_sha256', expectedSha256);
    return api.post<SourceImportBatchResult>('/api/v1/import/excel/commit', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  getCollegeBSourceImportBatch: (batchId: number | string) =>
    api.get<SourceImportBatchResult>(`/api/v1/import/excel/batches/${batchId}`),
  previewCSE4ApprovalMappings: (file: File) => {
    const formData = new FormData();
    formData.append('file', file);
    return api.post<ApprovalMappingsPreviewResult>('/api/v1/import/excel/approval-mappings/preview', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  commitCSE4ApprovalMappings: (file: File, expectedSha256: string) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('expected_sha256', expectedSha256);
    invalidateApiCache();
    return api.post<ApprovalMappingsCommitResult>('/api/v1/import/excel/approval-mappings/commit', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  getLatestCSE4ApprovalMappingsBatch: () =>
    api.get<ApprovalMappingsLatestBatchResult | null>('/api/v1/import/excel/approval-mappings/latest'),
  getCSE4ApprovalReviewRecords: (batchId: number, options: { worksheet?: string; decision_status?: string; offset?: number; limit?: number } = {}) =>
    api.get<ApprovalMappingReviewPage>(`/api/v1/import/excel/approval-mappings/batches/${batchId}/records`, {
      params: options,
    }),
  saveCSE4ApprovalReviewDecision: (
    batchId: number,
    recordId: number,
    payload: {
      decision: Exclude<ApprovalMappingReviewDecision, 'PENDING'>;
      approved_values: Record<string, string | number | boolean | null>;
      reason: string;
      revision?: boolean;
    },
  ) => {
    invalidateApiCache();
    return api.patch<ApprovalMappingReviewPage['records'][number]>(
      `/api/v1/import/excel/approval-mappings/batches/${batchId}/records/${recordId}`,
      payload,
    );
  },
  generateFromWizard: async (payload: TimetableGenerationRequest, idempotencyKey: string) => {
    invalidateApiCache();
    const res = await api.post<SolveJobSnapshot | WizardGenerationResponse>(
      '/api/v1/solve/generate-from-wizard', payload,
      { headers: { 'Idempotency-Key': idempotencyKey } },
    );
    invalidateApiCache();
    return res;
  },
  startSolveJob: (config: Record<string, unknown>, idempotencyKey: string) =>
    api.post<SolveJobSnapshot>('/api/v1/solve', config, {
      headers: { 'Idempotency-Key': idempotencyKey },
    }),
  suggestCascadeMoves: (payload: {
    entries: Record<string, unknown>[];
    target_index: number;
    desired_day: string;
    desired_period: number;
    desired_room: string;
    rooms: Record<string, unknown>[];
    max_suggestions?: number;
    max_depth?: number;
  }) =>
    api.post<{
      suggestions: Array<{
        rank: number;
        mpr_score: number;
        moved_count: number;
        moves: Array<{
          section: string;
          subject: string;
          new_day: string;
          new_period: number;
          new_room: string;
        }>;
        entries: Record<string, unknown>[];
      }>;
      runtime_seconds: number;
    }>('/api/v1/solve/suggest', payload),
  getSolveJob: (runId: string, afterSequence = 0) => {
    if (!runId || runId === 'None' || runId === 'undefined' || runId === 'null') {
      return Promise.reject(new Error('A valid runId is required to query solve job status'));
    }
    return api.get<SolveJobDetail>(`/api/v1/solve/jobs/${encodeURIComponent(runId)}`, {
      params: { after_sequence: afterSequence },
    });
  },
  cancelSolveJob: (runId: string) => {
    if (!runId || runId === 'None' || runId === 'undefined' || runId === 'null') {
      return Promise.reject(new Error('A valid runId is required to cancel a solve job'));
    }
    return api.post<SolveJobSnapshot>(`/api/v1/solve/jobs/${encodeURIComponent(runId)}/cancel`);
  },
  retrySolveJob: (runId: string) => {
    if (!runId || runId === 'None' || runId === 'undefined' || runId === 'null') {
      return Promise.reject(new Error('A valid runId is required to retry a solve job'));
    }
    return api.post<SolveJobSnapshot>(`/api/v1/solve/jobs/${encodeURIComponent(runId)}/retry`);
  },
  getWorkingVersionSummary: (versionId?: number | string) =>
    cachedGet<WorkingVersionSummary>(`/api/v1/solve/working-version-summary${versionId ? `?version_id=${versionId}` : ''}`, 3000),
  exportExcel: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.post(`/api/v1/export/excel${vid ? `?version_id=${vid}` : ''}`, {}, { responseType: 'blob' });
  },
  getCohortGroups: (versionId: number | string) => {
    // This endpoint cannot safely infer a version when the tenant has no
    // uniquely active publication. Require the selected version explicitly.
    const vid = String(versionId).trim();
    if (!/^[1-9]\d*$/.test(vid)) {
      return Promise.reject(new Error('Select a timetable version before loading cohorts.'));
    }
    return cachedGet<CohortGroupInfo[]>(`/api/v1/export/excel/cohorts?version_id=${vid}`, 60000);
  },
  exportCohortExcel: (cohortKey: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.post(`/api/v1/export/excel/cohort/${encodeURIComponent(cohortKey)}${vid ? `?version_id=${vid}` : ''}`, {}, { responseType: 'blob' });
  },
  exportMinorsHonorsExcel: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.post(`/api/v1/export/excel/minors-honors${vid ? `?version_id=${vid}` : ''}`, {}, { responseType: 'blob' });
  },
  exportSectionPdfs: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.post(`/api/v1/export/pdf/sections${vid ? `?version_id=${vid}` : ''}`, {}, { responseType: 'blob' });
  },
  exportFacultyPdfs: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.post(`/api/v1/export/pdf/faculty${vid ? `?version_id=${vid}` : ''}`, {}, { responseType: 'blob' });
  },
  exportFacultyPdf: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.post(`/api/v1/export/pdf/faculty${vid ? `?version_id=${vid}` : ''}`, {}, { responseType: 'blob' });
  },
  getFacultyTimetable: (facultyId: number, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return cachedGet<any>(`/api/v1/timetable/faculty/${facultyId}`, vid ? { version_id: vid } : undefined, 15000);
  },
  getRoomTimetable: (roomCode: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return cachedGet<any>(`/api/v1/timetable/room/${encodeURIComponent(roomCode)}`, vid ? { version_id: vid } : undefined, 15000);
  },
  exportSingleFacultyPdf: (facultyId: number, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/pdf/faculty/${facultyId}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  exportSingleFacultyExcel: (facultyId: number, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/excel/faculty/${facultyId}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  exportAllFacultyExcel: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/excel/faculty`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },

  exportSingleSectionPdf: (sectionIdentifier: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/pdf/section/${encodeURIComponent(sectionIdentifier)}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  exportSingleSectionExcel: (sectionIdentifier: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/excel/section/${encodeURIComponent(sectionIdentifier)}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },

  exportYearExcel: (yearLevel: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/excel/year/${yearLevel}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  exportYearPdf: (yearLevel: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/pdf/year/${yearLevel}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },

  exportCohortPdf: (cohortKey: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/pdf/cohort/${encodeURIComponent(cohortKey)}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },

  exportAllRoomsPdf: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/pdf/rooms`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  exportSingleRoomPdf: (roomCode: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/pdf/room/${encodeURIComponent(roomCode)}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },

  exportAllRoomsExcel: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/excel/rooms`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  exportSingleRoomExcel: (roomCode: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/excel/room/${encodeURIComponent(roomCode)}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  updateSlot: (data: unknown) => {
    invalidateApiCache('/api/v1/timetable');
    invalidateApiCache('/api/v1/validate');
    invalidateApiCache('/api/v1/analytics');
    return api.post('/api/v1/timetable/update-slot', data);
  },
  exportJson: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/json${vid ? `?version_id=${vid}` : ''}`);
  },
  exportCsv: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/csv${vid ? `?version_id=${vid}` : ''}`, { responseType: 'blob' });
  },
  exportSectionsZip: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.post(`/api/v1/export/zip/sections${vid ? `?version_id=${vid}` : ''}`, {}, { responseType: 'blob' });
  },
  exportRoomUtilization: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/room-utilization${vid ? `?version_id=${vid}` : ''}`, { responseType: 'blob' });
  },
  exportMasterIcal: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/ical/master`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  exportCohortIcal: (cohortKey: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/ical/cohort/${encodeURIComponent(cohortKey)}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  exportSectionIcal: (sectionIdentifier: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/ical/section/${sectionIdentifier}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  exportFacultyIcal: (facultyId: number, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/ical/faculty/${facultyId}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },

  getTelemetryMetrics: () => cachedGet<any>('/api/v1/telemetry/metrics', undefined, 5000),
  getCutoverReadiness: () => api.get<CutoverReadinessReport>('/api/v1/telemetry/cutover-readiness'),
  getSettings: () => api.get('/api/v1/configure/settings'),
  updateSettings: (data: unknown, expectedRevision?: number) => api.post(
    '/api/v1/configure/settings',
    data,
    expectedRevision === undefined ? undefined : { headers: { 'X-Settings-Revision': expectedRevision } },
  ),
  getSettingsHistory: () => api.get<SystemSettingsHistoryResponse>('/api/v1/configure/settings/history'),
  rollbackSettings: (data: { target_revision: number; expected_revision: number; reason: string }) =>
    api.post<SystemSettingsRollbackResponse>('/api/v1/configure/settings/rollback', data),
  simulateScenario: (data: unknown) => api.post('/api/v1/scenario/simulate', data),
  logAbsence: (data: unknown) => api.post('/api/v1/substitute/absence', data),
  getDispatches: () => api.get('/api/v1/substitute/dispatches'),
  getFacultyICalFeedUrl: (id: string | number) => `${getApiBaseUrl()}/api/v1/calendar/faculty/${id}.ics`,
  getSectionICalFeedUrl: (name: string) => `${getApiBaseUrl()}/api/v1/calendar/section/${encodeURIComponent(name)}.ics`,
  createSignedCalendarFeedToken: (payload: {
    version_id: number;
    scope_type: 'faculty' | 'section' | 'cohort' | 'master';
    scope_id?: string;
    ttl_seconds?: number;
  }) => api.post<{
    token: string;
    jti: string;
    expires_at: string;
    version_id: number;
    scope_type: string;
    scope_id: string;
    feed_path: string;
  }>('/api/v1/calendar/feed-token', payload),
  revokeSignedCalendarFeedToken: (token: string) =>
    api.post<{ status: string; jti: string }>('/api/v1/calendar/feed-token/revoke', { token }),
  getNotifications: () => api.get<Array<Record<string, unknown>>>('/api/v1/notifications'),
  getWhatsAppStatus: () => api.get('/api/v1/agent/whatsapp/status'),
  getWhatsAppQrUrl: () => `${getApiBaseUrl()}/api/v1/agent/whatsapp/qr`,
  restartWhatsAppSession: () => api.post('/api/v1/agent/whatsapp/restart'),
  setWhatsAppMode: (mode: string) => api.post('/api/v1/agent/whatsapp/mode', { mode }),
  sendTestWhatsApp: (phone: string) => api.post('/api/v1/agent/whatsapp/test-message', { phone }),
  dispatchFacultyTimetablePdf: (payload: {
    version_id?: number;
    test_phone_override?: string;
    before_entries?: any[];
    after_entries?: any[];
    max_faculty?: number;
    format?: 'pdf' | 'xlsx' | 'both';
    mode?: 'modified' | 'all';
  }) => api.post('/api/v1/agent/whatsapp/dispatch-timetable-pdf', payload),
  getPendingTimetableChangeSet: (versionId: number) =>
    api.get(`/api/v1/timetable/notifications/change-sets/pending?version_id=${versionId}`),
  dispatchTimetableChangeSet: (changeSetId: number) =>
    api.post(`/api/v1/timetable/notifications/change-sets/${changeSetId}/dispatch`),
  sendWhatsAppTestFile: (phone: string, fileType: 'pdf' | 'xlsx' | 'image') =>
    api.post('/api/v1/agent/whatsapp/send-test-file', { to_phone: phone, file_type: fileType }),
};


export const analyticsApi = {
  getOverview: (versionId?: number) =>
    cachedGet<any>(`/api/v1/analytics/overview${versionId ? `?version_id=${versionId}` : ''}`, 5000),
  getSpace: (versionId?: number, block?: string) => {
    const params = new URLSearchParams();
    if (versionId) params.append('version_id', versionId.toString());
    if (block) params.append('block', block);
    const qs = params.toString() ? `?${params.toString()}` : '';
    return cachedGet<any>(`/api/v1/analytics/space${qs}`, 5000);
  },
  getFaculty: (versionId?: number, cadre?: string) => {
    const params = new URLSearchParams();
    if (versionId) params.append('version_id', versionId.toString());
    if (cadre) params.append('cadre', cadre);
    const qs = params.toString() ? `?${params.toString()}` : '';
    return cachedGet<any>(`/api/v1/analytics/faculty${qs}`, 5000);
  },
  getCurriculum: (versionId?: number, year?: number) => {
    const params = new URLSearchParams();
    if (versionId) params.append('version_id', versionId.toString());
    if (year) params.append('year', year.toString());
    const qs = params.toString() ? `?${params.toString()}` : '';
    return cachedGet<any>(`/api/v1/analytics/curriculum${qs}`, 5000);
  },
  getWelfare: (versionId?: number) =>
    cachedGet<any>(`/api/v1/analytics/welfare${versionId ? `?version_id=${versionId}` : ''}`, 5000),
  getSolver: (versionId?: number) =>
    cachedGet<any>(`/api/v1/analytics/solver${versionId ? `?version_id=${versionId}` : ''}`, 5000),
  getFull: (versionId?: number, nocache = false) => {
    const params = new URLSearchParams();
    if (versionId) params.append('version_id', versionId.toString());
    if (nocache) params.append('nocache', 'true');
    const qs = params.toString() ? `?${params.toString()}` : '';
    return nocache
      ? api.get<AnalyticsDashboardPayload>(`/api/v1/analytics/full${qs}`)
      : cachedGet<AnalyticsDashboardPayload>(`/api/v1/analytics/full${qs}`, 5000);
  },
  compareVersions: (baselineVersionId: number, candidateVersionId: number) =>
    api.get<AnalyticsVersionComparison>('/api/v1/analytics/compare', {
      params: { baseline_version_id: baselineVersionId, candidate_version_id: candidateVersionId },
    }),
  createAuditRun: (versionId: number) =>
    api.post<AnalyticsAuditRun>(`/api/v1/analytics/audit-runs/${versionId}`),
  getAuditHistory: (versionId: number) =>
    api.get<AnalyticsAuditHistory>(`/api/v1/analytics/audit-runs/${versionId}`),
};

export const constraintsApi = {
  list: (params?: { type?: string; category?: string; is_active?: boolean; is_locked?: boolean; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.type) qs.append('type', params.type);
    if (params?.category) qs.append('category', params.category);
    if (params?.is_active !== undefined) qs.append('is_active', String(params.is_active));
    if (params?.is_locked !== undefined) qs.append('is_locked', String(params.is_locked));
    if (params?.search) qs.append('search', params.search);
    const queryString = qs.toString() ? `?${qs.toString()}` : '';
    return api.get(`/api/v1/constraints${queryString}`);
  },
  getStats: () => api.get('/api/v1/constraints/stats'),
  get: (code: string) => api.get(`/api/v1/constraints/${encodeURIComponent(code)}`),
  update: (code: string, data: any) => {
    invalidateApiCache('/api/v1/constraints');
    return api.put(`/api/v1/constraints/${encodeURIComponent(code)}`, data);
  },
  toggleLock: (code: string, isLocked: boolean, reason?: string) => {
    invalidateApiCache('/api/v1/constraints');
    return api.post(`/api/v1/constraints/${encodeURIComponent(code)}/lock`, { is_locked: isLocked, reason });
  },
  create: (data: any) => {
    invalidateApiCache('/api/v1/constraints');
    return api.post('/api/v1/constraints', data);
  },
  deleteCustom: (code: string) => {
    invalidateApiCache('/api/v1/constraints');
    return api.delete(`/api/v1/constraints/${encodeURIComponent(code)}`);
  },
  resetBaseline: () => {
    invalidateApiCache('/api/v1/constraints');
    return api.post('/api/v1/constraints/reset/baseline');
  }
};

export type AcademicPolicyStatus = 'PROPOSED' | 'REVIEWED' | 'APPROVED' | 'REJECTED' | 'REVOKED' | 'SUPERSEDED';
export interface AcademicPolicyScope {
  program_codes: string[];
  cohort_years: number[];
  section_ids: number[];
  components: Array<'L' | 'T' | 'P' | 'ACTIVITY'>;
}
export interface ApprovedBellCalendar {
  working_days: string[];
  daily_periods: number;
  periods: Array<{ day: string; period: number }>;
}
export interface AcademicPolicyVersion {
  id: number;
  institution_id: number;
  academic_year_id: number;
  topic: string;
  scope: AcademicPolicyScope;
  scope_key: string;
  revision: number;
  rule_version: string;
  effective_from: string;
  effective_to: string;
  parameters: {
    working_days?: string[];
    daily_periods?: number;
    periods?: Array<{ day: string; period: number }>;
    shift_calendars?: Record<string, ApprovedBellCalendar>;
  };
  exceptions: Array<Record<string, unknown>>;
  source_authority: string;
  proposal_reason: string;
  proposer_user_id: number;
  proposer_email: string;
  supersedes_id: number | null;
  content_hash: string;
  status: AcademicPolicyStatus;
  event_sequence: number;
  solver_effective: boolean;
  approval_provenance_status?: string;
  history: Array<{
    sequence: number;
    action: string;
    actor_user_id: number;
    actor_email: string;
    actor_role: string;
    reason: string;
    source_evidence: string;
    created_at?: string | null;
  }>;
}
export interface AcademicPolicyProposalPayload {
  academic_year_id: number;
  topic: string;
  scope: AcademicPolicyScope;
  rule_version: string;
  effective_from: string;
  effective_to: string;
  parameters: Record<string, unknown>;
  exceptions: [];
  source_authority: string;
  reason: string;
  supersedes_id?: number | null;
}
export interface AcademicPolicyDecisionPayload {
  action: 'REVIEWED' | 'APPROVED' | 'REJECTED' | 'REVOKED';
  expected_sequence: number;
  reason: string;
  source_evidence: string;
}

export interface AcademicPolicyTopicMetadata {
  topics: string[];
  parameter_schemas: Record<string, {
    required_keys: string[];
    solver_route: string;
    independent_route: string;
  }>;
  solver_effective: boolean;
}

export interface AcademicPolicyReadiness {
  institution_id: number;
  academic_year_id: number;
  scope: AcademicPolicyScope;
  on_date: string;
  approved_topics: Record<string, { version_id: number; revision: number; content_hash: string }>;
  missing_topics: string[];
  approval_records_complete: boolean;
  compiler_ready: boolean;
  compiler_error: string | null;
  execution_coverage_status: string;
  solver_effective: boolean;
  publication_ready: boolean;
  blocking_reasons: string[];
}

export const academicPolicyApi = {
  topics: () => api.get<AcademicPolicyTopicMetadata>('/api/v1/academic-policies/topics'),
  list: (academicYearId: number, includeHistory = false, currentOnly = false) =>
    api.get<AcademicPolicyVersion[]>('/api/v1/academic-policies', { params: { academic_year_id: academicYearId, include_history: includeHistory, current_only: currentOnly } }),
  detail: (versionId: number) =>
    api.get<AcademicPolicyVersion>(`/api/v1/academic-policies/${versionId}`),
  propose: (payload: AcademicPolicyProposalPayload) =>
    api.post<AcademicPolicyVersion>('/api/v1/academic-policies', payload),
  decide: (versionId: number, payload: AcademicPolicyDecisionPayload) =>
    api.post<AcademicPolicyVersion>(`/api/v1/academic-policies/${versionId}/decisions`, payload),
  readiness: (academicYearId: number, scope: AcademicPolicyScope, onDate: string) =>
    api.post<AcademicPolicyReadiness>('/api/v1/academic-policies/readiness', scope, {
      params: { academic_year_id: academicYearId, on_date: onDate },
    }),
};


