import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useSolver } from '@/hooks/useSolver';
import { timetableApi } from '@/lib/api';

const { track } = vi.hoisted(() => ({ track: vi.fn() }));

vi.mock('@/hooks/useSolveJob', () => ({
  useSolveJob: () => ({
    isActive: false,
    job: null,
    runId: null,
    events: [],
    dispatchWarning: null,
    connectionError: null,
    actionPending: false,
    isRestoring: false,
    canRetry: false,
    track,
    cancel: vi.fn(),
    retry: vi.fn(),
    refresh: vi.fn(),
  }),
  createSolveIdempotencyKey: () => 'solve-idempotency-key',
}));

vi.mock('@/lib/api', () => ({
  timetableApi: {
    startSolveJob: vi.fn(),
  },
}));

describe('useSolver', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(timetableApi.startSolveJob).mockResolvedValue({ data: { job_id: 'run-1' } } as never);
  });

  it('sends academic year and normalized shift to the generic solve API', async () => {
    const { result } = renderHook(() => useSolver());

    await act(async () => {
      await result.current.startSolver('CP-SAT', 21, ' evening ');
    });

    expect(timetableApi.startSolveJob).toHaveBeenCalledWith(
      { algorithm: 'CP-SAT', academic_year_id: 21, shift_code: 'EVENING' },
      'solve-idempotency-key',
    );
    expect(track).toHaveBeenCalledWith({ job_id: 'run-1' });
  });
});
