'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { timetableApi } from '@/lib/api';
import { SolveJobEvent, SolveJobSnapshot } from '@/lib/types';

const TERMINAL_STATES = new Set<SolveJobSnapshot['status']>([
  'draft', 'published', 'failed', 'cancelled',
]);

function errorStatus(error: unknown): number | undefined {
  return axios.isAxiosError(error) ? error.response?.status : undefined;
}

function errorMessage(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error)) {
    const detail: unknown = error.response?.data && typeof error.response.data === 'object'
      ? (error.response.data as Record<string, unknown>).detail
      : undefined;
    if (typeof detail === 'string') return detail;
    if (typeof error.message === 'string' && error.message) return error.message;
  }
  return fallback;
}

export function isValidRunId(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  const trimmed = value.trim();
  return trimmed.length > 0 && trimmed !== 'None' && trimmed !== 'undefined' && trimmed !== 'null';
}

export function createSolveIdempotencyKey(): string {
  return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function useSolveJob(storageKey: string) {
  const [runId, setRunId] = useState<string | null>(null);
  const [job, setJob] = useState<SolveJobSnapshot | null>(null);
  const [events, setEvents] = useState<SolveJobEvent[]>([]);
  const [dispatchWarning, setDispatchWarning] = useState<string | null>(null);
  const [connectionError, setConnectionError] = useState<string | null>(null);
  const [actionPending, setActionPending] = useState(false);
  const [isRestoring, setIsRestoring] = useState(true);
  const cursorRef = useRef(0);
  const activeRunIdRef = useRef<string | null>(null);
  const terminal = job !== null && TERMINAL_STATES.has(job.status);

  const connect = useCallback((nextRunId: string) => {
    if (!isValidRunId(nextRunId)) return;
    cursorRef.current = 0;
    activeRunIdRef.current = nextRunId;
    setEvents([]);
    setJob(null);
    setConnectionError(null);
    setDispatchWarning(null);
    setRunId(nextRunId);
    window.localStorage.setItem(storageKey, nextRunId);
  }, [storageKey]);

  const track = useCallback((snapshot: SolveJobSnapshot) => {
    if (!isValidRunId(snapshot?.run_id)) return;
    if (activeRunIdRef.current !== snapshot.run_id) {
      setEvents([]);
    }
    activeRunIdRef.current = snapshot.run_id;
    cursorRef.current = snapshot.event_sequence;
    setJob(snapshot);
    setDispatchWarning(snapshot.dispatch_warning ?? null);
    setConnectionError(null);
    setRunId(snapshot.run_id);
    window.localStorage.setItem(storageKey, snapshot.run_id);
  }, [storageKey]);

  const clear = useCallback(() => {
    window.localStorage.removeItem(storageKey);
    cursorRef.current = 0;
    activeRunIdRef.current = null;
    setRunId(null);
    setJob(null);
    setEvents([]);
    setDispatchWarning(null);
    setConnectionError(null);
    setActionPending(false);
  }, [storageKey]);

  useEffect(() => {
    const savedRunId = window.localStorage.getItem(storageKey);
    if (isValidRunId(savedRunId)) {
      activeRunIdRef.current = savedRunId;
      setRunId((current) => current ?? savedRunId);
    } else if (savedRunId) {
      window.localStorage.removeItem(storageKey);
    }
    setIsRestoring(false);
  }, [storageKey]);

  const refresh = useCallback(async () => {
    if (!isValidRunId(runId)) return;
    const requestedRunId = runId;
    try {
      const response = await timetableApi.getSolveJob(requestedRunId, cursorRef.current);
      if (activeRunIdRef.current !== requestedRunId) return;
      const detail = response.data;
      cursorRef.current = Math.max(cursorRef.current, detail.next_sequence);
      setJob(detail);
      setEvents((current) => {
        const bySequence = new Map(current.map((event) => [event.sequence, event]));
        for (const event of detail.events) bySequence.set(event.sequence, event);
        return [...bySequence.values()].sort((left, right) => left.sequence - right.sequence).slice(-12);
      });
      setConnectionError(null);
    } catch (error: unknown) {
      if (activeRunIdRef.current !== requestedRunId) return;
      if (errorStatus(error) === 404) {
        window.localStorage.removeItem(storageKey);
        setRunId(null);
        setJob(null);
        setEvents([]);
        setConnectionError('This solve run is unavailable for the current account.');
        return;
      }
      setConnectionError(errorMessage(error, 'Could not reconnect to this solve run.'));
    }
  }, [runId, storageKey]);

  useEffect(() => {
    if (!isValidRunId(runId) || terminal) return;
    let disposed = false;
    let inFlight = false;
    const poll = async () => {
      if (disposed || inFlight) return;
      inFlight = true;
      await refresh();
      inFlight = false;
    };
    void poll();
    const timer = window.setInterval(() => { void poll(); }, 2000);
    return () => {
      disposed = true;
      window.clearInterval(timer);
    };
  }, [runId, terminal, refresh]);

  const cancel = useCallback(async () => {
    if (!isValidRunId(runId)) return;
    const requestedRunId = runId;
    setActionPending(true);
    setConnectionError(null);
    try {
      const response = await timetableApi.cancelSolveJob(requestedRunId);
      if (activeRunIdRef.current !== requestedRunId) return;
      setJob(response.data);
    } catch (error: unknown) {
      if (activeRunIdRef.current !== requestedRunId) return;
      setConnectionError(errorMessage(error, 'Could not request cancellation.'));
    } finally {
      setActionPending(false);
    }
  }, [runId]);

  const retry = useCallback(async () => {
    if (!isValidRunId(runId)) return;
    const requestedRunId = runId;
    setActionPending(true);
    setConnectionError(null);
    try {
      const response = await timetableApi.retrySolveJob(requestedRunId);
      if (activeRunIdRef.current !== requestedRunId) return;
      track(response.data);
    } catch (error: unknown) {
      if (activeRunIdRef.current !== requestedRunId) return;
      setConnectionError(errorMessage(error, 'Could not retry this solve run.'));
    } finally {
      setActionPending(false);
    }
  }, [runId, track]);

  const isActive = job !== null && !TERMINAL_STATES.has(job.status);
  const canRetry = job?.status === 'failed' && job.attempt_count < job.max_attempts;

  return {
    runId,
    job,
    events,
    dispatchWarning,
    connectionError,
    actionPending,
    isRestoring,
    isActive,
    canRetry,
    connect,
    track,
    refresh,
    cancel,
    retry,
    clear,
  };
}
