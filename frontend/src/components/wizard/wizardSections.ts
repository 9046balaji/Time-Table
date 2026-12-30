import type { Section } from '@/lib/types';
import { parseAcademicYearLevel } from '@/lib/academicYearLevel';

export interface WizardFilterOption {
  value: string;
  label: string;
}

export function requireWizardSectionRecords(sections: Array<string | Section>): Section[] {
  const records = sections.filter((section): section is Section =>
    typeof section !== 'string'
    && Number.isInteger(section.id)
    && section.id > 0
    && Number.isInteger(section.academic_year_id)
    && Number(section.academic_year_id) > 0
    && typeof section.name === 'string'
    && Boolean(section.name.trim()),
  );
  if (records.length !== sections.length) {
    throw new Error('Section setup data is missing stable institution section IDs. Reload the configuration data before generating.');
  }
  return records;
}

export function getWizardSectionYear(section: Section): number | undefined {
  // Use only the explicit persisted academic level. Display names are labels,
  // not a substitute for missing institution data.
  return parseAcademicYearLevel(section.year ?? section.year_level);
}

export function isWizardSectionSolverSupported(section: Section): boolean {
  // The solver consumes the persisted year level as metadata. Keep this gate
  // limited to malformed/missing values instead of imposing a global degree
  // duration ceiling that excludes otherwise configured institutions.
  return getWizardSectionYear(section) !== undefined;
}

function getWizardBranchIdentity(section: Section): string | undefined {
  const branchId = Number(section.branch_id);
  if (Number.isInteger(branchId) && branchId > 0) return `BRANCH_ID:${branchId}`;
  const code = String(section.branch_code || section.branch || '').trim().toUpperCase();
  return code ? `BRANCH_CODE:${code}` : undefined;
}

export function getWizardYearFilterOptions(sections: Section[]): WizardFilterOption[] {
  const years = [...new Set(sections.map(getWizardSectionYear).filter((year): year is number => year !== undefined))]
    .sort((left, right) => left - right);
  return [
    { value: 'All', label: 'All years' },
    ...years.map((year) => ({ value: `YEAR:${year}`, label: `Year ${year}` })),
  ];
}

export function getWizardAcademicPeriodFilterOptions(sections: Section[]): WizardFilterOption[] {
  const periods = new Map<number, string>();
  for (const section of sections) {
    const id = Number(section.academic_year_id);
    if (!Number.isInteger(id) || id < 1 || periods.has(id)) continue;
    periods.set(id, String(section.academic_year_label || `Academic period ${id}`));
  }
  return [
    { value: 'All', label: 'All periods' },
    ...[...periods.entries()]
      .sort(([left], [right]) => left - right)
      .map(([id, label]) => ({ value: `PERIOD:${id}`, label })),
  ];
}

export function getWizardBranchFilterOptions(sections: Section[]): WizardFilterOption[] {
  const options = new Map<string, string>();
  for (const section of sections) {
    const identity = getWizardBranchIdentity(section);
    if (!identity || options.has(identity)) continue;
    const label = String(section.branch_code || section.branch_name || section.branch || '').trim()
      || `Branch ${section.branch_id}`;
    options.set(identity, label);
  }
  return [
    { value: 'All', label: 'All branches' },
    ...[...options.entries()]
      .sort((left, right) => left[1].localeCompare(right[1]))
      .map(([value, label]) => ({ value, label })),
  ];
}

export function filterWizardSections(
  sections: Section[],
  academicPeriodFilter: string,
  yearFilter: string,
  branchFilter: string,
  search: string,
): Section[] {
  const rawYearMatch = yearFilter === 'All' ? undefined : Number(yearFilter.replace(/^YEAR:/, ''));
  const yearMatch = Number.isInteger(rawYearMatch) && Number(rawYearMatch) > 0 ? Number(rawYearMatch) : undefined;
  const rawPeriodMatch = academicPeriodFilter === 'All'
    ? undefined
    : Number(academicPeriodFilter.replace(/^PERIOD:/, ''));
  const periodMatch = Number.isInteger(rawPeriodMatch) && Number(rawPeriodMatch) > 0
    ? Number(rawPeriodMatch)
    : undefined;
  const searchTerm = search.trim().toLocaleLowerCase();
  return sections.filter((section) => {
    if (periodMatch !== undefined && Number(section.academic_year_id) !== periodMatch) return false;
    if (yearMatch !== undefined && getWizardSectionYear(section) !== yearMatch) return false;
    if (branchFilter !== 'All' && getWizardBranchIdentity(section) !== branchFilter) return false;
    if (!searchTerm) return true;
    const searchable = [section.name, section.branch_code, section.branch_name, section.branch]
      .filter((value) => typeof value === 'string')
      .join(' ')
      .toLocaleLowerCase();
    return searchable.includes(searchTerm);
  });
}

export function wizardSectionDisplayLabels(sections: Section[]): Map<number, string> {
  const nameCounts = new Map<string, number>();
  for (const section of sections) {
    const key = section.name.trim().toLocaleLowerCase();
    nameCounts.set(key, (nameCounts.get(key) || 0) + 1);
  }
  return new Map<number, string>(sections.map((section) => [
    section.id,
    (nameCounts.get(section.name.trim().toLocaleLowerCase()) || 0) > 1
      ? `${section.name} · ID ${section.id}`
      : section.name,
  ] as const));
}
