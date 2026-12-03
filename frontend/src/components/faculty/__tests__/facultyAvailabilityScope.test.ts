import { describe, expect, it } from 'vitest';
import { facultyAvailabilityState, setFacultyAvailabilityState } from '../facultyAvailabilityGrid';
import {
  facultyAvailabilityPolicyForScope,
  facultyAvailabilityScopeKey,
  setFacultyAvailabilityStateForScope,
} from '../facultyAvailabilityScope';

describe('faculty availability scopes', () => {
  it('migrates legacy policy into the global fallback when a scoped slot is first edited', () => {
    const legacy = { MON: [1, 2] };
    const scoped = setFacultyAvailabilityStateForScope(legacy, '12:MORNING', 'MON', 2, 'UNAVAILABLE', setFacultyAvailabilityState);

    expect(scoped.schema_version).toBe(2);
    expect(scoped.global).toEqual({ MON: [1, 2] });
    expect(facultyAvailabilityState(scoped.scoped['12:MORNING'], 'MON', 1)).toBe('AVAILABLE');
    expect(facultyAvailabilityState(scoped.scoped['12:MORNING'], 'MON', 2)).toBe('UNAVAILABLE');
    expect(legacy).toEqual({ MON: [1, 2] });
    expect(facultyAvailabilityPolicyForScope(scoped, '12:EVENING')).toEqual(legacy);
  });

  it('keeps a scoped override independent from global and another shift', () => {
    const morning = setFacultyAvailabilityStateForScope(
      { schema_version: 2, global: { MON: [1] }, scoped: {} },
      facultyAvailabilityScopeKey(12, ' morning '), 'MON', 1, 'UNAVAILABLE', setFacultyAvailabilityState,
    );
    const evening = setFacultyAvailabilityStateForScope(morning, '12:EVENING', 'TUE', 3, 'PREFERRED', setFacultyAvailabilityState);

    expect(facultyAvailabilityState(facultyAvailabilityPolicyForScope(evening, '12:MORNING'), 'MON', 1)).toBe('UNAVAILABLE');
    expect(facultyAvailabilityState(facultyAvailabilityPolicyForScope(evening, '12:EVENING'), 'MON', 1)).toBe('AVAILABLE');
    expect(facultyAvailabilityState(facultyAvailabilityPolicyForScope(evening, '12:EVENING'), 'TUE', 3)).toBe('PREFERRED');
    expect(facultyAvailabilityPolicyForScope(evening, '13:MORNING')).toEqual({ MON: [1] });
    expect(evening.global).toEqual({ MON: [1] });
  });
});
