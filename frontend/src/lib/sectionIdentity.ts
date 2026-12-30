export type SectionIdentityLike = string | {
  name?: unknown;
  section_name?: unknown;
  sectionName?: unknown;
  branch?: unknown;
  branch_id?: unknown;
  branch_code?: unknown;
  year?: unknown;
  year_level?: unknown;
};

const YEAR_CODES: Record<number, string> = {
  1: 'I',
  2: 'II',
  3: 'III',
  4: 'IV',
  5: 'V',
  6: 'VI',
};

const ROMAN_YEAR_CODES: Record<string, string> = {
  I: 'I',
  II: 'II',
  III: 'III',
  IV: 'IV',
  V: 'V',
  VI: 'VI',
};

function displayName(section: SectionIdentityLike): string {
  if (typeof section === 'string') return section.trim();
  return String(section?.name ?? section?.section_name ?? section?.sectionName ?? '').trim();
}

function yearCode(value: unknown): string | undefined {
  if (value === null || value === undefined || value === '') return undefined;
  const raw = String(value).trim().toUpperCase();
  const number = raw.match(/^(\d+)(?:ST|ND|RD|TH)?(?:\s+YEAR)?$/);
  if (number) return YEAR_CODES[Number(number[1])];
  const roman = raw.match(/^(VI|V|IV|III|II|I)(?:\s+YEAR)?$/);
  return roman ? ROMAN_YEAR_CODES[roman[1]] : undefined;
}

/** Resolve academic year from structured fields before legacy display-name tokens. */
export function getSectionYearCode(section: SectionIdentityLike): string | undefined {
  if (typeof section !== 'string') {
    const hasExplicitYear = section.year_level !== null && section.year_level !== undefined
      || section.year !== null && section.year !== undefined;
    const explicit = yearCode(section.year_level) ?? yearCode(section.year);
    if (hasExplicitYear) return explicit;
  }
  const match = displayName(section).toUpperCase().match(/^(VI|V|IV|III|II|I|\d+(?:ST|ND|RD|TH)?)(?=$|[\s\-_])/);
  if (!match) return undefined;
  return yearCode(match[1]);
}

/** Resolve branch identity from structured metadata before legacy name aliases. */
export function getSectionBranchCode(section: SectionIdentityLike): string | undefined {
  if (typeof section !== 'string') {
    const explicit = section.branch_code ?? section.branch;
    const normalized = String(explicit ?? '').trim().toUpperCase();
    if (normalized) return normalized;
    // A persisted branch link with no readable branch record is an integrity
    // gap. Do not paper over it by interpreting institution-specific labels.
    const persistedBranchId = Number(section.branch_id);
    if (Number.isInteger(persistedBranchId) && persistedBranchId > 0) return undefined;
  }

  const normalizedName = displayName(section).toUpperCase().replace(/\s+/g, '');
  const legacyAliases = ['MSC(DS)', 'BS(DS)', 'M.TECH', 'MTECH', 'CSBS', 'AIML', 'IOT', 'DS', 'CS'];
  const match = legacyAliases.find((alias) => normalizedName.includes(alias.replace(/\s+/g, '')));
  if (!match) return undefined;
  return match === 'MTECH' || match === 'M.TECH' ? 'M.TECH' : match;
}

export function getSectionCohortKey(section: SectionIdentityLike): string | undefined {
  const year = getSectionYearCode(section);
  const branch = getSectionBranchCode(section);
  return year && branch ? `${year}_${branch}` : undefined;
}
