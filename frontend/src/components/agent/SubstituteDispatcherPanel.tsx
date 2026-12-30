'use client';
import { authenticatedFetch } from '@/lib/auth';

import React, { useState, useEffect, useMemo, useCallback } from 'react';
import {
  AlertTriangle,
  CheckCircle,
  Smartphone,
  CheckCheck,
  Send,
  Search,
  Calendar,
  MapPin,
  Sparkles,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
  Download,
  LayoutGrid,
  List,
  ShieldCheck,
  X,
} from 'lucide-react';
import { StudioQualifications } from './StudioQualifications';
import { AdvancedDiagnostics, WorkspaceHeading } from './StudioUI';
import { downloadRows } from './StudioResultsTable';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { formatInstitutionDate } from '@/lib/dateUtils';
import { getActiveVersion, getSavedState, saveActiveVersion, saveState } from '@/lib/persistence';
import { useFocusTrap } from '@/hooks/useFocusTrap';

type WhatsAppLogEvent = {
  id: string;
  token?: string;
  timestamp: string;
  createdAtMs: number;
  faculty_name: string;
  phone: string;
  status: 'SIMULATED' | 'QUEUED' | 'SENT' | 'DELIVERED' | 'CONFIRMED' | 'DECLINED' | 'CASCADED' | 'FAILED';
  payload: string;
};

type TeachingSlot = {
  entry_id: number;
  day: string;
  period: number;
  subject: string;
  subject_name: string;
  section: string;
  room: string;
  time_window: string;
  display_text: string;
};

type FacultyScheduleSummary = {
  faculty_name: string;
  version_id: number;
  total_slots: number;
  subjects_taught: string[];
  sections_taught: string[];
  slots: TeachingSlot[];
};

const WEEK_DAYS = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'] as const;
const TEACHING_DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'] as const;

function nextDateForDay(baseDateStr: string, targetDayCode: string): string {
  const targetIdx = WEEK_DAYS.indexOf(targetDayCode as (typeof WEEK_DAYS)[number]);
  if (targetIdx === -1) return baseDateStr;
  const base = new Date(`${baseDateStr}T12:00:00Z`);
  if (Number.isNaN(base.getTime())) return baseDateStr;
  const diff = (targetIdx - base.getUTCDay() + 7) % 7;
  base.setUTCDate(base.getUTCDate() + diff);
  return base.toISOString().slice(0, 10);
}

function addDays(dateStr: string, delta: number): string {
  const base = new Date(`${dateStr}T12:00:00Z`);
  if (Number.isNaN(base.getTime())) return dateStr;
  base.setUTCDate(base.getUTCDate() + delta);
  return base.toISOString().slice(0, 10);
}

const buildWaLogFallbackId = () => `wa_${Date.now()}`;
const getCurrentTimestampMs = () => Date.now();

export const SubstituteDispatcherPanel: React.FC<{ sessionId?: number; versionId?: number }> = ({ sessionId, versionId }) => {
  const [facultyName, setFacultyNameState] = useState(() => getSavedState<string>('vfstr_sub_fac_name', '', ''));
  const [facultySearch, setFacultySearchState] = useState(() => getSavedState<string>('vfstr_sub_fac_search', '', ''));
  const [facultyDeptFilter, setFacultyDeptFilter] = useState(() => getSavedState<string>('vfstr_sub_fac_dept', 'ALL', 'ALL'));
  const [facultyList, setFacultyList] = useState<any[]>([]);
  const [subjectList, setSubjectList] = useState<any[]>([]);
  const [activeVersionId, setActiveVersionId] = useState<number>(versionId || 0);

  const [absenceDate, setAbsenceDateState] = useState(() => {
    const saved = getSavedState<string>('vfstr_sub_date', '', '');
    return /^\d{4}-\d{2}-\d{2}$/.test(saved) ? saved : formatInstitutionDate(new Date());
  });
  const [absenceScope, setAbsenceScopeState] = useState<'FULL_DAY' | 'PERIOD'>(() =>
    getSavedState<'FULL_DAY' | 'PERIOD'>('vfstr_sub_scope', 'FULL_DAY', 'FULL_DAY')
  );
  const [day, setDay] = useState('MON');
  const [period, setPeriodState] = useState<number>(() => {
    const saved = Number(getSavedState<string>('vfstr_sub_period', '1', '1'));
    return Number.isInteger(saved) && saved >= 1 && saved <= 8 ? saved : 1;
  });
  const [subject, setSubject] = useState('');
  const [showQualModal, setShowQualModal] = useState(false);

  const setFacultyName = (v: string) => { setFacultyNameState(v); saveState('vfstr_sub_fac_name', v, ''); };
  const setFacultySearch = (v: string) => { setFacultySearchState(v); saveState('vfstr_sub_fac_search', v, ''); };
  const setAbsenceDate = (v: string) => { setAbsenceDateState(v); saveState('vfstr_sub_date', v, ''); };
  const setPeriod = (v: number) => { setPeriodState(v); saveState('vfstr_sub_period', String(v), '1'); };
  const setAbsenceScope = (v: 'FULL_DAY' | 'PERIOD') => { setAbsenceScopeState(v); saveState('vfstr_sub_scope', v, 'FULL_DAY'); };
  const setFacultyDept = (v: string) => { setFacultyDeptFilter(v); saveState('vfstr_sub_fac_dept', v, 'ALL'); };

  const [facultySchedule, setFacultySchedule] = useState<FacultyScheduleSummary | null>(null);
  const [loadingSchedule, setLoadingSchedule] = useState(false);
  const [selectedSlotId, setSelectedSlotId] = useState<number | null>(null);

  const [loading, setLoading] = useState(false);
  const [dispatching, setDispatching] = useState<number | null>(null);
  const [candidatesData, setCandidatesData] = useState<any | null>(null);
  const [dispatchSuccess, setDispatchSuccess] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [whatsappLogs, setWhatsappLogs] = useState<WhatsAppLogEvent[]>([]);
  const [refreshingLogs, setRefreshingLogs] = useState(false);

  // Persisted Candidate Filters, Sorting & View
  const [candidateSearch, setCandidateSearch] = useState('');
  const [candidateSortBy, setCandidateSortByState] = useState<'MATCH' | 'SCORE_DESC' | 'NAME' | 'WORKLOAD_ASC' | 'WORKLOAD_DESC'>(() =>
    getSavedState<'MATCH' | 'SCORE_DESC' | 'NAME' | 'WORKLOAD_ASC' | 'WORKLOAD_DESC'>('vfstr_sub_cand_sort', 'MATCH', 'MATCH')
  );
  const [candidateFilter, setCandidateFilterState] = useState<'ALL' | 'RECOMMENDED' | 'ELIGIBLE' | 'EXACT' | 'SAME_DEPT'>(() =>
    getSavedState<'ALL' | 'RECOMMENDED' | 'ELIGIBLE' | 'EXACT' | 'SAME_DEPT'>('vfstr_sub_cand_filter', 'ALL', 'ALL')
  );
  const [candidateDeptFilter, setCandidateDeptFilterState] = useState<string>(() =>
    getSavedState<string>('vfstr_sub_cand_dept', 'ALL', 'ALL')
  );
  const [candidateView, setCandidateViewState] = useState<'grid' | 'table'>(() =>
    getSavedState<'grid' | 'table'>('vfstr_sub_cand_view', 'grid', 'grid')
  );
  const [candidatePage, setCandidatePage] = useState(1);
  const candidatesPerPage = candidateView === 'table' ? 12 : 9;

  const setCandidateSortBy = (v: 'MATCH' | 'SCORE_DESC' | 'NAME' | 'WORKLOAD_ASC' | 'WORKLOAD_DESC') => { setCandidateSortByState(v); saveState('vfstr_sub_cand_sort', v, 'MATCH'); };
  const setCandidateFilter = (v: 'ALL' | 'RECOMMENDED' | 'ELIGIBLE' | 'EXACT' | 'SAME_DEPT') => { setCandidateFilterState(v); saveState('vfstr_sub_cand_filter', v, 'ALL'); setCandidatePage(1); };
  const setCandidateDeptFilter = (v: string) => { setCandidateDeptFilterState(v); saveState('vfstr_sub_cand_dept', v, 'ALL'); setCandidatePage(1); };
  const setCandidateView = (v: 'grid' | 'table') => { setCandidateViewState(v); saveState('vfstr_sub_cand_view', v, 'grid'); setCandidatePage(1); };

  // Request Log Filters & Sort (persisted)
  const [logSearch, setLogSearch] = useState('');
  const [logFilter, setLogFilterState] = useState<'ALL' | 'PENDING' | 'CONFIRMED' | 'DECLINED' | 'SIMULATED'>(() =>
    getSavedState<'ALL' | 'PENDING' | 'CONFIRMED' | 'DECLINED' | 'SIMULATED'>('vfstr_sub_log_filter', 'ALL', 'ALL')
  );
  const [logSort, setLogSortState] = useState<'NEWEST' | 'OLDEST' | 'NAME'>(() =>
    getSavedState<'NEWEST' | 'OLDEST' | 'NAME'>('vfstr_sub_log_sort', 'NEWEST', 'NEWEST')
  );
  const setLogFilter = (v: 'ALL' | 'PENDING' | 'CONFIRMED' | 'DECLINED' | 'SIMULATED') => { setLogFilterState(v); saveState('vfstr_sub_log_filter', v, 'ALL'); };
  const setLogSort = (v: 'NEWEST' | 'OLDEST' | 'NAME') => { setLogSortState(v); saveState('vfstr_sub_log_sort', v, 'NEWEST'); };

  const qualModalRef = useFocusTrap<HTMLDivElement>({
    isOpen: showQualModal,
    onClose: () => setShowQualModal(false),
  });

  const apiBase = getApiBaseUrl();

  const facultyDeptOptions = useMemo(() =>
    Array.from(new Set(facultyList.map((f) => String(f.department || 'General').trim()).filter(Boolean))).sort((a, b) => a.localeCompare(b)),
    [facultyList]
  );

  const filteredFacultyList = useMemo(() => {
    const q = facultySearch.trim().toLowerCase();
    return [...facultyList]
      .filter((f) => {
        if (facultyDeptFilter !== 'ALL' && String(f.department || 'General').trim() !== facultyDeptFilter) return false;
        if (q && !String(f.name || '').toLowerCase().includes(q) && !String(f.department || '').toLowerCase().includes(q)) return false;
        return true;
      })
      .sort((a, b) => String(a.name || '').localeCompare(String(b.name || '')));
  }, [facultyList, facultyDeptFilter, facultySearch]);

  const selectedFacultyObj = useMemo(
    () => facultyList.find((f) => f.name === facultyName),
    [facultyList, facultyName]
  );

  const candidateDeptOptions = useMemo(() => {
    if (!candidatesData?.candidates) return [] as string[];
    return Array.from(
      new Set((candidatesData.candidates as any[]).map((c) => String(c.department || '').trim()).filter(Boolean))
    ).sort((a, b) => a.localeCompare(b));
  }, [candidatesData]);

  const filteredCandidates = useMemo(() => {
    if (!candidatesData?.candidates) return [];
    const absentDept = String(selectedFacultyObj?.department || '').trim().toLowerCase();
    return (candidatesData.candidates as any[])
      .filter((c: any) => {
        if (candidateFilter === 'RECOMMENDED' && c.status !== 'RECOMMENDED') return false;
        if (candidateFilter === 'ELIGIBLE' && !c.is_eligible) return false;
        if (candidateFilter === 'EXACT' && c.match_tier !== 'EXACT' && !c.teaches_subject) return false;
        if (candidateFilter === 'SAME_DEPT' && (!absentDept || String(c.department || '').trim().toLowerCase() !== absentDept)) return false;
        if (candidateDeptFilter !== 'ALL' && String(c.department || '').trim() !== candidateDeptFilter) return false;
        if (candidateSearch.trim()) {
          const q = candidateSearch.toLowerCase().trim();
          const matchName = (c.name || '').toLowerCase().includes(q);
          const matchDesig = (c.designation || '').toLowerCase().includes(q);
          const matchDept = (c.department || '').toLowerCase().includes(q);
          if (!matchName && !matchDesig && !matchDept) return false;
        }
        return true;
      })
      .sort((a: any, b: any) => {
        if (candidateSortBy === 'NAME') return (a.name || '').localeCompare(b.name || '');
        if (candidateSortBy === 'WORKLOAD_ASC') return (a.current_weekly_hours || 0) - (b.current_weekly_hours || 0);
        if (candidateSortBy === 'WORKLOAD_DESC') return (b.current_weekly_hours || 0) - (a.current_weekly_hours || 0);
        if (candidateSortBy === 'SCORE_DESC') return (b.suitability_score || 0) - (a.suitability_score || 0);
        if (Boolean(a.knows_class) !== Boolean(b.knows_class)) return Number(Boolean(b.knows_class)) - Number(Boolean(a.knows_class));
        const scoreDiff = (b.suitability_score || 0) - (a.suitability_score || 0);
        if (scoreDiff !== 0) return scoreDiff;
        return (a.name || '').localeCompare(b.name || '');
      });
  }, [candidatesData, candidateSearch, candidateSortBy, candidateFilter, candidateDeptFilter, selectedFacultyObj]);

  const paginatedCandidates = useMemo(() => {
    const start = (candidatePage - 1) * candidatesPerPage;
    return filteredCandidates.slice(start, start + candidatesPerPage);
  }, [filteredCandidates, candidatePage, candidatesPerPage]);

  const totalCandidatePages = Math.ceil(filteredCandidates.length / candidatesPerPage) || 1;
  const activeCandFilters = Number(Boolean(candidateSearch.trim())) + Number(candidateFilter !== 'ALL') + Number(candidateDeptFilter !== 'ALL');

  const filteredLogs = useMemo(() => {
    const q = logSearch.trim().toLowerCase();
    return [...whatsappLogs]
      .filter((log) => {
        if (logFilter === 'PENDING' && !['SENT', 'QUEUED', 'DELIVERED'].includes(log.status)) return false;
        if (logFilter === 'CONFIRMED' && log.status !== 'CONFIRMED') return false;
        if (logFilter === 'DECLINED' && !['DECLINED', 'FAILED', 'CASCADED'].includes(log.status)) return false;
        if (logFilter === 'SIMULATED' && log.status !== 'SIMULATED') return false;
        if (q && !log.faculty_name.toLowerCase().includes(q) && !log.payload.toLowerCase().includes(q) && !log.phone.toLowerCase().includes(q)) return false;
        return true;
      })
      .sort((a, b) => {
        if (logSort === 'OLDEST') return a.createdAtMs - b.createdAtMs;
        if (logSort === 'NAME') return a.faculty_name.localeCompare(b.faculty_name);
        return b.createdAtMs - a.createdAtMs;
      });
  }, [whatsappLogs, logFilter, logSearch, logSort]);

  useEffect(() => {
    if (versionId && versionId !== activeVersionId) {
      setActiveVersionId(versionId);
    }
  }, [versionId, activeVersionId]);

  useEffect(() => {
    timetableApi.getFaculty().then((res) => {
      const facs = Array.isArray(res.data) ? res.data : (res.data as any)?.items || [];
      if (facs.length > 0) {
        const sorted = [...facs].sort((a, b) => String(a.name || '').localeCompare(String(b.name || '')));
        setFacultyList(sorted);
        setFacultyNameState((prev) => (prev && sorted.some((f) => f.name === prev) ? prev : sorted[0].name));
      }
    }).catch(() => {
      authenticatedFetch(`${apiBase}/api/v1/configure/faculty`)
        .then(r => r.json())
        .then(data => {
          const facs = Array.isArray(data) ? data : data?.items || [];
          if (facs.length > 0) {
            const sorted = [...facs].sort((a: any, b: any) => String(a.name || '').localeCompare(String(b.name || '')));
            setFacultyList(sorted);
            setFacultyNameState((prev) => (prev && sorted.some((f: any) => f.name === prev) ? prev : sorted[0].name));
          }
        }).catch((err) => {
          setError(err instanceof Error ? `Failed to load faculty list: ${err.message}` : 'Failed to load faculty list.');
        });
    });

    timetableApi.getSubjects().then((res) => {
      const subs = Array.isArray(res.data) ? res.data : (res.data as any)?.items || [];
      if (subs.length > 0) {
        setSubjectList(subs);
        setSubject((prev) => prev || subs[0].code || subs[0].name || '');
      }
    }).catch(() => {
      authenticatedFetch(`${apiBase}/api/v1/configure/subjects`)
        .then(r => r.json())
        .then(data => {
          const subs = Array.isArray(data) ? data : data?.items || [];
          if (subs.length > 0) {
            setSubjectList(subs);
            setSubject((prev) => prev || subs[0].code || subs[0].name || '');
          }
        }).catch(() => {});
    });

    if (!versionId) {
      timetableApi.getVersions().then((res) => {
        const vList = Array.isArray(res.data) ? res.data : (res.data as any)?.items || [];
        if (vList.length > 0) {
          const savedVer = getActiveVersion();
          const matched = savedVer ? vList.find((v: any) => String(v.id) === String(savedVer)) : null;
          const sorted = [...vList].sort((a: any, b: any) => (b.slots_count || 0) - (a.slots_count || 0));
          const cur = matched || vList.find((v: any) => v.is_active && (v.slots_count || 0) > 1000) || sorted[0];
          setActiveVersionId(cur.id);
          saveActiveVersion(cur.id, 'version_id', cur.version_label || `V#${cur.id}`, cur.created_at_ist || undefined);
        }
      }).catch((err) => {
        setError(err instanceof Error ? `Failed to load timetable versions: ${err.message}` : 'Failed to load timetable versions.');
      });
    }
  }, [apiBase, versionId]);

  const refreshRequests = useCallback(async (signal?: AbortSignal) => {
    setRefreshingLogs(true);
    try {
      const response = await authenticatedFetch(`${apiBase}/api/v1/agent/substitute/pending-requests`, { signal });
      if (!response.ok) return;
      const data: { requests?: { token: string; created_at?: number; substitute_name?: string; phone_number?: string; status: string; entry_id: number; dispatch_record?: { status?: string } }[] } = await response.json();
      if (!data.requests || signal?.aborted) return;
      setWhatsappLogs(
        data.requests.map((request) => ({
          id: `req_${request.token}`,
          token: request.token,
          createdAtMs: request.created_at ? request.created_at * 1000 : 0,
          timestamp: request.created_at ? new Date(request.created_at * 1000).toLocaleTimeString() : 'Recent',
          faculty_name: request.substitute_name || 'Assigned faculty',
          phone: request.phone_number || 'Registered phone',
          status:
            request.status === 'ACCEPTED'
              ? 'CONFIRMED'
              : request.status === 'REJECTED'
              ? 'DECLINED'
              : request.dispatch_record?.status?.includes('SIMULATED')
              ? 'SIMULATED'
              : 'SENT',
          payload: `Entry #${request.entry_id} · ${request.status} · ${request.dispatch_record?.status || 'Pending'}`,
        }))
      );
    } catch {
      /* keep last known statuses */
    } finally {
      if (!signal?.aborted) setRefreshingLogs(false);
    }
  }, [apiBase]);

  useEffect(() => {
    const controller = new AbortController();
    void refreshRequests(controller.signal);
    const timer = window.setInterval(() => void refreshRequests(controller.signal), 10000);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [refreshRequests]);

  useEffect(() => {
    if (!facultyName) return;
    const controller = new AbortController();
    setLoadingSchedule(true);
    setSelectedSlotId(null);
    setFacultySchedule(null);

    const vParam = activeVersionId ? `&version_id=${activeVersionId}` : '';
    authenticatedFetch(`${apiBase}/api/v1/agent/substitute/faculty-slots?faculty_name=${encodeURIComponent(facultyName)}${vParam}`, { signal: controller.signal })
      .then((r) => {
        if (!r.ok) throw new Error('Schedule not found');
        return r.json();
      })
      .then((data: FacultyScheduleSummary) => {
        if (!controller.signal.aborted) setFacultySchedule(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFacultySchedule(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingSchedule(false);
      });
    return () => controller.abort();
  }, [facultyName, activeVersionId, apiBase]);

  const slotCountsByDay = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const d of TEACHING_DAYS) counts[d] = 0;
    for (const slot of facultySchedule?.slots || []) {
      const d = String(slot.day || '').toUpperCase();
      counts[d] = (counts[d] || 0) + 1;
    }
    return counts;
  }, [facultySchedule]);

  let nextTeachingDay: { date: string; dayCode: string; count: number } | null = null;
  for (let i = 0; i < 7; i++) {
    const candidate = addDays(absenceDate, i);
    const dayCode = WEEK_DAYS[new Date(`${candidate}T12:00:00Z`).getUTCDay()];
    if ((slotCountsByDay[dayCode] || 0) > 0) {
      nextTeachingDay = { date: candidate, dayCode, count: slotCountsByDay[dayCode] };
      break;
    }
  }

  const absenceDay = WEEK_DAYS[new Date(`${absenceDate}T12:00:00Z`).getUTCDay()];
  const selectedAbsencePeriod = absenceScope === 'PERIOD' ? period : undefined;
  const impactedSlots = useMemo(
    () => (facultySchedule?.slots || []).filter((slot) => slot.day === absenceDay && (selectedAbsencePeriod === undefined || slot.period === selectedAbsencePeriod)),
    [facultySchedule, absenceDay, selectedAbsencePeriod]
  );

  useEffect(() => {
    setCandidatesData(null);
    setSelectedSlotId(null);
    setCandidatePage(1);
    if (impactedSlots[0]) {
      setSelectedSlotId(impactedSlots[0].entry_id);
      setDay(impactedSlots[0].day);
      setPeriod(impactedSlots[0].period);
      setSubject(impactedSlots[0].subject);
    }
  }, [impactedSlots]);

  const handleSlotClick = (slot: TeachingSlot) => {
    setCandidatesData(null);
    setSelectedSlotId(slot.entry_id);
    setDay(slot.day);
    setPeriod(slot.period);
    setSubject(slot.subject);
  };

  const handleSearch = async () => {
    if (!selectedSlotId || !impactedSlots.some((slot) => slot.entry_id === selectedSlotId)) {
      setError('Select an affected teaching assignment first.');
      return;
    }
    setLoading(true);
    setError(null);
    setDispatchSuccess(null);
    setCandidatePage(1);
    try {
      const res = await authenticatedFetch(`${apiBase}/api/v1/agent/substitute/find-candidates`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          faculty_name: facultyName,
          day,
          period: Number(period),
          subject,
          absence_date: absenceDate,
          version_id: activeVersionId || undefined,
        }),
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || 'Failed to fetch substitute candidates');
      }
      const data = await res.json();
      setCandidatesData(data);
    } catch (err: any) {
      setError(err.message || 'Error searching candidates');
    } finally {
      setLoading(false);
    }
  };

  const handleDispatch = async (substituteId: number, substituteName: string) => {
    if (!window.confirm(`Send a real WhatsApp substitution request to ${substituteName}?`)) return;
    setDispatching(substituteId);
    setError(null);
    setDispatchSuccess(null);
    try {
      const targetEntryId = selectedSlotId || candidatesData?.impacted_slot?.id;
      if (!targetEntryId) {
        throw new Error(`No scheduled class selected on ${day} Period ${period}.`);
      }
      const res = await authenticatedFetch(`${apiBase}/api/v1/agent/substitute/request-whatsapp`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: sessionId || undefined,
          entry_id: targetEntryId,
          substitute_faculty_id: substituteId,
          original_faculty_name: facultyName,
          absence_date: absenceDate,
          reason: `Absence coverage for ${facultyName} on ${absenceDate}`,
        }),
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail || 'Dispatch failed');
      }
      const result = await res.json();
      setDispatchSuccess(
        result.dispatch_record?.status?.includes('SIMULATED')
          ? `Simulation recorded for ${substituteName}; no live delivery confirmed.`
          : `Request sent to ${substituteName}; awaiting response.`
      );

      const recStatus = String(result.dispatch_record?.status || '');
      const mappedStatus: WhatsAppLogEvent['status'] =
        recStatus === 'DISPATCHED_WAHA' || recStatus.includes('SENT')
          ? 'SENT'
          : recStatus.includes('SIMULATED')
          ? 'SIMULATED'
          : recStatus.includes('QUEUE') || recStatus.includes('PENDING')
          ? 'QUEUED'
          : 'FAILED';
      const newLog: WhatsAppLogEvent = {
        id: result.dispatch_record?.message_id || buildWaLogFallbackId(),
        token: result.token,
        createdAtMs: getCurrentTimestampMs(),
        timestamp: new Date().toLocaleTimeString(),
        faculty_name: substituteName,
        phone: result.phone || result.phone_number || `Faculty #${substituteId}`,
        status: mappedStatus,
        payload: result.dispatch_record?.payload || `${subject} · ${day} P${period} · Token ${result.token}`,
      };
      setWhatsappLogs((prev) => [newLog, ...prev]);
    } catch (err: any) {
      setError(err.message || 'Dispatch error');
    } finally {
      setDispatching(null);
    }
  };

  const eligibleCount = useMemo(
    () => (candidatesData?.candidates ? (candidatesData.candidates as any[]).filter((c) => c.is_eligible).length : null),
    [candidatesData]
  );
  const pendingCount = useMemo(
    () => whatsappLogs.filter((l) => ['SENT', 'QUEUED', 'DELIVERED'].includes(l.status)).length,
    [whatsappLogs]
  );
  const todayStr = formatInstitutionDate(new Date());

  return (
    <div className="space-y-3 font-sans">
      <WorkspaceHeading title="Faculty substitution" description="Pick an absent faculty member, select an affected class, and dispatch eligible cover." compact>
        <button
          type="button"
          onClick={() => setShowQualModal(true)}
          className="px-3 py-1.5 min-h-9 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground inline-flex items-center gap-1.5 cursor-pointer whitespace-nowrap"
        >
          <ShieldCheck className="w-3.5 h-3.5 text-primary" />
          <span>Approved overrides</span>
        </button>
      </WorkspaceHeading>

      {/* Flat controls card */}
      <div className="p-3 rounded-2xl bg-card border border-border shadow-2xs space-y-2.5">
        <div className="flex flex-wrap items-end gap-2">
          <div className="flex flex-col gap-1 w-44">
            <label htmlFor="sub-faculty-search" className="text-[10.5px] font-extrabold uppercase tracking-wider text-muted-foreground">
              Search
            </label>
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
              <input
                id="sub-faculty-search"
                type="text"
                aria-label="Filter absent faculty list"
                value={facultySearch}
                onChange={(e) => setFacultySearch(e.target.value)}
                placeholder="Filter faculty…"
                className="w-full h-9 !pl-8 !pr-2.5 rounded-xl border border-border bg-card text-xs font-medium text-foreground placeholder:text-slate-500"
              />
            </div>
          </div>

          {facultyDeptOptions.length > 1 && (
            <select
              aria-label="Filter absent faculty by department"
              value={facultyDeptFilter}
              onChange={(e) => setFacultyDept(e.target.value)}
              className="h-9 rounded-xl border border-border bg-card px-2.5 text-xs font-bold text-foreground max-w-[160px]"
            >
              <option value="ALL">All depts</option>
              {facultyDeptOptions.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          )}

          <div className="flex flex-col gap-1 min-w-[200px] max-w-[260px]">
            <label htmlFor="sub-absent-faculty" className="text-[10.5px] font-extrabold uppercase tracking-wider text-muted-foreground">
              Absent faculty ({filteredFacultyList.length})
            </label>
            <select
              id="sub-absent-faculty"
              value={facultyName}
              onChange={(e) => { setFacultyName(e.target.value); setCandidatesData(null); }}
              className="h-9 rounded-xl border border-border bg-card px-2.5 text-xs font-bold text-foreground"
            >
              {filteredFacultyList.length === 0 && <option value="">No matches</option>}
              {filteredFacultyList.map((f) => (
                <option key={f.id ?? f.name} value={f.name}>{f.name}</option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1">
            <label htmlFor="sub-absence-date" className="text-[10.5px] font-extrabold uppercase tracking-wider text-muted-foreground">
              Date ({absenceDay})
            </label>
            <input
              id="sub-absence-date"
              type="date"
              value={absenceDate}
              onChange={(e) => setAbsenceDate(e.target.value)}
              className="h-9 rounded-xl border border-border bg-card px-2.5 text-xs font-bold text-foreground cursor-pointer"
            />
          </div>

          <div className="flex flex-col gap-1">
            <label htmlFor="sub-duration" className="text-[10.5px] font-extrabold uppercase tracking-wider text-muted-foreground">
              Duration
            </label>
            <select
              id="sub-duration"
              value={absenceScope}
              onChange={(e) => setAbsenceScope(e.target.value as 'FULL_DAY' | 'PERIOD')}
              className="h-9 rounded-xl border border-border bg-card px-2.5 text-xs font-bold text-foreground"
            >
              <option value="FULL_DAY">Full day</option>
              <option value="PERIOD">Single period</option>
            </select>
          </div>

          {absenceScope === 'PERIOD' && (
            <div className="flex flex-col gap-1">
              <label htmlFor="sub-period" className="text-[10.5px] font-extrabold uppercase tracking-wider text-muted-foreground">
                Period
              </label>
              <select
                id="sub-period"
                value={period}
                onChange={(e) => { setPeriod(Number(e.target.value)); setCandidatesData(null); setSelectedSlotId(null); }}
                className="h-9 rounded-xl border border-border bg-card px-2.5 text-xs font-bold text-foreground"
              >
                {Array.from({ length: 8 }, (_, idx) => (
                  <option key={idx + 1} value={idx + 1}>Period {idx + 1}</option>
                ))}
              </select>
            </div>
          )}

          <button
            type="button"
            onClick={handleSearch}
            disabled={loading || loadingSchedule || !selectedSlotId || !impactedSlots.some((slot) => slot.entry_id === selectedSlotId)}
            className="h-9 px-4 ml-auto rounded-xl bg-gradient-to-r from-primary to-indigo-600 hover:from-primary-hover hover:to-indigo-700 text-white font-extrabold text-xs shadow-sm inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50 whitespace-nowrap"
          >
            {loading ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
            <span>{loading ? 'Searching…' : 'Find cover'}</span>
          </button>
        </div>

        {/* Quick date & teaching-day pills + live KPI counts */}
        <div className="pt-2 border-t border-border/70 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[10.5px] font-bold uppercase tracking-wider text-muted-foreground mr-0.5">Quick jump:</span>
            <button
              type="button"
              onClick={() => setAbsenceDate(todayStr)}
              className={`px-2 py-0.5 rounded-md text-[11px] font-bold border cursor-pointer ${
                absenceDate === todayStr ? 'bg-primary text-primary-foreground border-primary' : 'bg-card border-border text-foreground hover:bg-muted'
              }`}
            >
              Today
            </button>
            <button
              type="button"
              onClick={() => setAbsenceDate(addDays(todayStr, 1))}
              className={`px-2 py-0.5 rounded-md text-[11px] font-bold border cursor-pointer ${
                absenceDate === addDays(todayStr, 1) ? 'bg-primary text-primary-foreground border-primary' : 'bg-card border-border text-foreground hover:bg-muted'
              }`}
            >
              Tomorrow
            </button>
            {TEACHING_DAYS.map((d) => {
              const cnt = slotCountsByDay[d] || 0;
              const active = absenceDay === d;
              return (
                <button
                  key={d}
                  type="button"
                  disabled={!cnt}
                  onClick={() => setAbsenceDate(nextDateForDay(todayStr, d))}
                  className={`px-2 py-0.5 rounded-md text-[11px] font-bold border transition-colors whitespace-nowrap ${
                    active && cnt
                      ? 'bg-blue-700 text-white border-blue-700 cursor-pointer'
                      : cnt
                      ? 'bg-card text-foreground border-border hover:border-blue-500 cursor-pointer'
                      : 'bg-muted/40 text-muted-foreground border-transparent cursor-not-allowed'
                  }`}
                >
                  {d} {cnt > 0 ? `(${cnt})` : ''}
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px] font-bold">
            <span className="px-2 py-0.5 rounded-full bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-200">
              {impactedSlots.length} affected
            </span>
            <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">
              {eligibleCount === null ? '—' : eligibleCount} eligible
            </span>
            <span className="px-2 py-0.5 rounded-full bg-slate-200 text-slate-800 dark:bg-slate-800 dark:text-slate-200">
              {pendingCount} pending
            </span>
          </div>
        </div>
      </div>

      {/* Affected Teaching Assignments */}
      {facultyName && (
        <div className="p-3 rounded-2xl border border-blue-200/80 dark:border-blue-900/60 bg-blue-50/40 dark:bg-blue-950/20 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Calendar className="w-4 h-4 text-blue-700 dark:text-blue-400" />
              <h3 className="text-xs font-black text-slate-900 dark:text-white uppercase tracking-wider">
                Classes on {absenceDay} · {absenceDate}
              </h3>
            </div>
            {facultySchedule?.subjects_taught?.length ? (
              <span className="text-[11px] text-slate-600 dark:text-slate-400 truncate max-w-md">
                {facultySchedule.subjects_taught.join(' · ')}
              </span>
            ) : null}
          </div>

          {loadingSchedule ? (
            <div className="py-3 text-center text-xs text-slate-600 dark:text-slate-400 flex items-center justify-center gap-2">
              <RefreshCw className="w-3.5 h-3.5 animate-spin text-blue-600" />
              Loading schedule…
            </div>
          ) : facultySchedule && impactedSlots.length > 0 ? (
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2">
              {impactedSlots.map((s) => {
                const isSelected = selectedSlotId === s.entry_id || (day === s.day && period === s.period && subject === s.subject);
                return (
                  <button
                    key={s.entry_id}
                    type="button"
                    aria-pressed={isSelected}
                    onClick={() => handleSlotClick(s)}
                    className={`p-2.5 rounded-xl border text-left text-xs transition-all cursor-pointer ${
                      isSelected
                        ? 'border-blue-700 bg-white dark:bg-blue-950 shadow-sm ring-2 ring-blue-600/30 text-blue-950 dark:text-blue-100'
                        : 'border-blue-200 dark:border-blue-800/60 bg-white/85 dark:bg-slate-800/70 hover:bg-white dark:hover:bg-slate-800 text-slate-800 dark:text-slate-200'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1 mb-0.5">
                      <span className="font-extrabold text-blue-700 dark:text-blue-300">{s.day} P{s.period}</span>
                      {isSelected && <CheckCircle className="w-3.5 h-3.5 text-blue-700 dark:text-blue-400 shrink-0" />}
                    </div>
                    <div className="font-bold text-slate-900 dark:text-white truncate">{s.subject}</div>
                    <div className="text-[10.5px] text-slate-600 dark:text-slate-400 truncate flex items-center gap-1 mt-0.5">
                      <MapPin className="w-2.5 h-2.5 shrink-0" /> {s.room} · {s.section}
                    </div>
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="py-2.5 px-3 rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 flex flex-wrap items-center justify-between gap-2 text-xs text-amber-900 dark:text-amber-200">
              <span>No scheduled classes on {absenceDay}.</span>
              {nextTeachingDay && (
                <button
                  type="button"
                  onClick={() => setAbsenceDate(nextTeachingDay.date)}
                  className="px-2.5 py-1 rounded-lg bg-amber-700 hover:bg-amber-800 text-white font-bold text-[11px] cursor-pointer whitespace-nowrap"
                >
                  Jump to {nextTeachingDay.dayCode} {nextTeachingDay.date} ({nextTeachingDay.count})
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {/* Alerts */}
      {error && (
        <div role="alert" className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 text-red-800 dark:text-red-200 text-xs font-semibold border border-red-200 dark:border-red-800 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {dispatchSuccess && (
        <div role="status" aria-live="polite" className="p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-200 text-xs font-semibold border border-emerald-200 dark:border-emerald-800 flex items-center gap-2">
          <CheckCircle className="w-4 h-4 shrink-0" />
          <span>{dispatchSuccess}</span>
        </div>
      )}

      {/* Candidates Section */}
      {candidatesData && (
        <div className="space-y-3 pt-1">
          <div className="p-3 rounded-2xl bg-slate-50 dark:bg-slate-900/80 border border-slate-200 dark:border-slate-800 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-xs font-black text-slate-900 dark:text-white uppercase tracking-wider">
                  Cover candidates ({filteredCandidates.length})
                </h3>
                <span className="text-[10.5px] font-bold px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200">
                  {candidatesData.recommendation_tier === 'EXACT' ? 'Exact subject' : 'Related fallback'}
                </span>
                {candidatesData.execution_time_ms !== undefined && (
                  <span className="text-[10.5px] font-mono text-slate-600 dark:text-slate-400">
                    {candidatesData.execution_time_ms}ms
                  </span>
                )}
              </div>

              <div className="flex items-center gap-2">
                <div className="inline-flex rounded-lg border border-border bg-card p-0.5" role="group" aria-label="Candidate view mode">
                  <button
                    type="button"
                    aria-pressed={candidateView === 'grid'}
                    aria-label="Grid view"
                    onClick={() => setCandidateView('grid')}
                    className={`p-1 rounded-md cursor-pointer ${candidateView === 'grid' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}`}
                  >
                    <LayoutGrid className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    aria-pressed={candidateView === 'table'}
                    aria-label="Table view"
                    onClick={() => setCandidateView('table')}
                    className={`p-1 rounded-md cursor-pointer ${candidateView === 'table' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}`}
                  >
                    <List className="w-3.5 h-3.5" />
                  </button>
                </div>

                <button
                  type="button"
                  disabled={!filteredCandidates.length}
                  onClick={() =>
                    downloadRows('substitute_candidates', filteredCandidates, [
                      { key: 'name', label: 'Faculty', value: (c) => String(c.name) },
                      { key: 'department', label: 'Department', value: (c) => String(c.department || '') },
                      { key: 'tier', label: 'Subject match', value: (c) => String(c.match_tier || '') },
                      { key: 'score', label: 'Suitability', value: (c) => Number(c.suitability_score) },
                      { key: 'hours', label: 'Weekly hours', value: (c) => Number(c.current_weekly_hours) },
                    ])
                  }
                  className="px-2.5 py-1.5 rounded-lg border border-border bg-card hover:bg-muted text-xs font-bold text-foreground inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
                >
                  <Download className="w-3.5 h-3.5 text-primary" /> CSV
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="relative flex-1 min-w-[200px] max-w-xs">
                <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
                <input
                  type="text"
                  aria-label="Search substitute candidates"
                  placeholder="Search name, role, dept…"
                  value={candidateSearch}
                  onChange={(e) => { setCandidateSearch(e.target.value); setCandidatePage(1); }}
                  className="w-full h-9 !pl-8 !pr-3 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-slate-100 rounded-xl text-xs font-medium placeholder:text-slate-500"
                />
              </div>

              <div role="radiogroup" aria-label="Filter substitute candidates" className="inline-flex p-0.5 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold gap-0.5 flex-wrap">
                {([
                  ['ALL', `All (${candidatesData.candidates?.length || 0})`],
                  ['RECOMMENDED', 'Best match'],
                  ['ELIGIBLE', 'Available'],
                  ['EXACT', 'Exact subject'],
                  ['SAME_DEPT', 'Same dept'],
                ] as const).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    role="radio"
                    aria-checked={candidateFilter === key}
                    onClick={() => setCandidateFilter(key)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-bold cursor-pointer whitespace-nowrap ${
                      candidateFilter === key
                        ? 'bg-emerald-700 text-white shadow-xs'
                        : 'text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              {candidateDeptOptions.length > 1 && (
                <select
                  aria-label="Filter candidates by department"
                  value={candidateDeptFilter}
                  onChange={(e) => setCandidateDeptFilter(e.target.value)}
                  className="h-9 px-2.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 text-xs font-bold rounded-xl cursor-pointer"
                >
                  <option value="ALL">All depts</option>
                  {candidateDeptOptions.map((d) => <option key={d} value={d}>{d}</option>)}
                </select>
              )}

              <select
                aria-label="Sort candidates"
                value={candidateSortBy}
                onChange={(e) => setCandidateSortBy(e.target.value as any)}
                className="h-9 px-2.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 text-xs font-bold rounded-xl cursor-pointer"
              >
                <option value="MATCH">Sort: Recommended</option>
                <option value="SCORE_DESC">Score: High → Low</option>
                <option value="WORKLOAD_ASC">Workload: Low → High</option>
                <option value="WORKLOAD_DESC">Workload: High → Low</option>
                <option value="NAME">Name: A–Z</option>
              </select>

              {activeCandFilters > 0 && (
                <button
                  type="button"
                  onClick={() => { setCandidateSearch(''); setCandidateFilter('ALL'); setCandidateDeptFilter('ALL'); setCandidateSortBy('MATCH'); }}
                  className="text-xs font-bold text-primary hover:underline cursor-pointer px-1 whitespace-nowrap"
                >
                  Reset ({activeCandFilters})
                </button>
              )}
            </div>
          </div>

          {paginatedCandidates.length === 0 ? (
            <div className="p-6 text-center bg-card rounded-xl border border-border text-muted-foreground text-xs">
              No candidates match the current filters.
            </div>
          ) : candidateView === 'table' ? (
            <div className="overflow-x-auto rounded-2xl border border-border bg-card">
              <table className="w-full text-left border-collapse text-xs">
                <thead className="bg-muted/80 text-[10px] font-black uppercase tracking-wider text-slate-600 dark:text-slate-400 border-b border-border">
                  <tr>
                    <th className="py-2.5 px-3">Faculty</th>
                    <th className="py-2.5 px-3">Status</th>
                    <th className="py-2.5 px-3">Workload</th>
                    <th className="py-2.5 px-3">{day} load</th>
                    <th className="py-2.5 px-3">Score</th>
                    <th className="py-2.5 px-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {paginatedCandidates.map((c: any) => (
                    <tr key={c.id} className="hover:bg-muted/40">
                      <td className="py-2.5 px-3">
                        <div className="font-bold text-foreground">{c.name}</div>
                        <div className="text-[10.5px] text-slate-600 dark:text-slate-400">{c.designation}{c.department ? ` · ${c.department}` : ''}</div>
                      </td>
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                          c.status === 'RECOMMENDED'
                            ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                            : c.status === 'ELIGIBLE'
                            ? 'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300'
                            : 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300'
                        }`}>
                          {c.status === 'RECOMMENDED' ? 'Best match' : c.status === 'ELIGIBLE' ? 'Available' : 'Unavailable'}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 font-mono font-semibold whitespace-nowrap">{c.current_weekly_hours} / {c.max_weekly_hours}h</td>
                      <td className="py-2.5 px-3 whitespace-nowrap">{c.daily_hours_at_target_day} classes</td>
                      <td className="py-2.5 px-3 font-bold text-blue-700 dark:text-blue-400 whitespace-nowrap">{c.suitability_score}%</td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">
                        {c.is_eligible && (
                          <button
                            type="button"
                            onClick={() => handleDispatch(c.id, c.name)}
                            disabled={dispatching === c.id}
                            className="px-3 py-1.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-[11px] inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
                          >
                            {dispatching === c.id ? <RefreshCw className="w-3 h-3 animate-spin" /> : <Send className="w-3 h-3" />}
                            <span>{dispatching === c.id ? 'Sending…' : 'Send offer'}</span>
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {paginatedCandidates.map((c: any) => (
                <div
                  key={c.id}
                  className={`p-3.5 rounded-2xl border transition-colors ${
                    c.is_eligible
                      ? 'border-border bg-card shadow-2xs hover:border-blue-500'
                      : 'border-border bg-muted/40'
                  }`}
                >
                  <div className="flex justify-between items-start gap-2 mb-2">
                    <div className="min-w-0">
                      <h4 className="font-bold text-foreground text-xs truncate">{c.name}</h4>
                      <p className="text-[11px] text-slate-600 dark:text-slate-400 truncate">
                        {c.designation}{c.department ? ` · ${c.department}` : ''}
                      </p>
                    </div>
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full whitespace-nowrap shrink-0 ${
                        c.status === 'RECOMMENDED'
                          ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                          : c.status === 'ELIGIBLE'
                          ? 'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300'
                          : 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300'
                      }`}
                    >
                      {c.status === 'RECOMMENDED' ? 'Best match' : c.status === 'ELIGIBLE' ? 'Available' : 'Unavailable'}
                    </span>
                  </div>

                  <div className="flex items-center justify-between text-[11px] font-semibold text-slate-700 dark:text-slate-300 mb-2">
                    <span className="font-mono">{c.current_weekly_hours}/{c.max_weekly_hours}h wk · {c.daily_hours_at_target_day} on {day}</span>
                    <span className="font-extrabold text-blue-700 dark:text-blue-400">{c.suitability_score}%</span>
                  </div>

                  <progress
                    aria-label={`${c.name} weekly workload`}
                    value={c.current_weekly_hours || 0}
                    max={c.max_weekly_hours || 1}
                    className="w-full h-1.5 mb-2"
                  />

                  <div className="flex flex-wrap gap-1 mb-2">
                    <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${
                      c.teaches_subject ? 'bg-emerald-50 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300' : 'bg-muted text-slate-700 dark:text-slate-300'
                    }`}>
                      {c.teaches_subject ? 'Exact subject' : 'Related'}
                    </span>
                    {c.knows_class && (
                      <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-blue-50 text-blue-800 dark:bg-blue-950/60 dark:text-blue-300">
                        Knows section
                      </span>
                    )}
                  </div>

                  {c.rejection_reasons?.length > 0 && (
                    <p className="text-[10.5px] text-red-700 dark:text-red-400 mb-2 font-medium">
                      {c.rejection_reasons.join(', ')}
                    </p>
                  )}

                  {c.is_eligible && (
                    <button
                      type="button"
                      onClick={() => handleDispatch(c.id, c.name)}
                      disabled={dispatching === c.id}
                      className="w-full py-1.5 px-3 bg-emerald-700 hover:bg-emerald-800 text-white rounded-xl text-xs font-bold flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
                    >
                      {dispatching === c.id ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
                      <span>{dispatching === c.id ? 'Sending…' : 'Send WhatsApp offer'}</span>
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}

          {candidatesData.blocked_candidates?.length > 0 && (
            <AdvancedDiagnostics title={`Unavailable subject matches (${candidatesData.blocked_candidates.length})`} compact>
              <div className="space-y-1 text-xs">
                {candidatesData.blocked_candidates.map((c: { id: number; name: string; matched_subjects: string[]; rejection_reasons: string[] }) => (
                  <p key={c.id} className="text-slate-700 dark:text-slate-300">
                    <strong>{c.name}</strong> · {c.rejection_reasons.join('; ')}
                  </p>
                ))}
              </div>
            </AdvancedDiagnostics>
          )}

          {totalCandidatePages > 1 && (
            <div className="flex items-center justify-between pt-1">
              <span className="text-xs text-slate-600 dark:text-slate-400 font-medium">
                Page {candidatePage} / {totalCandidatePages}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setCandidatePage((p) => Math.max(1, p - 1))}
                  disabled={candidatePage === 1}
                  className="px-2.5 py-1 rounded-lg border border-border text-xs font-bold inline-flex items-center gap-1 disabled:opacity-40 cursor-pointer hover:bg-muted"
                >
                  <ChevronLeft className="w-3.5 h-3.5" /> Prev
                </button>
                <button
                  type="button"
                  onClick={() => setCandidatePage((p) => Math.min(totalCandidatePages, p + 1))}
                  disabled={candidatePage === totalCandidatePages}
                  className="px-2.5 py-1 rounded-lg border border-border text-xs font-bold inline-flex items-center gap-1 disabled:opacity-40 cursor-pointer hover:bg-muted"
                >
                  Next <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Flat Offer Log card */}
      <div className="p-3 rounded-2xl border border-border bg-card shadow-2xs space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-border">
          <div className="flex items-center gap-2">
            <div className="p-1.5 rounded-lg bg-emerald-700 text-white">
              <Smartphone className="w-3.5 h-3.5" />
            </div>
            <h4 className="text-xs font-black text-foreground uppercase tracking-wider">
              Offer log ({filteredLogs.length})
            </h4>
            <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
              Auto · 10s
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <div className="relative w-44">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
              <input
                type="text"
                aria-label="Search offer log"
                value={logSearch}
                onChange={(e) => setLogSearch(e.target.value)}
                placeholder="Search offers…"
                className="w-full h-8 !pl-8 !pr-2.5 rounded-lg border border-border bg-background text-xs text-foreground placeholder:text-slate-500"
              />
            </div>

            <div role="radiogroup" aria-label="Filter offer status" className="inline-flex p-0.5 rounded-lg bg-muted border border-border gap-0.5">
              {([
                ['ALL', 'All'],
                ['PENDING', 'Pending'],
                ['CONFIRMED', 'Accepted'],
                ['DECLINED', 'Declined'],
                ['SIMULATED', 'Sim'],
              ] as const).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  role="radio"
                  aria-checked={logFilter === key}
                  onClick={() => setLogFilter(key)}
                  className={`px-2 py-1 rounded-md text-[11px] font-bold cursor-pointer ${
                    logFilter === key ? 'bg-primary text-primary-foreground shadow-xs' : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <select
              aria-label="Sort offer log"
              value={logSort}
              onChange={(e) => setLogSort(e.target.value as 'NEWEST' | 'OLDEST' | 'NAME')}
              className="h-8 px-2 rounded-lg border border-border bg-background text-xs font-bold text-foreground"
            >
              <option value="NEWEST">Newest</option>
              <option value="OLDEST">Oldest</option>
              <option value="NAME">Name A–Z</option>
            </select>

            <button
              type="button"
              disabled={refreshingLogs}
              onClick={() => void refreshRequests()}
              aria-label="Refresh offer log"
              className="h-8 px-2.5 rounded-lg border border-border bg-card hover:bg-muted text-xs font-bold text-foreground inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
            >
              <RefreshCw className={`w-3 h-3 ${refreshingLogs ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        <div className="space-y-1.5 max-h-56 overflow-y-auto">
          {filteredLogs.length === 0 ? (
            <div className="p-3 rounded-xl border border-dashed border-border text-center text-xs text-slate-600 dark:text-slate-400">
              {whatsappLogs.length === 0 ? 'No active substitution offers yet.' : 'No offers match the selected filter.'}
            </div>
          ) : (
            filteredLogs.map((log) => (
              <div key={log.id} className="px-3 py-2 rounded-xl bg-muted/30 border border-border flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="min-w-0">
                  <span className="font-bold text-foreground inline-flex items-center gap-1.5">
                    <CheckCheck className="w-3.5 h-3.5 text-emerald-700 dark:text-emerald-400 shrink-0" />
                    {log.faculty_name}
                    <span className="font-normal text-slate-600 dark:text-slate-400">· {log.phone}</span>
                  </span>
                  <div className="text-[11px] font-mono text-slate-600 dark:text-slate-400 truncate max-w-2xl">{log.payload}</div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="text-[10.5px] text-slate-600 dark:text-slate-400">{log.timestamp}</span>
                  <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                    log.status === 'CONFIRMED'
                      ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900 dark:text-emerald-200'
                      : log.status === 'DECLINED' || log.status === 'FAILED'
                      ? 'bg-red-100 text-red-800 dark:bg-red-900 dark:text-red-200'
                      : log.status === 'CASCADED'
                      ? 'bg-amber-100 text-amber-800 dark:bg-amber-900 dark:text-amber-200'
                      : 'bg-blue-100 text-blue-800 dark:bg-blue-900 dark:text-blue-200'
                  }`}>
                    {log.status === 'CONFIRMED' ? 'ACCEPTED' : log.status}
                  </span>
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Approved Qualifications Modal */}
      {showQualModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="qual-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm"
        >
          <div ref={qualModalRef} className="w-full max-w-3xl rounded-2xl border border-border bg-card shadow-2xl p-5 space-y-4 max-h-[88vh] overflow-y-auto">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div>
                <h3 id="qual-modal-title" className="text-sm font-black text-foreground">
                  Approved substitute overrides
                </h3>
                <p className="text-xs text-muted-foreground">Authorize faculty to cover specific courses.</p>
              </div>
              <button
                type="button"
                aria-label="Close approved overrides"
                onClick={() => setShowQualModal(false)}
                className="p-1.5 rounded-lg hover:bg-muted text-muted-foreground hover:text-foreground cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <StudioQualifications
              facultyOptions={facultyList.map((f) => ({ id: Number(f.id), name: String(f.name || ''), department: f.department }))}
              subjectOptions={subjectList.map((s) => ({ code: String(s.code || ''), name: s.name }))}
            />
          </div>
        </div>
      )}
    </div>
  );
};
