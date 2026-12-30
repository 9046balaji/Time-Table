import type { Section } from '@/lib/types';
import { parseAcademicYearLevel } from '@/lib/academicYearLevel';

export interface ExportOption {
  value: string;
  label: string;
  count: number;
}

function explicitYearLevel(section: Section): number | undefined {
  return parseAcademicYearLevel(section.year ?? section.year_level);
}

export function getExportYearOptions(sections: Section[]): ExportOption[] {
  const counts = new Map<number, number>();
  for (const section of sections) {
    const year = explicitYearLevel(section);
    if (year !== undefined) counts.set(year, (counts.get(year) || 0) + 1);
  }
  return [...counts.entries()]
    .sort(([left], [right]) => left - right)
    .map(([year, count]) => ({ value: `YEAR_${year}`, label: `Year ${year}`, count }));
}

export function getExportSectionLabel(section: Section, sections: Section[]): string {
  const duplicate = sections.filter((candidate) => candidate.name.trim().toLocaleLowerCase() === section.name.trim().toLocaleLowerCase()).length > 1;
  return duplicate ? `${section.name} · ID ${section.id}` : section.name;
}

export function resolveAuthenticatedInstitutionId(userInstitutionId: unknown): number | null {
  if (typeof userInstitutionId !== 'number' && (typeof userInstitutionId !== 'string' || !/^\d+$/.test(userInstitutionId))) return null;
  const institutionId = Number(userInstitutionId);
  return Number.isInteger(institutionId) && institutionId > 0 ? institutionId : null;
}
