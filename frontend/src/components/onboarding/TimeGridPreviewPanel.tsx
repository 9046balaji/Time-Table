'use client';

import React, { useMemo } from 'react';
import Link from 'next/link';
import { ArrowRight, CalendarClock, Coffee, Loader2, RefreshCw } from 'lucide-react';
import type { InstitutionAcademicPeriod, InstitutionPeriodConfigSlot, InstitutionSummary } from '@/lib/institutionsApi';
import { UI_CARD, UI_INPUT, UI_PRIMARY_BTN, UI_SECONDARY_BTN, UI_SURFACE } from './onboardingPresets';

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
  onNextStep: () => void;
  onBackStep: () => void;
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
  onNextStep,
  onBackStep,
}: TimeGridPreviewPanelProps) {
  const shifts = useMemo(() => {
    const distinct = Array.from(new Set(slots.map((s) => s.shift_id || 'REGULAR')));
    return distinct;
  }, [slots]);

  const effectiveSelectedShift = selectedShiftCode === 'ALL' || !shifts.includes(selectedShiftCode)
    ? 'ALL'
    : selectedShiftCode;
  const loadingCalendar = loading || loadingAcademicPeriods;

  const filteredSlots = useMemo(() => {
    if (effectiveSelectedShift === 'ALL') return slots;
    return slots.filter((s) => (s.shift_id || 'REGULAR') === effectiveSelectedShift);
  }, [slots, effectiveSelectedShift]);

  const previewDays = useMemo(() => {
    if (!filteredSlots.length) return [];
    const dayOrder = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];
    return Array.from(new Set(filteredSlots.map((slot) => slot.day)))
      .sort((left, right) => dayOrder.indexOf(left) - dayOrder.indexOf(right));
  }, [filteredSlots]);
  const teachingSlots = filteredSlots.filter((slot) => !slot.is_blocked && slot.period > 0);
  const previewPeriodCount = teachingSlots.length
    ? Math.max(...teachingSlots.map((slot) => slot.period))
    : 0;
  const previewDurations = Array.from(new Set(teachingSlots.map((slot) => slot.duration_minutes)));

  const slotsByDay = useMemo(() => {
    const map = new Map<string, InstitutionPeriodConfigSlot[]>();
    for (const day of previewDays) {
      map.set(day, []);
    }
    for (const slot of filteredSlots) {
      const list = map.get(slot.day) || [];
      list.push(slot);
      map.set(slot.day, list);
    }
    map.forEach((arr) => arr.sort((a, b) => a.period - b.period));
    return Array.from(map.entries());
  }, [filteredSlots, previewDays]);

  const teachingCount = filteredSlots.filter((s) => !s.is_blocked).length;
  const breakCount = filteredSlots.filter((s) => s.is_blocked).length;

  return (
    <section className={`${UI_CARD} p-6 space-y-5`}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
            Dynamic Calendar &amp; Period Grid
          </h2>
          <p className="text-sm text-slate-600 dark:text-slate-400">
            Compiled schedule skeleton for <span className="font-semibold text-slate-900 dark:text-slate-100">{institution.name}</span> ({institution.timezone || 'UTC'} • Starts {institution.morning_start}).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={onRefresh} disabled={loading} className={UI_SECONDARY_BTN}>
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh Grid
          </button>
          <button
            type="button"
            onClick={() => void onSwitchSession()}
            className={UI_SECONDARY_BTN}
          >
            Activate Tenant Session
          </button>
          <Link href="/configure?tab=institution" className={UI_SECONDARY_BTN}>
            Edit Slots in Data Manager
          </Link>
        </div>
      </div>

      <p className="text-xs text-slate-500 dark:text-slate-400">
        Read-only calendar preview. Persist time changes in the Data Manager using its complete year and shift calendar editor.
      </p>

      <label className="block max-w-xl space-y-1.5 text-sm">
        <span className="font-medium text-slate-700 dark:text-slate-300">Academic period calendar</span>
        <select
          value={selectedAcademicYearId ?? ''}
          disabled={loadingAcademicPeriods || loading}
          onChange={(event) => onAcademicYearChange(event.target.value ? Number(event.target.value) : null)}
          className={UI_INPUT}
        >
          <option value="">Institution-wide default calendar</option>
          {academicPeriods.map((period) => (
            <option key={period.id} value={period.id}>
              {period.label || `${period.year} · Semester ${period.semester}`}{period.is_current ? ' · Current' : ''}
            </option>
          ))}
        </select>
        <span className="block text-xs text-slate-500 dark:text-slate-400">
          Showing this period’s shift calendars and breaks, with institution defaults where no period-specific grid exists.
        </span>
      </label>

      {(academicPeriodsError || error) && (
        <div role="alert" className="rounded-lg border border-rose-300 dark:border-rose-800/60 bg-rose-50 dark:bg-rose-950/30 px-4 py-3 text-sm text-rose-800 dark:text-rose-200">
          <p>{academicPeriodsError || error}</p>
          <button
            type="button"
            onClick={academicPeriodsError ? onRefreshAcademicPeriods : onRefresh}
            disabled={loadingAcademicPeriods || loading}
            className={`${UI_SECONDARY_BTN} mt-2`}
          >
            Retry calendar load
          </button>
        </div>
      )}

      {/* Summary metrics */}
      <div className="grid sm:grid-cols-4 gap-3 text-sm">
        <div className={`${UI_SURFACE} p-3`}>
          <div className="text-xs text-slate-500 dark:text-slate-400">Working Days ({previewDays.length})</div>
          <div className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5 tabular-nums">{error || academicPeriodsError ? 'Unavailable' : loadingCalendar ? 'Loading…' : previewDays.length ? previewDays.join(', ') : 'No day data'}</div>
        </div>
        <div className={`${UI_SURFACE} p-3`}>
          <div className="text-xs text-slate-500 dark:text-slate-400">Period Cadence</div>
          <div className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5 tabular-nums">
            {error || academicPeriodsError ? 'Unavailable' : loadingCalendar ? 'Loading…' : previewPeriodCount > 0 ? `${previewPeriodCount} periods × ${previewDurations.length ? `${previewDurations.join(', ')} min` : 'duration unavailable'}` : 'No period data loaded'}
          </div>
        </div>
        <div className={`${UI_SURFACE} p-3`}>
          <div className="text-xs text-slate-500 dark:text-slate-400">Compiled Teaching / Breaks</div>
          <div className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5 tabular-nums">
            {error || academicPeriodsError ? 'Unavailable' : loadingCalendar ? 'Loading…' : slots.length > 0 ? `${teachingCount} teaching • ${breakCount} break` : 'No period data loaded'}
          </div>
        </div>
        <div className={`${UI_SURFACE} p-3`}>
          <div className="text-xs text-slate-500 dark:text-slate-400">Academic Calendar</div>
          <div className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5 tabular-nums">
            {loadingAcademicPeriods ? 'Loading academic periods…'
              : academicPeriods.find((period) => period.id === selectedAcademicYearId)?.label
              || (academicPeriods.find((period) => period.id === selectedAcademicYearId)
                ? `${academicPeriods.find((period) => period.id === selectedAcademicYearId)?.year} · Semester ${academicPeriods.find((period) => period.id === selectedAcademicYearId)?.semester}`
                : selectedAcademicYearId === null ? `Institution-wide default · Month ${institution.academic_year_start_month || 7}` : 'Selected period')} • Shifts: {loadingCalendar ? 'Loading shifts…' : shifts.length ? shifts.join(', ') : 'No shift data'}
          </div>
        </div>
      </div>

      {/* Shift Filter Pills */}
      {shifts.length > 1 && !loadingCalendar && !error && !academicPeriodsError && (
        <div role="group" aria-label="Shift filter" className="flex items-center gap-2">
          <span className="text-xs font-medium text-slate-500 dark:text-slate-400">Shift Filter:</span>
          {['ALL', ...shifts].map((shift) => (
            <button
              key={shift}
              type="button"
              aria-pressed={effectiveSelectedShift === shift}
              onClick={() => onShiftChange(shift)}
              className={`px-2.5 py-1 rounded-md text-xs font-semibold border transition-colors cursor-pointer ${
                effectiveSelectedShift === shift
                  ? 'border-[#533afd] bg-[#533afd] text-white'
                  : 'border-[#d0d7e2] dark:border-[#2a2e35] text-slate-700 dark:text-slate-300'
              }`}
            >
              {shift}
            </button>
          ))}
        </div>
      )}

      {/* Compiled Weekly Period Matrix */}
      {academicPeriodsError || error ? null : loadingCalendar ? (
        <div role="status" aria-live="polite" aria-atomic="true" aria-busy="true" className="py-6 flex items-center gap-2 text-sm text-slate-500">
          <Loader2 className="w-4 h-4 animate-spin" /> Loading compiled period timeline…
        </div>
      ) : slots.length > 0 ? (
        <div className="space-y-2.5">
          {slotsByDay.map(([day, daySlots]) => (
            <div key={day} className={`${UI_SURFACE} p-3`}>
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-800 dark:text-slate-200">{day}</span>
                <span className="text-[11px] text-slate-500 dark:text-slate-400 tabular-nums">
                  {daySlots.filter((s) => !s.is_blocked).length} teaching • {daySlots.filter((s) => s.is_blocked).length} breaks
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {daySlots.map((slot) => (
                  <div
                    key={`${slot.shift_id}-${slot.day}-${slot.period}-${slot.id}`}
                    className={`px-2 py-1 rounded-md border text-[11px] tabular-nums ${
                      slot.is_blocked
                        ? 'border-amber-300 dark:border-amber-700/60 bg-amber-50 dark:bg-amber-950/30 text-amber-800 dark:text-amber-200'
                        : 'border-[#d0d7e2] dark:border-[#2a2e35] bg-white dark:bg-[#0f1011] text-slate-800 dark:text-slate-200'
                    }`}
                    title={`${slot.shift_id} • ${slot.interval_type}`}
                  >
                    <span className="font-semibold inline-flex items-center gap-1">
                      {slot.is_blocked && <Coffee className="w-3 h-3" />}
                      {slot.slot_label || `P${slot.period}`}
                    </span>
                    <span className="text-slate-500 dark:text-slate-400 ml-1">
                      {slot.start_time.slice(0, 5)}–{slot.end_time.slice(0, 5)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className={`${UI_SURFACE} p-4 text-xs text-slate-600 dark:text-slate-400 flex items-center gap-2`}>
          <CalendarClock className="w-4 h-4 text-[#533afd]" />
          The server returned no period slots for this scope. Refresh or choose another academic period; no calendar defaults are inferred here.
        </div>
      )}

      <div className="flex items-center justify-between pt-2">
        <button type="button" onClick={onBackStep} className={UI_SECONDARY_BTN}>
          Back to Directory
        </button>
        <button type="button" onClick={onNextStep} className={UI_PRIMARY_BTN}>
          Next: Bootstrap Campus &amp; Curriculum
          <ArrowRight className="w-4 h-4" />
        </button>
      </div>
    </section>
  );
}
