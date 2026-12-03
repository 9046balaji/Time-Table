'use client';

import React, { useEffect, useState } from 'react';
import { Bot, Loader2, Play, RefreshCw } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import type { AcademicYearMaster, CalendarShiftMaster } from '@/lib/types';
import { SolverProgressState } from '@/hooks/useSolver';
import { SolveJobStatusPanel } from '@/components/solver/SolveJobStatusPanel';

interface SolverProgressProps {
  state: SolverProgressState;
  onRunSolver: (algorithm: string, academicYearId: number, shiftCode: string) => void;
  onCancel: () => void;
  onRetry: () => void;
  onReconnect: () => void;
}

export function SolverProgress({ state, onRunSolver, onCancel, onRetry, onReconnect }: SolverProgressProps) {
  const [selectedAlgorithm, setSelectedAlgorithm] = useState('CP-SAT');
  const [academicYears, setAcademicYears] = useState<AcademicYearMaster[]>([]);
  const [selectedAcademicYearId, setSelectedAcademicYearId] = useState<number | null>(null);
  const [shifts, setShifts] = useState<CalendarShiftMaster[]>([]);
  const [selectedShiftCode, setSelectedShiftCode] = useState('');
  const [loadingYears, setLoadingYears] = useState(true);
  const [loadingShifts, setLoadingShifts] = useState(false);
  const [scopeError, setScopeError] = useState<string | null>(null);
  const isConnecting = state.isRestoring || state.isConnecting;
  const scopeLoading = loadingYears || loadingShifts;

  useEffect(() => {
    let active = true;
    setLoadingYears(true);
    setScopeError(null);
    timetableApi.getAcademicYears()
      .then((response) => {
        if (!active) return;
        const available = Array.isArray(response.data) ? response.data : [];
        setAcademicYears(available);
        setSelectedAcademicYearId((current) => {
          if (current !== null && available.some((year) => year.id === current)) return current;
          return available.find((year) => year.is_current)?.id ?? available[0]?.id ?? null;
        });
      })
      .catch(() => {
        if (active) setScopeError('Academic years could not be loaded. Refresh the page and try again.');
      })
      .finally(() => { if (active) setLoadingYears(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (selectedAcademicYearId === null) {
      setShifts([]);
      setSelectedShiftCode('');
      return;
    }
    let active = true;
    setLoadingShifts(true);
    setScopeError(null);
    timetableApi.getCalendarShifts(selectedAcademicYearId)
      .then((response) => {
        if (!active) return;
        const available = (Array.isArray(response.data) ? response.data : [])
          .filter((shift) => shift.is_active !== false);
        setShifts(available);
        setSelectedShiftCode((current) => {
          if (available.some((shift) => shift.code === current)) return current;
          return available.find((shift) => shift.is_default)?.code ?? available[0]?.code ?? '';
        });
      })
      .catch(() => {
        if (active) {
          setShifts([]);
          setSelectedShiftCode('');
          setScopeError('Shifts for this academic year could not be loaded. Refresh the page and try again.');
        }
      })
      .finally(() => { if (active) setLoadingShifts(false); });
    return () => { active = false; };
  }, [selectedAcademicYearId]);

  const canStartSolve = selectedAcademicYearId !== null && Boolean(selectedShiftCode) && !scopeLoading;
  const submitSolve = () => {
    if (selectedAcademicYearId !== null && selectedShiftCode) {
      onRunSolver(selectedAlgorithm, selectedAcademicYearId, selectedShiftCode);
    }
  };

  return (
    <section className="space-y-4 rounded-2xl border border-[var(--color-border)] bg-[var(--color-card)] p-5 text-[var(--color-text-primary)] shadow-sm">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3">
          <Bot aria-hidden="true" className="h-5 w-5 text-[var(--color-primary)]" />
          <div>
            <h2 className="text-base font-bold">Timetable solve run</h2>
            <p className="text-sm text-[var(--color-text-muted)]">
              The status below comes from the durable solve job record.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <div className="min-w-40 flex-1 sm:flex-initial">
            <label htmlFor="solver-academic-year" className="mb-1 block text-xs font-medium text-[var(--color-text-muted)]">Academic year</label>
            <select id="solver-academic-year" value={selectedAcademicYearId ?? ''}
              onChange={(event) => setSelectedAcademicYearId(event.target.value ? Number(event.target.value) : null)}
              disabled={loadingYears || state.isSolving || isConnecting || state.isSubmitting}
              className="min-h-11 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-card)] px-3 text-sm text-[var(--color-text-primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--color-primary)]">
              <option value="">{loadingYears ? 'Loading years…' : 'Select year'}</option>
              {academicYears.map((year) => (
                <option key={year.id} value={year.id}>
                  {year.label || `${year.year} Semester ${year.semester}`}{year.is_current ? ' (current)' : ''}
                </option>
              ))}
            </select>
          </div>
          <div className="min-w-36 flex-1 sm:flex-initial">
            <label htmlFor="solver-shift" className="mb-1 block text-xs font-medium text-[var(--color-text-muted)]">Shift</label>
            <select id="solver-shift" value={selectedShiftCode}
              onChange={(event) => setSelectedShiftCode(event.target.value)}
              disabled={selectedAcademicYearId === null || loadingShifts || state.isSolving || isConnecting || state.isSubmitting}
              className="min-h-11 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-card)] px-3 text-sm text-[var(--color-text-primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--color-primary)]">
              <option value="">{loadingShifts ? 'Loading shifts…' : 'Select shift'}</option>
              {shifts.map((shift) => <option key={shift.code} value={shift.code}>{shift.name} ({shift.code})</option>)}
            </select>
          </div>
          <label htmlFor="solver-algorithm" className="sr-only">Solver algorithm</label>
          <select id="solver-algorithm" value={selectedAlgorithm} onChange={(event) => setSelectedAlgorithm(event.target.value)}
            disabled={state.isSolving || isConnecting || state.isSubmitting}
            className="min-h-11 rounded-lg border border-[var(--color-border)] bg-[var(--color-card)] px-3 text-sm text-[var(--color-text-primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--color-primary)]">
            <option value="CP-SAT">CP-SAT</option>
            <option value="GeneticAlgorithm">Genetic Algorithm</option>
            <option value="Hybrid">Hybrid</option>
          </select>
          <button type="button" onClick={submitSolve} disabled={!canStartSolve || state.isSolving || isConnecting || state.isSubmitting}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[var(--color-primary)] px-4 text-sm font-semibold text-[var(--color-on-primary)] disabled:cursor-not-allowed disabled:opacity-60">
            {state.isSolving ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />
              : state.isComplete ? <RefreshCw aria-hidden="true" className="h-4 w-4" />
                : <Play aria-hidden="true" className="h-4 w-4" />}
            {isConnecting ? 'Reconnecting…' : state.isSubmitting ? 'Submitting…' : state.isSolving ? 'Run active' : state.isComplete ? 'Start another run' : 'Start solve'}
          </button>
        </div>
      </div>

      {scopeError && <p role="alert" className="text-sm text-[var(--color-danger)]">{scopeError}</p>}
      {!scopeLoading && !scopeError && academicYears.length === 0 && (
        <p role="status" className="text-sm text-[var(--color-text-muted)]">Add an academic year before starting a solve run.</p>
      )}
      {!scopeLoading && !scopeError && selectedAcademicYearId !== null && shifts.length === 0 && (
        <p role="status" className="text-sm text-[var(--color-text-muted)]">No active shifts are configured for this academic year.</p>
      )}

      {state.job && (
        <SolveJobStatusPanel
          job={state.job}
          events={state.events}
          dispatchWarning={state.dispatchWarning}
          connectionError={state.connectionError}
          actionPending={state.actionPending}
          canRetry={state.canRetry}
          onCancel={onCancel}
          onRetry={onRetry}
          onReconnect={onReconnect}
        />
      )}

      {state.error && <p role="alert" className="rounded-lg border border-[var(--color-danger)] p-3 text-sm text-[var(--color-text-primary)]">{state.error}</p>}
    </section>
  );
}
