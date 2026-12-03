import React from 'react';
import { render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type {
  InstitutionAcademicPeriod,
  InstitutionPeriodConfigSlot,
  InstitutionSummary,
} from '@/lib/institutionsApi';
import { TimeGridPreviewPanel } from '../TimeGridPreviewPanel';

const institution: InstitutionSummary = {
  id: 7,
  name: 'Example University',
  short_name: 'EXU',
  working_days: ['MON'],
  daily_periods: 2,
  period_duration_minutes: 50,
  morning_start: '08:00',
  is_active: true,
};

const academicPeriods: InstitutionAcademicPeriod[] = [
  { id: 2026, year: 2026, semester: 1, label: '2026 · Semester 1', is_current: true },
  { id: 2027, year: 2027, semester: 1, label: '2027 · Semester 1', is_current: false },
];

const slot = (
  id: number,
  shift_id: string,
  slot_label: string,
): InstitutionPeriodConfigSlot => ({
  id,
  shift_id,
  day: 'MON',
  period: 1,
  slot_label,
  start_time: '08:00:00',
  end_time: '08:50:00',
  duration_minutes: 50,
  coordinate_span: 1,
  is_blocked: false,
  interval_type: 'TEACHING',
  academic_year_id: 2026,
});

const renderPanel = (overrides: Partial<React.ComponentProps<typeof TimeGridPreviewPanel>> = {}) =>
  render(
    <TimeGridPreviewPanel
      institution={institution}
      academicPeriods={academicPeriods}
      selectedAcademicYearId={2026}
      loadingAcademicPeriods={false}
      academicPeriodsError={null}
      slots={[slot(1, 'MORNING', 'Morning P1'), slot(2, 'EVENING', 'Evening P1')]}
      selectedShiftCode="ALL"
      loading={false}
      error={null}
      onRefresh={vi.fn()}
      onRefreshAcademicPeriods={vi.fn()}
      onAcademicYearChange={vi.fn()}
      onShiftChange={vi.fn()}
      onSwitchSession={async () => undefined}
      onNextStep={vi.fn()}
      onBackStep={vi.fn()}
      {...overrides}
    />,
  );

describe('TimeGridPreviewPanel', () => {
  it('falls back to the available shifts when the selected shift is absent from the next calendar', () => {
    const { rerender } = renderPanel({ selectedShiftCode: 'EVENING' });
    expect(screen.getByText('Evening P1')).toBeInTheDocument();

    rerender(
      <TimeGridPreviewPanel
        institution={institution}
        academicPeriods={academicPeriods}
        selectedAcademicYearId={2027}
        loadingAcademicPeriods={false}
        academicPeriodsError={null}
        slots={[slot(3, 'MORNING', 'Next Year Morning P1')]}
        selectedShiftCode="EVENING"
        loading={false}
        error={null}
        onRefresh={vi.fn()}
        onRefreshAcademicPeriods={vi.fn()}
        onAcademicYearChange={vi.fn()}
        onShiftChange={vi.fn()}
        onSwitchSession={async () => undefined}
        onNextStep={vi.fn()}
        onBackStep={vi.fn()}
      />,
    );

    expect(screen.getByText('Next Year Morning P1')).toBeInTheDocument();
    expect(screen.queryByText('The server returned no period slots for this scope. Refresh or choose another academic period; no calendar defaults are inferred here.')).not.toBeInTheDocument();
  });

  it('does not present old slot counts as current while a calendar refresh is pending', () => {
    renderPanel({
      slots: [slot(1, 'MORNING', 'Old Morning P1'), slot(2, 'MORNING', 'Old Morning P2')],
      loading: true,
    });

    const countSummary = screen.getByText('Compiled Teaching / Breaks').parentElement;
    expect(countSummary).not.toBeNull();
    expect(within(countSummary as HTMLElement).getByText('Loading…')).toBeInTheDocument();
    expect(within(countSummary as HTMLElement).queryByText('2 teaching • 0 break')).not.toBeInTheDocument();
  });

  it('announces the selected shift in the accessible shift filter group', () => {
    renderPanel();

    const group = screen.getByRole('group', { name: 'Shift filter' });
    expect(within(group).getByRole('button', { name: 'ALL' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(group).getByRole('button', { name: 'MORNING' })).toHaveAttribute('aria-pressed', 'false');
    expect(within(group).getByRole('button', { name: 'EVENING' })).toHaveAttribute('aria-pressed', 'false');
  });

  it('announces calendar loading as a polite live status', () => {
    renderPanel({ loading: true });

    const status = screen.getByRole('status');
    expect(status).toHaveAttribute('aria-live', 'polite');
    expect(status).toHaveAttribute('aria-busy', 'true');
    expect(status).toHaveTextContent('Loading compiled period timeline');
  });
});
