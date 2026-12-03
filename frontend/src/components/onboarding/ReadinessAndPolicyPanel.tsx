'use client';

import React from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Loader2,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import type {
  InstitutionConstraintItem,
  InstitutionReadinessReport,
} from '@/lib/institutionsApi';
import { UI_CARD, UI_INPUT, UI_PRIMARY_BTN, UI_SECONDARY_BTN, UI_SURFACE } from './onboardingPresets';

interface ReadinessAndPolicyPanelProps {
  readiness: InstitutionReadinessReport | null;
  loadingReadiness: boolean;
  readinessError: string | null;
  constraints: InstitutionConstraintItem[];
  loadingConstraints: boolean;
  constraintsError: string | null;
  savingConstraintCode: string | null;
  onRefreshReadiness: () => void;
  onToggleConstraint: (item: InstitutionConstraintItem) => void;
  onUpdateConstraintPolicy: (item: InstitutionConstraintItem, nextEnforcement: string, nextWeight: number) => void;
  onBackStep: () => void;
  onNextStep: () => void;
}

export function ReadinessAndPolicyPanel({
  readiness,
  loadingReadiness,
  readinessError,
  constraints,
  loadingConstraints,
  constraintsError,
  savingConstraintCode,
  onRefreshReadiness,
  onToggleConstraint,
  onUpdateConstraintPolicy,
  onBackStep,
  onNextStep,
}: ReadinessAndPolicyPanelProps) {
  return (
    <div className="space-y-6">
      <section className={`${UI_CARD} p-6 space-y-5`}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              5-Dimension Readiness &amp; Mathematical Pre-Flight Gate
            </h2>
            <p className="text-sm text-slate-600 dark:text-slate-400">
              Pigeonhole hardware fitting + Timetable Conflict Graph clique audit + master data validation.
            </p>
            {readiness && (
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                Server report · Academic year {readiness.academic_year_id ?? 'default'} · {readiness.aggregate_active_shifts
                  ? `All active-section shifts (${(readiness.shift_codes || []).join(', ') || 'none'})`
                  : `Shift ${readiness.shift_code ?? 'default'}`}
              </p>
            )}
          </div>
          <button type="button" onClick={onRefreshReadiness} disabled={loadingReadiness} className={UI_SECONDARY_BTN}>
            <RefreshCw className={`w-3.5 h-3.5 ${loadingReadiness ? 'animate-spin' : ''}`} />
            Re-Evaluate Readiness
          </button>
        </div>

        {loadingReadiness && (
          <div className="py-8 flex items-center gap-2 text-sm text-slate-500">
            <Loader2 className="w-4 h-4 animate-spin" /> Running topological pigeonhole &amp; conflict graph audit…
          </div>
        )}

        {readinessError && (
          <div role="alert" className="rounded-lg border border-rose-300 dark:border-rose-800/60 bg-rose-50 dark:bg-rose-950/30 px-4 py-3 text-sm text-rose-800 dark:text-rose-200">
            {readinessError} Use Re-Evaluate Readiness to retry. Previous results are not treated as current.
          </div>
        )}

        {readiness && !loadingReadiness && (
          <div className="space-y-5">
            <div className={`flex flex-wrap items-center justify-between gap-4 ${UI_SURFACE} p-4`}>
              <div>
                <div className="text-xs uppercase tracking-wider text-slate-500 dark:text-slate-400 font-medium">
                  {readiness.aggregate_active_shifts ? 'Lowest Shift Readiness Score' : 'Overall Readiness Score'}
                </div>
                <div className="text-3xl font-bold text-slate-900 dark:text-slate-100 tabular-nums mt-0.5">
                  {readiness.readiness_score} / 100
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600 dark:text-slate-300 tabular-nums">
                <span>
                  {readiness.counts?.rooms ?? 0} rooms • {readiness.counts?.faculty ?? 0} faculty • {readiness.counts?.sections ?? 0} sections •{' '}
                  {readiness.counts?.constraints_enabled ?? constraints.filter((c) => c.is_enabled).length} policies
                </span>
                <span
                  className={`px-3 py-1.5 rounded-full text-xs font-bold uppercase tracking-wide ${
                    readiness.gate_status === 'READY'
                      ? 'bg-emerald-600 text-white'
                      : readiness.gate_status === 'BLOCKED_UNSAT'
                      ? 'bg-rose-600 text-white'
                      : 'bg-amber-600 text-white'
                  }`}
                >
                  {readiness.gate_status}
                </span>
              </div>
            </div>

            <div className="grid sm:grid-cols-2 lg:grid-cols-5 gap-3">
              {readiness.dimensions.map((dim) => (
                <div key={dim.key} className={`${UI_SURFACE} p-3.5 space-y-2`}>
                  <div className="flex items-center justify-between text-xs font-semibold text-slate-900 dark:text-slate-100">
                    <span>{dim.label}</span>
                    <span className="tabular-nums">
                      {dim.score}/{dim.max_score}
                    </span>
                  </div>
                  <div className="h-1.5 w-full rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                    <div
                      className={`h-full rounded-full ${
                        dim.score === dim.max_score
                          ? 'bg-emerald-600'
                          : dim.status === 'BLOCKED'
                          ? 'bg-rose-600'
                          : 'bg-amber-500'
                      }`}
                      style={{ width: `${Math.min(100, Math.round((dim.score / Math.max(1, dim.max_score)) * 100))}%` }}
                    />
                  </div>
                  <div className="text-[11px] text-slate-600 dark:text-slate-400">{dim.detail}</div>
                </div>
              ))}
            </div>

            {readiness.aggregate_active_shifts && (readiness.readiness_by_shift || []).length > 0 && (
              <div className="space-y-2" aria-label="Readiness by active-section shift">
                <h3 className="text-xs font-semibold text-slate-700 dark:text-slate-300">Readiness by shift</h3>
                <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-2">
                  {readiness.readiness_by_shift?.map((shift) => (
                    <div key={shift.shift_code} className={`${UI_SURFACE} p-3 text-xs`}>
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold">{shift.shift_code}</span>
                        <span className={shift.gate_status === 'READY' ? 'text-emerald-700 dark:text-emerald-300' : 'text-rose-700 dark:text-rose-300'}>{shift.gate_status}</span>
                      </div>
                      <p className="mt-1 text-slate-600 dark:text-slate-400">
                        {shift.readiness_score}/100 · {shift.usable_weekly_slots} usable slots · {shift.blockers.length} blockers
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {readiness.blockers.length > 0 && (
              <div className="rounded-lg border border-rose-200 dark:border-rose-800/60 bg-rose-50 dark:bg-rose-950/30 p-4 space-y-2">
                <div className="flex items-center gap-2 text-sm font-semibold text-rose-700 dark:text-rose-300">
                  <AlertTriangle className="w-4 h-4" /> Pre-Flight Blockers ({readiness.blockers.length})
                </div>
                <ul className="list-disc pl-5 text-xs text-rose-700 dark:text-rose-200 space-y-1">
                  {readiness.blockers.map((blocker, idx) => (
                    <li key={idx}>{blocker}</li>
                  ))}
                </ul>
              </div>
            )}

            {(readiness.warnings || []).length > 0 && (
              <div className="rounded-lg border border-amber-200 dark:border-amber-800/60 bg-amber-50 dark:bg-amber-950/30 p-4 space-y-1.5">
                <div className="text-xs font-semibold text-amber-800 dark:text-amber-300">
                  Configuration Advisories ({readiness.warnings?.length})
                </div>
                <ul className="list-disc pl-5 text-xs text-amber-800 dark:text-amber-200 space-y-1">
                  {readiness.warnings?.map((warn, idx) => (
                    <li key={idx}>{warn}</li>
                  ))}
                </ul>
              </div>
            )}

            {readiness.blockers.length === 0 && (
              <div className="rounded-lg border border-emerald-200 dark:border-emerald-800/60 bg-emerald-50 dark:bg-emerald-950/30 p-3.5 flex items-center gap-2 text-sm text-emerald-700 dark:text-emerald-300">
                <CheckCircle2 className="w-4 h-4" />
                Zero mathematical or master-data deficits detected. Eligible to launch CP-SAT Solver cleanly.
              </div>
            )}
          </div>
        )}

        <div className="flex items-center justify-between pt-2">
          <button type="button" onClick={onBackStep} className={UI_SECONDARY_BTN}>
            Back to Bootstrap
          </button>
          <button
            type="button"
            onClick={onNextStep}
            disabled={!readiness || loadingReadiness || !!readinessError || readiness.gate_status !== 'READY' || readiness.blockers.length > 0}
            aria-describedby="readiness-continue-help"
            className={`${UI_PRIMARY_BTN} disabled:cursor-not-allowed disabled:opacity-50`}
          >
            Continue to Solve &amp; Certificate
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
        <p id="readiness-continue-help" className="text-xs text-slate-500 dark:text-slate-400 text-right">
          {!readiness || loadingReadiness
            ? 'Wait for the readiness check to finish before continuing.'
            : readiness.gate_status !== 'READY' || readiness.blockers.length > 0
              ? 'Resolve the listed blockers and refresh readiness before continuing.'
              : 'The current readiness checks passed. Solver validation still checks the generated schedule separately.'}
        </p>
      </section>

      {/* Institutional Constraint Policy Panel */}
      <section className={`${UI_CARD} p-6 space-y-4`}>
        <div className="flex items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-[#533afd]" />
              Institution Constraint Policy ({constraints.length})
            </h3>
            <p className="text-xs text-slate-600 dark:text-slate-400">
              Enable, disable, or tune HARD/SOFT solver enforcement rules directly for this institution.
            </p>
          </div>
        </div>

        {loadingConstraints ? (
          <div className="py-4 flex items-center gap-2 text-xs text-slate-500">
            <Loader2 className="w-3.5 h-3.5 animate-spin" /> Loading institutional constraint policies…
          </div>
        ) : constraintsError ? (
          <div role="alert" className={`${UI_SURFACE} p-4 text-xs text-rose-700 dark:text-rose-300`}>
            {constraintsError}
          </div>
        ) : constraints.length === 0 ? (
          <div className={`${UI_SURFACE} p-4 text-xs text-slate-500 dark:text-slate-400`}>
            No constraint policies loaded yet (core tenant constraints are seeded during provisioning or configured via Rules &amp; Constraints Engine).
          </div>
        ) : (
          <div className="grid sm:grid-cols-2 gap-3">
            {constraints.map((c) => (
              <div key={c.constraint_code} className={`${UI_SURFACE} p-3.5 space-y-2 text-xs`}>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-semibold text-slate-900 dark:text-slate-100">
                      {c.constraint_name} <span className="text-[11px] font-mono text-slate-500">({c.constraint_code})</span>
                    </div>
                    {c.description && <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">{c.description}</p>}
                  </div>
                  <button
                    type="button"
                    disabled={savingConstraintCode === c.constraint_code}
                    onClick={() => onToggleConstraint(c)}
                    className={`px-2.5 py-1 rounded-md text-[11px] font-bold border transition-colors cursor-pointer ${
                      c.is_enabled
                        ? 'border-emerald-300 dark:border-emerald-700 bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300'
                        : 'border-slate-300 dark:border-slate-700 text-slate-500'
                    }`}
                  >
                    {savingConstraintCode === c.constraint_code ? 'Saving…' : c.is_enabled ? 'ENABLED' : 'DISABLED'}
                  </button>
                </div>
                <div className="flex items-center gap-2 pt-1">
                  <select
                    value={c.enforcement}
                    onChange={(e) => onUpdateConstraintPolicy(c, e.target.value, c.weight)}
                    aria-label={`Enforcement for ${c.constraint_code}`}
                    className={`${UI_INPUT} py-1 text-xs w-28`}
                  >
                    <option value="HARD">HARD</option>
                    <option value="SOFT">SOFT</option>
                  </select>
                  <input
                    type="number"
                    min={0}
                    max={10000}
                    value={c.weight}
                    onChange={(e) => onUpdateConstraintPolicy(c, c.enforcement, Number(e.target.value) || 0)}
                    aria-label={`Weight for ${c.constraint_code}`}
                    className={`${UI_INPUT} py-1 text-xs w-24 tabular-nums`}
                  />
                  <span className="text-[11px] text-slate-500">{c.category}</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
