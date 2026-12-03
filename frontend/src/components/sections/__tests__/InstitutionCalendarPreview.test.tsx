import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { InstitutionCalendarPreview } from '../InstitutionCalendarPreview';
import { PeriodConfigSlot } from '@/lib/types';

function makePeriodConfigs(): PeriodConfigSlot[] {
  const days = ['SUN', 'MON', 'TUE', 'WED', 'THU'];
  const rows: PeriodConfigSlot[] = [];
  let id = 1;
  for (const day of days) {
    for (let period = 1; period <= 12; period += 1) {
      const startMinutes = 7 * 60 + 30 + (period - 1) * 45 + (period >= 7 ? 30 : 0);
      const endMinutes = startMinutes + 40;
      const sh = String(Math.floor(startMinutes / 60)).padStart(2, '0');
      const sm = String(startMinutes % 60).padStart(2, '0');
      const eh = String(Math.floor(endMinutes / 60)).padStart(2, '0');
      const em = String(endMinutes % 60).padStart(2, '0');
      rows.push({
        id: id++,
        shift_id: 'MORNING',
        day,
        period,
        slot_label: `P${period}`,
        start_time: `${sh}:${sm}:00`,
        end_time: `${eh}:${em}:00`,
        duration_minutes: 40,
        is_blocked: false,
        interval_type: 'TEACHING_PERIOD',
      });
    }
    if (day === 'THU') {
      rows.push({
        id: id++,
        shift_id: 'MORNING',
        day,
        period: 0,
        slot_label: 'Jummah Prayer',
        start_time: '12:00:00',
        end_time: '12:30:00',
        duration_minutes: 30,
        is_blocked: true,
        block_reason: 'PRAYER_INTERVAL:Jummah',
        interval_type: 'PRAYER_INTERVAL',
      });
    }
  }
  rows.push({
    id: id++,
    shift_id: 'EVENING',
    day: 'MON',
    period: 1,
    slot_label: 'E1',
    start_time: '17:00:00',
    end_time: '17:50:00',
    duration_minutes: 50,
    is_blocked: false,
    interval_type: 'TEACHING_PERIOD',
  });
  return rows;
}

describe('InstitutionCalendarPreview dynamic calendar rendering', () => {
  it('renders 5-day SUN-THU 12-period grids, prayer blocks, and shift selector dynamically', () => {
    render(
      <InstitutionCalendarPreview
        slots={[]}
        locks={[]}
        periodConfigs={makePeriodConfigs()}
      />
    );

    expect(screen.getByText('Saved shift calendar preview')).toBeInTheDocument();
    expect(screen.getByText('60 teaching periods')).toBeTruthy();
    expect(screen.getByText('5d × 12p')).toBeTruthy();
    expect(screen.getAllByText('SUN').length).toBeGreaterThan(0);
    expect(screen.queryByText('SAT')).toBeNull();
    expect(screen.getAllByText('P12').length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Jummah Prayer/i).length).toBeGreaterThan(0);

    const shiftSelect = screen.getByLabelText('Shift') as HTMLSelectElement;
    fireEvent.change(shiftSelect, { target: { value: 'EVENING' } });

    expect(screen.getByText('1 teaching periods')).toBeTruthy();
    expect(screen.getByText('1d × 1p')).toBeTruthy();
  });

  it('labels the institution-wide legacy preview separately from an unsaved scoped calendar', () => {
    render(
      <InstitutionCalendarPreview
        slots={[
          { id: 1, day: 'MON', period: 1, slot_label: 'P1', start_time: '08:15:00', end_time: '09:05:00', is_blocked: false },
        ]}
        locks={[]}
      />
    );

    expect(screen.getByText('Institution-wide calendar preview')).toBeInTheDocument();
    expect(screen.getByRole('note')).toHaveTextContent('This preview uses institution-wide legacy time slots.');
    expect(screen.getByRole('note')).toHaveTextContent('when it says no calendar is saved, its starter values are not represented here');
  });
});
