'use client';

import React from 'react';

export type AvailabilityState = 'AVAILABLE' | 'PREFERRED' | 'DISCOURAGED' | 'UNAVAILABLE';

export type AvailabilityMatrixMap = Record<string, Record<number, AvailabilityState>>;

interface FacultyAvailabilityMatrixProps {
  days: string[];
  periods: number[];
  value: AvailabilityMatrixMap;
  onChange: (next: AvailabilityMatrixMap) => void;
  facultyName?: string;
}

const STATE_ORDER: AvailabilityState[] = ['AVAILABLE', 'PREFERRED', 'DISCOURAGED', 'UNAVAILABLE'];

const STATE_LABEL: Record<AvailabilityState, string> = {
  AVAILABLE: 'Avail',
  PREFERRED: 'Pref',
  DISCOURAGED: 'Avoid',
  UNAVAILABLE: 'Off',
};

export const FacultyAvailabilityMatrix: React.FC<FacultyAvailabilityMatrixProps> = ({
  days,
  periods,
  value,
  onChange,
  facultyName,
}) => {
  const getState = (day: string, period: number): AvailabilityState => {
    return value[day]?.[period] ?? 'AVAILABLE';
  };

  const cycleCell = (day: string, period: number) => {
    const cur = getState(day, period);
    const nextState = STATE_ORDER[(STATE_ORDER.indexOf(cur) + 1) % STATE_ORDER.length];
    onChange({
      ...value,
      [day]: {
        ...(value[day] || {}),
        [period]: nextState,
      },
    });
  };

  return (
    <div
      className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4"
      role="region"
      aria-label={`Availability Matrix${facultyName ? ` for ${facultyName}` : ''}`}
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-[var(--text-primary)]">
          {facultyName ? `${facultyName} — ` : ''}Slot Availability Matrix
        </h3>
        <span className="text-xs text-[var(--text-secondary)]">
          Click or press Enter to cycle: Avail → Pref → Avoid → Off
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-xs">
          <thead>
            <tr>
              <th className="p-1.5 text-left font-semibold text-[var(--text-secondary)]">Day</th>
              {periods.map((p) => (
                <th key={p} className="p-1.5 text-center font-semibold text-[var(--text-secondary)]">
                  P{p}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {days.map((day) => (
              <tr key={day} className="border-t border-[var(--border-subtle)]">
                <td className="p-1.5 font-semibold text-[var(--text-primary)]">{day}</td>
                {periods.map((period) => {
                  const state = getState(day, period);
                  const styleClass =
                    state === 'UNAVAILABLE'
                      ? 'border-[var(--border-strong)] bg-[var(--bg-muted)] text-[var(--text-muted)]'
                      : state === 'PREFERRED'
                      ? 'border-[var(--accent-primary)] bg-[var(--accent-soft)] text-[var(--text-primary)]'
                      : state === 'DISCOURAGED'
                      ? 'border-[var(--border-strong)] bg-[var(--bg-elevated)] text-[var(--text-secondary)]'
                      : 'border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-primary)]';
                  return (
                    <td key={period} className="p-1 text-center">
                      <button
                        type="button"
                        aria-label={`${day} Period ${period}: ${state}`}
                        onClick={() => cycleCell(day, period)}
                        className={`w-12 rounded border px-1 py-1 text-[11px] font-medium focus:outline-none focus:ring-2 focus:ring-[var(--accent-primary)] ${styleClass}`}
                      >
                        {STATE_LABEL[state]}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
