'use client';
import { authenticatedFetch } from '@/lib/auth';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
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
  Sparkles,
  Users,
} from 'lucide-react';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { sortVersionsByOrder, pickDefaultVersion } from '@/lib/versionSort';
import { VfstrLogo } from '@/components/ui/VfstrLogo';
import { getActiveVersion, saveActiveVersion } from '@/lib/persistence';
import type { Room, Section } from '@/lib/types';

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
  roomPeriodUse: number | null;
  bookedRoomPeriods: number;
  physicalRooms: number;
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

function isVersionRecord(value: unknown): value is VersionRecord {
  if (!value || typeof value !== 'object') return false;
  const record = value as Record<string, unknown>;
  return typeof record.id === 'number';
}

function isDashboardMetrics(value: unknown): value is DashboardMetrics {
  return Boolean(value && typeof value === 'object');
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
    && typeof room.capacity === 'number';
}

function isScheduleEntry(value: unknown): value is ScheduleEntry {
  if (!value || typeof value !== 'object') return false;
  const entry = value as Record<string, unknown>;
  return typeof entry.day === 'string'
    && typeof entry.period === 'number'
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

function isSelfDirectedEntry(entry: ScheduleEntry, roomCode: string): boolean {
  const rawType = String(
    entry.entry_type || entry.subject_type || entry.subjectType || entry.type || ''
  ).trim().toUpperCase();
  const rawSub = String(
    entry.subjectCode || entry.subject_code || entry.subject || ''
  ).trim().toUpperCase();
  const selfTypes = new Set(['LIBRARY', 'SL', 'EL', 'SL_EL', 'COUNSELLING', 'COUNSEL', 'MENTORING', 'IIC', 'CRT', 'VIRTUAL']);
  if (selfTypes.has(rawType)) return true;
  if (roomCode.includes('VIRTUAL')) return true;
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
    !(room.room_type || room.type || '').toLowerCase().includes('virtual') && room.is_available !== false,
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

  for (const entry of entries) {
    const roomCode = typeof entry.room === 'string' ? entry.room.trim().toUpperCase() : '';
    const normRoomCode = normalizeRoomKey(roomCode);
    const selfDirected = isSelfDirectedEntry(entry, roomCode);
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
    if (!['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'].includes(day)) continue;
    const firstPeriod = Math.max(1, Math.min(8, Math.trunc(entry.period)));
    const span = Math.max(1, Math.min(4, Math.trunc(entry.span_periods || 1)));
    const roomKey = room.code.trim().toUpperCase();
    for (let period = firstPeriod; period < Math.min(9, firstPeriod + span); period += 1) {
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

  const totalRoomPeriods = physicalRooms.length * days.length * 8;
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
    roomPeriodUse: totalRoomPeriods > 0 ? Math.round((roomSlots.size / totalRoomPeriods) * 1000) / 10 : null,
    bookedRoomPeriods: roomSlots.size,
    physicalRooms: physicalRooms.length,
    heatmap,
    busiestRooms,
  };
}

function versionLabel(version: VersionRecord): string {
  return version.version_label || `Version #${version.id}`;
}

export default function DashboardPage() {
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
          .filter((event) => event.category === 'Solver' || event.category === 'Alerts')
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

  return (
    <main className="w-full max-w-full space-y-4 pb-10">
      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-blue-900 via-indigo-900 to-purple-900 p-4 text-white shadow-lg sm:p-5">
        <div className="pointer-events-none absolute right-0 top-0 h-64 w-64 translate-x-12 -translate-y-12 rounded-full bg-blue-500/10 blur-3xl" />
        <div className="relative z-10 flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
          <div className="flex items-start gap-3">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-white/20 bg-slate-900/90 p-1 shadow-md">
              <VfstrLogo className="h-8 w-8" />
            </div>
            <div>
              <div className="mb-1 inline-flex items-center gap-1.5 rounded-full border border-white/20 bg-white/10 px-2.5 py-0.5 text-[11px] font-semibold text-blue-200 backdrop-blur">
                <Sparkles aria-hidden="true" className="h-3 w-3 text-amber-400" />
                <span>VFSTR ACSE Timetable Scheduler</span>
                <span aria-hidden="true">·</span>
                <span>Live Department Operations</span>
              </div>
              <h1 className="mb-1 text-xl font-black tracking-tight md:text-2xl">
                Department Operations Overview
              </h1>
              <p className="max-w-2xl text-xs font-medium leading-relaxed text-blue-200">
                Track schedule coverage, room use, validation, and operational issues for the selected timetable.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 lg:shrink-0">
            <Link href="/ai-scheduler" className="inline-flex cursor-pointer items-center justify-center gap-2 whitespace-nowrap rounded-xl bg-blue-600 px-4 py-2.5 text-xs font-bold text-white shadow-xs transition-colors hover:bg-blue-700">
              <Sparkles aria-hidden="true" className="h-3.5 w-3.5" /> Generate Schedule
            </Link>
            <Link href="/schedule" className="inline-flex cursor-pointer items-center justify-center gap-1.5 whitespace-nowrap rounded-xl border border-white/20 bg-white/10 px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-white/20">
              Open Workbench <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </section>

      <section aria-label="Selected timetable metrics" className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
        <StatCard
          label="Schedule rows"
          value={scheduleMetric(scheduleOverviewState, scheduleOverview?.assignments)}
          detail={selectedVersion ? `Assignments in ${selectedLabel}` : 'Selected timetable assignments'}
          icon={<Calendar aria-hidden="true" className="h-4 w-4 text-blue-600" />}
        />
        <StatCard
          label="Sections represented"
          value={scheduleOverviewState === 'ready' && scheduleOverview
            ? `${scheduleOverview.representedSections} / ${scheduleOverview.activeSections}`
            : scheduleOverviewState === 'loading' ? '…' : '—'}
          detail="At least one scheduled assignment"
          icon={<Users aria-hidden="true" className="h-4 w-4 text-indigo-600" />}
        />
        <StatCard
          label="Missing room"
          value={scheduleMetric(scheduleOverviewState, scheduleOverview?.missingRooms)}
          detail="Assignment rows without a room"
          icon={<Building2 aria-hidden="true" className="h-4 w-4 text-amber-600" />}
        />
        <StatCard
          label="Missing faculty"
          value={scheduleMetric(scheduleOverviewState, scheduleOverview?.missingFaculty)}
          detail="Assignment rows without faculty"
          icon={<GraduationCap aria-hidden="true" className="h-4 w-4 text-rose-600" />}
        />
        <StatCard
          label="Room-period use"
          value={scheduleOverviewState === 'ready' && typeof scheduleOverview?.roomPeriodUse === 'number'
            ? `${scheduleOverview.roomPeriodUse}%`
            : scheduleOverviewState === 'loading' ? '…' : '—'}
          detail={scheduleOverviewState === 'ready' && scheduleOverview
            ? `${scheduleOverview.bookedRoomPeriods.toLocaleString()} / ${(scheduleOverview.physicalRooms * 48).toLocaleString()} room periods`
            : 'Weekly physical room capacity'}
          icon={<Building2 aria-hidden="true" className="h-4 w-4 text-emerald-600" />}
        />
      </section>

      <section aria-label="Department context" className="flex flex-wrap items-center gap-x-5 gap-y-1 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs dark:border-slate-800 dark:bg-slate-900">
        <span className="font-extrabold text-slate-800 dark:text-slate-100">Department context</span>
        <ContextMetric label="Students" value={metricValue(metricsState, metrics?.total_students)} />
        <ContextMetric label="Faculty records" value={metricValue(metricsState, metrics?.total_faculty)} />
        <ContextMetric label="Sections" value={metricValue(metricsState, metrics?.total_sections)} />
        <ContextMetric label="Non-virtual rooms" value={metricValue(metricsState, physicalRoomRecords)} />
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900 sm:p-5">
        <div className="flex flex-col gap-3 border-b border-slate-100 pb-3 dark:border-slate-800 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-500/10 text-blue-600 dark:text-blue-400">
              <Calendar aria-hidden="true" className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-extrabold tracking-tight text-slate-900 dark:text-white">Schedule validation</h2>
              <p className="text-xs font-medium text-slate-500 dark:text-slate-400">
                Room and faculty clash checks for the selected version.
              </p>
            </div>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <label htmlFor="dashboard-version" className="sr-only">Schedule version</label>
            <select
              id="dashboard-version"
              value={selectedVersion ?? ''}
              onChange={(event) => chooseVersion(Number(event.target.value))}
              disabled={versions.length === 0}
              className="min-w-0 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs font-bold text-slate-800 outline-none transition focus-visible:ring-2 focus-visible:ring-blue-500 disabled:opacity-60 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 sm:min-w-64"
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
              className="inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-xl bg-blue-600 px-3.5 py-2.5 text-xs font-bold text-white transition-colors hover:bg-blue-700"
            >
              Open Workbench <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>

        <div className="grid gap-4 pt-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(260px,0.8fr)]">
          <div aria-live="polite" aria-busy={validationState === 'loading' || versionsState === 'loading'}>
            <div className={`flex items-start gap-3 rounded-xl border p-3.5 ${
              validationState === 'ready' && !emptySchedule && noClashes
                ? 'border-emerald-200 bg-emerald-50 text-emerald-950 dark:border-emerald-900/70 dark:bg-emerald-950/40 dark:text-emerald-100'
                : validationState === 'ready' && !emptySchedule
                  ? 'border-amber-200 bg-amber-50 text-amber-950 dark:border-amber-900/70 dark:bg-amber-950/40 dark:text-amber-100'
                  : 'border-slate-200 bg-slate-50 text-slate-800 dark:border-slate-700 dark:bg-slate-800/60 dark:text-slate-100'
            }`}>
              <ValidationIcon
                state={selectedVersion ? validationState : versionsState === 'loading' ? 'loading' : 'error'}
                hasClashes={!noClashes}
                empty={emptySchedule}
              />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-extrabold">
                  {!selectedVersion && versionsState === 'loading' && 'Loading schedule versions…'}
                  {!selectedVersion && versionsState === 'error' && 'Schedule versions unavailable'}
                  {!selectedVersion && versionsState === 'ready' && 'No schedule versions found'}
                  {selectedVersion && validationState === 'loading' && 'Loading validation report…'}
                  {selectedVersion && validationState === 'error' && 'Validation report unavailable'}
                  {validationState === 'ready' && emptySchedule && 'No timetable entries to validate'}
                  {validationState === 'ready' && !emptySchedule && noClashes && 'No room or faculty clashes reported'}
                  {validationState === 'ready' && !emptySchedule && !noClashes && 'Clashes found in this version'}
                </p>
                <p className="mt-0.5 text-xs opacity-80">
                  {!selectedVersion && versionsState === 'loading' && 'Loading available timetable versions.'}
                  {!selectedVersion && versionsState === 'error' && 'The version list could not be loaded.'}
                  {!selectedVersion && versionsState === 'ready' && 'Create or import a timetable version to see its clash report.'}
                  {selectedVersion && validationState === 'loading' && `Checking ${selectedLabel}.`}
                  {selectedVersion && validationState === 'error' && `We could not load the report for ${selectedLabel}.`}
                  {validationState === 'ready' && emptySchedule && `${selectedLabel} has no entries, so a zero-clash result cannot be confirmed.`}
                  {validationState === 'ready' && !emptySchedule && `Report for ${validation?.version_label || selectedLabel}. This covers room and faculty clashes only.`}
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

            <div className="mt-3 grid grid-cols-2 gap-2.5">
              <ClashMetric label="Reported room clashes" value={validationState === 'ready' && !emptySchedule ? validation?.room_clashes : undefined} />
              <ClashMetric label="Reported faculty clashes" value={validationState === 'ready' && !emptySchedule ? validation?.faculty_clashes : undefined} />
            </div>
            <p className="mt-2 text-[11px] text-slate-500 dark:text-slate-400">
              This report does not certify every timetable rule or constraint.
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 dark:border-slate-800 dark:bg-slate-800/40">
            <div className="mb-3 flex items-center gap-2">
              <Building2 aria-hidden="true" className="h-4 w-4 text-blue-600 dark:text-blue-400" />
              <h3 className="text-xs font-extrabold text-slate-800 dark:text-slate-100">Venue inventory</h3>
            </div>
            {metricsState === 'loading' ? (
              <p className="text-xs text-slate-500">Loading venue counts…</p>
            ) : metricsState === 'error' ? (
              <div>
                <p role="alert" className="text-xs text-rose-700 dark:text-rose-300">Venue inventory could not be loaded.</p>
                <button
                  type="button"
                  onClick={() => setMetricsRetry((attempt) => attempt + 1)}
                  className="mt-1.5 rounded-md text-xs font-bold text-blue-700 underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-blue-300"
                >
                  Retry inventory
                </button>
              </div>
            ) : (
              <dl className="space-y-2">
                <InventoryRow label="Classrooms" value={roomTypes.classroom || 0} />
                <InventoryRow label="Computer labs" value={roomTypes.computer_lab || 0} />
                <InventoryRow label="GPU labs" value={roomTypes.gpu_lab || 0} />
                <InventoryRow label="Project rooms" value={roomTypes.project_room || 0} />
                {otherRooms > 0 && <InventoryRow label="Other rooms" value={otherRooms} />}
                <InventoryRow label="Virtual rooms" value={virtualRooms} />
              </dl>
            )}
            <Link href="/analytics?tab=space" className="mt-3 inline-flex items-center gap-1 text-xs font-bold text-blue-700 hover:text-blue-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-blue-300">
              View space analytics <ArrowRight aria-hidden="true" className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </section>

      <section aria-label="Weekly room use and action queue" className="grid gap-4 xl:grid-cols-2">
        <RoomUsageCard state={scheduleOverviewState} overview={scheduleOverview} />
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
      </section>

      <RecentActivityCard
        state={systemEventsState}
        events={systemEvents}
        onRetry={() => {
          setSystemEventsState('loading');
          setEventsRetry((attempt) => attempt + 1);
        }}
      />

      <section aria-label="Additional dashboard links" className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs font-semibold text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
        <span className="font-extrabold text-slate-800 dark:text-slate-100">More:</span>
        <Link href="/analytics" className="inline-flex items-center gap-1.5 hover:text-blue-700 dark:hover:text-blue-300"><BookOpen aria-hidden="true" className="h-3.5 w-3.5" /> Analytics</Link>
        <Link href="/export" className="inline-flex items-center gap-1.5 hover:text-blue-700 dark:hover:text-blue-300"><ArrowRight aria-hidden="true" className="h-3.5 w-3.5" /> Exports</Link>
        <Link href="/telemetry" className="inline-flex items-center gap-1.5 hover:text-blue-700 dark:hover:text-blue-300"><Radio aria-hidden="true" className="h-3.5 w-3.5" /> System telemetry</Link>
      </section>
    </main>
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

function ContextMetric({ label, value }: { label: string; value: string }) {
  return (
    <span className="text-slate-600 dark:text-slate-300">
      {label} <strong className="font-extrabold text-slate-900 dark:text-white">{value}</strong>
    </span>
  );
}

function StatCard({ label, value, detail, icon }: { label: string; value: string; detail: string; icon: React.ReactNode }) {
  return (
    <article className="space-y-1 rounded-xl border border-slate-200 bg-white p-3 shadow-xs dark:border-slate-800 dark:bg-slate-900">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-[11px] font-black uppercase tracking-wider text-slate-500 dark:text-slate-400">{label}</h2>
        <div className="rounded-lg border border-slate-100 bg-slate-50 p-1.5 dark:border-slate-700 dark:bg-slate-800">{icon}</div>
      </div>
      <div className="text-xl font-black tracking-tight text-slate-900 dark:text-white">{value}</div>
      <p className="truncate text-xs font-medium text-slate-500 dark:text-slate-400">{detail}</p>
    </article>
  );
}

function RoomUsageCard({ state, overview }: { state: LoadState; overview: ScheduleOverview | null }) {
  const days = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
  const periods = [1, 2, 3, 4, 5, 6, 7, 8];
  const maxRooms = overview?.physicalRooms || 0;

  return (
    <article className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900 sm:p-5">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3 dark:border-slate-800">
        <div>
          <h2 className="text-sm font-extrabold text-slate-900 dark:text-white">Weekly room schedule</h2>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">Available physical rooms booked in each day and period.</p>
        </div>
        {state === 'ready' && overview?.roomPeriodUse !== null && (
          <span className="rounded-lg bg-blue-50 px-2.5 py-1 text-xs font-extrabold text-blue-800 dark:bg-blue-950/50 dark:text-blue-200">
            {overview?.roomPeriodUse}% weekly room-period use
          </span>
        )}
      </div>

      {state === 'loading' ? (
        <p className="py-8 text-center text-xs text-slate-500" aria-live="polite">Loading selected schedule…</p>
      ) : state === 'error' ? (
        <p role="alert" className="py-8 text-center text-xs text-rose-700 dark:text-rose-300">Room schedule data is unavailable.</p>
      ) : !overview ? (
        <p className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">Select or generate a timetable version to view room bookings.</p>
      ) : overview.physicalRooms === 0 ? (
        <p className="py-8 text-center text-xs text-slate-500">No available physical rooms are registered.</p>
      ) : (
        <>
          <div className="overflow-x-auto">
          <div role="table" aria-label="Physical room bookings by weekday and period" className="min-w-[360px] space-y-1.5">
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
              <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-xs border border-blue-200 bg-blue-50 dark:border-blue-800 dark:bg-blue-950/60" />&lt;55%</span>
              <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-xs border border-amber-200 bg-amber-50 dark:border-amber-800 dark:bg-amber-950/60" />55–79%</span>
              <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-xs border border-rose-200 bg-rose-50 dark:border-rose-800 dark:bg-rose-950/60" />80%+</span>
            </div>
            <span>{overview.bookedRoomPeriods.toLocaleString()} booked room-periods / {(maxRooms * 48).toLocaleString()} grid capacity</span>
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
    <article className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900 sm:p-5">
      <div className="mb-3 flex items-center gap-2 border-b border-slate-100 pb-3 dark:border-slate-800">
        <AlertTriangle aria-hidden="true" className="h-4 w-4 text-amber-600" />
        <div>
          <h2 className="text-sm font-extrabold text-slate-900 dark:text-white">Needs attention</h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">Assignment and resource checks for this version.</p>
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
      ) : issueCount === 0 && pendingState === 'ready' && pendingSubstitutions === 0 ? (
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
              <Link href="/agent" className={`font-extrabold ${pendingSubstitutions > 0 ? 'text-amber-700 dark:text-amber-300' : 'text-slate-600 dark:text-slate-300'}`}>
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
      <Link href={href} className="flex items-center justify-between gap-3 rounded-lg px-2.5 py-2 text-xs transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:hover:bg-slate-800/60">
        <span className="text-slate-700 dark:text-slate-200">{label}</span>
        <span className={`font-extrabold tabular-nums ${count > 0 ? 'text-amber-700 dark:text-amber-300' : 'text-slate-500 dark:text-slate-400'}`}>{count}</span>
      </Link>
    </li>
  );
}

function RecentActivityCard({ state, events, onRetry }: { state: LoadState; events: SystemEvent[]; onRetry: () => void }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs dark:border-slate-800 dark:bg-slate-900 sm:p-5" aria-labelledby="dashboard-activity-title">
      <div className="mb-3 flex items-center justify-between gap-3 border-b border-slate-100 pb-3 dark:border-slate-800">
        <div>
          <h2 id="dashboard-activity-title" className="text-sm font-extrabold text-slate-900 dark:text-white">Recent solver &amp; dispatch activity</h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">Latest recorded solver runs and substitution dispatches.</p>
        </div>
        <Link href="/telemetry" className="whitespace-nowrap text-xs font-bold text-blue-700 hover:text-blue-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-blue-300">System logs <ArrowRight aria-hidden="true" className="inline h-3.5 w-3.5" /></Link>
      </div>
      {state === 'loading' ? (
        <p className="py-4 text-xs text-slate-500" aria-live="polite">Loading activity…</p>
      ) : state === 'error' ? (
        <div className="py-4">
          <p role="alert" className="text-xs text-rose-700 dark:text-rose-300">Activity is currently unavailable.</p>
          <button type="button" onClick={onRetry} className="mt-2 rounded-md text-xs font-bold text-blue-700 underline underline-offset-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-blue-300">Retry activity</button>
        </div>
      ) : events.length === 0 ? (
        <p className="py-4 text-xs text-slate-500 dark:text-slate-400">No recent solver runs or substitution dispatches are recorded.</p>
      ) : (
        <ul className="grid gap-2 md:grid-cols-2 xl:grid-cols-4">
          {events.map((event) => (
            <li key={event.id}>
              <Link href={event.link} className="block h-full rounded-xl border border-slate-200 bg-slate-50/70 p-3 transition-colors hover:border-blue-300 hover:bg-blue-50/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:border-slate-800 dark:bg-slate-800/40 dark:hover:border-blue-800 dark:hover:bg-blue-950/20">
                <div className="mb-1.5 flex items-center justify-between gap-2">
                  <span className={`rounded-md px-1.5 py-0.5 text-[10px] font-extrabold uppercase ${eventTone(event.type)}`}>{event.category}</span>
                  <time className="text-[10px] font-medium text-slate-500 dark:text-slate-400">{event.timestamp}</time>
                </div>
                <p className="text-xs font-extrabold text-slate-800 dark:text-slate-100">{event.title}</p>
                <p className="mt-1 line-clamp-2 text-[11px] text-slate-500 dark:text-slate-400">{event.description}</p>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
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
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-3 py-2.5 dark:border-slate-800 dark:bg-slate-900">
      <p className="text-[11px] font-bold text-slate-500 dark:text-slate-400">{label}</p>
      <p className="mt-0.5 text-lg font-black text-slate-900 dark:text-white">{typeof value === 'number' ? value.toLocaleString() : '—'}</p>
    </div>
  );
}

function InventoryRow({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex items-center justify-between gap-3 text-xs">
      <dt className="text-slate-600 dark:text-slate-300">{label}</dt>
      <dd className="font-extrabold tabular-nums text-slate-900 dark:text-white">{value.toLocaleString()}</dd>
    </div>
  );
}
