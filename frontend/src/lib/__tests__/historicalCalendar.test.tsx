import React from 'react';
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { TimetableGrid } from '@/components/timetable/TimetableGrid';
import { periodConfigsFromHistoricalSnapshot } from '../historicalCalendar';

describe('historical version calendar display', () => {
  it('renders saved teaching times and breaks in the timetable grid', () => {
    const calendar = periodConfigsFromHistoricalSnapshot({
      schema_version: 2,
      shift_calendars: {
        DAY: {
          teaching_slots: [{ day: 'MON', period: 1, slot_name: 'P1', start_time: '08:30:00', end_time: '09:20:00' }],
          blocked_intervals: [{ day: 'MON', period: 0, slot_name: 'BREAK', start_time: '09:20:00', end_time: '09:30:00' }],
        },
        EVENING: {
          teaching_slots: [{ day: 'MON', period: 1, start_time: '16:00:00', end_time: '16:50:00' }],
          blocked_intervals: [],
        },
      },
    }, 'DAY', 29);
    expect(calendar).not.toBeNull();

    render(<TimetableGrid sectionName="II CSE-A" entries={[]} periodConfigs={calendar!.rows} shiftId={calendar!.shiftId} />);

    expect(screen.getByText('08:30 - 09:20')).toBeInTheDocument();
    expect(screen.getByText('09:20 - 09:30')).toBeInTheDocument();
    expect(screen.getByText('B')).toBeInTheDocument();
  });

  it('does not guess a shift when a multi-shift snapshot has no matching section shift', () => {
    expect(periodConfigsFromHistoricalSnapshot({
      schema_version: 2,
      shift_calendars: { DAY: { teaching_slots: [{}], blocked_intervals: [] }, EVENING: { teaching_slots: [{}], blocked_intervals: [] } },
    }, 'NIGHT')).toBeNull();
  });

  it('supports a single-shift historical v1 snapshot without consulting current configuration', () => {
    const result = periodConfigsFromHistoricalSnapshot({
      schema_version: 1,
      shift_code: 'DAY',
      teaching_slots: [{ day: 'TUE', period: 2, start_time: '09:00:00', end_time: '09:50:00' }],
      blocked_intervals: [],
    });
    expect(result?.rows[0]).toMatchObject({ shift_id: 'DAY', day: 'TUE', period: 2 });
  });
});
