'use client';

import React, { useMemo } from 'react';
import Link from 'next/link';
import { motion } from 'motion/react';
import { Bar, BarChart, XAxis, YAxis, Tooltip as RechartsTooltip } from 'recharts';
import {
  ArrowLeft,
  ArrowRight,
  CalendarClock,
  ChevronDown,
  Clock,
  Coffee,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import type {
  InstitutionAcademicPeriod,
  InstitutionPeriodConfigSlot,
  InstitutionSummary,
} from '@/lib/institutionsApi';
import { useOnboardingUiStore } from '@/lib/onboardingUiStore';
import {
  UI_CARD,
  UI_GHOST_BTN,
  UI_INPUT,
  UI_PRIMARY_BTN,
  UI_SECONDARY_BTN,
  UI_TAB_BAR,
} from './onboardingPresets';

interface TimeGridPreviewPanelProps {
  institution: InstitutionSummary;
  academicPeriods: InstitutionAcademicPeriod[];
  selectedAcademicYearId: number | null;
  loadingAcademicPeriods: boolean;
  academicPeriodsError: string | null;
  slots: InstitutionPeriodConfigSlot[];
  selectedShiftCode: string;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onRefreshAcademicPeriods: () => void;
  onAcademicYearChange: (academicYearId: number | null) => void;
  onShiftChange: (shiftCode: string) => void;
  onSwitchSession: () => Promise<void>;
  workspaceActive?: boolean;
  onNextStep: () => void;
  onBackStep: () => void;
}

const DAY_ORDER = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];

function toMinutes(hhmm: string): number {
  const parts = hhmm.split(':');
  return (Number(parts[0]) || 0) * 60 + (Number(parts[1]) || 0);
}

function daySignature(daySlots: InstitutionPeriodConfigSlot[]): string {
  return daySlots
    .map(
      (s) =>
        `${s.shift_id}|${s.period}|${s.start_time.slice(0, 5)}|${s.end_time.slice(0, 5)}|${s.is_blocked ? 'B' : 'T'}|${s.slot_label || ''}|${s.interval_type}`,
    )
    .join(';');
}

function formatDayGroup(days: string[]): string {
  if (days.length <= 1) return days[0] ?? '';
  const indices = days.map((d) => DAY_ORDER.indexOf(d));
  const contiguous = indices.every((v, i) => i === 0 || v === indices[i - 1] + 1);
  if (contiguous && days.length >= 3) {
    return `${days[0]} – ${days[days.length - 1]}`;
  }
  return days.join(', ');
}

export function TimeGridPreviewPanel({
  institution,
  academicPeriods,
  selectedAcademicYearId,
  loadingAcademicPeriods,
  academicPeriodsError,
  slots,
  selectedShiftCode,
  loading,
  error,
  onRefresh,
  onRefreshAcademicPeriods,
  onAcademicYearChange,
  onShiftChange,
  onSwitchSession,
  workspaceActive,
  onNextStep,
  onBackStep,
}: TimeGridPreviewPanelProps) {
  const expandAllDays = useOnboardingUiStore((s) => s.expandAllDays);
  const toggleExpandAllDays = useOnboardingUiStore((s) => s.toggleExpandAllDays);

  const shifts = useMemo(
    () => Array.from(new Set(slots.map((s) => s.shift_id.trim().toUpperCase()))),
    [slots],
  );

  const effectiveSelectedShift =
    selectedShiftCode === 'ALL' || !shifts.includes(selectedShiftCode) ? 'ALL' : selectedShiftCode;
  const loadingCalendar = loading || loadingAcademicPeriods;

  const filteredSlots = useMemo(() => {
    if (effectiveSelectedShift === 'ALL') return slots;
    return slots.filter((s) => s.shift_id.trim().toUpperCase() === effectiveSelectedShift);
  }, [slots, effectiveSelectedShift]);

  const previewDays = useMemo(() => {
    if (!filteredSlots.length) return [];
    return Array.from(new Set(filteredSlots.map((slot) => slot.day))).sort(
      (left, right) => DAY_ORDER.indexOf(left) - DAY_ORDER.indexOf(right),
    );
  }, [filteredSlots]);

  const teachingSlots = filteredSlots.filter((slot) => !slot.is_blocked && slot.period > 0);
  const previewPeriodCount = teachingSlots.length
    ? Math.max(...teachingSlots.map((slot) => slot.period))
    : 0;
  const previewDurations = Array.from(new Set(teachingSlots.map((slot) => slot.duration_minutes)));

  const slotsByDay = useMemo(() => {
    const map = new Map<string, InstitutionPeriodConfigSlot[]>();
    for (const day of previewDays) map.set(day, []);
    for (const slot of filteredSlots) {
      const list = map.get(slot.day) || [];
      list.push(slot);
      map.set(slot.day, list);
    }
    map.forEach((arr) =>
      arr.sort((a, b) => a.start_time.localeCompare(b.start_time) || a.period - b.period),
    );
    return Array.from(map.entries());
  }, [filteredSlots, previewDays]);

  const dailyBalanceChart = useMemo(() => {
    return slotsByDay.map(([day, daySlots]) => {
      let teaching = 0;
      let breaks = 0;
      for (const s of daySlots) {
        const dur = Math.max(0, toMinutes(s.end_time) - toMinutes(s.start_time)) || s.duration_minutes || 0;
        if (s.is_blocked) breaks += dur;
        else teaching += dur;
      }
      return { day, Teaching: teaching, Breaks: breaks };
    });
  }, [slotsByDay]);

  const groupedSchedules = useMemo(() => {
    if (expandAllDays) {
      return slotsByDay.map(([day, daySlots]) => ({
        key: day,
        days: [day],
        slots: daySlots,
      }));
    }
    const groups: Array<{ key: string; days: string[]; slots: InstitutionPeriodConfigSlot[] }> = [];
    const bySig = new Map<string, number>();
    for (const [day, daySlots] of slotsByDay) {
      const sig = daySignature(daySlots);
      const existingIdx = bySig.get(sig);
      if (existingIdx !== undefined) {
        groups[existingIdx].days.push(day);
      } else {
        bySig.set(sig, groups.length);
        groups.push({ key: day, days: [day], slots: daySlots });
      }
    }
    return groups;
  }, [slotsByDay, expandAllDays]);

  const teachingCount = filteredSlots.filter((s) => !s.is_blocked).length;
  const breakCount = filteredSlots.filter((s) => s.is_blocked).length;
  const selectedPeriod = academicPeriods.find((period) => period.id === selectedAcademicYearId);
  const canCollapse = groupedSchedules.length < slotsByDay.length || (expandAllDays && slotsByDay.length > 1);

  return (
    <section className={`${UI_CARD} overflow-hidden`}>
      {/* Header with rich violet icon tile */}
      <div className="flex flex-wrap items-start justify-between gap-4 px-6 py-5 border-b border-slate-200/80 dark:border-[#23262d]">
        <div className="flex items-start gap-3.5 flex-1 min-w-[260px]">
          <div className="w-9 h-9 rounded-lg bg-violet-100 dark:bg-violet-500/20 text-violet-700 dark:text-violet-300 flex items-center justify-center shrink-0 mt-0.5">
            <CalendarClock className="w-4 h-4" aria-hidden="true" />
          </div>
          <div className="space-y-0.5 min-w-0">
            <h2 className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-100">
              Calendar and shifts
            </h2>
            <p className="text-[13px] text-slate-600 dark:text-slate-400">
              Review teaching days, bell timings and breaks for{' '}
              <span className="font-medium text-slate-900 dark:text-slate-100">{institution.name}</span>
              <span className="text-slate-400 dark:text-slate-600 mx-1.5" aria-hidden="true">·</span>
              <span>{institution.timezone || 'Timezone unset'}</span>
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <button type="button" onClick={onRefresh} disabled={loading} className={UI_SECONDARY_BTN}>
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh Calendar
          </button>
          {!workspaceActive && (
            <button type="button" onClick={() => void onSwitchSession()} className={UI_SECONDARY_BTN}>
              Activate Workspace
            </button>
          )}
          {workspaceActive && (
            <Link href="/configure?tab=institution" className={UI_PRIMARY_BTN}>
              Open Calendar Builder
            </Link>
          )}
        </div>
      </div>

      {/* Unified toolbar: academic period selector + shift filter */}
      <div className="px-6 py-4 flex flex-wrap items-end justify-between gap-4 bg-gradient-to-r from-violet-50/50 via-slate-50/60 to-sky-50/40 dark:from-violet-950/20 dark:via-[#121419] dark:to-sky-950/15 border-b border-slate-200/80 dark:border-[#23262d]">
        <label className="block w-full max-w-sm space-y-1.5 text-xs">
          <span className="font-medium text-slate-700 dark:text-slate-300">Academic period calendar</span>
          <select
            value={academicPeriodsError ? 'unresolved' : selectedAcademicYearId ?? ''}
            disabled={loadingAcademicPeriods}
            onChange={(event) =>
              onAcademicYearChange(event.target.value ? Number(event.target.value) : null)
            }
            className={UI_INPUT}
          >
            {academicPeriodsError && <option disabled value="unresolved">Choose a period</option>}
            <option value="">Institution-wide default calendar</option>
            {academicPeriods.map((period) => (
              <option key={period.id} value={period.id}>
                {period.label || `${period.year} · Semester ${period.semester}`}
                {period.is_current ? ' · Current' : ''}
              </option>
            ))}
          </select>
        </label>

        {shifts.length > 1 && !loadingCalendar && !error && !academicPeriodsError && (
          <div className="space-y-1.5">
            <span className="block text-xs font-medium text-slate-700 dark:text-slate-300">
              Shift Filter
            </span>
            <div role="group" aria-label="Shift filter" className={UI_TAB_BAR}>
              {['ALL', ...shifts].map((shift) => {
                const pressed = effectiveSelectedShift === shift;
                return (
                  <button
                    key={shift}
                    type="button"
                    aria-pressed={pressed}
                    onClick={() => onShiftChange(shift)}
                    className={`relative px-3 h-7 rounded-md text-xs font-medium transition-colors cursor-pointer whitespace-nowrap ${
                      pressed
                        ? 'text-slate-900 dark:text-white'
                        : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                    }`}
                  >
                    {pressed && (
                      <motion.span
                        layoutId="shift-filter-pill"
                        transition={{ type: 'spring', stiffness: 450, damping: 34 }}
                        className="absolute inset-0 rounded-md bg-white dark:bg-[#232732] shadow-sm"
                        aria-hidden="true"
                      />
                    )}
                    <span className="relative z-10">{shift}</span>
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Inline error */}
      {(academicPeriodsError || error) && (
        <div className="px-6 pt-5">
          <div
            role="alert"
            className="rounded-lg border border-rose-200 dark:border-rose-900/70 bg-rose-50 dark:bg-rose-950/30 px-4 py-3 text-[13px] text-rose-800 dark:text-rose-200 flex flex-wrap items-center justify-between gap-3"
          >
            <p>{academicPeriodsError || error}</p>
            <button
              type="button"
              onClick={academicPeriodsError ? onRefreshAcademicPeriods : onRefresh}
              disabled={loadingAcademicPeriods || loading}
              className={UI_SECONDARY_BTN}
            >
              Retry calendar load
            </button>
          </div>
        </div>
      )}

      {/* Rich hairline-divided KPI strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 divide-y lg:divide-y-0 lg:divide-x divide-slate-200/80 dark:divide-[#23262d] border-b border-slate-200/80 dark:border-[#23262d]">
        <div className="px-6 py-4">
          <div className="text-xs text-slate-600 dark:text-slate-400">Working Days ({previewDays.length})</div>
          <div className="text-[13px] font-semibold text-violet-700 dark:text-violet-300 mt-1 tabular-nums">
            {error || academicPeriodsError
              ? 'Unavailable'
              : loadingCalendar
                ? 'Loading…'
                : previewDays.length
                  ? formatDayGroup(previewDays)
                  : 'No day data'}
          </div>
        </div>
        <div className="px-6 py-4">
          <div className="text-xs text-slate-600 dark:text-slate-400">Period Cadence</div>
          <div className="text-[13px] font-semibold text-sky-700 dark:text-sky-300 mt-1 tabular-nums">
            {error || academicPeriodsError
              ? 'Unavailable'
              : loadingCalendar
                ? 'Loading…'
                : previewPeriodCount > 0
                  ? `${previewPeriodCount} periods × ${previewDurations.length ? `${previewDurations.join(', ')} min` : 'duration unset'}`
                  : 'No period data loaded'}
          </div>
        </div>
        <div className="px-6 py-4">
          <div className="text-xs text-slate-600 dark:text-slate-400">Compiled Teaching / Breaks</div>
          <div className="text-[13px] font-semibold text-emerald-700 dark:text-emerald-300 mt-1 tabular-nums">
            {error || academicPeriodsError
              ? 'Unavailable'
              : loadingCalendar
                ? 'Loading…'
                : slots.length > 0
                  ? `${teachingCount} teaching • ${breakCount} break`
                  : 'No period data loaded'}
          </div>
        </div>
        <div className="px-6 py-4">
          <div className="text-xs text-slate-600 dark:text-slate-400">Academic Calendar</div>
          <div className="text-[13px] font-semibold text-slate-900 dark:text-slate-100 mt-1 truncate">
            {loadingAcademicPeriods
              ? 'Loading…'
              : selectedPeriod?.label ||
                (selectedPeriod
                  ? `${selectedPeriod.year} · Sem ${selectedPeriod.semester}`
                  : selectedAcademicYearId === null
                    ? `Institution default${institution.academic_year_start_month ? ` · Mo ${institution.academic_year_start_month}` : ''}`
                    : 'Selected period')}
            {!loadingCalendar && shifts.length > 0 && (
              <span className="font-normal text-slate-600 dark:text-slate-400"> · {shifts.join(', ')}</span>
            )}
          </div>
        </div>
      </div>

      {/* Main visual timeline area */}
      <div className="px-6 py-5 space-y-5">
        {academicPeriodsError || error ? null : loadingCalendar ? (
          <div
            role="status"
            aria-live="polite"
            aria-atomic="true"
            aria-busy="true"
            className="py-10 flex items-center justify-center gap-2.5 text-[13px] text-slate-600 dark:text-slate-400"
          >
            <Loader2 className="w-4 h-4 animate-spin text-violet-600 dark:text-violet-400" aria-hidden="true" />
            Loading compiled period timeline…
          </div>
        ) : slots.length > 0 ? (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 dark:text-slate-400">
              <div className="flex flex-wrap items-center gap-4">
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-sm bg-indigo-500/80" aria-hidden="true" />
                  Teaching period
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-sm bg-amber-500/85" aria-hidden="true" />
                  Break / meal interval
                </span>
              </div>
              {canCollapse && slotsByDay.length > 1 && (
                <button type="button" onClick={toggleExpandAllDays} className={UI_GHOST_BTN}>
                  <ChevronDown
                    className={`w-3.5 h-3.5 transition-transform ${expandAllDays ? 'rotate-180' : ''}`}
                    aria-hidden="true"
                  />
                  {expandAllDays ? 'Group identical days' : `Show all ${slotsByDay.length} days individually`}
                </button>
              )}
            </div>

            <div className="divide-y divide-slate-200/80 dark:divide-[#23262d] rounded-xl border border-slate-200/80 dark:border-[#23262d] overflow-hidden">
              {groupedSchedules.map((group) => {
                const daySlots = group.slots;
                const validRanges = daySlots
                  .map((s) => ({
                    slot: s,
                    start: toMinutes(s.start_time),
                    end: toMinutes(s.end_time),
                  }))
                  .filter((r) => r.end > r.start);
                const dayStart = validRanges.length ? Math.min(...validRanges.map((r) => r.start)) : 0;
                const dayEnd = validRanges.length ? Math.max(...validRanges.map((r) => r.end)) : 60;
                const daySpan = Math.max(1, dayEnd - dayStart);
                const groupTeaching = daySlots.filter((s) => !s.is_blocked).length;
                const groupBreaks = daySlots.filter((s) => s.is_blocked).length;
                return (
                  <motion.div
                    layout
                    key={group.key}
                    initial={{ opacity: 0, y: 4 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
                    className="p-4 sm:p-5 space-y-3.5 bg-white dark:bg-[#0e1014]"
                  >
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <span className="text-[13px] font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                          {formatDayGroup(group.days)}
                        </span>
                        {group.days.length > 1 && (
                          <span className="rounded-full bg-violet-100 dark:bg-violet-500/20 px-2.5 py-0.5 text-[11px] font-medium text-violet-800 dark:text-violet-200">
                            {group.days.length} identical days
                          </span>
                        )}
                      </div>
                      <span className="text-xs text-slate-600 dark:text-slate-400 tabular-nums">
                        {groupTeaching} teaching · {groupBreaks} break{groupBreaks === 1 ? '' : 's'}
                        {validRanges.length > 0 && (
                          <> · {daySlots[0]?.start_time.slice(0, 5)}–{daySlots[daySlots.length - 1]?.end_time.slice(0, 5)}</>
                        )}
                      </span>
                    </div>

                    {validRanges.length > 0 && (
                      <div
                        className="relative h-9 w-full rounded-lg bg-slate-100 dark:bg-[#151820] overflow-hidden"
                        aria-hidden="true"
                      >
                        {validRanges.map(({ slot, start, end }) => {
                          const widthPct = ((end - start) / daySpan) * 100;
                          const showLabel = widthPct >= 7;
                          const showShortBreak = slot.is_blocked && widthPct >= 4 && widthPct < 7;
                          return (
                            <div
                              key={`bar-${slot.shift_id}-${slot.day}-${slot.period}-${slot.id}`}
                              style={{
                                left: `${((start - dayStart) / daySpan) * 100}%`,
                                width: `calc(${Math.max(1.5, widthPct)}% - 2px)`,
                              }}
                              title={`${slot.slot_label || `P${slot.period}`}: ${slot.start_time.slice(0, 5)}–${slot.end_time.slice(0, 5)}`}
                              className={`absolute top-1 bottom-1 ml-[1px] rounded-[5px] text-[11px] font-semibold flex items-center justify-center whitespace-nowrap select-none ${
                                slot.is_blocked
                                  ? 'bg-gradient-to-b from-amber-300 to-amber-200 dark:from-amber-700/80 dark:to-amber-800/80 text-amber-950 dark:text-amber-50 border border-amber-400/80 dark:border-amber-600/70'
                                  : 'bg-gradient-to-b from-indigo-500/20 to-violet-500/15 dark:from-indigo-500/40 dark:to-violet-500/35 text-indigo-900 dark:text-indigo-100 border border-indigo-400/40 dark:border-indigo-400/40'
                              }`}
                            >
                              {slot.is_blocked ? (showLabel ? 'Break' : showShortBreak ? '·' : '') : showLabel ? `P${slot.period}` : ''}
                            </div>
                          );
                        })}
                      </div>
                    )}

                    <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-5 gap-2">
                      {daySlots.map((slot) => (
                        <div
                          key={`${slot.shift_id}-${slot.day}-${slot.period}-${slot.id}`}
                          className={`rounded-lg px-2.5 py-2 text-xs tabular-nums border ${
                            slot.is_blocked
                              ? 'border-amber-300/80 dark:border-amber-700/60 bg-amber-50/80 dark:bg-amber-950/25 text-amber-900 dark:text-amber-200'
                              : 'border-sky-200/80 dark:border-sky-900/50 bg-sky-50/45 dark:bg-sky-950/15 text-slate-900 dark:text-slate-100'
                          }`}
                          title={`${slot.shift_id} • ${slot.interval_type}`}
                        >
                          <div className="font-semibold inline-flex items-center gap-1 leading-tight">
                            {slot.is_blocked && <Coffee className="w-3 h-3 shrink-0 text-amber-700 dark:text-amber-400" aria-hidden="true" />}
                            <span className="truncate">{slot.slot_label || `P${slot.period}`}</span>
                          </div>
                          <div className="text-[11px] text-slate-600 dark:text-slate-400 mt-0.5">
                            {slot.start_time.slice(0, 5)}–{slot.end_time.slice(0, 5)}
                          </div>
                        </div>
                      ))}
                    </div>
                  </motion.div>
                );
              })}
            </div>

            {/* Real Recharts Daily Teaching vs Break Minutes Chart */}
            {dailyBalanceChart.length > 0 && (
              <div className="rounded-xl border border-slate-200/80 dark:border-[#23262d] bg-slate-50/50 dark:bg-[#121419] px-5 py-4 flex flex-wrap items-center justify-between gap-4">
                <div className="space-y-0.5 min-w-[200px]">
                  <div className="text-xs font-semibold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                    <Clock className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" aria-hidden="true" />
                    Daily minutes breakdown
                  </div>
                  <p className="text-[11px] text-slate-600 dark:text-slate-400 tabular-nums">
                    {dailyBalanceChart[0]?.Teaching ?? 0}m teaching · {dailyBalanceChart[0]?.Breaks ?? 0}m breaks on {dailyBalanceChart[0]?.day}
                  </p>
                </div>
                <div
                  className="overflow-x-auto"
                  aria-hidden="true"
                  ref={(el) => {
                    if (el) {
                      el.setAttribute('inert', '');
                      el.querySelectorAll('[tabindex]').forEach((n) => n.setAttribute('tabindex', '-1'));
                    }
                  }}
                >
                  <BarChart
                    width={Math.max(240, Math.min(480, dailyBalanceChart.length * 64))}
                    height={92}
                    data={dailyBalanceChart}
                    accessibilityLayer={false}
                    margin={{ top: 4, right: 8, left: 0, bottom: 0 }}
                  >
                    <XAxis dataKey="day" tick={{ fontSize: 10, fill: '#64748b' }} axisLine={false} tickLine={false} />
                    <YAxis hide />
                    <RechartsTooltip
                      cursor={{ fill: 'rgba(99, 102, 241, 0.08)' }}
                      contentStyle={{ fontSize: 11, borderRadius: 8, border: '1px solid #cbd5e1' }}
                    />
                    <Bar dataKey="Teaching" stackId="day" fill="#533afd" radius={[0, 0, 3, 3]} isAnimationActive={false} />
                    <Bar dataKey="Breaks" stackId="day" fill="#f59e0b" radius={[3, 3, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </div>
              </div>
            )}
          </>
        ) : (
          <div className="py-10 text-center space-y-2 rounded-xl border border-dashed border-violet-300/70 dark:border-violet-800/50 bg-violet-50/30 dark:bg-violet-950/15">
            <div className="mx-auto w-9 h-9 rounded-full bg-violet-100 dark:bg-violet-500/20 flex items-center justify-center text-violet-600 dark:text-violet-300">
              <CalendarClock className="w-4 h-4" aria-hidden="true" />
            </div>
            <p className="text-[13px] font-medium text-slate-800 dark:text-slate-200">No period slots found</p>
            <p className="text-xs text-slate-600 dark:text-slate-400 max-w-md mx-auto">
              The server returned no period slots for this scope. Refresh or choose another academic period; no calendar defaults are inferred here.
            </p>
          </div>
        )}
      </div>

      {/* Footer navigation */}
      <div className="px-6 py-4 bg-slate-50/60 dark:bg-[#121419] border-t border-slate-200/80 dark:border-[#23262d] flex flex-wrap items-center justify-between gap-3">
        <button type="button" onClick={onBackStep} className={UI_SECONDARY_BTN}>
          <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
          Back to Academic structure
        </button>
        {!loadingCalendar && !teachingCount && (
          <p className="text-xs text-amber-800 dark:text-amber-200">
            Timetable generation stays locked until teaching periods are configured.
          </p>
        )}
        <button type="button" onClick={onNextStep} className={UI_PRIMARY_BTN}>
          Next: Rooms and faculty
          <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
        </button>
      </div>
    </section>
  );
}
