import React from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import {
  PeriodScheduleEditor,
  PeriodTimelineSlot,
  formatMinutesAsClock,
  snapMinutesToStep,
} from '../PeriodScheduleEditor';

describe('PeriodScheduleEditor', () => {
  const sampleSlots: PeriodTimelineSlot[] = [
    { id: 'p1', label: 'Period 1', startMinutes: 8 * 60, endMinutes: 9 * 60, category: 'TEACHING' },
    { id: 'b1', label: 'Prayer Break', startMinutes: 12 * 60, endMinutes: 12 * 60 + 30, category: 'PRAYER' },
  ];

  it('formats and snaps minutes to 15-minute intervals', () => {
    expect(formatMinutesAsClock(8 * 60 + 15)).toBe('08:15');
    expect(snapMinutesToStep(8 * 60 + 8, 15)).toBe(8 * 60 + 15);
  });

  it('extends and shortens slot duration in 15-minute increments via button and keyboard', () => {
    const onChange = vi.fn();
    render(<PeriodScheduleEditor slots={sampleSlots} onChange={onChange} />);

    fireEvent.click(screen.getByRole('button', { name: 'Extend Period 1 by 15 minutes' }));
    expect(onChange).toHaveBeenCalledWith([
      { ...sampleSlots[0], endMinutes: 9 * 60 + 15 },
      sampleSlots[1],
    ]);

    const timelineBtn = screen.getByRole('button', { name: 'Period 1 08:00 to 09:00' });
    fireEvent.keyDown(timelineBtn, { key: 'ArrowLeft' });
    expect(onChange).toHaveBeenLastCalledWith([
      { ...sampleSlots[0], endMinutes: 8 * 60 + 45 },
      sampleSlots[1],
    ]);
  });
});
