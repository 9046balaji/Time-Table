import { describe, expect, it } from 'vitest';
import { calculateScheduleOverview } from '../page';
import type { PeriodConfigSlot, Room, Section } from '@/lib/types';

const section = (id: number, name: string, shiftCode: string) => ({
  id,
  name,
  strength: 40,
  academic_year_id: 2027,
  is_active: true,
  shift_code: shiftCode,
}) as Section & { shift_code: string };

const room = {
  id: 5,
  code: 'R-5',
  capacity: 60,
  is_available: true,
  room_type: 'classroom',
} as Room;

const coordinate = (
  shiftCode: string,
  day: string,
  period: number,
  blocked = false,
  startTime = '08:30',
  endTime = '09:30',
) => ({
  id: period,
  academic_year_id: 2027,
  shift_id: shiftCode,
  day,
  period,
  slot_label: null,
  start_time: startTime,
  end_time: endTime,
  duration_minutes: 60,
  is_blocked: blocked,
  interval_type: blocked ? 'BREAK' : 'TEACHING',
}) as PeriodConfigSlot;

describe('dashboard calendar scope', () => {
  it('uses the saved booking shift despite later profile changes and rejects other years', () => {
    const entry = {
      section_id: 1, day: 'MON', period: 1, room: 'R-5', slot_shift_code: 'EARLY',
      slot_academic_year_id: 2027,
    };
    const overview = calculateScheduleOverview(
      [entry, { ...entry, slot_academic_year_id: 2026 }],
      [section(1, 'A', 'LATE')],
      [room],
      [{ shiftCode: 'EARLY', academicYearId: 2027, rows: [coordinate('EARLY', 'MON', 1)] }],
    );
    expect(overview.heatmapsByShift.EARLY.bookedRoomPeriods).toBe(1);
    expect(overview.excludedGridEntries).toBe(1);
  });

  it('keeps assignment checks when a historical calendar is absent', () => {
    const overview = calculateScheduleOverview(
      [{ section_id: 1, day: 'MON', period: 1, subject_code: 'MATH' }],
      [section(1, 'A', 'DAY')], [room], [],
    );
    expect(overview).toMatchObject({
      assignments: 1, representedSections: 1, missingRooms: 1, missingFaculty: 1,
      heatmapsByShift: {},
    });
  });

  it('uses configured day identifiers and periods beyond the legacy eight-period grid', () => {
    const overview = calculateScheduleOverview(
      [{ section_id: 1, section: 'A', day: 'FUNDAY', period: 9, room: 'R-5', subject_code: 'CS101' }],
      [section(1, 'A', 'LATE')],
      [room],
      [{
        shiftCode: 'LATE',
        academicYearId: 2027,
        rows: [coordinate('LATE', 'FUNDAY', 9), coordinate('LATE', 'FUNDAY', 10)],
      }],
    );

    expect(overview.bookedRoomPeriods).toBe(1);
    expect(overview.excludedGridEntries).toBe(0);
    expect(overview.heatmapsByShift.LATE.days).toEqual(['FUNDAY']);
    expect(overview.heatmapsByShift.LATE.periodsByDay.FUNDAY).toEqual([9, 10]);
    expect(overview.heatmapsByShift.LATE.counts.FUNDAY[9]).toBe(1);
  });

  it('keeps different shift calendars separate and excludes coordinates outside the saved calendar', () => {
    const overview = calculateScheduleOverview(
      [
        { section_id: 1, section: 'A', day: 'MON', period: 9, room: 'R-5', subject_code: 'CS101' },
        { section_id: 2, section: 'B', day: 'MON', period: 1, room: 'R-5', subject_code: 'CS102' },
        { section_id: 1, section: 'A', day: 'MON', period: 8, room: 'R-5', subject_code: 'CS103' },
      ],
      [section(1, 'A', 'LATE'), section(2, 'B', 'EARLY')],
      [room],
      [
        { shiftCode: 'LATE', academicYearId: 2027, rows: [coordinate('LATE', 'MON', 9)] },
        { shiftCode: 'EARLY', academicYearId: 2027, rows: [coordinate('EARLY', 'MON', 1)] },
      ],
    );

    expect(overview.bookedRoomPeriods).toBe(2);
    expect(overview.heatmapsByShift.LATE.counts.MON[9]).toBe(1);
    expect(overview.heatmapsByShift.EARLY.counts.MON[1]).toBe(1);
    expect(overview.excludedGridEntries).toBe(1);
  });

  it('does not treat a blocked coordinate as teaching time', () => {
    const overview = calculateScheduleOverview(
      [{ section_id: 1, section: 'A', day: 'MON', period: 2, room: 'R-5', subject_code: 'CS101' }],
      [section(1, 'A', 'REGULAR')],
      [room],
      [{
        shiftCode: 'REGULAR',
        academicYearId: 2027,
        rows: [coordinate('REGULAR', 'MON', 1), coordinate('REGULAR', 'MON', 2, true)],
      }],
    );

    expect(overview.bookedRoomPeriods).toBe(0);
    expect(overview.excludedGridEntries).toBe(1);
    expect(overview.heatmapsByShift.REGULAR.periodsByDay.MON).toEqual([1]);
  });

  it('counts a practical span only when adjacent teaching periods touch without a break', () => {
    const common = {
      entries: [{ section_id: 1, section: 'A', day: 'MON', period: 1, room: 'R-5', subject_code: 'CS201', span_periods: 2 }],
      sections: [section(1, 'A', 'REGULAR')],
      rooms: [room],
    };
    const adjacent = calculateScheduleOverview(
      common.entries,
      common.sections,
      common.rooms,
      [{
        shiftCode: 'REGULAR',
        academicYearId: 2027,
        rows: [coordinate('REGULAR', 'MON', 1, false, '08:30', '09:30'), coordinate('REGULAR', 'MON', 2, false, '09:30', '10:30')],
      }],
    );
    const broken = calculateScheduleOverview(
      common.entries,
      common.sections,
      common.rooms,
      [{
        shiftCode: 'REGULAR',
        academicYearId: 2027,
        rows: [coordinate('REGULAR', 'MON', 1, false, '08:30', '09:30'), coordinate('REGULAR', 'MON', 2, false, '10:00', '11:00')],
      }],
    );

    expect(adjacent.bookedRoomPeriods).toBe(2);
    expect(adjacent.excludedGridEntries).toBe(0);
    expect(broken.bookedRoomPeriods).toBe(0);
    expect(broken.excludedGridEntries).toBe(1);
  });
});
