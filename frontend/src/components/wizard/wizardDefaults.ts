import type { CourseAssignmentInput, WizardDefaultsResponse } from "@/lib/types";

type UnknownRecord = Record<string, unknown>;

function isRecord(value: unknown): value is UnknownRecord {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function sectionName(value: unknown): string | null {
  if (typeof value === "string") return value.trim() || null;
  if (!isRecord(value) || typeof value.name !== "string") return null;
  return value.name.trim() || null;
}

function isArrayRecord(value: unknown): value is Record<string, unknown[]> {
  return isRecord(value) && Object.values(value).every(Array.isArray);
}

/** Validate the complete wizard reference payload without converting failures to empty data. */
export function parseWizardDefaults(value: unknown): WizardDefaultsResponse {
  if (!isRecord(value)) {
    throw new Error("The timetable setup service returned an invalid response. Retry loading the setup data.");
  }

  const faculty = value.faculty;
  const rooms = value.rooms;
  const sections = value.sections;
  const curricula = value.curricula;

  if (!Array.isArray(faculty) || !Array.isArray(rooms) || !Array.isArray(sections) || !isArrayRecord(curricula)) {
    throw new Error("The timetable setup response is missing required faculty, room, section, or curriculum data. Retry loading the setup data.");
  }

  const normalizedFaculty = faculty.map((item) => {
    if (!isRecord(item) || typeof item.name !== "string" || !item.name.trim()) {
      throw new Error("The timetable setup response contains an invalid faculty record. Retry loading the setup data.");
    }
    return { ...item, name: item.name.trim() };
  });
  const normalizedSections = sections.map((item) => {
    if (!sectionName(item)) {
      throw new Error("The timetable setup response contains a section without a display name. Retry loading the setup data.");
    }
    return item;
  });

  if (value.section_curricula !== undefined && !isArrayRecord(value.section_curricula)) {
    throw new Error("The timetable setup response contains invalid section curriculum data. Retry loading the setup data.");
  }
  if (value.section_curricula_by_id !== undefined && !isArrayRecord(value.section_curricula_by_id)) {
    throw new Error("The timetable setup response contains invalid ID-scoped curriculum data. Retry loading the setup data.");
  }
  if (value.section_core_counts !== undefined && !isRecord(value.section_core_counts)) {
    throw new Error("The timetable setup response contains invalid section subject counts. Retry loading the setup data.");
  }
  if (value.section_core_counts_by_id !== undefined && !isRecord(value.section_core_counts_by_id)) {
    throw new Error("The timetable setup response contains invalid ID-scoped subject counts. Retry loading the setup data.");
  }

  return {
    faculty: normalizedFaculty as WizardDefaultsResponse["faculty"],
    rooms: rooms as WizardDefaultsResponse["rooms"],
    sections: normalizedSections as WizardDefaultsResponse["sections"],
    curricula: curricula as WizardDefaultsResponse["curricula"],
    section_curricula: value.section_curricula as WizardDefaultsResponse["section_curricula"],
    section_core_counts: value.section_core_counts as WizardDefaultsResponse["section_core_counts"],
    section_curricula_by_id: value.section_curricula_by_id as WizardDefaultsResponse["section_curricula_by_id"],
    section_core_counts_by_id: value.section_core_counts_by_id as WizardDefaultsResponse["section_core_counts_by_id"],
  };
}


/** Check only the selected curriculum. An invalid sibling must not block other sections. */
export function curriculumTimingError(course: CourseAssignmentInput): string | null {
  if (!isRecord(course) || !Number.isSafeInteger(course.weekly_hours) || course.weekly_hours < 1) {
    return "Weekly demand must be a positive number of periods.";
  }
  if (course.subject_type === "P") {
    const span = course.continuous_slots;
    if (span == null || !Number.isInteger(span) || span < 1 || span > 12 || span > course.weekly_hours) {
      return "Check the consecutive lab periods against the weekly practical demand.";
    }
  }
  return null;
}
