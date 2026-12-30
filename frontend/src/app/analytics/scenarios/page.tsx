'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import Link from 'next/link';
import { MotionConfig, motion, useReducedMotion } from 'motion/react';
import { AlertCircle, ArrowRight, CheckCircle2, CircleHelp, LoaderCircle, Play, StopCircle } from 'lucide-react';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { authenticatedFetch } from '@/lib/auth';
import { getActiveVersion, saveActiveVersion } from '@/lib/persistence';
import type { Room, TimetableVersionInfo } from '@/lib/types';

type ScenarioJob = {
  run_id: string;
  status: string;
  dispatch_warning?: string | null;
  evidence?: ScenarioEvidence | null;
  error_message?: string | null;
  baseline_version_id?: number;
};

type ScenarioEvidence = {
  candidate_status: string;
  validation_status: string;
  persistence_status: string;
  publishable: boolean;
  baseline_version_id: number;
  validation: { baseline_hard_violations: number; candidate_hard_violations: number; unresolved_target_entries: number };
  baseline_metrics: { entry_count: number; hard_violations: number };
  candidate_metrics: { entry_count: number; hard_violations: number };
  diff: { target_entries: number; relocated_entries: number; unresolved_entries: number; moves: Array<{ entry_id: number; section: string; subject: string; from_room: string; to_room: string; from_day: string; from_period: number; to_day: string; to_period: number }> };
  solver: { algorithm: string; runtime_seconds: number; reported_status: string };
};

const terminal = new Set(['what_if_complete', 'failed', 'cancelled']);

async function readResponse<T>(response: Response): Promise<T> {
  const body: unknown = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof body === 'object' && body !== null && 'detail' in body
      ? String((body as { detail: unknown }).detail)
      : `Request failed (${response.status})`;
    throw new Error(detail);
  }
  return body as T;
}

function responseArray(response: unknown, resource: string): unknown[] {
  const data = typeof response === 'object' && response !== null
    ? (response as Record<string, unknown>).data
    : undefined;
  if (!Array.isArray(data)) {
    throw new Error(`The ${resource} response was not a list.`);
  }
  return data;
}

function isTimetableVersion(value: unknown): value is TimetableVersionInfo {
  if (typeof value !== 'object' || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return Number.isSafeInteger(candidate.id)
    && Number(candidate.id) > 0
    && typeof candidate.version_label === 'string'
    && (candidate.is_current === undefined || typeof candidate.is_current === 'boolean')
    && (candidate.is_active === undefined || typeof candidate.is_active === 'boolean');
}

function isUsableRoom(value: unknown): value is Room {
  if (typeof value !== 'object' || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return Number.isSafeInteger(candidate.id)
    && Number(candidate.id) > 0
    && typeof candidate.code === 'string'
    && candidate.code.trim().length > 0
    && typeof candidate.capacity === 'number'
    && Number.isFinite(candidate.capacity)
    && candidate.capacity > 0
    && (candidate.room_type === undefined || candidate.room_type === null || typeof candidate.room_type === 'string')
    && (candidate.is_available === undefined || typeof candidate.is_available === 'boolean');
}

function errorMessage(reason: unknown, fallback: string): string {
  return reason instanceof Error ? reason.message : fallback;
}

export default function ScenarioPlanningPage() {
  const [versions, setVersions] = useState<TimetableVersionInfo[]>([]);
  const [rooms, setRooms] = useState<Room[]>([]);
  const [versionId, setVersionId] = useState('');
  const [roomId, setRoomId] = useState('');
  const [scenarioName, setScenarioName] = useState('Room availability review');
  const [job, setJob] = useState<ScenarioJob | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [versionsLoading, setVersionsLoading] = useState(true);
  const [versionsError, setVersionsError] = useState('');
  const [roomsLoading, setRoomsLoading] = useState(true);
  const [roomsError, setRoomsError] = useState('');
  const referenceGeneration = useRef({ versions: 0, rooms: 0 });
  const pollRef = useRef(false);
  const reduceMotion = useReducedMotion();

  const loadVersions = useCallback(async () => {
    const generation = ++referenceGeneration.current.versions;
    setVersionsLoading(true);
    setVersionsError('');
    try {
      const response = await timetableApi.getVersions();
      if (generation !== referenceGeneration.current.versions) return;
      const records = responseArray(response, 'timetable versions');
      const availableVersions = records.filter(isTimetableVersion);
      if (records.length > 0 && availableVersions.length === 0) {
        throw new Error('The timetable versions response contained no valid version IDs.');
      }
      setVersions(availableVersions);
      if (availableVersions.length < records.length) {
        setVersionsError('Some timetable version records were skipped because their ID or label was invalid.');
      }
      const savedVersion = getActiveVersion('');
      setVersionId((currentId) => {
        const current = availableVersions.find((version) => String(version.id) === currentId);
        const saved = savedVersion
          ? availableVersions.find((version) => String(version.id) === String(savedVersion))
          : undefined;
        const preferred = current || saved || availableVersions.find((version) => version.is_current) || availableVersions[0];
        return preferred ? String(preferred.id) : '';
      });
    } catch (reason: unknown) {
      if (generation === referenceGeneration.current.versions) {
        setVersionsError(errorMessage(reason, 'Could not load timetable versions.'));
      }
    } finally {
      if (generation === referenceGeneration.current.versions) setVersionsLoading(false);
    }
  }, []);

  const loadRooms = useCallback(async () => {
    const generation = ++referenceGeneration.current.rooms;
    setRoomsLoading(true);
    setRoomsError('');
    try {
      const response = await timetableApi.getRooms();
      if (generation !== referenceGeneration.current.rooms) return;
      const records = responseArray(response, 'rooms');
      const validRooms = records.filter(isUsableRoom);
      if (records.length > 0 && validRooms.length === 0) {
        throw new Error('The rooms response contained no valid room records.');
      }
      const availableRooms = validRooms.filter((room) => room.is_available !== false);
      setRooms(availableRooms);
      if (validRooms.length < records.length) {
        setRoomsError('Some room records were skipped because their ID, code, capacity, or status was invalid.');
      }
      setRoomId((currentId) => availableRooms.some((room) => String(room.id) === currentId) ? currentId : '');
    } catch (reason: unknown) {
      if (generation === referenceGeneration.current.rooms) {
        setRoomsError(errorMessage(reason, 'Could not load rooms.'));
      }
    } finally {
      if (generation === referenceGeneration.current.rooms) setRoomsLoading(false);
    }
  }, []);

  useEffect(() => {
    const genRef = referenceGeneration.current;
    void loadVersions();
    void loadRooms();
    return () => {
      genRef.versions += 1;
      genRef.rooms += 1;
    };
  }, [loadRooms, loadVersions]);

  const poll = useCallback(async (runId: string) => {
    pollRef.current = true;
    while (pollRef.current) {
      try {
        const response = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/scenario/jobs/${encodeURIComponent(runId)}`);
        const next = await readResponse<ScenarioJob>(response);
        setJob(next);
        if (terminal.has(next.status)) break;
      } catch (reason: unknown) {
        setError(reason instanceof Error ? reason.message : 'Could not read scenario progress.');
        break;
      }
      await new Promise((resolve) => window.setTimeout(resolve, 1800));
    }
    pollRef.current = false;
  }, []);

  useEffect(() => () => { pollRef.current = false; }, []);

  const selectedRoom = useMemo(() => rooms.find((room) => String(room.id) === roomId), [rooms, roomId]);
  const canStart = Boolean(versionId && selectedRoom && !busy && (!job || terminal.has(job.status)));

  const startScenario = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!canStart) return;
    setBusy(true);
    setError('');
    setJob(null);
    const idempotencyKey = globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(16).slice(2)}`;
    try {
      const response = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/scenario/simulate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Idempotency-Key': idempotencyKey },
        body: JSON.stringify({
          scenario_name: scenarioName.trim(),
          baseline_version_id: Number(versionId),
          disruption: { kind: 'room_unavailable', target_id: Number(roomId) },
        }),
      });
      const created = await readResponse<ScenarioJob>(response);
      setJob(created);
      void poll(created.run_id);
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : 'Could not start the scenario.');
    } finally {
      setBusy(false);
    }
  };

  const cancelScenario = async () => {
    if (!job) return;
    try {
      const response = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/solve/jobs/${encodeURIComponent(job.run_id)}/cancel`, { method: 'POST' });
      setJob(await readResponse<ScenarioJob>(response));
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : 'Could not cancel the scenario.');
    }
  };

  const inProgress = job !== null && !terminal.has(job.status);
  const evidencePassed = job?.evidence?.validation_status === 'PASS';

  return (
    <MotionConfig reducedMotion="user">
      <main className="mx-auto w-full max-w-6xl px-4 py-8 text-[#0d253d] dark:text-[#f7f8f8] sm:px-6 lg:px-8">
        <motion.header initial={reduceMotion ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.24 }} className="mb-7">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-primary">Institutional analytics</p>
          <h1 className="mt-2 text-3xl font-bold tracking-tight">What-if scenario</h1>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-[#475569] dark:text-[#8a8f98]">
            Evaluate one room outage against a saved timetable. The solver runs asynchronously; results are advisory and never publish or edit the baseline.
          </p>
          <Link href="/analytics?tab=overview" className="mt-3 inline-flex min-h-8 items-center rounded-md text-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">Return to Analytics Observatory</Link>
        </motion.header>

        <div className="grid gap-6 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
          <section className="rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] bg-card p-5 shadow-sm" aria-labelledby="scenario-form-title">
            <div className="mb-5 flex items-start gap-3">
              <div className="rounded-xl bg-primary/10 p-2 text-primary"><CircleHelp aria-hidden="true" size={19} /></div>
              <div><h2 id="scenario-form-title" className="font-semibold">Configure a scenario</h2><p className="mt-1 text-xs text-[#475569] dark:text-[#8a8f98]">Only room availability is supported in this run.</p></div>
            </div>
            <form className="space-y-4" onSubmit={startScenario}>
              <div>
                <label htmlFor="scenario-name" className="mb-1.5 block text-sm font-medium">Scenario name</label>
                <input id="scenario-name" value={scenarioName} maxLength={100} onChange={(event) => setScenarioName(event.target.value)} required className="min-h-10 w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary" />
              </div>
              <div>
                <label htmlFor="scenario-version" className="mb-1.5 block text-sm font-medium">Baseline timetable</label>
                <select
                  id="scenario-version"
                  value={versionId}
                  disabled={versionsLoading && versions.length === 0}
                  onChange={(event) => {
                    const nextVal = event.target.value;
                    setVersionId(nextVal);
                    const picked = versions.find((v) => String(v.id) === String(nextVal));
                    if (picked) {
                      saveActiveVersion(picked.id, '', picked.version_label || `Version ${picked.id}`, picked.created_at_ist || undefined);
                    }
                  }}
                  required
                  className="min-h-10 w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
                >
                  <option value="">Select a version</option>
                  {versions.map((version) => <option key={version.id} value={version.id}>{version.version_label}{version.is_current ? ' · Current' : ''}</option>)}
                </select>
                {versionsLoading && <p role="status" className="mt-1 text-xs text-[#475569] dark:text-[#8a8f98]">{versions.length === 0 ? 'Loading timetable versions…' : 'Refreshing timetable versions…'}</p>}
                {versionsError && <div className="mt-2 flex items-start justify-between gap-3 rounded-lg border border-destructive/30 bg-destructive/5 p-2 text-xs text-destructive" role="alert"><span>{versionsError}</span><button type="button" onClick={() => void loadVersions()} disabled={versionsLoading} className="shrink-0 font-semibold underline underline-offset-2 disabled:opacity-50">{versionsLoading ? 'Retrying…' : 'Retry versions'}</button></div>}
                {!versionsLoading && !versionsError && versions.length === 0 && <p role="status" className="mt-1 text-xs text-[#475569] dark:text-[#8a8f98]">No valid timetable versions are available.</p>}
              </div>
              <div>
                <label htmlFor="scenario-room" className="mb-1.5 block text-sm font-medium">Room to mark unavailable</label>
                <select id="scenario-room" value={roomId} onChange={(event) => setRoomId(event.target.value)} required disabled={roomsLoading && rooms.length === 0} className="min-h-10 w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-60">
                  <option value="">Select a room</option>
                  {rooms.map((room) => <option key={room.id} value={room.id}>{room.code} · {room.room_type ?? 'Room'} · {room.capacity} seats</option>)}
                </select>
                {roomsLoading && <p role="status" className="mt-1 text-xs text-[#475569] dark:text-[#8a8f98]">{rooms.length === 0 ? 'Loading rooms…' : 'Refreshing rooms…'}</p>}
                {roomsError && <div className="mt-2 flex items-start justify-between gap-3 rounded-lg border border-destructive/30 bg-destructive/5 p-2 text-xs text-destructive" role="alert"><span>{roomsError}</span><button type="button" onClick={() => void loadRooms()} disabled={roomsLoading} className="shrink-0 font-semibold underline underline-offset-2 disabled:opacity-50">{roomsLoading ? 'Retrying…' : 'Retry rooms'}</button></div>}
                {!roomsLoading && !roomsError && rooms.length === 0 && <p role="status" className="mt-1 text-xs text-[#475569] dark:text-[#8a8f98]">No available rooms are configured.</p>}
              </div>
              <div className="rounded-lg border border-[#e3e8ee] dark:border-[#23252a]-subtle bg-[#f6f9fc] dark:bg-[#141516]/40 p-3 text-xs leading-5 text-[#475569] dark:text-[#8a8f98]">
                Faculty replacements and arbitrary constraint changes are not enabled. The selected version and its records remain unchanged.
              </div>
              <button type="submit" disabled={!canStart} className="inline-flex min-h-10 w-full items-center justify-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground transition hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50">
                {busy ? <LoaderCircle className="animate-spin motion-reduce:animate-none" size={17} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
                Run room outage analysis
              </button>
            </form>
          </section>

          <section className="min-h-64 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] bg-card p-5 shadow-sm" aria-labelledby="scenario-result-title">
            <div className="flex items-center justify-between gap-3">
              <div><h2 id="scenario-result-title" className="font-semibold">Run status and comparison</h2><p className="mt-1 text-xs text-[#475569] dark:text-[#8a8f98]">Metrics appear only after a completed solver run.</p></div>
              {inProgress && <button onClick={cancelScenario} className="inline-flex min-h-9 items-center gap-2 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] px-3 text-xs font-medium hover:bg-[#f6f9fc] dark:bg-[#141516] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"><StopCircle size={15} aria-hidden="true" />Cancel</button>}
            </div>

            {error && <div role="alert" className="mt-5 flex gap-2 rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive"><AlertCircle size={17} aria-hidden="true" /><span>{error}</span></div>}
            {!job && !error && <div className="mt-8 rounded-xl border border-dashed border-[#e3e8ee] dark:border-[#23252a] p-6 text-center text-sm text-[#475569] dark:text-[#8a8f98]">Choose a saved version and room, then start a run to see measured results.</div>}
            {job && <div role="status" aria-live="polite" className="mt-5">
              <div className="flex items-center gap-2 text-sm font-semibold">
                {inProgress ? <LoaderCircle className="animate-spin motion-reduce:animate-none text-primary" size={17} aria-hidden="true" /> : evidencePassed ? <CheckCircle2 className="text-primary" size={17} aria-hidden="true" /> : <AlertCircle className="text-destructive" size={17} aria-hidden="true" />}
                <span>{inProgress ? `Scenario ${job.status}` : `Scenario ${job.status}`}</span>
                <ArrowRight size={14} className="text-[#475569] dark:text-[#8a8f98]" aria-hidden="true" />
                <code className="font-mono text-xs text-[#475569] dark:text-[#8a8f98]">{job.run_id.slice(0, 8)}</code>
              </div>
              {job.dispatch_warning && <p className="mt-3 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3 text-xs text-[#475569] dark:text-[#8a8f98]">{job.dispatch_warning}</p>}
              {job.error_message && <p className="mt-3 text-sm text-destructive">{job.error_message}</p>}
              {job.evidence && <motion.div initial={reduceMotion ? false : { opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="mt-5 space-y-4">
                <div className={`rounded-xl border p-4 ${job.evidence.validation_status === 'PASS' ? 'border-primary/30 bg-primary/5' : 'border-destructive/30 bg-destructive/5'}`}>
                  <p className="text-sm font-semibold">{job.evidence.candidate_status === 'VALIDATED' ? 'Candidate passed ConflictChecker validation' : 'Candidate rejected by validation'}</p>
                  <p className="mt-1 text-xs text-[#475569] dark:text-[#8a8f98]">Baseline version {job.evidence.baseline_version_id} · unpublished · persistence not attempted</p>
                </div>
                <dl className="grid grid-cols-2 gap-3">
                  <div className="rounded-lg border border-[#e3e8ee] dark:border-[#23252a] p-3"><dt className="text-xs text-[#475569] dark:text-[#8a8f98]">Baseline hard violations</dt><dd className="mt-1 text-xl font-bold tabular-nums">{job.evidence.baseline_metrics.hard_violations}</dd></div>
                  <div className="rounded-lg border border-[#e3e8ee] dark:border-[#23252a] p-3"><dt className="text-xs text-[#475569] dark:text-[#8a8f98]">Candidate hard violations</dt><dd className="mt-1 text-xl font-bold tabular-nums">{job.evidence.candidate_metrics.hard_violations}</dd></div>
                  <div className="rounded-lg border border-[#e3e8ee] dark:border-[#23252a] p-3"><dt className="text-xs text-[#475569] dark:text-[#8a8f98]">Affected room entries</dt><dd className="mt-1 text-xl font-bold tabular-nums">{job.evidence.diff.target_entries}</dd></div>
                  <div className="rounded-lg border border-[#e3e8ee] dark:border-[#23252a] p-3"><dt className="text-xs text-[#475569] dark:text-[#8a8f98]">Moved / unresolved</dt><dd className="mt-1 text-xl font-bold tabular-nums">{job.evidence.diff.relocated_entries} / {job.evidence.diff.unresolved_entries}</dd></div>
                </dl>
                {job.evidence.diff.moves.length > 0 && <div className="overflow-x-auto rounded-lg border border-[#e3e8ee] dark:border-[#23252a]"><table className="w-full text-left text-xs"><thead className="bg-[#f6f9fc] dark:bg-[#141516]/60 text-[#475569] dark:text-[#8a8f98]"><tr><th className="px-3 py-2 font-medium">Section / subject</th><th className="px-3 py-2 font-medium">Move</th></tr></thead><tbody>{job.evidence.diff.moves.map((move) => <tr key={move.entry_id} className="border-t border-[#e3e8ee] dark:border-[#23252a]"><td className="px-3 py-2">{move.section} · {move.subject}</td><td className="px-3 py-2">{move.from_room} → {move.to_room}, {move.from_day} P{move.from_period} → {move.to_day} P{move.to_period}</td></tr>)}</tbody></table></div>}
                <p className="text-xs text-[#475569] dark:text-[#8a8f98]">Solver: {job.evidence.solver.algorithm} · {job.evidence.solver.runtime_seconds.toFixed(3)} s. ConflictChecker evaluates detectable hard rules; curriculum-demand and policy-ledger checks are not recomputed here. Counts are rule-level and may not be deduplicated.</p>
              </motion.div>}
            </div>}
          </section>
        </div>
      </main>
    </MotionConfig>
  );
}
