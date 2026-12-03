import { describe, expect, it } from 'vitest';
import { computeComparisonInsights } from '../scheduleUtils';
import { SlotEntry } from '@/components/timetable/TimetableGrid';

const entry = (day: SlotEntry['day'], period: number): SlotEntry => ({
  id: `${day}-${period}`,
  day,
  period,
  subjectCode: 'CS101',
  roomCode: 'R101',
  subjectType: 'L',
});

describe('computeComparisonInsights calendar domain', () => {
  it('counts free periods only within the configured days and each day’s configured periods', () => {
    const insights = computeComparisonInsights(
      [entry('SUN', 9)],
      [entry('THU', 1)],
      {
        days: ['SUN', 'THU'],
        periods: [1, 9],
        dayPeriods: { SUN: [1, 9], THU: [1] },
      },
    );

    expect(insights.commonFreePeriods).toBe(1);
  });

  it('infers the comparison domain from entries when no calendar is supplied', () => {
    const insights = computeComparisonInsights([entry('SUN', 11)], [entry('THU', 2)]);

    expect(insights.commonFreePeriods).toBe(0);
  });
});
