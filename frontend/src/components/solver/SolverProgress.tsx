'use client';

import React, { useState } from 'react';
import { Bot, Loader2, Play, RefreshCw } from 'lucide-react';
import { SolverProgressState } from '@/hooks/useSolver';
import { SolveJobStatusPanel } from '@/components/solver/SolveJobStatusPanel';

interface SolverProgressProps {
  state: SolverProgressState;
  onRunSolver: (algorithm: string) => void;
  onCancel: () => void;
  onRetry: () => void;
  onReconnect: () => void;
}

export function SolverProgress({ state, onRunSolver, onCancel, onRetry, onReconnect }: SolverProgressProps) {
  const [selectedAlgorithm, setSelectedAlgorithm] = useState('CP-SAT');
  const isConnecting = state.isRestoring || state.isConnecting;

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
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="solver-algorithm" className="sr-only">Solver algorithm</label>
          <select id="solver-algorithm" value={selectedAlgorithm} onChange={(event) => setSelectedAlgorithm(event.target.value)}
            disabled={state.isSolving || isConnecting || state.isSubmitting}
            className="min-h-11 rounded-lg border border-[var(--color-border)] bg-[var(--color-card)] px-3 text-sm text-[var(--color-text-primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--color-primary)]">
            <option value="CP-SAT">CP-SAT</option>
            <option value="GeneticAlgorithm">Genetic Algorithm</option>
            <option value="Hybrid">Hybrid</option>
          </select>
          <button type="button" onClick={() => onRunSolver(selectedAlgorithm)} disabled={state.isSolving || isConnecting || state.isSubmitting}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[var(--color-primary)] px-4 text-sm font-semibold text-[var(--color-on-primary)] disabled:cursor-not-allowed disabled:opacity-60">
            {state.isSolving ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />
              : state.isComplete ? <RefreshCw aria-hidden="true" className="h-4 w-4" />
                : <Play aria-hidden="true" className="h-4 w-4" />}
            {isConnecting ? 'Reconnecting…' : state.isSubmitting ? 'Submitting…' : state.isSolving ? 'Run active' : state.isComplete ? 'Start another run' : 'Start solve'}
          </button>
        </div>
      </div>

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
