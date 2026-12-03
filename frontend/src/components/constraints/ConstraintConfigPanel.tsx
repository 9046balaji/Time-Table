'use client';

import React from 'react';

export interface ConstraintImpactSummary {
  code: string;
  enforcement_mode: string;
  is_active: boolean;
  affected_sections: number;
  affected_faculty: number;
  affected_rooms: number;
}

interface ConstraintConfigPanelProps {
  code: string;
  name: string;
  description?: string | null;
  isActive: boolean;
  isLocked: boolean;
  weight: number;
  parameters: Record<string, unknown>;
  impact?: ConstraintImpactSummary | null;
  onToggleActive: (next: boolean) => void;
  onWeightChange: (next: number) => void;
  onParameterChange: (key: string, value: unknown) => void;
}

export const ConstraintConfigPanel: React.FC<ConstraintConfigPanelProps> = ({
  code,
  name,
  description,
  isActive,
  isLocked,
  weight,
  parameters,
  impact,
  onToggleActive,
  onWeightChange,
  onParameterChange,
}) => {
  const mode = impact?.enforcement_mode ?? 'REFERENCE_METADATA';

  return (
    <section
      className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3"
      aria-label={`Constraint Configuration ${code}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <span className="font-mono text-xs font-bold text-[var(--accent-primary)]">{code}</span>
            <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-muted)] px-2 py-0.5 text-[11px] font-medium text-[var(--text-secondary)]">
              {mode}
            </span>
          </div>
          <h3 className="text-sm font-semibold text-[var(--text-primary)] mt-1">{name}</h3>
          {description && (
            <p className="text-xs text-[var(--text-secondary)] mt-0.5">{description}</p>
          )}
        </div>

        <label className="inline-flex items-center gap-2 text-xs font-medium text-[var(--text-primary)] cursor-pointer">
          <input
            type="checkbox"
            checked={isActive}
            disabled={isLocked}
            onChange={(e) => onToggleActive(e.target.checked)}
            aria-label={`Toggle ${code} active`}
          />
          {isLocked ? 'Locked' : isActive ? 'Active' : 'Inactive'}
        </label>
      </div>

      {impact && (
        <div className="flex flex-wrap gap-3 rounded-lg bg-[var(--bg-muted)] px-3 py-2 text-xs text-[var(--text-secondary)]">
          <span>Sections: <strong className="text-[var(--text-primary)]">{impact.affected_sections}</strong></span>
          <span>Faculty: <strong className="text-[var(--text-primary)]">{impact.affected_faculty}</strong></span>
          <span>Rooms: <strong className="text-[var(--text-primary)]">{impact.affected_rooms}</strong></span>
        </div>
      )}

      <div className="flex items-center gap-3">
        <label htmlFor={`weight-${code}`} className="text-xs font-medium text-[var(--text-secondary)]">
          Penalty Weight
        </label>
        <input
          id={`weight-${code}`}
          type="number"
          min={0}
          max={100000}
          value={weight}
          disabled={isLocked}
          onChange={(e) => onWeightChange(Math.max(0, Number(e.target.value) || 0))}
          className="w-28 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs text-[var(--text-primary)]"
        />
      </div>

      {Object.keys(parameters).length > 0 && (
        <div className="space-y-2 border-t border-[var(--border-subtle)] pt-2">
          <div className="text-xs font-semibold text-[var(--text-secondary)]">Parameters</div>
          {Object.entries(parameters).map(([key, val]) => (
            <div key={key} className="flex items-center justify-between gap-2 text-xs">
              <label htmlFor={`param-${code}-${key}`} className="font-mono text-[var(--text-secondary)]">
                {key}
              </label>
              <input
                id={`param-${code}-${key}`}
                type={typeof val === 'number' ? 'number' : 'text'}
                value={Array.isArray(val) ? val.join(', ') : String(val ?? '')}
                disabled={isLocked}
                onChange={(e) => {
                  if (typeof val === 'number') {
                    onParameterChange(key, Number(e.target.value));
                  } else if (Array.isArray(val)) {
                    onParameterChange(key, e.target.value.split(',').map((s) => s.trim()).filter(Boolean));
                  } else {
                    onParameterChange(key, e.target.value);
                  }
                }}
                className="w-56 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs text-[var(--text-primary)]"
              />
            </div>
          ))}
        </div>
      )}
    </section>
  );
};
