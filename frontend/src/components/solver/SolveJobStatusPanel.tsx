'use client';

import { AlertCircle, CheckCircle2, Loader2, RefreshCw, Square, X, XCircle } from 'lucide-react';
import { SolveJobEvent, SolveJobSnapshot, SolveJobStatus } from '@/lib/types';

interface SolveJobStatusPanelProps {
  job: SolveJobSnapshot | null;
  events: SolveJobEvent[];
  dispatchWarning: string | null;
  connectionError: string | null;
  actionPending: boolean;
  canRetry: boolean;
  onCancel: () => void;
  onRetry: () => void;
  onReconnect: () => void;
  onDismiss?: () => void;
}

const STATUS_LABELS: Record<SolveJobStatus, string> = {
  queued: 'Queued',
  running: 'Running',
  candidate: 'Candidate received',
  validating: 'Validating',
  draft: 'Draft saved',
  published: 'Published',
  failed: 'Failed',
  cancelled: 'Cancelled',
};

const STATUS_DESCRIPTIONS: Record<SolveJobStatus, string> = {
  queued: 'Waiting for a worker to start this solve run.',
  running: 'The worker is processing the requested timetable.',
  candidate: 'A candidate exists; acceptance checks have not finished.',
  validating: 'Acceptance checks are running before the result can be saved.',
  draft: 'A draft version was saved. This status does not mean it was published.',
  published: 'The backend reports that a timetable version was published.',
  failed: 'The solve run failed. Review the recorded error before retrying.',
  cancelled: 'The backend confirmed that the solve run was cancelled.',
};

function statusTone(status: SolveJobStatus): string {
  if (status === 'published') return 'text-[var(--color-success)]';
  if (status === 'failed') return 'text-[var(--color-danger)]';
  if (status === 'validating' || status === 'draft') return 'text-[var(--color-warning)]';
  if (status === 'candidate') return 'text-[var(--color-secondary)]';
  return 'text-[var(--color-primary)]';
}

function statusForEvent(event: SolveJobEvent): string {
  return STATUS_LABELS[event.status] ?? event.type;
}

export function SolveJobStatusPanel({
  job,
  events,
  dispatchWarning,
  connectionError,
  actionPending,
  canRetry,
  onCancel,
  onRetry,
  onReconnect,
  onDismiss,
}: SolveJobStatusPanelProps) {
  if (!job) return null;

  const isActive = !['draft', 'published', 'failed', 'cancelled'].includes(job.status);
  const statusLabel = STATUS_LABELS[job.status];
  const roomPendingOutcome = job.outcome !== null && typeof job.outcome === 'object' && !Array.isArray(job.outcome)
    ? job.outcome as Record<string, unknown>
    : null;
  const hasCompleteClassesWithRoomsPending = job.status === 'draft'
    && roomPendingOutcome?.class_coverage_status === 'COMPLETE'
    && roomPendingOutcome?.room_assignment_status === 'PENDING'
    && roomPendingOutcome?.is_complete === true
    && roomPendingOutcome?.unscheduled_demand === 0;
  const hasClassCoverageOnly = job.status === 'draft'
    && roomPendingOutcome?.class_coverage_status === 'COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND'
    && roomPendingOutcome?.room_assignment_status === 'OUT_OF_SCOPE'
    && roomPendingOutcome?.is_complete === true
    && roomPendingOutcome?.unscheduled_demand === 0;
  const statusDescription = hasClassCoverageOnly
    ? 'Every required class period is scheduled against the selected source demand. Room assignment is out of scope; policy and staffing remain unverified.'
    : hasCompleteClassesWithRoomsPending
    ? 'Every required class period is scheduled. Room assignment is pending; this fresh draft is not current and cannot be published yet.'
    : STATUS_DESCRIPTIONS[job.status];

  return (
    <section className="space-y-4 rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] p-4 text-[var(--color-text-primary)]" aria-labelledby="solve-job-heading">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0 space-y-1">
          <h3 id="solve-job-heading" className={`flex items-center gap-2 text-sm font-bold ${statusTone(job.status)}`}>
            {isActive ? <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />
              : job.status === 'published' ? <CheckCircle2 aria-hidden="true" className="h-4 w-4" />
                : job.status === 'failed' || job.status === 'cancelled' ? <XCircle aria-hidden="true" className="h-4 w-4" />
                  : <CheckCircle2 aria-hidden="true" className="h-4 w-4" />}
            {statusLabel}
          </h3>
          <p role="status" aria-live="polite" aria-atomic="true" className="text-sm text-[var(--color-text-primary)]">
            {statusDescription}
          </p>
          <p className="break-all font-mono text-xs text-[var(--color-text-muted)]">
            Run ID: {job.run_id}
          </p>
        </div>
        <div className="flex items-center gap-2 shrink-0 text-xs text-[var(--color-text-muted)]">
          <span>Attempt {job.attempt_count} of {job.max_attempts}</span>
          {onDismiss && !isActive && (
            <button
              type="button"
              onClick={onDismiss}
              className="p-1 rounded-md text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)] hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors cursor-pointer"
              title="Dismiss / Clear solve run status"
              aria-label="Dismiss / Clear solve run status"
            >
              <X aria-hidden="true" className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>

      {events.length > 0 && (
        <ol aria-label="Recorded solve updates" className="space-y-1 border-l border-[var(--color-border)] pl-3 text-xs text-[var(--color-text-muted)]">
          {events.slice(-5).map((event) => (
            <li key={event.sequence} className="flex items-center gap-2">
              <span className="font-mono">#{event.sequence}</span>
              <span>{statusForEvent(event)}</span>
              <time className="ml-auto" dateTime={event.created_at}>
                {new Date(event.created_at).toLocaleTimeString()}
              </time>
            </li>
          ))}
        </ol>
      )}

      {dispatchWarning && (
        <p className="rounded-lg border border-[var(--color-warning)] p-3 text-sm text-[var(--color-text-primary)]" role="status">
          {dispatchWarning}
        </p>
      )}

      {job.status === 'failed' && (job.error_code || job.error_message) && (
        <div className="flex gap-2 rounded-lg border border-[var(--color-danger)] p-3 text-sm text-[var(--color-text-primary)]" role="alert">
          <AlertCircle aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-danger)]" />
          <div>
            {job.error_code && <p className="font-semibold">{job.error_code}</p>}
            {job.error_message && <p>{job.error_message}</p>}
          </div>
        </div>
      )}

      {connectionError && (
        <div className="flex flex-col gap-2 rounded-lg border border-[var(--color-danger)] p-3 text-sm text-[var(--color-text-primary)] sm:flex-row sm:items-center sm:justify-between" role="alert">
          <span>{connectionError}</span>
          <button type="button" onClick={onReconnect} disabled={actionPending}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-[var(--color-border)] px-3 font-semibold disabled:cursor-not-allowed disabled:opacity-60">
            <RefreshCw aria-hidden="true" className="h-4 w-4" /> Reconnect
          </button>
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        {isActive && (
          <button type="button" onClick={onCancel} disabled={actionPending || job.cancel_requested}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-[var(--color-border)] px-3 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
            aria-label={job.cancel_requested ? 'Cancellation requested' : 'Cancel solve run'}>
            <Square aria-hidden="true" className="h-4 w-4" />
            {job.cancel_requested ? 'Cancellation requested' : 'Cancel run'}
          </button>
        )}
        {canRetry && (
          <button type="button" onClick={onRetry} disabled={actionPending}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[var(--color-primary)] px-3 text-sm font-semibold text-[var(--color-on-primary)] disabled:cursor-not-allowed disabled:opacity-60 cursor-pointer">
            <RefreshCw aria-hidden="true" className="h-4 w-4" /> Retry run
          </button>
        )}
        {onDismiss && !isActive && (
          <button type="button" onClick={onDismiss} disabled={actionPending}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-[var(--color-border)] px-3 text-sm font-semibold text-[var(--color-text-primary)] hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
            aria-label="Dismiss and clear run status">
            <X aria-hidden="true" className="h-4 w-4" /> Dismiss / Clear
          </button>
        )}
      </div>
    </section>
  );
}
