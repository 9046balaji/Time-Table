import type {
  BreakWindowPayload,
  InstitutionBootstrapPayload,
  TimeGridPresetKey,
} from '@/lib/institutionsApi';

export const ALL_WEEKDAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'] as const;

export const ACADEMIC_MONTHS: Array<{ value: number; label: string }> = [
  { value: 1, label: 'January' },
  { value: 2, label: 'February' },
  { value: 3, label: 'March' },
  { value: 4, label: 'April' },
  { value: 5, label: 'May' },
  { value: 6, label: 'June' },
  { value: 7, label: 'July' },
  { value: 8, label: 'August' },
  { value: 9, label: 'September' },
  { value: 10, label: 'October' },
  { value: 11, label: 'November' },
  { value: 12, label: 'December' },
];

export const COUNTRY_PRESETS: Array<{ country: string; timezone: string; academicStartMonth: number }> = [
  { country: 'IN', timezone: 'Asia/Kolkata', academicStartMonth: 7 },
  { country: 'AE', timezone: 'Asia/Dubai', academicStartMonth: 9 },
  { country: 'SA', timezone: 'Asia/Riyadh', academicStartMonth: 9 },
  { country: 'US', timezone: 'America/New_York', academicStartMonth: 8 },
  { country: 'GB', timezone: 'Europe/London', academicStartMonth: 9 },
  { country: 'SG', timezone: 'Asia/Singapore', academicStartMonth: 8 },
  { country: 'AU', timezone: 'Australia/Sydney', academicStartMonth: 2 },
];

export interface PresetOptionSpec {
  key: TimeGridPresetKey;
  label: string;
  days: string[];
  periods: number;
  duration: number;
  morningStart: string;
  shiftCodes: string[];
  breaks: BreakWindowPayload[];
}

export const UI_CARD =
  'rounded-xl border border-slate-200/90 dark:border-[#24272e] bg-white dark:bg-[#0e1014]';
export const UI_SURFACE =
  'rounded-lg border border-slate-200/75 dark:border-[#23262d] bg-slate-50/75 dark:bg-[#14171c]';
export const UI_INPUT =
  'w-full h-9 px-3 py-1.5 rounded-lg border border-slate-300/80 dark:border-[#2b2f38] bg-white dark:bg-[#0a0c0f] text-slate-900 dark:text-slate-100 placeholder:text-slate-400 dark:placeholder:text-slate-500 text-[13px] leading-5 transition-colors hover:border-slate-400/80 dark:hover:border-[#3b404c] focus-visible:outline-none focus-visible:border-[#533afd] focus-visible:ring-2 focus-visible:ring-[#533afd]/20 disabled:opacity-50 disabled:cursor-not-allowed motion-reduce:transition-none';
export const UI_PRIMARY_BTN =
  'inline-flex items-center justify-center gap-1.5 whitespace-nowrap shrink-0 h-9 px-3.5 rounded-lg bg-[#533afd] hover:bg-[#452ee6] active:bg-[#3b25d1] text-white text-[13px] font-medium transition-colors disabled:opacity-45 disabled:pointer-events-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2 dark:focus-visible:ring-offset-[#0e1014] cursor-pointer motion-reduce:transition-none';
export const UI_SECONDARY_BTN =
  'inline-flex items-center justify-center gap-1.5 whitespace-nowrap shrink-0 h-9 px-3 rounded-lg border border-slate-200 dark:border-[#2b2f38] bg-white dark:bg-[#14171c] hover:bg-slate-50 dark:hover:bg-[#1c2027] hover:border-slate-300 dark:hover:border-[#393f4b] text-slate-700 dark:text-slate-200 text-[13px] font-medium transition-colors disabled:opacity-45 disabled:pointer-events-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]/40 focus-visible:ring-offset-1 cursor-pointer motion-reduce:transition-none';
export const UI_GHOST_BTN =
  'inline-flex items-center justify-center gap-1.5 whitespace-nowrap shrink-0 h-8 px-2.5 rounded-md text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-[#1c2027] text-[13px] font-medium transition-colors disabled:opacity-45 disabled:pointer-events-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]/40 cursor-pointer motion-reduce:transition-none';
export const UI_TAB_BAR =
  'inline-flex flex-wrap items-center gap-0.5 rounded-lg bg-slate-100/90 dark:bg-[#16191f] p-1 border border-slate-200/70 dark:border-[#24272e]';

export function broadcastActiveInstitution(inst: { id: number; name: string; short_name: string } | null): void {
  if (typeof window === 'undefined') return;
  try {
    if (inst) {
      window.localStorage.setItem('tt_active_institution', JSON.stringify(inst));
    } else {
      window.localStorage.removeItem('tt_active_institution');
    }
  } catch {
    // Ignore storage quota errors in restricted environments
  }
  window.dispatchEvent(new CustomEvent('vfstr-institution-change', { detail: inst }));
}

export function buildStarterBootstrap(shortName: string): InstitutionBootstrapPayload {
  const prefix = shortName.replace(/[^A-Z0-9]/gi, '').toUpperCase().slice(0, 6) || 'COLL';
  return {
    department_code: 'CSE',
    department_name: 'Computer Science & Engineering',
    branch_code: 'CSE',
    branch_name: 'B.Tech Computer Science',
    academic_year: 2026,
    semester: 1,
    academic_label: '2026-27 Odd',
    campus_code: `${prefix}-MAIN`,
    campus_name: `${shortName} Main Campus`,
    building_code: 'BLK-A',
    building_name: 'Academic Block A',
    rooms: [
      { code: `${prefix}-101`, room_type: 'classroom', capacity: 70, block: 'BLK-A', gpu_capable: false, is_ada_accessible: true, equipment_tags: ['PROJECTOR'], allowed_shift_codes: ['REGULAR'] },
      { code: `${prefix}-102`, room_type: 'classroom', capacity: 70, block: 'BLK-A', gpu_capable: false, is_ada_accessible: true, equipment_tags: ['PROJECTOR'], allowed_shift_codes: ['REGULAR'] },
      { code: `${prefix}-LAB1`, room_type: 'computer_lab', capacity: 35, block: 'BLK-A', gpu_capable: false, is_ada_accessible: true, equipment_tags: ['FPGA', 'LAB'], allowed_shift_codes: ['REGULAR'] },
    ],
    faculty: [
      { employee_id: `${prefix}-F1`, name: 'Prof. Aarav Nair', designation: 'Assistant Professor', max_hours_per_week: 20, max_daily_classes: 5 },
      { employee_id: `${prefix}-F2`, name: 'Prof. Diya Sharma', designation: 'Assistant Professor', max_hours_per_week: 20, max_daily_classes: 5 },
      { employee_id: `${prefix}-F3`, name: 'Prof. Kabir Verma', designation: 'Assistant Professor', max_hours_per_week: 20, max_daily_classes: 5 },
    ],
    subjects: [
      { code: 'CS201', full_name: 'Algorithms & Data Structures', lecture_hours: 3, tutorial_hours: 0, lab_hours: 0, is_lab: false, gpu_required: false, slot_type: 'L', delivery_modality: 'THEORY', lab_batch_required: false, requires_consecutive: 1 },
      { code: 'CS301L', full_name: 'FPGA Systems Laboratory', lecture_hours: 0, tutorial_hours: 0, lab_hours: 2, is_lab: true, gpu_required: false, slot_type: 'P', delivery_modality: 'LABORATORY', required_equipment_tags: ['FPGA'], lab_batch_required: true, requires_consecutive: 2 },
      { code: 'PE301', full_name: 'Cloud Economics', lecture_hours: 2, tutorial_hours: 0, lab_hours: 0, is_lab: false, gpu_required: false, slot_type: 'L', delivery_modality: 'THEORY', lab_batch_required: false, requires_consecutive: 1 },
      { code: 'PE302', full_name: 'Edge Robotics', lecture_hours: 2, tutorial_hours: 0, lab_hours: 0, is_lab: false, gpu_required: false, slot_type: 'L', delivery_modality: 'THEORY', lab_batch_required: false, requires_consecutive: 1 },
    ],
    sections: [
      {
        year_level: 3,
        label: 'A',
        name: `${prefix}-CSE-A`,
        strength: 60,
        shift_code: 'REGULAR',
        batches: [
          { batch_name: 'B1', student_count: 30 },
          { batch_name: 'B2', student_count: 30 },
        ],
      },
      {
        year_level: 3,
        label: 'B',
        name: `${prefix}-CSE-B`,
        strength: 60,
        shift_code: 'REGULAR',
        batches: [
          { batch_name: 'B1', student_count: 30 },
          { batch_name: 'B2', student_count: 30 },
        ],
      },
    ],
    elective_baskets: [
      {
        code: 'CBCS-PE1',
        name: 'Professional Elective I',
        year_level: 3,
        slots_per_week: 2,
        subject_codes: ['PE301', 'PE302'],
      },
    ],
    assignments: [
      {
        section_name: `${prefix}-CSE-A`,
        subject_code: 'CS201',
        lecture_slots: 3,
        tutorial_slots: 0,
        lab_slots: 0,
        lecture_faculty_emp_id: `${prefix}-F1`,
      },
      {
        section_name: `${prefix}-CSE-A`,
        subject_code: 'CS301L',
        lecture_slots: 0,
        tutorial_slots: 0,
        lab_slots: 2,
        lab_faculty_emp_id: `${prefix}-F3`,
      },
      {
        section_name: `${prefix}-CSE-A`,
        subject_code: 'PE301',
        lecture_slots: 2,
        tutorial_slots: 0,
        lab_slots: 0,
        lecture_faculty_emp_id: `${prefix}-F2`,
      },
      {
        section_name: `${prefix}-CSE-B`,
        subject_code: 'PE302',
        lecture_slots: 2,
        tutorial_slots: 0,
        lab_slots: 0,
        lecture_faculty_emp_id: `${prefix}-F1`,
      },
    ],
  };
}
