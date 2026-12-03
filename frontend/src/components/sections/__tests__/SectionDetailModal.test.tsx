import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { SectionDetailModal } from '../SectionDetailModal';
import { PeriodCalendarSnapshot } from '@/lib/historicalCalendar';

const snapshot: PeriodCalendarSnapshot = {
  schema_version: 2,
  shift_calendars: {
    DAY: {
      teaching_slots: [
        { id: 101, shift_id: 'DAY', day: 'MON', period: 1, start_time: '08:30:00', end_time: '09:15:00' },
        { id: 102, shift_id: 'DAY', day: 'MON', period: 2, start_time: '09:20:00', end_time: '10:05:00' },
        { id: 201, shift_id: 'DAY', day: 'TUE', period: 1, start_time: '08:35:00', end_time: '09:20:00' },
      ],
      blocked_intervals: [],
    },
  },
};

const renderModal = (overrides: Partial<React.ComponentProps<typeof SectionDetailModal>> = {}) => render(
  <SectionDetailModal
    selectedSection={{ id: 7, name: 'II AIML-A', year_level: 2, academic_year_id: 4, strength: 60 }}
    activeVersionLabel="V89"
    sectionSchedule={[{ id: 1, time_slot_id: 101, day: 'MON', period: 1, subject: 'Mathematics' }]}
    calendarSnapshot={snapshot}
    calendarStatus="VERIFIED"
    loadingSchedule={false}
    currentModalIndex={0}
    totalSections={1}
    onPrevSection={() => undefined}
    onNextSection={() => undefined}
    onClose={() => undefined}
    onOpenEdit={() => undefined}
    {...overrides}
  />,
);

describe('SectionDetailModal effective calendar and policy claims', () => {
  it('renders only the days, periods, and capacity from the verified version calendar', () => {
    renderModal();

    const calendar = screen.getByRole('region', { name: 'Verified timetable calendar, scroll horizontally' });
    expect(calendar).toHaveTextContent('MON');
    expect(calendar).toHaveTextContent('TUE');
    expect(calendar).not.toHaveTextContent('WED');
    expect(screen.getByRole('button', { name: /No class scheduled in TUE period 1, 08:35–09:20/ })).toBeInTheDocument();
    expect(screen.getByText('1 / 3 available periods')).toBeInTheDocument();
    expect(screen.queryByText(/48 Slots|08:15|09:05/)).not.toBeInTheDocument();
  });

  it('does not show a calendar grid when the version snapshot is unavailable', () => {
    renderModal({ calendarSnapshot: null, calendarStatus: 'UNAVAILABLE_LEGACY' });

    expect(screen.getByRole('status')).toHaveTextContent('no verified calendar snapshot');
    expect(screen.queryByRole('region', { name: /Verified timetable calendar/ })).not.toBeInTheDocument();
    expect(screen.getByRole('list', { name: 'Recorded scheduled placements' })).toHaveTextContent('MON · P1 · Mathematics');
    expect(screen.queryByText(/48 Slots/)).not.toBeInTheDocument();
  });

  it('fails closed when a multi-shift snapshot cannot be mapped to this section', () => {
    const multiShiftSnapshot: PeriodCalendarSnapshot = {
      schema_version: 2,
      shift_calendars: {
        DAY: snapshot.shift_calendars!.DAY,
        EVENING: {
          teaching_slots: [{ id: 901, shift_id: 'EVENING', day: 'MON', period: 1, start_time: '16:00:00', end_time: '16:45:00' }],
          blocked_intervals: [],
        },
      },
    };
    renderModal({ calendarSnapshot: multiShiftSnapshot, sectionSchedule: [{ day: 'MON', period: 1, subject: 'Mathematics' }] });

    expect(screen.getByRole('status')).toHaveTextContent('multiple shifts');
    expect(screen.queryByRole('region', { name: /Verified timetable calendar/ })).not.toBeInTheDocument();
  });

  it('labels duplicate-cell results as a local check, not solver HC-03', () => {
    renderModal({ sectionSchedule: [
      { id: 1, time_slot_id: 101, day: 'MON', period: 1, subject: 'Mathematics' },
      { id: 2, time_slot_id: 101, day: 'MON', period: 1, subject: 'Physics' },
    ] });

    expect(screen.getByText('Section overlap check')).toBeInTheDocument();
    expect(screen.getByText('1 overlapping cells')).toBeInTheDocument();
    expect(screen.getByText('1 / 3 available periods')).toBeInTheDocument();
    expect(screen.getByText('Local section check; not a full solver validation.')).toBeInTheDocument();
    expect(screen.queryByText(/Solver HC-03 Status|Zero Clashes/)).not.toBeInTheDocument();
  });

  it('withholds quota and protected-time values when no approved policy source is available', () => {
    renderModal();
    fireEvent.click(screen.getByRole('tab', { name: 'Quota policy' }));
    expect(screen.getByText(/An approved, section-scoped quota policy is not available/)).toBeInTheDocument();
    expect(screen.queryByText(/36 filled teaching slots|45 filled teaching slots|39 filled teaching slots/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: 'Protected-time policy' }));
    expect(screen.getByText(/Verified, section-scoped protected-time rules are not available/)).toBeInTheDocument();
    expect(screen.queryByText(/WED P7-P8|SAT P6-P8|08:15–09:55/)).not.toBeInTheDocument();
  });
});
