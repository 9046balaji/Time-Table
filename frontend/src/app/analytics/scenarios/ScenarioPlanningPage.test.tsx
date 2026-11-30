import '@testing-library/jest-dom/vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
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
    versionsMock.mockResolvedValue({ data: [{ id: 12, version_label: 'V12', is_current: true }] });
    roomsMock.mockResolvedValue({ data: [{ id: 5, code: 'NB605', capacity: 60, room_type: 'classroom', is_available: true }] });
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
