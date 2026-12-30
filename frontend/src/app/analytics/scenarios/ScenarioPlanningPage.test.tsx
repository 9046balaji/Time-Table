import '@testing-library/jest-dom/vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { StrictMode } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import ScenarioPlanningPage from './page';

const { fetchMock, versionsMock, roomsMock } = vi.hoisted(() => ({
  fetchMock: vi.fn(),
  versionsMock: vi.fn(),
  roomsMock: vi.fn(),
}));

vi.mock('@/lib/auth', () => ({ authenticatedFetch: fetchMock }));
vi.mock('@/lib/api', () => ({
  getApiBaseUrl: () => 'http://test',
  timetableApi: { getVersions: versionsMock, getRooms: roomsMock },
}));

describe('what-if scenario planning page', () => {
  beforeEach(() => {
    fetchMock.mockReset();
    versionsMock.mockReset();
    roomsMock.mockReset();
    versionsMock.mockResolvedValue({ data: [{ id: 12, version_label: 'V12', is_current: true }] });
    roomsMock.mockResolvedValue({ data: [{ id: 5, code: 'NB605', capacity: 60, room_type: 'classroom', is_available: true }] });
  });

  it('keeps versions available when rooms fail and retries only the rooms request', async () => {
    roomsMock.mockRejectedValueOnce(new Error('Rooms are temporarily unavailable.'));
    render(<ScenarioPlanningPage />);

    await screen.findByRole('option', { name: 'V12 · Current' });
    expect(await screen.findByRole('alert')).toHaveTextContent('Rooms are temporarily unavailable.');
    fireEvent.click(screen.getByRole('button', { name: 'Retry rooms' }));

    await screen.findByRole('option', { name: 'NB605 · classroom · 60 seats' });
    expect(versionsMock).toHaveBeenCalledTimes(1);
    expect(roomsMock).toHaveBeenCalledTimes(2);
  });

  it('reports a malformed versions envelope without blocking room data and retries versions independently', async () => {
    versionsMock.mockResolvedValueOnce({ data: { items: [{ id: 12, version_label: 'V12' }] } });
    render(<ScenarioPlanningPage />);

    expect(await screen.findByRole('alert')).toHaveTextContent('timetable versions response was not a list');
    await screen.findByRole('option', { name: 'NB605 · classroom · 60 seats' });
    fireEvent.click(screen.getByRole('button', { name: 'Retry versions' }));

    await screen.findByRole('option', { name: 'V12 · Current' });
    expect(roomsMock).toHaveBeenCalledTimes(1);
    expect(versionsMock).toHaveBeenCalledTimes(2);
  });

  it('rejects malformed room records without blocking valid versions', async () => {
    roomsMock.mockResolvedValueOnce({ data: [{ id: 5, code: 'NB605', capacity: '60', room_type: 'classroom' }] });
    render(<ScenarioPlanningPage />);

    await screen.findByRole('option', { name: 'V12 · Current' });
    expect(await screen.findByRole('alert')).toHaveTextContent('no valid room records');
    expect(screen.queryByRole('option', { name: 'NB605 · classroom · 60 seats' })).not.toBeInTheDocument();
  });

  it('skips invalid version IDs and falls back to a valid current version', async () => {
    versionsMock.mockResolvedValueOnce({ data: [
      { id: 0, version_label: 'V0' },
      { id: '22', version_label: 'V22 string id' },
      { id: 22, version_label: 'V22', is_current: true },
    ] });
    render(<ScenarioPlanningPage />);

    expect(await screen.findByRole('option', { name: 'V22 · Current' })).toBeInTheDocument();
    expect(screen.getByLabelText('Baseline timetable')).toHaveValue('22');
    expect(screen.getByRole('alert')).toHaveTextContent('Some timetable version records were skipped');
  });

  it('ignores an older versions response after a newer generation has loaded', async () => {
    let resolveStale: ((value: unknown) => void) | undefined;
    versionsMock
      .mockImplementationOnce(() => new Promise<unknown>((resolve) => { resolveStale = resolve; }))
      .mockResolvedValueOnce({ data: [{ id: 22, version_label: 'V22', is_current: true }] });

    render(<StrictMode><ScenarioPlanningPage /></StrictMode>);
    await screen.findByRole('option', { name: 'V22 · Current' });
    expect(resolveStale).toBeDefined();

    await act(async () => {
      resolveStale?.({ data: [{ id: 11, version_label: 'Stale V11', is_current: true }] });
      await Promise.resolve();
    });

    expect(screen.getByLabelText('Baseline timetable')).toHaveValue('22');
    expect(screen.queryByRole('option', { name: 'Stale V11 · Current' })).not.toBeInTheDocument();
  });

  it('submits a room-only idempotent request and renders measured completed evidence', async () => {
    fetchMock.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/scenario/simulate')) {
        expect(new Headers(init?.headers).get('Idempotency-Key')).toBeTruthy();
        expect(JSON.parse(String(init?.body))).toEqual({
          scenario_name: 'Room availability review',
          baseline_version_id: 12,
          disruption: { kind: 'room_unavailable', target_id: 5 },
        });
        return new Response(JSON.stringify({ run_id: 'scenario-job-1', status: 'queued' }), { status: 202 });
      }
      return new Response(JSON.stringify({
        run_id: 'scenario-job-1', status: 'what_if_complete',
        evidence: {
          candidate_status: 'VALIDATED', validation_status: 'PASS', persistence_status: 'NOT_ATTEMPTED',
          publishable: false, baseline_version_id: 12,
          validation: { baseline_hard_violations: 0, candidate_hard_violations: 0, unresolved_target_entries: 0 },
          baseline_metrics: { entry_count: 1, hard_violations: 0 },
          candidate_metrics: { entry_count: 1, hard_violations: 0 },
          diff: { target_entries: 1, relocated_entries: 1, unresolved_entries: 0, moves: [] },
          solver: { algorithm: 'CPSATSolver.solve_local_repair', runtime_seconds: 0.02, reported_status: 'OPTIMAL' },
        },
      }), { status: 200 });
    });

    render(<ScenarioPlanningPage />);
    await screen.findByRole('option', { name: 'V12 · Current' });
    await screen.findByRole('option', { name: 'NB605 · classroom · 60 seats' });
    fireEvent.change(screen.getByLabelText('Baseline timetable'), { target: { value: '12' } });
    fireEvent.change(screen.getByLabelText('Room to mark unavailable'), { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: /run room outage analysis/i }));

    expect(await screen.findByText('Candidate passed ConflictChecker validation')).toBeInTheDocument();
    expect(screen.getByText('Baseline hard violations')).toBeInTheDocument();
    expect(screen.getByText(/Baseline version 12.*unpublished.*persistence not attempted/)).toBeInTheDocument();
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  });

  it('keeps a completed run in the rejected visual state when validation fails', async () => {
    fetchMock.mockImplementation(async (input: RequestInfo | URL) => {
      if (String(input).endsWith('/scenario/simulate')) {
        return new Response(JSON.stringify({ run_id: 'scenario-job-rejected', status: 'queued' }), { status: 202 });
      }
      return new Response(JSON.stringify({
        run_id: 'scenario-job-rejected', status: 'what_if_complete',
        evidence: { candidate_status: 'REJECTED', validation_status: 'FAIL', persistence_status: 'NOT_ATTEMPTED', publishable: false,
          baseline_version_id: 12, validation: { baseline_hard_violations: 0, candidate_hard_violations: 1, unresolved_target_entries: 0 },
          baseline_metrics: { entry_count: 1, hard_violations: 0 }, candidate_metrics: { entry_count: 1, hard_violations: 1 },
          diff: { target_entries: 1, relocated_entries: 1, unresolved_entries: 0, moves: [] },
          solver: { algorithm: 'CPSATSolver.solve_local_repair', runtime_seconds: 0.02, reported_status: 'OPTIMAL' } },
      }), { status: 200 });
    });

    render(<ScenarioPlanningPage />);
    await screen.findByRole('option', { name: 'V12 · Current' });
    fireEvent.change(screen.getByLabelText('Baseline timetable'), { target: { value: '12' } });
    fireEvent.change(screen.getByLabelText('Room to mark unavailable'), { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: /run room outage analysis/i }));

    expect(await screen.findByText('Candidate rejected by validation')).toBeInTheDocument();
    expect(screen.queryByText('Candidate passed ConflictChecker validation')).not.toBeInTheDocument();
  });
});
