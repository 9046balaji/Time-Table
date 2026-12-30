export type ExamCohortSection = { name: string; year_level: number | null };
export type ExamCohortOption = { value: string; label: string };

function configuredYear(value: unknown): number | null {
  if (value === null || value === undefined || value === '') return null;
  const year = Number(value);
  return Number.isSafeInteger(year) && year > 0 ? year : null;
}

export function buildExamCohortOptions(sections: ExamCohortSection[]): ExamCohortOption[] {
  const levels = Array.from(new Set(sections.map(section => configuredYear(section.year_level))
    .filter((year): year is number => year !== null))).sort((left, right) => left - right);
  return [
    { value: 'ALL', label: 'All sections' },
    ...levels.map(year => ({ value: String(year), label: `Year ${year}` })),
    ...(sections.some(section => configuredYear(section.year_level) === null)
      ? [{ value: 'UNRECORDED', label: 'Year not recorded' }]
      : []),
    { value: 'CUSTOM', label: 'Select sections…' },
  ];
}

export function examCohortTargets(
  sections: ExamCohortSection[],
  cohort: string,
  selected: string[],
): string[] {
  if (cohort === 'CUSTOM') return selected;
  return sections.filter(section => {
    if (cohort === 'ALL') return true;
    const year = configuredYear(section.year_level);
    if (cohort === 'UNRECORDED') return year === null;
    return year !== null && year === Number(cohort);
  }).map(section => section.name);
}
