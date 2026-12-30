'use client';

import React, { useMemo, useState } from 'react';
import { CalendarDays, ChevronDown, ShieldCheck } from 'lucide-react';
import { ConfiguredTimeSlot, InstitutionalSlotLockMaster, PeriodConfigSlot } from '@/lib/types';

const CANONICAL_DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];
const MIDDLE_EAST_ORDER = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
const lockNames: Record<string, string> = {
  SELF_LEARNING: 'Self-learning',
  SL_EL: 'Self-learning',
  MINORS_HONORS: 'Minors / Honors',
  COUNSELLING: 'Counselling',
  LIBRARY: 'Library',
};

type CalendarLikeSlot = {
  id?: number;
  day: string;
  period?: number | null;
  slot_label?: string | null;
  start_time: string;
  end_time: string;
  is_blocked: boolean;
  shift_id?: string;
  interval_type?: string;
};

export function InstitutionCalendarPreview({
  slots,
  locks,
  periodConfigs = [],
  defaultOpen = false,
}: {
  slots: ConfiguredTimeSlot[];
  locks: InstitutionalSlotLockMaster[];
  periodConfigs?: PeriodConfigSlot[];
  defaultOpen?: boolean;
}) {
  const [year, setYear] = useState('');
  const [selectedShift, setSelectedShift] = useState<string>('ALL');

  const availableShifts = useMemo(() => {
    const set = new Set<string>();
    periodConfigs.forEach((p) => {
      const code = String(p.shift_id || '').trim().toUpperCase();
      if (code) set.add(code);
    });
    return Array.from(set);
  }, [periodConfigs]);

  const activeSlots: CalendarLikeSlot[] = useMemo(() => {
    if (periodConfigs.length > 0) {
      const targetShift = selectedShift === 'ALL' ? (availableShifts[0] || '') : selectedShift;
      if (!targetShift) return [];
      return periodConfigs
        .filter((p) => String(p.shift_id || '').trim().toUpperCase() === targetShift)
        .map((p) => ({
          ...p,
          period: p.period > 0 ? p.period : null,
        }));
    }
    return slots;
  }, [periodConfigs, slots, selectedShift, availableShifts]);

  const activeDays = useMemo(() => {
    const present = new Set<string>();
    activeSlots.forEach((s) => s.day && present.add(s.day.toUpperCase()));
    if (present.size === 0) {
      locks.forEach((l) => l.is_active && l.day && present.add(l.day.toUpperCase()));
    }
    if (present.size === 0) return ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
    const useSunFirst = present.has('SUN') && !present.has('SAT');
    const order = useSunFirst ? MIDDLE_EAST_ORDER : CANONICAL_DAYS;
    return order.filter((d) => present.has(d));
  }, [activeSlots, locks]);

  const [day, setDay] = useState<string>('MON');
  const effectiveDay = activeDays.includes(day) ? day : (activeDays[0] || 'MON');

  const activePeriods = useMemo(() => {
    const maxP = activeSlots.reduce((acc, s) => {
      const p = typeof s.period === 'number' ? s.period : 0;
      return p > acc ? p : acc;
    }, 0);
    const count = maxP > 0 ? maxP : 8;
    return Array.from({ length: count }, (_, idx) => idx + 1);
  }, [activeSlots]);

  const blockedAfterPeriod = useMemo(() => {
    const map = new Map<number, { label: string; range: string }>();
    const blockedRows = activeSlots
      .filter((s) => s.is_blocked || !s.period || s.period <= 0)
      .sort((a, b) => a.start_time.localeCompare(b.start_time));

    for (const blk of blockedRows) {
      const sameDayTeaching = activeSlots
        .filter((s) => s.day === blk.day && typeof s.period === 'number' && s.period > 0 && !s.is_blocked)
        .sort((a, b) => (a.period ?? 0) - (b.period ?? 0));
      const prevTeaching = [...sameDayTeaching]
        .reverse()
        .find((t) => t.end_time <= blk.start_time);
      const afterP = prevTeaching?.period ?? 0;
      if (afterP > 0 && !map.has(afterP)) {
        map.set(afterP, {
          label: blk.slot_label || blk.interval_type?.replaceAll('_', ' ') || 'Break',
          range: `${blk.start_time.slice(0, 5)}–${blk.end_time.slice(0, 5)}`,
        });
      }
    }
    return map;
  }, [activeSlots]);

  const protections = (weekday: string, period: number) =>
    locks.filter(
      (lock) =>
        lock.day === weekday &&
        lock.period === period &&
        lock.is_active &&
        (!year || lock.target_year_level == null || String(lock.target_year_level) === year),
    );

  const time = (weekday: string, period: number) => {
    const slot = activeSlots.find((item) => item.day === weekday && item.period === period);
    return slot
      ? `${slot.start_time.slice(0, 5)}–${slot.end_time.slice(0, 5)}${slot.is_blocked ? ' · Blocked' : ''}`
      : 'Not configured';
  };

  const labels = (weekday: string, period: number) =>
    protections(weekday, period).map((lock) => (
      <div key={lock.id} className="it-calendar-lock">
        {lockNames[lock.lock_type] || lock.lock_type.replaceAll('_', ' ')}
        <br />
        <span>{lock.target_year_level ? `Year ${lock.target_year_level}` : 'All years'}</span>
      </div>
    ));

  const teachingCount = activeSlots.filter((slot) => !slot.is_blocked && slot.period).length;
  const isScopedCalendar = periodConfigs.length > 0;

  return (
    <details className="it-panel it-calendar" open={defaultOpen || undefined}>
      <summary>
        <CalendarDays size={18} aria-hidden="true" />
        <span>{isScopedCalendar ? 'Saved shift calendar preview' : 'Institution-wide calendar preview'}</span>
        <span className="it-badge">{teachingCount} teaching periods</span>
        <span className="it-badge">
          {activeDays.length}d × {activePeriods.length}p
        </span>
        <ChevronDown className="it-chevron" aria-hidden="true" />
      </summary>
      <div className="it-calendar-body">
        {!isScopedCalendar && (
          <p className="it-notice it-notice-warning" role="note">
            This preview uses institution-wide legacy time slots. The academic-period calendar editor above is a separate grid; when it says no calendar is saved, its starter values are not represented here and do not change this preview.
          </p>
        )}
        {isScopedCalendar && (
          <p className="it-description">This preview uses saved shift-calendar periods. Institution-wide legacy time slots are shown separately in the record list below.</p>
        )}
        <div className="it-calendar-controls">
          <p className="it-description">Review teaching times and protected periods before making changes.</p>
          <div className="flex flex-wrap gap-2">
            {availableShifts.length > 1 && (
              <label className="it-field">
                Shift
                <select value={selectedShift} onChange={(e) => setSelectedShift(e.target.value)}>
                  {availableShifts.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="it-field">
              Preview year scope
              <select value={year} onChange={(event) => setYear(event.target.value)}>
                <option value="">All years</option>
                {[1, 2, 3, 4].map((value) => (
                  <option key={value} value={value}>
                    Year {value}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>
        <div className="it-calendar-desktop">
          <table className="it-calendar-table">
            <caption className="sr-only">Weekly teaching periods and protected time</caption>
            <thead>
              <tr>
                <th scope="col">Period</th>
                {activeDays.map((weekday) => (
                  <th scope="col" key={weekday}>
                    {weekday}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {activePeriods.map((period) => {
                const brk = blockedAfterPeriod.get(period);
                return (
                  <React.Fragment key={period}>
                    <tr>
                      <th scope="row">P{period}</th>
                      {activeDays.map((weekday) => (
                        <td key={weekday}>
                          <span className="it-calendar-time">{time(weekday, period)}</span>
                          {labels(weekday, period)}
                        </td>
                      ))}
                    </tr>
                    {brk && (
                      <tr>
                        <td colSpan={activeDays.length + 1} className="it-calendar-break">
                          {brk.label} · {brk.range}
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="it-calendar-mobile">
          <div className="it-days" role="group" aria-label="Calendar day">
            {activeDays.map((weekday) => (
              <button
                type="button"
                aria-pressed={effectiveDay === weekday}
                key={weekday}
                onClick={() => setDay(weekday)}
              >
                {weekday.slice(0, 1) + weekday.slice(1).toLowerCase()}
              </button>
            ))}
          </div>
          {activePeriods.map((period) => {
            const brk = blockedAfterPeriod.get(period);
            return (
              <React.Fragment key={period}>
                <div className="it-day-row">
                  <strong>P{period}</strong>
                  <div>
                    {time(effectiveDay, period)}
                    {labels(effectiveDay, period)}
                  </div>
                </div>
                {brk && (
                  <p className="it-note">
                    {brk.label} · {brk.range}
                  </p>
                )}
              </React.Fragment>
            );
          })}
        </div>
        <p className="it-note">
          <ShieldCheck size={14} className="inline mr-1" aria-hidden="true" />
          Protected periods are scheduling rules. Their coordinates and scope cannot be changed in a record edit.
        </p>
      </div>
    </details>
  );
}
