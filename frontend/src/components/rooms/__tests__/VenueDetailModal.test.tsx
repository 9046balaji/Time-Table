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
    expect(screen.getByText('No overlaps')).toBeInTheDocument();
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
});

