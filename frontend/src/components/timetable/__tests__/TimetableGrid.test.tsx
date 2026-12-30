import React from 'react';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { TimetableGrid, SlotEntry } from '../TimetableGrid';

describe('TimetableGrid Component', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });
  const sampleEntries: SlotEntry[] = [
    {
      id: '1',
      day: 'MON',
      period: 1,
      subjectCode: 'DS',
      roomCode: '601',
      facultyName: 'Dr. Reddy',
      subjectType: 'L',
    },
    {
      id: '2',
      day: 'WED',
      period: 1,
      subjectCode: 'OOPS(P)',
      roomCode: '606',
      facultyName: 'P. Girija',
      subjectType: 'P',
      hasClash: true,
      clashReason: 'Room 606 double-booked by III CS',
    },
  ];

  it('renders section title and days grid correctly', () => {
    render(<TimetableGrid sectionName="II AIML-A" entries={sampleEntries} />);
    
    const sectionTitles = screen.getAllByText('II AIML-A');
    expect(sectionTitles.length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Timetable Matrix —/i)).toBeInTheDocument();
    expect(screen.getByText('MON')).toBeInTheDocument();
    expect(screen.getByText('WED')).toBeInTheDocument();
  });

  it('does not invent a default weekday or eight-period calendar when no calendar or entries exist', () => {
    render(<TimetableGrid sectionName="Empty section" entries={[]} />);

    expect(screen.queryByText('MON')).not.toBeInTheDocument();
    expect(screen.queryByText('SAT')).not.toBeInTheDocument();
    expect(screen.queryByText('8')).not.toBeInTheDocument();
  });

  it('does not show another day’s extra configured periods as free slots', () => {
    const periodConfigs = [
      { id: 1, shift_id: 'CUSTOM', day: 'SUN', period: 1, start_time: '08:00:00', end_time: '08:50:00', is_blocked: false },
      { id: 2, shift_id: 'CUSTOM', day: 'THU', period: 1, start_time: '08:00:00', end_time: '08:50:00', is_blocked: false },
      { id: 3, shift_id: 'CUSTOM', day: 'THU', period: 10, start_time: '16:00:00', end_time: '16:50:00', is_blocked: false },
    ];

    render(<TimetableGrid sectionName="Y2-CUSTOM" entries={[]} periodConfigs={periodConfigs} />);

    expect(screen.getByTestId('slot-cell-THU-10')).toBeInTheDocument();
    expect(screen.queryByTestId('slot-cell-SUN-10')).not.toBeInTheDocument();
  });

  it('displays lecture and lab slot cells with proper badges', () => {
    render(<TimetableGrid sectionName="II AIML-A" entries={sampleEntries} />);
    
    const dsElements = screen.getAllByText('DS');
    expect(dsElements.length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('601')).toBeInTheDocument();
    expect(screen.getByText('OOPS(P)')).toBeInTheDocument();
    expect(screen.getByText('606')).toBeInTheDocument();
  });

  it('triggers onCellClick when a slot cell is clicked', () => {
    const handleCellClick = vi.fn();
    render(
      <TimetableGrid
        sectionName="II AIML-A"
        entries={sampleEntries}
        onCellClick={handleCellClick}
      />
    );

    const lectureCell = screen.getByTestId('slot-cell-MON-1');
    fireEvent.click(lectureCell);

    expect(handleCellClick).toHaveBeenCalledTimes(1);
    expect(handleCellClick).toHaveBeenCalledWith(sampleEntries[0]);
  });

  it('filters the matrix to the selected slot category', () => {
    render(<TimetableGrid sectionName="II AIML-A" entries={sampleEntries} />);

    fireEvent.click(screen.getByRole('button', { name: 'Lectures (L)' }));

    expect(within(screen.getByTestId('slot-cell-MON-1')).getByText('DS')).toBeInTheDocument();
    expect(within(screen.getByTestId('slot-cell-WED-1')).queryByText('OOPS(P)')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Lectures (L)' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('applies the selected row density to timetable cells', () => {
    render(<TimetableGrid sectionName="II AIML-A" entries={sampleEntries} />);

    fireEvent.click(screen.getByRole('button', { name: 'S - spacious row height' }));

    expect(screen.getByTestId('slot-cell-MON-1').className).toContain('h-[72px]');
    expect(screen.getByRole('button', { name: 'S - spacious row height' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('renders dynamic SUN-THU 10-period grid with custom break columns from periodConfigs', () => {
    const periodConfigs = ['SUN', 'MON', 'TUE', 'WED', 'THU'].flatMap((day, dIdx) => {
      const rows = Array.from({ length: 10 }, (_, idx) => {
        const p = idx + 1;
        return {
          id: dIdx * 20 + p,
          shift_id: 'GULF',
          day,
          period: p,
          slot_label: `P${p}`,
          start_time: `${String(7 + Math.floor(idx / 2)).padStart(2, '0')}:00:00`,
          end_time: `${String(7 + Math.floor(idx / 2)).padStart(2, '0')}:45:00`,
          duration_minutes: 45,
          is_blocked: false,
          interval_type: 'TEACHING_PERIOD',
        };
      });
      if (day === 'THU') {
        rows.push({
          id: dIdx * 20 + 99,
          shift_id: 'GULF',
          day: 'THU',
          period: 0,
          slot_label: 'PRAYER',
          start_time: '09:00:00',
          end_time: '09:30:00',
          duration_minutes: 30,
          is_blocked: true,
          interval_type: 'PRAYER_INTERVAL',
        });
      }
      return rows;
    });

    const gulfEntries: SlotEntry[] = [
      { id: 'g1', day: 'SUN', period: 1, subjectCode: 'CS101', roomCode: 'R101', subjectType: 'L' },
      { id: 'g2', day: 'THU', period: 10, subjectCode: 'AI202', roomCode: 'R202', subjectType: 'P' },
    ];

    render(<TimetableGrid sectionName="Y2-GULF" entries={gulfEntries} periodConfigs={periodConfigs} />);

    expect(screen.getAllByText('SUN').length).toBeGreaterThan(0);
    expect(screen.queryByText('SAT')).not.toBeInTheDocument();
    expect(screen.getByText('10')).toBeInTheDocument();
    expect(within(screen.getByTestId('slot-cell-SUN-1')).getByText('CS101')).toBeInTheDocument();
    expect(within(screen.getByTestId('slot-cell-THU-10')).getByText('AI202')).toBeInTheDocument();
  });

  it('persists selected filter, density, and roster sort across remount', () => {
    const first = render(<TimetableGrid sectionName="II AIML-A" entries={sampleEntries} />);
    fireEvent.click(screen.getByRole('button', { name: 'Labs (P)' }));
    fireEvent.click(screen.getByRole('button', { name: /C - compact row height/i }));
    fireEvent.click(screen.getByTitle('Sort by Course Code'));
    first.unmount();

    render(<TimetableGrid sectionName="II AIML-A" entries={sampleEntries} />);
    expect(screen.getByRole('button', { name: 'Labs (P)' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: /C - compact row height/i })).toHaveAttribute('aria-pressed', 'true');
    expect(window.localStorage.getItem('vfstr_roster_sort_column')).toBe('code');
    expect(window.localStorage.getItem('vfstr_roster_sort_dir')).toBe('asc');
  });
});
