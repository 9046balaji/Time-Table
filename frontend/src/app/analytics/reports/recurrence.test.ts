import { describe, expect, it } from 'vitest';
import { getRecurrenceDays } from './recurrence';

describe('scheduled report recurrence choices', () => {
  it('keeps monthly dates 1-based, including day one', () => {
    const days = getRecurrenceDays('monthly');
    expect(days[0]).toEqual({ label: '1', value: 1 });
    expect(days[27]).toEqual({ label: '28', value: 28 });
  });

  it('uses Python weekday numbering for weekly schedules', () => {
    const days = getRecurrenceDays('weekly');
    expect(days[0]).toEqual({ label: 'Monday', value: 0 });
    expect(days[6]).toEqual({ label: 'Sunday', value: 6 });
  });
});
