'use client';

import React from 'react';

export interface PeriodTimelineSlot {
  id: string;
  label: string;
  startMinutes: number;
  endMinutes: number;
  category: 'TEACHING' | 'MEAL' | 'PRAYER' | 'ASSEMBLY' | 'INSTITUTIONAL_BREAK';
}

interface PeriodScheduleEditorProps {
  slots: PeriodTimelineSlot[];
  onChange: (updated: PeriodTimelineSlot[]) => void;
  minMinutes?: number;
  maxMinutes?: number;
  snapMinutes?: number;
}

const SNAP_DEFAULT = 15;

export function formatMinutesAsClock(totalMinutes: number): string {
  const clamped = Math.max(0, Math.min(24 * 60 - 1, Math.round(totalMinutes)));
  const hh = Math.floor(clamped / 60);
  const mm = clamped % 60;
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
}

export function snapMinutesToStep(value: number, step: number = SNAP_DEFAULT): number {
  return Math.round(value / step) * step;
}

export const PeriodScheduleEditor: React.FC<PeriodScheduleEditorProps> = ({
  slots,
  onChange,
  minMinutes = 7 * 60,
  maxMinutes = 20 * 60,
  snapMinutes = SNAP_DEFAULT,
}) => {
  const spanTotal = Math.max(60, maxMinutes - minMinutes);

  const nudgeSlot = (index: number, deltaStart: number, deltaEnd: number) => {
    const next = slots.map((slot, idx) => {
      if (idx !== index) return slot;
      const newStart = snapMinutesToStep(
        Math.max(minMinutes, Math.min(slot.endMinutes - snapMinutes, slot.startMinutes + deltaStart)),
        snapMinutes
      );
      const newEnd = snapMinutesToStep(
        Math.min(maxMinutes, Math.max(newStart + snapMinutes, slot.endMinutes + deltaEnd)),
        snapMinutes
      );
      return { ...slot, startMinutes: newStart, endMinutes: newEnd };
    });
    onChange(next);
  };

  return (
    <div
      className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4"
      role="region"
      aria-label="Interactive Period Schedule Timeline Editor"
    >
      <div className="mb-3 flex items-center justify-between text-xs text-[var(--text-secondary)]">
        <span>Timeline ({formatMinutesAsClock(minMinutes)} – {formatMinutesAsClock(maxMinutes)})</span>
        <span>{snapMinutes}-min snap · Arrow keys adjust duration</span>
      </div>

      <div className="space-y-2">
        {slots.map((slot, idx) => {
          const leftPct = Math.max(0, ((slot.startMinutes - minMinutes) / spanTotal) * 100);
          const widthPct = Math.max(4, ((slot.endMinutes - slot.startMinutes) / spanTotal) * 100);
          const isBreak = slot.category !== 'TEACHING';
          return (
            <div key={slot.id} className="flex items-center gap-3">
              <div className="w-28 shrink-0 text-xs font-semibold text-[var(--text-primary)]">
                {slot.label}
              </div>
              <div className="relative h-8 flex-1 rounded-lg bg-[var(--bg-muted)]">
                <button
                  type="button"
                  aria-label={`${slot.label} ${formatMinutesAsClock(slot.startMinutes)} to ${formatMinutesAsClock(slot.endMinutes)}`}
                  onKeyDown={(e) => {
                    if (e.key === 'ArrowRight') {
                      e.preventDefault();
                      nudgeSlot(idx, 0, snapMinutes);
                    } else if (e.key === 'ArrowLeft') {
                      e.preventDefault();
                      nudgeSlot(idx, 0, -snapMinutes);
                    } else if (e.key === 'ArrowUp') {
                      e.preventDefault();
                      nudgeSlot(idx, -snapMinutes, -snapMinutes);
                    } else if (e.key === 'ArrowDown') {
                      e.preventDefault();
                      nudgeSlot(idx, snapMinutes, snapMinutes);
                    }
                  }}
                  style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                  className={`absolute top-1 bottom-1 rounded-md px-2 text-[11px] font-medium text-[var(--text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent-primary)] ${
                    isBreak
                      ? 'border border-[var(--border-strong)] bg-[var(--bg-elevated)]'
                      : 'border border-[var(--accent-primary)] bg-[var(--accent-soft)]'
                  }`}
                >
                  <span className="truncate block">
                    {formatMinutesAsClock(slot.startMinutes)}–{formatMinutesAsClock(slot.endMinutes)}
                  </span>
                </button>
              </div>
              <div className="flex shrink-0 gap-1">
                <button
                  type="button"
                  aria-label={`Shorten ${slot.label} by ${snapMinutes} minutes`}
                  onClick={() => nudgeSlot(idx, 0, -snapMinutes)}
                  className="rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]"
                >
                  -{snapMinutes}m
                </button>
                <button
                  type="button"
                  aria-label={`Extend ${slot.label} by ${snapMinutes} minutes`}
                  onClick={() => nudgeSlot(idx, 0, snapMinutes)}
                  className="rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-muted)]"
                >
                  +{snapMinutes}m
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
