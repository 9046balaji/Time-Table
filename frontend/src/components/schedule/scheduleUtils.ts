import { SlotEntry } from "@/components/timetable/TimetableGrid";
import { Faculty } from "@/lib/types";

export interface ComparisonInsights {
  sharedFaculty: string[];
  roomClashes: number;
  facultyClashes: number;
  commonFreePeriods: number;
  simultaneousLabs: number;
  totalSlotsA: number;
  totalSlotsB: number;
  slotMapA: Map<string, SlotEntry>;
  slotMapB: Map<string, SlotEntry>;
}

export interface FreeVenueParams {
  allVersionSlots: any[];
  cohortAllSlots: any[];
  inspectDay: string;
  inspectPeriod: number;
  roomList: any[];
  facultyList: Faculty[];
  inspectorSearchQuery: string;
  inspectorRoomTypeFilter: string;
}

export interface FreeVenueResult {
  vacantRooms: any[];
  availableFaculty: Faculty[];
  occupiedRoomsCount: number;
  totalRoomsCount?: number;
  allPhysicalRooms?: any[];
}


// Runtime cache for PostgreSQL rooms
let runtimeRoomsCache: Map<string, { isLab: boolean }> | null = null;

export function updateRoomsRuntimeCache(rooms: any[]) {
  if (!rooms || rooms.length === 0) return;
  const map = new Map<string, { isLab: boolean }>();
  for (const r of rooms) {
    const code = String(r.code || r.room_number || r.name || "").trim().toUpperCase();
    const rType = String(r.room_type || r.type || "").toUpperCase();
    const isLab = Boolean(r.is_lab || rType.includes("LAB") || rType.includes("GPU"));
    map.set(code, { isLab });
    map.set(code.replace(/[\s-]/g, ""), { isLab });
  }
  runtimeRoomsCache = map;
}

export function isLabVenue(roomStr: string, roomList?: any[]): boolean {
  if (!roomStr) return false;
  const clean = roomStr.trim().toUpperCase();
  const norm = clean.replace(/[\s-]/g, "");

  // 1. Dynamic database room type check from explicit roomList argument
  if (roomList && roomList.length > 0) {
    const found = roomList.find((r: any) => {
      const code = String(r.code || r.room_number || r.name || "").trim().toUpperCase();
      return code === clean || code.replace(/[\s-]/g, "") === norm;
    });
    if (found) {
      if (found.is_lab !== undefined) return Boolean(found.is_lab);
      const rType = String(found.room_type || found.type || "").toUpperCase();
      return rType.includes("LAB") || rType.includes("GPU");
    }
  }

  // 2. Runtime rooms cache populated from PostgreSQL
  if (runtimeRoomsCache && runtimeRoomsCache.size > 0) {
    if (runtimeRoomsCache.has(clean)) return runtimeRoomsCache.get(clean)!.isLab;
    if (runtimeRoomsCache.has(norm)) return runtimeRoomsCache.get(norm)!.isLab;
  }

  // 3. Fallback name-based indicator
  return clean.includes("LAB") || clean.includes("GPU");
}

/**
 * Accurately determines subjectType and standardizes display code
 */
function resolveSlotTypeAndCode(
  rawSlot: any,
  rawSubj: string,
  roomCode: string
): { subType: SlotEntry['subjectType']; subjectCode: string; spanPeriods: number } {
  const rawType = String(rawSlot.entry_type || rawSlot.type || rawSlot.subject_type || rawSlot.subjectType || rawSlot.entryType || "").trim().toUpperCase();
  const subjUpper = rawSubj.trim().toUpperCase();
  let cleanCode = rawSubj.trim() || "LECTURE";

  let subType: SlotEntry['subjectType'] = "L";

  if (rawType === "P" || rawType === "LAB" || rawSubj.includes("(P)") || subjUpper.includes("LAB")) {
    subType = "P";
  } else if (rawType === "T" || rawType === "TUT" || rawType === "TUTORIAL" || rawSubj.includes("(T)") || rawSubj.includes("(T&P)")) {
    subType = "T";
  } else if (rawType === "LIBRARY" || rawType === "LIB" || subjUpper.includes("LIBRARY") || subjUpper === "LIB") {
    subType = "LIBRARY";
  } else if (rawType === "COUNSEL" || rawType === "COUNSELLING" || rawType === "MENTOR" || subjUpper.includes("COUNSEL") || subjUpper.includes("MENTOR")) {
    subType = "COUNSELLING";
  } else if (rawType === "CRT" || rawType === "SKILL" || subjUpper.includes("CRT") || subjUpper === "CC" || subjUpper.startsWith("CC ") || subjUpper.endsWith(" CC")) {
    subType = "CRT";
  } else if (["MINORS_HONORS", "SL_EL", "OE", "IDP", "MINORHONOR"].includes(rawType) || subjUpper.includes("SL/EL") || subjUpper.includes("SELF LEARNING") || subjUpper.includes("MINOR") || subjUpper.includes("HONOR")) {
    subType = (rawType === "MINORHONOR" ? "MINORS_HONORS" : rawType) as SlotEntry['subjectType'] || "SPECIAL";
  } else if (isLabVenue(roomCode) && !subjUpper.includes("(T)") && !subjUpper.includes("TUT")) {
    subType = "P";
  }

  // Standardize display subject code so (P) and (T) are explicit and unambiguous
  if (subType === "P" && !cleanCode.includes("(P)") && !cleanCode.includes("LAB")) {
    cleanCode = `${cleanCode} (P)`;
  } else if (subType === "T" && !cleanCode.includes("(T)") && !cleanCode.includes("(T&P)") && !cleanCode.includes("TUT")) {
    cleanCode = `${cleanCode} (T)`;
  }

  const span = Number(rawSlot.span_periods || rawSlot.spanPeriods || (subType === "P" ? 2 : 1)) || 1;

  return { subType, subjectCode: cleanCode, spanPeriods: span };
}

/**
 * Maps raw backend slots into the standard SlotEntry interface.
 */
export function mapRawSlotsToSlotEntries(rawSlots: any[]): SlotEntry[] {
  return (rawSlots || []).map((s: any, idx: number) => {
    const rawFac = s.faculty || s.faculty_names || s.faculty_candidates || s.faculty_assigned;
    let facList: string[] = [];
    if (Array.isArray(rawFac)) {
      facList = rawFac.map((f: any) => String(f).trim()).filter(Boolean);
    } else if (typeof rawFac === 'string' && rawFac.trim()) {
      facList = rawFac.split(',').map((f: string) => f.trim()).filter(Boolean);
    } else if (s.facultyName || s.instructor) {
      facList = [String(s.facultyName || s.instructor).trim()];
    }

    const facStr: string = typeof s.faculty === 'string' && s.faculty
      ? s.faculty
      : (facList.length > 0 ? facList.join(', ') : (s.facultyName || ''));

    const subjCode: string = String(s.subjectCode || s.subject_code || s.raw_subject_text || s.subject || 'LECTURE');
    const subjName: string = String(s.subjectName || s.subject_name || s.name || s.subject || subjCode);
    const roomStr: string = String(s.room || s.room_code || '');

    const { subType, subjectCode, spanPeriods } = resolveSlotTypeAndCode(s, subjCode, roomStr);

    return {
      id: String(s.id || idx),
      day: s.day,
      period: Number(s.period),
      subjectCode,
      subjectName: subjName,
      roomCode: roomStr,
      facultyName: facStr,
      facultyNames: facList,
      sectionName: String(s.section || s.section_name || ''),
      subjectType: subType,
      spanPeriods,
      hasClash: Boolean(s.has_clash),
      clashReason: String(s.clash_reason || ''),
    };
  });
}

/**
 * Maps faculty timetable slots into SlotEntry interface with fallbacks.
 * Backend response shape: { entries: [{id, section, day, period, subject, room, faculty: string[], entry_type}] }
 */
export function getFacultyGridEntries(
  facultyTimetableData: any,
  activeFacultyObject: Faculty | null,
  cohortAllSlots: any[]
): SlotEntry[] {
  function normalizeFacName(name: string): string {
    if (!name) return '';
    return name
      .replace(/^(Dr|Prof|Mr|Ms|Mrs|Smt|Sri|DR|PROF|MR|MS|MRS|SMT|SRI)\.?\s*/i, '')
      .replace(/[^a-zA-Z0-9]/g, ' ')
      .trim()
      .toLowerCase();
  }

  // Primary: use entries/slots from direct faculty API response (only if matching selected faculty)
  let raw: any[] = [];
  if (facultyTimetableData) {
    const dataFacId = facultyTimetableData.faculty_id;
    const isMatchingFac = !dataFacId || !activeFacultyObject?.id || String(dataFacId) === String(activeFacultyObject.id);
    if (isMatchingFac) {
      raw = facultyTimetableData.entries || facultyTimetableData.slots || [];
    }
  }

  // Fallback: filter from allVersionSlots / cohortAllSlots by faculty ID, name, or raw_subject_text
  if ((!raw || raw.length === 0) && activeFacultyObject && cohortAllSlots.length > 0) {
    const targetClean = normalizeFacName(activeFacultyObject.name);
    const targetToks = targetClean.split(/\s+/).filter((t: string) => t.length >= 2);

    raw = cohortAllSlots.filter((s: any) => {
      // 1. Match by faculty ID (most reliable)
      if (activeFacultyObject.id) {
        const sFids = Array.isArray(s.faculty_ids)
          ? s.faculty_ids
          : s.faculty_id
          ? [s.faculty_id]
          : [];
        if (sFids.some((fid: any) => String(fid) === String(activeFacultyObject.id))) {
          return true;
        }
      }

      // 2. Match by faculty name list
      const rawFacList: string[] = Array.isArray(s.faculty)
        ? s.faculty
        : Array.isArray(s.facultyNames)
        ? s.facultyNames
        : Array.isArray(s.faculty_names)
        ? s.faculty_names
        : typeof s.faculty === 'string' && s.faculty
        ? [s.faculty]
        : typeof s.facultyName === 'string' && s.facultyName
        ? [s.facultyName]
        : [];

      const isNameMatch = rawFacList.some((fn: string) => {
        const fnClean = normalizeFacName(fn);
        if (!fnClean || !targetClean) return false;
        if (fnClean === targetClean || fnClean.includes(targetClean) || targetClean.includes(fnClean)) return true;
        const fnToks = new Set(fnClean.split(/\s+/).filter((t: string) => t.length >= 2));
        const common = targetToks.filter((t: string) => fnToks.has(t));
        const longCommon = common.filter((t: string) => t.length >= 3);
        if (longCommon.length >= 1 && (common.length >= Math.max(1, targetToks.length - 1) || common.length >= Math.max(1, fnToks.size - 1))) {
          return true;
        }
        return false;
      });
      if (isNameMatch) return true;

      // 3. Match if faculty name is embedded in raw_subject_text or subject
      const rawSubj = String(s.raw_subject_text || s.subject || '');
      if (rawSubj && targetClean) {
        const subjNorm = normalizeFacName(rawSubj);
        if (subjNorm.includes(targetClean)) return true;
      }

      return false;
    });
  }

  return (raw || []).map((e: any, idx: number) => {
    // Backend shape: subject/subjectCode/raw_subject_text, room/roomCode/room_code, section/section_name
    const subjCode = String(e.subjectCode || e.subject_code || e.raw_subject_text || e.subject || 'LECTURE');
    const subjName = String(e.subjectName || e.subject_name || e.name || e.subject || subjCode);
    const roomStr = String(e.room || e.roomCode || e.room_code || e.raw_room_text || '');
    const secStr = String(e.section || e.section_name || e.sectionName || '');
    const facNameStr = activeFacultyObject?.name || facultyTimetableData?.faculty_name || 'Faculty';

    const { subType, subjectCode, spanPeriods } = resolveSlotTypeAndCode(e, subjCode, roomStr);

    return {
      id: String(e.id || `fac_${idx}`),
      day: e.day,
      period: Number(e.period),
      subjectCode,
      subjectName: subjName,
      roomCode: roomStr,
      sectionName: secStr,
      subjectType: subType,
      spanPeriods: Number(e.span_periods || e.spanPeriods || spanPeriods) || 1,
      facultyName: facNameStr,
      facultyNames: Array.isArray(e.faculty) ? e.faculty : (Array.isArray(e.facultyNames) ? e.facultyNames : [facNameStr]),
      hasClash: Boolean(e.has_clash || e.hasClash),
      clashReason: String(e.clash_reason || e.clashReason || ''),
    };
  });
}

/**
 * Computes comparative metrics between two section schedules.
 */
export function computeComparisonInsights(
  entries: SlotEntry[],
  compareEntries: SlotEntry[],
  calendarDomain?: { days: string[]; periods: number[]; dayPeriods?: Record<string, number[]> },
): ComparisonInsights {
  const facA = new Set<string>();
  entries.forEach(e => {
    const f = e.facultyName || (Array.isArray(e.facultyNames) && e.facultyNames[0]);
    if (f && f !== "Unassigned" && f !== "null") facA.add(f);
  });

  const facB = new Set<string>();
  compareEntries.forEach(e => {
    const f = e.facultyName || (Array.isArray(e.facultyNames) && e.facultyNames[0]);
    if (f && f !== "Unassigned" && f !== "null") facB.add(f);
  });

  const sharedFaculty = Array.from(facA).filter(f => facB.has(f));

  const slotMapA = new Map<string, SlotEntry>();
  entries.forEach(e => slotMapA.set(`${e.day}_${e.period}`, e));

  const slotMapB = new Map<string, SlotEntry>();
  compareEntries.forEach(e => slotMapB.set(`${e.day}_${e.period}`, e));

  let roomClashes = 0;
  let facultyClashes = 0;
  let commonFreePeriods = 0;
  let simultaneousLabs = 0;

  const DAYS = calendarDomain?.days?.length
    ? calendarDomain.days
    : Array.from(new Set([...entries, ...compareEntries].map((entry) => entry.day.toUpperCase())));
  const PERIOD_IDS = calendarDomain?.periods?.length
    ? calendarDomain.periods
    : Array.from(new Set([...entries, ...compareEntries].map((entry) => entry.period)
      .filter((period) => Number.isInteger(period) && period > 0)));

  DAYS.forEach(day => {
    const periodsForDay = calendarDomain?.dayPeriods?.[day] || PERIOD_IDS;
    periodsForDay.forEach(period => {
      const a = slotMapA.get(`${day}_${period}`);
      const b = slotMapB.get(`${day}_${period}`);

      if (!a && !b && calendarDomain) {
        commonFreePeriods++;
      }

      if (a && b) {
        const roomA = (a.roomCode || '').replace(/[\s-]/g, '').toUpperCase();
        const roomB = (b.roomCode || '').replace(/[\s-]/g, '').toUpperCase();
        if (roomA && roomB && roomA === roomB && roomA !== "VIRTUALLIBRARY") {
          roomClashes++;
        }

        const facsA = (Array.isArray(a.facultyNames) && a.facultyNames.length > 0 ? a.facultyNames : (a.facultyName ? [a.facultyName] : []))
          .map(f => f.trim().toLowerCase())
          .filter(f => f && f !== "unassigned" && f !== "null");
        const facsB = new Set(
          (Array.isArray(b.facultyNames) && b.facultyNames.length > 0 ? b.facultyNames : (b.facultyName ? [b.facultyName] : []))
            .map(f => f.trim().toLowerCase())
            .filter(f => f && f !== "unassigned" && f !== "null")
        );
        if (facsA.some(f => facsB.has(f))) {
          facultyClashes++;
        }

        if ((a.subjectType === 'P' || a.subjectCode.includes('(P)')) && (b.subjectType === 'P' || b.subjectCode.includes('(P)'))) {
          simultaneousLabs++;
        }
      }
    });
  });

  return {
    sharedFaculty,
    roomClashes,
    facultyClashes,
    commonFreePeriods,
    simultaneousLabs,
    totalSlotsA: entries.length,
    totalSlotsB: compareEntries.length,
    slotMapA,
    slotMapB,
  };
}

/**
 * Computes vacant rooms and available faculty for the Free Venue Inspector.
 */
export function computeFreeRoomsAndFaculty(params: FreeVenueParams): FreeVenueResult {
  const {
    allVersionSlots,
    cohortAllSlots,
    inspectDay,
    inspectPeriod,
    roomList,
    facultyList,
    inspectorSearchQuery,
    inspectorRoomTypeFilter,
  } = params;

  const occupiedRooms = new Set<string>();
  const occupiedPhysicalRooms = new Set<string>();
  const occupiedFaculty = new Set<string>();

  function normalizeRoomCode(r: string): string {
    return String(r || '').replace(/[^A-Za-z0-9]/g, '').toUpperCase();
  }

  function normalizeFacultyName(name: string): string {
    if (!name) return '';
    return name
      .replace(/^(Dr|Prof|Mr|Ms|Mrs|Smt|Sri|DR|PROF|MR|MS|MRS|SMT|SRI)\.?\s*/i, '')
      .replace(/[^a-zA-Z0-9]/g, ' ')
      .trim()
      .toLowerCase();
  }

  const slotsToCheck = allVersionSlots.length > 0 ? allVersionSlots : cohortAllSlots;

  slotsToCheck.forEach((s) => {
    if (s.day === inspectDay && Number(s.period) === Number(inspectPeriod)) {
      // room field — backend returns 'room' or 'roomCode' or 'room_code'
      const roomVal = s.room || s.roomCode || s.room_code;
      if (roomVal) {
        const rStr = String(roomVal).trim();
        const normR = normalizeRoomCode(rStr);
        occupiedRooms.add(rStr.toUpperCase());
        occupiedRooms.add(normR);
        if (normR && normR !== 'VIRTUALLIBRARY') {
          occupiedPhysicalRooms.add(normR);
        }
      }

      // faculty field — backend returns 'faculty' as string[] or 'facultyNames' or 'facultyName'
      const facArr: string[] = Array.isArray(s.faculty)
        ? s.faculty
        : Array.isArray(s.facultyNames)
        ? s.facultyNames
        : Array.isArray(s.faculty_names)
        ? s.faculty_names
        : typeof s.facultyName === 'string' && s.facultyName
        ? [s.facultyName]
        : typeof s.faculty === 'string' && s.faculty
        ? [s.faculty]
        : [];

      facArr.forEach((f: any) => {
        if (f) {
          const fStr = String(f).trim();
          occupiedFaculty.add(fStr.toLowerCase());
          occupiedFaculty.add(normalizeFacultyName(fStr));
        }
      });

      // Also record faculty IDs if present
      const fids = Array.isArray(s.faculty_ids) ? s.faculty_ids : (s.faculty_id ? [s.faculty_id] : []);
      fids.forEach((fid: any) => {
        if (fid) occupiedFaculty.add(`fid_${fid}`);
      });
    }
  });

  // Exclude virtual/non-physical rooms (e.g. VIRTUAL_LIBRARY)
  const sourceRooms = (roomList || []).filter((rm: any) => {
    const code = String(rm.code || rm.room_code || rm).trim().toUpperCase();
    const type = String(rm.room_type || rm.type || '').toUpperCase();
    return code && code !== 'VIRTUAL_LIBRARY' && type !== 'VIRTUAL_ROOM' && rm.is_available !== false;
  });

  let baseVacant = sourceRooms.filter((rm: any) => {
    const code = String(rm.code || rm.room_code || rm).trim();
    const isOccupied = occupiedRooms.has(code.toUpperCase()) || occupiedRooms.has(normalizeRoomCode(code));
    return !isOccupied;
  });

  const baseFaculty = facultyList.filter((f) => {
    const fName = String(f.name || '').trim();
    const isNameOcc = occupiedFaculty.has(fName.toLowerCase()) || occupiedFaculty.has(normalizeFacultyName(fName));
    const isIdOcc = f.id ? occupiedFaculty.has(`fid_${f.id}`) : false;
    return !isNameOcc && !isIdOcc;
  });

  // Room type filter
  if (inspectorRoomTypeFilter !== 'ALL') {
    baseVacant = baseVacant.filter((rm: any) => {
      const typeStr = String(rm.room_type || rm.type || "").toUpperCase();
      const codeStr = String(rm.code || rm.room_code || "").toUpperCase();
      if (inspectorRoomTypeFilter === 'LAB') return typeStr.includes("LAB") || codeStr.includes("LAB");
      if (inspectorRoomTypeFilter === 'GPU') return typeStr.includes("GPU") || Boolean(rm.gpu_capable);
      if (inspectorRoomTypeFilter === 'PROJECT') return typeStr.includes("PROJECT");
      if (inspectorRoomTypeFilter === 'CLASSROOM') return typeStr.includes("CLASS") || (!typeStr.includes("LAB") && !rm.gpu_capable && !typeStr.includes("PROJECT"));
      return true;
    });
  }

  // Filter & Sort Vacant Rooms
  let filteredVacant = baseVacant;
  if (inspectorSearchQuery) {
    const q = inspectorSearchQuery.toLowerCase();
    filteredVacant = filteredVacant.filter((rm: any) => {
      const code = String(rm.code || rm.room_code || rm).toLowerCase();
      const block = String(rm.block || "").toLowerCase();
      return code.includes(q) || block.includes(q);
    });
  }

  // Filter & Sort Available Faculty
  let filteredFaculty = baseFaculty;
  if (inspectorSearchQuery) {
    const q = inspectorSearchQuery.toLowerCase();
    filteredFaculty = filteredFaculty.filter((f: Faculty) => f.name.toLowerCase().includes(q) || (f.employee_id || "").toLowerCase().includes(q));
  }

  return {
    vacantRooms: filteredVacant,
    availableFaculty: filteredFaculty,
    occupiedRoomsCount: occupiedPhysicalRooms.size,
    totalRoomsCount: sourceRooms.length,
    allPhysicalRooms: sourceRooms,
  };
}

/**
 * Triggers client-side download of a standards-compliant iCal (.ics) weekly recurring calendar feed.
 */
export function exportICalFeed(
  entries: SlotEntry[],
  sectionName: string,
  options?: { institutionShortName?: string; timezone?: string },
) {
  const institutionShortName = options?.institutionShortName?.trim() || 'Campus';
  const slug =
    institutionShortName
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || 'campus';
  const filePrefix =
    institutionShortName
      .replace(/[^a-zA-Z0-9]+/g, '_')
      .replace(/^_+|_+$/g, '') || 'Campus';
  const timezone = options?.timezone?.trim() || 'UTC';
  const DAY_META: Record<string, { byDay: string; jsDay: number }> = {
    MON: { byDay: 'MO', jsDay: 1 },
    TUE: { byDay: 'TU', jsDay: 2 },
    WED: { byDay: 'WE', jsDay: 3 },
    THU: { byDay: 'TH', jsDay: 4 },
    FRI: { byDay: 'FR', jsDay: 5 },
    SAT: { byDay: 'SA', jsDay: 6 },
  };
  const PERIOD_TIMES: Record<number, [string, string]> = {
    1: ['081500', '090500'],
    2: ['090500', '095500'],
    3: ['101000', '110000'],
    4: ['110000', '115000'],
    5: ['115000', '124000'],
    6: ['134000', '143000'],
    7: ['143000', '152000'],
    8: ['152000', '160500'],
  };

  const now = new Date();
  const formatDate = (d: Date) =>
    `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;

  let icsContent =
    `BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//${institutionShortName} Timetable//EN\r\nCALSCALE:GREGORIAN\r\nX-WR-TIMEZONE:${timezone}\r\n`;

  entries.forEach((e, idx) => {
    const dayInfo = DAY_META[String(e.day || 'MON').toUpperCase()] || DAY_META.MON;
    const periodNum = Number(e.period) || 1;
    const times = PERIOD_TIMES[periodNum] || PERIOD_TIMES[1];
    const span = e.spanPeriods && e.spanPeriods > 1 ? e.spanPeriods : 1;
    const endPeriodNum = Math.min(8, periodNum + span - 1);
    const endTimes = PERIOD_TIMES[endPeriodNum] || times;

    const eventDate = new Date(now);
    const diff = (dayInfo.jsDay - now.getDay() + 7) % 7;
    eventDate.setDate(now.getDate() + diff);
    const dateStr = formatDate(eventDate);

    icsContent += "BEGIN:VEVENT\r\n";
    icsContent += `UID:${slug}-${e.id || idx}-${dayInfo.byDay}-P${periodNum}@${slug}\r\n`;
    icsContent += `DTSTART;TZID=${timezone}:${dateStr}T${times[0]}\r\n`;
    icsContent += `DTEND;TZID=${timezone}:${dateStr}T${endTimes[1]}\r\n`;
    icsContent += `RRULE:FREQ=WEEKLY;BYDAY=${dayInfo.byDay}\r\n`;
    icsContent += `SUMMARY:${e.subjectCode}${e.roomCode ? ` (${e.roomCode})` : ''}\r\n`;
    icsContent += `DESCRIPTION:Faculty: ${e.facultyName || `${institutionShortName} Faculty`}\\nSection: ${sectionName}\r\n`;
    icsContent += `LOCATION:${institutionShortName} Room ${e.roomCode || 'TBD'}\r\n`;
    icsContent += "END:VEVENT\r\n";
  });
  icsContent += "END:VCALENDAR\r\n";

  const blob = new Blob([icsContent], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${filePrefix}_${sectionName.replace(/\s+/g, '_')}_Schedule.ics`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
