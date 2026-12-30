import { getSectionYearCode } from './sectionIdentity';

export const UNKNOWN_SCHEDULE_YEAR = 'UNKNOWN';
export const UNKNOWN_SCHEDULE_BRANCH = 'UNKNOWN';
export const UNKNOWN_SCHEDULE_SHIFT = 'UNKNOWN';

export interface ScheduleSectionRecord {
  id?: unknown;
  name?: unknown;
  section_name?: unknown;
  branch_id?: unknown;
  branch_code?: unknown;
  branch_name?: unknown;
  branch?: unknown;
  year?: unknown;
  year_level?: unknown;
  shift_code?: unknown;
  academic_year_id?: unknown;
  academic_year_label?: unknown;
}

export interface ScheduleFilterOption {
  value: string;
  label: string;
}

export interface ScheduleCohortOption extends ScheduleFilterOption {
  sectionNames: string[];
  sortYear: number;
  shiftCode: string;
}

export interface ScheduleFacultyFilterOption extends ScheduleFilterOption {
  kind: 'DEPARTMENT' | 'DEPARTMENT_ID' | 'BRANCH' | 'UNASSIGNED';
  matchValue: string;
  matchAliases?: string[];
  departmentIds?: string[];
  branchIds?: string[];
}

export interface ScheduleFacultyRecord {
  department?: unknown;
  dept_id?: unknown;
  branch?: unknown;
  branch_id?: unknown;
  branch_code?: unknown;
  branch_name?: unknown;
}

export interface ScheduleDepartmentRecord {
  id?: unknown;
  code?: unknown;
  name?: unknown;
}

export interface ScheduleBranchRecord {
  id?: unknown;
  code?: unknown;
  name?: unknown;
}

const ROMAN_YEAR_VALUES: Record<number, string> = {
  1: 'I',
  2: 'II',
  3: 'III',
  4: 'IV',
  5: 'V',
  6: 'VI',
};

const ROMAN_YEAR_NUMBERS: Record<string, number> = Object.fromEntries(
  Object.entries(ROMAN_YEAR_VALUES).map(([number, roman]) => [roman, Number(number)]),
);

function recordOf(section: ScheduleSectionRecord | string | null | undefined): ScheduleSectionRecord | undefined {
  return section && typeof section === 'object' ? section : undefined;
}

function normalized(value: unknown): string {
  return String(value ?? '').trim().toUpperCase();
}

function numericYear(value: unknown): number | undefined {
  if (typeof value === 'number' && Number.isInteger(value) && value > 0) return value;
  const raw = String(value ?? '').trim().toUpperCase();
  const match = raw.match(/^(?:YEAR\s*)?(\d+)(?:ST|ND|RD|TH)?(?:\s*YEAR)?$/);
  return match ? Number(match[1]) : undefined;
}

export function getScheduleYearValue(section: ScheduleSectionRecord | string | null | undefined): string {
  const record = recordOf(section);
  const hasExplicitYear = record?.year !== null && record?.year !== undefined
    || record?.year_level !== null && record?.year_level !== undefined;
  const explicit = numericYear(record?.year) ?? numericYear(record?.year_level);
  if (hasExplicitYear) return explicit ? ROMAN_YEAR_VALUES[explicit] ?? String(explicit) : UNKNOWN_SCHEDULE_YEAR;

  // Keep compatibility with legacy section records that encode the year in their name.
  return (getSectionYearCode(section || '') as string | undefined) ?? UNKNOWN_SCHEDULE_YEAR;
}

export function getScheduleYearSortValue(value: string): number {
  if (value === UNKNOWN_SCHEDULE_YEAR) return Number.MAX_SAFE_INTEGER;
  const numeric = Number(value);
  return Number.isInteger(numeric) && numeric > 0 ? numeric : ROMAN_YEAR_NUMBERS[value] ?? Number.MAX_SAFE_INTEGER;
}

export function getScheduleYearLabel(value: string): string {
  if (value === UNKNOWN_SCHEDULE_YEAR) return 'Unassigned year';
  if (/^\d+$/.test(value)) return `Year ${value}`;
  const yearNumber = getScheduleYearSortValue(value);
  return yearNumber === Number.MAX_SAFE_INTEGER ? `Year ${value}` : `${value} Year`;
}

function branchParts(section: ScheduleSectionRecord | string | null | undefined): {
  value: string;
  label: string;
} {
  const record = recordOf(section);
  if (!record) return { value: UNKNOWN_SCHEDULE_BRANCH, label: 'Unassigned branch' };

  const nestedBranch = record.branch && typeof record.branch === 'object'
    ? record.branch as Record<string, unknown>
    : undefined;
  const code = normalized(record.branch_code ?? nestedBranch?.code ?? (typeof record.branch === 'string' ? record.branch : undefined));
  const branchName = String(record.branch_name ?? nestedBranch?.name ?? '').trim();
  const id = record.branch_id ?? nestedBranch?.id;

  if (id !== null && id !== undefined && String(id).trim()) {
    return { value: `ID:${String(id).trim()}`, label: branchName || code || `Branch ${String(id).trim()}` };
  }
  if (code) return { value: `CODE:${code}`, label: branchName || code };
  if (branchName) return { value: `NAME:${normalized(branchName)}`, label: branchName };
  return { value: UNKNOWN_SCHEDULE_BRANCH, label: 'Unassigned branch' };
}

export function getScheduleBranchValue(section: ScheduleSectionRecord | string | null | undefined): string {
  return branchParts(section).value;
}

export function getScheduleBranchLabel(section: ScheduleSectionRecord | string | null | undefined): string {
  return branchParts(section).label;
}

export function getScheduleCohortKey(section: ScheduleSectionRecord | string | null | undefined): string {
  const shiftCode = normalized(recordOf(section)?.shift_code) || UNKNOWN_SCHEDULE_SHIFT;
  const academicYearId = recordOf(section)?.academic_year_id;
  const academicPeriod = academicYearId !== null && academicYearId !== undefined && String(academicYearId).trim()
    ? String(academicYearId).trim()
    : 'UNASSIGNED';
  return `period:${encodeURIComponent(academicPeriod)}|year:${encodeURIComponent(getScheduleYearValue(section))}|branch:${encodeURIComponent(getScheduleBranchValue(section))}|shift:${encodeURIComponent(shiftCode)}`;
}

function getScheduleAcademicPeriodLabel(section: ScheduleSectionRecord | string | null | undefined): string {
  const record = recordOf(section);
  const explicitLabel = String(record?.academic_year_label ?? '').trim();
  if (explicitLabel) return explicitLabel;
  const academicYearId = record?.academic_year_id;
  return academicYearId !== null && academicYearId !== undefined && String(academicYearId).trim()
    ? `Period ${String(academicYearId).trim()}`
    : 'Unassigned period';
}

function getScheduleShiftLabel(section: ScheduleSectionRecord | string | null | undefined): string {
  const shiftCode = normalized(recordOf(section)?.shift_code);
  return shiftCode || 'Unassigned shift';
}

export function getScheduleScopeOptions(sections: Array<ScheduleSectionRecord | string>): {
  years: ScheduleFilterOption[];
  branches: ScheduleFilterOption[];
} {
  const years = new Map<string, ScheduleFilterOption>();
  const branches = new Map<string, ScheduleFilterOption>();

  sections.forEach((section) => {
    const year = getScheduleYearValue(section);
    years.set(year, { value: year, label: getScheduleYearLabel(year) });

    const branch = branchParts(section);
    branches.set(branch.value, { value: branch.value, label: branch.label });
  });

  return {
    years: [...years.values()].sort((a, b) => getScheduleYearSortValue(a.value) - getScheduleYearSortValue(b.value)),
    branches: [...branches.values()].sort((a, b) => a.label.localeCompare(b.label, undefined, { sensitivity: 'base' })),
  };
}

export function getScheduleCohortOptions(sections: Array<ScheduleSectionRecord | string>): ScheduleCohortOption[] {
  const cohorts = new Map<string, ScheduleCohortOption>();
  sections.forEach((section) => {
    const key = getScheduleCohortKey(section);
    const option = cohorts.get(key) ?? {
      value: key,
      label: `${getScheduleAcademicPeriodLabel(section)} · ${getScheduleYearLabel(getScheduleYearValue(section))} · ${getScheduleBranchLabel(section)} · ${getScheduleShiftLabel(section)}`,
      sectionNames: [],
      sortYear: getScheduleYearSortValue(getScheduleYearValue(section)),
      shiftCode: normalized(recordOf(section)?.shift_code) || UNKNOWN_SCHEDULE_SHIFT,
    };
    const record = recordOf(section);
    const name = String(record?.name ?? record?.section_name ?? (typeof section === 'string' ? section : '')).trim();
    if (name && !option.sectionNames.includes(name)) option.sectionNames.push(name);
    cohorts.set(key, option);
  });

  return [...cohorts.values()].sort((a, b) => a.sortYear - b.sortYear || a.label.localeCompare(b.label, undefined, { sensitivity: 'base' }));
}

export function getScheduleFacultyDepartmentOptions(
  faculty: ScheduleFacultyRecord[],
  sections: Array<ScheduleSectionRecord | string>,
  departments: ScheduleDepartmentRecord[] = [],
  branches: ScheduleBranchRecord[] = [],
): ScheduleFacultyFilterOption[] {
  const options = new Map<string, ScheduleFacultyFilterOption>();
  const departmentOptionById = new Map<string, string>();

  const addOption = (option: ScheduleFacultyFilterOption) => {
    const previous = options.get(option.value);
    if (!previous) {
      options.set(option.value, {
        ...option,
        matchAliases: [...new Set(option.matchAliases ?? [])],
        departmentIds: [...new Set(option.departmentIds ?? [])],
        branchIds: [...new Set(option.branchIds ?? [])],
      });
      return;
    }
    previous.matchAliases = [...new Set([...(previous.matchAliases ?? []), ...(option.matchAliases ?? [])])];
    previous.departmentIds = [...new Set([...(previous.departmentIds ?? []), ...(option.departmentIds ?? [])])];
    previous.branchIds = [...new Set([...(previous.branchIds ?? []), ...(option.branchIds ?? [])])];
  };

  departments.forEach((department) => {
    const id = department.id === null || department.id === undefined ? '' : String(department.id).trim();
    const code = normalized(department.code);
    const name = String(department.name ?? '').trim();
    const aliases = [code, normalized(name)].filter(Boolean);
    if (!id && !aliases.length) return;
    const value = id ? `DEPARTMENT_ID:${encodeURIComponent(id)}` : `DEPARTMENT:${encodeURIComponent(aliases[0])}`;
    const label = code && name
      ? `Department · ${code} — ${name}`
      : aliases.length
        ? `Department · ${name || code}`
        : `Unassigned department (ID ${id})`;
    addOption({
      value,
      label,
      kind: aliases.length ? 'DEPARTMENT' : 'DEPARTMENT_ID',
      matchValue: aliases[0] || id,
      matchAliases: aliases,
      departmentIds: id ? [id] : [],
    });
    if (id) departmentOptionById.set(id, value);
  });

  let hasUnassignedDepartment = false;

  faculty.forEach((member) => {
    const department = String(member.department ?? '').trim();
    const departmentId = member.dept_id === null || member.dept_id === undefined
      ? ''
      : String(member.dept_id).trim();

    if (departmentId && departmentOptionById.has(departmentId)) {
      const option = options.get(departmentOptionById.get(departmentId)!)!;
      option.matchAliases = [...new Set([...(option.matchAliases ?? []), normalized(department)])].filter(Boolean);
      if (department && option.kind === 'DEPARTMENT_ID') {
        option.kind = 'DEPARTMENT';
        option.matchValue = normalized(department);
        option.label = `Department · ${department} (ID ${departmentId})`;
      }
    } else if (department || departmentId) {
      const aliases = [normalized(department)].filter(Boolean);
      const value = departmentId
        ? `DEPARTMENT_ID:${encodeURIComponent(departmentId)}`
        : `DEPARTMENT:${encodeURIComponent(aliases[0])}`;
      addOption({
        value,
        label: department ? `Department · ${department}${departmentId ? ` (ID ${departmentId})` : ''}` : `Unassigned department (ID ${departmentId})`,
        kind: department ? 'DEPARTMENT' : 'DEPARTMENT_ID',
        matchValue: aliases[0] || departmentId,
        matchAliases: aliases,
        departmentIds: departmentId ? [departmentId] : [],
      });
      if (departmentId) departmentOptionById.set(departmentId, value);
    } else {
      hasUnassignedDepartment = true;
    }
  });

  if (hasUnassignedDepartment) {
    addOption({
      value: 'UNASSIGNED_DEPARTMENT',
      label: 'Unassigned department',
      kind: 'UNASSIGNED',
      matchValue: 'DEPARTMENT',
    });
  }

  const sectionBranchOptions = getScheduleScopeOptions(sections).branches;
  const branchMetadata = [
    ...branches.map((branch) => ({
      id: branch.id,
      code: branch.code,
      name: branch.name,
    })),
    ...faculty.map((member) => ({
      id: member.branch_id ?? (member.branch && typeof member.branch === 'object' ? (member.branch as Record<string, unknown>).id : undefined),
      code: member.branch_code ?? (member.branch && typeof member.branch === 'object'
        ? (member.branch as Record<string, unknown>).code
        : typeof member.branch === 'string' ? member.branch : undefined),
      name: member.branch_name ?? (member.branch && typeof member.branch === 'object' ? (member.branch as Record<string, unknown>).name : undefined),
    })),
  ];
  const branchOptionsByIdentity = new Map<string, ScheduleFacultyFilterOption>();
  branchMetadata.forEach((branch) => {
    const id = branch.id === null || branch.id === undefined ? '' : String(branch.id).trim();
    const code = normalized(branch.code);
    const name = String(branch.name ?? '').trim();
    const aliases = [code, normalized(name)].filter(Boolean);
    if (!id && !aliases.length) return;
    const identity = id ? `ID:${id}` : code ? `CODE:${code}` : `NAME:${aliases[0]}`;
    const value = `BRANCH:${encodeURIComponent(identity)}`;
    const label = code && name ? `Branch · ${code} — ${name}` : name ? `Branch · ${name}` : code ? `Branch · ${code}` : `Unassigned branch (ID ${id})`;
    const matchAliases = [
      ...aliases,
      id ? `ID:${id}` : '',
      code ? `CODE:${code}` : '',
      name ? `NAME:${normalized(name)}` : '',
    ].filter(Boolean);
    const option: ScheduleFacultyFilterOption = {
      value,
      label,
      kind: 'BRANCH',
      matchValue: identity,
      matchAliases,
      branchIds: id ? [id] : [],
    };
    addOption(option);
    [identity, ...matchAliases].forEach((key) => branchOptionsByIdentity.set(normalized(key), options.get(value)!));
  });

  sectionBranchOptions.forEach((branch) => {
    if (branchOptionsByIdentity.has(normalized(branch.value))) return;
    const identity = branch.value;
    addOption({
      value: `BRANCH:${encodeURIComponent(identity)}`,
      label: `Branch · ${branch.label}`,
      kind: 'BRANCH',
      matchValue: identity,
      matchAliases: [normalized(branch.label), normalized(branch.value)],
    });
  });

  return [...options.values()].sort((a, b) => a.label.localeCompare(b.label, undefined, { sensitivity: 'base' }));
}

export function matchesScheduleFacultyDepartmentFilter(
  faculty: ScheduleFacultyRecord,
  selectedValue: string,
  options: ScheduleFacultyFilterOption[],
  taughtBranches?: Set<string>,
): boolean {
  if (selectedValue === 'ALL') return true;
  const option = options.find((item) => item.value === selectedValue);
  if (!option) return false;

  const department = normalized(faculty.department);
  const departmentId = faculty.dept_id === null || faculty.dept_id === undefined
    ? ''
    : String(faculty.dept_id).trim();

  if (option.kind === 'DEPARTMENT') {
    return (department === option.matchValue || Boolean(department && option.matchAliases?.includes(department)))
      || Boolean(departmentId && option.departmentIds?.includes(departmentId));
  }
  if (option.kind === 'DEPARTMENT_ID') return departmentId === option.matchValue;
  if (option.kind === 'BRANCH') {
    const nestedBranch = faculty.branch && typeof faculty.branch === 'object'
      ? faculty.branch as Record<string, unknown>
      : undefined;
    const rawBranchId = faculty.branch_id ?? nestedBranch?.id;
    const branchId = rawBranchId === null || rawBranchId === undefined ? '' : String(rawBranchId).trim();
    const directBranchCode = normalized(faculty.branch_code ?? nestedBranch?.code ?? (typeof faculty.branch === 'string' ? faculty.branch : undefined));
    return Boolean(taughtBranches?.has(option.matchValue))
      || Boolean(taughtBranches && option.matchAliases?.some((alias) => taughtBranches.has(alias)))
      || Boolean(branchId && option.branchIds?.includes(branchId))
      || Boolean(directBranchCode && option.matchAliases?.includes(directBranchCode))
      || Boolean(department && option.matchAliases?.includes(department));
  }
  return !department && !departmentId;
}
