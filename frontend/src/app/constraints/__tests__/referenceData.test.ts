import { describe, expect, it, vi } from 'vitest';
import { loadConstraintReferenceData } from '../referenceData';

describe('constraint rule reference loading', () => {
  it('keeps request failures distinct from empty data and reports unsupported calendar periods', async () => {
    const result = await loadConstraintReferenceData({
      periodConfigs: () => Promise.reject(new Error('calendar service unavailable')),
      configuredTimeSlots: () => Promise.resolve({ data: [
        { id: 1, day: 'MON', period: 9, start_time: '16:00', end_time: '17:00', is_blocked: false },
        { id: 2, day: 'TUE', period: 17, start_time: '17:00', end_time: '18:00', is_blocked: false },
      ] }),
      faculty: () => Promise.reject(new Error('faculty service unavailable')),
    });

    expect(result.errors).toEqual([
      'Academic calendar periods could not be loaded.',
      'Faculty suggestions could not be loaded.',
    ]);
    expect(result.days).toEqual(['MON', 'TUE']);
    expect(result.periods).toEqual([9]);
    expect(result.unsupportedPeriods).toEqual([17]);
    expect(result.warnings.join(' ')).toContain('P17');
    expect(result.warnings.join(' ')).toContain('support P1–P16');
  });

  it('reports a successfully loaded but unconfigured calendar as a configuration gap', async () => {
    const result = await loadConstraintReferenceData({
      periodConfigs: () => Promise.resolve({ data: [] }),
      configuredTimeSlots: () => Promise.resolve({ data: [] }),
      faculty: () => Promise.resolve({ data: [] }),
    });

    expect(result.errors).toEqual([]);
    expect(result.days).toEqual([]);
    expect(result.periods).toEqual([]);
    expect(result.warnings).toContain(
      'No institutional calendar or teaching time slots are configured yet. Period-based custom rules have no available coordinates.',
    );
    expect(result.warnings.join(' ')).toContain('No faculty records are configured');
  });

  it('derives all supported configured periods through P16', async () => {
    const slots = Array.from({ length: 16 }, (_, index) => ({
      id: index + 1,
      day: 'FRI',
      period: index + 1,
      start_time: '08:00',
      end_time: '09:00',
      is_blocked: false,
    }));
    const result = await loadConstraintReferenceData({
      periodConfigs: () => Promise.resolve({ data: slots.map((slot) => ({
        ...slot,
        shift_id: 'DAY',
        duration_minutes: 60,
        interval_type: 'TEACHING',
      })) }),
      configuredTimeSlots: vi.fn(),
      faculty: () => Promise.resolve({ data: [{ id: 1, name: 'Example Instructor', designation: 'Faculty' }] }),
    });

    expect(result.days).toEqual(['FRI']);
    expect(result.periods).toEqual(Array.from({ length: 16 }, (_, index) => index + 1));
    expect(result.unsupportedPeriods).toEqual([]);
    expect(result.facultyNames).toEqual(['Example Instructor']);
  });
});
