import { describe, expect, it } from 'vitest';
import { buildExamCohortOptions, examCohortTargets } from './examCohortOptions';

const sections = [
  { id: 1, name: 'IV label with year seven', year_level: 7 },
  { id: 2, name: 'Year 9 display name', year_level: 9 },
  { id: 3, name: 'No year configured', year_level: null },
] as Array<{ id: number; name: string; year_level: number | null }>;

describe('exam cohort options', () => {
  it('offers only persisted year levels plus an explicit unknown cohort', () => {
    expect(buildExamCohortOptions(sections)).toEqual([
      { value: 'ALL', label: 'All sections' },
      { value: '7', label: 'Year 7' },
      { value: '9', label: 'Year 9' },
      { value: 'UNRECORDED', label: 'Year not recorded' },
      { value: 'CUSTOM', label: 'Select sections…' },
    ]);
  });

  it('filters by persisted year and never parses section display names', () => {
    expect(examCohortTargets(sections, '7', [])).toEqual(['IV label with year seven']);
    expect(examCohortTargets(sections, 'UNRECORDED', [])).toEqual(['No year configured']);
    expect(examCohortTargets(sections, 'CUSTOM', ['Year 9 display name'])).toEqual(['Year 9 display name']);
  });
});
