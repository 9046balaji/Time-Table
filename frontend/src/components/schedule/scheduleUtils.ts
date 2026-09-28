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
}

const DEFAULT_ROOMS_LIST = [
  { code: "601", room_type: "Classroom", capacity: 60, block: "Block-VI" },
  { code: "602", room_type: "Classroom", capacity: 60, block: "Block-VI" },
  { code: "603", room_type: "Classroom", capacity: 60, block: "Block-VI" },
  { code: "604", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
  { code: "605", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
  { code: "606", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
  { code: "607", room_type: "Classroom", capacity: 60, block: "Block-VI" },
  { code: "608", room_type: "Classroom", capacity: 60, block: "Block-VI" },
  { code: "609", room_type: "Classroom", capacity: 60, block: "Block-VI" },
  { code: "611", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
  { code: "612", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
  { code: "AFTF-12", room_type: "GPU Lab", capacity: 70, block: "AFTF Floor" },
  { code: "AFTF-13", room_type: "GPU Lab", capacity: 70, block: "AFTF Floor" },
  { code: "AFTF-14", room_type: "GPU Lab", capacity: 70, block: "AFTF Floor" },
];

const KNOWN_LAB_ROOMS = new Set([
  "604", "606", "611", "612", "622", "G04", "G05", "G06",
  "AFTF-01", "AFTF-02", "AFTF-03", "AFTF-04", "AFTF-05", "AFTF-06",
  "AFTF-12", "AFTF-13", "AFTF-14", "AFTF-15", "AFTF-16", "AFTF-17",
  "AFTF01", "AFTF02", "AFTF03", "AFTF04", "AFTF05", "AFTF06",
  "AFTF12", "AFTF13", "AFTF14", "AFTF15", "AFTF16", "AFTF17",
  "NBL-1", "NBL-2", "NBL-3", "NBL-4", "NBL-5", "NBL-6",
  "NBL1", "NBL2", "NBL3", "NBL4", "NBL5", "NBL6",
]);

export function isLabVenue(roomStr: string): boolean {
  if (!roomStr) return false;
  const norm = roomStr.trim().toUpperCase().replace(/[\s\-]/g, "");
  if (KNOWN_LAB_ROOMS.has(roomStr.trim().toUpperCase()) || KNOWN_LAB_ROOMS.has(norm)) return true;
  return norm.includes("AFTF") || norm.includes("NBL") || norm.includes("LAB");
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

    const subjStr: string = String(s.subject || s.subject_code || 'LECTURE');
    const roomStr: string = String(s.room || s.room_code || '');

    const { subType, subjectCode, spanPeriods } = resolveSlotTypeAndCode(s, subjStr, roomStr);

    return {
      id: String(s.id || idx),
      day: s.day,
      period: Number(s.period),
      subjectCode,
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
 */
export function getFacultyGridEntries(
  facultyTimetableData: any,
  activeFacultyObject: Faculty | null,
  cohortAllSlots: any[]
): SlotEntry[] {
  let raw = facultyTimetableData?.entries || facultyTimetableData?.slots || [];

  if ((!raw || raw.length === 0) && activeFacultyObject && cohortAllSlots.length > 0) {
    const facNameClean = activeFacultyObject.name.replace(/^(Dr|Prof|Mr|Ms|Mrs|Smt|Sri|DR|PROF|MR|MS|MRS|SMT|SRI)\.?\s*/i, '').trim().toLowerCase();
    const tokens = facNameClean.split(/[\s\.\-_,]+/).filter((t: string) => t.length >= 3);

    raw = cohortAllSlots.filter(s => {
      if (activeFacultyObject.id && Array.isArray(s.faculty_ids) && s.faculty_ids.includes(activeFacultyObject.id)) {
        return true;
      }
      if (activeFacultyObject.id && s.faculty_id === activeFacultyObject.id) {
        return true;
      }

      const rawFacList = Array.isArray(s.faculty)
        ? s.faculty
        : (Array.isArray(s.faculty_names)
            ? s.faculty_names
            : (Array.isArray(s.faculty_candidates) ? s.faculty_candidates : [s.faculty || s.faculty_names || s.faculty_candidates || '']));
      
      const combinedFac = rawFacList.map((f: any) => String(f).toLowerCase()).join(' ');
      if (!combinedFac) return false;
      if (combinedFac.includes(facNameClean) || facNameClean.includes(combinedFac)) return true;
      return tokens.some((t: string) => combinedFac.includes(t));
    });
  }

  return (raw || []).map((e: any, idx: number) => {
    const subjStr = String(e.subject || e.subject_code || "LECTURE");
    const roomStr = String(e.room || e.room_code || "");
    const secStr = String(e.section || e.section_name || "");
    const facNameStr = activeFacultyObject?.name || facultyTimetableData?.faculty_name || "Faculty";

    const { subType, subjectCode, spanPeriods } = resolveSlotTypeAndCode(e, subjStr, roomStr);

    return {
      id: String(e.id || `fac_${idx}`),
      day: e.day,
      period: Number(e.period),
      subjectCode,
      roomCode: roomStr,
      sectionName: secStr,
      subjectType: subType,
      spanPeriods,
      facultyName: facNameStr,
    };
  });
}

/**
 * Computes comparative metrics between two section schedules.
 */
export function computeComparisonInsights(
  entries: SlotEntry[],
  compareEntries: SlotEntry[]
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

  const DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'] as const;
  const PERIOD_IDS = [1, 2, 3, 4, 5, 6, 7, 8];

  DAYS.forEach(day => {
    PERIOD_IDS.forEach(period => {
      const a = slotMapA.get(`${day}_${period}`);
      const b = slotMapB.get(`${day}_${period}`);

      if (!a && !b) {
        commonFreePeriods++;
      }

      if (a && b) {
        if (a.roomCode && b.roomCode && a.roomCode === b.roomCode && a.roomCode !== "VIRTUAL_LIBRARY") {
          roomClashes++;
        }

        const fA = a.facultyName || (a.facultyNames && a.facultyNames[0]);
        const fB = b.facultyName || (b.facultyNames && b.facultyNames[0]);
        if (fA && fB && fA === fB && fA !== "Unassigned") {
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
  const occupiedFaculty = new Set<string>();

  const slotsToCheck = allVersionSlots.length > 0 ? allVersionSlots : cohortAllSlots;

  slotsToCheck.forEach((s) => {
    if (s.day === inspectDay && s.period === inspectPeriod) {
      if (s.room) occupiedRooms.add(String(s.room));
      if (s.room_code) occupiedRooms.add(String(s.room_code));
      if (s.faculty) {
        if (Array.isArray(s.faculty)) s.faculty.forEach((f: any) => occupiedFaculty.add(String(f)));
        else occupiedFaculty.add(String(s.faculty));
      }
      if (Array.isArray(s.faculty_names)) {
        s.faculty_names.forEach((f: any) => occupiedFaculty.add(String(f)));
      }
    }
  });

  const sourceRooms = roomList.length > 0 ? roomList : DEFAULT_ROOMS_LIST;

  let baseVacant = sourceRooms.filter((rm: any) => {
    const code = String(rm.code || rm.room_code || rm);
    return !occupiedRooms.has(code);
  });

  const baseFaculty = facultyList.filter((f) => !occupiedFaculty.has(f.name));

  // Room type filter
  if (inspectorRoomTypeFilter !== 'ALL') {
    baseVacant = baseVacant.filter((rm: any) => {
      const typeStr = String(rm.room_type || rm.type || "").toUpperCase();
      const codeStr = String(rm.code || rm.room_code || "").toUpperCase();
      if (inspectorRoomTypeFilter === 'LAB') return typeStr.includes("LAB") || codeStr.includes("LAB");
      if (inspectorRoomTypeFilter === 'GPU') return typeStr.includes("GPU") || codeStr.includes("AFTF") || Boolean(rm.gpu_capable);
      if (inspectorRoomTypeFilter === 'CLASSROOM') return typeStr.includes("CLASS") || (!typeStr.includes("LAB") && !codeStr.includes("AFTF"));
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

  return { vacantRooms: filteredVacant, availableFaculty: filteredFaculty, occupiedRoomsCount: occupiedRooms.size };
}

/**
 * Triggers client-side download of an iCal (.ics) calendar feed.
 */
export function exportICalFeed(entries: SlotEntry[], sectionName: string) {
  let icsContent = "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//VFSTR ACSE Timetable//EN\n";
  entries.forEach((e) => {
    icsContent += "BEGIN:VEVENT\n";
    icsContent += `SUMMARY:${e.subjectCode} (${e.roomCode})\n`;
    icsContent += `DESCRIPTION:Faculty: ${e.facultyName || 'VFSTR Faculty'}\\nSection: ${sectionName}\n`;
    icsContent += `LOCATION:VFSTR Room ${e.roomCode}\n`;
    icsContent += "END:VEVENT\n";
  });
  icsContent += "END:VCALENDAR";

  const blob = new Blob([icsContent], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `VFSTR_${sectionName.replace(/\s+/g, '_')}_Schedule.ics`;
  document.body.appendChild(link);
  link.click();
  link.remove();
}
