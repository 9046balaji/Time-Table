import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { VenueDetailModal } from '../VenueDetailModal';

const room = {
  id: 7,
  code: 'AFTF-12',
  room_type: 'gpu_lab',
  capacity: 72,
  floor: 'AFTF',
  block: 'Applied Facilities Block',
  gpu_capable: true,
  is_available: true,
};

const baseProps = {
  selectedRoom: room,
  loadingSchedule: false,
  currentModalIndex: 0,
  totalRooms: 1,
  onPrevRoom: vi.fn(),
  onNextRoom: vi.fn(),
  onClose: vi.fn(),
  onOpenEdit: vi.fn(),
};

describe('VenueDetailModal', () => {
  it('supports roving keyboard navigation and exposes the selected tab panel', () => {
    render(<VenueDetailModal {...baseProps} roomSchedule={[]} />);

    const scheduleTab = screen.getByRole('tab', { name: /Weekly Occupancy Matrix/ });
    const hardwareTab = screen.getByRole('tab', { name: 'Hardware & Rig Infrastructure' });
    fireEvent.keyDown(scheduleTab, { key: 'ArrowRight' });

    expect(hardwareTab).toHaveAttribute('aria-selected', 'true');
    expect(hardwareTab).toHaveAttribute('tabindex', '0');
    expect(scheduleTab).toHaveAttribute('tabindex', '-1');
    expect(screen.getByRole('tabpanel', { name: 'Hardware & Rig Infrastructure' })).toHaveAttribute('aria-labelledby', 'venue-tab-hardware');
    expect(hardwareTab).toHaveFocus();
  });

  it('keeps the occupancy matrix scrollable and disables modal entrance motion when reduced motion is requested', () => {
    render(<VenueDetailModal {...baseProps} roomSchedule={[]} />);

    const dialog = screen.getByRole('dialog');
    const matrix = screen.getByRole('region', { name: 'Weekly occupancy matrix; scroll horizontally to view all days' });
    expect(matrix.firstElementChild).toHaveClass('min-w-[680px]');
    expect(matrix).toHaveClass('overflow-x-auto');
    expect(dialog).toHaveClass('motion-reduce:animate-none');
  });

  it('expands a multi-period lab across every occupied period', () => {
    render(
      <VenueDetailModal
        {...baseProps}
        roomSchedule={[{
          id: 1,
          day: 'MON',
          period: 3,
          subject: 'AI Lab',
          section: 'II AIML-A',
          span_periods: 3,
        }]}
      />,
    );

    expect(screen.getByText('3 / 48 periods')).toBeInTheDocument();
    expect(screen.getAllByText('AI Lab')).toHaveLength(3);
    expect(screen.getByText('No overlaps')).toHaveClass('text-emerald-700');
    expect(screen.getByRole('tab', { name: /Weekly Occupancy Matrix/ })).toHaveClass('text-emerald-700');
  });

  it('does not double-expand persisted period rows that repeat their session span', () => {
    render(
      <VenueDetailModal
        {...baseProps}
        roomSchedule={[
          { id: 1, day: 'TUE', period: 6, subject: 'AI Lab', section: 'II AIML-A', span_periods: 2 },
          { id: 2, day: 'TUE', period: 7, subject: 'AI Lab', section: 'II AIML-A', span_periods: 2 },
        ]}
      />,
    );

    expect(screen.getByText('2 / 48 periods')).toBeInTheDocument();
    expect(screen.getByText('No overlaps')).toBeInTheDocument();
    expect(screen.getAllByText('AI Lab')).toHaveLength(2);
  });

  it('shows a retryable error instead of presenting every period as free', () => {
    const onRetrySchedule = vi.fn();
    render(
      <VenueDetailModal
        {...baseProps}
        roomSchedule={[]}
        scheduleError="Unable to load this venue schedule."
        onRetrySchedule={onRetrySchedule}
      />,
    );

    expect(screen.getByRole('alert')).toHaveTextContent('Unable to load this venue schedule.');
    expect(screen.queryByText('P1 Free')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(onRetrySchedule).toHaveBeenCalledTimes(1);
  });

  it('does not report zero occupancy or free periods while the schedule is loading', () => {
    render(
      <VenueDetailModal
        {...baseProps}
        loadingSchedule
        roomSchedule={[]}
      />,
    );

    expect(screen.getAllByText('Loading…')).toHaveLength(2);
    expect(screen.getByRole('status')).toHaveTextContent('Loading this venue’s schedule');
    expect(screen.queryByText('P1 Free')).not.toBeInTheDocument();
    expect(screen.queryByText('No overlaps')).not.toBeInTheDocument();
  });
});

