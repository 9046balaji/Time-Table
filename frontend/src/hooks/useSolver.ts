'use client';

import { useCallback, useState } from 'react';
import axios from 'axios';
import { useSolveJob, createSolveIdempotencyKey } from '@/hooks/useSolveJob';
import { timetableApi } from '@/lib/api';
import { SolveJobEvent, SolveJobSnapshot, SolveJobStatus } from '@/lib/types';

export interface SolverProgressState {
  isSolving: boolean;
  isComplete: boolean;
  runId: string | null;
  status: SolveJobStatus | null;
  job: SolveJobSnapshot | null;
  events: SolveJobEvent[];
  dispatchWarning: string | null;
  connectionError: string | null;
  actionPending: boolean;
  isRestoring: boolean;
  isSubmitting: boolean;
  isConnecting: boolean;
  canRetry: boolean;
  error: string | null;
}

function describeSubmissionError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const data: unknown = error.response?.data;
    if (data && typeof data === 'object') {
      const detail = (data as Record<string, unknown>).detail;
      if (typeof detail === 'string') return detail;
    }
    if (error.message) return error.message;
  }
  return 'Could not submit the solve request.';
}

export function useSolver() {
  const solveJob = useSolveJob('vfstr_schedule_solve_job_id');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const startSolver = useCallback(async (
    algorithm: string,
    academicYearId: number,
    shiftCode: string,
  ) => {
    if (!Number.isInteger(academicYearId) || Number(academicYearId) < 1 || !shiftCode?.trim()) {
      setError('Select an academic year and shift before starting a solve run.');
      return;
    }
    if (isSubmitting) return;
    setIsSubmitting(true);
    setError(null);
    try {
      const response = await timetableApi.startSolveJob(
        { algorithm, academic_year_id: academicYearId, shift_code: shiftCode.trim().toUpperCase() },
        createSolveIdempotencyKey(),
      );
      solveJob.track(response.data);
    } catch (submissionError: unknown) {
      setError(describeSubmissionError(submissionError));
    } finally {
      setIsSubmitting(false);
    }
  }, [isSubmitting, solveJob.track]);

  const isSolving = solveJob.isActive;
  const isComplete = solveJob.job !== null
    && ['draft', 'published', 'failed', 'cancelled'].includes(solveJob.job.status);

  return {
    state: {
      isSolving,
      isComplete,
      runId: solveJob.runId,
      status: solveJob.job?.status ?? null,
      job: solveJob.job,
      events: solveJob.events,
      dispatchWarning: solveJob.dispatchWarning,
      connectionError: solveJob.connectionError,
      actionPending: solveJob.actionPending,
      isRestoring: solveJob.isRestoring,
      isSubmitting,
      isConnecting: solveJob.runId !== null && solveJob.job === null,
      canRetry: solveJob.canRetry,
      error,
    } satisfies SolverProgressState,
    startSolver,
    cancelSolver: solveJob.cancel,
    retrySolver: solveJob.retry,
    reconnectSolver: solveJob.refresh,
  };
}
