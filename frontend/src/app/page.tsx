'use client';
import { authenticatedFetch, fetchCurrentUser } from '@/lib/auth';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { animate, motion, useReducedMotion } from 'motion/react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Building2,
  Calendar,
  CheckCircle2,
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
import { getActiveVersion, saveActiveVersion } from '@/lib/persistence';
import { motionTokens, staggerContainer, staggerItem } from '@/lib/motion-tokens';
import { periodConfigsFromHistoricalSnapshot, type PeriodCalendarSnapshot } from '@/lib/historicalCalendar';
import type { MasterReadiness, PeriodConfigSlot, Room, Section } from '@/lib/types';

const DASH_CARD =
  'rounded-xl border border-zinc-200/85 bg-white dark:border-white/[0.08] dark:bg-[#0c0e12]';
const STRIPE_CARD = DASH_CARD;
const MONO_ICON_TILE =
  'flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-zinc-200/80 bg-zinc-100/80 text-zinc-700 dark:border-white/[0.08] dark:bg-white/[0.04] dark:text-zinc-300';

type DashboardScheduleSource = {
  entries: ScheduleEntry[];
  sections: DashboardSection[];
  rooms: Room[];
  calendars: DashboardCalendar[];
};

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
  slot_shift_code?: string | null;
  slot_academic_year_id?: number | null;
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

type DashboardSection = Section;

type DashboardCalendar = {
  shiftCode: string;
  academicYearId: number;
  rows: PeriodConfigSlot[];
};

type ShiftUsageGrid = {
  days: string[];
  periodsByDay: Record<string, number[]>;
  counts: Record<string, Record<number, number>>;
  coordinateCount: number;
  bookedRoomPeriods: number;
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
  heatmapsByShift: Record<string, ShiftUsageGrid>;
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
  schedule?: { calendar_metrics_status?: string; calendar_metrics_detail?: string };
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

function clockMinutes(value: string | null | undefined): number | undefined {
  if (typeof value !== 'string') return undefined;
  const match = /^(\d{1,2}):(\d{2})(?::\d{2})?$/.exec(value.trim());
  if (!match) return undefined;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (hours > 23 || minutes > 59) return undefined;
  return hours * 60 + minutes;
}

export function calculateScheduleOverview(
  entries: ScheduleEntry[],
  sections: DashboardSection[],
  rooms: Room[],
  calendars: DashboardCalendar[],
): ScheduleOverview {
  const activeSections = sections.filter((section) => section.is_active !== false);
  const sectionById = new Map(activeSections.map((section) => [section.id, section]));
  const sectionNameCounts = new Map<string, number>();
  for (const section of activeSections) {
    const name = section.name.trim().toUpperCase();
    sectionNameCounts.set(name, (sectionNameCounts.get(name) || 0) + 1);
  }
  const sectionByName = new Map(activeSections
    .filter((section) => sectionNameCounts.get(section.name.trim().toUpperCase()) === 1)
    .map((section) => [section.name.trim().toUpperCase(), section]));
  const calendarByShift = new Map(calendars.map((calendar) => [calendar.shiftCode.trim().toUpperCase(), calendar]));
  const gridByShift = new Map<string, ShiftUsageGrid>();
  const coordinatesByShift = new Map<string, Set<string>>();
  const rowsByShiftAndCoordinate = new Map<string, Map<string, PeriodConfigSlot>>();
  for (const calendar of calendars) {
    const shiftCode = calendar.shiftCode.trim().toUpperCase();
    const allTeachingRows = calendar.rows.filter((row) => !row.is_blocked
      && typeof row.day === 'string'
      && Number.isInteger(row.period) && row.period > 0);
    const coordinateCounts = new Map<string, number>();
    for (const row of allTeachingRows) {
      const key = `${row.day.trim().toUpperCase()}:${row.period}`;
      coordinateCounts.set(key, (coordinateCounts.get(key) || 0) + 1);
    }
    const teachingRows = allTeachingRows.filter((row) => coordinateCounts.get(`${row.day.trim().toUpperCase()}:${row.period}`) === 1);
    const periodsByDay: Record<string, number[]> = {};
    for (const row of teachingRows) {
      const day = row.day.trim().toUpperCase();
      if (!day) continue;
      periodsByDay[day] ||= [];
      if (!periodsByDay[day].includes(row.period)) periodsByDay[day].push(row.period);
    }
    for (const periods of Object.values(periodsByDay)) periods.sort((left, right) => left - right);
    const days = Object.keys(periodsByDay);
    const coordinates = new Set(teachingRows.map((row) => `${row.day.trim().toUpperCase()}:${row.period}`));
    rowsByShiftAndCoordinate.set(shiftCode, new Map(teachingRows.map((row) => [`${row.day.trim().toUpperCase()}:${row.period}`, row])));
    gridByShift.set(shiftCode, {
      days,
      periodsByDay,
      counts: Object.fromEntries(days.map((day) => [day, Object.fromEntries(periodsByDay[day].map((period) => [period, 0]))])),
      coordinateCount: coordinates.size,
      bookedRoomPeriods: 0,
    });
    coordinatesByShift.set(shiftCode, coordinates);
  }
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
  const slotRoomsByShift = new Map<string, Set<string>>();
  let missingRooms = 0;
  let missingFaculty = 0;
  let unknownRooms = 0;
  let unavailableRooms = 0;
  let overCapacity = 0;
  let excludedGridEntries = 0;
  const explicitCoordinates = new Set(entries.map((entry) => {
    const sectionKey = String(entry.section_id ?? entry.section ?? '').trim().toUpperCase();
    const subjectKey = String(entry.subject_code ?? entry.subjectCode ?? entry.subject ?? '').trim().toUpperCase();
    return `${sectionKey}|${subjectKey}|${entry.day.trim().toUpperCase()}|${entry.period}`;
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

    const day = entry.day.trim().toUpperCase();
    const firstPeriod = entry.period;
    const span = entry.span_periods ?? 1;
    // The persisted booking owns its shift. A current profile can change after generation.
    const shiftCode = String(entry.slot_shift_code ?? section?.shift_code ?? '').trim().toUpperCase();
    const calendar = calendarByShift.get(shiftCode);
    const allowedCoordinates = coordinatesByShift.get(shiftCode);
    if (!section || !calendar || Number(section.academic_year_id) !== calendar.academicYearId
      || (entry.slot_academic_year_id !== undefined && entry.slot_academic_year_id !== calendar.academicYearId)
      || !allowedCoordinates?.has(`${day}:${firstPeriod}`)
      || !Number.isInteger(span) || span < 1 || span > 2) {
      excludedGridEntries += 1;
      continue;
    }
    const sectionKey = String(entry.section_id ?? entry.section ?? '').trim().toUpperCase();
    const subjectKey = String(entry.subject_code ?? entry.subjectCode ?? entry.subject ?? '').trim().toUpperCase();
    const hasProjectedSibling = span === 2 && subjectKey.length > 0 && [firstPeriod - 1, firstPeriod + 1]
      .some((period) => explicitCoordinates.has(`${sectionKey}|${subjectKey}|${day}|${period}`));
    const periodsToCount = hasProjectedSibling ? [firstPeriod] : Array.from({ length: span }, (_, index) => firstPeriod + index);
    if (periodsToCount.some((period) => !allowedCoordinates.has(`${day}:${period}`))) {
      excludedGridEntries += 1;
      continue;
    }
    if (periodsToCount.length > 1) {
      const coordinateRows = rowsByShiftAndCoordinate.get(shiftCode);
      const isContinuous = periodsToCount.slice(1).every((period, index) => {
        const previous = coordinateRows?.get(`${day}:${periodsToCount[index]}`);
        const next = coordinateRows?.get(`${day}:${period}`);
        const previousEnd = clockMinutes(previous?.end_time);
        const nextStart = clockMinutes(next?.start_time);
        return previousEnd !== undefined && previousEnd === nextStart;
      });
      if (!isContinuous) {
        excludedGridEntries += 1;
        continue;
      }
    }
    const roomKey = room.code.trim().toUpperCase();
    const grid = gridByShift.get(shiftCode);
    if (!grid) {
      excludedGridEntries += 1;
      continue;
    }
    for (const period of periodsToCount) {
      const timeKey = `${day}-${period}`;
      const roomSlotKey = `${shiftCode}-${roomKey}-${timeKey}`;
      if (!roomSlots.has(roomSlotKey)) grid.bookedRoomPeriods += 1;
      roomSlots.add(roomSlotKey);
      const roomTimes = slotsByRoom.get(roomKey) || new Set<string>();
      roomTimes.add(roomSlotKey);
      slotsByRoom.set(roomKey, roomTimes);
      const shiftTimeKey = `${shiftCode}|${timeKey}`;
      const bookedRooms = slotRoomsByShift.get(shiftTimeKey) || new Set<string>();
      bookedRooms.add(roomKey);
      slotRoomsByShift.set(shiftTimeKey, bookedRooms);
      grid.counts[day][period] = bookedRooms.size;
    }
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
    heatmapsByShift: Object.fromEntries(gridByShift),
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
  const [versions, setVersions] = useState<VersionRecord[]>([]);
  const [versionsState, setVersionsState] = useState<LoadState>('loading');
  const [selectedVersion, setSelectedVersion] = useState<number | null>(null);
  const [metrics, setMetrics] = useState<DashboardMetrics | null>(null);
  const [metricsState, setMetricsState] = useState<LoadState>('loading');
  const [validation, setValidation] = useState<ValidationReport | null>(null);
  const [validationState, setValidationState] = useState<LoadState>('loading');
  const [scheduleOverviewSource, setScheduleOverviewSource] = useState<DashboardScheduleSource | null>(null);
  const [scheduleOverviewState, setScheduleOverviewState] = useState<LoadState>('loading');
  const [overviewLoadError, setScheduleOverviewError] = useState<string | null>(null);
  const [selectedCalendarShift, setSelectedCalendarShift] = useState<string | null>(null);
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
  const [authChecked, setAuthChecked] = useState(false);
  const [isInstitutionAdmin, setIsInstitutionAdmin] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void fetchCurrentUser(getApiBaseUrl())
      .then((result) => {
        if (cancelled) return;
        const role = String(result.data?.role || '').toUpperCase();
        setIsInstitutionAdmin(result.ok && ['ADMIN', 'INSTITUTION_ADMIN', 'SUPER_ADMIN'].includes(role));
        setAuthChecked(true);
      })
      .catch(() => {
        if (!cancelled) {
          setIsInstitutionAdmin(false);
          setAuthChecked(true);
        }
      });
    return () => { cancelled = true; };
  }, []);
  const scheduleOverviewError = overviewLoadError || (
    summary?.version?.id === selectedVersion && summary?.schedule?.calendar_metrics_status === 'INCOMPATIBLE_SNAPSHOT'
      ? summary.schedule.calendar_metrics_detail || 'Saved calendar and teaching slots disagree.'
      : null
  );

  const scheduleOverview = useMemo(() => scheduleOverviewSource
    ? calculateScheduleOverview(
        scheduleOverviewSource.entries,
        scheduleOverviewSource.sections,
        scheduleOverviewSource.rooms,
        scheduleOverviewSource.calendars,
      )
    : null, [scheduleOverviewSource]);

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
    if (!authChecked) return;
    if (!isInstitutionAdmin) {
      setMetrics(null);
      setMetricsState('error');
      return;
    }
    let cancelled = false;
    const apiBase = getApiBaseUrl();

    setMetricsState('loading');
    setMetrics(null);
    authenticatedFetch(`${apiBase}/api/v1/dashboard/inventory`)
      .then((res) => {
        if (!res.ok) throw new Error('Inventory unavailable');
        return res.json();
      })
      .then((payload: unknown) => {
        if (cancelled) return;
        if (!isDashboardMetrics(payload)) throw new Error('Dashboard metrics are unavailable');
        setMetrics(payload);
        setMetricsState('ready');
      })
      .catch(() => {
        if (!cancelled) setMetricsState('error');
      });

    return () => {
      cancelled = true;
    };
  }, [authChecked, isInstitutionAdmin, metricsRetry]);

  useEffect(() => {
    let cancelled = false;
    setVersionsState('loading');

    timetableApi.getVersions()
      .then((response) => {
        if (cancelled) return;
        if (!Array.isArray(response.data) || !response.data.every(isVersionRecord)) {
          throw new Error('The timetable versions response has an unexpected format.');
        }
        const records: VersionRecord[] = sortVersionsByOrder(response.data);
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
          setScheduleOverviewSource(null);
          setScheduleOverviewError(null);
          setSelectedCalendarShift(null);
          setScheduleOverviewState('ready');
        }
      })
      .catch(() => {
        if (!cancelled) {
          setVersions([]);
          setSelectedVersion(null);
          setVersionsState('error');
          setValidation(null);
          setValidationState('error');
          setScheduleOverviewSource(null);
          setScheduleOverviewError('Schedule versions could not be loaded. Retry to reload the selected version and its calendar.');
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
    setValidation(null);
    setValidationState('loading');
    timetableApi.getValidationReport(selectedVersion)
      .then((res) => res.data as unknown)
      .then((data: unknown) => {
        if (cancelled) return;
        if (!isValidationReport(data) || data.version_id !== selectedVersion) throw new Error('Validation report has an unexpected format');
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
    setScheduleOverviewSource(null);
    setScheduleOverviewError(null);
    setScheduleOverviewState('loading');

    Promise.all([
      timetableApi.getTimetable(selectedVersion, 'ALL'),
      timetableApi.getSections(selectedVersion),
      timetableApi.getRooms(selectedVersion),
      timetableApi.getVersionCalendar(selectedVersion).catch(() => null),
    ])
      .then(([timetableResponse, sectionsResponse, roomsResponse, calendarResponse]) => {
        if (cancelled) return;
        const timetablePayload: unknown = timetableResponse.data;
        const sectionsPayload: unknown = sectionsResponse.data;
        const roomsPayload: unknown = roomsResponse.data;
        const calendarResult = calendarResponse?.data;
        if (!timetablePayload || typeof timetablePayload !== 'object'
          || !sectionsPayload || typeof sectionsPayload !== 'object'
          || !Array.isArray(roomsPayload)) {
          throw new Error('Schedule data is incomplete');
        }
        const version = timetablePayload as { version_id?: unknown; academic_year_id?: unknown };
        if (version.version_id !== selectedVersion || !Number.isInteger(version.academic_year_id)
          || Number(version.academic_year_id) <= 0) {
          throw new Error('Timetable identity or academic year is missing or inconsistent.');
        }
        const rawEntries = (timetablePayload as { entries?: unknown }).entries;
        const rawSections = (sectionsPayload as { items?: unknown }).items;
        if (!Array.isArray(rawEntries) || !rawEntries.every(isScheduleEntry)
          || !Array.isArray(rawSections) || !rawSections.every(isSection)
          || !roomsPayload.every(isRoom)) {
          throw new Error('Schedule data has an unexpected format');
        }

        const scopedSections = rawSections.filter((section) => section.academic_year_id === version.academic_year_id);
        // Calendar failures must not discard independent assignment evidence.
        setScheduleOverviewSource({ entries: rawEntries, sections: scopedSections, rooms: roomsPayload, calendars: [] });
        setScheduleOverviewState('ready');
        if (!calendarResult || calendarResult.version_id !== selectedVersion
          || calendarResult.academic_year_id !== version.academic_year_id
          || calendarResult.status !== 'VERIFIED' || !calendarResult.snapshot) {
          setScheduleOverviewError(!calendarResult ? 'The saved calendar could not be loaded.'
            : formatVersionCalendarError(
              calendarResult.status === 'UNAVAILABLE_LEGACY'
                ? 'This historical version has no calendar snapshot. Configure a calendar and generate a new version.'
                : 'The saved calendar failed verification or does not belong to this version and academic year.',
              'weekly room usage',
            ));
          return;
        }
        const snapshot = calendarResult.snapshot;
        const rawShiftCalendars = snapshot.schema_version === 2
          ? snapshot.shift_calendars
          : snapshot.shift_code
            ? { [snapshot.shift_code]: { teaching_slots: snapshot.teaching_slots, blocked_intervals: snapshot.blocked_intervals } }
            : undefined;
        const normalizedSnapshot: PeriodCalendarSnapshot = rawShiftCalendars
          ? {
              ...snapshot,
              schema_version: 2,
              shift_calendars: Object.fromEntries(Object.entries(rawShiftCalendars)
                .map(([code, calendar]) => [code.trim().toUpperCase(), calendar])),
            }
          : snapshot;
        const shiftsInSnapshot = Object.keys(normalizedSnapshot.shift_calendars || {});
        const calendars: DashboardCalendar[] = shiftsInSnapshot
          .map((shiftCode) => {
            const calendar = periodConfigsFromHistoricalSnapshot(
              normalizedSnapshot,
              shiftCode,
              calendarResult.academic_year_id,
            );
            return calendar ? { shiftCode: calendar.shiftId, academicYearId: calendarResult.academic_year_id, rows: calendar.rows } : null;
          })
          .filter((calendar): calendar is DashboardCalendar => Boolean(calendar));
        if (!calendars.length || calendars.length !== shiftsInSnapshot.length) {
          setScheduleOverviewError('The saved calendar has incomplete teaching intervals. Review calendar configuration before generating a new version.');
          return;
        }

        setScheduleOverviewSource({ entries: rawEntries, sections: scopedSections, rooms: roomsPayload, calendars });
        setSelectedCalendarShift((current) => calendars.some((calendar) => calendar.shiftCode === current)
          ? current
          : calendars[0].shiftCode);
        setScheduleOverviewState('ready');
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setScheduleOverviewSource(null);
          setScheduleOverviewError(error instanceof Error
            ? error.message
            : 'Room usage data could not be loaded.');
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

    if (!authChecked) {
      return () => {
        cancelled = true;
      };
    }

    if (!isInstitutionAdmin) {
      setSystemEvents([]);
      setSystemEventsState('ready');
      return () => {
        cancelled = true;
      };
    }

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
  }, [authChecked, isInstitutionAdmin, eventsRetry]);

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
  const noVersions = versionsState === 'ready' && versions.length === 0;
  const emptySections = metricsState === 'ready' && metrics?.total_sections === 0;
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

  function retryOverview() {
    setScheduleOverviewState('loading');
    setScheduleOverviewRetry((attempt) => attempt + 1);
  }

  const hasRoomOrFacultyClashes = (validation?.room_clashes ?? 0) > 0 || (validation?.faculty_clashes ?? 0) > 0;
  const hasHardViolationsOnly = !hasRoomOrFacultyClashes && (validation?.hard_violations ?? 0) > 0;

  return (
    <div className="operations-dashboard w-full min-w-0 max-w-[1440px] mx-auto space-y-5 pb-10">
      {/* Header row — consistent with Onboarding Operate shell */}
      <motion.header
        initial={reduceMotion ? false : { opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: motionTokens.duration.normal, ease: motionTokens.easing.smooth }}
        className="flex flex-wrap items-center justify-between gap-4 border-b border-zinc-200/80 pb-4 dark:border-white/[0.07]"
      >
        <div className="flex min-w-0 items-center gap-3.5">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-zinc-950 p-1.5 ring-1 ring-zinc-950/10 dark:bg-zinc-900 dark:ring-white/10">
            <VfstrLogo className="h-6 w-6" />
          </div>
          <div className="min-w-0">
            <h1 className="text-[22px] font-semibold tracking-[-0.025em] text-zinc-950 dark:text-zinc-50 leading-tight">
              Timetable overview
            </h1>
            <div className="mt-0.5 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[13px] text-zinc-600 dark:text-zinc-400">
              <span><strong className="font-semibold tabular-nums text-zinc-950 dark:text-zinc-100">{metricValue(metricsState, metrics?.total_students)}</strong> students</span>
              <span className="text-zinc-300 dark:text-zinc-700" aria-hidden="true">·</span>
              <span><strong className="font-semibold tabular-nums text-zinc-950 dark:text-zinc-100">{metricValue(metricsState, metrics?.total_faculty)}</strong> faculty</span>
              <span className="text-zinc-300 dark:text-zinc-700" aria-hidden="true">·</span>
              <span><strong className="font-semibold tabular-nums text-zinc-950 dark:text-zinc-100">{metricValue(metricsState, metrics?.total_sections)}</strong> sections</span>
              <span className="text-zinc-300 dark:text-zinc-700" aria-hidden="true">·</span>
              <span><strong className="font-semibold tabular-nums text-zinc-950 dark:text-zinc-100">{metricValue(metricsState, physicalRoomRecords)}</strong> physical rooms</span>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {!noVersions && <>
            <label htmlFor="dashboard-version" className="sr-only">Schedule version</label>
            <select
              id="dashboard-version"
              name="version_id"
              value={selectedVersion ?? ''}
              onChange={(event) => chooseVersion(Number(event.target.value))}
              disabled={versions.length === 0}
              className="h-9 min-w-0 rounded-lg border border-zinc-200 bg-white px-3 text-[13px] font-medium text-zinc-900 outline-none transition hover:border-zinc-300 focus-visible:border-zinc-900 focus-visible:ring-2 focus-visible:ring-zinc-900/15 disabled:opacity-60 dark:border-white/[0.1] dark:bg-[#12151b] dark:text-zinc-100 dark:hover:border-white/20 sm:min-w-56"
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
              className="inline-flex h-9 cursor-pointer items-center justify-center gap-1.5 whitespace-nowrap rounded-lg border border-zinc-200 bg-white px-3.5 text-[13px] font-medium text-zinc-700 transition-colors hover:bg-zinc-50 hover:text-zinc-950 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-zinc-900/20 dark:border-white/[0.1] dark:bg-[#12151b] dark:text-zinc-200 dark:hover:bg-white/[0.06]"
            >
              Open Workbench <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
            </Link>
          </>}
          <Link
            href="/ai-scheduler"
            className="inline-flex h-9 cursor-pointer items-center justify-center gap-1.5 whitespace-nowrap rounded-lg bg-zinc-950 px-3.5 text-[13px] font-medium text-white transition-all hover:bg-zinc-800 active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-zinc-900 focus-visible:ring-offset-2 dark:bg-zinc-100 dark:text-zinc-950 dark:hover:bg-white"
          >
            <Sparkles aria-hidden="true" className="h-3.5 w-3.5" /> Generate Schedule
          </Link>
        </div>
      </motion.header>

      {noVersions ? (
        <section className="schedule-start" aria-labelledby="first-schedule">
          <div>
            <h2 id="first-schedule">No timetable versions yet</h2>
            <p>{emptySections
              ? 'Add academic periods, teaching hours and student sections before scheduling.'
              : 'Review the calendar and teaching assignments, then run pre-flight before generating the first version.'}</p>
          </div>
          <Link href="/onboarding">Review college setup <ArrowRight aria-hidden="true" size={16} /></Link>
        </section>
      ) : scheduleOverviewState === 'error' ? (
        <section aria-label="Selected timetable metrics" role="region"
          className="flex flex-wrap items-center gap-3 rounded-xl border border-amber-200 bg-amber-50 px-5 py-3.5 text-amber-950 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-100">
          <AlertTriangle aria-hidden="true" className="h-5 w-5 shrink-0" />
          <div className="min-w-0 flex-1" role="status">
            <h2 className="text-sm font-semibold">Schedule metrics unavailable{selectedVersion ? ` for ${selectedLabel}` : ''}</h2>
            <p className="mt-0.5 text-xs leading-5">{scheduleOverviewError || 'Reload the schedule to check its assignments and room use.'}</p>
          </div>
          <button type="button" onClick={retryOverview}
            className="inline-flex min-h-9 items-center gap-2 rounded-lg border border-amber-300 bg-white px-3 text-xs font-semibold text-amber-950 transition-colors hover:bg-amber-100 focus-visible:ring-2 focus-visible:ring-amber-700">
            <RefreshCw aria-hidden="true" className="size-3.5" /> Retry metrics
          </button>
        </section>
      ) : (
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
          detail={selectedVersion ? selectedLabel : 'Selected version'}
          accent="blue"
          icon={<Calendar aria-hidden="true" className="h-3.5 w-3.5" />}
        />
        <StatCard
          label="Sections covered"
          value={scheduleOverviewState === 'ready' && scheduleOverview
            ? `${scheduleOverview.representedSections} / ${scheduleOverview.activeSections}`
            : scheduleOverviewState === 'loading' ? '…' : '—'}
          detail="Active sections"
          accent="indigo"
          icon={<Users aria-hidden="true" className="h-3.5 w-3.5" />}
        />
        <StatCard
          label="Missing rooms"
          value={scheduleMetric(scheduleOverviewState, scheduleOverview?.missingRooms)}
          numericValue={scheduleOverviewState === 'ready' ? scheduleOverview?.missingRooms : undefined}
          detail={(scheduleOverview?.missingRooms ?? 0) > 0 ? 'Unassigned' : 'All assigned'}
          accent="amber"
          tone={(scheduleOverview?.missingRooms ?? 0) > 0 ? 'warning' : 'neutral'}
          icon={<Building2 aria-hidden="true" className="h-3.5 w-3.5" />}
        />
        <StatCard
          label="Missing faculty"
          value={scheduleMetric(scheduleOverviewState, scheduleOverview?.missingFaculty)}
          numericValue={scheduleOverviewState === 'ready' ? scheduleOverview?.missingFaculty : undefined}
          detail={(scheduleOverview?.missingFaculty ?? 0) > 0 ? 'Needs review' : 'All assigned'}
          accent="rose"
          tone={(scheduleOverview?.missingFaculty ?? 0) > 0 ? 'danger' : 'neutral'}
          icon={<GraduationCap aria-hidden="true" className="h-3.5 w-3.5" />}
        />
        <StatCard
          label="Room-periods"
          value={scheduleOverviewError ? 'Unavailable' : scheduleOverviewState === 'ready' && scheduleOverview
            ? scheduleOverview.bookedRoomPeriods.toLocaleString()
            : scheduleOverviewState === 'loading' ? '…' : '—'}
          numericValue={scheduleOverviewState === 'ready' && !scheduleOverviewError ? scheduleOverview?.bookedRoomPeriods : undefined}
          detail={scheduleOverviewError ? 'Calendar error' : scheduleOverview?.excludedGridEntries
            ? `${scheduleOverview.excludedGridEntries} excluded` : 'Weekly grid'}
          accent="emerald"
          icon={<Building2 aria-hidden="true" className="h-3.5 w-3.5" />}
        />
      </motion.section>
      )}

      {/* Classic balanced layout with restrained monochrome palette */}
      <motion.div
        initial={reduceMotion ? false : { opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.32, ease: motionTokens.easing.smooth }}
        className="grid gap-4 lg:grid-cols-12"
      >
        {!noVersions && (
          <section
            aria-labelledby="dashboard-coverage-title"
            className={`${DASH_CARD} flex flex-col overflow-hidden lg:col-span-7`}
          >
            <div className="flex h-full flex-col">
              <div className="p-5 sm:p-6 space-y-5 flex-1">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <div className={MONO_ICON_TILE}>
                      <BookOpen className="w-3.5 h-3.5" aria-hidden="true" />
                    </div>
                    <h2 id="dashboard-coverage-title" className="text-[15px] font-semibold tracking-tight text-zinc-950 dark:text-zinc-50">
                      Curriculum coverage
                    </h2>
                  </div>
                  {summary?.version && (
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium whitespace-nowrap ${
                        summary.version.can_publish
                          ? 'border-zinc-300 bg-zinc-100 text-zinc-900 dark:border-white/15 dark:bg-white/[0.06] dark:text-zinc-100'
                          : 'border-rose-200/90 bg-rose-50/80 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200'
                      }`}
                    >
                      <span
                        aria-hidden="true"
                        className={`h-1.5 w-1.5 rounded-full ${summary.version.can_publish ? 'bg-zinc-900 dark:bg-zinc-100' : 'bg-rose-600 dark:bg-rose-400'}`}
                      />
                      {summary.version.can_publish ? 'Publishable' : 'Blocked'}
                    </span>
                  )}
                </div>

                {summaryState === 'loading' ? (
                  <div role="status" className="flex items-center gap-5" aria-live="polite" aria-label="Checking coverage">
                    <div className="h-28 w-28 shrink-0 animate-pulse rounded-full bg-zinc-100 dark:bg-white/[0.05]" />
                    <div className="flex-1 space-y-2.5">
                      <div className="h-7 w-48 animate-pulse rounded-md bg-zinc-100 dark:bg-white/[0.05]" />
                      <div className="h-4 w-full animate-pulse rounded-md bg-zinc-100 dark:bg-white/[0.05]" />
                    </div>
                  </div>
                ) : summaryState === 'error' ? (
                  <div>
                    <p role="alert" className="text-xs font-medium text-rose-700 dark:text-rose-300">{summaryError || 'Coverage could not be loaded.'}</p>
                    <button type="button" onClick={() => setSummaryRetry((value) => value + 1)} className="mt-2 rounded-md text-xs font-semibold text-zinc-900 underline underline-offset-2 dark:text-zinc-100">Retry coverage</button>
                  </div>
                ) : summary?.curriculum.status === 'MEASURED' ? (
                  (() => {
                    const required = Math.max(summary.curriculum.required_periods ?? 0, 1);
                    const covered = summary.curriculum.valid_covered_periods ?? 0;
                    const missing = summary.curriculum.missing_periods ?? 0;
                    const unmapped = summary.curriculum.unmapped_periods ?? 0;
                    const pct = Math.min(100, Math.round((covered / required) * 1000) / 10);
                    const pieData = [
                      { name: 'Covered', value: covered, color: '#4f46e5' },
                      { name: 'Missing', value: missing, color: '#a1a1aa' },
                      { name: 'Unmapped', value: unmapped, color: '#e11d48' },
                    ].filter((d) => d.value > 0);
                    if (pieData.length === 0) pieData.push({ name: 'Empty', value: 1, color: '#d4d4d8' });

                    return (
                      <div className="flex flex-col gap-5 sm:flex-row sm:items-center">
                        <div
                          className="relative h-28 w-28 shrink-0"
                          aria-hidden="true"
                          ref={(el) => {
                            if (el) {
                              el.setAttribute('inert', '');
                              el.querySelectorAll('[tabindex]').forEach((node) => node.setAttribute('tabindex', '-1'));
                            }
                          }}
                        >
                          <PieChart width={112} height={112} accessibilityLayer={false}>
                            <Pie
                              data={pieData}
                              dataKey="value"
                              cx={56}
                              cy={56}
                              innerRadius={39}
                              outerRadius={50}
                              startAngle={90}
                              endAngle={-270}
                              stroke="none"
                              paddingAngle={pieData.length > 1 ? 2 : 0}
                              isAnimationActive={!reduceMotion}
                            >
                              {pieData.map((entry) => (
                                <Cell key={entry.name} fill={entry.color} />
                              ))}
                            </Pie>
                          </PieChart>
                          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                            <span className="font-mono text-[15px] font-semibold tabular-nums text-zinc-950 dark:text-white">{pct}%</span>
                            <span className="text-[10px] font-medium text-zinc-500 dark:text-zinc-400">covered</span>
                          </div>
                        </div>

                        <div className="min-w-0 flex-1 space-y-3">
                          <div className="flex flex-wrap items-baseline gap-2">
                            <strong className="text-2xl font-semibold tracking-tight tabular-nums text-zinc-950 dark:text-white">
                              <AnimatedNumber value={covered} />
                              <span className="text-base font-normal text-zinc-500 dark:text-zinc-400"> / {(summary.curriculum.required_periods ?? 0).toLocaleString()}</span>
                            </strong>
                            <span className="text-xs text-zinc-500 dark:text-zinc-400">periods · {summary.curriculum.incomplete_sections} incomplete</span>
                          </div>
                          <div className="grid grid-cols-3 gap-2 text-xs">
                            <div className="rounded-lg border border-zinc-200/80 bg-zinc-50/70 px-3 py-2 dark:border-white/[0.07] dark:bg-white/[0.025]">
                              <div className="flex items-center gap-1.5 text-zinc-600 dark:text-zinc-400 font-medium">
                                <span className="w-1.5 h-1.5 rounded-full bg-indigo-600 dark:bg-indigo-400 shrink-0" aria-hidden="true" /> Covered
                              </div>
                              <div className="mt-0.5 text-sm font-semibold tabular-nums text-zinc-950 dark:text-white">{covered.toLocaleString()}</div>
                            </div>
                            <div className="rounded-lg border border-zinc-200/80 bg-zinc-50/70 px-3 py-2 dark:border-white/[0.07] dark:bg-white/[0.025]">
                              <div className="flex items-center gap-1.5 text-zinc-600 dark:text-zinc-400 font-medium">
                                <span className="w-1.5 h-1.5 rounded-full bg-zinc-400 shrink-0" aria-hidden="true" /> Missing
                              </div>
                              <div className="mt-0.5 text-sm font-semibold tabular-nums text-zinc-950 dark:text-white">{missing.toLocaleString()}</div>
                            </div>
                            <div className="rounded-lg border border-zinc-200/80 bg-zinc-50/70 px-3 py-2 dark:border-white/[0.07] dark:bg-white/[0.025]">
                              <div className="flex items-center gap-1.5 text-zinc-600 dark:text-zinc-400 font-medium">
                                <span className="w-1.5 h-1.5 rounded-full bg-rose-600 dark:bg-rose-400 shrink-0" aria-hidden="true" /> Unmapped
                              </div>
                              <div className="mt-0.5 text-sm font-semibold tabular-nums text-rose-700 dark:text-rose-400">{unmapped.toLocaleString()}</div>
                            </div>
                          </div>
                        </div>
                      </div>
                    );
                  })()
                ) : (
                  <p className="text-xs text-zinc-600 dark:text-zinc-400">
                    {selectedVersion ? 'Exact coverage is not measured for this version.' : 'Select or create a timetable version to check coverage.'}
                  </p>
                )}

                {summaryState === 'ready' && summary?.version && !summary.version.can_publish && (
                  <div className="flex items-center justify-between gap-3 rounded-lg border border-zinc-200/90 bg-zinc-50/80 px-3.5 py-2 text-xs text-zinc-800 dark:border-white/[0.08] dark:bg-white/[0.03] dark:text-zinc-200">
                    <details className="min-w-0 flex-1">
                      <summary className="cursor-pointer font-medium">
                        Publication blocked · {summary.version.publish_block_reasons.length} reason{summary.version.publish_block_reasons.length === 1 ? '' : 's'}
                      </summary>
                      <p className="mt-1 text-[11px] leading-relaxed text-zinc-600 dark:text-zinc-400">
                        {summary.version.publish_block_reasons.join(' ') || 'Readiness checks are incomplete.'}
                      </p>
                    </details>
                    <Link
                      href="/configure"
                      className="inline-flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-md border border-zinc-200 bg-white px-2.5 text-xs font-medium text-zinc-900 transition-colors hover:bg-zinc-100 dark:border-white/10 dark:bg-white/[0.06] dark:text-zinc-100"
                    >
                      Fix <ArrowRight aria-hidden="true" className="h-3 w-3" />
                    </Link>
                  </div>
                )}
              </div>

              <div className="border-t border-zinc-200/80 bg-zinc-50/60 px-5 py-4 dark:border-white/[0.07] dark:bg-white/[0.015]" aria-live="polite" aria-busy={validationState === 'loading' || versionsState === 'loading'}>
                <div className="mb-2.5 flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <ValidationIcon
                      state={selectedVersion ? validationState : versionsState === 'loading' ? 'loading' : 'error'}
                      hasClashes={!noClashes}
                      empty={emptySchedule}
                    />
                    <h3 className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                      {!selectedVersion && versionsState === 'loading' && 'Loading versions…'}
                      {!selectedVersion && versionsState === 'error' && 'Versions unavailable'}
                      {!selectedVersion && versionsState === 'ready' && 'No schedule versions'}
                      {selectedVersion && validationState === 'loading' && 'Validating…'}
                      {selectedVersion && validationState === 'error' && 'Validation unavailable'}
                      {validationState === 'ready' && emptySchedule && 'Empty version'}
                      {validationState === 'ready' && !emptySchedule && noClashes && 'Zero conflicts'}
                      {validationState === 'ready' && !emptySchedule && hasRoomOrFacultyClashes && 'Clashes detected'}
                      {validationState === 'ready' && !emptySchedule && hasHardViolationsOnly && 'Hard violations found'}
                    </h3>
                  </div>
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
                      className="text-xs font-semibold text-zinc-900 underline dark:text-zinc-100"
                    >
                      Retry
                    </button>
                  )}
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <ClashMetric label="Hard violations" value={validationState === 'ready' && !emptySchedule ? validation?.hard_violations : undefined} />
                  <ClashMetric label="Room clashes" value={validationState === 'ready' && !emptySchedule ? validation?.room_clashes : undefined} />
                  <ClashMetric label="Faculty clashes" value={validationState === 'ready' && !emptySchedule ? validation?.faculty_clashes : undefined} />
                </div>
              </div>
            </div>
          </section>
        )}

        {/* Right (5 cols): Needs Attention + Venue Inventory */}
        <div className={noVersions ? 'grid gap-4 lg:col-span-12 lg:grid-cols-2' : 'flex flex-col gap-4 lg:col-span-5'}>
          {noVersions ? (
            <MasterReadinessCard state={readinessState} report={readiness} emptySections={emptySections}
              onRetry={() => setReadinessRetry(attempt => attempt + 1)} />
          ) : (
            <NeedsAttentionCard
              state={scheduleOverviewState}
              overview={scheduleOverview}
              pendingState={pendingSubstitutionsState}
              pendingSubstitutions={pendingSubstitutions}
              versionId={selectedVersion}
              onRetry={retryOverview}
            />
          )}

          <section className={`${STRIPE_CARD} p-4 sm:p-5`}>
            <div className="mb-3 flex items-center justify-between gap-2 border-b border-zinc-200/80 pb-2.5 dark:border-white/[0.07]">
              <div className="flex items-center gap-2.5">
                <div className={MONO_ICON_TILE}>
                  <Building2 aria-hidden="true" className="h-3.5 w-3.5" />
                </div>
                <h3 className="text-sm font-semibold tracking-tight text-zinc-950 dark:text-white">Venue inventory</h3>
              </div>
              <Link href="/analytics?tab=space" className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-zinc-600 transition-colors hover:bg-zinc-100 hover:text-zinc-950 dark:text-zinc-400 dark:hover:bg-white/[0.06] dark:hover:text-white">
                Space analytics <ArrowRight aria-hidden="true" className="h-3 w-3" />
              </Link>
            </div>
            {metricsState === 'loading' ? (
              <div className="grid grid-cols-2 gap-2">
                {[0, 1, 2, 3].map((i) => <div key={i} className="h-5 animate-pulse rounded bg-zinc-100 dark:bg-white/[0.05]" />)}
              </div>
            ) : metricsState === 'error' ? (
              <div>
                <p role="alert" className="text-xs text-rose-700 dark:text-rose-300">Venue inventory could not be loaded.</p>
                <button type="button" onClick={() => setMetricsRetry((attempt) => attempt + 1)} className="mt-1.5 rounded-md text-xs font-semibold text-zinc-900 underline dark:text-zinc-100">
                  Retry inventory
                </button>
              </div>
            ) : (
              (() => {
                const venueItems = [
                  { label: 'Classrooms', value: roomTypes.classroom || 0, color: '#18181b', dot: 'bg-zinc-900 dark:bg-zinc-100' },
                  { label: 'Computer labs', value: roomTypes.computer_lab || 0, color: '#4f46e5', dot: 'bg-indigo-600 dark:bg-indigo-400' },
                  { label: 'GPU labs', value: roomTypes.gpu_lab || 0, color: '#52525b', dot: 'bg-zinc-600 dark:bg-zinc-400' },
                  { label: 'Project rooms', value: roomTypes.project_room || 0, color: '#71717a', dot: 'bg-zinc-500' },
                  ...(otherRooms > 0 ? [{ label: 'Other rooms', value: otherRooms, color: '#a1a1aa', dot: 'bg-zinc-400' }] : []),
                  { label: 'Virtual rooms', value: virtualRooms, color: '#d4d4d8', dot: 'bg-zinc-300 dark:bg-zinc-600' },
                ];
                const totalVenues = Math.max(1, venueItems.reduce((sum, item) => sum + item.value, 0));
                return (
                  <div className="space-y-3.5">
                    <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-zinc-100 dark:bg-white/[0.06] gap-0.5" aria-hidden="true">
                      {venueItems.filter((i) => i.value > 0).map((item) => (
                        <div
                          key={item.label}
                          title={`${item.label}: ${item.value}`}
                          style={{ width: `${(item.value / totalVenues) * 100}%`, backgroundColor: item.color }}
                          className="h-full first:rounded-l-full last:rounded-r-full transition-all duration-500"
                        />
                      ))}
                    </div>
                    <dl className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-2 xl:grid-cols-3 gap-x-4 gap-y-2.5">
                      {venueItems.map((item) => (
                        <InventoryRow key={item.label} label={item.label} value={item.value} dot={item.dot} />
                      ))}
                    </dl>
                  </div>
                );
              })()
            )}
          </section>
        </div>
      </motion.div>

      {/* Row 2: Weekly Room Schedule + Master Data Readiness */}
      {!noVersions && <motion.section
        aria-label="Weekly room use and master data readiness"
        className="grid grid-cols-1 gap-4 xl:grid-cols-2"
      >
        <RoomUsageCard
          state={scheduleOverviewError ? 'error' : scheduleOverviewState}
          overview={scheduleOverview}
          versionId={selectedVersion}
          error={scheduleOverviewError}
          selectedShiftCode={selectedCalendarShift}
          onSelectShift={setSelectedCalendarShift}
          onRetry={retryOverview}
        />
        <MasterReadinessCard
          emptySections={emptySections}
          state={readinessState}
          report={readiness}
          onRetry={() => setReadinessRetry((attempt) => attempt + 1)}
        />
      </motion.section>}

      {/* Row 3: Recent Generation Jobs + Recent Platform Activity */}
      <motion.div
        className="grid grid-cols-1 gap-4 xl:grid-cols-2"
      >
        <section aria-labelledby="dashboard-jobs-title" className={`${STRIPE_CARD} p-4 sm:p-5`}>
          <div className="flex items-center justify-between gap-3 border-b border-zinc-200/80 pb-3 dark:border-white/[0.07]">
            <div className="flex items-center gap-2.5">
              <div className={MONO_ICON_TILE}>
                <Sparkles aria-hidden="true" className="h-3.5 w-3.5" />
              </div>
              <h2 id="dashboard-jobs-title" className="text-sm font-semibold tracking-tight text-zinc-950 dark:text-white">Recent jobs</h2>
            </div>
            <button
              type="button"
              onClick={() => setJobsRetry((value) => value + 1)}
              disabled={jobsState === 'loading'}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-zinc-200 bg-white px-3 text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-50 disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-zinc-900/20 dark:border-white/[0.09] dark:bg-white/[0.04] dark:text-zinc-200 dark:hover:bg-white/[0.08]"
            >
              <RefreshCw aria-hidden="true" className={`h-3 w-3 ${jobsState === 'loading' ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
          {jobsState === 'loading' && recentJobs.length === 0 ? (
            <div role="status" className="mt-3 space-y-2" aria-live="polite" aria-label="Loading jobs">
              {[0, 1, 2].map((row) => (
                <div key={row} className="h-11 animate-pulse rounded-xl bg-zinc-100 dark:bg-white/[0.04]" />
              ))}
            </div>
          ) : jobsState === 'error' && recentJobs.length === 0 ? (
            <p role="alert" className="mt-4 text-xs font-medium text-rose-700 dark:text-rose-300">Generation jobs are unavailable.</p>
          ) : recentJobs.length === 0 ? (
            <p className="mt-4 text-xs text-zinc-500 dark:text-zinc-400">No recent generation jobs.</p>
          ) : (
            <ul className="mt-2 divide-y divide-zinc-200/70 dark:divide-white/[0.06]">
              {recentJobs.map((job) => {
                const title = job.request_kind === 'wizard' ? 'Wizard generation' : job.request_kind === 'solve_config' ? 'Configured solve' : 'Generation';
                const statusTone = jobStatusTone(job.status);
                const content = (
                  <div className="flex items-center justify-between gap-3 py-2.5">
                    <div className="flex items-center gap-2 min-w-0 flex-1">
                      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${job.status.toLowerCase() === 'failed' ? 'bg-rose-600 dark:bg-rose-400' : 'bg-zinc-400 dark:bg-zinc-500'}`} aria-hidden="true" />
                      <span className="text-xs font-medium text-zinc-900 dark:text-zinc-100 truncate">{title}</span>
                      {job.committed_version_id && (
                        <span className="rounded border border-zinc-200 bg-zinc-50 px-1.5 py-0.5 font-mono text-[10px] font-medium tabular-nums text-zinc-600 dark:border-white/10 dark:bg-white/[0.04] dark:text-zinc-300">
                          #{job.committed_version_id}
                        </span>
                      )}
                      <span className="hidden sm:inline text-[11px] tabular-nums text-zinc-500 dark:text-zinc-400 whitespace-nowrap">
                        {formatJobTimestamp(job.created_at)}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize ${statusTone}`}>
                        {job.status.replaceAll('_', ' ')}
                      </span>
                      {job.committed_version_id && (
                        <ArrowRight aria-hidden="true" className="h-3.5 w-3.5 text-zinc-400 transition-transform group-hover:translate-x-0.5 group-hover:text-zinc-900 dark:group-hover:text-white" />
                      )}
                    </div>
                  </div>
                );

                return (
                  <li key={job.run_id}>
                    {job.committed_version_id ? (
                      <Link
                        href={`/schedule?version_id=${job.committed_version_id}`}
                        className="group block rounded-lg px-2 transition-colors hover:bg-zinc-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-zinc-900/20 dark:hover:bg-white/[0.04]"
                      >
                        {content}
                      </Link>
                    ) : (
                      <div className="px-2">{content}</div>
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

      <footer aria-label="Additional dashboard links" className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-[#e3e8ee] pt-3 text-xs font-semibold text-[#475569] dark:border-slate-800 dark:text-slate-400">
        <span className="font-bold text-[#0d253d] dark:text-slate-200">Quick links:</span>
        <Link href="/analytics" className="inline-flex items-center gap-1.5 transition-colors hover:text-[#533afd] dark:hover:text-indigo-300"><BookOpen aria-hidden="true" className="h-3.5 w-3.5" /> Analytics</Link>
        <Link href="/export" className="inline-flex items-center gap-1.5 transition-colors hover:text-[#533afd] dark:hover:text-indigo-300"><ArrowRight aria-hidden="true" className="h-3.5 w-3.5" /> Exports</Link>
        <Link href="/telemetry" className="inline-flex items-center gap-1.5 transition-colors hover:text-[#533afd] dark:hover:text-indigo-300"><Radio aria-hidden="true" className="h-3.5 w-3.5" /> System telemetry</Link>
        <Link href="/onboarding" className="inline-flex items-center gap-1.5 transition-colors hover:text-[#533afd] dark:hover:text-indigo-300"><Building2 aria-hidden="true" className="h-3.5 w-3.5" /> College onboarding</Link>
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
    icon: 'border border-zinc-200/80 bg-zinc-100/80 text-zinc-700 dark:border-white/[0.08] dark:bg-white/[0.04] dark:text-zinc-300',
  },
  indigo: {
    icon: 'border border-zinc-200/80 bg-zinc-100/80 text-zinc-700 dark:border-white/[0.08] dark:bg-white/[0.04] dark:text-zinc-300',
  },
  amber: {
    icon: 'border border-zinc-200/80 bg-zinc-100/80 text-zinc-700 dark:border-white/[0.08] dark:bg-white/[0.04] dark:text-zinc-300',
  },
  rose: {
    icon: 'border border-zinc-200/80 bg-zinc-100/80 text-zinc-700 dark:border-white/[0.08] dark:bg-white/[0.04] dark:text-zinc-300',
  },
  emerald: {
    icon: 'border border-zinc-200/80 bg-zinc-100/80 text-zinc-700 dark:border-white/[0.08] dark:bg-white/[0.04] dark:text-zinc-300',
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
    ? 'border-rose-200/90 dark:border-rose-500/30'
    : 'border-zinc-200/85 dark:border-white/[0.08]';
  const valueTone = tone === 'danger'
    ? 'text-rose-700 dark:text-rose-400'
    : 'text-zinc-950 dark:text-zinc-50';

  return (
    <motion.article
      variants={staggerItem}
      className={`min-w-0 rounded-xl border bg-white p-4 dark:bg-[#0c0e12] ${borderAccent}`}
    >
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-medium text-zinc-600 dark:text-zinc-400">{label}</h2>
        <div className={`flex h-7 w-7 items-center justify-center rounded-lg ${palette.icon}`}>{icon}</div>
      </div>
      {value === '…' ? (
        <div role="status" className="mt-2 h-7 w-20 animate-pulse rounded-md bg-zinc-100 dark:bg-white/[0.05]" aria-label={`Loading ${label}`} />
      ) : (
        <div className={`mt-2 text-2xl font-semibold tracking-tight tabular-nums ${valueTone}`}>
          {typeof numericValue === 'number' ? <AnimatedNumber value={numericValue} /> : value}
        </div>
      )}
      <p className="mt-1 flex items-center gap-1.5 break-words text-xs text-zinc-500 dark:text-zinc-400">
        {tone === 'danger' && <span className="h-1.5 w-1.5 rounded-full bg-rose-600 dark:bg-rose-400 shrink-0" aria-hidden="true" />}
        {detail}
      </p>
    </motion.article>
  );
}

function RoomUsageCard({
  state,
  overview,
  versionId,
  error,
  selectedShiftCode,
  onSelectShift,
  onRetry,
}: {
  state: LoadState;
  overview: ScheduleOverview | null;
  versionId: number | null;
  error: string | null;
  selectedShiftCode: string | null;
  onSelectShift: (shiftCode: string) => void;
  onRetry: () => void;
}) {
  const shiftCodes = Object.keys(overview?.heatmapsByShift || {}).sort();
  const activeShiftCode = selectedShiftCode && shiftCodes.includes(selectedShiftCode)
    ? selectedShiftCode
    : shiftCodes[0];
  const shiftGrid = activeShiftCode ? overview?.heatmapsByShift[activeShiftCode] : undefined;
  const days = shiftGrid?.days || [];
  const periods = [...new Set(Object.values(shiftGrid?.periodsByDay || {}).flat())].sort((left, right) => left - right);
  const maxRooms = overview?.physicalRooms || 0;
  const workbenchHref = versionId ? `/schedule?version_id=${versionId}` : '/schedule';

  return (
    <article className={`min-w-0 p-4 sm:p-5 ${STRIPE_CARD}`}>
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2 border-b border-zinc-200/80 pb-3 dark:border-white/[0.07]">
        <div className="flex items-start gap-2.5">
          <div className={`${MONO_ICON_TILE} mt-0.5`}>
            <Calendar aria-hidden="true" className="h-3.5 w-3.5" />
          </div>
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold tracking-tight text-zinc-950 dark:text-white">Weekly room load</h2>
            {state === 'ready' && overview && shiftCodes.length > 1 && (
              <select
                aria-label="Calendar shift"
                value={activeShiftCode || ''}
                onChange={(event) => onSelectShift(event.target.value)}
                className="rounded-lg border border-zinc-200 bg-white px-2 py-1 text-xs font-medium text-zinc-800 dark:border-white/10 dark:bg-[#12151b] dark:text-zinc-100"
              >
                {shiftCodes.map((shiftCode) => <option key={shiftCode} value={shiftCode}>{shiftCode}</option>)}
              </select>
            )}
          </div>
        </div>
        {state === 'ready' && overview && (
          <div className="flex items-center gap-2">
            {overview.excludedGridEntries > 0 && (
              <span
                title={`${overview.excludedGridEntries} room assignment rows have no matching section shift/calendar or contain an invalid period span.`}
                className="rounded-full border border-zinc-200 bg-zinc-50 px-2.5 py-0.5 text-[11px] font-medium text-zinc-700 dark:border-white/10 dark:bg-white/[0.04] dark:text-zinc-300"
              >
                {overview.excludedGridEntries} excluded
              </span>
            )}
            <span className="rounded-full border border-zinc-200 bg-zinc-100/80 px-2.5 py-0.5 text-[11px] font-medium tabular-nums text-zinc-900 dark:border-white/10 dark:bg-white/[0.06] dark:text-zinc-100">
              {overview.bookedRoomPeriods.toLocaleString()} booked
            </span>
          </div>
        )}
      </div>

      {state === 'loading' ? (
        <div role="status" className="space-y-2 py-4" aria-live="polite" aria-label="Loading selected schedule">
          {[0, 1, 2, 3].map((row) => <div key={row} className="h-7 animate-pulse rounded-md bg-slate-100 dark:bg-slate-800" />)}
        </div>
      ) : state === 'error' ? (
        <div className="py-6 text-center">
          <p role="alert" className="text-xs text-rose-700 dark:text-rose-300">{error || 'Room schedule data is unavailable.'}</p>
          <Link href="/configure?tab=institution" className="mr-4 inline-block py-2 text-sm font-semibold text-blue-700 underline dark:text-blue-300">Review institution calendar</Link>
          <button type="button" onClick={onRetry} className="mt-2 rounded-md text-xs font-bold underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">Retry calendar and schedule</button>
        </div>
      ) : !overview ? (
        <p className="py-8 text-center text-xs text-slate-600 dark:text-slate-400">Select or generate a timetable version to view room bookings.</p>
      ) : overview.physicalRooms === 0 ? (
        <p className="py-8 text-center text-xs text-slate-600">No available physical rooms are registered.</p>
      ) : !shiftGrid || days.length === 0 || periods.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-600 dark:text-slate-400">No verified teaching coordinates are available for this shift.</p>
      ) : shiftGrid.bookedRoomPeriods === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/60 px-4 py-8 text-center dark:border-slate-700 dark:bg-slate-800/30">
          <Building2 aria-hidden="true" className="h-7 w-7 text-slate-400" />
          <p className="mt-2.5 text-xs font-bold text-slate-800 dark:text-slate-200">No physical-room assignments for this shift yet</p>
          <p className="mt-1 max-w-sm text-xs text-slate-600 dark:text-slate-400">
            0 of {(maxRooms * shiftGrid.coordinateCount).toLocaleString()} weekly room-periods are booked in {activeShiftCode}. Assign rooms in the workbench or run the solver to populate utilization.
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
          {activeShiftCode && <p className="mb-2 text-[11px] font-medium text-slate-600 dark:text-slate-400 tabular-nums">{activeShiftCode} · {shiftGrid.coordinateCount} slots</p>}
          <div className="mb-3 h-28 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={days.map((day) => ({
                  day,
                  booked: Object.values(shiftGrid.counts[day] || {}).reduce((sum, n) => sum + n, 0),
                }))}
                margin={{ top: 6, right: 8, left: -18, bottom: 0 }}
                accessibilityLayer={false}
              >
                <CartesianGrid vertical={false} strokeDasharray="3 3" stroke="rgba(148,163,184,0.22)" />
                <XAxis
                  dataKey="day"
                  interval={0}
                  tick={{ fontSize: 11, fill: '#64748b', fontWeight: 600 }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fontSize: 10, fill: '#64748b' }}
                  axisLine={false}
                  tickLine={false}
                  allowDecimals={false}
                />
                <RechartsTooltip
                  cursor={{ fill: 'rgba(83, 58, 253, 0.08)' }}
                  contentStyle={{
                    borderRadius: '8px',
                    border: '1px solid #cbd5e1',
                    fontSize: '12px',
                    boxShadow: '0 6px 14px -4px rgba(15, 23, 42, 0.14)',
                  }}
                />
                <Bar
                  dataKey="booked"
                  name="Booked room-periods"
                  fill="#4f46e5"
                  radius={[4, 4, 0, 0]}
                  maxBarSize={34}
                  isAnimationActive
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <div className="overflow-x-auto">
          <div role="table" aria-label="Physical room bookings by configured day and teaching period" className="min-w-[300px] space-y-1.5">
            <div role="rowgroup">
              <div role="row" style={{ gridTemplateColumns: `2.75rem repeat(${periods.length}, minmax(0, 1fr))` }} className="grid gap-1.5">
                <div role="columnheader" className="text-center text-[10px] font-bold text-slate-600 dark:text-slate-300">Day</div>
                {periods.map((period) => (
                  <div role="columnheader" key={period} className="py-1 text-center text-[10px] font-bold text-slate-600 dark:text-slate-400">P{period}</div>
                ))}
              </div>
            </div>
            <div role="rowgroup" className="space-y-1.5">
              {days.map((day) => (
                <div role="row" key={day} style={{ gridTemplateColumns: `2.75rem repeat(${periods.length}, minmax(0, 1fr))` }} className="grid gap-1.5">
                  <div role="rowheader" className="flex items-center text-[10px] font-extrabold text-slate-600 dark:text-slate-300">{day}</div>
                  {periods.map((period) => {
                const configured = shiftGrid.periodsByDay[day]?.includes(period) || false;
                const count = configured ? shiftGrid.counts[day]?.[period] || 0 : 0;
                return (
                  <div
                    role="cell"
                    key={`${day}-${period}`}
                    title={configured ? `${day} period ${period}: ${count} of ${maxRooms} available physical rooms booked` : `${day} period ${period}: no teaching coordinate in this shift calendar`}
                    aria-label={configured ? `${day}, period ${period}: ${count} of ${maxRooms} available physical rooms booked` : `${day}, period ${period}: not a configured teaching coordinate`}
                    className={`flex min-h-8 items-center justify-center rounded-md border text-[10px] font-bold tabular-nums ${configured ? roomLoadClass(count, maxRooms) : 'border-transparent bg-transparent text-slate-400'}`}
                  >
                    {configured ? count : '—'}
                  </div>
                );
                  })}
                </div>
              ))}
            </div>
          </div>
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[10px] text-zinc-500 dark:text-zinc-400">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm border border-zinc-200 bg-zinc-100 dark:border-zinc-700 dark:bg-zinc-800" />&lt;55%</span>
              <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm border border-indigo-200 bg-indigo-100 dark:border-indigo-700 dark:bg-indigo-950/70" />55–79%</span>
              <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm border border-indigo-500/40 bg-indigo-600/90" />80%+</span>
            </div>
            <span className="tabular-nums">{shiftGrid.bookedRoomPeriods.toLocaleString()} booked room-periods / {(maxRooms * shiftGrid.coordinateCount).toLocaleString()} configured grid capacity</span>
          </div>
          <div className="mt-3 border-t border-slate-100 pt-3 dark:border-slate-800">
            <h3 className="mb-2 text-[11px] font-extrabold uppercase tracking-wide text-slate-600 dark:text-slate-400">Most scheduled rooms</h3>
            {overview.busiestRooms.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {overview.busiestRooms.map((room) => (
                  <span key={room.code} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs dark:border-slate-700 dark:bg-slate-800">
                    <span className="font-bold text-slate-800 dark:text-slate-100">{room.code}</span>
                    <span className="text-slate-600 dark:text-slate-400">{room.periods} periods</span>
                  </span>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-600">No physical-room assignments in this version.</p>
            )}
          </div>
        </>
      )}
    </article>
  );
}

function roomLoadClass(count: number, total: number): string {
  if (count === 0) return 'border-zinc-100 bg-zinc-50 text-zinc-400 dark:border-white/[0.04] dark:bg-white/[0.02] dark:text-zinc-500';
  const load = total > 0 ? count / total : 0;
  if (load >= 0.8) return 'border-indigo-700 bg-indigo-600 text-white dark:border-indigo-500/60 dark:bg-indigo-500/80 dark:text-white';
  if (load >= 0.55) return 'border-indigo-200 bg-indigo-50 text-indigo-900 dark:border-indigo-500/30 dark:bg-indigo-500/20 dark:text-indigo-200';
  return 'border-zinc-200/80 bg-zinc-100/75 text-zinc-700 dark:border-white/[0.07] dark:bg-white/[0.04] dark:text-zinc-300';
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
      <div className="mb-3 flex items-center gap-2.5 border-b border-zinc-200/80 pb-3 dark:border-white/[0.07]">
        <div className={MONO_ICON_TILE}>
          <AlertTriangle aria-hidden="true" className="h-3.5 w-3.5" />
        </div>
        <h2 className="text-sm font-semibold tracking-tight text-zinc-950 dark:text-white">Needs attention</h2>
      </div>

      {state === 'loading' ? (
        <p className="py-6 text-xs text-slate-600" aria-live="polite">Checking schedule assignments…</p>
      ) : state === 'error' ? (
        <div className="py-4">
          <p role="alert" className="text-xs text-rose-700 dark:text-rose-300">Schedule checks could not be loaded.</p>
          <button type="button" onClick={onRetry} className="mt-2 rounded-md text-xs font-bold text-blue-700 underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-blue-300">Retry schedule checks</button>
        </div>
      ) : !overview ? (
        <p className="py-6 text-xs text-slate-600 dark:text-slate-400">No timetable version selected for assignment checks.</p>
      ) : overview.assignments === 0 ? (
        <p className="py-6 text-xs text-slate-600 dark:text-slate-400">This version has no schedule entries to check. Generate or import a timetable before reviewing assignment quality.</p>
      ) : overview.assignments > 0 && issueCount === 0 && pendingState === 'ready' && pendingSubstitutions === 0 ? (
        <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-emerald-950 dark:border-emerald-900/70 dark:bg-emerald-950/40 dark:text-emerald-100">
          <CheckCircle2 aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
          <p className="text-xs font-semibold">No missing room or faculty assignments, room-catalog mismatches, unavailable-room assignments, or capacity warnings were found in the loaded schedule rows.</p>
        </div>
      ) : (
        (() => {
          const checks = [
            { label: 'Missing room', count: overview.missingRooms, href: reviewHref },
            { label: 'Missing faculty', count: overview.missingFaculty, href: reviewHref },
            { label: 'Unknown rooms', count: overview.unknownRooms, href: reviewHref },
            { label: 'Unavailable rooms', count: overview.unavailableRooms, href: reviewHref },
            { label: 'Capacity mismatches', count: overview.overCapacity, href: reviewHref },
          ];
          const activeChecks = checks.filter((c) => c.count > 0);
          const clearCount = checks.length - activeChecks.length;
          return (
            <div className="space-y-2">
              <ul className="space-y-1">
                {activeChecks.map((item) => (
                  <IssueRow key={item.label} label={item.label} count={item.count} href={item.href} />
                ))}
                {pendingState === 'ready' && pendingSubstitutions !== null && pendingSubstitutions > 0 && (
                  <IssueRow label="Pending substitutions" count={pendingSubstitutions} href="/agent" />
                )}
              </ul>
              <div className="flex items-center justify-between pt-2 border-t border-slate-200/70 dark:border-[#23262d] text-xs text-slate-600 dark:text-slate-400">
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
                  {clearCount} other check{clearCount === 1 ? '' : 's'} clear
                </span>
                <span className="tabular-nums">
                  {pendingState === 'loading' ? '…' : pendingState === 'error' ? 'Queue n/a' : `${pendingSubstitutions ?? 0} substitutions`}
                </span>
              </div>
            </div>
          );
        })()
      )}
    </article>
  );
}

function IssueRow({ label, count, href }: { label: string; count: number; href: string }) {
  return (
    <li>
      <Link href={href} className="group flex items-center justify-between gap-3 rounded-xl px-2.5 py-2 text-xs transition-colors hover:bg-[#f6f9fc] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:hover:bg-slate-800/60">
        <span className="font-medium text-[#273951] group-hover:text-[#0d253d] dark:text-slate-200">{label}</span>
        <span
          className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold tabular-nums ${
            count > 0
              ? 'border-rose-200/90 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-200'
              : 'border-zinc-200 bg-zinc-50 text-zinc-600 dark:border-white/10 dark:bg-white/[0.04] dark:text-zinc-400'
          }`}
        >
          {count}
        </span>
      </Link>
    </li>
  );
}

const READINESS_SHORT_LABELS: Record<string, string> = {
  CATALOG_ASSIGNMENT_DEMAND_MISMATCH: 'Demand sync',
  MISSING_INSTRUCTOR: 'No instructor',
  MISSING_CO_INSTRUCTOR: 'Co-instructor',
  POTENTIAL_FACULTY_CAP_EXCEEDED: 'Workload cap',
  QUOTA_COMPARISON_UNVERIFIED: 'Quota check',
  COHORT_VENUE: 'Cohort venue',
  ANCHOR_VENUE: 'Anchor venue',
  MISSING_PROTECTION: 'Time locks',
};

function MasterReadinessCard({ state, report, onRetry, emptySections }: { state: LoadState; report: MasterReadiness | null; onRetry: () => void; emptySections: boolean }) {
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
      <div className="flex items-center justify-between gap-3 border-b border-zinc-200/80 pb-3 dark:border-white/[0.07]">
        <div className="flex items-center gap-2.5 flex-1 min-w-0">
          <div className={MONO_ICON_TILE}>
            <ShieldAlert aria-hidden="true" className="h-3.5 w-3.5" />
          </div>
          <h2 id="dashboard-readiness-title" className="text-sm font-semibold tracking-tight text-zinc-950 dark:text-white truncate">Master data readiness</h2>
        </div>
        <Link href="/configure" className="inline-flex shrink-0 whitespace-nowrap items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium text-zinc-600 transition-colors hover:bg-zinc-100 hover:text-zinc-950 dark:text-zinc-400 dark:hover:bg-white/[0.06] dark:hover:text-white">
          Review <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
        </Link>
      </div>
      {state === 'loading' ? (
        <div role="status" className="mt-4 grid gap-2 md:grid-cols-2" aria-live="polite" aria-label="Checking master data">
          {[0, 1, 2, 3].map((item) => (
            <div key={item} className="h-20 animate-pulse rounded-xl bg-slate-100 dark:bg-slate-800" />
          ))}
        </div>
      ) : state === 'error' || !report ? (
        <div className="py-4">
          <p role="alert" className="text-xs font-medium text-rose-700 dark:text-rose-300">Master-data readiness could not be evaluated.</p>
          <button type="button" onClick={onRetry} className="mt-2 rounded-md text-xs font-bold text-blue-700 underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-blue-300">Retry readiness check</button>
        </div>
      ) : report.issues.length === 0 && emptySections ? (
        <p className="py-4 text-sm">No sections are registered. <Link className="font-semibold underline" href="/configure?tab=sections">Set up sections</Link> to check teaching assignments.</p>
      ) : report.issues.length === 0 ? (
        <p className="flex items-center gap-2 py-4 text-xs font-semibold text-emerald-800 dark:text-emerald-200">
          <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
          No findings in this master-data check. Policy approval and solver feasibility remain separate checks.
        </p>
      ) : (
        <div className="pt-3 space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-xs tabular-nums">
            <span className="rounded-full border border-zinc-200 bg-zinc-50 px-2.5 py-0.5 font-medium text-zinc-800 dark:border-white/10 dark:bg-white/[0.04] dark:text-zinc-200">
              {report.issues.length} findings
            </span>
            <span className="rounded-full border border-rose-200/90 bg-rose-50 px-2.5 py-0.5 font-medium text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-200">
              {errors.length} errors
            </span>
            <span className="rounded-full border border-zinc-200 bg-zinc-100/80 px-2.5 py-0.5 font-medium text-zinc-700 dark:border-white/10 dark:bg-white/[0.05] dark:text-zinc-300">
              {report.issues.filter((i) => i.decision_status === 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED').length} approval req.
            </span>
          </div>
          {issueGroups.length > 0 && (
            <div
              className="h-36 w-full rounded-lg border border-zinc-200/70 bg-zinc-50/50 px-2 py-2 dark:border-white/[0.07] dark:bg-white/[0.02]"
              aria-hidden="true"
              ref={(el) => {
                if (el) {
                  el.setAttribute('inert', '');
                  el.querySelectorAll('[tabindex]').forEach((n) => n.setAttribute('tabindex', '-1'));
                }
              }}
            >
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  layout="vertical"
                  accessibilityLayer={false}
                  data={issueGroups.slice(0, 5).map((g) => ({
                    name: READINESS_SHORT_LABELS[g.code] || g.code.replaceAll('_', ' ').slice(0, 14),
                    count: g.count,
                    fill: g.errorCount > 0 ? '#e11d48' : '#71717a',
                  }))}
                  margin={{ top: 2, right: 20, left: 4, bottom: 2 }}
                >
                  <XAxis type="number" hide />
                  <YAxis type="category" dataKey="name" width={104} tick={{ fontSize: 11, fill: '#71717a' }} axisLine={false} tickLine={false} />
                  <Bar dataKey="count" radius={[0, 4, 4, 0]} barSize={14} isAnimationActive>
                    {issueGroups.slice(0, 5).map((g) => (
                      <Cell key={g.code} fill={g.errorCount > 0 ? '#e11d48' : '#71717a'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="divide-y divide-zinc-200/70 dark:divide-white/[0.06] border-t border-zinc-200/70 dark:border-white/[0.06]">
            {issueGroups.slice(0, 4).map((group) => (
              <Link
                key={group.code}
                href="/configure"
                title={group.example}
                className="group flex items-center justify-between gap-3 py-2 text-xs transition-colors hover:text-zinc-950 dark:hover:text-white"
              >
                <span className="font-medium text-zinc-800 dark:text-zinc-200 truncate">
                  {READINESS_SHORT_LABELS[group.code] || group.code.replaceAll('_', ' ').toLowerCase()}
                </span>
                <span
                  className={`shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-medium tabular-nums ${
                    group.errorCount > 0
                      ? 'border-rose-200/90 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-200'
                      : 'border-zinc-200 bg-zinc-50 text-zinc-700 dark:border-white/10 dark:bg-white/[0.04] dark:text-zinc-300'
                  }`}
                >
                  {group.count}
                </span>
              </Link>
            ))}
          </div>
          {issueGroups.length > 4 && (
            <Link
              href="/configure"
              className="inline-flex items-center gap-1 text-xs font-medium text-[#533afd] hover:underline dark:text-indigo-300"
            >
              +{issueGroups.length - 4} more in Master Data <ArrowRight aria-hidden="true" className="h-3 w-3" />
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
      <div className="mb-2 flex items-center justify-between gap-3 border-b border-zinc-200/80 pb-3 dark:border-white/[0.07]">
        <div className="flex items-center gap-2.5">
          <div className={MONO_ICON_TILE}>
            <Radio aria-hidden="true" className="h-3.5 w-3.5" />
          </div>
          <h2 id="dashboard-activity-title" className="text-sm font-semibold tracking-tight text-zinc-950 dark:text-white">Activity</h2>
        </div>
        <Link href="/telemetry" className="whitespace-nowrap rounded-lg px-2.5 py-1 text-xs font-medium text-zinc-600 transition-colors hover:bg-zinc-100 hover:text-zinc-950 dark:text-zinc-400 dark:hover:bg-white/[0.06] dark:hover:text-white">Logs <ArrowRight aria-hidden="true" className="inline h-3.5 w-3.5" /></Link>
      </div>
      {state === 'loading' ? (
        <div role="status" className="mt-3 space-y-2" aria-live="polite" aria-label="Loading activity">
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
        <p className="py-4 text-xs text-[#475569] dark:text-slate-400">No recent activity events were returned.</p>
      ) : (
        <ul className="divide-y divide-[#e3e8ee]/70 dark:divide-slate-800">
          {events.map((event) => (
            <li key={event.id}>
              <Link
                href={event.link}
                title={event.description}
                className="group flex items-center justify-between gap-3 rounded-lg px-2 py-2.5 transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:hover:bg-[#161920]"
              >
                <div className="flex items-center gap-2 min-w-0 flex-1">
                  <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${eventTone(event.type)}`}>{event.category}</span>
                  <p className="truncate text-xs font-medium text-slate-900 group-hover:text-[#533afd] dark:text-slate-100 dark:group-hover:text-indigo-300">{event.title}</p>
                </div>
                <time className="shrink-0 text-[11px] tabular-nums text-slate-500 dark:text-slate-400">{event.timestamp}</time>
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
    return 'border-rose-200/90 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-200';
  }
  if (normalized === 'published' || normalized === 'completed' || normalized === 'succeeded') {
    return 'border-zinc-300 bg-zinc-900 text-white dark:border-white/15 dark:bg-white dark:text-zinc-950';
  }
  if (normalized === 'running' || normalized === 'queued' || normalized === 'validating') {
    return 'border-indigo-200 bg-indigo-50 text-indigo-800 dark:border-indigo-500/30 dark:bg-indigo-500/15 dark:text-indigo-200';
  }
  return 'border-zinc-200 bg-zinc-50 text-zinc-700 dark:border-white/10 dark:bg-white/[0.04] dark:text-zinc-300';
}

function eventTone(type: string): string {
  if (type === 'critical') return 'border border-rose-200/90 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-200';
  return 'border border-zinc-200 bg-zinc-100/80 text-zinc-700 dark:border-white/10 dark:bg-white/[0.05] dark:text-zinc-300';
}

function ValidationIcon({ state, hasClashes, empty }: { state: LoadState; hasClashes: boolean; empty: boolean }) {
  if (state === 'loading') return <LoaderCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 animate-spin text-zinc-500" />;
  if (state === 'error') return <AlertTriangle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-zinc-500" />;
  if (empty) return <Calendar aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-zinc-500" />;
  return hasClashes
    ? <AlertTriangle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-rose-600 dark:text-rose-400" />
    : <CheckCircle2 aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-zinc-900 dark:text-zinc-100" />;
}

function ClashMetric({ label, value }: { label: string; value?: number }) {
  const hasIssues = typeof value === 'number' && value > 0;
  return (
    <div
      className={`rounded-lg border px-3 py-2.5 transition-colors ${
        hasIssues
          ? 'border-rose-200/90 bg-white dark:border-rose-500/30 dark:bg-[#0e1015]'
          : 'border-zinc-200/80 bg-white dark:border-white/[0.08] dark:bg-[#0e1015]'
      }`}
    >
      <p className="text-[11px] font-medium text-zinc-600 dark:text-zinc-400">{label}</p>
      <p className={`mt-0.5 text-lg font-semibold tabular-nums ${hasIssues ? 'text-rose-700 dark:text-rose-400' : 'text-zinc-950 dark:text-white'}`}>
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
