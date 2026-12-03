import '@testing-library/jest-dom/vitest';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ScheduleList, type ReportSchedule } from './ScheduleList';

const schedule: ReportSchedule = {
  id: 12,
  follow_current_version: true,
  version_id: null,
  frequency: 'weekly',
  day_of_week: 5,
  day_of_month: null,
  local_time: '09:00:00',
  timezone: 'UTC',
  recipient_user_ids: [3, 7],
  status: 'ACTIVE',
  next_run_at: '2026-12-05T09:00:00+00:00',
  last_delivery_status: 'SKIPPED',
  last_failure_code: 'PROVIDER_UNAVAILABLE',
  deliveries: [],
};

describe('ScheduleList', () => {
  it('distinguishes loading, unavailable, and empty schedule states', () => {
    const onStatusChange = vi.fn();
    const { rerender } = render(<ScheduleList status="loading" schedules={[]} onStatusChange={onStatusChange} />);
    expect(screen.getByRole('status')).toHaveTextContent('Loading scheduled reports');

    rerender(<ScheduleList status="error" schedules={[]} onStatusChange={onStatusChange} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Scheduled reports are unavailable');

    rerender(<ScheduleList status="loaded" schedules={[]} onStatusChange={onStatusChange} />);
    expect(screen.getByRole('status')).toHaveTextContent('No scheduled reports yet');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('shows the next run and truthful provider outcome from the API response', () => {
    render(<ScheduleList status="loaded" schedules={[schedule]} onStatusChange={vi.fn()} />);

    const nextRun = screen.getByText(/Next run:/).querySelector('time');
    expect(nextRun).toHaveAttribute('datetime', schedule.next_run_at);
    expect(nextRun).toHaveTextContent('2026');
    expect(screen.getByText(/Provider outcome:/)).toHaveTextContent('Provider unavailable; no email was sent');
  });
});
