import axios from 'axios';
import {
  Section,
  Faculty,
  Room,
  Subject,
  SectionSubjectMapRequest,
  ValidationReport,
  TimetableGenerationRequest,
  WizardGenerationResponse,
  DragDropSwapRequest,
  ValidationMoveResult,
  TimetableVersionInfo,
  CohortGroupInfo,
  WizardDefaultsResponse,
  WorkingVersionSummary
} from './types';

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
    const token = localStorage.getItem('token');
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }
  return config;
});



// In-memory Request Cache & Promise Deduplication Layer (30s TTL)
interface CacheEntry<T> {
  data: T;
  timestamp: number;
}

const cacheStore = new Map<string, CacheEntry<unknown>>();
const pendingRequests = new Map<string, Promise<unknown>>();
const DEFAULT_TTL_MS = 30000;

export function invalidateApiCache(prefix?: string): void {
  if (!prefix) {
    cacheStore.clear();
    return;
  }
  for (const key of cacheStore.keys()) {
    if (key.startsWith(prefix)) {
      cacheStore.delete(key);
    }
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

  const promise = api.get<T>(fullUrl).then((res) => {
    cacheStore.set(fullUrl, { data: res.data, timestamp: Date.now() });
    pendingRequests.delete(fullUrl);
    return { data: res.data };
  }).catch((err) => {
    pendingRequests.delete(fullUrl);
    throw err;
  });

  pendingRequests.set(fullUrl, promise);
  return promise;
}

export const timetableApi = {
  getSections: () => cachedGet<{ total: number; count: number; items: Section[] }>('/api/v1/sections'),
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
  getSectionTimetable: (sectionName: string, versionId?: number) =>
    cachedGet<any>(`/api/v1/timetable${versionId ? `/version/${versionId}` : ''}`, { section_name: sectionName }, 15000),
  getFaculty: () => cachedGet<Faculty[]>('/api/v1/configure/faculty'),
  getRooms: () => cachedGet<Room[]>('/api/v1/configure/rooms'),
  getSubjects: () => cachedGet<Subject[]>('/api/v1/configure/subjects'),
  getWizardDefaults: () => cachedGet<WizardDefaultsResponse>('/api/v1/configure/wizard-defaults'),
  
  createFaculty: (data: Partial<Faculty>) => {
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

  createRoom: (data: Partial<Room>) => {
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
    return api.post('/api/v1/configure/section-subjects/batch-assign', data);
  },

  importCSV: (entityType: string, file: File) => {
    invalidateApiCache('/api/v1/configure');
    const formData = new FormData();
    formData.append('file', file);
    return api.post(`/api/v1/configure/import-csv?entity_type=${entityType}`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },

  getVersions: () => api.get<TimetableVersionInfo[]>('/api/v1/timetable/versions?nocache=1'),
  getTimetable: (versionId: number = 46, sectionName?: string) =>
    cachedGet<any>(`/api/v1/timetable/version/${versionId}`, { section_name: sectionName }, 15000),
  validate: (versionId: number = 46) => cachedGet<ValidationReport>(`/api/v1/validate/${versionId}`, 10000),
  validateSlotMove: (req: DragDropSwapRequest) =>
    api.post<ValidationMoveResult>('/api/v1/timetable/validate-move', req),
  updateSlotAssignment: (entryId: string | number, newTimeSlotId: number, newRoomId?: number) => {
    invalidateApiCache('/api/v1/timetable');
    invalidateApiCache('/api/v1/validate');
    invalidateApiCache('/api/v1/analytics');
    return api.post('/api/v1/timetable/update-slot', { entry_id: entryId, time_slot_id: newTimeSlotId, room_id: newRoomId });
  },
  deleteSlot: (entryId: string | number, versionId: number = 46) => {
    invalidateApiCache('/api/v1/timetable');
    invalidateApiCache('/api/v1/validate');
    invalidateApiCache('/api/v1/analytics');
    return api.delete(`/api/v1/timetable/slot/${entryId}?version_id=${versionId}`);
  },
  importExcel: (file: File) => {
    invalidateApiCache();
    const formData = new FormData();
    formData.append('file', file);
    return api.post('/api/v1/import/excel', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  generateFromWizard: (payload: TimetableGenerationRequest) => {
    invalidateApiCache();
    return api.post<WizardGenerationResponse>('/api/v1/solve/generate-from-wizard', payload);
  },
  getWorkingVersionSummary: () =>
    cachedGet<WorkingVersionSummary>('/api/v1/solve/working-version-summary', 3000),
  exportExcel: (versionId: number = 46) =>
    api.post(`/api/v1/export/excel?version_id=${versionId}`, {}, { responseType: 'blob' }),
  getCohortGroups: () =>
    cachedGet<CohortGroupInfo[]>('/api/v1/export/excel/cohorts', 60000),
  exportCohortExcel: (cohortKey: string, versionId: number = 46) =>
    api.post(`/api/v1/export/excel/cohort/${cohortKey}?version_id=${versionId}`, {}, { responseType: 'blob' }),
  exportMinorsHonorsExcel: (versionId: number = 46) =>
    api.post(`/api/v1/export/excel/minors-honors?version_id=${versionId}`, {}, { responseType: 'blob' }),
  exportSectionPdfs: (versionId: number = 46) =>
    api.post(`/api/v1/export/pdf/sections?version_id=${versionId}`, {}, { responseType: 'blob' }),
  exportFacultyPdfs: (versionId: number = 46) =>
    api.post(`/api/v1/export/pdf/faculty?version_id=${versionId}`, {}, { responseType: 'blob' }),
  exportFacultyPdf: (versionId: number = 46) =>
    api.post(`/api/v1/export/pdf/faculty?version_id=${versionId}`, {}, { responseType: 'blob' }),
  getFacultyTimetable: (facultyId: number, versionId: number = 46) =>
    cachedGet<any>(`/api/v1/timetable/faculty/${facultyId}`, { version_id: versionId }, 15000),
  getRoomTimetable: (roomCode: string, versionId: number = 46) =>
    cachedGet<any>(`/api/v1/timetable/room/${encodeURIComponent(roomCode)}`, { version_id: versionId }, 15000),
  exportSingleFacultyPdf: (facultyId: number, versionId: number = 46) =>
    api.get(`/api/v1/export/pdf/faculty/${facultyId}`, { params: { version_id: versionId }, responseType: 'blob' }),
  exportSingleFacultyExcel: (facultyId: number, versionId: number = 46) =>
    api.get(`/api/v1/export/excel/faculty/${facultyId}`, { params: { version_id: versionId }, responseType: 'blob' }),
  exportAllFacultyExcel: (versionId: number = 46) =>
    api.get(`/api/v1/export/excel/faculty`, { params: { version_id: versionId }, responseType: 'blob' }),

  exportSingleSectionPdf: (sectionIdentifier: string, versionId: number = 46) =>
    api.get(`/api/v1/export/pdf/section/${encodeURIComponent(sectionIdentifier)}`, { params: { version_id: versionId }, responseType: 'blob' }),
  exportSingleSectionExcel: (sectionIdentifier: string, versionId: number = 46) =>
    api.get(`/api/v1/export/excel/section/${encodeURIComponent(sectionIdentifier)}`, { params: { version_id: versionId }, responseType: 'blob' }),

  exportYearExcel: (yearLevel: string, versionId: number = 46) =>
    api.get(`/api/v1/export/excel/year/${yearLevel}`, { params: { version_id: versionId }, responseType: 'blob' }),
  exportYearPdf: (yearLevel: string, versionId: number = 46) =>
    api.get(`/api/v1/export/pdf/year/${yearLevel}`, { params: { version_id: versionId }, responseType: 'blob' }),

  exportCohortPdf: (cohortKey: string, versionId: number = 46) =>
    api.get(`/api/v1/export/pdf/cohort/${cohortKey}`, { params: { version_id: versionId }, responseType: 'blob' }),

  exportAllRoomsPdf: (versionId: number = 46) =>
    api.get(`/api/v1/export/pdf/rooms`, { params: { version_id: versionId }, responseType: 'blob' }),
  exportSingleRoomPdf: (roomCode: string, versionId: number = 46) =>
    api.get(`/api/v1/export/pdf/room/${encodeURIComponent(roomCode)}`, { params: { version_id: versionId }, responseType: 'blob' }),

  exportAllRoomsExcel: (versionId: number = 46) =>
    api.get(`/api/v1/export/excel/rooms`, { params: { version_id: versionId }, responseType: 'blob' }),
  exportSingleRoomExcel: (roomCode: string, versionId: number = 46) =>
    api.get(`/api/v1/export/excel/room/${encodeURIComponent(roomCode)}`, { params: { version_id: versionId }, responseType: 'blob' }),

  syncSmartClass: () => api.post('/api/v1/timetable/sync-master'),
  updateSlot: (data: unknown) => {
    invalidateApiCache('/api/v1/timetable');
    invalidateApiCache('/api/v1/validate');
    invalidateApiCache('/api/v1/analytics');
    return api.post('/api/v1/timetable/update-slot', data);
  },
  exportJson: (versionId: number = 46) => api.get(`/api/v1/export/json?version_id=${versionId}`),
  exportRoomUtilization: (versionId: number = 46) =>
    api.get(`/api/v1/export/room-utilization?version_id=${versionId}`, { responseType: 'blob' }),
  exportMasterIcal: (versionId: number = 46) =>
    api.get(`/api/v1/export/ical/master`, { params: { version_id: versionId }, responseType: 'blob' }),
  exportCohortIcal: (cohortKey: string, versionId: number = 46) =>
    api.get(`/api/v1/export/ical/cohort/${cohortKey}`, { params: { version_id: versionId }, responseType: 'blob' }),
  exportSectionIcal: (sectionIdentifier: string, versionId: number = 46) =>
    api.get(`/api/v1/export/ical/section/${sectionIdentifier}`, { params: { version_id: versionId }, responseType: 'blob' }),
  exportFacultyIcal: (facultyId: number, versionId: number = 46) =>
    api.get(`/api/v1/export/ical/faculty/${facultyId}`, { params: { version_id: versionId }, responseType: 'blob' }),
  getTelemetryMetrics: () => api.get('/api/v1/telemetry/metrics'),
  getSettings: () => api.get('/api/v1/configure/settings'),
  updateSettings: (data: unknown) => api.post('/api/v1/configure/settings', data),
  simulateScenario: (data: unknown) => api.post('/api/v1/scenario/simulate', data),
  logAbsence: (data: unknown) => api.post('/api/v1/substitute/absence', data),
  getDispatches: () => api.get('/api/v1/substitute/dispatches'),
  getFacultyICalFeedUrl: (id: string | number) => `${getApiBaseUrl()}/api/v1/calendar/faculty/${id}.ics`,
  getSectionICalFeedUrl: (name: string) => `${getApiBaseUrl()}/api/v1/calendar/section/${encodeURIComponent(name)}.ics`,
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
  getFull: (versionId?: number) =>
    cachedGet<any>(`/api/v1/analytics/full${versionId ? `?version_id=${versionId}` : ''}`, 5000),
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


