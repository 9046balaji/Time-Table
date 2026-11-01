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
  getSections: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return cachedGet<{ total: number; count: number; items: Section[] }>('/api/v1/sections', vid ? { version_id: vid } : undefined);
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
  getTimetable: (versionId?: number | string, sectionName?: string) => {
    const vid = resolveVid(versionId);
    return cachedGet<any>(`/api/v1/timetable${vid ? `/version/${vid}` : ''}`, { section_name: sectionName }, 15000);
  },
  validate: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return cachedGet<ValidationReport>(`/api/v1/validate${vid ? `/${vid}` : ''}`, 10000);
  },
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
    return api.post('/api/v1/import/excel', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  generateFromWizard: async (payload: TimetableGenerationRequest) => {
    invalidateApiCache();
    const res = await api.post<WizardGenerationResponse>('/api/v1/solve/generate-from-wizard', payload);
    invalidateApiCache();
    return res;
  },
  getWorkingVersionSummary: (versionId?: number | string) =>
    cachedGet<WorkingVersionSummary>(`/api/v1/solve/working-version-summary${versionId ? `?version_id=${versionId}` : ''}`, 3000),
  exportExcel: (versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.post(`/api/v1/export/excel${vid ? `?version_id=${vid}` : ''}`, {}, { responseType: 'blob' });
  },
  getCohortGroups: () =>
    cachedGet<CohortGroupInfo[]>('/api/v1/export/excel/cohorts', 60000),
  exportCohortExcel: (cohortKey: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.post(`/api/v1/export/excel/cohort/${cohortKey}${vid ? `?version_id=${vid}` : ''}`, {}, { responseType: 'blob' });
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
    return api.get(`/api/v1/export/pdf/cohort/${cohortKey}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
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

  syncSmartClass: () => api.post('/api/v1/timetable/sync-master'),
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
    return api.get(`/api/v1/export/ical/cohort/${cohortKey}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  exportSectionIcal: (sectionIdentifier: string, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/ical/section/${sectionIdentifier}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },
  exportFacultyIcal: (facultyId: number, versionId?: number | string) => {
    const vid = resolveVid(versionId);
    return api.get(`/api/v1/export/ical/faculty/${facultyId}`, { params: vid ? { version_id: vid } : undefined, responseType: 'blob' });
  },

  getTelemetryMetrics: () => api.get('/api/v1/telemetry/metrics'),
  getSettings: () => api.get('/api/v1/configure/settings'),
  updateSettings: (data: unknown) => api.post('/api/v1/configure/settings', data),
  simulateScenario: (data: unknown) => api.post('/api/v1/scenario/simulate', data),
  logAbsence: (data: unknown) => api.post('/api/v1/substitute/absence', data),
  getDispatches: () => api.get('/api/v1/substitute/dispatches'),
  getFacultyICalFeedUrl: (id: string | number) => `${getApiBaseUrl()}/api/v1/calendar/faculty/${id}.ics`,
  getSectionICalFeedUrl: (name: string) => `${getApiBaseUrl()}/api/v1/calendar/section/${encodeURIComponent(name)}.ics`,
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


