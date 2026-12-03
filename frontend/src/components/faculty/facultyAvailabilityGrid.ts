const WEEKDAY_ORDER = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];

export const FACULTY_AVAILABILITY_STATES = ['AVAILABLE', 'PREFERRED', 'DISCOURAGED', 'UNAVAILABLE'] as const;
export type FacultyAvailabilityState = typeof FACULTY_AVAILABILITY_STATES[number];
export type FacultyAvailabilityDay = number[] | Record<string, FacultyAvailabilityState>;
export type FacultyAvailabilityPolicy = Record<string, FacultyAvailabilityDay>;
export type FacultyAvailabilityGrid = Record<string, number[]>;

export function facultyAvailabilityState(policy: FacultyAvailabilityPolicy, day: string, period: number): FacultyAvailabilityState {
  const rule = policy[day];
  if (Array.isArray(rule)) return rule.includes(period) ? 'AVAILABLE' : 'UNAVAILABLE';
  return rule?.[String(period)] ?? 'AVAILABLE';
}

export function setFacultyAvailabilityState(
  policy: FacultyAvailabilityPolicy, day: string, period: number, state: FacultyAvailabilityState,
): FacultyAvailabilityPolicy {
  const current = policy[day];
  const nextDay: Record<string, FacultyAvailabilityState> = Array.isArray(current)
    ? Object.fromEntries(Array.from({ length: 16 }, (_, index) => index + 1)
      .filter((candidate) => !current.includes(candidate)).map((candidate) => [String(candidate), 'UNAVAILABLE' as const]))
    : { ...(current ?? {}) };
  if (state === 'AVAILABLE') delete nextDay[String(period)];
  else nextDay[String(period)] = state;
  const next = { ...policy };
  if (Object.keys(nextDay).length) next[day] = nextDay;
  else delete next[day];
  return next;
}
type CalendarSlot = { day: string; period?: number | null; is_blocked?: boolean };

export function buildFacultyAvailabilityGrid(
  periodConfigs: CalendarSlot[],
  legacySlots: CalendarSlot[],
  institutionDefaults?: { working_days: string[]; daily_periods: number } | null,
): FacultyAvailabilityGrid | null {
  const grid = new Map<string, Set<number>>();
  const addSlot = (rawDay: unknown, rawPeriod: unknown, isBlocked: boolean) => {
    const day = String(rawDay || '').trim().toUpperCase().slice(0, 3);
    const period = Number(rawPeriod);
    if (isBlocked || !WEEKDAY_ORDER.includes(day) || !Number.isInteger(period) || period < 1 || period > 16) return;
    const periods = grid.get(day) ?? new Set<number>();
    periods.add(period);
    grid.set(day, periods);
  };

  for (const row of periodConfigs) addSlot(row.day, row.period, Boolean(row.is_blocked));
  for (const row of legacySlots) addSlot(row.day, row.period, Boolean(row.is_blocked));

  if (grid.size === 0 && institutionDefaults) {
    const dailyPeriods = institutionDefaults.daily_periods;
    if (Number.isInteger(dailyPeriods) && dailyPeriods >= 1 && dailyPeriods <= 16) {
      for (const rawDay of institutionDefaults.working_days) {
        const day = String(rawDay || '').trim().toUpperCase().slice(0, 3);
        if (WEEKDAY_ORDER.includes(day)) {
          grid.set(day, new Set(Array.from({ length: dailyPeriods }, (_, index) => index + 1)));
        }
      }
    }
  }

  if (grid.size === 0) return null;
  return Object.fromEntries(
    WEEKDAY_ORDER
      .filter((day) => grid.has(day))
      .map((day) => [day, Array.from(grid.get(day) || []).sort((left, right) => left - right)]),
  );
}
