'use client';
import { authenticatedFetch } from '@/lib/auth';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { animate, motion, useReducedMotion } from 'motion/react';
import {
  Area,
  AreaChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
} from 'recharts';
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Building2,
  Calendar,
  CheckCircle2,
  Clock,
  GraduationCap,
  LoaderCircle,
  Radio,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Users,
} from 'lucide-react';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { formatApiResponseError, formatVersionCalendarError } from '@/lib/api-errors';
import { sortVersionsByOrder, pickDefaultVersion } from '@/lib/versionSort';
import { VfstrLogo } from '@/components/ui/VfstrLogo';
import { MasterReadinessCounts } from '@/components/dashboard/MasterReadinessCounts';
import { getActiveVersion, saveActiveVersion } from '@/lib/persistence';
import { motionTokens, springs, staggerContainer, staggerItem } from '@/lib/motion-tokens';
import type { MasterReadiness, Room, Section } from '@/lib/types';

const STRIPE_CARD =
  'rounded-2xl border border-[#e3e8ee] bg-white shadow-[0_13px_27px_-5px_rgba(50,50,93,0.08),0_8px_16px_-8px_rgba(0,0,0,0.05)] dark:border-[#23252a] dark:bg-[#0f1011]';

type VersionRecord = {
  id: number;
  version_label?: string;
  created_at_ist?: string;
  effective_date?: string;
  is_active?: boolean;
  is_current?: boolean;
};

type DashboardMetrics = {
  total_sections?: number;
  total_faculty?: number;
  total_rooms?: number;
  total_subjects?: number;
  total_students?: number;
  rooms_by_type?: Record<string, number>;
};

type ValidationReport = {
  version_id: number;
  version_label?: string;
  hard_violations: number;
  room_clashes: number;
  faculty_clashes: number;
  status: 'VALID' | 'NEEDS_FIX' | 'EMPTY' | string;
};

type ScheduleEntry = {
  section_id?: number;
  section?: string;
  day: string;
  period: number;
  room?: string | null;
  subject?: string | null;
  subject_code?: string | null;
  subjectCode?: string | null;
  entry_type?: string | null;
  subject_type?: string | null;
  subjectType?: string | null;
  type?: string | null;
  faculty?: string[] | string | null;
  faculty_ids?: Array<number | string> | null;
  span_periods?: number;
};

type RoomLoad = {
  code: string;
  periods: number;
};

type ScheduleOverview = {
  assignments: number;
  activeSections: number;
  representedSections: number;
  missingRooms: number;
  missingFaculty: number;
  unknownRooms: number;
  unavailableRooms: number;
  overCapacity: number;
  bookedRoomPeriods: number;
  physicalRooms: number;
  excludedGridEntries: number;
  heatmap: Record<string, number[]>;
  busiestRooms: RoomLoad[];
};

type SystemEvent = {
  id: string;
  category: string;
  title: string;
  description: string;
  timestamp: string;
  type: string;
  link: string;
};

type LoadState = 'loading' | 'ready' | 'error';

type DashboardSummary = {
  version: { id: number; publication_status: string; can_publish: boolean; publish_block_reasons: string[] } | null;
  curriculum: { status: string; required_periods?: number; valid_covered_periods?: number; missing_periods?: number; unmapped_periods?: number; incomplete_sections?: number; section_findings?: Array<{ section_name: string; missing_periods: number }> };
  source_as_of: string | null;
};

type RecentJob = {
  run_id: string;
  request_kind: string;
  status: string;
  dispatch_status: string;
  committed_version_id: number | null;
  created_at: string;
};

function isDashboardSummary(value: unknown): value is DashboardSummary {
  if (!value || typeof value !== 'object') return false;
  const data = value as Record<string, unknown>;
  const curriculum = data.curriculum as Record<string, unknown> | undefined;
  const version = data.version as Record<string, unknown> | null | undefined;
  if (!curriculum || typeof curriculum !== 'object' || typeof curriculum.status !== 'string') return false;
  if (curriculum.status === 'MEASURED' && !['required_periods', 'valid_covered_periods', 'missing_periods', 'unmapped_periods', 'incomplete_sections']
    .every((key) => typeof curriculum[key] === 'number' && Number.isFinite(curriculum[key]) && Number(curriculum[key]) >= 0)) return false;
  return version === null || Boolean(version && typeof version === 'object'
    && typeof version.id === 'number' && typeof version.publication_status === 'string'
    && typeof version.can_publish === 'boolean' && Array.isArray(version.publish_block_reasons)
    && version.publish_block_reasons.every((reason) => typeof reason === 'string'));
}

function isRecentJob(value: unknown): value is RecentJob {
  if (!value || typeof value !== 'object') return false;
  const job = value as Record<string, unknown>;
  return typeof job.run_id === 'string' && typeof job.status === 'string'
    && typeof job.request_kind === 'string' && typeof job.dispatch_status === 'string'
    && typeof job.created_at === 'string';
}

function isVersionRecord(value: unknown): value is VersionRecord {
  if (!value || typeof value !== 'object') return false;
  const record = value as Record<string, unknown>;
  return typeof record.id === 'number';
}

function isDashboardMetrics(value: unknown): value is DashboardMetrics {
  if (!value || typeof value !== 'object') return false;
  const metrics = value as Record<string, unknown>;
  const roomsByType = metrics.rooms_by_type;
  return ['total_sections', 'total_faculty', 'total_rooms', 'total_subjects', 'total_students']
    .every((key) => typeof metrics[key] === 'number')
    && Boolean(roomsByType && typeof roomsByType === 'object' && !Array.isArray(roomsByType)
      && Object.values(roomsByType).every((count) => typeof count === 'number'));
}

function isValidationReport(value: unknown): value is ValidationReport {
  if (!value || typeof value !== 'object') return false;
  const report = value as Record<string, unknown>;
  return typeof report.version_id === 'number'
    && typeof report.hard_violations === 'number'
    && typeof report.room_clashes === 'number'
    && typeof report.faculty_clashes === 'number'
    && typeof report.status === 'string';
}

function isSection(value: unknown): value is Section {
  if (!value || typeof value !== 'object') return false;
  const section = value as Record<string, unknown>;
  return typeof section.id === 'number'
    && typeof section.name === 'string'
    && typeof section.strength === 'number';
}

function isRoom(value: unknown): value is Room {
  if (!value || typeof value !== 'object') return false;
  const room = value as Record<string, unknown>;
  return typeof room.id === 'number'
    && typeof room.code === 'string'
    && typeof room.capacity === 'number'
    && typeof room.is_available === 'boolean';
}

function isScheduleEntry(value: unknown): value is ScheduleEntry {
  if (!value || typeof value !== 'object') return false;
  const entry = value as Record<string, unknown>;
  return typeof entry.day === 'string'
    && typeof entry.period === 'number' && Number.isFinite(entry.period) && Number.isInteger(entry.period) && entry.period > 0
    && (typeof entry.section_id === 'number' || typeof entry.section === 'string');
}

function isSystemEvent(value: unknown): value is SystemEvent {
  if (!value || typeof value !== 'object') return false;
  const event = value as Record<string, unknown>;
  return typeof event.id === 'string'
    && typeof event.category === 'string'
    && typeof event.title === 'string'
    && typeof event.description === 'string'
    && typeof event.timestamp === 'string'
    && typeof event.type === 'string'
    && typeof event.link === 'string';
}

function hasFaculty(entry: ScheduleEntry): boolean {
  const hasNames = Array.isArray(entry.faculty)
    ? entry.faculty.some((name) => typeof name === 'string' && name.trim().length > 0)
    : typeof entry.faculty === 'string' && entry.faculty.trim().length > 0;
  return hasNames || Boolean(entry.faculty_ids?.length);
}

function isSelfDirectedEntry(entry: ScheduleEntry): boolean {
  const rawType = String(
    entry.entry_type || entry.subject_type || entry.subjectType || entry.type || ''
  ).trim().toUpperCase();
  const rawSub = String(
    entry.subjectCode || entry.subject_code || entry.subject || ''
  ).trim().toUpperCase();
  const selfTypes = new Set(['LIBRARY', 'SL', 'EL', 'SL_EL', 'COUNSELLING', 'COUNSEL', 'MENTORING', 'IIC', 'CRT', 'VIRTUAL']);
  if (selfTypes.has(rawType)) return true;
  return rawSub === 'LIBRARY' || rawSub.includes('COUNSELL') || rawSub.includes('MENTOR') || rawSub.includes('SL/EL');
}

function normalizeRoomKey(code: string): string {
  return code.trim().toUpperCase().replace(/[\s-]+/g, '');
}

function calculateScheduleOverview(entries: ScheduleEntry[], sections: Section[], rooms: Room[]): ScheduleOverview {
  const activeSections = sections.filter((section) => section.is_active !== false);
  const sectionById = new Map(activeSections.map((section) => [section.id, section]));
  const sectionByName = new Map(activeSections.map((section) => [section.name.trim().toUpperCase(), section]));
  const roomByCode = new Map<string, Room>();
  for (const room of rooms) {
    roomByCode.set(room.code.trim().toUpperCase(), room);
    roomByCode.set(normalizeRoomKey(room.code), room);
  }
  const physicalRooms = rooms.filter((room) =>
    !(room.room_type || room.type || '').toLowerCase().includes('virtual') && room.is_available === true,
  );
  const physicalRoomCodes = new Set(physicalRooms.map((room) => normalizeRoomKey(room.code)));
  const represented = new Set<number>();
  const roomSlots = new Set<string>();
  const slotsByRoom = new Map<string, Set<string>>();
  const slotRoomsByDay = new Map<string, Set<string>>();
  let missingRooms = 0;
  let missingFaculty = 0;
  let unknownRooms = 0;
  let unavailableRooms = 0;
  let overCapacity = 0;
  let excludedGridEntries = 0;
  const explicitCoordinates = new Set(entries.map((entry) => {
    const sectionKey = String(entry.section_id ?? entry.section ?? '').trim().toUpperCase();
    const subjectKey = String(entry.subject_code ?? entry.subjectCode ?? entry.subject ?? '').trim().toUpperCase();
    return `${sectionKey}|${subjectKey}|${entry.day.trim().slice(0, 3).toUpperCase()}|${entry.period}`;
  }));

  for (const entry of entries) {
    const roomCode = typeof entry.room === 'string' ? entry.room.trim().toUpperCase() : '';
    const normRoomCode = normalizeRoomKey(roomCode);
    const selfDirected = isSelfDirectedEntry(entry);
    const section = typeof entry.section_id === 'number'
      ? sectionById.get(entry.section_id)
      : sectionByName.get((entry.section || '').trim().toUpperCase());
    if (section) represented.add(section.id);
    if (!selfDirected) {
      if (!roomCode) missingRooms += 1;
      if (!hasFaculty(entry)) missingFaculty += 1;
    }

    const room = roomByCode.get(roomCode) || roomByCode.get(normRoomCode);
    if (room && section && room.capacity > 0 && section.strength > room.capacity) overCapacity += 1;
    if (roomCode && !selfDirected && !room) unknownRooms += 1;
    if (room?.is_available === false && !(room.room_type || room.type || '').toLowerCase().includes('virtual')) unavailableRooms += 1;
    if (!room || !physicalRoomCodes.has(normRoomCode)) continue;

    const day = entry.day.trim().slice(0, 3).toUpperCase();
    const firstPeriod = entry.period;
    const span = entry.span_periods ?? 1;
    if (!['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'].includes(day)
      || firstPeriod > 8 || !Number.isInteger(span) || span < 1 || span > 2) {
      excludedGridEntries += 1;
      continue;
    }
    const sectionKey = String(entry.section_id ?? entry.section ?? '').trim().toUpperCase();
    const subjectKey = String(entry.subject_code ?? entry.subjectCode ?? entry.subject ?? '').trim().toUpperCase();
    const hasProjectedSibling = span === 2 && subjectKey.length > 0 && [firstPeriod - 1, firstPeriod + 1]
      .some((period) => explicitCoordinates.has(`${sectionKey}|${subjectKey}|${day}|${period}`));
    if (!hasProjectedSibling && firstPeriod + span - 1 > 8) {
      excludedGridEntries += 1;
      continue;
    }
    const roomKey = room.code.trim().toUpperCase();
    for (let period = firstPeriod; period < firstPeriod + (hasProjectedSibling ? 1 : span); period += 1) {
      const timeKey = `${day}-${period}`;
      const roomSlotKey = `${roomKey}-${timeKey}`;
      roomSlots.add(roomSlotKey);
      const roomTimes = slotsByRoom.get(roomKey) || new Set<string>();
      roomTimes.add(timeKey);
      slotsByRoom.set(roomKey, roomTimes);
      const bookedRooms = slotRoomsByDay.get(timeKey) || new Set<string>();
      bookedRooms.add(roomKey);
      slotRoomsByDay.set(timeKey, bookedRooms);
    }
  }

  const days = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
  const heatmap: Record<string, number[]> = {};
  for (const day of days) {
    heatmap[day] = Array.from({ length: 8 }, (_, index) => slotRoomsByDay.get(`${day}-${index + 1}`)?.size || 0);
  }

  const busiestRooms = Array.from(slotsByRoom.entries())
    .map(([code, bookedPeriods]) => ({ code, periods: bookedPeriods.size }))
    .sort((a, b) => b.periods - a.periods || a.code.localeCompare(b.code))
    .slice(0, 3);

  return {
    assignments: entries.length,
    activeSections: activeSections.length,
    representedSections: represented.size,
    missingRooms,
    missingFaculty,
    unknownRooms,
    unavailableRooms,
    overCapacity,
    bookedRoomPeriods: roomSlots.size,
    physicalRooms: physicalRooms.length,
    excludedGridEntries,
    heatmap,
    busiestRooms,
  };
}

function versionLabel(version: VersionRecord): string {
  return version.version_label || `Version #${version.id}`;
}

function formatJobTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(undefined, {
    day: '2-digit',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
  }).format(date);
}

function AnimatedNumber({ value }: { value: number }) {
  const reduceMotion = useReducedMotion();
  const [display, setDisplay] = useState(value);
  const prevRef = useRef(value);

  useEffect(() => {
    if (reduceMotion) {
      setDisplay(value);
      prevRef.current = value;
      return;
    }
    const from = prevRef.current;
    prevRef.current = value;
    const controls = animate(from, value, {
      duration: 0.55,
      ease: [0.22, 1, 0.36, 1],
      onUpdate: (latest) => setDisplay(Math.round(latest)),
    });
    return () => controls.stop();
  }, [value, reduceMotion]);

  return <>{display.toLocaleString()}</>;
}

export default function DashboardPage() {
  const reduceMotion = useReducedMotion();
  const [mounted, setMounted] = useState(false);
  useEffect(() => {
    setMounted(true);
  }, []);
  const [versions, setVersions] = useState<VersionRecord[]>([]);
  const [versionsState, setVersionsState] = useState<LoadState>('loading');
  const [selectedVersion, setSelectedVersion] = useState<number | null>(null);
  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null);
  const [metricsState, setMetricsState] = useState<LoadState>('loading');
  const [validation, setValidation] = useState<ValidationReport | null>(null);
  const [validationState, setValidationState] = useState<LoadState>('loading');
  const [scheduleOverview, setScheduleOverview] = useState<ScheduleOverview | null>(null);
  const [scheduleOverviewState, setScheduleOverviewState] = useState<LoadState>('loading');
  const [pendingSubstitutions, setPendingSubstitutions] = useState<number | null>(null);
  const [pendingSubstitutionsState, setPendingSubstitutionsState] = useState<LoadState>('loading');
  const [systemEvents, setSystemEvents] = useState<SystemEvent[]>([]);
  const [systemEventsState, setSystemEventsState] = useState<LoadState>('loading');
  const [scheduleOverviewRetry, setScheduleOverviewRetry] = useState(0);
  const [validationRetry, setValidationRetry] = useState(0);
  const [versionsRetry, setVersionsRetry] = useState(0);
  const [metricsRetry, setMetricsRetry] = useState(0);
  const [eventsRetry, setEventsRetry] = useState(0);
  const [readiness, setReadiness] = useState<MasterReadiness | null>(null);
  const [readinessState, setReadinessState] = useState<LoadState>('loading');
  const [readinessRetry, setReadinessRetry] = useState(0);
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [summaryState, setSummaryState] = useState<LoadState>('loading');
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [summaryRetry, setSummaryRetry] = useState(0);
  const [recentJobs, setRecentJobs] = useState<RecentJob[]>([]);
  const [jobsState, setJobsState] = useState<LoadState>('loading');
  const [jobsRetry, setJobsRetry] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setJobsState('loading');
    authenticatedFetch(`${getApiBaseUrl()}/api/v1/solve/jobs/recent?limit=5`)
      .then(async (response) => {
        if (!response.ok) throw new Error('Recent jobs unavailable');
        const payload: unknown = await response.json();
        if (!payload || typeof payload !== 'object' || !Array.isArray((payload as Record<string, unknown>).items)) throw new Error('Invalid jobs response');
        const items = (payload as { items: unknown[] }).items;
        if (!items.every(isRecentJob)) throw new Error('Invalid job item');
        return items;
      })
      .then((jobs) => { if (!cancelled) { setRecentJobs(jobs); setJobsState('ready'); } })
      .catch(() => { if (!cancelled) setJobsState('error'); });
    return () => { cancelled = true; };
  }, [jobsRetry]);

  useEffect(() => {
    if (jobsState !== 'ready' || !recentJobs.some((job) => ['queued', 'running', 'candidate', 'validating'].includes(job.status))) return;
    const timer = window.setTimeout(() => setJobsRetry((value) => value + 1), 15000);
    return () => window.clearTimeout(timer);
  }, [jobsState, recentJobs]);

  useEffect(() => {
    if (!selectedVersion) {
      setSummary(null);
      setSummaryError(null);
      setSummaryState(versionsState === 'error' ? 'error' : 'ready');
      return;
    }
    let cancelled = false;
    setSummary(null);
    setSummaryError(null);
    setSummaryState('loading');
    authenticatedFetch(`${getApiBaseUrl()}/api/v1/dashboard/summary?version_id=${selectedVersion}`)
      .then(async (response) => {
        if (!response.ok) {
          const detail = await formatApiResponseError(response, 'Dashboard coverage could not be loaded.');
          throw new Error(formatVersionCalendarError(detail, 'dashboard coverage'));
        }
        return response.json() as Promise<unknown>;
      })
      .then((payload) => {
        if (cancelled) return;
        if (!isDashboardSummary(payload) || payload.version?.id !== selectedVersion) throw new Error('Invalid dashboard summary');
        setSummary(payload);
        setSummaryState('ready');
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setSummaryError(error instanceof Error ? error.message : 'Dashboard coverage could not be loaded.');
        setSummaryState('error');
      });
    return () => { cancelled = true; };
  }, [selectedVersion, versionsState, summaryRetry]);

  useEffect(() => {
    let cancelled = false;
    setReadinessState('loading');
    authenticatedFetch(`${getApiBaseUrl()}/api/v1/configure/readiness`)
      .then(async (response) => {
        if (!response.ok) throw new Error('Master-data readiness unavailable');
        const payload: unknown = await response.json();
        if (!payload || typeof payload !== 'object' || !Array.isArray((payload as Record<string, unknown>).issues)
          || !(payload as { issues: unknown[] }).issues.every((issue) => issue && typeof issue === 'object'
            && typeof (issue as Record<string, unknown>).code === 'string'
            && typeof (issue as Record<string, unknown>).message === 'string')) {
          throw new Error('Unexpected readiness response');
        }
        return payload as MasterReadiness;
      })
      .then((payload) => {
        if (!cancelled) { setReadiness(payload); setReadinessState('ready'); }
      })
      .catch(() => {
        if (!cancelled) { setReadiness(null); setReadinessState('error'); }
      });
    return () => { cancelled = true; };
  }, [readinessRetry]);

  useEffect(() => {
    let cancelled = false;
    const apiBase = getApiBaseUrl();

    setMetricsState('loading');
    authenticatedFetch(`${apiBase}/api/v1/telemetry/metrics`)
      .then(async (response) => {
        if (!response.ok) throw new Error('Unable to load dashboard metrics');
        return response.json() as Promise<unknown>;
      })
      .then((payload: unknown) => {
        if (cancelled) return;
        if (!payload || typeof payload !== 'object') throw new Error('Dashboard metrics are unavailable');
        const data = payload as { database?: unknown };
        if (!isDashboardMetrics(data.database)) throw new Error('Dashboard metrics are unavailable');
        setMetrics(data.database);
        setMetricsState('ready');
      })
      .catch(() => {
        if (!cancelled) setMetricsState('error');
      });

    return () => {
      cancelled = true;
    };
  }, [metricsRetry]);

  useEffect(() => {
    let cancelled = false;
    setVersionsState('loading');

    timetableApi.getVersions()
      .then((response) => {
        if (cancelled) return;
        const records: VersionRecord[] = sortVersionsByOrder(
          Array.isArray(response.data) ? response.data.filter(isVersionRecord) : []
        );
        setVersions(records);
        setVersionsState('ready');

        if (records.length > 0) {
          const saved = getActiveVersion();
          const savedVersion = saved ? records.find((version) => String(version.id) === String(saved)) : undefined;
          const activeVersion = pickDefaultVersion(records);
          const selected = savedVersion || activeVersion || records[0];
          setSelectedVersion(selected.id);
          saveActiveVersion(
            selected.id,
            'version_id',
            versionLabel(selected),
            selected.created_at_ist || undefined,
          );
        } else {
          setSelectedVersion(null);
          setValidation(null);
          setValidationState('ready');
          setScheduleOverview(null);
          setScheduleOverviewState('ready');
        }
      })
      .catch(() => {
        if (!cancelled) {
          setVersionsState('error');
          setValidationState('error');
          setScheduleOverviewState('error');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [versionsRetry]);

  useEffect(() => {
    if (!selectedVersion) return;
    let cancelled = false;
    const apiBase = getApiBaseUrl();

    setValidation(null);
    setValidationState('loading');
    authenticatedFetch(`${apiBase}/api/v1/validate/report/${selectedVersion}`)
      .then(async (response) => {
        if (!response.ok) throw new Error('Validation report could not be loaded');
        return response.json() as Promise<unknown>;
      })
      .then((data: unknown) => {
        if (cancelled) return;
        if (!isValidationReport(data)) throw new Error('Validation report has an unexpected format');
        setValidation(data);
        setValidationState('ready');
      })
      .catch(() => {
        if (!cancelled) {
          setValidation(null);
          setValidationState('error');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [selectedVersion, validationRetry]);

  useEffect(() => {
    if (!selectedVersion) return;
    let cancelled = false;
    setScheduleOverview(null);
    setScheduleOverviewState('loading');

    Promise.all([
      timetableApi.getTimetable(selectedVersion, 'ALL'),
      timetableApi.getSections(selectedVersion),
      timetableApi.getRooms(selectedVersion),
    ])
      .then(([timetableResponse, sectionsResponse, roomsResponse]) => {
        if (cancelled) return;
        const timetablePayload: unknown = timetableResponse.data;
        const sectionsPayload: unknown = sectionsResponse.data;
        const roomsPayload: unknown = roomsResponse.data;
        if (!timetablePayload || typeof timetablePayload !== 'object'
          || !sectionsPayload || typeof sectionsPayload !== 'object'
          || !Array.isArray(roomsPayload)) {
          throw new Error('Schedule data is incomplete');
        }

        const rawEntries = (timetablePayload as { entries?: unknown }).entries;
        const rawSections = (sectionsPayload as { items?: unknown }).items;
        if (!Array.isArray(rawEntries) || !rawEntries.every(isScheduleEntry)
          || !Array.isArray(rawSections) || !rawSections.every(isSection)
          || !roomsPayload.every(isRoom)) {
          throw new Error('Schedule data has an unexpected format');
        }

        setScheduleOverview(calculateScheduleOverview(rawEntries, rawSections, roomsPayload));
        setScheduleOverviewState('ready');
      })
      .catch(() => {
        if (!cancelled) {
          setScheduleOverview(null);
          setScheduleOverviewState('error');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [selectedVersion, scheduleOverviewRetry]);

  useEffect(() => {
    let cancelled = false;
    const apiBase = getApiBaseUrl();

    authenticatedFetch(`${apiBase}/api/v1/agent/substitute/pending-requests`)
      .then(async (response) => {
        if (!response.ok) throw new Error('Substitution queue could not be loaded');
        return response.json() as Promise<unknown>;
      })
      .then((payload: unknown) => {
        if (cancelled) return;
        if (!payload || typeof payload !== 'object'
          || typeof (payload as { total_pending?: unknown }).total_pending !== 'number') {
          throw new Error('Substitution queue has an unexpected format');
        }
        setPendingSubstitutions((payload as { total_pending: number }).total_pending);
        setPendingSubstitutionsState('ready');
      })
      .catch(() => {
        if (!cancelled) setPendingSubstitutionsState('error');
      });

    authenticatedFetch(`${apiBase}/api/v1/telemetry/events`)
      .then(async (response) => {
        if (!response.ok) throw new Error('Activity feed could not be loaded');
        return response.json() as Promise<unknown>;
      })
      .then((payload: unknown) => {
        if (cancelled) return;
        if (!Array.isArray(payload)) throw new Error('Activity feed has an unexpected format');
        const events = payload.filter(isSystemEvent)
          .filter((event) => event.link.startsWith('/') && !event.link.startsWith('//'))
          .slice(0, 4);
        setSystemEvents(events);
        setSystemEventsState('ready');
      })
      .catch(() => {
        if (!cancelled) setSystemEventsState('error');
      });

    return () => {
      cancelled = true;
    };
  }, [eventsRetry]);

  const roomTypes = metrics?.rooms_by_type || {};
  const virtualRooms = roomTypes.virtual_room || 0;
  const knownRoomCount = (roomTypes.classroom || 0)
    + (roomTypes.computer_lab || 0)
    + (roomTypes.gpu_lab || 0)
    + (roomTypes.project_room || 0)
    + virtualRooms;
  const otherRooms = Math.max((metrics?.total_rooms || 0) - knownRoomCount, 0);
  const physicalRoomRecords = Math.max((metrics?.total_rooms || 0) - virtualRooms, 0);
  const selectedVersionRecord = versions.find((version) => version.id === selectedVersion);
  const selectedLabel = selectedVersionRecord ? versionLabel(selectedVersionRecord) : 'No version selected';
  const noClashes = validation?.hard_violations === 0
    && validation?.room_clashes === 0
    && validation?.faculty_clashes === 0;
  const emptySchedule = validation?.status === 'EMPTY';

  function chooseVersion(id: number) {
    const version = versions.find((item) => item.id === id);
    setSelectedVersion(id);
    if (version) {
      saveActiveVersion(id, 'version_id', versionLabel(version), version.created_at_ist || undefined);
    }
  }

  const hasRoomOrFacultyClashes = (validation?.room_clashes ?? 0) > 0 || (validation?.faculty_clashes ?? 0) > 0;
  const hasHardViolationsOnly = !hasRoomOrFacultyClashes && (validation?.hard_violations ?? 0) > 0;

  return (
    <div className="w-full min-w-0 max-w-full space-y-5 pb-10">
      {/* Stripe-Inspired Command Header with Atmospheric Gradient Mesh */}
      <motion.header
        initial={reduceMotion ? false : { opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: motionTokens.duration.normal, ease: motionTokens.easing.smooth }}
        className="relative overflow-hidden rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_13px_27px_-5px_rgba(50,50,93,0.08),0_8px_16px_-8px_rgba(0,0,0,0.06)] dark:border-slate-800 dark:bg-slate-900 sm:p-5 lg:flex lg:items-center lg:justify-between lg:gap-4"
      >
        <div
          className="pointer-events-none absolute inset-0 opacity-75 dark:opacity-25"
          style={{
            background:
              'radial-gradient(600px circle at 0% 0%, rgba(83, 58, 253, 0.10), transparent 60%), radial-gradient(480px circle at 85% 20%, rgba(0, 212, 182, 0.10), transparent 55%), radial-gradient(400px circle at 50% 100%, rgba(249, 107, 238, 0.08), transparent 60%)',
          }}
          aria-hidden="true"
        />
        <div className="relative z-10 flex min-w-0 items-start gap-3.5">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[#0d253d] p-1.5 shadow-sm ring-1 ring-[#533afd]/20">
            <VfstrLogo className="h-7 w-7" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-bold tracking-tight text-[#0d253d] dark:text-white sm:text-2xl">
                Department Operations Overview
              </h1>
              <span className="relative flex h-2.5 w-2.5 shrink-0" title="Live operations telemetry">
                <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#00d4b6] opacity-75" />
                <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-[#00d4b6]" />
              </span>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[#64748d] dark:text-slate-400">
              <span><strong className="font-semibold tabular-nums text-[#0d253d] dark:text-slate-200">{metricValue(metricsState, metrics?.total_students)}</strong> students</span>
              <span aria-hidden="true">·</span>
              <span><strong className="font-semibold tabular-nums text-[#0d253d] dark:text-slate-200">{metricValue(metricsState, metrics?.total_faculty)}</strong> faculty</span>
              <span aria-hidden="true">·</span>
              <span><strong className="font-semibold tabular-nums text-[#0d253d] dark:text-slate-200">{metricValue(metricsState, metrics?.total_sections)}</strong> sections</span>
              <span aria-hidden="true">·</span>
              <span><strong className="font-semibold tabular-nums text-[#0d253d] dark:text-slate-200">{metricValue(metricsState, physicalRoomRecords)}</strong> physical rooms</span>
            </div>
          </div>
        </div>

        <div className="relative z-10 mt-4 flex flex-wrap items-center gap-2 lg:mt-0 lg:shrink-0">
          <label htmlFor="dashboard-version" className="sr-only">Schedule version</label>
          <select
            id="dashboard-version"
            name="version_id"
            value={selectedVersion ?? ''}
            onChange={(event) => chooseVersion(Number(event.target.value))}
            disabled={versions.length === 0}
            className="h-9 min-w-0 rounded-full border border-[#e3e8ee] bg-white px-3.5 text-xs font-semibold text-[#0d253d] shadow-sm outline-none transition focus-visible:ring-2 focus-visible:ring-[#533afd] disabled:opacity-60 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 sm:min-w-56"
          >
            {versions.length === 0 && (
              <option value="">
                {versionsState === 'loading' ? 'Loading versions…' : versionsState === 'error' ? 'Could not load versions' : 'No versions available'}
              </option>
            )}
            {versions.map((version) => {
              const date = version.created_at_ist || version.effective_date;
              const active = version.is_active || version.is_current;
              return (
                <option key={version.id} value={version.id}>
                  {versionLabel(version)}{active ? ' · Active' : ''}{date ? ` · ${date}` : ''}
                </option>
              );
            })}
          </select>
          <Link
            href={selectedVersion ? `/schedule?version_id=${selectedVersion}` : '/schedule'}
            className="inline-flex h-9 cursor-pointer items-center justify-center gap-1.5 whitespace-nowrap rounded-full border border-[#e3e8ee] bg-white px-4 text-xs font-semibold text-[#533afd] shadow-sm transition-all hover:border-[#533afd]/40 hover:bg-[#f6f9fc] active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:border-slate-700 dark:bg-slate-800 dark:text-indigo-300 dark:hover:bg-slate-700"
          >
            Open Workbench <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
          </Link>
          <Link
            href="/ai-scheduler"
            className="inline-flex h-9 cursor-pointer items-center justify-center gap-1.5 whitespace-nowrap rounded-full bg-[#533afd] px-4 text-xs font-semibold text-white shadow-sm shadow-[#533afd]/30 transition-all hover:bg-[#4434d4] active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
          >
            <Sparkles aria-hidden="true" className="h-3.5 w-3.5" /> Generate Schedule
          </Link>
        </div>
      </motion.header>

      {/* 5-Metric KPI Strip */}
      <motion.section
        aria-label="Selected timetable metrics"
        variants={staggerContainer}
        initial={reduceMotion ? false : 'hidden'}
        animate="visible"
        className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5"
      >
        <StatCard
          label="Schedule rows"
          value={scheduleMetric(scheduleOverviewState, scheduleOverview?.assignments)}
          numericValue={scheduleOverviewState === 'ready' ? scheduleOverview?.assignments : undefined}
          detail={selectedVersion ? `Assignments in ${selectedLabel}` : 'Selected timetable assignments'}
          accent="blue"
          icon={<Calendar aria-hidden="true" className="h-4 w-4 text-blue-600 dark:text-blue-400" />}
        />
        <StatCard
          label="Sections represented"
          value={scheduleOverviewState === 'ready' && scheduleOverview
            ? `${scheduleOverview.representedSections} / ${scheduleOverview.activeSections}`
            : scheduleOverviewState === 'loading' ? '…' : '—'}
          detail="At least one scheduled assignment"
          accent="indigo"
          icon={<Users aria-hidden="true" className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />}
        />
        <StatCard
          label="Missing room"
          value={scheduleMetric(scheduleOverviewState, scheduleOverview?.missingRooms)}
          numericValue={scheduleOverviewState === 'ready' ? scheduleOverview?.missingRooms : undefined}
          detail="Teaching rows without a room"
          accent="amber"
          tone={(scheduleOverview?.missingRooms ?? 0) > 0 ? 'warning' : 'neutral'}
          icon={<Building2 aria-hidden="true" className="h-4 w-4 text-amber-600 dark:text-amber-400" />}
        />
        <StatCard
          label="Missing faculty"
          value={scheduleMetric(scheduleOverviewState, scheduleOverview?.missingFaculty)}
          numericValue={scheduleOverviewState === 'ready' ? scheduleOverview?.missingFaculty : undefined}
          detail="Teaching rows without faculty"
          accent="rose"
          tone={(scheduleOverview?.missingFaculty ?? 0) > 0 ? 'danger' : 'neutral'}
          icon={<GraduationCap aria-hidden="true" className="h-4 w-4 text-rose-600 dark:text-rose-400" />}
        />
        <StatCard
          label="Booked room-periods"
          value={scheduleOverviewState === 'ready' && scheduleOverview
            ? scheduleOverview.bookedRoomPeriods.toLocaleString()
            : scheduleOverviewState === 'loading' ? '…' : '—'}
          numericValue={scheduleOverviewState === 'ready' ? scheduleOverview?.bookedRoomPeriods : undefined}
          detail="Physical-room slots in weekly grid"
          accent="emerald"
          icon={<Building2 aria-hidden="true" className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />}
        />
      </motion.section>

      {/* Row 1: Stripe Dark Focal Release Card (60%) + Needs Attention & Venues (40%) */}
      <motion.div
        initial={reduceMotion ? false : { opacity: 0, y: 14 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.36, delay: 0.08, ease: motionTokens.easing.smooth }}
        className="grid gap-4 lg:grid-cols-12"
      >
        <section
          aria-labelledby="dashboard-coverage-title"
          className="flex flex-col justify-between overflow-hidden rounded-2xl border border-[#e3e8ee] bg-white shadow-[0_13px_27px_-5px_rgba(50,50,93,0.10),0_8px_16px_-8px_rgba(0,0,0,0.06)] dark:border-slate-800 dark:bg-slate-900 lg:col-span-7"
        >
          {/* Top Half: Stripe Deep-Navy Focal Curriculum Coverage + Radial Donut */}
          <div className="relative overflow-hidden bg-gradient-to-br from-[#0d253d] via-[#1c1e54] to-[#2e2b8c] p-5 text-white">
            <div
              className="pointer-events-none absolute -right-12 -top-12 h-48 w-48 rounded-full bg-[#533afd]/30 blur-3xl"
              aria-hidden="true"
            />
            <div className="relative z-10 flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 id="dashboard-coverage-title" className="text-sm font-bold tracking-tight text-white">Curriculum coverage</h2>
                <p className="mt-0.5 text-xs text-slate-300">Exact required periods matched to {selectedLabel}.</p>
              </div>
              {summary?.version && (
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold backdrop-blur-sm ${
                    summary.version.can_publish
                      ? 'border-[#00d4b6]/40 bg-[#00d4b6]/15 text-[#7efce8]'
                      : 'border-amber-400/40 bg-amber-400/15 text-amber-200'
                  }`}
                >
                  {summary.version.can_publish
                    ? <CheckCircle2 aria-hidden="true" className="h-3.5 w-3.5 text-[#00d4b6]" />
                    : <ShieldAlert aria-hidden="true" className="h-3.5 w-3.5 text-amber-300" />}
                  {summary.version.can_publish ? 'Prechecks passed' : 'Publication blocked'}
                </span>
              )}
            </div>

            {summaryState === 'loading' ? (
              <div className="relative z-10 mt-5 flex items-center gap-5" aria-live="polite" aria-label="Checking coverage">
                <div className="h-24 w-24 shrink-0 animate-pulse rounded-full bg-white/10" />
                <div className="flex-1 space-y-2.5">
                  <div className="h-6 w-48 animate-pulse rounded-md bg-white/10" />
                  <div className="h-3 w-full animate-pulse rounded-full bg-white/10" />
                </div>
              </div>
            ) : summaryState === 'error' ? (
              <div className="relative z-10 mt-4">
                <p role="alert" className="text-xs font-medium text-rose-200">{summaryError || 'Coverage could not be loaded.'}</p>
                <button type="button" onClick={() => setSummaryRetry((value) => value + 1)} className="mt-2 rounded-md text-xs font-bold text-[#7efce8] underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white">Retry coverage</button>
              </div>
            ) : summary?.curriculum.status === 'MEASURED' ? (
              (() => {
                const required = Math.max(summary.curriculum.required_periods ?? 0, 1);
                const covered = summary.curriculum.valid_covered_periods ?? 0;
                const missing = summary.curriculum.missing_periods ?? 0;
                const unmapped = summary.curriculum.unmapped_periods ?? 0;
                const pct = Math.min(100, Math.round((covered / required) * 1000) / 10);
                const pieData = [
                  { name: 'Covered', value: covered, color: '#00d4b6' },
                  { name: 'Missing', value: missing, color: '#f5a623' },
                  { name: 'Unmapped', value: unmapped, color: '#ea2261' },
                ].filter((d) => d.value > 0);
                if (pieData.length === 0) pieData.push({ name: 'Empty', value: 1, color: '#334155' });

                return (
                  <div className="relative z-10 mt-4 flex flex-col gap-4 sm:flex-row sm:items-center">
                    {/* Radial Donut Ring */}
                    <div className="relative h-24 w-24 shrink-0">
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie
                            data={pieData}
                            dataKey="value"
                            innerRadius={31}
                            outerRadius={42}
                            startAngle={90}
                            endAngle={-270}
                            stroke="none"
                            isAnimationActive={!reduceMotion}
                          >
                            {pieData.map((entry) => (
                              <Cell key={entry.name} fill={entry.color} />
                            ))}
                          </Pie>
                        </PieChart>
                      </ResponsiveContainer>
                      <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                        <span className="font-mono text-sm font-extrabold tabular-nums text-white">{pct}%</span>
                      </div>
                    </div>

                    <div className="min-w-0 flex-1 space-y-2.5">
                      <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1.5 text-xs">
                        <p>
                          <strong className="text-xl font-bold tracking-tight tabular-nums text-white">
                            <AnimatedNumber value={covered} /> / {(summary.curriculum.required_periods ?? 0).toLocaleString()}
                          </strong>
                          <span className="ml-1.5 text-slate-300">periods covered</span>
                        </p>
                        <p>
                          <strong className="font-bold tabular-nums text-amber-300">{missing.toLocaleString()}</strong>
                          <span className="ml-1 text-slate-300">missing</span>
                        </p>
                        <p>
                          <strong className="font-bold tabular-nums text-rose-300">{unmapped.toLocaleString()}</strong>
                          <span className="ml-1 text-slate-300">unmapped</span>
                        </p>
                        <p>
                          <strong className="font-bold tabular-nums text-white">{summary.curriculum.incomplete_sections}</strong>
                          <span className="ml-1 text-slate-300">incomplete sections</span>
                        </p>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-white/10" aria-hidden="true">
                        <motion.div
                          className="relative h-full origin-left overflow-hidden rounded-full bg-gradient-to-r from-[#00d4b6] via-[#533afd] to-[#f96bee]"
                          initial={reduceMotion ? false : { scaleX: 0 }}
                          animate={{ scaleX: Math.max(pct / 100, 0.01) }}
                          transition={{ duration: motionTokens.duration.slow, ease: motionTokens.easing.smooth }}
                        >
                          {!reduceMotion && pct < 99.9 && (
                            <motion.div
                              className="absolute inset-0 bg-gradient-to-r from-transparent via-white/35 to-transparent"
                              initial={{ x: '-100%' }}
                              animate={{ x: '100%' }}
                              transition={{ repeat: Infinity, duration: 2.2, ease: 'linear', repeatDelay: 1.4 }}
                            />
                          )}
                        </motion.div>
                      </div>
                    </div>
                  </div>
                );
              })()
            ) : (
              <p className="relative z-10 mt-4 text-xs text-slate-300">
                {selectedVersion ? 'Exact coverage is not measured for this version.' : 'Select or create a timetable version to check coverage.'}
              </p>
            )}

            {summaryState === 'ready' && summary?.version && !summary.version.can_publish && (
              <div className="relative z-10 mt-4 flex flex-col justify-between gap-2.5 rounded-xl border border-amber-400/30 bg-amber-400/10 px-3.5 py-2.5 text-xs text-amber-100 backdrop-blur-sm sm:flex-row sm:items-center">
                <p className="leading-relaxed">
                  <strong className="font-bold text-amber-200">Publication blocked:</strong>{' '}
                  {summary.version.publish_block_reasons.join(' ') || 'Readiness checks are incomplete.'}
                </p>
                <Link
                  href="/configure"
                  className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full bg-white px-3 py-1.5 font-bold text-[#0d253d] shadow-sm transition-colors hover:bg-amber-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white"
                >
                  Fix master data <ArrowRight aria-hidden="true" className="h-3 w-3" />
                </Link>
              </div>
            )}
          </div>

          {/* Bottom Half: Schedule Validation */}
          <div className="border-t border-slate-100 p-4 dark:border-slate-800 sm:p-5">
            <div className="mb-3 flex items-center justify-between gap-2">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">Schedule validation</h3>
              <span className="text-[11px] text-slate-500 dark:text-slate-400">Room, faculty &amp; hard constraints</span>
            </div>

            <div aria-live="polite" aria-busy={validationState === 'loading' || versionsState === 'loading'}>
              <div className={`flex items-start gap-3 rounded-xl border p-3 ${
                validationState === 'ready' && !emptySchedule && noClashes
                  ? 'border-emerald-200 bg-emerald-50/70 text-emerald-950 dark:border-emerald-900/70 dark:bg-emerald-950/40 dark:text-emerald-100'
                  : validationState === 'ready' && !emptySchedule
                    ? 'border-amber-200 bg-amber-50/70 text-amber-950 dark:border-amber-900/70 dark:bg-amber-950/40 dark:text-amber-100'
                    : 'border-slate-200 bg-slate-50 text-slate-800 dark:border-slate-700 dark:bg-slate-800/60 dark:text-slate-100'
              }`}>
                <ValidationIcon
                  state={selectedVersion ? validationState : versionsState === 'loading' ? 'loading' : 'error'}
                  hasClashes={!noClashes}
                  empty={emptySchedule}
                />
                <div className="min-w-0 flex-1">
                  <p className="text-xs font-bold">
                    {!selectedVersion && versionsState === 'loading' && 'Loading schedule versions…'}
                    {!selectedVersion && versionsState === 'error' && 'Schedule versions unavailable'}
                    {!selectedVersion && versionsState === 'ready' && 'No schedule versions found'}
                    {selectedVersion && validationState === 'loading' && 'Loading validation report…'}
                    {selectedVersion && validationState === 'error' && 'Validation report unavailable'}
                    {validationState === 'ready' && emptySchedule && 'No timetable entries to validate'}
                    {validationState === 'ready' && !emptySchedule && noClashes && 'No room, faculty, or hard-constraint violations'}
                    {validationState === 'ready' && !emptySchedule && hasRoomOrFacultyClashes && 'Room or faculty clashes found in this version'}
                    {validationState === 'ready' && !emptySchedule && hasHardViolationsOnly && 'Hard constraint violations found (0 room/faculty clashes)'}
                  </p>
                  <p className="mt-0.5 text-[11px] opacity-80">
                    {!selectedVersion && versionsState === 'loading' && 'Loading available timetable versions.'}
                    {!selectedVersion && versionsState === 'error' && 'The version list could not be loaded.'}
                    {!selectedVersion && versionsState === 'ready' && 'Create or import a timetable version to see its clash report.'}
                    {selectedVersion && validationState === 'loading' && `Checking ${selectedLabel}.`}
                    {selectedVersion && validationState === 'error' && `We could not load the report for ${selectedLabel}.`}
                    {validationState === 'ready' && emptySchedule && `${selectedLabel} has no entries, so a zero-clash result cannot be confirmed.`}
                    {validationState === 'ready' && !emptySchedule && `Report for ${validation?.version_label || selectedLabel}.`}
                  </p>
                  {(!selectedVersion && versionsState === 'error' || selectedVersion && validationState === 'error') && (
                    <button
                      type="button"
                      onClick={() => {
                        if (selectedVersion) {
                          setValidationState('loading');
                          setValidationRetry((attempt) => attempt + 1);
                        } else {
                          setVersionsState('loading');
                          setVersionsRetry((attempt) => attempt + 1);
                        }
                      }}
                      className="mt-2 rounded-md text-xs font-bold underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
                    >
                      {selectedVersion ? 'Retry report' : 'Retry versions'}
                    </button>
                  )}
                </div>
              </div>

              <div className="mt-3 grid grid-cols-3 gap-2.5">
                <ClashMetric label="Hard violations" value={validationState === 'ready' && !emptySchedule ? validation?.hard_violations : undefined} />
                <ClashMetric label="Room clashes" value={validationState === 'ready' && !emptySchedule ? validation?.room_clashes : undefined} />
                <ClashMetric label="Faculty clashes" value={validationState === 'ready' && !emptySchedule ? validation?.faculty_clashes : undefined} />
              </div>
            </div>
          </div>
        </section>

        {/* Right (40%): Needs Attention + Venue Inventory */}
        <div className="flex flex-col gap-4 lg:col-span-5">
          <NeedsAttentionCard
            state={scheduleOverviewState}
            overview={scheduleOverview}
            pendingState={pendingSubstitutionsState}
            pendingSubstitutions={pendingSubstitutions}
            versionId={selectedVersion}
            onRetry={() => {
              setScheduleOverviewState('loading');
              setScheduleOverviewRetry((attempt) => attempt + 1);
            }}
          />

          <section className={`${STRIPE_CARD} p-4 sm:p-5`}>
            <div className="mb-3 flex items-center justify-between gap-2 border-b border-[#e3e8ee] pb-2.5 dark:border-slate-800">
              <div className="flex items-center gap-2">
                <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#533afd]/10 text-[#533afd] dark:bg-indigo-950/60 dark:text-indigo-300">
                  <Building2 aria-hidden="true" className="h-3.5 w-3.5" />
                </div>
                <h3 className="text-sm font-bold tracking-tight text-[#0d253d] dark:text-white">Venue inventory</h3>
              </div>
              <Link href="/analytics?tab=space" className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold text-[#533afd] transition-colors hover:bg-[#533afd]/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:text-indigo-300">
                Space analytics <ArrowRight aria-hidden="true" className="h-3 w-3" />
              </Link>
            </div>
            {metricsState === 'loading' ? (
              <div className="grid grid-cols-2 gap-2">
                {[0, 1, 2, 3].map((i) => <div key={i} className="h-5 animate-pulse rounded bg-slate-100 dark:bg-slate-800" />)}
              </div>
            ) : metricsState === 'error' ? (
              <div>
                <p role="alert" className="text-xs text-rose-700 dark:text-rose-300">Venue inventory could not be loaded.</p>
                <button
                  type="button"
                  onClick={() => setMetricsRetry((attempt) => attempt + 1)}
                  className="mt-1.5 rounded-md text-xs font-bold text-[#533afd] underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:text-indigo-300"
                >
                  Retry inventory
                </button>
              </div>
            ) : (
              <dl className="grid grid-cols-2 gap-x-6 gap-y-2.5">
                <InventoryRow label="Classrooms" value={roomTypes.classroom || 0} dot="bg-[#533afd]" />
                <InventoryRow label="Computer labs" value={roomTypes.computer_lab || 0} dot="bg-[#00d4b6]" />
                <InventoryRow label="GPU labs" value={roomTypes.gpu_lab || 0} dot="bg-[#f96bee]" />
                <InventoryRow label="Project rooms" value={roomTypes.project_room || 0} dot="bg-[#f5a623]" />
                {otherRooms > 0 && <InventoryRow label="Other rooms" value={otherRooms} dot="bg-indigo-400" />}
                <InventoryRow label="Virtual rooms" value={virtualRooms} dot="bg-slate-400" />
              </dl>
            )}
          </section>
        </div>
      </motion.div>

      {/* Row 2: Weekly Room Schedule + Master Data Readiness */}
      <motion.section
        aria-label="Weekly room use and master data readiness"
        initial={reduceMotion ? false : { opacity: 0, y: 14 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.36, delay: 0.14, ease: motionTokens.easing.smooth }}
        className="grid gap-4 xl:grid-cols-2"
      >
        <RoomUsageCard state={scheduleOverviewState} overview={scheduleOverview} versionId={selectedVersion} />
        <MasterReadinessCard
          state={readinessState}
          report={readiness}
          onRetry={() => setReadinessRetry((attempt) => attempt + 1)}
        />
      </motion.section>

      {/* Row 3: Recent Generation Jobs + Recent Platform Activity */}
      <motion.div
        initial={reduceMotion ? false : { opacity: 0, y: 14 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.36, delay: 0.20, ease: motionTokens.easing.smooth }}
        className="grid gap-4 xl:grid-cols-2"
      >
        <section aria-labelledby="dashboard-jobs-title" className={`${STRIPE_CARD} p-4 sm:p-5`}>
          <div className="flex items-center justify-between gap-3 border-b border-[#e3e8ee] pb-3 dark:border-slate-800">
            <div>
              <h2 id="dashboard-jobs-title" className="text-sm font-bold tracking-tight text-[#0d253d] dark:text-white">Recent generation jobs</h2>
              <p className="mt-0.5 text-xs text-[#64748d] dark:text-slate-400">Active work first, followed by recent results.</p>
            </div>
            <button
              type="button"
              onClick={() => setJobsRetry((value) => value + 1)}
              disabled={jobsState === 'loading'}
              className="inline-flex min-h-8 items-center gap-1.5 rounded-full border border-[#e3e8ee] bg-[#f6f9fc] px-3 py-1 text-xs font-semibold text-[#533afd] transition-all hover:border-[#533afd]/40 hover:bg-[#533afd]/10 active:scale-[0.98] disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:border-slate-700 dark:bg-slate-800 dark:text-indigo-300"
            >
              <RefreshCw aria-hidden="true" className={`h-3 w-3 ${jobsState === 'loading' ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
          {jobsState === 'loading' && recentJobs.length === 0 ? (
            <div className="mt-3 space-y-2" aria-live="polite" aria-label="Loading jobs">
              {[0, 1, 2].map((row) => (
                <div key={row} className="h-11 animate-pulse rounded-xl bg-slate-100 dark:bg-slate-800" />
              ))}
            </div>
          ) : jobsState === 'error' && recentJobs.length === 0 ? (
            <p role="alert" className="mt-4 text-xs font-medium text-rose-700 dark:text-rose-300">Generation jobs are unavailable.</p>
          ) : recentJobs.length === 0 ? (
            <p className="mt-4 text-xs text-[#64748d] dark:text-slate-400">No recent generation jobs.</p>
          ) : (
            <ul className="mt-2 divide-y divide-[#e3e8ee]/70 dark:divide-slate-800">
              {recentJobs.map((job) => {
                const title = job.request_kind === 'wizard' ? 'Wizard generation' : job.request_kind === 'solve_config' ? 'Configured solve' : 'Generation';
                const statusTone = jobStatusTone(job.status);
                const content = (
                  <div className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-[#533afd]" aria-hidden="true" />
                        <span className="text-xs font-bold text-[#0d253d] dark:text-white">{title}</span>
                        {job.committed_version_id && (
                          <span className="rounded-full bg-[#533afd]/10 px-2 py-0.5 font-mono text-[10px] font-bold tabular-nums text-[#533afd] dark:bg-indigo-950/60 dark:text-indigo-300">
                            #{job.committed_version_id}
                          </span>
                        )}
                      </div>
                      <p className="mt-0.5 flex items-center gap-1.5 pl-3.5 text-[11px] tabular-nums text-[#64748d] dark:text-slate-400">
                        <Clock aria-hidden="true" className="h-3 w-3 shrink-0" />
                        <span>{formatJobTimestamp(job.created_at)}</span>
                        <span aria-hidden="true">·</span>
                        <span>{job.dispatch_status.replaceAll('_', ' ').toLowerCase()}</span>
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold capitalize ${statusTone}`}>
                        {job.status.replaceAll('_', ' ')}
                      </span>
                      {job.committed_version_id && (
                        <ArrowRight aria-hidden="true" className="h-3.5 w-3.5 text-slate-400 transition-transform group-hover:translate-x-0.5 group-hover:text-[#533afd]" />
                      )}
                    </div>
                  </div>
                );

                return (
                  <li key={job.run_id}>
                    {job.committed_version_id ? (
                      <Link
                        href={`/schedule?version_id=${job.committed_version_id}`}
                        className="group block rounded-xl px-2.5 transition-colors hover:bg-[#f6f9fc] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:hover:bg-slate-800/50"
                      >
                        {content}
                      </Link>
                    ) : (
                      <div className="px-2.5">{content}</div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <RecentActivityCard
          state={systemEventsState}
          events={systemEvents}
          onRetry={() => {
            setSystemEventsState('loading');
            setEventsRetry((attempt) => attempt + 1);
          }}
        />
      </motion.div>

      <footer aria-label="Additional dashboard links" className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-[#e3e8ee] pt-3 text-xs font-semibold text-[#64748d] dark:border-slate-800 dark:text-slate-400">
        <span className="font-bold text-[#0d253d] dark:text-slate-200">Quick links:</span>
        <Link href="/analytics" className="inline-flex items-center gap-1.5 transition-colors hover:text-[#533afd] dark:hover:text-indigo-300"><BookOpen aria-hidden="true" className="h-3.5 w-3.5" /> Analytics</Link>
        <Link href="/export" className="inline-flex items-center gap-1.5 transition-colors hover:text-[#533afd] dark:hover:text-indigo-300"><ArrowRight aria-hidden="true" className="h-3.5 w-3.5" /> Exports</Link>
        <Link href="/telemetry" className="inline-flex items-center gap-1.5 transition-colors hover:text-[#533afd] dark:hover:text-indigo-300"><Radio aria-hidden="true" className="h-3.5 w-3.5" /> System telemetry</Link>
      </footer>
    </div>
  );
}

function metricValue(state: LoadState, value: number | undefined): string {
  if (state === 'loading') return '…';
  if (state === 'error' || typeof value !== 'number') return '—';
  return value.toLocaleString();
}

function scheduleMetric(state: LoadState, value: number | undefined): string {
  if (state === 'loading') return '…';
  if (state === 'error' || typeof value !== 'number') return '—';
  return value.toLocaleString();
}

const STAT_ACCENTS = {
  blue: {
    bar: 'from-blue-500 to-indigo-500',
    wash: 'from-blue-50/60 via-white to-white dark:from-blue-950/20 dark:via-slate-900 dark:to-slate-900',
    icon: 'border-blue-100 bg-blue-50/90 dark:border-blue-900/60 dark:bg-blue-950/50',
  },
  indigo: {
    bar: 'from-indigo-500 to-violet-500',
    wash: 'from-indigo-50/60 via-white to-white dark:from-indigo-950/20 dark:via-slate-900 dark:to-slate-900',
    icon: 'border-indigo-100 bg-indigo-50/90 dark:border-indigo-900/60 dark:bg-indigo-950/50',
  },
  amber: {
    bar: 'from-amber-400 to-orange-500',
    wash: 'from-amber-50/60 via-white to-white dark:from-amber-950/20 dark:via-slate-900 dark:to-slate-900',
    icon: 'border-amber-100 bg-amber-50/90 dark:border-amber-900/60 dark:bg-amber-950/50',
  },
  rose: {
    bar: 'from-rose-500 to-pink-500',
    wash: 'from-rose-50/60 via-white to-white dark:from-rose-950/20 dark:via-slate-900 dark:to-slate-900',
    icon: 'border-rose-100 bg-rose-50/90 dark:border-rose-900/60 dark:bg-rose-950/50',
  },
  emerald: {
    bar: 'from-emerald-500 to-teal-500',
    wash: 'from-emerald-50/60 via-white to-white dark:from-emerald-950/20 dark:via-slate-900 dark:to-slate-900',
    icon: 'border-emerald-100 bg-emerald-50/90 dark:border-emerald-900/60 dark:bg-emerald-950/50',
  },
} as const;

function StatCard({
  label,
  value,
  numericValue,
  detail,
  icon,
  accent = 'blue',
  tone = 'neutral',
}: {
  label: string;
  value: string;
  numericValue?: number;
  detail: string;
  icon: React.ReactNode;
  accent?: keyof typeof STAT_ACCENTS;
  tone?: 'neutral' | 'warning' | 'danger';
}) {
  const palette = STAT_ACCENTS[accent];
  const borderAccent = tone === 'danger'
    ? 'border-rose-200/90 dark:border-rose-900/60'
    : tone === 'warning'
      ? 'border-amber-200/90 dark:border-amber-900/60'
      : 'border-slate-200 dark:border-slate-800';
  const valueTone = tone === 'danger'
    ? 'text-rose-700 dark:text-rose-300'
    : tone === 'warning'
      ? 'text-amber-700 dark:text-amber-300'
      : 'text-slate-900 dark:text-white';

  return (
    <motion.article
      variants={staggerItem}
      whileHover={{ y: -3, transition: springs.snappy }}
      className={`relative min-w-0 overflow-hidden rounded-xl border bg-gradient-to-br p-3.5 shadow-sm transition-shadow hover:shadow-md ${palette.wash} ${borderAccent}`}
    >
      <div className={`absolute inset-x-0 top-0 h-0.5 bg-gradient-to-r ${palette.bar}`} aria-hidden="true" />
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">{label}</h2>
        <div className={`rounded-lg border p-1.5 ${palette.icon}`}>{icon}</div>
      </div>
      {value === '…' ? (
        <div className="mt-1.5 h-7 w-20 animate-pulse rounded-md bg-slate-100 dark:bg-slate-800" aria-label={`Loading ${label}`} />
      ) : (
        <div className={`mt-1 text-xl font-extrabold tracking-tight tabular-nums ${valueTone}`}>
          {typeof numericValue === 'number' ? <AnimatedNumber value={numericValue} /> : value}
        </div>
      )}
      <p className="mt-1 break-words text-xs font-medium text-slate-500 dark:text-slate-400">{detail}</p>
    </motion.article>
  );
}

function RoomUsageCard({ state, overview, versionId }: { state: LoadState; overview: ScheduleOverview | null; versionId: number | null }) {
  const days = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
  const periods = [1, 2, 3, 4, 5, 6, 7, 8];
  const maxRooms = overview?.physicalRooms || 0;
  const workbenchHref = versionId ? `/schedule?version_id=${versionId}` : '/schedule';

  return (
    <article className={`min-w-0 p-4 sm:p-5 ${STRIPE_CARD}`}>
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2 border-b border-[#e3e8ee] pb-3 dark:border-slate-800">
        <div>
          <h2 className="text-sm font-bold tracking-tight text-[#0d253d] dark:text-white">Weekly room schedule</h2>
          <p className="mt-0.5 text-xs text-[#64748d] dark:text-slate-400">Available physical rooms booked in each day and period.</p>
        </div>
        {state === 'ready' && overview && (
          <span className="rounded-full bg-[#533afd]/10 px-3 py-1 text-xs font-bold tabular-nums text-[#533afd] dark:bg-indigo-950/60 dark:text-indigo-300">
            {overview.bookedRoomPeriods.toLocaleString()} booked room-periods
          </span>
        )}
      </div>

      {state === 'loading' ? (
        <div className="space-y-2 py-4" aria-live="polite" aria-label="Loading selected schedule">
          {[0, 1, 2, 3].map((row) => <div key={row} className="h-7 animate-pulse rounded-md bg-slate-100 dark:bg-slate-800" />)}
        </div>
      ) : state === 'error' ? (
        <p role="alert" className="py-8 text-center text-xs text-rose-700 dark:text-rose-300">Room schedule data is unavailable.</p>
      ) : !overview ? (
        <p className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">Select or generate a timetable version to view room bookings.</p>
      ) : overview.physicalRooms === 0 ? (
        <p className="py-8 text-center text-xs text-slate-500">No available physical rooms are registered.</p>
      ) : overview.bookedRoomPeriods === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/60 px-4 py-8 text-center dark:border-slate-700 dark:bg-slate-800/30">
          <Building2 aria-hidden="true" className="h-7 w-7 text-slate-400" />
          <p className="mt-2.5 text-xs font-bold text-slate-800 dark:text-slate-200">No physical rooms assigned in this version yet</p>
          <p className="mt-1 max-w-sm text-xs text-slate-500 dark:text-slate-400">
            0 of {(maxRooms * 48).toLocaleString()} weekly room-periods are booked. Assign rooms in the workbench or run the solver to populate utilization.
          </p>
          <Link
            href={workbenchHref}
            className="mt-3.5 inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-slate-800 shadow-sm transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 dark:hover:bg-slate-800"
          >
            Assign rooms in Workbench <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
          </Link>
        </div>
      ) : (
        <>
          {overview.excludedGridEntries > 0 && <p role="status" className="mb-2 text-xs font-semibold text-amber-700 dark:text-amber-300">{overview.excludedGridEntries} room assignment rows fall outside this 6×8 view or have invalid spans; review the validation report.</p>}
          <div className="mb-3 h-24 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={days.map((day) => ({
                  day,
                  booked: (overview.heatmap[day] || []).reduce((sum, n) => sum + n, 0),
                }))}
                margin={{ top: 6, right: 8, left: 8, bottom: 0 }}
              >
                <defs>
                  <linearGradient id="stripeRoomLoad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#533afd" stopOpacity={0.28} />
                    <stop offset="100%" stopColor="#00d4b6" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <XAxis dataKey="day" tick={{ fontSize: 10, fill: '#64748d', fontWeight: 600 }} axisLine={false} tickLine={false} />
                <RechartsTooltip
                  contentStyle={{
                    borderRadius: '10px',
                    border: '1px solid #e3e8ee',
                    fontSize: '11px',
                    boxShadow: '0 8px 16px -4px rgba(13, 37, 61, 0.12)',
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="booked"
                  name="Booked periods"
                  stroke="#533afd"
                  strokeWidth={2}
                  fill="url(#stripeRoomLoad)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
          <div className="overflow-x-auto">
          <div role="table" aria-label="Physical room bookings by weekday and period" className="min-w-[300px] space-y-1.5">
            <div role="rowgroup">
              <div role="row" className="grid grid-cols-[2.75rem_repeat(8,minmax(0,1fr))] gap-1.5">
                <div role="columnheader" className="text-center text-[10px] font-bold text-slate-400">Day</div>
                {periods.map((period) => (
                  <div role="columnheader" key={period} className="py-1 text-center text-[10px] font-bold text-slate-500 dark:text-slate-400">P{period}</div>
                ))}
              </div>
            </div>
            <div role="rowgroup" className="space-y-1.5">
              {days.map((day) => (
                <div role="row" key={day} className="grid grid-cols-[2.75rem_repeat(8,minmax(0,1fr))] gap-1.5">
                  <div role="rowheader" className="flex items-center text-[10px] font-extrabold text-slate-600 dark:text-slate-300">{day}</div>
                  {periods.map((period, index) => {
                const count = overview.heatmap[day]?.[index] || 0;
                return (
                  <div
                    role="cell"
                    key={`${day}-${period}`}
                    title={`${day} period ${period}: ${count} of ${maxRooms} available physical rooms booked`}
                    aria-label={`${day}, period ${period}: ${count} of ${maxRooms} available physical rooms booked`}
                    className={`flex min-h-8 items-center justify-center rounded-md border text-[10px] font-bold tabular-nums ${roomLoadClass(count, maxRooms)}`}
                  >
                    {count}
                  </div>
                );
                  })}
                </div>
              ))}
            </div>
          </div>
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-500 dark:text-slate-400">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm border border-blue-200 bg-blue-50 dark:border-blue-800 dark:bg-blue-950/60" />&lt;55%</span>
              <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm border border-amber-200 bg-amber-50 dark:border-amber-800 dark:bg-amber-950/60" />55–79%</span>
              <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm border border-rose-200 bg-rose-50 dark:border-rose-800 dark:bg-rose-950/60" />80%+</span>
            </div>
            <span className="tabular-nums">{overview.bookedRoomPeriods.toLocaleString()} booked room-periods / {(maxRooms * 48).toLocaleString()} grid capacity</span>
          </div>
          <div className="mt-3 border-t border-slate-100 pt-3 dark:border-slate-800">
            <h3 className="mb-2 text-[11px] font-extrabold uppercase tracking-wide text-slate-500 dark:text-slate-400">Most scheduled rooms</h3>
            {overview.busiestRooms.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {overview.busiestRooms.map((room) => (
                  <span key={room.code} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs dark:border-slate-700 dark:bg-slate-800">
                    <span className="font-bold text-slate-800 dark:text-slate-100">{room.code}</span>
                    <span className="text-slate-500 dark:text-slate-400">{room.periods} periods</span>
                  </span>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-500">No physical-room assignments in this version.</p>
            )}
          </div>
        </>
      )}
    </article>
  );
}

function roomLoadClass(count: number, total: number): string {
  if (count === 0) return 'border-slate-100 bg-slate-50 text-slate-400 dark:border-slate-800 dark:bg-slate-800/40 dark:text-slate-500';
  const load = total > 0 ? count / total : 0;
  if (load >= 0.8) return 'border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900/70 dark:bg-rose-950/50 dark:text-rose-200';
  if (load >= 0.55) return 'border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-900/70 dark:bg-amber-950/50 dark:text-amber-200';
  return 'border-blue-100 bg-blue-50 text-blue-800 dark:border-blue-900/60 dark:bg-blue-950/50 dark:text-blue-200';
}

function NeedsAttentionCard({
  state,
  overview,
  pendingState,
  pendingSubstitutions,
  versionId,
  onRetry,
}: {
  state: LoadState;
  overview: ScheduleOverview | null;
  pendingState: LoadState;
  pendingSubstitutions: number | null;
  versionId: number | null;
  onRetry: () => void;
}) {
  const reviewHref = versionId ? `/schedule?version_id=${versionId}` : '/schedule';
  const issueCount = overview
    ? overview.missingRooms + overview.missingFaculty + overview.unknownRooms + overview.unavailableRooms + overview.overCapacity
    : null;

  return (
    <article className={`min-w-0 p-4 sm:p-5 ${STRIPE_CARD}`}>
      <div className="mb-3 flex items-center gap-2.5 border-b border-[#e3e8ee] pb-3 dark:border-slate-800">
        <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-amber-50 text-amber-600 dark:bg-amber-950/50 dark:text-amber-400">
          <AlertTriangle aria-hidden="true" className="h-3.5 w-3.5" />
        </div>
        <div>
          <h2 className="text-sm font-bold tracking-tight text-[#0d253d] dark:text-white">Needs attention</h2>
          <p className="text-xs text-[#64748d] dark:text-slate-400">Assignment and resource checks for this version.</p>
        </div>
      </div>

      {state === 'loading' ? (
        <p className="py-6 text-xs text-slate-500" aria-live="polite">Checking schedule assignments…</p>
      ) : state === 'error' ? (
        <div className="py-4">
          <p role="alert" className="text-xs text-rose-700 dark:text-rose-300">Schedule checks could not be loaded.</p>
          <button type="button" onClick={onRetry} className="mt-2 rounded-md text-xs font-bold text-blue-700 underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-blue-300">Retry schedule checks</button>
        </div>
      ) : !overview ? (
        <p className="py-6 text-xs text-slate-500 dark:text-slate-400">No timetable version selected for assignment checks.</p>
      ) : overview.assignments === 0 ? (
        <p className="py-6 text-xs text-slate-500 dark:text-slate-400">This version has no schedule entries to check. Generate or import a timetable before reviewing assignment quality.</p>
      ) : overview.assignments > 0 && issueCount === 0 && pendingState === 'ready' && pendingSubstitutions === 0 ? (
        <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-emerald-950 dark:border-emerald-900/70 dark:bg-emerald-950/40 dark:text-emerald-100">
          <CheckCircle2 aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
          <p className="text-xs font-semibold">No missing room or faculty assignments, room-catalog mismatches, unavailable-room assignments, or capacity warnings were found in the loaded schedule rows.</p>
        </div>
      ) : (
        <ul className="space-y-1.5">
          <IssueRow label="Assignments missing a room" count={overview.missingRooms} href={reviewHref} />
          <IssueRow label="Assignments missing faculty" count={overview.missingFaculty} href={reviewHref} />
          <IssueRow label="Room codes not in venue registry" count={overview.unknownRooms} href={reviewHref} />
          <IssueRow label="Assignments in unavailable rooms" count={overview.unavailableRooms} href={reviewHref} />
          <IssueRow label="Possible section-room capacity mismatches" count={overview.overCapacity} href={reviewHref} />
          <li className="flex items-center justify-between gap-3 rounded-lg px-2.5 py-2 text-xs hover:bg-slate-50 dark:hover:bg-slate-800/60">
            <span className="text-slate-700 dark:text-slate-200">Pending substitution requests</span>
            {pendingState === 'loading' ? (
              <span className="text-slate-400">…</span>
            ) : pendingState === 'error' || pendingSubstitutions === null ? (
              <span className="font-bold text-slate-500">Unavailable</span>
            ) : (
              <Link href="/agent" className={`font-extrabold tabular-nums ${pendingSubstitutions > 0 ? 'text-amber-700 dark:text-amber-300' : 'text-slate-600 dark:text-slate-300'}`}>
                {pendingSubstitutions} <span className="sr-only">pending substitution requests. Open agent operations.</span>
              </Link>
            )}
          </li>
        </ul>
      )}
      <p className="mt-3 border-t border-slate-100 pt-2 text-[10px] text-slate-500 dark:border-slate-800 dark:text-slate-400">
        Capacity checks compare each section&apos;s recorded strength with its assigned room; combined cohorts may need review.
      </p>
    </article>
  );
}

function IssueRow({ label, count, href }: { label: string; count: number; href: string }) {
  return (
    <li>
      <Link href={href} className="group flex items-center justify-between gap-3 rounded-xl px-2.5 py-2 text-xs transition-colors hover:bg-[#f6f9fc] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:hover:bg-slate-800/60">
        <span className="font-medium text-[#273951] group-hover:text-[#0d253d] dark:text-slate-200">{label}</span>
        <span
          className={`rounded-full px-2 py-0.5 text-[11px] font-bold tabular-nums ${
            count > 0
              ? 'border border-amber-200/80 bg-amber-50 text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/50 dark:text-amber-300'
              : 'bg-[#f6f9fc] text-[#64748d] dark:bg-slate-800 dark:text-slate-400'
          }`}
        >
          {count}
        </span>
      </Link>
    </li>
  );
}

const READINESS_FINDING_NAMES: Record<string, string> = {"CATALOG_ASSIGNMENT_DEMAND_MISMATCH": "Course hours and assigned periods need reconciliation", "MISSING_INSTRUCTOR": "Teaching assignments need a lead instructor", "MISSING_CO_INSTRUCTOR": "Practical co-instructor references need review", "POTENTIAL_FACULTY_CAP_EXCEEDED": "Faculty workload may exceed the configured limit", "COHORT_VENUE": "Joint cohorts need a suitable venue", "ANCHOR_VENUE": "Section anchor venues need review", "MISSING_PROTECTION": "Required institutional time locks are missing"};

function MasterReadinessCard({ state, report, onRetry }: { state: LoadState; report: MasterReadiness | null; onRetry: () => void }) {
  const errors = report?.issues.filter((issue) => issue.severity === 'error') ?? [];
  const issueGroups = Object.values((report?.issues ?? []).reduce<Record<string, { code: string; count: number; errorCount: number; example: string }>>((groups, issue) => {
    const group = groups[issue.code] ?? { code: issue.code, count: 0, errorCount: 0, example: issue.message };
    group.count += 1;
    if (issue.severity === 'error') group.errorCount += 1;
    groups[issue.code] = group;
    return groups;
  }, {})).sort((first, second) => second.count - first.count);

  return (
    <section className={`p-4 sm:p-5 ${STRIPE_CARD}`} aria-labelledby="dashboard-readiness-title">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#e3e8ee] pb-3 dark:border-slate-800">
        <div>
          <h2 id="dashboard-readiness-title" className="text-sm font-bold tracking-tight text-[#0d253d] dark:text-white">Generation readiness · current master data</h2>
          <p className="mt-0.5 text-xs text-[#64748d] dark:text-slate-400">Current section, curriculum, faculty, venue and institutional-lock checks; separate from the selected timetable.</p>
        </div>
        <Link href="/configure" className="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold text-[#533afd] transition-colors hover:bg-[#533afd]/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:text-indigo-300">
          Review master data <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
        </Link>
      </div>
      {state === 'loading' ? (
        <div className="mt-4 grid gap-2 md:grid-cols-2" aria-live="polite" aria-label="Checking master data">
          {[0, 1, 2, 3].map((item) => (
            <div key={item} className="h-20 animate-pulse rounded-xl bg-slate-100 dark:bg-slate-800" />
          ))}
        </div>
      ) : state === 'error' || !report ? (
        <div className="py-4">
          <p role="alert" className="text-xs font-medium text-rose-700 dark:text-rose-300">Master-data readiness could not be evaluated.</p>
          <button type="button" onClick={onRetry} className="mt-2 rounded-md text-xs font-bold text-blue-700 underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-blue-300">Retry readiness check</button>
        </div>
      ) : report.issues.length === 0 ? (
        <p className="flex items-center gap-2 py-4 text-xs font-semibold text-emerald-800 dark:text-emerald-200">
          <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
          No findings in this master-data check. Policy approval and solver feasibility remain separate checks.
        </p>
      ) : (
        <div className="pt-3">
          <MasterReadinessCounts report={report} />
          <div className="mt-2.5 flex h-1.5 w-full overflow-hidden rounded-full bg-[#f6f9fc] dark:bg-slate-800" aria-hidden="true">
            <div
              className="h-full bg-[#ea2261]"
              style={{ width: `${Math.round((errors.length / Math.max(report.issues.length, 1)) * 100)}%` }}
            />
            <div
              className="h-full bg-[#f5a623]"
              style={{ width: `${Math.round((Math.max(report.issues.length - errors.length, 0) / Math.max(report.issues.length, 1)) * 100)}%` }}
            />
          </div>
          <ul className="mt-2.5 divide-y divide-[#e3e8ee]/70 dark:divide-[#23252a]">
            {issueGroups.slice(0, 4).map((group) => (
              <li key={group.code}>
                <Link
                  href="/configure"
                  title={`Rule: ${group.code}`}
                  className="group flex items-start justify-between gap-3 rounded-lg px-2 py-2.5 transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:hover:bg-slate-800/50"
                >
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-bold text-slate-900 group-hover:text-blue-700 dark:text-slate-100 dark:group-hover:text-blue-300">
                      {READINESS_FINDING_NAMES[group.code] || group.code.replaceAll('_', ' ').toLowerCase()}
                    </p>
                    <p className="mt-0.5 truncate text-[11px] text-slate-500 dark:text-slate-400">{group.example}</p>
                  </div>
                  <span
                    className={`shrink-0 rounded-md px-2 py-0.5 text-xs font-bold tabular-nums ${
                      group.errorCount > 0
                        ? 'bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-200'
                        : 'bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-200'
                    }`}
                  >
                    {group.count}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          {issueGroups.length > 4 && (
            <Link
              href="/configure"
              className="mt-2.5 inline-flex items-center gap-1 rounded-md px-2 text-xs font-bold text-blue-700 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-blue-300"
            >
              +{issueGroups.length - 4} more finding types in Master Data <ArrowRight aria-hidden="true" className="h-3 w-3" />
            </Link>
          )}
        </div>
      )}
    </section>
  );
}

function RecentActivityCard({ state, events, onRetry }: { state: LoadState; events: SystemEvent[]; onRetry: () => void }) {
  return (
    <section className={`p-4 sm:p-5 ${STRIPE_CARD}`} aria-labelledby="dashboard-activity-title">
      <div className="mb-2 flex items-center justify-between gap-3 border-b border-[#e3e8ee] pb-3 dark:border-slate-800">
        <div>
          <h2 id="dashboard-activity-title" className="text-sm font-bold tracking-tight text-[#0d253d] dark:text-white">Recent platform activity</h2>
          <p className="mt-0.5 text-xs text-[#64748d] dark:text-slate-400">Latest recorded events across scheduling and operations.</p>
        </div>
        <Link href="/telemetry" className="whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold text-[#533afd] transition-colors hover:bg-[#533afd]/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:text-indigo-300">System logs <ArrowRight aria-hidden="true" className="inline h-3.5 w-3.5" /></Link>
      </div>
      {state === 'loading' ? (
        <div className="mt-3 space-y-2" aria-live="polite" aria-label="Loading activity">
          {[0, 1, 2, 3].map((item) => (
            <div key={item} className="h-11 animate-pulse rounded-xl bg-slate-100 dark:bg-slate-800" />
          ))}
        </div>
      ) : state === 'error' ? (
        <div className="py-4">
          <p role="alert" className="text-xs text-rose-700 dark:text-rose-300">Activity is currently unavailable.</p>
          <button type="button" onClick={onRetry} className="mt-2 rounded-md text-xs font-bold text-[#533afd] underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:text-indigo-300">Retry activity</button>
        </div>
      ) : events.length === 0 ? (
        <p className="py-4 text-xs text-[#64748d] dark:text-slate-400">No recent activity events were returned.</p>
      ) : (
        <ul className="divide-y divide-[#e3e8ee]/70 dark:divide-slate-800">
          {events.map((event) => (
            <li key={event.id}>
              <Link href={event.link} className="group flex items-start justify-between gap-3 rounded-xl px-2.5 py-2.5 transition-colors hover:bg-[#f6f9fc] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:hover:bg-slate-800/50">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${eventTone(event.type)}`}>{event.category}</span>
                    <p className="truncate text-xs font-bold text-[#0d253d] group-hover:text-[#533afd] dark:text-slate-100 dark:group-hover:text-indigo-300">{event.title}</p>
                  </div>
                  <p className="mt-0.5 truncate text-[11px] text-[#64748d] dark:text-slate-400">{event.description}</p>
                </div>
                <time className="shrink-0 text-[11px] font-medium tabular-nums text-[#64748d] dark:text-slate-500">{event.timestamp}</time>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function jobStatusTone(status: string): string {
  const normalized = status.toLowerCase();
  if (normalized === 'failed' || normalized === 'error') {
    return 'border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900/70 dark:bg-rose-950/50 dark:text-rose-200';
  }
  if (normalized === 'published' || normalized === 'completed' || normalized === 'succeeded') {
    return 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900/70 dark:bg-emerald-950/50 dark:text-emerald-200';
  }
  if (normalized === 'running' || normalized === 'queued' || normalized === 'validating') {
    return 'border-blue-200 bg-blue-50 text-blue-800 dark:border-blue-900/70 dark:bg-blue-950/50 dark:text-blue-200';
  }
  return 'border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200';
}

function eventTone(type: string): string {
  if (type === 'critical' || type === 'warning') return 'bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-200';
  if (type === 'success') return 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-200';
  return 'bg-slate-200 text-slate-700 dark:bg-slate-700 dark:text-slate-200';
}

function ValidationIcon({ state, hasClashes, empty }: { state: LoadState; hasClashes: boolean; empty: boolean }) {
  if (state === 'loading') return <LoaderCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 animate-spin text-blue-600" />;
  if (state === 'error') return <AlertTriangle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />;
  if (empty) return <Calendar aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />;
  return hasClashes
    ? <AlertTriangle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
    : <CheckCircle2 aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />;
}

function ClashMetric({ label, value }: { label: string; value?: number }) {
  const hasIssues = typeof value === 'number' && value > 0;
  const isClean = typeof value === 'number' && value === 0;
  return (
    <div
      className={`rounded-xl border px-3 py-2.5 transition-colors ${
        hasIssues
          ? 'border-rose-200/90 bg-rose-50/70 dark:border-rose-900/60 dark:bg-rose-950/30'
          : isClean
            ? 'border-emerald-200/80 bg-emerald-50/50 dark:border-emerald-900/50 dark:bg-emerald-950/20'
            : 'border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900'
      }`}
    >
      <p className={`text-[11px] font-bold ${hasIssues ? 'text-rose-700 dark:text-rose-300' : isClean ? 'text-emerald-700 dark:text-emerald-300' : 'text-slate-500 dark:text-slate-400'}`}>
        {label}
      </p>
      <p className={`mt-0.5 text-lg font-black tabular-nums ${hasIssues ? 'text-rose-900 dark:text-rose-100' : isClean ? 'text-emerald-900 dark:text-emerald-100' : 'text-slate-900 dark:text-white'}`}>
        {typeof value === 'number' ? <AnimatedNumber value={value} /> : '—'}
      </p>
    </div>
  );
}

function InventoryRow({ label, value, dot }: { label: string; value: number; dot?: string }) {
  return (
    <div className="flex items-center justify-between gap-3 text-xs">
      <dt className="flex items-center gap-2 text-slate-600 dark:text-slate-300">
        {dot && <span className={`h-2 w-2 shrink-0 rounded-full ${dot}`} aria-hidden="true" />}
        <span>{label}</span>
      </dt>
      <dd className="font-extrabold tabular-nums text-slate-900 dark:text-white">{value.toLocaleString()}</dd>
    </div>
  );
}
