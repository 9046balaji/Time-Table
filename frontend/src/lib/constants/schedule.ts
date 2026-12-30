/**
 * Canonical Academic Schedule Constants & Structures
 * VFSTR School of Computing and Informatics — Department of ACSE
 * 
 * Centralized source of truth for Discrete Periods, Breaks, Days, and Diurnal Blocks.
 * Replaces 8 duplicated definitions previously scattered across components.
 */

export interface PeriodDefinition {
  id: number | null;
  label: string;
  time: string;
  start?: string;
  end?: string;
  isBreak?: boolean;
}

export interface DayDefinition {
  code: string;
  name: string;
  num: number;
}

/**
 * LEGACY 6x8 DEFAULT FALLBACK (do not use for configured institutional grids).
 * Prefer the active tenant calendar returned by `/api/v1/institutions/{id}/effective-config`.
 * 8 Teaching Periods + Morning Break (09:55-10:10) + Lunch Break (12:40-13:40)
 */
export const PERIODS: readonly PeriodDefinition[] = [
  { id: 1,    label: "1",     time: "08:15 - 09:05", start: "08:15", end: "09:05" },
  { id: 2,    label: "2",     time: "09:05 - 09:55", start: "09:05", end: "09:55" },
  { id: null, label: "BREAK", time: "09:55 - 10:10", isBreak: true },
  { id: 3,    label: "3",     time: "10:10 - 11:00", start: "10:10", end: "11:00" },
  { id: 4,    label: "4",     time: "11:00 - 11:50", start: "11:00", end: "11:50" },
  { id: 5,    label: "5",     time: "11:50 - 12:40", start: "11:50", end: "12:40" },
  { id: null, label: "LUNCH", time: "12:40 - 01:40", isBreak: true },
  { id: 6,    label: "6",     time: "01:40 - 02:30", start: "13:40", end: "14:30" },
  { id: 7,    label: "7",     time: "02:30 - 03:20", start: "14:30", end: "15:20" },
  { id: 8,    label: "8",     time: "03:20 - 04:05", start: "15:20", end: "16:05" },
] as const;

/**
 * Only active teaching periods (1 through 8) excluding lunch and morning break
 */
export const TEACHING_PERIODS: readonly PeriodDefinition[] = PERIODS.filter(
  (p) => p.id !== null && !p.isBreak
);

/**
 * Standard 6-day academic instructional week (Monday through Saturday)
 */
export const DAYS: readonly DayDefinition[] = [
  { code: "MON", name: "Monday",    num: 1 },
  { code: "TUE", name: "Tuesday",   num: 2 },
  { code: "WED", name: "Wednesday", num: 3 },
  { code: "THU", name: "Thursday",  num: 4 },
  { code: "FRI", name: "Friday",    num: 5 },
  { code: "SAT", name: "Saturday",  num: 6 },
] as const;

export const DAY_CODES = ["MON", "TUE", "WED", "THU", "FRI", "SAT"] as const;
export type DayCode = typeof DAY_CODES[number];

/**
 * Pedagogical diurnal blocks:
 * - Group 1 (Periods 1-2): Early morning session
 * - Group 2 (Periods 3-5): Mid-day pre-lunch core lecture session
 * - Group 3 (Periods 6-8): Afternoon laboratory and practical session
 */
export const PERIOD_GROUPS = [
  [1, 2],
  [3, 4, 5],
  [6, 7, 8],
] as const;

/**
 * Helper utilities
 */
export function isBreakPeriod(periodId: number | null | undefined): boolean {
  return periodId === null || periodId === undefined;
}

export function getPeriodById(periodId: number): PeriodDefinition | undefined {
  return PERIODS.find((p) => p.id === periodId);
}

export function getPeriodTime(periodId: number): string {
  const p = getPeriodById(periodId);
  return p?.time || `Period ${periodId}`;
}

export function getDayByCode(dayCode: string): DayDefinition | undefined {
  return DAYS.find((d) => d.code === dayCode.toUpperCase());
}

export function getDayName(dayCode: string): string {
  const d = getDayByCode(dayCode);
  return d?.name || dayCode;
}
