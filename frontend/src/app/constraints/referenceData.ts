import type { ConfiguredTimeSlot, Faculty, PeriodConfigSlot } from '@/lib/types';

export const MAX_SUPPORTED_RULE_PERIOD = 16;

const WEEKDAY_ORDER = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];

type ApiResult<T> = { data: T };

export interface ConstraintReferenceLoaders {
  periodConfigs: () => Promise<ApiResult<PeriodConfigSlot[]>>;
  configuredTimeSlots: () => Promise<ApiResult<ConfiguredTimeSlot[]>>;
  faculty: () => Promise<ApiResult<Faculty[]>>;
}

export interface ConstraintReferenceData {
  days: string[];
  periods: number[];
  facultyNames: string[];
  unsupportedPeriods: number[];
  errors: string[];
  warnings: string[];
}

export async function loadConstraintReferenceData(
  loaders: ConstraintReferenceLoaders,
): Promise<ConstraintReferenceData> {
  const [periodResult, slotResult, facultyResult] = await Promise.allSettled([
    loaders.periodConfigs(),
    loaders.configuredTimeSlots(),
    loaders.faculty(),
  ]);

  const errors: string[] = [];
  if (periodResult.status === 'rejected') errors.push('Academic calendar periods could not be loaded.');
  if (slotResult.status === 'rejected') errors.push('Configured teaching time slots could not be loaded.');
  if (facultyResult.status === 'rejected') errors.push('Faculty suggestions could not be loaded.');

  const periodRows = periodResult.status === 'fulfilled' && Array.isArray(periodResult.value?.data)
    ? periodResult.value.data
    : [];
  const slotRows = slotResult.status === 'fulfilled' && Array.isArray(slotResult.value?.data)
    ? slotResult.value.data
    : [];
  const facultyRows = facultyResult.status === 'fulfilled' && Array.isArray(facultyResult.value?.data)
    ? facultyResult.value.data
    : [];
  const rows = periodRows.length > 0 ? periodRows : slotRows;

  const foundDays = new Set<string>();
  const teachingPeriods = new Set<number>();
  for (const row of rows) {
    const day = String(row.day || '').trim().toUpperCase().slice(0, 3);
    if (WEEKDAY_ORDER.includes(day)) foundDays.add(day);

    const period = Number(row.period);
    if (row.is_blocked || !Number.isInteger(period) || period < 1) continue;
    teachingPeriods.add(period);
  }

  const unsupportedPeriods = [...teachingPeriods]
    .filter((period) => period > MAX_SUPPORTED_RULE_PERIOD)
    .sort((a, b) => a - b);
  const supportedPeriods = [...teachingPeriods]
    .filter((period) => period <= MAX_SUPPORTED_RULE_PERIOD)
    .sort((a, b) => a - b);
  const warnings: string[] = [];

  if (rows.length === 0 && periodResult.status === 'fulfilled' && slotResult.status === 'fulfilled') {
    warnings.push('No institutional calendar or teaching time slots are configured yet. Period-based custom rules have no available coordinates.');
  } else if (rows.length > 0 && supportedPeriods.length === 0 && unsupportedPeriods.length === 0) {
    warnings.push('The loaded calendar has no teaching-period coordinates. Period-based custom rules have no available coordinates.');
  }
  if (facultyResult.status === 'fulfilled' && facultyRows.length === 0) {
    warnings.push('No faculty records are configured. Faculty-name suggestions are unavailable, but custom names can still be entered.');
  }
  if (unsupportedPeriods.length > 0) {
    warnings.push(
      `The calendar includes period${unsupportedPeriods.length === 1 ? '' : 's'} ${unsupportedPeriods.map((period) => `P${period}`).join(', ')}, ` +
      `but custom-rule parameters support P1–P${MAX_SUPPORTED_RULE_PERIOD}. Configure periods within that supported range before using them in rules.`,
    );
  }

  return {
    days: WEEKDAY_ORDER.filter((day) => foundDays.has(day)),
    periods: supportedPeriods,
    facultyNames: [...new Set(facultyRows.map((faculty) => String(faculty.name || '').trim()).filter(Boolean))]
      .sort((a, b) => a.localeCompare(b)),
    unsupportedPeriods,
    errors,
    warnings,
  };
}
