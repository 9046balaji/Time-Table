import { describe, expect, it } from 'vitest';
import {
  filterWizardSections,
  getWizardAcademicPeriodFilterOptions,
  getWizardBranchFilterOptions,
  isWizardSectionSolverSupported,
  getWizardYearFilterOptions,
  requireWizardSectionRecords,
  wizardSectionDisplayLabels,
} from './wizardSections';
import type { Section } from '@/lib/types';

const sections: Section[] = [
  { id: 10, name: 'Same Display Name', branch_id: 2, branch_code: 'CSE', year: 4, academic_year_id: 100, strength: 60 },
  { id: 11, name: 'Same Display Name', branch_id: 3, branch_code: 'ECE', year_level: '5th Year', academic_year_id: 100, strength: 60 },
  { id: 12, name: 'II NAME ONLY', branch_id: 2, branch_code: 'CSE', academic_year_id: 100, strength: 60 },
];

describe('wizard section scope', () => {
  it('derives filter options from configured section metadata', () => {
    expect(getWizardYearFilterOptions(sections)).toEqual([
      { value: 'All', label: 'All years' },
      { value: 'YEAR:4', label: 'Year 4' },
      { value: 'YEAR:5', label: 'Year 5' },
    ]);
    expect(getWizardBranchFilterOptions(sections).map((option) => option.value)).toEqual([
      'All', 'BRANCH_ID:2', 'BRANCH_ID:3',
    ]);
    expect(getWizardAcademicPeriodFilterOptions(sections)).toEqual([
      { value: 'All', label: 'All periods' },
      { value: 'PERIOD:100', label: 'Academic period 100' },
    ]);
  });

  it('filters by IDs and explicit year metadata without parsing a section name', () => {
    expect(filterWizardSections(sections, 'All', 'YEAR:4', 'BRANCH_ID:2', '')).toEqual([sections[0]]);
    expect(filterWizardSections(sections, 'PERIOD:100', 'YEAR:2', 'All', '')).toEqual([]);
  });

  it('allows configured positive year levels and rejects missing or malformed values', () => {
    expect(isWizardSectionSolverSupported(sections[1])).toBe(true);
    expect(isWizardSectionSolverSupported({ ...sections[1], year: 6 })).toBe(true);
    expect(isWizardSectionSolverSupported({ ...sections[1], year: 8 })).toBe(true);
    expect(isWizardSectionSolverSupported({ ...sections[1], year: undefined, year_level: 'VIII' })).toBe(true);
    expect(isWizardSectionSolverSupported({ ...sections[1], year: undefined, year_level: '8th Year' })).toBe(true);
    expect(isWizardSectionSolverSupported({ ...sections[1], year: undefined, year_level: '8st Year' })).toBe(false);
    expect(isWizardSectionSolverSupported({ ...sections[1], year: undefined, year_level: undefined })).toBe(false);
  });

  it('includes arbitrary configured year levels in the year filter', () => {
    expect(getWizardYearFilterOptions([
      ...sections,
      { id: 13, name: 'Y8-A', year_level: 'YEAR_8', academic_year_id: 100, strength: 60 },
    ])).toContainEqual({ value: 'YEAR:8', label: 'Year 8' });
  });

  it('keeps duplicate display names identifiable in the picker', () => {
    expect([...wizardSectionDisplayLabels(sections).values()]).toEqual([
      'Same Display Name · ID 10',
      'Same Display Name · ID 11',
      'II NAME ONLY',
    ]);
  });

  it('rejects name-only setup responses before allowing generation', () => {
    expect(() => requireWizardSectionRecords(['II CSE-A'])).toThrow(/stable institution section IDs/);
    expect(requireWizardSectionRecords([sections[0]])).toEqual([sections[0]]);
    expect(() => requireWizardSectionRecords([{ ...sections[0], academic_year_id: undefined }])).toThrow(/stable institution section IDs/);
  });
});
