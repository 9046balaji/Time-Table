import { describe, expect, it } from 'vitest';
import { buildFacultyAvailabilityGrid } from '../facultyAvailabilityGrid';

describe('buildFacultyAvailabilityGrid', () => {
  it('unions configured weekdays and P9–P16 across shifts while excluding blocked intervals', () => {
    const periodRows = [
      { day: 'MON', period: 1, is_blocked: false },
      { day: 'MON', period: 2, is_blocked: false },
      ...Array.from({ length: 8 }, (_, index) => ({ day: 'SUN', period: index + 9, is_blocked: false })),
      { day: 'SUN', period: 0, is_blocked: true },
    ];

    expect(buildFacultyAvailabilityGrid(periodRows, [])).toEqual({
      MON: [1, 2],
      SUN: [9, 10, 11, 12, 13, 14, 15, 16],
    });
  });

  it('uses institution defaults only when no persisted teaching slots exist', () => {
    expect(buildFacultyAvailabilityGrid([], [], { working_days: ['SUN', 'MON'], daily_periods: 9 })).toEqual({
      MON: [1, 2, 3, 4, 5, 6, 7, 8, 9],
      SUN: [1, 2, 3, 4, 5, 6, 7, 8, 9],
    });
  });

  it('does not invent a grid when neither configured slots nor institution defaults are available', () => {
    expect(buildFacultyAvailabilityGrid([], [])).toBeNull();
  });
});
