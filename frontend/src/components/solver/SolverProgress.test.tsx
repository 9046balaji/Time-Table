import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { SolverProgress } from '@/components/solver/SolverProgress';
import { SolverProgressState } from '@/hooks/useSolver';
import { timetableApi } from '@/lib/api';

vi.mock('@/lib/api', () => ({
  timetableApi: {
    getAcademicYears: vi.fn(),
    getCalendarShifts: vi.fn(),
  },
}));

const idleState: SolverProgressState = {
  isSolving: false,
  isComplete: false,
  runId: null,
  status: null,
  job: null,
  events: [],
  dispatchWarning: null,
  connectionError: null,
  actionPending: false,
  isRestoring: false,
  isSubmitting: false,
  isConnecting: false,
  canRetry: false,
  error: null,
};

const years = [
  { id: 20, year: 2026, semester: 1, label: '2026-27 Semester I', is_current: true },
  { id: 21, year: 2026, semester: 2, label: '2026-27 Semester II', is_current: false },
];

const morningEvening = [
  { id: 1, academic_year_id: 20, code: 'MORNING', name: 'Morning', start_time: '08:00', end_time: '13:00', is_default: true, is_active: true },
  { id: 2, academic_year_id: 20, code: 'EVENING', name: 'Evening', start_time: '14:00', end_time: '19:00', is_default: false, is_active: true },
];

describe('SolverProgress scope selection', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(timetableApi.getAcademicYears).mockResolvedValue({ data: years } as never);
    vi.mocked(timetableApi.getCalendarShifts).mockResolvedValue({ data: morningEvening } as never);
  });

  it('loads current academic year and its default shift, then submits the explicit scope', async () => {
    const onRunSolver = vi.fn();
    render(
      <SolverProgress
        state={idleState}
        onRunSolver={onRunSolver}
        onCancel={vi.fn()}
        onRetry={vi.fn()}
        onReconnect={vi.fn()}
      />,
    );

    await waitFor(() => expect(timetableApi.getCalendarShifts).toHaveBeenCalledWith(20));
    await screen.findByRole('option', { name: 'Morning (MORNING)' });
    expect(screen.getByLabelText('Academic year')).toHaveValue('20');
    expect(screen.getByLabelText('Shift')).toHaveValue('MORNING');

    fireEvent.change(screen.getByLabelText('Shift'), { target: { value: 'EVENING' } });
    fireEvent.click(screen.getByRole('button', { name: 'Start solve' }));

    expect(onRunSolver).toHaveBeenCalledWith('CP-SAT', 20, 'EVENING');
  });

  it('reloads shifts for the selected year before allowing a solve', async () => {
    const onRunSolver = vi.fn();
    vi.mocked(timetableApi.getCalendarShifts).mockImplementation(async (yearId?: number) => ({
      data: yearId === 21 ? [{ ...morningEvening[1], academic_year_id: 21, code: 'NIGHT', name: 'Night', is_default: true }] : morningEvening,
    } as never));
    render(
      <SolverProgress
        state={idleState}
        onRunSolver={onRunSolver}
        onCancel={vi.fn()}
        onRetry={vi.fn()}
        onReconnect={vi.fn()}
      />,
    );

    await screen.findByRole('option', { name: 'Morning (MORNING)' });
    fireEvent.change(screen.getByLabelText('Academic year'), { target: { value: '21' } });
    await screen.findByRole('option', { name: 'Night (NIGHT)' });
    expect(timetableApi.getCalendarShifts).toHaveBeenLastCalledWith(21);

    fireEvent.click(screen.getByRole('button', { name: 'Start solve' }));
    expect(onRunSolver).toHaveBeenCalledWith('CP-SAT', 21, 'NIGHT');
  });
});
