import { describe, expect, it } from 'vitest';
import { getExportSectionLabel, getExportYearOptions, resolveAuthenticatedInstitutionId } from './exportOptions';
import type { Section } from '@/lib/types';

const sections: Section[] = [
  { id: 1, name: 'Shared label', year: 1, academic_year_id: 20, strength: 60 },
  { id: 2, name: 'Shared label', year_level: '5th Year', academic_year_id: 20, strength: 50 },
  { id: 3, name: 'Unclassified section', academic_year_id: 20, strength: 40 },
  { id: 4, name: 'Canonical year', year_level: 'YEAR_2', academic_year_id: 20, strength: 40 },
  { id: 5, name: 'Year eight', year_level: '8th Year', academic_year_id: 20, strength: 30 },
  { id: 6, name: 'Roman year eight', year_level: 'VIII', academic_year_id: 20, strength: 30 },
];

describe('export page options', () => {
  it('derives year exports from persisted year metadata only', () => {
    expect(getExportYearOptions(sections)).toEqual([
      { value: 'YEAR_1', label: 'Year 1', count: 1 },
      { value: 'YEAR_2', label: 'Year 2', count: 1 },
      { value: 'YEAR_5', label: 'Year 5', count: 1 },
      { value: 'YEAR_8', label: 'Year 8', count: 2 },
    ]);
  });

  it('ignores malformed ordinals and unsafe or non-positive year levels', () => {
    expect(getExportYearOptions([
      { id: 8, name: 'Bad suffix', year_level: '8st Year', strength: 30 },
      { id: 9, name: 'Zero', year: 0, strength: 30 },
      { id: 10, name: 'Unsafe', year: Number.MAX_SAFE_INTEGER + 1, strength: 30 },
    ])).toEqual([]);
  });

  it('makes duplicate section labels identifiable by persisted IDs', () => {
    expect(getExportSectionLabel(sections[0], sections)).toBe('Shared label · ID 1');
    expect(getExportSectionLabel(sections[2], sections)).toBe('Unclassified section');
  });

  it('accepts only the authenticated tenant ID instead of choosing the first institution', () => {
    expect(resolveAuthenticatedInstitutionId(42)).toBe(42);
    expect(resolveAuthenticatedInstitutionId('42')).toBe(42);
    expect(resolveAuthenticatedInstitutionId(undefined)).toBeNull();
    expect(resolveAuthenticatedInstitutionId('invalid')).toBeNull();
    expect(resolveAuthenticatedInstitutionId(true)).toBeNull();
  });
});
