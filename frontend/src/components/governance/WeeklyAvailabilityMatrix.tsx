'use client';

import React, { useMemo } from 'react';
import { Check, CalendarClock, RotateCcw } from 'lucide-react';
import { UI_GHOST_BTN, UI_SURFACE } from '@/components/onboarding/onboardingPresets';

const WEEKDAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'] as const;

export interface WeeklyAvailabilityMatrixProps {
  value: Record<string, number[]>;
  onChange: (next: Record<string, number[]>) => void;
  disabled?: boolean;
  periodCount?: number;
}

export function WeeklyAvailabilityMatrix({
  value,
  onChange,
  disabled = false,
  periodCount = 8,
}: WeeklyAvailabilityMatrixProps) {
  const effectivePeriods = useMemo(() => {
    let maxP = periodCount;
    for (const day of WEEKDAYS) {
      const list = value[day] || [];
      for (const p of list) {
        if (Number.isInteger(p) && p > maxP && p <= 24) maxP = p;
      }
    }
    return Array.from({ length: maxP }, (_, idx) => idx + 1);
  }, [value, periodCount]);

  const totalSelected = useMemo(
    () => WEEKDAYS.reduce((sum, day) => sum + (value[day]?.length || 0), 0),
    [value],
  );
  const totalPossible = WEEKDAYS.length * effectivePeriods.length;

  const isSelected = (day: string, period: number) =>
    Boolean(value[day]?.includes(period));

  const toggleCell = (day: string, period: number) => {
    if (disabled) return;
    const current = new Set(value[day] || []);
    if (current.has(period)) current.delete(period);
    else current.add(period);
    const next = { ...value };
    if (current.size === 0) delete next[day];
    else next[day] = [...current].sort((a, b) => a - b);
    onChange(next);
  };

  const toggleDay = (day: string) => {
    if (disabled) return;
    const current = value[day] || [];
    const next = { ...value };
    if (current.length === effectivePeriods.length) delete next[day];
    else next[day] = [...effectivePeriods];
    onChange(next);
  };

  const togglePeriodColumn = (period: number) => {
    if (disabled) return;
    const allHave = WEEKDAYS.every((d) => value[d]?.includes(period));
    const next: Record<string, number[]> = { ...value };
    for (const day of WEEKDAYS) {
      const set = new Set(next[day] || []);
      if (allHave) set.delete(period);
      else set.add(period);
      if (set.size === 0) delete next[day];
      else next[day] = [...set].sort((a, b) => a - b);
    }
    onChange(next);
  };

  const selectMonSat = () => {
    if (disabled) return;
    const next: Record<string, number[]> = {};
    for (const day of WEEKDAYS.slice(0, 6)) next[day] = [...effectivePeriods];
    onChange(next);
  };

  const clearAll = () => {
    if (disabled) return;
    onChange({});
  };

  return (
    <div className={`${UI_SURFACE} p-4 space-y-3`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <CalendarClock className="h-4 w-4 text-[#533afd] dark:text-[#a89aff]" />
          <span className="text-[13px] font-semibold text-slate-900 dark:text-slate-100">
            Weekly availability grid
          </span>
          <span className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium tabular-nums text-slate-700 dark:border-[#2c303a] dark:bg-[#0e1014] dark:text-slate-300">
            {totalSelected === 0 ? 'Unrestricted (all slots)' : `${totalSelected} / ${totalPossible} marked`}
          </span>
        </div>
        {!disabled && (
          <div className="flex flex-wrap items-center gap-1">
            <button type="button" onClick={selectMonSat} className={UI_GHOST_BTN}>
              Mark Mon–Sat
            </button>
            <button type="button" onClick={clearAll} className={UI_GHOST_BTN}>
              <RotateCcw className="h-3.5 w-3.5" />
              Clear (allow all)
            </button>
          </div>
        )}
      </div>

      <p className="text-[12px] text-slate-600 dark:text-slate-400">
        Leave the grid empty to stay available for every configured teaching slot, or toggle exact day and period preferences below.
      </p>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[540px] border-separate border-spacing-1 text-center text-[11px]">
          <thead>
            <tr>
              <th className="w-16 text-left font-medium text-slate-600 dark:text-slate-400">Day</th>
              {effectivePeriods.map((p) => (
                <th key={p}>
                  <button
                    type="button"
                    disabled={disabled}
                    onClick={() => togglePeriodColumn(p)}
                    aria-label={`Toggle period ${p} for all days`}
                    className="w-full rounded px-1 py-1 font-medium text-slate-600 hover:bg-slate-200/70 disabled:cursor-default dark:text-slate-400 dark:hover:bg-[#1e222a]"
                  >
                    P{p}
                  </button>
                </th>
              ))}
              <th className="w-14 text-right font-medium text-slate-600 dark:text-slate-400">Count</th>
            </tr>
          </thead>
          <tbody>
            {WEEKDAYS.map((day) => {
              const count = value[day]?.length || 0;
              return (
                <tr key={day}>
                  <td className="text-left">
                    <button
                      type="button"
                      disabled={disabled}
                      onClick={() => toggleDay(day)}
                      aria-label={`Toggle all periods for ${day}`}
                      className="rounded px-1.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-200/70 disabled:cursor-default dark:text-slate-300 dark:hover:bg-[#1e222a]"
                    >
                      {day}
                    </button>
                  </td>
                  {effectivePeriods.map((p) => {
                    const active = isSelected(day, p);
                    return (
                      <td key={`${day}-${p}`}>
                        <button
                          type="button"
                          disabled={disabled}
                          aria-pressed={active}
                          aria-label={`${day} period ${p} ${active ? 'available' : 'not marked'}`}
                          onClick={() => toggleCell(day, p)}
                          className={`flex h-7 w-full items-center justify-center rounded-md border text-[11px] font-medium transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-60 ${
                            active
                              ? 'border-emerald-600 bg-emerald-600 text-white dark:border-emerald-500 dark:bg-emerald-500/80'
                              : 'border-slate-200 bg-white text-slate-600 hover:border-[#533afd]/50 hover:bg-[#533afd]/5 dark:border-[#2a2e38] dark:bg-[#0e1014] dark:text-slate-400 dark:hover:border-[#7865ff]/50'
                          }`}
                        >
                          {active ? <Check className="h-3.5 w-3.5" /> : null}
                        </button>
                      </td>
                    );
                  })}
                  <td className="pr-1 text-right font-medium tabular-nums text-slate-600 dark:text-slate-400">
                    {count}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
