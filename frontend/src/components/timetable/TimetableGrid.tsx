'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { getSavedState, saveState } from '@/lib/persistence';
import {
  AlertTriangle,
  BookOpen,
  FlaskConical,
  Bookmark,
  Building2,
  CheckCircle2,
  GraduationCap,
  Clock,
  Users,
} from 'lucide-react';
import { VfstrLogo } from '@/components/ui/VfstrLogo';
import { formatIndian12Hour, getInstitutionTimezone } from '@/lib/dateUtils';
import { TimetableToolbar } from './TimetableToolbar';
import { TimetableRoster, SubjectEntry } from './TimetableRoster';
import { resolveSubjectTitle } from '@/lib/constants/curriculumCatalog';
import { ConfiguredTimeSlot, PeriodConfigSlot, Subject } from '@/lib/types';
import type { ScheduleFilterOption } from '@/lib/scheduleSectionOptions';
export type { SubjectEntry };

export interface SlotEntry {
  id: string;
  day: 'MON' | 'TUE' | 'WED' | 'THU' | 'FRI' | 'SAT' | 'SUN';
  period: number;
  subjectCode: string;
  subjectName?: string;
  roomCode: string;
  facultyName?: string;
  facultyNames?: string[];
  sectionName?: string;
  subjectType:
  | 'L'
  | 'P'
  | 'T'
  | 'LIBRARY'
  | 'IDP'
  | 'MINORS_HONORS'
  | 'SL_EL'
  | 'OE'
  | 'CRT'
  | 'QALR'
  | 'BREAK'
  | 'LUNCH'
  | 'COUNSELLING';
  spanPeriods?: number;
  hasClash?: boolean;
  clashReason?: string;
}

interface TimetableGridProps {
  sectionName: string;
  entries: SlotEntry[];
  onCellClick?: (entry: SlotEntry) => void;
  onSlotSwap?: (draggedEntryId: string, targetDay: string, targetPeriod: number) => void;
  showDownloadBtn?: boolean;
  onDownloadPdf?: () => void;
  isFullWidth?: boolean;
  onToggleFullWidth?: () => void;
  hideHeader?: boolean;
  hideToolbar?: boolean;
  hideRoster?: boolean;
  compact?: boolean;
  responsiveDayView?: boolean;
  // Integrated Navigation & Dropdown Props
  versions?: any[];
  selectedVersionId?: number;
  onSelectVersionId?: (id: number) => void;
  sectionYearFilter?: string;
  onSelectYearFilter?: (val: string) => void;
  sectionBranchFilter?: string;
  onSelectBranchFilter?: (val: string) => void;
  yearFilterOptions?: ScheduleFilterOption[];
  branchFilterOptions?: ScheduleFilterOption[];
  sectionSortBy?: string;
  onSelectSortBy?: (val: string) => void;
  selectedSection?: string;
  onSelectSection?: (val: string) => void;
  filteredAndSortedSections?: any[];
  onOpenInspector?: () => void;
  onExportICal?: () => void;
  // Mode Specific Props
  mode?: 'section' | 'faculty' | 'room';
  facultyCadreFilter?: string;
  onSelectCadreFilter?: (cadre: string) => void;
  facultyDeptFilter?: string;
  onSelectDeptFilter?: (dept: string) => void;
  facultyDepartmentOptions?: ScheduleFilterOption[];
  selectedFacultyId?: number | null;
  onSelectFacultyId?: (id: number) => void;
  processedFacultyList?: any[];
  facultySortBy?: string;
  onSelectFacultySortBy?: (val: string) => void;
  searchQuery?: string;
  onSearchQueryChange?: (val: string) => void;
  facultyDesignation?: string;
  facultyEmployeeId?: string;
  subjectList?: Subject[];
  timeSlots?: ConfiguredTimeSlot[];
  periodConfigs?: PeriodConfigSlot[];
  shiftId?: string;
}

const SKIP_CODES = new Set(['BREAK', 'LUNCH', 'LIBRARY', 'SL/EL', 'IDP', 'MINORS_HONORS', 'CRT', 'SL_EL']);

function matchesCategoryFilter(entry: SlotEntry, filter: string): boolean {
  if (filter === 'ALL') return true;
  if (filter === 'CLASH') return Boolean(entry.hasClash);
  if (filter === 'LAB') return entry.subjectType === 'P' || entry.subjectCode?.includes('(P)') === true;
  if (filter === 'LECTURE') return entry.subjectType === 'L' && !entry.subjectCode?.includes('(P)') && !entry.subjectCode?.includes('(T)');
  if (filter === 'TUTORIAL') return entry.subjectType === 'T' || entry.subjectCode?.includes('(T)') === true;
  if (filter === 'LIBRARY') return entry.subjectType === 'LIBRARY' || entry.subjectCode?.includes('LIBRARY') === true;
  return true;
}

function shortFacultyName(entry: SlotEntry): string {
  const rawVal =
    Array.isArray(entry.facultyNames) && entry.facultyNames.length > 0
      ? entry.facultyNames[0]
      : entry.facultyName || '';
  const raw = typeof rawVal === 'string' ? rawVal.trim() : String(rawVal || '').trim();
  if (!raw || raw === 'undefined' || raw === 'null') return '';
  const parts = raw.split(/\s+/);
  if (parts.length <= 2) return raw;
  const title = parts[0].match(/^(Dr|Mr|Ms|Prof)\.?$/i) ? parts[0] + ' ' : '';
  return title + parts[parts.length - 1];
}

function fullFacultyNames(entry: SlotEntry): string {
  if (Array.isArray(entry.facultyNames) && entry.facultyNames.length > 0) {
    return entry.facultyNames
      .map((f) => (typeof f === 'string' ? f : String(f || '')))
      .filter(Boolean)
      .join(', ');
  }
  const raw = typeof entry.facultyName === 'string' ? entry.facultyName : String(entry.facultyName || '');
  return raw && raw !== 'undefined' && raw !== 'null' ? raw : '';
}

export const TimetableGrid: React.FC<TimetableGridProps> = ({
  sectionName,
  entries,
  onCellClick,
  onSlotSwap,
  showDownloadBtn,
  onDownloadPdf,
  isFullWidth,
  onToggleFullWidth,
  hideHeader = false,
  hideToolbar = false,
  hideRoster = false,
  compact = false,
  versions,
  selectedVersionId,
  onSelectVersionId,
  sectionYearFilter,
  onSelectYearFilter,
  sectionBranchFilter,
  onSelectBranchFilter,
  yearFilterOptions,
  branchFilterOptions,
  sectionSortBy,
  onSelectSortBy,
  selectedSection,
  onSelectSection,
  filteredAndSortedSections,
  onOpenInspector,
  onExportICal,
  mode = 'section',
  facultyCadreFilter,
  onSelectCadreFilter,
  facultyDeptFilter,
  onSelectDeptFilter,
  facultyDepartmentOptions,
  selectedFacultyId,
  onSelectFacultyId,
  processedFacultyList,
  facultySortBy,
  onSelectFacultySortBy,
  searchQuery: externalSearchQuery,
  onSearchQueryChange,
  facultyDesignation,
  facultyEmployeeId,
  subjectList,
  timeSlots,
  periodConfigs,
  shiftId,
}) => {
  const [draggedSlotId, setDraggedSlotId] = useState<string | null>(null);
  const [activeFilter, setActiveFilter] = useState<string>('ALL');
  const [localSearchQuery, setLocalSearchQuery] = useState<string>('');
  const activeSearchQuery = externalSearchQuery !== undefined ? externalSearchQuery : localSearchQuery;
  const handleSearchChange = onSearchQueryChange || setLocalSearchQuery;
  const [density, setDensity] = useState<'compact' | 'normal' | 'spacious'>('normal');
  const [showRoster, setShowRoster] = useState<boolean>(true);
  const [selectedSlot, setSelectedSlot] = useState<SlotEntry | null>(null);
  const [highlightSubject, setHighlightSubject] = useState<string | null>(null);
  const prefsHydratedRef = useRef(false);

  useEffect(() => {
    const savedFilter = getSavedState('vfstr_grid_active_filter', undefined, 'ALL');
    if (['ALL', 'LECTURE', 'LAB', 'TUTORIAL', 'LIBRARY', 'CLASH'].includes(savedFilter)) {
      setActiveFilter(savedFilter);
    }
    const savedDensity = getSavedState('vfstr_grid_density', undefined, 'normal');
    if (['compact', 'normal', 'spacious'].includes(savedDensity)) {
      setDensity(savedDensity as 'compact' | 'normal' | 'spacious');
    }
    const savedRoster = getSavedState<string>('vfstr_grid_show_roster', undefined, 'true');
    setShowRoster(savedRoster !== 'false');
    const savedHighlight = getSavedState('vfstr_grid_highlight_subject', undefined, '');
    setHighlightSubject(savedHighlight || null);
    prefsHydratedRef.current = true;
  }, []);

  useEffect(() => {
    if (!prefsHydratedRef.current) return;
    saveState('vfstr_grid_active_filter', activeFilter);
    saveState('vfstr_grid_density', density);
    saveState('vfstr_grid_show_roster', String(showRoster));
    saveState('vfstr_grid_highlight_subject', highlightSubject ?? '');
  }, [activeFilter, density, showRoster, highlightSubject]);

  const calendarMeta = useMemo(() => {
    const DAY_LABELS: Record<string, string> = {
      SUN: 'Sunday', MON: 'Monday', TUE: 'Tuesday', WED: 'Wednesday',
      THU: 'Thursday', FRI: 'Friday', SAT: 'Saturday',
    };
    const CANONICAL_ORDER = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];
    const GULF_ORDER = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];

    const sourceRows: Array<{
      day: string;
      period: number | null;
      slot_label?: string | null;
      start_time: string;
      end_time: string;
      is_blocked: boolean;
    }> = [];

    if (periodConfigs && periodConfigs.length > 0) {
      const targetShift = shiftId || periodConfigs[0].shift_id;
      periodConfigs
        .filter((p) => p.shift_id === targetShift)
        .forEach((p) =>
          sourceRows.push({
            day: p.day.toUpperCase(),
            period: p.period > 0 ? p.period : null,
            slot_label: p.slot_label,
            start_time: p.start_time.slice(0, 5),
            end_time: p.end_time.slice(0, 5),
            is_blocked: p.is_blocked,
          })
        );
    } else if (timeSlots && timeSlots.length > 0) {
      timeSlots.forEach((t) =>
        sourceRows.push({
          day: t.day.toUpperCase(),
          period: t.period && t.period > 0 ? t.period : null,
          slot_label: t.slot_label,
          start_time: t.start_time.slice(0, 5),
          end_time: t.end_time.slice(0, 5),
          is_blocked: t.is_blocked,
        })
      );
    }

    const present = new Set([
      ...sourceRows.map((row) => row.day),
      ...entries.map((entry) => entry.day.toUpperCase()),
    ]);
    const periodsByDay: Record<string, number[]> = {};
    for (const row of sourceRows) {
      if (row.period === null || row.period <= 0 || row.is_blocked) continue;
      periodsByDay[row.day] ||= [];
      if (!periodsByDay[row.day].includes(row.period)) periodsByDay[row.day].push(row.period);
    }
    for (const entry of entries) {
      const day = entry.day.toUpperCase();
      periodsByDay[day] ||= [];
      if (!periodsByDay[day].includes(entry.period)) periodsByDay[day].push(entry.period);
    }
    const orderedDayCodes = CANONICAL_ORDER.filter((day) => present.has(day));
    for (const day of present) {
      if (!orderedDayCodes.includes(day)) orderedDayCodes.push(day);
    }
    let activeDays: Array<{ code: string; name: string }> = [];
    if (orderedDayCodes.length > 0) {
      const order = present.has('SUN') && !present.has('SAT') ? GULF_ORDER : CANONICAL_ORDER;
      const ordered = order.filter((day) => present.has(day));
      for (const day of orderedDayCodes) {
        if (!ordered.includes(day)) ordered.push(day);
      }
      activeDays = ordered.map((day) => ({ code: day, name: DAY_LABELS[day] || day }));
    }

    type GridCol = { id: number | null; label: string; time: string; isBreak?: boolean };
    let gridColumns: GridCol[] = [];
    let periodGroups: number[][] = [];

    if (sourceRows.length > 0) {
      const periodMeta = new Map<number, { start: string; end: string }>();
      sourceRows
        .filter((r) => r.period !== null && r.period > 0 && !r.is_blocked)
        .forEach((r) => {
          if (r.period && !periodMeta.has(r.period)) {
            periodMeta.set(r.period, { start: r.start_time, end: r.end_time });
          }
        });
      const configuredPeriods = Array.from(periodMeta.keys());
      const allPeriods = Array.from(new Set([
        ...configuredPeriods,
        ...entries.map((entry) => entry.period).filter((period) => Number.isInteger(period) && period > 0),
      ])).sort((a, b) => a - b);

      const breakAfter = new Map<number, { label: string; range: string }>();
      sourceRows
        .filter((r) => r.is_blocked || !r.period || r.period <= 0)
        .forEach((blk) => {
          const sameDayTeaching = sourceRows
            .filter((r) => r.day === blk.day && r.period !== null && r.period > 0 && !r.is_blocked)
            .sort((a, b) => (a.period ?? 0) - (b.period ?? 0));
          const prev = [...sameDayTeaching].reverse().find((t) => t.end_time <= blk.start_time);
          if (prev?.period && !breakAfter.has(prev.period)) {
            breakAfter.set(prev.period, {
              label: (blk.slot_label || 'BREAK').toUpperCase(),
              range: `${blk.start_time} - ${blk.end_time}`,
            });
          }
        });

      let currentGroup: number[] = [];
      for (const p of allPeriods) {
        const tm = periodMeta.get(p);
        gridColumns.push({
          id: p,
          label: String(p),
          time: tm ? `${tm.start} - ${tm.end}` : `Period ${p}`,
        });
        currentGroup.push(p);
        const brk = breakAfter.get(p);
        if (brk) {
          gridColumns.push({ id: null, label: brk.label, time: brk.range, isBreak: true });
          periodGroups.push(currentGroup);
          currentGroup = [];
        }
      }
      if (currentGroup.length > 0) periodGroups.push(currentGroup);
    } else {
      const periods = Array.from(new Set(entries.map((entry) => entry.period)
        .filter((period) => Number.isInteger(period) && period > 0))).sort((a, b) => a - b);
      gridColumns = periods.map((period) => ({ id: period, label: String(period), time: `Period ${period}` }));
      if (periods.length > 0) periodGroups = [periods];
    }

    const teachingPeriods = gridColumns.filter((c) => c.id !== null && !c.isBreak).map((c) => c.id as number);
    return { activeDays, gridColumns, periodGroups, teachingPeriods, periodsByDay };
  }, [entries, periodConfigs, timeSlots, shiftId]);

  const [activeMobileDay, setActiveMobileDay] = useState<string>('');
  const effectiveMobileDay = calendarMeta.activeDays.some((d) => d.code === activeMobileDay)
    ? activeMobileDay
    : (calendarMeta.activeDays[0]?.code || '');

  const currentVersion = useMemo(() => {
    if (!versions || !selectedVersionId) return null;
    return versions.find((v) => v.id === selectedVersionId);
  }, [versions, selectedVersionId]);

  const createdTimeDisplay = useMemo(() => {
    const tz = getInstitutionTimezone();
    const firstEntryCreated = entries && entries.length > 0 ? (entries[0] as any).created_at_ist : null;
    if (firstEntryCreated) return formatIndian12Hour(firstEntryCreated, true, tz);
    if (currentVersion?.created_at_ist) return formatIndian12Hour(currentVersion.created_at_ist, true, tz);
    if (currentVersion?.created_at) return formatIndian12Hour(currentVersion.created_at, true, tz);
    if (currentVersion?.effective_date) return currentVersion.effective_date;
    return null;
  }, [entries, currentVersion]);

  const slotMap = useMemo(() => {
    const map = new Map<string, SlotEntry>();
    entries.forEach((e) => {
      map.set(`${e.day}_${e.period}`, e);
    });

    const periodGroups = calendarMeta.periodGroups;
    const groupOf = (p: number) => periodGroups.find((g) => g.includes(p));

    entries.forEach((e) => {
      const isContinuation = entries.some(
        (o) =>
          o.day === e.day &&
          o.period === e.period - 1 &&
          (o.subjectCode || '') === (e.subjectCode || '') &&
          (o.roomCode || '') === (e.roomCode || '')
      );
      if (isContinuation) return;

      const span = e.spanPeriods || (e.subjectType === 'P' || e.subjectCode?.includes('(P)') ? 2 : 1);
      if (span > 1) {
        const grp = groupOf(e.period);
        if (grp) {
          const maxPInGroup = Math.max(...grp);
          for (let s = 1; s < span; s++) {
            const targetP = e.period + s;
            if (targetP <= maxPInGroup && !map.has(`${e.day}_${targetP}`)) {
              map.set(`${e.day}_${targetP}`, {
                ...e,
                id: `${e.id || 'slot'}_p${targetP}`,
                period: targetP,
                spanPeriods: 1,
              });
            }
          }
        }
      }
    });
    return map;
  }, [entries, calendarMeta.periodGroups]);

  // Compute multi-period spans per day so labs render as one seamless wide cell (colSpan)
  const daySpans = useMemo(() => {
    const map = new Map<string, { span: number; skip: boolean }>();
    const periodGroups = calendarMeta.periodGroups;

    calendarMeta.activeDays.forEach((d) => {
      const day = d.code;
      periodGroups.forEach((group) => {
        let i = 0;
        while (i < group.length) {
          const pStart = group[i];
          if (!calendarMeta.periodsByDay[day]?.includes(pStart)) {
            map.set(`${day}_${pStart}`, { span: 1, skip: false });
            i++;
            continue;
          }
          const entry = slotMap.get(`${day}_${pStart}`);

          if (!entry) {
            map.set(`${day}_${pStart}`, { span: 1, skip: false });
            i++;
            continue;
          }

          let span = 1;
          const cleanSubj = entry.subjectCode?.trim().toUpperCase();
          if (cleanSubj && !['BREAK', 'LUNCH'].includes(cleanSubj)) {
            const maxAllowedSpan = cleanSubj === 'SL' ? 3 : 2;
            while (i + span < group.length && span < maxAllowedSpan) {
              const nextP = group[i + span];
              if (nextP !== pStart + span || !calendarMeta.periodsByDay[day]?.includes(nextP)) break;
              const nextEntry = slotMap.get(`${day}_${nextP}`);
              if (
                nextEntry &&
                nextEntry.subjectCode?.trim().toUpperCase() === cleanSubj &&
                (nextEntry.roomCode || '') === (entry.roomCode || '')
              ) {
                span++;
              } else {
                break;
              }
            }
          }

          map.set(`${day}_${pStart}`, { span, skip: false });
          for (let s = 1; s < span; s++) {
            map.set(`${day}_${group[i + s]}`, { span: 1, skip: true });
          }
          i += span;
        }
      });
    });

    return map;
  }, [slotMap, calendarMeta.activeDays, calendarMeta.periodGroups, calendarMeta.periodsByDay]);

  // Extract distinct subject codes for Quick-Highlight Pills
  const distinctSubjects = useMemo(() => {
    const set = new Set<string>();
    entries.forEach((e) => {
      if (!e || !e.subjectCode) return;
      const clean = e.subjectCode.replace('(P)', '').replace('(T&P)', '').replace('(T)', '').trim();
      if (clean && !SKIP_CODES.has(clean)) set.add(clean);
    });
    return Array.from(set).sort();
  }, [entries]);

  // Computed Detailed Metrics
  const stats = useMemo(() => {
    let lectures = 0;
    let labs = 0;
    let tutorials = 0;
    let library = 0;
    let special = 0;
    let clashes = 0;
    const uniqueRooms = new Set<string>();
    const uniqueFaculties = new Set<string>();
    const uniqueSections = new Set<string>();

    entries.forEach((e) => {
      if (e.hasClash) clashes++;
      if (e.roomCode && e.roomCode !== 'VIRTUAL_LIBRARY') uniqueRooms.add(e.roomCode);
      if (e.sectionName) uniqueSections.add(e.sectionName);
      const fac = fullFacultyNames(e);
      if (fac) uniqueFaculties.add(fac);

      if (e.subjectType === 'P' || e.subjectCode?.includes('(P)')) labs++;
      else if (e.subjectType === 'T' || e.subjectCode?.includes('(T)')) tutorials++;
      else if (e.subjectType === 'LIBRARY' || e.subjectCode?.includes('LIBRARY')) library++;
      else if (['MINORS_HONORS', 'SL_EL', 'OE', 'CRT', 'IDP'].includes(e.subjectType)) special++;
      else if (!['BREAK', 'LUNCH'].includes(e.subjectType)) lectures++;
    });

    const totalHours = lectures + labs * 1 + tutorials + library + special;

    return {
      total: entries.length,
      lectures,
      labs,
      tutorials,
      library,
      special,
      clashes,
      totalHours,
      roomsCount: uniqueRooms.size,
      facultiesCount: uniqueFaculties.size,
      sectionsCount: uniqueSections.size,
    };
  }, [entries]);

  const allocationRows = useMemo((): SubjectEntry[] => {
    const map = new Map<string, SubjectEntry>();
    entries.forEach((e) => {
      if (!e || !e.subjectCode) return;
      const strCode = typeof e.subjectCode === 'string' ? e.subjectCode : String(e.subjectCode || '');
      const rawCode = strCode.replace('(P)', '').replace('(T&P)', '').replace('(T)', '').trim();
      if (!rawCode || SKIP_CODES.has(rawCode)) return;

      const hasTaP = strCode.includes('(T&P)');
      const hasP = strCode.includes('(P)') || e.subjectType === 'P';
      const hasT = strCode.includes('(T)') || e.subjectType === 'T';
      const type: SubjectEntry['type'] = hasTaP ? 'T&P' : hasP ? 'P' : hasT ? 'T' : 'L';
      const key = `${rawCode}__${type}`;
      const facs = fullFacultyNames(e);
      const fullName = (rawCode ? resolveSubjectTitle(rawCode, e.subjectName, subjectList) : '') || rawCode;

      const existing = map.get(key);
      if (!existing) {
        map.set(key, { code: rawCode, fullName, type, faculty: facs });
      } else if (!existing.faculty && facs) {
        map.set(key, { ...existing, faculty: facs });
      } else if (existing.faculty && facs && !existing.faculty.includes(facs)) {
        map.set(key, { ...existing, faculty: existing.faculty + ', ' + facs });
      }
    });
    const order: Record<string, number> = { L: 0, T: 1, P: 2, 'T&P': 3 };
    return Array.from(map.values()).sort((a, b) => order[a.type] - order[b.type]);
  }, [entries, subjectList]);

  const handleDragStart = (ev: React.DragEvent, entry: SlotEntry) => {
    ev.dataTransfer.setData('text/plain', entry.id);
    setDraggedSlotId(entry.id);
  };
  const handleDragOver = (ev: React.DragEvent) => ev.preventDefault();
  const handleDrop = (ev: React.DragEvent, day: string, period: number) => {
    ev.preventDefault();
    const id = ev.dataTransfer.getData('text/plain') || draggedSlotId;
    if (id) onSlotSwap?.(id, day, period);
    setDraggedSlotId(null);
  };

  const handlePrint = () => {
    window.print();
  };

  const getSlotVisuals = (entry: SlotEntry | undefined) => {
    if (!entry) {
      return {
        cardStyle:
          'bg-slate-50/60 dark:bg-slate-900/40 border border-dashed border-slate-200 dark:border-slate-800 hover:border-blue-400 hover:bg-blue-50/30 dark:hover:bg-blue-950/20',
        badgeStyle: 'bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400',
        type: 'EMPTY',
        isDimmed: false,
        isHighlighted: false,
      };
    }

    const cleanSubject = entry.subjectCode?.replace('(P)', '').replace('(T&P)', '').replace('(T)', '').trim();
    const matchesHighlight = highlightSubject ? cleanSubject === highlightSubject : true;

    const matchesFilter =
      activeFilter === 'ALL' ||
      (activeFilter === 'CLASH' && entry.hasClash) ||
      (activeFilter === 'LAB' && (entry.subjectType === 'P' || entry.subjectCode?.includes('(P)'))) ||
      (activeFilter === 'LECTURE' && entry.subjectType === 'L' && !entry.subjectCode?.includes('(P)')) ||
      (activeFilter === 'TUTORIAL' && (entry.subjectType === 'T' || entry.subjectCode?.includes('(T)'))) ||
      (activeFilter === 'LIBRARY' && (entry.subjectType === 'LIBRARY' || entry.subjectCode?.includes('LIBRARY')));

    const q = activeSearchQuery.toLowerCase().trim();
    const fullNameFromMap = resolveSubjectTitle(cleanSubject, entry.subjectName, subjectList).toLowerCase();
    const matchesSearch =
      !q ||
      entry.subjectCode.toLowerCase().includes(q) ||
      fullNameFromMap.includes(q) ||
      (entry.facultyName && entry.facultyName.toLowerCase().includes(q)) ||
      (Array.isArray(entry.facultyNames) && entry.facultyNames.some((fn: string) => fn.toLowerCase().includes(q))) ||
      (entry.sectionName && entry.sectionName.toLowerCase().includes(q)) ||
      (entry.roomCode && entry.roomCode.toLowerCase().includes(q)) ||
      (entry.clashReason && entry.clashReason.toLowerCase().includes(q));

    const isDimmed = !(matchesFilter && matchesSearch && matchesHighlight);
    const isHighlighted = (highlightSubject && cleanSubject === highlightSubject) || (q.length > 0 && matchesSearch);

    // Hard Clash
    if (entry.hasClash) {
      const clashDimmed = q.length > 0 ? !matchesSearch : false;
      return {
        cardStyle:
          'bg-rose-50/95 dark:bg-rose-950/80 border-2 border-rose-500 text-rose-950 dark:text-rose-100 shadow-sm ring-1 ring-rose-500',
        badgeStyle: 'bg-rose-600 text-white font-bold',
        type: 'CLASH',
        isDimmed: clashDimmed,
        isHighlighted: !clashDimmed,
      };
    }

    return {
      cardStyle:
        'bg-white dark:bg-slate-900 text-black dark:text-white border border-slate-900 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800/80 hover:border-blue-400 transition-all shadow-2xs',
      badgeStyle: 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-bold',
      type: 'SLOT',
      isDimmed,
      isHighlighted,
    };
  };

  const effectiveDensity = compact ? 'compact' : density;
  const heightClass =
    effectiveDensity === 'compact' ? 'h-[44px] min-h-[44px]' : effectiveDensity === 'spacious' ? 'h-[72px] min-h-[72px]' : 'h-[58px] min-h-[58px]';
  const cellPaddingClass = effectiveDensity === 'compact' ? 'p-1' : 'p-0.5 sm:p-1';

  return (
    <div className="w-full rounded-2xl border border-border bg-card shadow-sm overflow-hidden transition-all print:shadow-none print:border-none">
      {/* 1. EXECUTIVE INSTITUTIONAL BANNER */}
      {!hideHeader && (
        <div className="py-2.5 px-3 sm:px-5 bg-gradient-to-r from-slate-950 via-slate-900 to-indigo-950 text-white border-b border-indigo-900/40 flex flex-col xl:flex-row items-start xl:items-center justify-between gap-3 relative overflow-hidden">
          <div className="flex items-center gap-3 relative z-10">
            <div className="p-1.5 bg-white/10 backdrop-blur-md rounded-xl border border-white/20 shadow-xs shrink-0">
              <VfstrLogo size={36} />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[10px] font-black uppercase tracking-wider text-indigo-300 bg-indigo-900/70 px-2 py-0.5 rounded border border-indigo-700/70">
                  {mode === 'faculty' ? 'FACULTY MASTER SCHEDULE' : mode === 'room' ? 'ROOM UTILIZATION MATRIX' : 'ACADEMIC OPERATIONS'}
                </span>
                <span className="text-slate-500 text-xs">•</span>
                <span className="text-xs font-semibold text-slate-300">
                  {mode === 'faculty'
                    ? 'Faculty Schedule Matrix'
                    : mode === 'room'
                      ? `Weekly Venue Utilization — ${sectionName}`
                      : `Timetable Matrix — ${sectionName}`}
                </span>
              </div>

              <div className="mt-0.5 flex flex-wrap items-center gap-2.5">
                <h1 className="text-lg sm:text-xl font-black tracking-tight text-white flex items-center gap-2">
                  {sectionName}
                </h1>
                {facultyDesignation && (
                  <span className="text-[11px] font-bold text-slate-200 bg-white/10 px-2 py-0.5 rounded-md border border-white/15">
                    {facultyDesignation}
                  </span>
                )}
                {facultyEmployeeId && (
                  <span className="text-[10px] font-mono font-bold text-indigo-300 bg-indigo-950/70 px-2 py-0.5 rounded-md border border-indigo-700/60">
                    {facultyEmployeeId}
                  </span>
                )}
                <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-bold flex items-center gap-1.5 shadow-2xs">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                  ACTIVE
                </span>
                {createdTimeDisplay && (
                  <span
                    className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-white/10 text-indigo-200 border border-white/15 flex items-center gap-1.5 shadow-2xs"
                    title={`Schedule Creation Timestamp (${getInstitutionTimezone()})`}
                  >
                    <Clock className="w-3 h-3 text-indigo-300 shrink-0" />
                    <span>
                      Created: <strong>{createdTimeDisplay}</strong>
                    </span>
                  </span>
                )}
              </div>
            </div>
          </div>

          {/* Right: Summary KPI Chips */}
          <div className="flex flex-wrap items-center gap-2 w-full xl:w-auto relative z-10 tabular-nums">
            {mode === 'faculty' && (
              <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
                <Clock className="w-3 h-3 text-amber-300" />
                <span className="text-slate-400 text-[10px] uppercase font-bold">Total:</span>
                <span className="font-black text-white text-xs">{stats.totalHours}h</span>
              </div>
            )}

            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              <BookOpen className="w-3 h-3 text-blue-300" />
              <span className="text-slate-400 text-[10px] uppercase font-bold">Lec:</span>
              <span className="font-black text-white text-xs">{stats.lectures}</span>
            </div>

            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              <FlaskConical className="w-3 h-3 text-purple-300" />
              <span className="text-slate-400 text-[10px] uppercase font-bold">Lab:</span>
              <span className="font-black text-white text-xs">{stats.labs}</span>
            </div>

            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              <Bookmark className="w-3 h-3 text-emerald-300" />
              <span className="text-slate-400 text-[10px] uppercase font-bold">Tut:</span>
              <span className="font-black text-white text-xs">{stats.tutorials}</span>
            </div>

            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              {mode === 'faculty' ? (
                <Building2 className="w-3 h-3 text-amber-300" />
              ) : mode === 'room' ? (
                <GraduationCap className="w-3 h-3 text-cyan-300" />
              ) : (
                <Users className="w-3 h-3 text-indigo-300" />
              )}
              <span className="text-slate-400 text-[10px] uppercase font-bold">
                {mode === 'faculty' ? 'Rooms:' : mode === 'room' ? 'Sections:' : 'Faculty:'}
              </span>
              <span className="font-black text-white text-xs">
                {mode === 'faculty' ? stats.roomsCount : mode === 'room' ? stats.sectionsCount : stats.facultiesCount}
              </span>
            </div>

            {/* Clash Badge */}
            <div
              className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-bold border transition-colors ${stats.clashes > 0
                ? 'bg-rose-600/30 text-rose-200 border-rose-500/60 shadow-lg shadow-rose-500/20'
                : 'bg-emerald-600/20 text-emerald-200 border-emerald-500/40'
                }`}
            >
              {stats.clashes > 0 ? (
                <AlertTriangle className="w-3 h-3 text-rose-400" />
              ) : (
                <CheckCircle2 className="w-3 h-3 text-emerald-300" />
              )}
              <span className="font-black text-xs">
                {stats.clashes > 0 ? `${stats.clashes} Clashes` : '0 Clashes'}
              </span>
            </div>
          </div>
        </div>
      )}

      {/* 2. COMMAND TOOLBAR */}
      {!hideToolbar && (
        <TimetableToolbar
          activeFilter={activeFilter}
          setActiveFilter={setActiveFilter}
          stats={stats}
          searchQuery={activeSearchQuery}
          setSearchQuery={handleSearchChange}
          density={density}
          setDensity={setDensity}
          onPrint={handlePrint}
          showDownloadBtn={showDownloadBtn}
          onDownloadPdf={onDownloadPdf}
          isFullWidth={isFullWidth}
          onToggleFullWidth={onToggleFullWidth}
          distinctSubjects={distinctSubjects}
          highlightSubject={highlightSubject}
          setHighlightSubject={setHighlightSubject}
          versions={versions}
          selectedVersionId={selectedVersionId}
          onSelectVersionId={onSelectVersionId}
          sectionYearFilter={sectionYearFilter}
          onSelectYearFilter={onSelectYearFilter}
          sectionBranchFilter={sectionBranchFilter}
          onSelectBranchFilter={onSelectBranchFilter}
          yearFilterOptions={yearFilterOptions}
          branchFilterOptions={branchFilterOptions}
          sectionSortBy={sectionSortBy}
          onSelectSortBy={onSelectSortBy}
          selectedSection={selectedSection || sectionName}
          onSelectSection={onSelectSection}
          filteredAndSortedSections={filteredAndSortedSections}
          onOpenInspector={onOpenInspector}
          onExportICal={onExportICal}
          mode={mode}
          facultyCadreFilter={facultyCadreFilter}
          onSelectCadreFilter={onSelectCadreFilter}
          facultyDeptFilter={facultyDeptFilter}
          onSelectDeptFilter={onSelectDeptFilter}
          facultyDepartmentOptions={facultyDepartmentOptions}
          selectedFacultyId={selectedFacultyId}
          onSelectFacultyId={onSelectFacultyId}
          processedFacultyList={processedFacultyList}
          facultySortBy={facultySortBy}
          onSelectFacultySortBy={onSelectFacultySortBy}
        />
      )}

      {/* 3. SECTION NAME BAR FOR PRINT OR WHEN EXECUTIVE BANNER IS HIDDEN */}
      {hideHeader && (
        <div className="w-full bg-slate-100 dark:bg-slate-800 text-slate-900 dark:text-white font-extrabold text-sm py-1.5 px-4 text-center tracking-wide border-b border-border uppercase select-none">
          {sectionName || 'No Section Selected'}
        </div>
      )}
      <div className="hidden print:block w-full bg-slate-100 text-black font-extrabold text-sm py-1 px-4 text-center tracking-wide border-b border-slate-300 uppercase select-none">
        {sectionName || 'No Section Selected'}
      </div>

      {/* 4. RESPONSIVE MOBILE DAY ACCORDION (< 768px) */}
      <div className="block md:hidden p-3 bg-surface border-b border-border space-y-3">
        <div className="flex items-center gap-1.5 overflow-x-auto scrollbar-none pb-1">
          {calendarMeta.activeDays.map((d) => (
            <button
              key={d.code}
              onClick={() => setActiveMobileDay(d.code)}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${effectiveMobileDay === d.code
                ? 'bg-blue-600 text-white shadow-xs font-black'
                : 'bg-card text-text-muted hover:text-text-primary border border-border'
                }`}
            >
              {d.name.slice(0, 3)}
            </button>
          ))}
        </div>

        <div className="space-y-2">
          {(calendarMeta.periodsByDay[effectiveMobileDay] || []).map((periodId) => {
            const rawEntry = slotMap.get(`${effectiveMobileDay}_${periodId}`);
            const entry = rawEntry && matchesCategoryFilter(rawEntry, activeFilter) ? rawEntry : undefined;
            const spanInfo = daySpans.get(`${effectiveMobileDay}_${periodId}`) || { span: 1, skip: false };
            if (spanInfo.skip) return null;

            const cleanCode = entry?.subjectCode
              ? entry.subjectCode.replace('(P)', '').replace('(T&P)', '').replace('(T)', '').trim()
              : '';
            const subjFull = (cleanCode ? resolveSubjectTitle(cleanCode, entry?.subjectName, subjectList) : '') || entry?.subjectCode || '';
            const facFull = entry ? fullFacultyNames(entry) : '';

            return (
              <div
                key={periodId}
                onClick={() => {
                  if (entry) {
                    setSelectedSlot(entry);
                    onCellClick?.(entry);
                  } else if (!rawEntry) {
                    const newSlot: SlotEntry = {
                      id: '',
                      day: effectiveMobileDay as SlotEntry['day'],
                      period: periodId,
                      subjectCode: '',
                      roomCode: '',
                      sectionName,
                      subjectType: 'L',
                    };
                    setSelectedSlot(newSlot);
                    onCellClick?.(newSlot);
                  }
                }}
                className={`p-3 rounded-xl border flex items-center justify-between gap-3 cursor-pointer transition-all ${entry
                  ? entry.hasClash
                    ? 'bg-rose-50 dark:bg-rose-950/60 border-rose-300 dark:border-rose-800'
                    : 'bg-card border-border hover:border-blue-400'
                  : 'bg-slate-50/50 dark:bg-slate-900/30 border-dashed border-border'
                  }`}
              >
                <div className="flex items-center gap-2.5">
                  <span className="w-8 h-8 rounded-lg bg-blue-50 dark:bg-blue-950 text-blue-700 dark:text-blue-300 font-mono font-bold text-xs flex items-center justify-center shrink-0 border border-blue-200 dark:border-blue-800">
                    P{periodId}
                  </span>
                  <div>
                    <h4 className="font-extrabold text-xs text-text-primary">
                      {entry ? subjFull : 'Free Period'}
                    </h4>
                    {entry && (
                      <p className="text-[11px] text-text-muted">
                        {facFull ? `${facFull} • ` : ''}Room {entry.roomCode || 'TBD'}
                      </p>
                    )}
                  </div>
                </div>

                {entry && (
                  <div className="flex items-center gap-1.5 shrink-0">
                    {entry.hasClash && (
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-rose-100 text-rose-700 dark:bg-rose-900 dark:text-rose-200">
                        Clash
                      </span>
                    )}
                    {spanInfo.span > 1 && (
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-indigo-100 text-indigo-700 dark:bg-indigo-900 dark:text-indigo-200">
                        {spanInfo.span}h
                      </span>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* 5. TIMETABLE MATRIX TABLE (DESKTOP & TABLET >= 768px) */}
      <div className="w-full overflow-x-auto relative bg-white dark:bg-slate-900">
        <table className="w-full border-collapse text-xs table-fixed min-w-[880px] border-b border-slate-900 dark:border-slate-700">
          <colgroup>
            <col className="w-[8%] min-w-[65px]" />
            {calendarMeta.gridColumns.map((col, idx) => (
              <col
                key={`col-${idx}`}
                className={col.isBreak ? 'w-[3.5%] min-w-[30px]' : 'min-w-[76px]'}
              />
            ))}
          </colgroup>
          <thead>
            {/* Row 1: Period Header Numbers & Spanning Break/Lunch Headers */}
            <tr className="bg-white dark:bg-slate-900 border-b border-slate-900 dark:border-slate-700 text-black dark:text-white text-center font-extrabold">
              <th className="py-2.5 px-1 border-r border-slate-900 dark:border-slate-700 font-extrabold text-xs uppercase tracking-wider text-black dark:text-white">
                Period
              </th>
              {calendarMeta.gridColumns.map((col, idx) =>
                col.isBreak ? (
                  <th
                    key={`brk-${idx}`}
                    rowSpan={2}
                    className="py-1 px-1 border-r border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-900 text-[10px] text-black dark:text-white font-bold"
                  >
                    {col.time}
                  </th>
                ) : (
                  <th
                    key={`p-${col.id}-${idx}`}
                    className="py-2.5 px-1 border-r border-slate-900 dark:border-slate-700 text-xs sm:text-sm font-extrabold last:border-r-0"
                  >
                    {col.label}
                  </th>
                )
              )}
            </tr>

            {/* Row 2: Day/Hour Subheader & Specific Timings */}
            <tr className="bg-white dark:bg-slate-900 border-b border-slate-900 dark:border-slate-700 text-[10px] sm:text-[11px] font-bold text-black dark:text-white text-center">
              <th className="py-1 px-1 border-r border-slate-900 dark:border-slate-700 font-extrabold text-xs text-black dark:text-white">
                Day/Hour
              </th>
              {calendarMeta.gridColumns
                .filter((col) => !col.isBreak)
                .map((col, idx) => (
                  <th key={`tm-${col.id}-${idx}`} className="py-1 px-0.5 border-r border-slate-900 dark:border-slate-700 last:border-r-0">
                    {col.time}
                  </th>
                ))}
            </tr>
          </thead>

          <tbody className="divide-y divide-slate-900 dark:divide-slate-700">
            {calendarMeta.activeDays.map((dayObj, dIdx) => {
              const day = dayObj.code;
              return (
                <tr key={day} className="border-b border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-900">
                  {/* Leftmost Day Column */}
                  <td className="p-2 border-r border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-900 text-black dark:text-white text-center font-extrabold text-xs sm:text-sm">
                    {day}
                  </td>

                  {calendarMeta.gridColumns.map((p, pIdx) => {
                    // Spanning Break & Lunch Columns (Vertical Letter Stack)
                    if ('isBreak' in p && p.isBreak) {
                      if (dIdx === 0) {
                        const letters = p.label.slice(0, 7).split('');
                        return (
                          <td
                            key={pIdx}
                            rowSpan={calendarMeta.activeDays.length}
                            className="border-r border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-900 text-center align-middle p-1 select-none"
                          >
                            <div className="flex flex-col items-center justify-center font-black text-xs text-black dark:text-white tracking-widest gap-2.5 sm:gap-3 py-4">
                              {letters.map((ch, li) => (
                                <span key={li}>{ch}</span>
                              ))}
                            </div>
                          </td>
                        );
                      }
                      return null;
                    }

                    const periodId = p.id!;
                    if (!calendarMeta.periodsByDay[day]?.includes(periodId)) {
                      return (
                        <td
                          key={pIdx}
                          aria-label={`${day} Period ${periodId} is outside this day’s configured calendar`}
                          className="border-r border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/50"
                        />
                      );
                    }
                    const spanInfo = daySpans.get(`${day}_${periodId}`) || { span: 1, skip: false };
                    if (spanInfo.skip) return null;

                    const rawEntry = slotMap.get(`${day}_${periodId}`);
                    const entry = rawEntry && matchesCategoryFilter(rawEntry, activeFilter) ? rawEntry : undefined;
                    const visuals = getSlotVisuals(entry);
                    const facShort = entry ? shortFacultyName(entry) : '';
                    const facFull = entry ? fullFacultyNames(entry) : '';
                    const cleanCode = entry?.subjectCode
                      ? entry.subjectCode.replace('(P)', '').replace('(T&P)', '').replace('(T)', '').trim()
                      : '';
                    const subjFull =
                      (cleanCode ? resolveSubjectTitle(cleanCode, entry?.subjectName, subjectList) : '') ||
                      entry?.subjectCode ||
                      '';

                    const isSelected = selectedSlot?.id && entry?.id && selectedSlot.id === entry.id;

                    return (
                      <td
                        key={pIdx}
                        colSpan={spanInfo.span}
                        data-testid={`slot-cell-${day}-${periodId}`}
                        tabIndex={0}
                        draggable={!!entry}
                        onDragStart={(ev) => entry && handleDragStart(ev, entry)}
                        onDragOver={handleDragOver}
                        onDrop={(ev) => handleDrop(ev, day, periodId)}
                        onKeyDown={(ev) => {
                          if (ev.key === 'Enter' || ev.key === ' ') {
                            ev.preventDefault();
                            if (entry) {
                              setSelectedSlot(entry);
                              onCellClick?.(entry);
                            } else if (!rawEntry) {
                              const newSlot: SlotEntry = {
                                id: '',
                                day: day as any,
                                period: periodId,
                                subjectCode: '',
                                roomCode: '',
                                sectionName: sectionName,
                                subjectType: 'L',
                              };
                              setSelectedSlot(newSlot);
                              onCellClick?.(newSlot);
                            }
                          }
                        }}
                        onClick={() => {
                          if (entry) {
                            setSelectedSlot(entry);
                            onCellClick?.(entry);
                          } else if (!rawEntry) {
                            const newSlot: SlotEntry = {
                              id: '',
                              day: day as any,
                              period: periodId,
                              subjectCode: '',
                              roomCode: '',
                              sectionName: sectionName,
                              subjectType: 'L',
                            };
                            setSelectedSlot(newSlot);
                            onCellClick?.(newSlot);
                          }
                        }}
                        className={`border-r border-slate-900 dark:border-slate-700 p-0 align-middle text-center relative select-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary ${heightClass}`}
                      >
                        {entry ? (
                          <div
                            title={`${subjFull} ${facFull ? `• ${facFull}` : ''} ${entry.roomCode ? `• Room ${entry.roomCode}` : ''
                              }`}
                            className={`w-full h-full ${heightClass} ${cellPaddingClass} flex flex-col items-center justify-center transition-colors duration-150 cursor-pointer ${visuals.cardStyle
                              } ${isSelected ? 'ring-2 ring-inset ring-blue-600 z-10' : ''} ${visuals.isDimmed ? 'opacity-25 grayscale' : 'opacity-100'
                              }`}
                          >
                            {/* Subject Full Title */}
                            <div
                              className="font-extrabold text-xs sm:text-[12px] text-black dark:text-white tracking-tight leading-tight text-center line-clamp-2"
                              title={`${subjFull} (${entry.subjectCode})`}
                            >
                              {subjFull}
                            </div>
                            {/* Subject Code (Subtitle) */}
                            {entry.subjectCode && entry.subjectCode !== subjFull && (
                              <div className="text-[10px] font-semibold text-slate-600 dark:text-slate-400 text-center tracking-tight mt-0.5">
                                {entry.subjectCode}
                              </div>
                            )}

                            {/* Mode Specific Display */}
                            {mode === 'room' ? (
                              <>
                                {entry.sectionName && (
                                  <div className="font-black text-[10px] sm:text-[11px] text-blue-800 dark:text-blue-200 bg-blue-100/90 dark:bg-blue-950/80 px-1.5 py-0.5 rounded border border-blue-300 dark:border-blue-700 mt-1 text-center truncate max-w-full shadow-2xs">
                                    {entry.sectionName}
                                  </div>
                                )}
                                {facShort && (
                                  <div
                                    className="text-[9.5px] font-bold text-slate-700 dark:text-slate-300 text-center mt-0.5 truncate max-w-full"
                                    title={facFull}
                                  >
                                    {facShort}
                                  </div>
                                )}
                              </>
                            ) : mode === 'faculty' ? (
                              <>
                                {/* Room Number */}
                                {entry.roomCode && entry.roomCode !== 'VIRTUAL_LIBRARY' ? (
                                  <div className="font-bold text-xs sm:text-[12px] text-red-600 dark:text-red-400 leading-tight mt-0.5 text-center">
                                    {entry.roomCode}
                                  </div>
                                ) : entry.roomCode === 'VIRTUAL_LIBRARY' ? (
                                  <div className="font-bold text-[10px] text-slate-700 dark:text-slate-300 italic text-center mt-0.5">
                                    Library
                                  </div>
                                ) : null}

                                {/* Section name in faculty display mode */}
                                {entry.sectionName && (
                                  <div className="text-[9px] font-bold text-slate-700 dark:text-slate-300 text-center mt-0.5 truncate max-w-full">
                                    {entry.sectionName}
                                  </div>
                                )}
                              </>
                            ) : (
                              /* Standard Section Timetable View */
                              <>
                                {/* Room Number */}
                                {entry.roomCode && entry.roomCode !== 'VIRTUAL_LIBRARY' ? (
                                  <div className="font-bold text-xs sm:text-[12px] text-red-600 dark:text-red-400 leading-tight mt-0.5 text-center">
                                    {entry.roomCode}
                                  </div>
                                ) : entry.roomCode === 'VIRTUAL_LIBRARY' ? (
                                  <div className="font-bold text-[10px] text-slate-700 dark:text-slate-300 italic text-center mt-0.5">
                                    Library
                                  </div>
                                ) : null}

                                {/* Faculty Name in Section View */}
                                {facShort ? (
                                  <div
                                    className="text-[9.5px] font-bold text-slate-700 dark:text-slate-300 text-center mt-0.5 truncate max-w-full"
                                    title={facFull}
                                  >
                                    {facShort}
                                  </div>
                                ) : (
                                  entry.subjectType === 'SL_EL' ? (
                                    <div className="text-[9px] font-medium text-amber-700 dark:text-amber-400 italic text-center mt-0.5">
                                      Self-Directed
                                    </div>
                                  ) : entry.subjectType === 'LIBRARY' ? (
                                    <div className="text-[9px] font-medium text-emerald-700 dark:text-emerald-400 italic text-center mt-0.5">
                                      Library Study
                                    </div>
                                  ) : entry.subjectType === 'COUNSELLING' ? (
                                    <div className="text-[9px] font-medium text-purple-700 dark:text-purple-400 italic text-center mt-0.5">
                                      Mentoring
                                    </div>
                                  ) : null
                                )}
                              </>
                            )}

                            {/* Combined Multi-Period Indicator */}
                            {spanInfo.span > 1 && (
                              <div className="text-[9px] font-bold text-indigo-700 dark:text-indigo-300 bg-indigo-50 dark:bg-indigo-950/60 px-1.5 py-0.2 rounded border border-indigo-200 dark:border-indigo-800 mt-0.5">
                                {spanInfo.span} Periods ({spanInfo.span}h)
                              </div>
                            )}

                            {entry.hasClash && (
                              <span className="absolute top-1 right-1 flex h-2 w-2">
                                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-rose-400 opacity-75" />
                                <span className="relative inline-flex rounded-full h-2 w-2 bg-rose-600" />
                              </span>
                            )}
                          </div>
                        ) : (
                          <div className="w-full h-full min-h-[32px] flex items-center justify-center bg-white dark:bg-slate-900 transition-colors cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800">
                            <span className="text-[10px] font-medium opacity-0 hover:opacity-40">Free</span>
                          </div>
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* 6. TIMETABLE ROSTER ALLOCATION TABLE */}
      {!hideRoster && (
        <TimetableRoster
          sectionName={sectionName}
          allocationRows={allocationRows}
          showRoster={showRoster}
          setShowRoster={setShowRoster}
        />
      )}
    </div>
  );
};
