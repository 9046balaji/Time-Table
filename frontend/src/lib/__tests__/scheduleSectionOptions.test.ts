import { describe, expect, it } from 'vitest';
import {
  getScheduleBranchLabel,
  getScheduleBranchValue,
  getScheduleCohortKey,
  getScheduleCohortOptions,
  getScheduleFacultyDepartmentOptions,
  getScheduleScopeOptions,
  getScheduleYearLabel,
  getScheduleYearValue,
  matchesScheduleFacultyDepartmentFilter,
  UNKNOWN_SCHEDULE_BRANCH,
  UNKNOWN_SCHEDULE_YEAR,
} from '../scheduleSectionOptions';

describe('scheduleSectionOptions', () => {
  it('builds years, branch values and cohort options from configured metadata', () => {
    const sections = [
      { id: 1, name: 'Y5-A', year_level: 5, branch_id: 90, branch_code: 'BIO-X', branch_name: 'Biology Systems' },
      { id: 2, name: 'Y5-B', year: 5, branch_id: 90, branch_code: 'BIO-X', branch_name: 'Biology Systems' },
      { id: 3, name: 'Year 8 - A', year_level: '8th Year', branch: { id: 91, code: 'CIVIL-X', name: 'Civic Computing' } },
    ];

    expect(getScheduleScopeOptions(sections)).toEqual({
      years: [
        { value: 'V', label: 'V Year' },
        { value: '8', label: 'Year 8' },
      ],
      branches: [
        { value: 'ID:90', label: 'Biology Systems' },
        { value: 'ID:91', label: 'Civic Computing' },
      ],
    });
    expect(getScheduleCohortOptions(sections)).toHaveLength(2);
    expect(getScheduleCohortOptions(sections)[0].sectionNames).toEqual(['Y5-A', 'Y5-B']);
    expect(getScheduleCohortKey(sections[0])).toBe(getScheduleCohortKey(sections[1]));
  });

  it('keeps missing branch and year metadata explicitly unassigned', () => {
    const section = { id: 4, name: 'Custom Naming Without Metadata' };
    expect(getScheduleYearValue(section)).toBe(UNKNOWN_SCHEDULE_YEAR);
    expect(getScheduleBranchValue(section)).toBe(UNKNOWN_SCHEDULE_BRANCH);
    expect(getScheduleYearLabel(UNKNOWN_SCHEDULE_YEAR)).toBe('Unassigned year');
    expect(getScheduleBranchLabel(section)).toBe('Unassigned branch');
    expect(getScheduleScopeOptions([section])).toEqual({
      years: [{ value: UNKNOWN_SCHEDULE_YEAR, label: 'Unassigned year' }],
      branches: [{ value: UNKNOWN_SCHEDULE_BRANCH, label: 'Unassigned branch' }],
    });
  });

  it('does not replace an explicit unsupported year with a display-name guess', () => {
    expect(getScheduleYearValue({ name: 'IV AIML-A', year_level: 'Year not recorded' })).toBe(UNKNOWN_SCHEDULE_YEAR);
    expect(getScheduleYearValue({ name: 'IV AIML-A', year: 0 })).toBe(UNKNOWN_SCHEDULE_YEAR);
  });

  it('keeps the same branch and level in different academic periods and shifts in separate cohorts', () => {
    const firstPeriodDayShift = { name: 'Section A', year_level: 4, branch_code: 'BIO-X', academic_year_id: 10, shift_code: 'DAY' };
    const firstPeriodEveningShift = { ...firstPeriodDayShift, shift_code: 'EVENING' };
    const nextPeriodDayShift = { ...firstPeriodDayShift, academic_year_id: 11 };

    expect(getScheduleCohortKey(firstPeriodDayShift)).not.toBe(getScheduleCohortKey(firstPeriodEveningShift));
    expect(getScheduleCohortKey(firstPeriodDayShift)).not.toBe(getScheduleCohortKey(nextPeriodDayShift));
    expect(getScheduleCohortOptions([firstPeriodDayShift])[0].label).toContain('Period 10');
  });

  it('preserves legacy Roman year values while using structured branch codes only', () => {
    expect(getScheduleYearValue({ name: 'IV-A' })).toBe('IV');
    expect(getScheduleBranchValue({ name: 'IV AIML-A' })).toBe(UNKNOWN_SCHEDULE_BRANCH);
    expect(getScheduleBranchValue({ name: 'IV AIML-A', branch: 'ML-OPS' })).toBe('CODE:ML-OPS');
  });

  it('keeps cohorts for different configured shifts separate', () => {
    const sections = [
      { name: 'Year 2 A', year: 2, branch: 'BIO-X', shift_code: 'MORNING' },
      { name: 'Year 2 B', year: 2, branch: 'BIO-X', shift_code: 'EVENING' },
    ];
    const cohorts = getScheduleCohortOptions(sections);

    expect(cohorts).toHaveLength(2);
    expect(cohorts[0].value).not.toBe(cohorts[1].value);
    expect(cohorts.map((cohort) => cohort.label)).toEqual([
      'Unassigned period · II Year · BIO-X · EVENING',
      'Unassigned period · II Year · BIO-X · MORNING',
    ]);
  });

  it('builds faculty filters from tenant metadata without assuming a department code or ID', () => {
    const faculty = [
      { department: 'BioScience', dept_id: 2 },
      { department: 'BioScience', dept_id: 2 },
      { dept_id: 1 },
      { dept_id: 3 },
      {},
    ];
    const sections = [{ name: 'Year 5 A', year: 5, branch_id: 20, branch_code: 'BIO-X', branch_name: 'Biology Systems' }];
    const departments = [
      { id: 1, code: 'MATH', name: 'Mathematics' },
      { id: 2, code: 'BIO', name: 'Biological Systems' },
    ];
    const branches = [{ id: 20, code: 'BIO-X', name: 'Biology Systems' }];
    const options = getScheduleFacultyDepartmentOptions(faculty, sections, departments, branches);

    expect(options.map((option) => option.label)).toEqual([
      'Branch · BIO-X — Biology Systems',
      'Department · BIO — Biological Systems',
      'Department · MATH — Mathematics',
      'Unassigned department',
      'Unassigned department (ID 3)',
    ]);
    expect(options.some((option) => option.label.includes('ACSE'))).toBe(false);

    const departmentOption = options.find((option) => option.kind === 'DEPARTMENT')!;
    const departmentIdOption = options.find((option) => option.matchValue === '3')!;
    const branchOption = options.find((option) => option.kind === 'BRANCH')!;
    const unassignedOption = options.find((option) => option.kind === 'UNASSIGNED')!;
    expect(matchesScheduleFacultyDepartmentFilter({ department: 'bioscience' }, departmentOption.value, options)).toBe(true);
    expect(matchesScheduleFacultyDepartmentFilter({ dept_id: 3 }, departmentIdOption.value, options)).toBe(true);
    expect(matchesScheduleFacultyDepartmentFilter({ dept_id: 1 }, options.find((option) => option.matchValue === 'MATH')!.value, options)).toBe(true);
    expect(matchesScheduleFacultyDepartmentFilter({}, branchOption.value, options, new Set(['ID:20']))).toBe(true);
    expect(matchesScheduleFacultyDepartmentFilter({}, unassignedOption.value, options)).toBe(true);
    expect(matchesScheduleFacultyDepartmentFilter({}, 'ACSE', options)).toBe(false);
    expect(matchesScheduleFacultyDepartmentFilter({}, 'ALL', options)).toBe(true);
  });
});
