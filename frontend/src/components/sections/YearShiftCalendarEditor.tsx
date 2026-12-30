"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Plus, Save, Trash2 } from "lucide-react";
import { formatApiError } from "@/lib/api-errors";
import { timetableApi } from "@/lib/api";
import type { BreakWindowIntervalType, BreakWindowPayload, IntervalType } from "@/lib/institutionsApi";
import type { CalendarShiftMaster, PeriodConfigSlot } from "@/lib/types";
import { MAX_CALENDAR_PERIODS } from "@/lib/calendarLimits";

const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"] as const;
const INTERVAL_TYPES: Array<{ value: IntervalType; label: string }> = [
  { value: "TRANSITION", label: "Transition" },
  { value: "INSTITUTIONAL_BREAK", label: "Break" },
  { value: "MEAL_INTERVAL", label: "Meal" },
  { value: "PRAYER_INTERVAL", label: "Prayer" },
  { value: "ASSEMBLY_INTERVAL", label: "Assembly" },
];
type BreakIntervalType = BreakWindowIntervalType;

interface EditableBreak extends Omit<BreakWindowPayload, "interval_type"> {
  interval_type: BreakIntervalType;
  localId: number;
  sourceRowsByDay?: Record<string, { start_time: string; end_time: string }>;
  sourceAfterByDay?: Record<string, number>;
}

interface YearShiftCalendarEditorProps {
  academicYearId: number | null;
  academicYearLabel: string;
  sourceUnavailable?: boolean;
  onSaved: () => Promise<void> | void;
}

function parseBreaks(rows: PeriodConfigSlot[]): EditableBreak[] {
  const blocked = rows.filter((row) => row.is_blocked);
  const grouped = new Map<string, {
    row: PeriodConfigSlot;
    days: Set<string>;
    after: number;
    sourceRowsByDay: Record<string, { start_time: string; end_time: string }>;
    sourceAfterByDay: Record<string, number>;
  }>();
  for (const row of blocked) {
    const key = [row.slot_label || "BREAK", row.interval_type, row.start_time, row.duration_minutes].join("|");
    const entry = grouped.get(key) ?? {
      row,
      days: new Set<string>(),
      after: 0,
      sourceRowsByDay: {},
      sourceAfterByDay: {},
    };
    entry.days.add(row.day);
    const preceding = rows.filter((candidate) => !candidate.is_blocked && candidate.day === row.day && candidate.end_time <= row.start_time).length;
    entry.sourceRowsByDay[row.day] = { start_time: row.start_time, end_time: row.end_time };
    entry.sourceAfterByDay[row.day] = preceding;
    entry.after = Math.max(entry.after, preceding);
    grouped.set(key, entry);
  }
  return Array.from(grouped.values()).map(({ row, days, after, sourceRowsByDay, sourceAfterByDay }, index) => ({
    localId: Date.now() + index,
    label: row.slot_label || "BREAK",
    interval_type: (INTERVAL_TYPES.some((item) => item.value === row.interval_type)
      ? row.interval_type
      : "INSTITUTIONAL_BREAK") as BreakIntervalType,
    after_period: Math.max(1, after),
    duration_minutes: row.duration_minutes,
    days: Array.from(days),
    sourceRowsByDay,
    sourceAfterByDay,
  })).sort((left, right) => {
    const leftStart = Object.values(left.sourceRowsByDay || {}).map((item) => item.start_time).sort()[0] || "";
    const rightStart = Object.values(right.sourceRowsByDay || {}).map((item) => item.start_time).sort()[0] || "";
    return leftStart.localeCompare(rightStart);
  });
}

function mostCommon(values: number[], fallback: number): number {
  if (!values.length) return fallback;
  const counts = new Map<number, number>();
  for (const value of values) counts.set(value, (counts.get(value) || 0) + 1);
  return [...counts.entries()].sort((a, b) => b[1] - a[1])[0][0];
}

function clockMinutes(value: string): number | null {
  const match = /^(\d{1,2}):(\d{2})(?::\d{2})?$/.exec(value);
  if (!match) return null;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (hours > 23 || minutes > 59) return null;
  return hours * 60 + minutes;
}

function findUnsupportedGeometry(
  rows: PeriodConfigSlot[],
  workingDays: string[],
  periodsPerDay: number,
  perDayPeriodCaps: Record<string, number>,
  periodDuration: number,
  startTime: string,
  breaks: EditableBreak[],
): string[] {
  const issues: string[] = [];
  const start = clockMinutes(startTime);
  if (start == null) return ["The saved calendar has a start time the preset editor cannot represent."];
  const teaching = rows.filter((row) => !row.is_blocked && row.period > 0);

  for (const day of workingDays) {
    const dayRows = teaching.filter((row) => row.day === day);
    const cap = Math.min(periodsPerDay, perDayPeriodCaps[day] ?? periodsPerDay);
    const byPeriod = new Map(dayRows.map((row) => [row.period, row]));
    if (byPeriod.size !== dayRows.length || dayRows.length !== cap || Array.from({ length: cap }, (_, index) => index + 1).some((period) => !byPeriod.has(period))) {
      issues.push(`${day} does not have the complete consecutive period sequence supported by this editor.`);
      continue;
    }

    let cursor = start;
    for (let period = 1; period <= cap; period += 1) {
      const row = byPeriod.get(period)!;
      const actualStart = clockMinutes(row.start_time);
      const actualEnd = clockMinutes(row.end_time);
      if (actualStart == null || actualEnd == null
        || actualStart !== cursor
        || row.duration_minutes !== periodDuration
        || actualEnd !== cursor + periodDuration) {
        issues.push(`${day} P${period} has a different start time or duration from the preset grid.`);
        break;
      }
      cursor += periodDuration;
      for (const item of breaks) {
        if (!(item.days || []).includes(day) || item.after_period !== period) continue;
        const source = item.sourceRowsByDay?.[day];
        const sourceAfter = item.sourceAfterByDay?.[day];
        if (sourceAfter !== period) {
          issues.push(`${day} ${item.label} cannot be represented at one shared after-period across its selected days.`);
        }
        const expectedEnd = cursor + item.duration_minutes;
        if (!source || clockMinutes(source.start_time) !== cursor || clockMinutes(source.end_time) !== expectedEnd) {
          issues.push(`${day} ${item.label} is not positioned exactly after P${period} in the preset grid.`);
        }
        cursor = expectedEnd;
      }
    }
  }

  for (const item of breaks) {
    for (const day of item.days || []) {
      if (!workingDays.includes(day) || item.after_period < 1 || item.after_period > (perDayPeriodCaps[day] ?? periodsPerDay)) {
        issues.push(`${day} ${item.label} is outside the preset editor's supported teaching-period range.`);
      }
      if (item.sourceAfterByDay?.[day] === 0) {
        issues.push(`${day} ${item.label} occurs before the first teaching period and needs per-period editing.`);
      }
    }
  }

  if (teaching.some((row) => (row.coordinate_span ?? 1) > 1)) {
    issues.push("A teaching interval spans multiple coordinates and needs per-period editing.");
  }

  if (teaching.some((row) => !workingDays.includes(row.day))) {
    issues.push("Saved teaching periods exist on a day outside the selected working week.");
  }
  return Array.from(new Set(issues));
}

function findOmittedCoordinates(
  savedCoordinates: Array<{ day: string; period: number }>,
  workingDays: string[],
  periodsPerDay: number,
  perDayPeriodCaps: Record<string, number>,
  breaks: EditableBreak[],
): Array<{ day: string; period: number }> {
  const generated = new Set<string>();
  for (const day of workingDays) {
    const cap = Math.min(periodsPerDay, perDayPeriodCaps[day] ?? periodsPerDay);
    for (let period = 1; period <= cap; period += 1) generated.add(`${day}|${period}`);
    const breakCount = breaks.filter((item) => (item.days || []).includes(day) && item.after_period <= cap).length;
    for (let index = 1; index <= breakCount; index += 1) generated.add(`${day}|-${index}`);
  }
  return savedCoordinates.filter(({ day, period }) => !generated.has(`${day}|${period}`));
}

export function YearShiftCalendarEditor({ academicYearId, academicYearLabel, sourceUnavailable = false, onSaved }: YearShiftCalendarEditorProps) {
  const [shifts, setShifts] = useState<CalendarShiftMaster[]>([]);
  const [shiftCode, setShiftCode] = useState("");
  const [creatingShift, setCreatingShift] = useState(false);
  const [periodDayFilter, setPeriodDayFilter] = useState<string>("ALL");
  const [shiftName, setShiftName] = useState("");
  const [shiftIsDefault, setShiftIsDefault] = useState(false);
  const [shiftIsActive, setShiftIsActive] = useState(true);
  const [workingDays, setWorkingDays] = useState<string[]>(["MON", "TUE", "WED", "THU", "FRI"]);
  const [periodsPerDay, setPeriodsPerDay] = useState(7);
  const [perDayPeriodCaps, setPerDayPeriodCaps] = useState<Record<string, number>>({});
  const [periodDuration, setPeriodDuration] = useState(50);
  const [startTime, setStartTime] = useState("09:00");
  const [breaks, setBreaks] = useState<EditableBreak[]>([]);
  const [loadingShifts, setLoadingShifts] = useState(false);
  const [loadingGrid, setLoadingGrid] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savingMetadata, setSavingMetadata] = useState(false);
  const [gridLoaded, setGridLoaded] = useState(false);
  const [savedCoordinates, setSavedCoordinates] = useState<Array<{ day: string; period: number }>>([]);
  const [calendarRows, setCalendarRows] = useState<PeriodConfigSlot[]>([]);
  const [persistedCalendarRows, setPersistedCalendarRows] = useState<PeriodConfigSlot[]>([]);
  const [savingCustomCalendar, setSavingCustomCalendar] = useState(false);
  const [customEditorEnabled, setCustomEditorEnabled] = useState(false);
  const [newRowDay, setNewRowDay] = useState("MON");
  const [unsupportedGeometry, setUnsupportedGeometry] = useState<string[]>([]);
  const [confirmCoordinateRemoval, setConfirmCoordinateRemoval] = useState(false);
  const [gridNeedsInitialization, setGridNeedsInitialization] = useState(false);
  const [initializeGridConfirmed, setInitializeGridConfirmed] = useState(false);
  const [shiftLoadError, setShiftLoadError] = useState<string | null>(null);
  const [gridLoadError, setGridLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [shiftReloadKey, setShiftReloadKey] = useState(0);
  const gridRequestGeneration = useRef(0);

  const shiftCodes = useMemo(() => shifts.map((shift) => shift.code), [shifts]);
  const selectedShift = shifts.find((shift) => shift.code === shiftCode.trim().toUpperCase()) || null;

  useEffect(() => {
    let active = true;
    setLoadingShifts(true);
    setShiftLoadError(null);
    timetableApi.getCalendarShifts(academicYearId ?? undefined)
      .then((response) => {
        if (!active) return;
        const available = Array.isArray(response.data) ? response.data : [];
        setShifts(available);
        setCreatingShift(available.length === 0);
        setShiftCode((current) => {
          if (available.some((shift) => shift.code === current)) return current;
          return available.find((shift) => shift.is_default)?.code || available[0]?.code || "";
        });
      })
      .catch((reason: unknown) => {
        if (!active) return;
        const message = formatApiError(reason);
        setShiftLoadError(message);
        setError(message);
      })
      .finally(() => { if (active) setLoadingShifts(false); });
    return () => { active = false; };
  }, [academicYearId, shiftReloadKey]);

  useEffect(() => {
    if (selectedShift) {
      setShiftName(selectedShift.name);
      setShiftIsDefault(selectedShift.is_default);
      setShiftIsActive(selectedShift.is_active);
    } else {
      setShiftName(shiftCode ? `${shiftCode.trim().toUpperCase().replaceAll("_", " ")} Shift` : "");
      setShiftIsDefault(false);
      setShiftIsActive(true);
    }
  }, [selectedShift, shiftCode]);

  const loadShiftCalendar = useCallback(async () => {
    const requestGeneration = ++gridRequestGeneration.current;
    const isCurrentRequest = () => requestGeneration === gridRequestGeneration.current;
    if (!shiftCode.trim()) return;
    setLoadingGrid(true);
    setGridLoaded(false);
    setGridNeedsInitialization(false);
    setInitializeGridConfirmed(false);
    setGridLoadError(null);
    setError(null);
    try {
      const response = await timetableApi.getPeriodConfigs(shiftCode.trim().toUpperCase(), academicYearId ?? undefined);
      if (!isCurrentRequest()) return;
      const rows = Array.isArray(response.data) ? response.data : [];
      setCalendarRows(rows);
      setPersistedCalendarRows(rows);
      setSavedCoordinates(rows.map(({ day, period }) => ({ day, period })));
      const teaching = rows.filter((row) => !row.is_blocked && row.period > 0);
      setGridNeedsInitialization(rows.length === 0);
      if (teaching.length) {
        const dayCaps = Object.fromEntries(DAYS.map((day) => [
          day,
          Math.max(0, ...teaching.filter((row) => row.day === day).map((row) => row.period)),
        ]).filter(([, cap]) => Number(cap) > 0)) as Record<string, number>;
        const selectedDays = DAYS.filter((day) => dayCaps[day] !== undefined);
        setWorkingDays(selectedDays);
        setPerDayPeriodCaps(dayCaps);
        setPeriodsPerDay(Math.max(...Object.values(dayCaps)));
        const loadedDuration = mostCommon(teaching.map((row) => row.duration_minutes), 50);
        const loadedStart = teaching.map((row) => row.start_time.slice(0, 5)).sort()[0] || "09:00";
        const loadedBreaks = parseBreaks(rows);
        setPeriodDuration(loadedDuration);
        setStartTime(loadedStart);
        setBreaks(loadedBreaks);
        const geometry = findUnsupportedGeometry(
          rows,
          selectedDays,
          Math.max(...Object.values(dayCaps)),
          dayCaps,
          loadedDuration,
          loadedStart,
          loadedBreaks,
        );
        setUnsupportedGeometry(geometry);
        setCustomEditorEnabled(geometry.length > 0);
      } else if (rows.length === 0) {
        setSavedCoordinates([]);
        setUnsupportedGeometry([]);
        const selected = shifts.find((shift) => shift.code === shiftCode.trim().toUpperCase());
        setWorkingDays(["MON", "TUE", "WED", "THU", "FRI"]);
        setPeriodsPerDay(7);
        setPerDayPeriodCaps({});
        setPeriodDuration(50);
        setStartTime(selected?.start_time?.slice(0, 5) || "09:00");
        setBreaks([]);
        setCustomEditorEnabled(false);
      } else {
        setSavedCoordinates(rows.map(({ day, period }) => ({ day, period })));
        setUnsupportedGeometry(["The saved calendar has no teaching periods, so it cannot be safely edited."]);
        setGridLoadError("The saved calendar has no teaching periods, so it cannot be safely edited.");
        setError("The saved calendar has no teaching periods, so it cannot be safely edited.");
        setCustomEditorEnabled(false);
      }
      setGridLoaded(true);
    } catch (reason: unknown) {
      if (isCurrentRequest()) {
        const message = formatApiError(reason);
        setGridLoadError(message);
        setError(message);
      }
    } finally {
      if (isCurrentRequest()) setLoadingGrid(false);
    }
  }, [academicYearId, shiftCode, shifts]);

  useEffect(() => {
    void loadShiftCalendar();
    return () => { gridRequestGeneration.current += 1; };
  }, [loadShiftCalendar, reloadKey]);

  const toggleWorkingDay = (day: string) => {
    const removing = workingDays.includes(day);
    setWorkingDays((current) => current.includes(day) ? current.filter((item) => item !== day) : DAYS.filter((item) => current.includes(item) || item === day));
    if (removing) {
      setPerDayPeriodCaps((current) => { const next = { ...current }; delete next[day]; return next; });
      setBreaks((current) => current.map((item) => ({ ...item, days: (item.days || []).filter((itemDay) => itemDay !== day) })));
    }
  };

  const dayPeriodCap = (day: string) => Math.min(periodsPerDay, perDayPeriodCaps[day] ?? periodsPerDay);
  const breakPeriodCap = (item: EditableBreak) => Math.min(
    ...((item.days || []).filter((day) => workingDays.includes(day)).map(dayPeriodCap)),
    periodsPerDay,
  );
  const omittedCoordinates = useMemo(() => findOmittedCoordinates(
    savedCoordinates,
    workingDays,
    periodsPerDay,
    perDayPeriodCaps,
    breaks,
  ), [savedCoordinates, workingDays, periodsPerDay, perDayPeriodCaps, breaks]);

  useEffect(() => {
    setConfirmCoordinateRemoval(false);
  }, [omittedCoordinates]);

  const changePeriodsPerDay = (value: number) => {
    const next = Math.max(1, Math.min(MAX_CALENDAR_PERIODS, value || 1));
    // Keep only explicit weekday overrides. On a new calendar, an empty map
    // means every day follows the overall maximum; materializing the previous
    // maximum here would silently cap a newly raised limit at its old value.
    const nextCaps = Object.fromEntries(workingDays
      .filter((day) => perDayPeriodCaps[day] !== undefined)
      .map((day) => [day, Math.min(next, perDayPeriodCaps[day])]));
    setPeriodsPerDay(next);
    setPerDayPeriodCaps(nextCaps);
    const getNextBreakCap = (item: EditableBreak) => Math.min(
      ...((item.days || []).filter((day) => workingDays.includes(day)).map((day) => Number(nextCaps[day] ?? next))),
      next,
    );
    setBreaks((current) => current.map((item) => ({ ...item, after_period: Math.min(item.after_period, getNextBreakCap(item)) })));
  };

  const changeDayPeriodCap = (day: string, value: number) => {
    const next = Math.max(1, Math.min(periodsPerDay, value || 1));
    setPerDayPeriodCaps((current) => ({ ...current, [day]: next }));
    setBreaks((current) => current.map((item) => ({
      ...item,
      after_period: (item.days || []).includes(day) ? Math.min(item.after_period, next) : item.after_period,
    })));
  };

  const updateBreak = (localId: number, update: Partial<EditableBreak>) => {
    setBreaks((current) => current.map((item) => item.localId === localId ? { ...item, ...update } : item));
  };

  const saveCalendar = async (event: React.FormEvent) => {
    event.preventDefault();
    if (saving || sourceUnavailable || !gridLoaded || shiftLoadError || gridLoadError || unsupportedGeometry.length || (omittedCoordinates.length && !confirmCoordinateRemoval) || (gridNeedsInitialization && !initializeGridConfirmed)) return;
    const normalizedShift = shiftCode.trim().toUpperCase();
    if (!normalizedShift) return setError("Enter a shift code.");
    if (!creatingShift && !shiftCodes.includes(normalizedShift)) {
      return setError("Choose a registered shift or select Add a new shift.");
    }
    if (!workingDays.length) return setError("Select at least one working day.");
    if (breaks.some((item) => !item.label.trim() || !item.days?.length || item.days.some((day) => !workingDays.includes(day) || item.after_period > dayPeriodCap(day)))) {
      return setError("Each break needs a valid after-period for every selected working day.");
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const response = await timetableApi.generateTimeGridFromPreset({
        preset_key: "CUSTOM",
        academic_year_id: academicYearId,
        shift_code: normalizedShift,
        ...(creatingShift ? { shift_name: shiftName.trim() } : {}),
        expected_working_days: [...workingDays],
        expected_periods_by_day: Object.fromEntries(workingDays.map((day) => [
          day,
          Array.from({ length: dayPeriodCap(day) }, (_, index) => index + 1),
        ])),
        working_days: workingDays,
        daily_periods: periodsPerDay,
        per_day_period_caps: Object.fromEntries(workingDays.map((day) => [day, dayPeriodCap(day)])),
        period_duration_minutes: periodDuration,
        morning_start: startTime,
        breaks: breaks.map(({ localId: _localId, sourceRowsByDay: _sourceRowsByDay, sourceAfterByDay: _sourceAfterByDay, ...item }) => ({ ...item, label: item.label.trim() })),
        replace_existing_shift: true,
        sync_legacy_time_slots: false,
      });
      setNotice(`Saved ${normalizedShift} for ${academicYearLabel} (${response.data.created_period_configs} teaching and break slots).`);
      if (creatingShift) {
        setCreatingShift(false);
        setShiftReloadKey((current) => current + 1);
      }
      setReloadKey((current) => current + 1);
      await onSaved();
    } catch (reason: unknown) {
      setError(formatApiError(reason));
    } finally {
      setSaving(false);
    }
  };

  const updateCalendarRow = (id: number, patch: Partial<PeriodConfigSlot>) => {
    setCalendarRows((current) => current.map((row) => row.id === id ? { ...row, ...patch } : row));
    setError(null);
  };

  const nextDraftClock = (day: string, durationMinutes: number): { start_time: string; end_time: string } | null => {
    const rowsForDay = calendarRows.filter((row) => row.day === day);
    const latestEnd = rowsForDay.reduce((latest, row) => Math.max(latest, clockMinutes(row.end_time) ?? 0), clockMinutes(startTime) ?? 9 * 60);
    if (latestEnd + durationMinutes > 23 * 60 + 59) return null;
    const format = (minutes: number) => `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}:00`;
    return { start_time: format(latestEnd), end_time: format(latestEnd + durationMinutes) };
  };

  const addTeachingPeriod = () => {
    const occupied = new Set(calendarRows.filter((row) => row.day === newRowDay && !row.is_blocked).map((row) => row.period));
    const period = Array.from({ length: MAX_CALENDAR_PERIODS }, (_, index) => index + 1).find((candidate) => !occupied.has(candidate));
    if (period == null) {
      setError(`${newRowDay} already has all ${MAX_CALENDAR_PERIODS} teaching period coordinates.`);
      return;
    }
    const clock = nextDraftClock(newRowDay, periodDuration);
    if (!clock) {
      setError(`There is not enough time left on ${newRowDay} to add a ${periodDuration}-minute teaching period.`);
      return;
    }
    setCalendarRows((current) => [...current, {
      id: -Date.now() - current.length,
      academic_year_id: academicYearId,
      shift_id: shiftCode.trim().toUpperCase(),
      day: newRowDay,
      period,
      slot_label: `P${period}`,
      ...clock,
      duration_minutes: periodDuration,
      coordinate_span: 1,
      is_blocked: false,
      block_reason: null,
      interval_type: "TEACHING_PERIOD",
    }]);
    setError(null);
  };

  const addBlockedInterval = () => {
    const occupied = new Set(calendarRows.filter((row) => row.day === newRowDay && row.is_blocked).map((row) => row.period));
    let period = -1;
    while (occupied.has(period)) period -= 1;
    const duration = 15;
    const clock = nextDraftClock(newRowDay, duration);
    if (!clock) {
      setError(`There is not enough time left on ${newRowDay} to add a blocked interval.`);
      return;
    }
    setCalendarRows((current) => [...current, {
      id: -Date.now() - current.length,
      academic_year_id: academicYearId,
      shift_id: shiftCode.trim().toUpperCase(),
      day: newRowDay,
      period,
      slot_label: "BREAK",
      ...clock,
      duration_minutes: duration,
      coordinate_span: 1,
      is_blocked: true,
      block_reason: null,
      interval_type: "INSTITUTIONAL_BREAK",
    }]);
    setError(null);
  };

  const removeCalendarRow = (id: number) => {
    setCalendarRows((current) => current.filter((row) => row.id !== id));
    setError(null);
  };

  const calendarNeedsSave = useMemo(() => calendarRows.some((row) => {
    const original = persistedCalendarRows.find((saved) => saved.id === row.id);
    return !original || row.start_time !== original.start_time || row.end_time !== original.end_time
      || row.slot_label !== original.slot_label || row.interval_type !== original.interval_type
      || row.block_reason !== original.block_reason
      || (row.coordinate_span ?? 1) !== (original.coordinate_span ?? 1);
  }) || calendarRows.length !== persistedCalendarRows.length
    || (academicYearId != null && calendarRows.some((row) => row.academic_year_id !== academicYearId)), [academicYearId, calendarRows, persistedCalendarRows]);

  const saveCustomCalendar = async () => {
    if (savingCustomCalendar || !calendarNeedsSave || !calendarRows.length || sourceUnavailable || gridLoadError || shiftLoadError || (gridNeedsInitialization && !initializeGridConfirmed)) return;
    const normalizedShift = shiftCode.trim().toUpperCase();
    if (!normalizedShift) return setError("Enter a shift code before saving this calendar.");
    if (creatingShift) {
      if (!shiftName.trim()) return setError("Enter a shift name before saving this calendar.");
      if (shiftCodes.includes(normalizedShift)) return setError("That shift code already exists. Choose the registered shift instead.");
    } else if (!selectedShift || !selectedShift.is_active) {
      setError("Choose an active shift before saving this calendar.");
      return;
    }
    if (!calendarRows.some((row) => row.period > 0 && !row.is_blocked)) {
      setError("Add at least one teaching period before saving this calendar.");
      return;
    }
    const coordinates = new Set<string>();
    for (const row of calendarRows) {
      const coordinate = `${row.day}|${row.period}`;
      if (coordinates.has(coordinate)) {
        setError(`The calendar contains duplicate coordinates for ${row.day} ${row.period}.`);
        return;
      }
      coordinates.add(coordinate);
      const start = clockMinutes(row.start_time);
      const end = clockMinutes(row.end_time);
      if (start == null || end == null || end <= start) {
        setError(`${row.day} ${row.is_blocked ? row.slot_label || "break" : `P${row.period}`} needs an end time after its start time.`);
        return;
      }
      if (row.is_blocked && !(row.slot_label || "").trim()) {
        setError(`${row.day} blocked intervals need a label.`);
        return;
      }
    }
    const sortedByDay = [...calendarRows].sort((a, b) => a.day.localeCompare(b.day)
      || (clockMinutes(a.start_time) ?? 0) - (clockMinutes(b.start_time) ?? 0));
    for (let index = 1; index < sortedByDay.length; index += 1) {
      const previous = sortedByDay[index - 1];
      const current = sortedByDay[index];
      const previousEnd = clockMinutes(previous.end_time);
      const currentStart = clockMinutes(current.start_time);
      if (previous.day === current.day && previousEnd != null && currentStart != null && previousEnd > currentStart) {
        setError(`${current.day} ${current.is_blocked ? current.slot_label || "break" : `P${current.period}`} overlaps ${previous.is_blocked ? previous.slot_label || "a blocked interval" : `P${previous.period}`}.`);
        return;
      }
    }

    setSavingCustomCalendar(true);
    setError(null);
    setNotice(null);
    try {
      const response = await timetableApi.replacePeriodConfigCalendar({
        academic_year_id: academicYearId,
        shift_id: normalizedShift,
        ...(creatingShift ? { create_shift: true, shift_name: shiftName.trim() } : {}),
        expected_working_days: [...new Set(calendarRows
          .filter((row) => !row.is_blocked && row.period > 0)
          .map((row) => row.day))].sort((a, b) => DAYS.indexOf(a as (typeof DAYS)[number]) - DAYS.indexOf(b as (typeof DAYS)[number])),
        expected_periods_by_day: Object.fromEntries(DAYS.flatMap((day) => {
          const periods = [...new Set(calendarRows
            .filter((row) => !row.is_blocked && row.period > 0 && row.day === day)
            .map((row) => row.period))].sort((a, b) => a - b);
          return periods.length ? [[day, periods]] : [];
        })),
        rows: calendarRows.map((row) => ({
          day: row.day,
          period: row.period,
          slot_label: row.slot_label ?? null,
          start_time: row.start_time,
          end_time: row.end_time,
          coordinate_span: row.coordinate_span ?? 1,
          is_blocked: row.is_blocked,
          block_reason: row.block_reason ?? null,
          interval_type: row.interval_type,
        })),
      });
      setCalendarRows(response.data);
      setPersistedCalendarRows(response.data);
      setSavedCoordinates(response.data.map(({ day, period }) => ({ day, period })));
      setNotice(academicYearId != null && persistedCalendarRows.some((row) => row.academic_year_id !== academicYearId)
        ? `Copied and saved a complete ${normalizedShift} calendar for ${academicYearLabel}.`
        : `Saved the complete ${normalizedShift} calendar for ${academicYearLabel}.`);
      setGridNeedsInitialization(false);
      setInitializeGridConfirmed(false);
      if (creatingShift) {
        setCreatingShift(false);
        setShiftReloadKey((current) => current + 1);
      }
      setReloadKey((current) => current + 1);
      await onSaved();
    } catch (reason: unknown) {
      setError(formatApiError(reason));
    } finally {
      setSavingCustomCalendar(false);
    }
  };

  const saveShiftMetadata = async () => {
    if (!selectedShift) return;
    const normalizedName = shiftName.trim();
    if (!normalizedName) {
      setError("Enter a shift name.");
      return;
    }
    setSavingMetadata(true);
    setError(null);
    setNotice(null);
    try {
      await timetableApi.updateCalendarShift(selectedShift.id, {
        name: normalizedName,
        is_default: shiftIsDefault,
        is_active: shiftIsActive,
      });
      setNotice(`Updated metadata for ${selectedShift.code}.`);
      setShiftReloadKey((current) => current + 1);
    } catch (reason: unknown) {
      setError(formatApiError(reason));
    } finally {
      setSavingMetadata(false);
    }
  };

  return (
    <section className="it-panel mt-4" aria-labelledby="year-shift-calendar-title">
      <div className="it-panel-top">
        <div>
          <h3 id="year-shift-calendar-title" className="it-heading">Custom calendar for {academicYearLabel}</h3>
          <p className="it-description">Set this shift’s working week, bell timing, and breaks. Matching saved periods keep their IDs; new periods are added. Removing saved coordinates requires confirmation and is rejected if a timetable version already uses them.</p>
        </div>
      </div>
      {error && <div role="alert" className="it-notice it-notice-error">
        <span>{shiftLoadError || gridLoadError ? `Calendar data could not be loaded: ${error}` : error}</span>
        {(shiftLoadError || gridLoadError) && <button type="button" className="it-button" onClick={() => {
          setError(null);
          setShiftReloadKey((current) => current + 1);
          setReloadKey((current) => current + 1);
        }} disabled={loadingShifts || loadingGrid}>Retry calendar data</button>}
      </div>}
      {sourceUnavailable && <div role="status" className="it-notice it-notice-warning">Calendar source records could not be read. Retry the configuration load before editing or saving this calendar.</div>}
      {notice && <div role="status" className="it-notice it-notice-success">{notice}</div>}
      <form onSubmit={(event) => void saveCalendar(event)} className="space-y-4 p-4">
        {gridNeedsInitialization && !initializeGridConfirmed && <div role="status" className="it-notice it-notice-warning">
          <p>No calendar is saved for this shift in {academicYearLabel}. The values below are starter values, not copied from legacy time slots or another academic period. Starting a calendar creates a new year and shift grid; existing institution-wide time slots remain unchanged.</p>
          <button type="button" className="it-button" onClick={() => setInitializeGridConfirmed(true)} disabled={sourceUnavailable || loadingGrid || loadingShifts || Boolean(shiftLoadError || gridLoadError)}>Start a new calendar from these values</button>
        </div>}
        {gridNeedsInitialization && initializeGridConfirmed && <p role="status" className="it-notice it-notice-warning">New calendar setup selected. Review every value below; saving creates a year and shift grid and leaves institution-wide time slots unchanged.</p>}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="it-badge tabular-nums">{workingDays.length} working days</span>
          <span className="it-badge tabular-nums">{periodsPerDay} max periods/day</span>
          <span className="it-badge tabular-nums">{periodDuration} min/period</span>
          <span className="it-badge tabular-nums">{breaks.length} break{breaks.length === 1 ? "" : "s"}</span>
          {creatingShift ? <span className="it-badge">New shift draft</span> : selectedShift && (
            <span className="it-badge">{selectedShift.is_active ? "Active" : "Inactive"}{selectedShift.is_default ? " · Default" : ""}</span>
          )}
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="it-field">Shift
            <select aria-label="Calendar shift" value={creatingShift ? "__CREATE_SHIFT__" : shiftCode} onChange={(event) => {
              if (event.target.value === "__CREATE_SHIFT__") {
                setCreatingShift(true);
                setShiftCode("");
              } else {
                setCreatingShift(false);
                setShiftCode(event.target.value);
              }
            }} disabled={loadingShifts}>
              {shiftCodes.map((code) => <option key={code} value={code}>{code}</option>)}
              <option value="__CREATE_SHIFT__">Add a new shift…</option>
            </select>
          </label>
          {creatingShift && <label className="it-field">New shift code
            <input aria-label="New shift code" value={shiftCode} onChange={(event) => setShiftCode(event.target.value.toUpperCase())} required maxLength={20} placeholder="For example, EVENING" />
            <span className="it-note">Saving this calendar registers the shift for {academicYearLabel}.</span>
          </label>}
          {creatingShift && <label className="it-field">New shift name
            <input aria-label="New shift name" value={shiftName} onChange={(event) => setShiftName(event.target.value)} required maxLength={100} placeholder="For example, Evening" />
          </label>}
          <label className="it-field">Maximum teaching periods per day<input type="number" min={1} max={MAX_CALENDAR_PERIODS} value={periodsPerDay} onChange={(event) => changePeriodsPerDay(Number(event.target.value))} required disabled={loadingGrid} /></label>
          <label className="it-field">Period duration (minutes)<input type="number" min={20} max={180} value={periodDuration} onChange={(event) => setPeriodDuration(Math.max(20, Math.min(180, Number(event.target.value) || 20)))} required disabled={loadingGrid} /></label>
          <label className="it-field">First period starts<input type="time" value={startTime} onChange={(event) => setStartTime(event.target.value)} required disabled={loadingGrid} /></label>
        </div>

        {selectedShift && (
          <details className="rounded-xl border border-[var(--color-border)]" open={shiftCodes.length > 1 || undefined}>
            <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-4 py-2.5 text-sm font-semibold text-[var(--color-text-primary)]">
              <span>Shift metadata ({selectedShift.code} · {selectedShift.name})</span>
              <span className="text-xs font-normal text-[var(--color-text-muted)]">{selectedShift.is_default ? "Default" : "Custom"} · {selectedShift.is_active ? "Active" : "Inactive"}</span>
            </summary>
            <fieldset className="grid gap-3 border-t border-[var(--color-border)] p-4 sm:grid-cols-2 lg:grid-cols-4" disabled={savingMetadata}>
              <label className="it-field">Shift name<input aria-label="Shift name" value={shiftName} onChange={(event) => setShiftName(event.target.value)} maxLength={100} required /></label>
              <label className="it-checkbox self-end"><input type="checkbox" aria-label="Default shift" checked={shiftIsDefault} onChange={(event) => setShiftIsDefault(event.target.checked)} />Default shift</label>
              <label className="it-checkbox self-end"><input type="checkbox" aria-label="Active shift" checked={shiftIsActive} disabled={selectedShift.is_default && shiftIsActive} onChange={(event) => setShiftIsActive(event.target.checked)} />Active shift</label>
              <div className="flex flex-col justify-end gap-2">
                <button type="button" className="it-button" onClick={() => void saveShiftMetadata()} disabled={savingMetadata || !shiftName.trim() || (selectedShift.is_default && !shiftIsDefault)}>
                  <Save size={15} aria-hidden="true" />{savingMetadata ? "Saving metadata…" : "Save shift metadata"}
                </button>
                {selectedShift.academic_year_id == null && academicYearId != null && <p className="it-note">This inherited shift is institution-wide; metadata changes apply across academic periods.</p>}
                {selectedShift.is_default && <p className="it-note">Assign another shift as default before deactivating or clearing this default.</p>}
              </div>
            </fieldset>
          </details>
        )}

        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold text-[var(--color-foreground)]">Working days</legend>
          <div className="flex flex-wrap gap-2">{DAYS.map((day) => (
            <label key={day} className="it-checkbox"><input type="checkbox" checked={workingDays.includes(day)} onChange={() => toggleWorkingDay(day)} disabled={loadingGrid} />{day}</label>
          ))}</div>
        </fieldset>

        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold text-[var(--color-foreground)]">Teaching periods by weekday</legend>
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">{workingDays.map((day) => (
            <label key={day} className="it-field">{day} periods
              <input aria-label={`${day} teaching periods`} type="number" min={1} max={periodsPerDay} value={dayPeriodCap(day)} onChange={(event) => changeDayPeriodCap(day, Number(event.target.value))} required disabled={loadingGrid} />
            </label>
          ))}</div>
          <p className="it-note !mt-1">Set a shorter teaching day for any weekday. The overall daily maximum above caps these values.</p>
        </fieldset>

        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div><h4 className="font-semibold">Break windows</h4><p className="it-note m-0">Breaks are generated on the selected days after the specified teaching period.</p></div>
            <button type="button" className="it-button" onClick={() => setBreaks((current) => [...current, { localId: Date.now(), label: "BREAK", interval_type: "INSTITUTIONAL_BREAK", after_period: Math.min(2, Math.min(...workingDays.map(dayPeriodCap))), duration_minutes: 15, days: [...workingDays] }])} disabled={loadingGrid || !workingDays.length}>
              <Plus size={15} aria-hidden="true" /> Add break
            </button>
          </div>
          {breaks.length === 0 && <p className="it-empty">No break windows. Add one if this shift has a break, meal, prayer, or assembly interval.</p>}
          {breaks.map((item) => (
            <div key={item.localId} className="grid gap-3 rounded-xl border border-[var(--color-border)] p-3 sm:grid-cols-2 lg:grid-cols-5">
              <label className="it-field">Label<input value={item.label} onChange={(event) => updateBreak(item.localId, { label: event.target.value })} maxLength={20} required disabled={loadingGrid} /></label>
              <label className="it-field">Break type<select value={item.interval_type} onChange={(event) => updateBreak(item.localId, { interval_type: event.target.value as BreakIntervalType })} disabled={loadingGrid}>{INTERVAL_TYPES.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
              <label className="it-field">After period<input type="number" min={1} max={breakPeriodCap(item)} value={item.after_period} onChange={(event) => updateBreak(item.localId, { after_period: Math.max(1, Math.min(breakPeriodCap(item), Number(event.target.value) || 1)) })} required disabled={loadingGrid} /></label>
              <label className="it-field">Duration (minutes)<input type="number" min={5} max={180} value={item.duration_minutes} onChange={(event) => updateBreak(item.localId, { duration_minutes: Math.max(5, Math.min(180, Number(event.target.value) || 5)) })} required disabled={loadingGrid} /></label>
              <button type="button" className="it-button it-button-danger self-end" onClick={() => setBreaks((current) => current.filter((entry) => entry.localId !== item.localId))} aria-label={`Remove ${item.label || "break"}`} disabled={loadingGrid}><Trash2 size={15} aria-hidden="true" /> Remove</button>
              <fieldset className="sm:col-span-2 lg:col-span-5">
                <legend className="text-xs font-semibold">Days this break applies</legend>
                <div className="mt-2 flex flex-wrap gap-2">{workingDays.map((day) => (
                  <label key={day} className="it-checkbox"><input type="checkbox" checked={(item.days || []).includes(day)} onChange={(event) => updateBreak(item.localId, { days: event.target.checked ? [...(item.days || []), day] : (item.days || []).filter((entry) => entry !== day) })} disabled={loadingGrid} />{day}</label>
                ))}</div>
              </fieldset>
            </div>
          ))}
        </div>

        {unsupportedGeometry.length > 0 && <div className="it-notice it-notice-warning flex-col gap-1.5" role="status">
          <p className="m-0 font-semibold">This saved calendar has timing details the preset editor cannot represent without changing them:</p>
          <ul className="m-0 list-disc pl-5 text-xs space-y-0.5">{unsupportedGeometry.map((issue) => <li key={issue}>{issue}</li>)}</ul>
          <p className="m-0 text-xs">Use the per-period editor below to adjust a single interval while preserving every other saved time.</p>
        </div>}
        {!customEditorEnabled && <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--color-border)] p-3">
          <p className="it-note m-0">Need different period lengths, exact bell times, or a hand-built calendar? Edit each saved interval directly.</p>
          <button type="button" className="it-button" onClick={() => setCustomEditorEnabled(true)} disabled={loadingGrid || !gridLoaded || (gridNeedsInitialization && !initializeGridConfirmed)}>
            Edit periods individually
          </button>
        </div>}
        {customEditorEnabled && <fieldset disabled={loadingGrid} className="m-0 min-w-0 border-0 p-0"><section aria-labelledby="per-period-clock-title" className="space-y-3">
          <div>
            <h4 id="per-period-clock-title" className="font-semibold">Per-period clock times</h4>
            <p className="it-note">Add or remove teaching periods and blocked intervals, or adjust exact clocks. Changes stay in this draft until the complete calendar is saved.</p>
          </div>
          {academicYearId != null && calendarRows.some((row) => row.academic_year_id !== academicYearId) && <p className="it-notice it-notice-warning" role="note">These rows are inherited from the institution calendar. Saving creates a complete copy for {academicYearLabel}; it does not change the institution-wide calendar.</p>}
          {creatingShift && <p className="it-notice it-notice-warning" role="note">Saving this draft will register the new shift and its complete calendar together.</p>}
          <fieldset className="flex flex-wrap items-center gap-2.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3" disabled={savingCustomCalendar}>
            <span className="text-xs font-semibold text-[var(--color-text-muted)] mr-1">Add interval:</span>
            <select aria-label="Day for new interval" className="!w-auto !h-9 !min-h-0 !py-0 text-xs" value={newRowDay} onChange={(event) => setNewRowDay(event.target.value)}>
              {DAYS.map((day) => <option key={day} value={day}>{day}</option>)}
            </select>
            <button type="button" className="it-button !min-h-9 text-xs" onClick={addTeachingPeriod} disabled={calendarRows.filter((row) => row.day === newRowDay && !row.is_blocked).length >= MAX_CALENDAR_PERIODS}>
              <Plus size={14} aria-hidden="true" />Add teaching period
            </button>
            <button type="button" className="it-button !min-h-9 text-xs" onClick={addBlockedInterval}>
              <Plus size={14} aria-hidden="true" />Add blocked interval
            </button>
          </fieldset>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter calendar rows by day">
              {["ALL", ...DAYS.filter((day) => calendarRows.some((r) => r.day === day))].map((day) => (
                <button
                  key={day}
                  type="button"
                  aria-pressed={periodDayFilter === day}
                  onClick={() => setPeriodDayFilter(day)}
                  className={`it-button !min-h-8 !px-2.5 !py-0 text-xs ${periodDayFilter === day ? "it-button-primary" : ""}`}
                >
                  {day === "ALL" ? `All (${calendarRows.length})` : day}
                </button>
              ))}
            </div>
          </div>
          <div className="max-h-[460px] overflow-auto rounded-xl border border-[var(--color-border)]">
            <table className="min-w-[760px] w-full text-left text-sm">
              <thead className="sticky top-0 z-10 bg-[var(--color-surface)]"><tr className="border-b border-[var(--color-border)]">
                <th scope="col" className="p-2">Day</th><th scope="col" className="p-2">Interval</th><th scope="col" className="p-2">Label</th><th scope="col" className="p-2">Coordinates</th><th scope="col" className="p-2">Starts</th><th scope="col" className="p-2">Ends</th><th scope="col" className="p-2">Status</th><th scope="col" className="p-2">Draft actions</th>
              </tr></thead>
              <tbody>{[...calendarRows].filter((row) => periodDayFilter === "ALL" || row.day === periodDayFilter).sort((a, b) => DAYS.indexOf(a.day as (typeof DAYS)[number]) - DAYS.indexOf(b.day as (typeof DAYS)[number]) || a.start_time.localeCompare(b.start_time) || a.period - b.period).map((row) => {
                const original = persistedCalendarRows.find((saved) => saved.id === row.id);
                const dirty = Boolean(original && (row.start_time !== original.start_time || row.end_time !== original.end_time || row.slot_label !== original.slot_label || row.interval_type !== original.interval_type || row.block_reason !== original.block_reason));
                const inherited = academicYearId != null && row.academic_year_id !== academicYearId;
                const rowName = row.is_blocked ? row.slot_label || "Blocked interval" : row.slot_label || `P${row.period}`;
                const rowAccessibleName = row.is_blocked ? `${rowName} interval ${row.period}` : rowName;
                return <tr key={row.id} className="border-b border-[var(--color-border)] last:border-0">
                  <td className="p-2 font-medium">{row.day}</td>
                  <td className="p-2">{row.is_blocked ? <select aria-label={`${row.day} ${rowAccessibleName} type`} value={row.interval_type} onChange={(event) => updateCalendarRow(row.id, { interval_type: event.target.value })} disabled={savingCustomCalendar}>
                    {INTERVAL_TYPES.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                  </select> : "Teaching"}</td>
                  <td className="p-2"><input aria-label={`${row.day} ${rowAccessibleName} label`} value={row.slot_label || ""} onChange={(event) => updateCalendarRow(row.id, { slot_label: event.target.value || null })} maxLength={20} disabled={savingCustomCalendar} /></td>
                  <td className="p-2">{row.is_blocked ? "—" : <input aria-label={`${row.day} ${rowAccessibleName} coordinate span`} type="number" min={1} max={MAX_CALENDAR_PERIODS} value={row.coordinate_span ?? 1} onChange={(event) => updateCalendarRow(row.id, { coordinate_span: Math.max(1, Math.min(MAX_CALENDAR_PERIODS, Number(event.target.value) || 1)) })} required disabled={savingCustomCalendar} />}</td>
                  <td className="p-2"><input aria-label={`${row.day} ${rowAccessibleName} starts`} type="time" value={row.start_time.slice(0, 5)} onChange={(event) => updateCalendarRow(row.id, { start_time: event.target.value })} required disabled={savingCustomCalendar} /></td>
                  <td className="p-2"><input aria-label={`${row.day} ${rowAccessibleName} ends`} type="time" value={row.end_time.slice(0, 5)} onChange={(event) => updateCalendarRow(row.id, { end_time: event.target.value })} required disabled={savingCustomCalendar} /></td>
                  <td className="p-2">{dirty ? <span className="it-badge">Unsaved</span> : inherited ? <span className="it-note">Will copy</span> : <span className="it-note">Saved</span>}</td>
                  <td className="p-2"><button type="button" className="it-button it-button-danger" onClick={() => removeCalendarRow(row.id)} disabled={savingCustomCalendar} aria-label={`Remove ${row.day} ${rowAccessibleName} from draft`}><Trash2 size={15} aria-hidden="true" />Remove</button></td>
                </tr>;
              })}</tbody>
            </table>
          </div>
          {calendarRows.length === 0 && <p className="it-empty">No intervals in this draft yet. Add a teaching period or a blocked interval above.</p>}
          <div className="flex justify-end"><button type="button" className="it-button it-button-primary" onClick={() => void saveCustomCalendar()} disabled={!calendarNeedsSave || !calendarRows.length || !calendarRows.some((row) => row.period > 0 && !row.is_blocked) || savingCustomCalendar || loadingGrid || saving || sourceUnavailable || (gridNeedsInitialization && !initializeGridConfirmed) || (selectedShift != null && !selectedShift.is_active) || (creatingShift && (!shiftName.trim() || shiftCodes.includes(shiftCode.trim().toUpperCase())))}>
            <Save size={15} aria-hidden="true" />{savingCustomCalendar ? "Saving calendar…" : academicYearId != null && calendarRows.some((row) => row.academic_year_id !== academicYearId) ? "Save as this year’s calendar" : "Save per-period calendar"}
          </button></div>
          <p className="it-note">The editor submits the whole calendar as one update, so timing validation either saves every row or leaves the saved calendar unchanged.</p>
        </section></fieldset>}
        {omittedCoordinates.length > 0 && <div className="it-notice it-notice-warning flex-col gap-1.5" role="status">
          <p className="m-0 font-semibold">This change would omit saved calendar coordinates:</p>
          <ul className="m-0 list-disc pl-5 text-xs">{omittedCoordinates.slice(0, 8).map(({ day, period }) => <li key={`${day}|${period}`}>{day} {period < 0 ? `break ${Math.abs(period)}` : `P${period}`}</li>)}</ul>
          {omittedCoordinates.length > 8 && <p className="m-0 text-xs">{omittedCoordinates.length - 8} additional saved coordinates would be omitted.</p>}
          <p className="m-0 text-xs">The backend removes only teaching coordinates that have not been materialized as timetable slots. If a saved version uses one, the save is rejected without changing the calendar.</p>
          <label className="it-checkbox mt-1"><input type="checkbox" checked={confirmCoordinateRemoval} onChange={(event) => setConfirmCoordinateRemoval(event.target.checked)} />I understand that unused coordinates will be removed and referenced coordinates will block the save.</label>
        </div>}

        <div className="it-notice it-notice-warning" role="note">Existing day and period rows are updated in place and keep their IDs; new coordinates are added. A confirmed reduction removes only unmaterialized coordinates. Clock changes to materialized teaching slots are blocked to preserve saved timetable versions.</div>
        {selectedShift && !selectedShift.is_active && <p className="it-notice it-notice-warning" role="note">This shift is inactive. Reactivate it before saving a timetable calendar for it.</p>}
        {!customEditorEnabled && <div className="flex justify-end"><button type="submit" className="it-button it-button-primary" disabled={saving || savingMetadata || sourceUnavailable || loadingGrid || loadingShifts || !gridLoaded || Boolean(shiftLoadError || gridLoadError) || unsupportedGeometry.length > 0 || (omittedCoordinates.length > 0 && !confirmCoordinateRemoval) || (gridNeedsInitialization && !initializeGridConfirmed) || !workingDays.length || (!creatingShift && (!shiftCodes.includes(shiftCode) || selectedShift?.is_active === false))}><Save size={15} aria-hidden="true" />{saving ? "Saving calendar…" : gridNeedsInitialization ? "Create year and shift calendar" : "Save year and shift calendar"}</button></div>}
      </form>
    </section>
  );
}
