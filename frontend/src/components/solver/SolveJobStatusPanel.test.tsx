import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { SolveJobSnapshot } from '@/lib/types';
import { SolveJobStatusPanel } from '@/components/solver/SolveJobStatusPanel';

const queuedJob: SolveJobSnapshot = {
  run_id: 'run-p07-test',
  institution_id: 7,
  request_kind: 'wizard',
  status: 'queued',
  input_sha256: 'input-hash',
  policy_sha256: 'policy-hash',
  source_sha256: 'source-hash',
  policy_snapshot_status: 'CAPTURED_NOT_COMPILED',
  event_sequence: 1,
  attempt_count: 0,
  max_attempts: 3,
  cancel_requested: false,
  solver_run_id: null,
  committed_version_id: null,
  outcome: null,
  error_code: null,
  error_message: null,
  created_at: '2026-11-16T10:00:00Z',
  started_at: null,
  completed_at: null,
};

function renderPanel(job: SolveJobSnapshot, callbacks = {
  onCancel: vi.fn(),
  onRetry: vi.fn(),
  onReconnect: vi.fn(),
}) {
  return render(<SolveJobStatusPanel
    job={job}
    events={[]}
    dispatchWarning={null}
    connectionError={null}
    actionPending={false}
    canRetry={false}
    {...callbacks}
  />);
}

describe('SolveJobStatusPanel', () => {
  it('shows queued status and cancellation without invented progress values', () => {
    const callbacks = { onCancel: vi.fn(), onRetry: vi.fn(), onReconnect: vi.fn() };
    renderPanel(queuedJob, callbacks);

    expect(screen.getByRole('status')).toHaveTextContent('Waiting for a worker');
    expect(screen.getByText('Attempt 0 of 3')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cancel solve run' })).toBeInTheDocument();
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
    expect(screen.queryByText(/%/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel solve run' }));
    expect(callbacks.onCancel).toHaveBeenCalledOnce();
  });

  it('keeps draft and published distinct and exposes retry only when allowed', () => {
    const draft = { ...queuedJob, status: 'draft' as const };
    const { rerender } = renderPanel(draft);
    expect(screen.getByRole('status')).toHaveTextContent('does not mean it was published');
    expect(screen.queryByRole('button', { name: 'Retry run' })).not.toBeInTheDocument();

    const failed = { ...queuedJob, status: 'failed' as const, error_code: 'SOURCE_REJECTED' };
    rerender(<SolveJobStatusPanel job={failed} events={[]} dispatchWarning={null}
      connectionError={null} actionPending={false} canRetry
      onCancel={vi.fn()} onRetry={vi.fn()} onReconnect={vi.fn()} />);
    expect(screen.getByText('SOURCE_REJECTED')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Retry run' })).toBeInTheDocument();
  });
});
