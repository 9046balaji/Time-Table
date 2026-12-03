import React from 'react';
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ImportCalendarWarningNotice } from '@/components/import/ImportCalendarWarningNotice';

describe('ImportCalendarWarningNotice', () => {
  it('renders NOT_IMPORTED calendar warning and link to /configure?tab=institution', () => {
    render(
      <ImportCalendarWarningNotice
        calendarConfiguration={{
          status: 'NOT_IMPORTED',
          warnings: [
            'Break and lunch headers are not imported as year/shift period-calendar configuration.',
          ],
        }}
      />
    );

    expect(screen.getByText('Break & Period Calendar Not Imported')).toBeTruthy();
    expect(screen.getByText('NOT_IMPORTED')).toBeTruthy();
    expect(
      screen.getByText(
        'Break and lunch headers are not imported as year/shift period-calendar configuration.'
      )
    ).toBeTruthy();
    const link = screen.getByRole('link', { name: /Configure Year & Shift Calendars/i });
    expect(link.getAttribute('href')).toBe('/configure?tab=institution');
  });

  it('renders nothing when calendarConfiguration is absent', () => {
    const { container } = render(<ImportCalendarWarningNotice calendarConfiguration={undefined} />);
    expect(container.firstChild).toBeNull();
  });

  it('shows source calendar evidence as unresolved preview data with blocking diagnostics', () => {
    render(
      <ImportCalendarWarningNotice
        calendarConfiguration={{
          status: 'NOT_IMPORTED',
          preview_only: true,
          scope_status: 'UNRESOLVED',
          profiles: [{
            sections: ['SECTION-1'],
            working_days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
            period_windows: [{
              coordinate: 4,
              start_time: '12:45',
              end_time: '13:35',
              duration_minutes: 50,
              days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
            }],
            break_windows: [{
              coordinate: 5,
              label: 'BREAK',
              start_time: '13:30',
              end_time: '14:20',
              duration_minutes: 50,
              days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
            }],
            other_windows: [{
              coordinate: 2,
              label: 'GAP1',
              interval_type: 'Unlabelled gap',
              start_time: '10:30',
              end_time: '10:50',
              duration_minutes: 20,
              days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
            }],
          }],
          diagnostics: [{
            code: 'OVERLAPPING_CALENDAR_WINDOWS',
            severity: 'BLOCKING_REVIEW',
            message: 'Grid coordinate 4 overlaps coordinate 5 by 5 minutes. Confirm the approved bell schedule before saving this calendar.',
            coordinates: [4, 5],
            overlap_minutes: 5,
            days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
            sections: ['SECTION-1'],
          }],
          warnings: ['Academic year, term, shift code, and section-to-shift mapping are not declared.'],
        }}
      />
    );

    expect(screen.getByText('Calendar Evidence — Preview Only')).toBeTruthy();
    expect(screen.getByText(/Nothing was saved/)).toBeTruthy();
    expect(screen.getByText('12:45')).toBeTruthy();
    expect(screen.getByText('13:30')).toBeTruthy();
    expect(screen.getByText('Unlabelled gap · GAP1')).toBeTruthy();
    expect(screen.getByText(/overlaps coordinate 5 by 5 minutes/i)).toBeTruthy();
    expect(screen.getByRole('link', { name: /Configure Year & Shift Calendars/i })).toBeTruthy();
  });
});
