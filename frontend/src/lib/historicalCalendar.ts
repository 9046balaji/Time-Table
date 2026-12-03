import { PeriodConfigSlot } from './types';

export type PeriodCalendarSnapshot = {
  schema_version?: number;
  shift_code?: string;
  shift_calendars?: Record<string, { teaching_slots?: Record<string, unknown>[]; blocked_intervals?: Record<string, unknown>[] }>;
  teaching_slots?: Record<string, unknown>[];
  blocked_intervals?: Record<string, unknown>[];
};

export function periodConfigsFromHistoricalSnapshot(
  snapshot: PeriodCalendarSnapshot,
  requestedShift?: string,
  academicYearId?: number,
): { shiftId: string; rows: PeriodConfigSlot[] } | null {
  const calendars = snapshot.schema_version === 2
    ? snapshot.shift_calendars
    : snapshot.shift_code
      ? { [snapshot.shift_code]: { teaching_slots: snapshot.teaching_slots, blocked_intervals: snapshot.blocked_intervals } }
      : undefined;
  if (!calendars || typeof calendars !== 'object') return null;

  const shifts = Object.keys(calendars);
  const requested = requestedShift?.trim().toUpperCase();
  const shift = requested && calendars[requested]
    ? requested
    : !requested && shifts.length === 1
      ? shifts[0]
      : undefined;
  if (!shift) return null;

  const calendar = calendars[shift];
  const teaching = calendar?.teaching_slots;
  const blocked = calendar?.blocked_intervals;
  if (!Array.isArray(teaching) || teaching.length === 0 || !Array.isArray(blocked)) return null;
  const rows = [...teaching, ...blocked].map((raw, index) => {
    const row = raw as Record<string, unknown>;
    if (typeof row.day !== 'string' || typeof row.start_time !== 'string' || typeof row.end_time !== 'string') return null;
    const period = Number(row.period);
    return {
      id: Number.isInteger(Number(row.id)) ? Number(row.id) : index + 1,
      academic_year_id: academicYearId,
      shift_id: shift,
      day: row.day,
      period: Number.isInteger(period) ? period : 0,
      slot_label: typeof row.slot_name === 'string' ? row.slot_name : null,
      start_time: row.start_time,
      end_time: row.end_time,
      duration_minutes: Number(row.duration_minutes) || 0,
      is_blocked: blocked.includes(raw) || row.is_blocked === true,
      interval_type: typeof row.interval_type === 'string' ? row.interval_type : (blocked.includes(raw) ? 'BLOCK' : 'TEACHING'),
    } satisfies PeriodConfigSlot;
  });
  if (rows.some((row) => row === null)) return null;
  return { shiftId: shift, rows: rows as PeriodConfigSlot[] };
}
