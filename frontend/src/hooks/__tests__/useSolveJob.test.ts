import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { timetableApi } from '@/lib/api';
import { SolveJobSnapshot } from '@/lib/types';
import { useSolveJob } from '../useSolveJob';

vi.mock('@/lib/api', () => ({
  timetableApi: {
    getSolveJob: vi.fn(),
    cancelSolveJob: vi.fn(),
    retrySolveJob: vi.fn(),
  },
}));

function snapshot(runId: string): SolveJobSnapshot {
  return {
    run_id: runId,
    institution_id: 1,
    request_kind: 'wizard',
    status: 'running',
    input_sha256: 'input',
    policy_sha256: 'policy',
    source_sha256: 'source',
    policy_snapshot_status: 'ready',
    event_sequence: 1,
    attempt_count: 1,
    max_attempts: 2,
    cancel_requested: false,
    solver_run_id: 1,
    committed_version_id: null,
    outcome: null,
    error_code: null,
    error_message: null,
    created_at: '2026-11-16T00:00:00Z',
    started_at: null,
    completed_at: null,
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

describe('useSolveJob', () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.clearAllMocks();
  });

  it('clears prior-run events when tracking a different durable run', async () => {
    vi.mocked(timetableApi.getSolveJob).mockImplementation(() => new Promise(() => {}));
    const { result } = renderHook(() => useSolveJob('solve-job-test'));
    await waitFor(() => expect(result.current.isRestoring).toBe(false));

    act(() => {
      result.current.track(snapshot('run-one'));
    });
    expect(result.current.events).toEqual([]);

    act(() => {
      result.current.track(snapshot('run-two'));
    });

    expect(result.current.runId).toBe('run-two');
    expect(result.current.events).toEqual([]);
  });

  it('retains events when refreshing the same run', async () => {
    const { result } = renderHook(() => useSolveJob('solve-job-test'));
    await waitFor(() => expect(result.current.isRestoring).toBe(false));
    act(() => result.current.track(snapshot('run-one')));
    vi.mocked(timetableApi.getSolveJob).mockResolvedValue({
      data: {
        ...snapshot('run-one'),
        event_sequence: 2,
        next_sequence: 2,
        events: [{ sequence: 2, type: 'validating', status: 'validating', payload: {}, created_at: '2026-11-16T00:00:01Z' }],
      },
    } as never);

    await act(async () => result.current.refresh());

    expect(result.current.events.map((event) => event.sequence)).toEqual([2]);
  });

  it('ignores stale refresh, cancel, and retry responses after switching runs', async () => {
    const staleRefresh = deferred<never>();
    const staleCancel = deferred<{ data: SolveJobSnapshot }>();
    const staleRetry = deferred<{ data: SolveJobSnapshot }>();
    vi.mocked(timetableApi.getSolveJob).mockReturnValue(staleRefresh.promise as never);
    vi.mocked(timetableApi.cancelSolveJob).mockReturnValue(staleCancel.promise as never);
    vi.mocked(timetableApi.retrySolveJob).mockReturnValue(staleRetry.promise as never);

    const { result } = renderHook(() => useSolveJob('solve-job-test'));
    await waitFor(() => expect(result.current.isRestoring).toBe(false));
    act(() => result.current.track({ ...snapshot('run-one'), status: 'draft' }));

    let refreshRequest!: Promise<void>;
    let cancelRequest!: Promise<void>;
    let retryRequest!: Promise<void>;
    act(() => {
      refreshRequest = result.current.refresh();
      cancelRequest = result.current.cancel();
      retryRequest = result.current.retry();
    });
    act(() => result.current.track({ ...snapshot('run-two'), status: 'draft' }));

    staleCancel.resolve({ data: { ...snapshot('run-one'), status: 'cancelled' } });
    staleRetry.resolve({ data: { ...snapshot('run-one'), status: 'running' } });
    staleRefresh.reject(new Error('old run disconnected'));
    await act(async () => Promise.all([refreshRequest, cancelRequest, retryRequest]));

    expect(result.current.runId).toBe('run-two');
    expect(result.current.job?.run_id).toBe('run-two');
    expect(result.current.connectionError).toBeNull();
  });

  it('rejects invalid or "None" runId and prevents polling requests', async () => {
    window.localStorage.setItem('solve-job-test', 'None');
    const { result } = renderHook(() => useSolveJob('solve-job-test'));
    await waitFor(() => expect(result.current.isRestoring).toBe(false));

    expect(result.current.runId).toBeNull();
    expect(window.localStorage.getItem('solve-job-test')).toBeNull();

    act(() => {
      result.current.connect('None');
    });
    expect(result.current.runId).toBeNull();

    act(() => {
      result.current.connect('undefined');
    });
    expect(result.current.runId).toBeNull();

    await act(async () => {
      await result.current.refresh();
    });
    expect(timetableApi.getSolveJob).not.toHaveBeenCalled();
  });
});
