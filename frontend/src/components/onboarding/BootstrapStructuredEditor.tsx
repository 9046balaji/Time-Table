'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { motion } from 'motion/react';
import {
  BookOpen,
  Building2,
  ChevronDown,
  DoorOpen,
  FileSpreadsheet,
  GraduationCap,
  Layers,
  Loader2,
  Plus,
  Trash2,
  UploadCloud,
  Users,
} from 'lucide-react';
import type {
  BootstrapApplyResponse,
  BootstrapPreviewResponse,
  InstitutionBootstrapPayload,
  InstitutionSummary,
} from '@/lib/institutionsApi';
import {
  buildStarterBootstrap,
  UI_CARD,
  UI_GHOST_BTN,
  UI_INPUT,
  UI_PRIMARY_BTN,
  UI_SECONDARY_BTN,
  UI_SURFACE,
} from './onboardingPresets';

interface BootstrapStructuredEditorProps {
  stageMode?: 'structure' | 'resources' | 'curriculum';
  entityCounts?: Record<string, number> | null;
  section?: BootstrapSubTab;
  onSectionChange?: (section: BootstrapSubTab) => void;
  institution: InstitutionSummary;
  bootstrapJson: string;
  onChangeBootstrapJson: (nextJson: string) => void;
  bootstrapping: boolean;
  bootstrapAction: 'preview' | 'confirm' | null;
  bootstrapPreview: BootstrapPreviewResponse | null;
  bootstrapReadbackWarning: string | null;
  bootstrapResult: BootstrapApplyResponse | null;
  onRunBootstrap: () => void;
  onConfirmBootstrap: () => void;
  onDiscardBootstrapPreview: () => void;
  onSwitchSession: () => Promise<void>;
  workspaceActive?: boolean;
}

type BootstrapSubTab = import('./onboardingDraft').SetupSection;
type BootstrapRoomPayload = NonNullable<InstitutionBootstrapPayload['rooms']>[number];
type BootstrapFacultyPayload = NonNullable<InstitutionBootstrapPayload['faculty']>[number];
type BootstrapSubjectPayload = NonNullable<InstitutionBootstrapPayload['subjects']>[number];
type BootstrapElectiveBasketPayload = NonNullable<InstitutionBootstrapPayload['elective_baskets']>[number];
type BootstrapSectionPayload = NonNullable<InstitutionBootstrapPayload['sections']>[number];
type BootstrapAssignmentPayload = NonNullable<InstitutionBootstrapPayload['assignments']>[number];
type InstitutionBootstrapDraft = Omit<
  Partial<InstitutionBootstrapPayload>,
  'rooms' | 'faculty' | 'subjects' | 'elective_baskets' | 'sections' | 'assignments'
> & {
  rooms?: Array<Partial<BootstrapRoomPayload>>;
  faculty?: Array<Partial<BootstrapFacultyPayload>>;
  subjects?: Array<Partial<BootstrapSubjectPayload>>;
  elective_baskets?: Array<Partial<BootstrapElectiveBasketPayload>>;
  sections?: Array<Partial<BootstrapSectionPayload>>;
  assignments?: Array<Partial<BootstrapAssignmentPayload>>;
};
type BootstrapRequiredTextField =
  | 'department_code'
  | 'department_name'
  | 'branch_code'
  | 'branch_name'
  | 'academic_label'
  | 'campus_code'
  | 'campus_name'
  | 'building_code'
  | 'building_name';

const REQUIRED_TEXT_FIELDS: Array<{
  key: BootstrapRequiredTextField;
  label: string;
  minLength: number;
  maxLength: number;
}> = [
  { key: 'department_code', label: 'Department code', minLength: 1, maxLength: 20 },
  { key: 'department_name', label: 'Department name', minLength: 2, maxLength: 150 },
  { key: 'branch_code', label: 'Program / branch code', minLength: 1, maxLength: 20 },
  { key: 'branch_name', label: 'Program / branch name', minLength: 2, maxLength: 150 },
  { key: 'academic_label', label: 'Academic term label', minLength: 2, maxLength: 30 },
  { key: 'campus_code', label: 'Campus code', minLength: 1, maxLength: 30 },
  { key: 'campus_name', label: 'Campus name', minLength: 2, maxLength: 150 },
  { key: 'building_code', label: 'Building code', minLength: 1, maxLength: 30 },
  { key: 'building_name', label: 'Building name', minLength: 2, maxLength: 150 },
];

export function BootstrapStructuredEditor({
  stageMode,
  entityCounts,
  section,
  onSectionChange,
  institution,
  bootstrapJson,
  onChangeBootstrapJson,
  bootstrapping,
  bootstrapAction,
  bootstrapPreview,
  bootstrapReadbackWarning,
  bootstrapResult,
  onRunBootstrap,
  onConfirmBootstrap,
  onDiscardBootstrapPreview,
  onSwitchSession,
  workspaceActive,
}: BootstrapStructuredEditorProps) {
  const [localTab, setLocalTab] = useState<BootstrapSubTab>('org');
  const subTab = section ?? localTab;
  const [confirmStarterLoad, setConfirmStarterLoad] = useState(false);

  const stageTitle =
    stageMode === 'structure'
      ? 'Academic structure'
      : stageMode === 'resources'
        ? 'Rooms and faculty'
        : stageMode === 'curriculum'
          ? 'Curriculum & teaching assignments'
          : 'Campus setup & resources';
  const stageDescription =
    stageMode === 'structure'
      ? `Define department, program, academic term, campus and building details for ${institution.short_name}.`
      : stageMode === 'resources'
        ? `Add teaching rooms, lab capabilities, faculty profiles and approved workload limits for ${institution.short_name}.`
        : stageMode === 'curriculum'
          ? `Configure courses, elective baskets, student sections and teaching assignments for ${institution.short_name}.`
          : `Configure campus hierarchy, rooms, faculty, courses, elective baskets and section assignments for ${institution.short_name}.`;

  const { parsed, parseError } = useMemo(() => {
    try {
      const candidate: unknown = JSON.parse(bootstrapJson || '{}');
      if (!candidate || typeof candidate !== 'object' || Array.isArray(candidate)) {
        throw new Error('Payload must be a JSON object.');
      }
      return { parsed: candidate as InstitutionBootstrapDraft, parseError: null as string | null };
    } catch (e) {
      return { parsed: {}, parseError: e instanceof Error ? e.message : 'Invalid JSON' };
    }
  }, [bootstrapJson]);

  const updatePayload = (mutator: (draft: InstitutionBootstrapDraft) => InstitutionBootstrapDraft) => {
    const base: InstitutionBootstrapDraft = {
      ...parsed,
      rooms: [...(parsed.rooms || [])],
      faculty: [...(parsed.faculty || [])],
      subjects: [...(parsed.subjects || [])],
      sections: [...(parsed.sections || [])],
      elective_baskets: [...(parsed.elective_baskets || [])],
      assignments: [...(parsed.assignments || [])],
    };
    onChangeBootstrapJson(JSON.stringify(mutator(base), null, 2));
  };

  const rooms = parsed.rooms || [];
  const faculty = parsed.faculty || [];
  const subjects = parsed.subjects || [];
  const sections = parsed.sections || [];
  const baskets = parsed.elective_baskets || [];
  const assignments = parsed.assignments || [];

  const invalidTextFields = REQUIRED_TEXT_FIELDS.filter(({ key, minLength, maxLength }) => {
    const value = parsed[key];
    if (typeof value !== 'string') return true;
    const length = value.trim().length;
    return length < minLength || length > maxLength;
  }).map(({ label, minLength, maxLength }) => `${label} (${minLength}–${maxLength} chars)`);

  const academicYearValid =
    Number.isInteger(parsed.academic_year) &&
    (parsed.academic_year ?? 0) >= 2020 &&
    (parsed.academic_year ?? 0) <= 2100;
  const semesterValid =
    Number.isInteger(parsed.semester) &&
    (parsed.semester ?? 0) >= 1 &&
    (parsed.semester ?? 0) <= 4;

  const sectionConfigurationErrors = sections.flatMap((sec, index) => {
    const missing: string[] = [];
    if (!Number.isSafeInteger(sec.year_level) || (sec.year_level ?? 0) < 1) missing.push('year level');
    if (!Number.isInteger(sec.strength) || (sec.strength ?? 0) < 1 || (sec.strength ?? 0) > 500) missing.push('strength');
    if (typeof sec.shift_code !== 'string' || !sec.shift_code.trim()) missing.push('shift code');
    return missing.length > 0 ? [`Section ${sec.name || index + 1}: ${missing.join(', ')}`] : [];
  });
  const roomConfigurationErrors = rooms.flatMap((room, index) => {
    const missing: string[] = [];
    if (typeof room.code !== 'string' || !room.code.trim()) missing.push('code');
    if (typeof room.room_type !== 'string' || !room.room_type.trim()) missing.push('type');
    if (!Number.isInteger(room.capacity) || (room.capacity ?? 0) < 1 || (room.capacity ?? 1001) > 1000) missing.push('capacity');
    if (typeof room.block !== 'string' || !room.block.trim()) missing.push('block');
    if (typeof room.gpu_capable !== 'boolean') missing.push('GPU capability');
    if (typeof room.is_ada_accessible !== 'boolean') missing.push('accessibility');
    return missing.length > 0 ? [`Room ${room.code || index + 1}: ${missing.join(', ')}`] : [];
  });
  const facultyConfigurationErrors = faculty.flatMap((member, index) => {
    const missing: string[] = [];
    if (typeof member.employee_id !== 'string' || !member.employee_id.trim()) missing.push('employee ID');
    if (typeof member.name !== 'string' || !member.name.trim()) missing.push('name');
    if (typeof member.designation !== 'string' || !member.designation.trim()) missing.push('designation');
    if (!Number.isInteger(member.max_hours_per_week) || (member.max_hours_per_week ?? 0) < 1 || (member.max_hours_per_week ?? 46) > 45) missing.push('weekly hours cap');
    if (!Number.isInteger(member.max_daily_classes) || (member.max_daily_classes ?? 0) < 1 || (member.max_daily_classes ?? 17) > 16) missing.push('daily class cap');
    return missing.length > 0 ? [`Faculty ${member.employee_id || index + 1}: ${missing.join(', ')}`] : [];
  });
  const subjectConfigurationErrors = subjects.flatMap((subject, index) => {
    const missing: string[] = [];
    if (typeof subject.code !== 'string' || !subject.code.trim()) missing.push('code');
    if (typeof subject.full_name !== 'string' || !subject.full_name.trim()) missing.push('title');
    if (!Number.isInteger(subject.lecture_hours) || (subject.lecture_hours ?? -1) < 0 || (subject.lecture_hours ?? 21) > 20) missing.push('lecture hours');
    if (!Number.isInteger(subject.tutorial_hours) || (subject.tutorial_hours ?? -1) < 0 || (subject.tutorial_hours ?? 11) > 10) missing.push('tutorial hours');
    if (!Number.isInteger(subject.lab_hours) || (subject.lab_hours ?? -1) < 0 || (subject.lab_hours ?? 21) > 20) missing.push('lab hours');
    if (typeof subject.is_lab !== 'boolean') missing.push('lab classification');
    if (typeof subject.gpu_required !== 'boolean') missing.push('GPU requirement');
    if (typeof subject.slot_type !== 'string' || !subject.slot_type.trim()) missing.push('slot type');
    if (typeof subject.delivery_modality !== 'string' || !subject.delivery_modality.trim()) missing.push('delivery modality');
    if (typeof subject.lab_batch_required !== 'boolean') missing.push('lab batch requirement');
    return missing.length > 0 ? [`Subject ${subject.code || index + 1}: ${missing.join(', ')}`] : [];
  });
  const basketConfigurationErrors = baskets.flatMap((basket, index) => {
    const missing: string[] = [];
    if (typeof basket.code !== 'string' || !basket.code.trim()) missing.push('code');
    if (typeof basket.name !== 'string' || !basket.name.trim()) missing.push('name');
    if (!Number.isSafeInteger(basket.year_level) || (basket.year_level ?? 0) < 1) missing.push('year level');
    if (!Number.isInteger(basket.slots_per_week) || (basket.slots_per_week ?? 0) < 1 || (basket.slots_per_week ?? 16) > 15) missing.push('slots per week');
    return missing.length > 0 ? [`Elective basket ${basket.code || index + 1}: ${missing.join(', ')}`] : [];
  });
  const assignmentConfigurationErrors = assignments.flatMap((assignment, index) => {
    const missing: string[] = [];
    if (typeof assignment.section_name !== 'string' || !assignment.section_name.trim()) missing.push('section');
    if (typeof assignment.subject_code !== 'string' || !assignment.subject_code.trim()) missing.push('subject');
    if (!Number.isInteger(assignment.lecture_slots) || (assignment.lecture_slots ?? -1) < 0 || (assignment.lecture_slots ?? 21) > 20) missing.push('lecture slots');
    if (!Number.isInteger(assignment.tutorial_slots) || (assignment.tutorial_slots ?? -1) < 0 || (assignment.tutorial_slots ?? 11) > 10) missing.push('tutorial slots');
    if (!Number.isInteger(assignment.lab_slots) || (assignment.lab_slots ?? -1) < 0 || (assignment.lab_slots ?? 21) > 20) missing.push('lab slots');
    return missing.length > 0 ? [`Assignment ${index + 1}: ${missing.join(', ')}`] : [];
  });

  const configurationErrors = [
    ...roomConfigurationErrors,
    ...facultyConfigurationErrors,
    ...subjectConfigurationErrors,
    ...basketConfigurationErrors,
    ...sectionConfigurationErrors,
    ...assignmentConfigurationErrors,
  ];
  const missingCount =
    invalidTextFields.length +
    (academicYearValid ? 0 : 1) +
    (semesterValid ? 0 : 1) +
    configurationErrors.length;
  const payloadReady = !parseError && missingCount === 0;

  const updateIntegerField = (key: 'academic_year' | 'semester', value: string) => {
    const numberValue = value === '' ? undefined : Number(value);
    updatePayload((draft) => {
      const next = { ...draft };
      if (Number.isInteger(numberValue)) next[key] = numberValue;
      else delete next[key];
      return next;
    });
  };

  const updateAssignmentSlot = (
    index: number,
    field: 'lecture_slots' | 'tutorial_slots' | 'lab_slots',
    value: string,
  ) => {
    updatePayload((draft) => {
      const copy = [...(draft.assignments || [])];
      const assignment = { ...copy[index] };
      if (value === '') delete assignment[field];
      else assignment[field] = Number(value);
      copy[index] = assignment;
      return { ...draft, assignments: copy };
    });
  };

  const tabs: Array<[BootstrapSubTab, string]> =
    stageMode === 'structure'
      ? [['org', 'Campus & Hierarchy']]
      : stageMode === 'resources'
        ? [
            ['rooms', entityCounts?.rooms !== undefined ? `Rooms (${rooms.length} draft · ${entityCounts.rooms} saved)` : `Rooms (${rooms.length})`],
            ['faculty', entityCounts?.faculty !== undefined ? `Faculty (${faculty.length} draft · ${entityCounts.faculty} saved)` : `Faculty (${faculty.length})`],
          ]
        : stageMode === 'curriculum'
          ? [
              ['subjects', entityCounts?.subjects !== undefined ? `Courses & Baskets (${subjects.length} draft · ${entityCounts.subjects} saved)` : `Courses & Baskets (${subjects.length})`],
              ['assignments', entityCounts?.sections !== undefined ? `Sections & Assign (${assignments.length} draft · ${entityCounts.section_subjects ?? 0} saved)` : `Sections & Assign (${assignments.length})`],
            ]
          : [
              ['org', 'Campus & Hierarchy'],
              ['rooms', entityCounts?.rooms !== undefined ? `Rooms (${rooms.length} draft · ${entityCounts.rooms} saved)` : `Rooms (${rooms.length})`],
              ['faculty', entityCounts?.faculty !== undefined ? `Faculty (${faculty.length} draft · ${entityCounts.faculty} saved)` : `Faculty (${faculty.length})`],
              ['subjects', entityCounts?.subjects !== undefined ? `Courses & Baskets (${subjects.length} draft · ${entityCounts.subjects} saved)` : `Courses & Baskets (${subjects.length})`],
              ['assignments', entityCounts?.section_subjects !== undefined ? `Sections & Assign (${assignments.length} draft · ${entityCounts.section_subjects} saved)` : `Sections & Assign (${assignments.length})`],
            ];

  return (
    <section className={`${UI_CARD} overflow-hidden`}>
      <fieldset disabled={bootstrapping} className="contents">
        <legend className="sr-only">Bootstrap configuration and review</legend>

        {/* Clean single-row header */}
        <div className="px-6 py-5 flex flex-wrap items-start justify-between gap-4 border-b border-slate-200/80 dark:border-[#23262d]">
          <div className="flex items-start gap-3.5 min-w-0 max-w-2xl">
            <div
              className={`w-9 h-9 rounded-lg flex items-center justify-center shrink-0 mt-0.5 ${
                stageMode === 'structure'
                  ? 'bg-sky-100 dark:bg-sky-500/20 text-sky-700 dark:text-sky-300'
                  : stageMode === 'resources'
                    ? 'bg-teal-100 dark:bg-teal-500/20 text-teal-700 dark:text-teal-300'
                    : 'bg-indigo-100 dark:bg-[#533afd]/20 text-indigo-700 dark:text-indigo-300'
              }`}
            >
              {stageMode === 'structure' ? (
                <Building2 className="w-4 h-4" aria-hidden="true" />
              ) : stageMode === 'resources' ? (
                <DoorOpen className="w-4 h-4" aria-hidden="true" />
              ) : (
                <BookOpen className="w-4 h-4" aria-hidden="true" />
              )}
            </div>
            <div className="space-y-1 min-w-0">
              <h2 className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                {stageTitle}
              </h2>
              <p className="text-[13px] text-slate-600 dark:text-slate-400">{stageDescription}</p>
            </div>
          </div>
          {workspaceActive ? (
            <Link href="/import" className={UI_SECONDARY_BTN}>
              <FileSpreadsheet className="w-3.5 h-3.5" aria-hidden="true" />
              Import Excel / CSV
            </Link>
          ) : (
            <button type="button" onClick={() => void onSwitchSession()} className={UI_SECONDARY_BTN}>
              <UploadCloud className="w-3.5 h-3.5" aria-hidden="true" />
              Activate Workspace to Import
            </button>
          )}
        </div>

        {/* Inline persisted-vs-draft summary strip (zero boxy wrapper) */}
        {entityCounts && (
          <div className="px-6 py-2.5 bg-slate-50/60 dark:bg-[#121419] border-b border-slate-200/80 dark:border-[#23262d] flex flex-wrap items-center justify-between gap-2 text-xs tabular-nums">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-slate-600 dark:text-slate-400">
              <span className="font-medium text-slate-700 dark:text-slate-300">Saved in database:</span>
              {stageMode === 'structure' && (
                <>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.departments ?? 0}</strong> departments</span>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.branches ?? 0}</strong> programs</span>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.academic_years ?? 0}</strong> academic years</span>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.sections ?? 0}</strong> sections</span>
                </>
              )}
              {stageMode === 'resources' && (
                <>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.rooms ?? 0}</strong> rooms <span className="text-slate-500">({rooms.length} draft)</span></span>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.faculty ?? 0}</strong> faculty <span className="text-slate-500">({faculty.length} draft)</span></span>
                </>
              )}
              {stageMode === 'curriculum' && (
                <>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.subjects ?? 0}</strong> courses <span className="text-slate-500">({subjects.length} draft)</span></span>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.sections ?? 0}</strong> sections <span className="text-slate-500">({sections.length} draft)</span></span>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.section_subjects ?? 0}</strong> assignments <span className="text-slate-500">({assignments.length} draft)</span></span>
                </>
              )}
              {!stageMode && (
                <>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.rooms ?? 0}</strong> rooms</span>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.faculty ?? 0}</strong> faculty</span>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.subjects ?? 0}</strong> courses</span>
                  <span><strong className="text-slate-900 dark:text-slate-100">{entityCounts.section_subjects ?? 0}</strong> assignments</span>
                </>
              )}
            </div>
            <span className="text-[11px] text-slate-500 dark:text-slate-400">
              Edits stay as draft until previewed and confirmed
            </span>
          </div>
        )}

        {/* Underline tab bar */}
        <div
          role="group"
          aria-label="Campus setup sections"
          className="setup-subsections px-6 flex flex-wrap items-center border-b border-slate-200/80 dark:border-[#23262d]"
        >
          {tabs.map(([id, label]) => {
            const active = subTab === id;
            return (
              <button
                key={id}
                type="button"
                aria-pressed={active}
                onClick={() => { setLocalTab(id); onSectionChange?.(id); }}
                className={`relative px-3 py-3 text-[13px] font-medium whitespace-nowrap transition-colors cursor-pointer ${
                  active
                    ? 'text-[#533afd] dark:text-[#b6adff]'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                }`}
              >
                {label}
                {active && (
                  <motion.span
                    layoutId="setup-subtab-line"
                    transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                    className="absolute inset-x-1 bottom-0 h-[2px] rounded-full bg-[#533afd] dark:bg-[#a598ff]"
                    aria-hidden="true"
                  />
                )}
              </button>
            );
          })}
          <button
            type="button"
            aria-pressed={subTab === 'json'}
            onClick={() => { setLocalTab('json'); onSectionChange?.('json'); }}
            className={`relative ml-auto px-3 py-3 text-xs font-medium whitespace-nowrap transition-colors cursor-pointer ${
              subTab === 'json'
                ? 'text-[#533afd] dark:text-[#b6adff]'
                : 'text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
            }`}
          >
            Advanced JSON
            {subTab === 'json' && (
              <motion.span
                layoutId="setup-subtab-line"
                transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                className="absolute inset-x-1 bottom-0 h-[2px] rounded-full bg-[#533afd] dark:bg-[#a598ff]"
                aria-hidden="true"
              />
            )}
          </button>
        </div>

        {/* Main body */}
        <div className="px-6 py-5 space-y-5">
          {confirmStarterLoad && (
            <div
              role="alertdialog"
              aria-modal="true"
              aria-labelledby="starter-pack-confirm-title"
              className="rounded-lg border border-amber-300 dark:border-amber-700/60 bg-amber-50 dark:bg-amber-950/30 p-4 space-y-3"
            >
              <h3 id="starter-pack-confirm-title" className="text-sm font-semibold text-amber-900 dark:text-amber-100">
                Load fictional demo data?
              </h3>
              <p className="text-xs text-amber-800 dark:text-amber-200">
                This replaces the current bootstrap draft with example CSE rooms, faculty, courses, and sections. Review and edit every value before saving; these are not institution records.
              </p>
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setConfirmStarterLoad(false)} className={UI_SECONDARY_BTN}>
                  Keep current draft
                </button>
                <button
                  type="button"
                  onClick={() => {
                    onChangeBootstrapJson(JSON.stringify(buildStarterBootstrap(institution.short_name), null, 2));
                    setConfirmStarterLoad(false);
                  }}
                  className={UI_PRIMARY_BTN}
                >
                  Load sample data
                </button>
              </div>
            </div>
          )}

          {parseError && (
            <div className="rounded-lg border border-amber-300 dark:border-amber-700/60 bg-amber-50 dark:bg-amber-950/30 px-4 py-3 text-xs text-amber-900 dark:text-amber-200">
              JSON payload syntax issue detected ({parseError}). Correct the JSON or reload the sample pack before previewing.
            </div>
          )}

          {/* Sub-Tab 1: Academic Structure (Stripe 2-col sections) */}
          {subTab === 'org' && (
            <div className="divide-y divide-slate-200/80 dark:divide-[#23262d]">
              <div className="setup-form-section !pt-1">
                <div className="space-y-1">
                  <h3 className="text-[13px] font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-1.5">
                    <GraduationCap className="w-3.5 h-3.5 text-slate-500" aria-hidden="true" />
                    Department &amp; program
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Primary academic unit and degree branch for this onboarding batch.
                  </p>
                </div>
                <div className="grid sm:grid-cols-2 gap-3.5 text-xs">
                  <label className="space-y-1.5">
                    <span className="font-medium text-slate-700 dark:text-slate-300">Department Code <span aria-hidden="true">*</span></span>
                    <input
                      value={parsed.department_code || ''}
                      onChange={(e) => updatePayload((d) => ({ ...d, department_code: e.target.value.toUpperCase() }))}
                      placeholder="e.g. CSE"
                      className={UI_INPUT}
                      required
                    />
                  </label>
                  <label className="space-y-1.5">
                    <span className="font-medium text-slate-700 dark:text-slate-300">Department Name <span aria-hidden="true">*</span></span>
                    <input
                      value={parsed.department_name || ''}
                      onChange={(e) => updatePayload((d) => ({ ...d, department_name: e.target.value }))}
                      placeholder="e.g. Computer Science & Engineering"
                      className={UI_INPUT}
                      required
                    />
                  </label>
                  <label className="space-y-1.5">
                    <span className="font-medium text-slate-700 dark:text-slate-300">Program / Branch Code <span aria-hidden="true">*</span></span>
                    <input
                      value={parsed.branch_code || ''}
                      onChange={(e) => updatePayload((d) => ({ ...d, branch_code: e.target.value.toUpperCase() }))}
                      placeholder="e.g. BTECH-CSE"
                      className={UI_INPUT}
                      required
                    />
                  </label>
                  <label className="space-y-1.5">
                    <span className="font-medium text-slate-700 dark:text-slate-300">Program / Branch Name <span aria-hidden="true">*</span></span>
                    <input
                      value={parsed.branch_name || ''}
                      onChange={(e) => updatePayload((d) => ({ ...d, branch_name: e.target.value }))}
                      placeholder="e.g. B.Tech Computer Science"
                      className={UI_INPUT}
                      required
                    />
                  </label>
                </div>
              </div>

              <div className="setup-form-section">
                <div className="space-y-1">
                  <h3 className="text-[13px] font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-1.5">
                    <Layers className="w-3.5 h-3.5 text-slate-500" aria-hidden="true" />
                    Academic term
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Year, semester index and display label attached to imported curriculum.
                  </p>
                </div>
                <div className="grid sm:grid-cols-3 gap-3.5 text-xs">
                  <label className="space-y-1.5">
                    <span className="font-medium text-slate-700 dark:text-slate-300">Academic Year <span aria-hidden="true">*</span></span>
                    <input
                      type="number"
                      min={2020}
                      max={2100}
                      step={1}
                      value={parsed.academic_year ?? ''}
                      onChange={(e) => updateIntegerField('academic_year', e.target.value)}
                      placeholder="2026"
                      className={`${UI_INPUT} tabular-nums`}
                      required
                      aria-invalid={!academicYearValid && parsed.academic_year !== undefined}
                    />
                  </label>
                  <label className="space-y-1.5">
                    <span className="font-medium text-slate-700 dark:text-slate-300">Semester <span aria-hidden="true">*</span></span>
                    <input
                      type="number"
                      min={1}
                      max={4}
                      step={1}
                      value={parsed.semester ?? ''}
                      onChange={(e) => updateIntegerField('semester', e.target.value)}
                      placeholder="1"
                      className={`${UI_INPUT} tabular-nums`}
                      required
                      aria-invalid={!semesterValid && parsed.semester !== undefined}
                    />
                  </label>
                  <label className="space-y-1.5">
                    <span className="font-medium text-slate-700 dark:text-slate-300">Academic Term Label <span aria-hidden="true">*</span></span>
                    <input
                      value={parsed.academic_label || ''}
                      onChange={(e) => updatePayload((d) => ({ ...d, academic_label: e.target.value }))}
                      placeholder="e.g. 2026-27 Odd"
                      className={UI_INPUT}
                      required
                    />
                  </label>
                </div>
              </div>

              <div className="setup-form-section !pb-1">
                <div className="space-y-1">
                  <h3 className="text-[13px] font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-1.5">
                    <Building2 className="w-3.5 h-3.5 text-slate-500" aria-hidden="true" />
                    Campus &amp; building
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Physical campus and academic block used for room grouping and travel checks.
                  </p>
                </div>
                <div className="grid sm:grid-cols-2 gap-3.5 text-xs">
                  <label className="space-y-1.5">
                    <span className="font-medium text-slate-700 dark:text-slate-300">Campus Code <span aria-hidden="true">*</span></span>
                    <input
                      value={parsed.campus_code || ''}
                      onChange={(e) => updatePayload((d) => ({ ...d, campus_code: e.target.value.toUpperCase() }))}
                      placeholder="e.g. MAIN"
                      className={UI_INPUT}
                      required
                    />
                  </label>
                  <label className="space-y-1.5">
                    <span className="font-medium text-slate-700 dark:text-slate-300">Campus Name <span aria-hidden="true">*</span></span>
                    <input
                      value={parsed.campus_name || ''}
                      onChange={(e) => updatePayload((d) => ({ ...d, campus_name: e.target.value }))}
                      placeholder="e.g. Main Campus"
                      className={UI_INPUT}
                      required
                    />
                  </label>
                  <label className="space-y-1.5">
                    <span className="font-medium text-slate-700 dark:text-slate-300">Building Code <span aria-hidden="true">*</span></span>
                    <input
                      value={parsed.building_code || ''}
                      onChange={(e) => updatePayload((d) => ({ ...d, building_code: e.target.value.toUpperCase() }))}
                      placeholder="e.g. BLK-A"
                      className={UI_INPUT}
                      required
                    />
                  </label>
                  <label className="space-y-1.5">
                    <span className="font-medium text-slate-700 dark:text-slate-300">Building Name <span aria-hidden="true">*</span></span>
                    <input
                      value={parsed.building_name || ''}
                      onChange={(e) => updatePayload((d) => ({ ...d, building_name: e.target.value }))}
                      placeholder="e.g. Academic Block A"
                      className={UI_INPUT}
                      required
                    />
                  </label>
                </div>
              </div>
            </div>
          )}

          {/* Sub-Tab 2: Rooms */}
          {subTab === 'rooms' && (
            <div className="space-y-4">
              <div className="flex flex-wrap justify-between items-center gap-3">
                <p className="text-[13px] text-slate-600 dark:text-slate-400">
                  Define each room’s type, seating capacity, block, equipment tags and shift access.
                </p>
                <button
                  type="button"
                  onClick={() => updatePayload((d) => ({ ...d, rooms: [...(d.rooms || []), {}] }))}
                  className={UI_SECONDARY_BTN}
                >
                  <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Room
                </button>
              </div>
              {rooms.length === 0 ? (
                <div className="py-12 px-4 text-center rounded-xl border border-dashed border-slate-300 dark:border-[#2b2f38] bg-slate-50/40 dark:bg-[#121419] space-y-2.5">
                  <div className="mx-auto w-9 h-9 rounded-full bg-slate-100 dark:bg-[#1a1e26] flex items-center justify-center text-slate-500">
                    <DoorOpen className="w-4 h-4" aria-hidden="true" />
                  </div>
                  <p className="text-[13px] font-medium text-slate-800 dark:text-slate-200">No draft rooms added</p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
                    Add classrooms, labs or seminar halls individually, or import a spreadsheet if you manage a large campus.
                  </p>
                </div>
              ) : (
                <div className="divide-y divide-slate-200/80 dark:divide-[#23262d] rounded-xl border border-slate-200/80 dark:border-[#23262d] overflow-hidden">
                  {rooms.map((rm, idx) => (
                    <div key={idx} className="p-4 space-y-3 bg-white dark:bg-[#0e1014]">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                          Room #{idx + 1}{rm.code ? ` · ${rm.code}` : ''}
                        </span>
                        <button
                          type="button"
                          onClick={() => updatePayload((d) => ({ ...d, rooms: (d.rooms || []).filter((_, i) => i !== idx) }))}
                          className={`${UI_GHOST_BTN} text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30`}
                          aria-label={`Remove room ${rm.code || idx + 1}`}
                        >
                          <Trash2 className="w-3.5 h-3.5" aria-hidden="true" /> Remove
                        </button>
                      </div>
                      <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Room Code</span>
                          <input
                            value={rm.code ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.rooms || [])];
                                copy[idx] = { ...copy[idx], code: e.target.value.toUpperCase() };
                                return { ...d, rooms: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Type</span>
                          <input
                            value={rm.room_type ?? ''}
                            placeholder="classroom, computer_lab"
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.rooms || [])];
                                copy[idx] = { ...copy[idx], room_type: e.target.value };
                                return { ...d, rooms: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Capacity</span>
                          <input
                            type="number"
                            min={1}
                            max={1000}
                            value={rm.capacity ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.rooms || [])];
                                const room = { ...copy[idx] };
                                if (e.target.value === '') delete room.capacity;
                                else room.capacity = Number(e.target.value);
                                copy[idx] = room;
                                return { ...d, rooms: copy };
                              })
                            }
                            className={`${UI_INPUT} tabular-nums`}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Block</span>
                          <input
                            value={rm.block ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.rooms || [])];
                                copy[idx] = { ...copy[idx], block: e.target.value };
                                return { ...d, rooms: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Equipment Tags (comma)</span>
                          <input
                            value={(rm.equipment_tags || []).join(', ')}
                            placeholder="PROJECTOR, FPGA"
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.rooms || [])];
                                copy[idx] = {
                                  ...copy[idx],
                                  equipment_tags: e.target.value.split(',').map((t) => t.trim().toUpperCase()).filter(Boolean),
                                };
                                return { ...d, rooms: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Allowed Shift Codes (comma)</span>
                          <input
                            value={(rm.allowed_shift_codes || []).join(', ')}
                            placeholder="Blank allows every shift"
                            aria-label={`Allowed shift codes for ${rm.code || `room ${idx + 1}`}`}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.rooms || [])];
                                copy[idx] = {
                                  ...copy[idx],
                                  allowed_shift_codes: e.target.value.split(',').map((code) => code.trim().toUpperCase()).filter(Boolean),
                                };
                                return { ...d, rooms: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">GPU Capable?</span>
                          <select
                            value={rm.gpu_capable === undefined ? '' : String(rm.gpu_capable)}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.rooms || [])];
                                const room = { ...copy[idx] };
                                if (e.target.value === '') delete room.gpu_capable;
                                else room.gpu_capable = e.target.value === 'true';
                                copy[idx] = room;
                                return { ...d, rooms: copy };
                              })
                            }
                            className={UI_INPUT}
                          >
                            <option value="">Choose yes/no</option>
                            <option value="true">Yes</option>
                            <option value="false">No</option>
                          </select>
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Accessible?</span>
                          <select
                            value={rm.is_ada_accessible === undefined ? '' : String(rm.is_ada_accessible)}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.rooms || [])];
                                const room = { ...copy[idx] };
                                if (e.target.value === '') delete room.is_ada_accessible;
                                else room.is_ada_accessible = e.target.value === 'true';
                                copy[idx] = room;
                                return { ...d, rooms: copy };
                              })
                            }
                            className={UI_INPUT}
                          >
                            <option value="">Choose yes/no</option>
                            <option value="true">Yes</option>
                            <option value="false">No</option>
                          </select>
                        </label>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Sub-Tab 3: Faculty */}
          {subTab === 'faculty' && (
            <div className="space-y-4">
              <div className="flex flex-wrap justify-between items-center gap-3">
                <p className="text-[13px] text-slate-600 dark:text-slate-400">
                  Enter each instructor’s identifier, designation and approved weekly and daily teaching limits.
                </p>
                <button
                  type="button"
                  onClick={() => updatePayload((d) => ({ ...d, faculty: [...(d.faculty || []), {}] }))}
                  className={UI_SECONDARY_BTN}
                >
                  <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Faculty
                </button>
              </div>
              {faculty.length === 0 ? (
                <div className="py-12 px-4 text-center rounded-xl border border-dashed border-slate-300 dark:border-[#2b2f38] bg-slate-50/40 dark:bg-[#121419] space-y-2.5">
                  <div className="mx-auto w-9 h-9 rounded-full bg-slate-100 dark:bg-[#1a1e26] flex items-center justify-center text-slate-500">
                    <Users className="w-4 h-4" aria-hidden="true" />
                  </div>
                  <p className="text-[13px] font-medium text-slate-800 dark:text-slate-200">No draft faculty added</p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
                    Add instructors with approved weekly and daily teaching limits so readiness checks can validate workload balance.
                  </p>
                </div>
              ) : (
                <div className="divide-y divide-slate-200/80 dark:divide-[#23262d] rounded-xl border border-slate-200/80 dark:border-[#23262d] overflow-hidden">
                  {faculty.map((f, idx) => (
                    <div key={idx} className="p-4 space-y-3 bg-white dark:bg-[#0e1014]">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                          Faculty #{idx + 1}{f.employee_id ? ` · ${f.employee_id}` : ''}
                        </span>
                        <button
                          type="button"
                          onClick={() => updatePayload((d) => ({ ...d, faculty: (d.faculty || []).filter((_, i) => i !== idx) }))}
                          className={`${UI_GHOST_BTN} text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30`}
                        >
                          <Trash2 className="w-3.5 h-3.5" aria-hidden="true" /> Remove
                        </button>
                      </div>
                      <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs items-end">
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Employee ID</span>
                          <input
                            value={f.employee_id ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.faculty || [])];
                                copy[idx] = { ...copy[idx], employee_id: e.target.value };
                                return { ...d, faculty: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                        <label className="space-y-1 sm:col-span-2">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Full Name</span>
                          <input
                            value={f.name ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.faculty || [])];
                                copy[idx] = { ...copy[idx], name: e.target.value };
                                return { ...d, faculty: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Designation</span>
                          <input
                            value={f.designation ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.faculty || [])];
                                copy[idx] = { ...copy[idx], designation: e.target.value };
                                return { ...d, faculty: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Max Hrs/Wk</span>
                          <input
                            type="number"
                            min={1}
                            max={45}
                            value={f.max_hours_per_week ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.faculty || [])];
                                const member = { ...copy[idx] };
                                if (e.target.value === '') delete member.max_hours_per_week;
                                else member.max_hours_per_week = Number(e.target.value);
                                copy[idx] = member;
                                return { ...d, faculty: copy };
                              })
                            }
                            className={`${UI_INPUT} tabular-nums`}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Max classes/day</span>
                          <input
                            type="number"
                            min={1}
                            max={16}
                            value={f.max_daily_classes ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.faculty || [])];
                                const member = { ...copy[idx] };
                                if (e.target.value === '') delete member.max_daily_classes;
                                else member.max_daily_classes = Number(e.target.value);
                                copy[idx] = member;
                                return { ...d, faculty: copy };
                              })
                            }
                            className={`${UI_INPUT} tabular-nums`}
                          />
                        </label>
                        <label className="flex items-center gap-2 text-xs text-slate-700 dark:text-slate-300 h-9 sm:col-span-2">
                          <input
                            type="checkbox"
                            checked={Boolean(f.is_lab_only)}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.faculty || [])];
                                copy[idx] = { ...copy[idx], is_lab_only: e.target.checked };
                                return { ...d, faculty: copy };
                              })
                            }
                            className="h-4 w-4 rounded border-slate-300 accent-[#533afd]"
                          />
                          <span>Lab-only faculty (restricted from theory lectures)</span>
                        </label>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Sub-Tab 4: Subjects & Baskets */}
          {subTab === 'subjects' && (
            <div className="space-y-6">
              <div className="space-y-4">
                <div className="flex flex-wrap justify-between items-center gap-3">
                  <p className="text-[13px] text-slate-600 dark:text-slate-400">
                    Define weekly lecture, tutorial and lab hours, delivery mode and consecutive block requirements.
                  </p>
                  <button
                    type="button"
                    onClick={() => updatePayload((d) => ({ ...d, subjects: [...(d.subjects || []), {}] }))}
                    className={UI_SECONDARY_BTN}
                  >
                    <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Course
                  </button>
                </div>
                {subjects.length === 0 ? (
                  <div className="py-12 px-4 text-center rounded-xl border border-dashed border-slate-300 dark:border-[#2b2f38] bg-slate-50/40 dark:bg-[#121419] space-y-2.5">
                    <div className="mx-auto w-9 h-9 rounded-full bg-slate-100 dark:bg-[#1a1e26] flex items-center justify-center text-slate-500">
                      <BookOpen className="w-4 h-4" aria-hidden="true" />
                    </div>
                    <p className="text-[13px] font-medium text-slate-800 dark:text-slate-200">No draft courses added</p>
                    <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
                      Add lecture, tutorial or lab courses first, then link them to student sections under Sections &amp; Assign.
                    </p>
                  </div>
                ) : (
                  <div className="divide-y divide-slate-200/80 dark:divide-[#23262d] rounded-xl border border-slate-200/80 dark:border-[#23262d] overflow-hidden">
                    {subjects.map((sub, idx) => (
                      <div key={idx} className="p-4 space-y-3 bg-white dark:bg-[#0e1014]">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                            Course #{idx + 1}{sub.code ? ` · ${sub.code}` : ''}
                          </span>
                          <button
                            type="button"
                            onClick={() => updatePayload((d) => ({ ...d, subjects: (d.subjects || []).filter((_, i) => i !== idx) }))}
                            className={`${UI_GHOST_BTN} text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30`}
                          >
                            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" /> Remove
                          </button>
                        </div>
                        <div className="grid sm:grid-cols-2 lg:grid-cols-6 gap-3 text-xs items-end">
                          <label className="space-y-1">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Code</span>
                            <input
                              value={sub.code ?? ''}
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  copy[idx] = { ...copy[idx], code: e.target.value.toUpperCase() };
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={UI_INPUT}
                            />
                          </label>
                          <label className="space-y-1 sm:col-span-2">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Title</span>
                            <input
                              value={sub.full_name ?? ''}
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  copy[idx] = { ...copy[idx], full_name: e.target.value };
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={UI_INPUT}
                            />
                          </label>
                          <label className="space-y-1">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Lecture Hrs</span>
                            <input
                              type="number"
                              min={0}
                              max={20}
                              value={sub.lecture_hours ?? ''}
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  const subject = { ...copy[idx] };
                                  if (e.target.value === '') delete subject.lecture_hours;
                                  else subject.lecture_hours = Number(e.target.value);
                                  copy[idx] = subject;
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={`${UI_INPUT} tabular-nums`}
                              aria-label={`${sub.code || `subject ${idx + 1}`} lecture hours`}
                            />
                          </label>
                          <label className="space-y-1">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Tutorial Hrs</span>
                            <input
                              type="number"
                              min={0}
                              max={10}
                              value={sub.tutorial_hours ?? ''}
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  const subject = { ...copy[idx] };
                                  if (e.target.value === '') delete subject.tutorial_hours;
                                  else subject.tutorial_hours = Number(e.target.value);
                                  copy[idx] = subject;
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={`${UI_INPUT} tabular-nums`}
                              aria-label={`${sub.code || `subject ${idx + 1}`} tutorial hours`}
                            />
                          </label>
                          <label className="space-y-1">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Lab Hrs</span>
                            <input
                              type="number"
                              min={0}
                              max={20}
                              value={sub.lab_hours ?? ''}
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  const subject = { ...copy[idx] };
                                  if (e.target.value === '') delete subject.lab_hours;
                                  else subject.lab_hours = Number(e.target.value);
                                  copy[idx] = subject;
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={`${UI_INPUT} tabular-nums`}
                              aria-label={`${sub.code || `subject ${idx + 1}`} lab hours`}
                            />
                          </label>
                          <label className="space-y-1">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Slot Type</span>
                            <input
                              value={sub.slot_type ?? ''}
                              placeholder="L, T, P"
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  copy[idx] = { ...copy[idx], slot_type: e.target.value.toUpperCase() };
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={UI_INPUT}
                            />
                          </label>
                          <label className="space-y-1">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Delivery Modality</span>
                            <input
                              value={sub.delivery_modality ?? ''}
                              placeholder="THEORY, LAB"
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  copy[idx] = { ...copy[idx], delivery_modality: e.target.value.toUpperCase() };
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={UI_INPUT}
                            />
                          </label>
                          <label className="space-y-1">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Req. Tags</span>
                            <input
                              value={(sub.required_equipment_tags || []).join(', ')}
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  copy[idx] = {
                                    ...copy[idx],
                                    required_equipment_tags: e.target.value.split(',').map((t) => t.trim().toUpperCase()).filter(Boolean),
                                  };
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={UI_INPUT}
                            />
                          </label>
                          <label className="space-y-1">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Lab Subject?</span>
                            <select
                              value={sub.is_lab === undefined ? '' : String(sub.is_lab)}
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  const subject = { ...copy[idx] };
                                  if (e.target.value === '') delete subject.is_lab;
                                  else subject.is_lab = e.target.value === 'true';
                                  copy[idx] = subject;
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={UI_INPUT}
                            >
                              <option value="">Choose yes/no</option>
                              <option value="true">Yes</option>
                              <option value="false">No</option>
                            </select>
                          </label>
                          <label className="space-y-1">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Requires GPU?</span>
                            <select
                              value={sub.gpu_required === undefined ? '' : String(sub.gpu_required)}
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  const subject = { ...copy[idx] };
                                  if (e.target.value === '') delete subject.gpu_required;
                                  else subject.gpu_required = e.target.value === 'true';
                                  copy[idx] = subject;
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={UI_INPUT}
                            >
                              <option value="">Choose yes/no</option>
                              <option value="true">Yes</option>
                              <option value="false">No</option>
                            </select>
                          </label>
                          <label className="space-y-1">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Lab Batches?</span>
                            <select
                              value={sub.lab_batch_required === undefined ? '' : String(sub.lab_batch_required)}
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  const subject = { ...copy[idx] };
                                  if (e.target.value === '') delete subject.lab_batch_required;
                                  else subject.lab_batch_required = e.target.value === 'true';
                                  copy[idx] = subject;
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={UI_INPUT}
                            >
                              <option value="">Choose yes/no</option>
                              <option value="true">Yes</option>
                              <option value="false">No</option>
                            </select>
                          </label>
                          <label className="space-y-1 sm:col-span-2">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Consecutive periods (1–12)</span>
                            <input
                              type="number"
                              min={1}
                              max={12}
                              placeholder="Use regulation default"
                              aria-label={`Consecutive periods for ${sub.code || `subject ${idx + 1}`}`}
                              value={sub.requires_consecutive ?? ''}
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.subjects || [])];
                                  const subject = { ...copy[idx] };
                                  if (e.target.value === '') delete subject.requires_consecutive;
                                  else subject.requires_consecutive = Number(e.target.value);
                                  copy[idx] = subject;
                                  return { ...d, subjects: copy };
                                })
                              }
                              className={`${UI_INPUT} tabular-nums`}
                            />
                          </label>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="pt-4 border-t border-slate-200/80 dark:border-[#23262d] space-y-3">
                <div className="flex flex-wrap justify-between items-center gap-3">
                  <div className="text-[13px] font-semibold text-slate-900 dark:text-slate-100">
                    Elective Baskets ({baskets.length})
                  </div>
                  <button
                    type="button"
                    onClick={() => updatePayload((d) => ({ ...d, elective_baskets: [...(d.elective_baskets || []), {}] }))}
                    className={UI_SECONDARY_BTN}
                  >
                    <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Basket
                  </button>
                </div>
                {baskets.length > 0 && (
                  <div className="divide-y divide-slate-200/80 dark:divide-[#23262d] rounded-xl border border-slate-200/80 dark:border-[#23262d] overflow-hidden">
                    {baskets.map((bk, bidx) => (
                      <div key={bidx} className="p-4 grid sm:grid-cols-2 lg:grid-cols-6 gap-3 items-end text-xs bg-white dark:bg-[#0e1014]">
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Basket Code</span>
                          <input
                            value={bk.code ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.elective_baskets || [])];
                                copy[bidx] = { ...copy[bidx], code: e.target.value.toUpperCase() };
                                return { ...d, elective_baskets: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Basket Name</span>
                          <input
                            value={bk.name ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.elective_baskets || [])];
                                copy[bidx] = { ...copy[bidx], name: e.target.value };
                                return { ...d, elective_baskets: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Year Level</span>
                          <input
                            type="number"
                            min={1}
                            step={1}
                            value={bk.year_level ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.elective_baskets || [])];
                                const basket = { ...copy[bidx] };
                                if (e.target.value === '') delete basket.year_level;
                                else basket.year_level = Number(e.target.value);
                                copy[bidx] = basket;
                                return { ...d, elective_baskets: copy };
                              })
                            }
                            className={`${UI_INPUT} tabular-nums`}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Slots / Week</span>
                          <input
                            type="number"
                            min={1}
                            max={15}
                            value={bk.slots_per_week ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.elective_baskets || [])];
                                const basket = { ...copy[bidx] };
                                if (e.target.value === '') delete basket.slots_per_week;
                                else basket.slots_per_week = Number(e.target.value);
                                copy[bidx] = basket;
                                return { ...d, elective_baskets: copy };
                              })
                            }
                            className={`${UI_INPUT} tabular-nums`}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Subject Codes</span>
                          <input
                            value={(bk.subject_codes || []).join(', ')}
                            placeholder="PE301, PE302"
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.elective_baskets || [])];
                                copy[bidx] = {
                                  ...copy[bidx],
                                  subject_codes: e.target.value.split(',').map((code) => code.trim().toUpperCase()).filter(Boolean),
                                };
                                return { ...d, elective_baskets: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                        <button
                          type="button"
                          onClick={() => updatePayload((d) => ({ ...d, elective_baskets: (d.elective_baskets || []).filter((_, i) => i !== bidx) }))}
                          className={`${UI_GHOST_BTN} text-rose-600 dark:text-rose-400 justify-self-end`}
                          aria-label={`Remove basket ${bk.code || bidx + 1}`}
                        >
                          <Trash2 className="w-3.5 h-3.5" aria-hidden="true" /> Remove
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Sub-Tab 5: Sections & Assignments */}
          {subTab === 'assignments' && (
            <div className="space-y-5">
              {sections.length > 0 && (
                <div className="grid sm:grid-cols-2 gap-3">
                  {sections.map((sec, sidx) => (
                    <div key={sidx} className={`${UI_SURFACE} p-4 text-xs space-y-3`}>
                      <div className="flex items-center justify-between font-semibold text-slate-900 dark:text-slate-100">
                        <span>{sec.name || `Section ${sidx + 1}`} (Yr {sec.year_level ?? 'unset'})</span>
                        <span className="tabular-nums text-slate-500 dark:text-slate-400 font-normal">
                          {sec.strength ?? '—'} students · {sec.shift_code || 'shift unset'}
                        </span>
                      </div>
                      <div className="grid sm:grid-cols-3 gap-2.5">
                        <label className="space-y-1">
                          <span className="text-slate-600 dark:text-slate-400">Year level</span>
                          <input
                            type="number"
                            min={1}
                            max={6}
                            value={sec.year_level ?? ''}
                            aria-label={`Year level for ${sec.name || `section ${sidx + 1}`}`}
                            onChange={(event) =>
                              updatePayload((d) => {
                                const copy = [...(d.sections || [])];
                                const secItem = { ...copy[sidx] };
                                if (event.target.value === '') delete secItem.year_level;
                                else secItem.year_level = Number(event.target.value);
                                copy[sidx] = secItem;
                                return { ...d, sections: copy };
                              })
                            }
                            className={`${UI_INPUT} tabular-nums`}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="text-slate-600 dark:text-slate-400">Strength</span>
                          <input
                            type="number"
                            min={1}
                            max={500}
                            value={sec.strength ?? ''}
                            aria-label={`Strength for ${sec.name || `section ${sidx + 1}`}`}
                            onChange={(event) =>
                              updatePayload((d) => {
                                const copy = [...(d.sections || [])];
                                const secItem = { ...copy[sidx] };
                                if (event.target.value === '') delete secItem.strength;
                                else secItem.strength = Number(event.target.value);
                                copy[sidx] = secItem;
                                return { ...d, sections: copy };
                              })
                            }
                            className={`${UI_INPUT} tabular-nums`}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="text-slate-600 dark:text-slate-400">Assigned calendar shift</span>
                          <input
                            value={sec.shift_code ?? ''}
                            placeholder="e.g. REGULAR"
                            aria-label={`Calendar shift for ${sec.name || `section ${sidx + 1}`}`}
                            onChange={(event) =>
                              updatePayload((d) => {
                                const copy = [...(d.sections || [])];
                                copy[sidx] = { ...copy[sidx], shift_code: event.target.value.toUpperCase() };
                                return { ...d, sections: copy };
                              })
                            }
                            className={UI_INPUT}
                          />
                        </label>
                      </div>
                      <div className="text-[11px] text-slate-500 dark:text-slate-400">
                        Sub-batches: {(sec.batches || []).map((b) => `${b.batch_name}(${b.student_count})`).join(', ') || 'None'}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              <div className="flex flex-wrap justify-between items-center gap-3">
                <span className="text-[13px] font-semibold text-slate-900 dark:text-slate-100">
                  Section-Course-Faculty Assignments ({assignments.length})
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  {workspaceActive && (
                    <Link href="/configure?tab=sections" className={UI_GHOST_BTN}>
                      Manage Section Profiles &amp; Cohorts
                    </Link>
                  )}
                  <button
                    type="button"
                    onClick={() =>
                      updatePayload((d) => ({
                        ...d,
                        assignments: [...(d.assignments || []), { section_name: '', subject_code: '' }],
                      }))
                    }
                    className={UI_SECONDARY_BTN}
                  >
                    <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Assignment
                  </button>
                </div>
              </div>

              {assignments.length === 0 ? (
                <div className="py-12 px-4 text-center rounded-xl border border-dashed border-slate-300 dark:border-[#2b2f38] bg-slate-50/40 dark:bg-[#121419] space-y-2.5">
                  <div className="mx-auto w-9 h-9 rounded-full bg-slate-100 dark:bg-[#1a1e26] flex items-center justify-center text-slate-500">
                    <Layers className="w-4 h-4" aria-hidden="true" />
                  </div>
                  <p className="text-[13px] font-medium text-slate-800 dark:text-slate-200">No draft assignments added</p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
                    Link each section and course with weekly lecture, tutorial or lab periods and an assigned instructor.
                  </p>
                </div>
              ) : (
                <div className="divide-y divide-slate-200/80 dark:divide-[#23262d] rounded-xl border border-slate-200/80 dark:border-[#23262d] overflow-hidden">
                  {assignments.map((asgn, aidx) => (
                    <div key={aidx} className="p-4 space-y-3 bg-white dark:bg-[#0e1014]">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                          Assignment #{aidx + 1}
                        </span>
                        <button
                          type="button"
                          onClick={() => updatePayload((d) => ({ ...d, assignments: (d.assignments || []).filter((_, i) => i !== aidx) }))}
                          className={`${UI_GHOST_BTN} text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30`}
                        >
                          <Trash2 className="w-3.5 h-3.5" aria-hidden="true" /> Remove
                        </button>
                      </div>
                      <div className="grid sm:grid-cols-2 lg:grid-cols-7 gap-3 items-end text-xs">
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Section</span>
                          <select
                            value={asgn.section_name ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.assignments || [])];
                                copy[aidx] = { ...copy[aidx], section_name: e.target.value };
                                return { ...d, assignments: copy };
                              })
                            }
                            className={UI_INPUT}
                          >
                            <option value="">Select section</option>
                            {sections.map((s) => (
                              <option key={s.name} value={s.name || ''}>{s.name || 'Unnamed section'}</option>
                            ))}
                          </select>
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Subject</span>
                          <select
                            value={asgn.subject_code ?? ''}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.assignments || [])];
                                copy[aidx] = { ...copy[aidx], subject_code: e.target.value };
                                return { ...d, assignments: copy };
                              })
                            }
                            className={UI_INPUT}
                          >
                            <option value="">Select subject</option>
                            {subjects.map((s) => (
                              <option key={s.code} value={s.code}>{s.code}</option>
                            ))}
                          </select>
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Lecture slots</span>
                          <input
                            type="number"
                            min={0}
                            max={20}
                            value={asgn.lecture_slots ?? ''}
                            aria-label={`Lecture slots for assignment ${aidx + 1}`}
                            onChange={(event) => updateAssignmentSlot(aidx, 'lecture_slots', event.target.value)}
                            className={`${UI_INPUT} tabular-nums`}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Tutorial slots</span>
                          <input
                            type="number"
                            min={0}
                            max={10}
                            value={asgn.tutorial_slots ?? ''}
                            aria-label={`Tutorial slots for assignment ${aidx + 1}`}
                            onChange={(event) => updateAssignmentSlot(aidx, 'tutorial_slots', event.target.value)}
                            className={`${UI_INPUT} tabular-nums`}
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Lab slots</span>
                          <input
                            type="number"
                            min={0}
                            max={20}
                            value={asgn.lab_slots ?? ''}
                            aria-label={`Lab slots for assignment ${aidx + 1}`}
                            onChange={(event) => updateAssignmentSlot(aidx, 'lab_slots', event.target.value)}
                            className={`${UI_INPUT} tabular-nums`}
                          />
                        </label>
                        <label className="space-y-1 lg:col-span-2">
                          <span className="font-medium text-slate-600 dark:text-slate-400">Lead Faculty ID</span>
                          <select
                            value={(asgn.lab_slots ?? 0) > 0 ? (asgn.lab_faculty_emp_id || '') : (asgn.lecture_faculty_emp_id || '')}
                            onChange={(e) =>
                              updatePayload((d) => {
                                const copy = [...(d.assignments || [])];
                                const val = e.target.value || null;
                                if ((copy[aidx].lab_slots ?? 0) > 0) copy[aidx] = { ...copy[aidx], lab_faculty_emp_id: val };
                                else copy[aidx] = { ...copy[aidx], lecture_faculty_emp_id: val };
                                return { ...d, assignments: copy };
                              })
                            }
                            className={UI_INPUT}
                          >
                            <option value="">Unassigned</option>
                            {faculty.map((f) => (
                              <option key={f.employee_id} value={f.employee_id}>{f.employee_id} · {f.name}</option>
                            ))}
                          </select>
                        </label>
                        {(asgn.lab_slots ?? 0) > 0 && (
                          <label className="space-y-1 lg:col-span-2">
                            <span className="font-medium text-slate-600 dark:text-slate-400">Lab block override (1–12)</span>
                            <input
                              type="number"
                              min={1}
                              max={12}
                              placeholder="Use regulation default"
                              aria-label={`Lab consecutive override for assignment ${aidx + 1}`}
                              value={asgn.lab_consecutive_override ?? ''}
                              onChange={(e) =>
                                updatePayload((d) => {
                                  const copy = [...(d.assignments || [])];
                                  const item = { ...copy[aidx] };
                                  if (e.target.value === '') delete item.lab_consecutive_override;
                                  else item.lab_consecutive_override = Number(e.target.value);
                                  copy[aidx] = item;
                                  return { ...d, assignments: copy };
                                })
                              }
                              className={`${UI_INPUT} tabular-nums`}
                            />
                          </label>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Sub-Tab 6: Raw JSON Payload */}
          {subTab === 'json' && (
            <div className="space-y-2">
              <label htmlFor="bootstrap-json" className="block text-xs font-medium text-slate-600 dark:text-slate-400">
                Bootstrap Payload JSON (Rooms, Equipment Tags, Faculty, Subjects, Sections, Lab Batches, CBCS Elective Baskets, Demands)
              </label>
              <textarea
                id="bootstrap-json"
                value={bootstrapJson}
                onChange={(e) => onChangeBootstrapJson(e.target.value)}
                rows={16}
                className={`${UI_INPUT} h-auto font-mono text-xs leading-relaxed`}
              />
            </div>
          )}

          {bootstrapReadbackWarning && (
            <div role="alert" className="rounded-lg border border-amber-300 dark:border-amber-700/60 bg-amber-50 dark:bg-amber-950/30 px-4 py-3 text-xs text-amber-900 dark:text-amber-100">
              {bootstrapReadbackWarning}
            </div>
          )}

          {bootstrapPreview && (
            <section aria-labelledby="bootstrap-preview-title" className="rounded-xl border border-indigo-200 dark:border-indigo-900 bg-indigo-50/70 dark:bg-indigo-950/25 p-5 space-y-4">
              <div>
                <h3 id="bootstrap-preview-title" className="font-semibold text-sm text-indigo-950 dark:text-indigo-100">
                  Review server bootstrap preview
                </h3>
                <p className="mt-1 text-xs text-indigo-900/90 dark:text-indigo-200">
                  Institution #{bootstrapPreview.institution_id} · Year {bootstrapPreview.academic_year}, Semester {bootstrapPreview.semester} · revision {bootstrapPreview.source_revision}. No data has been saved. Expires in {Math.ceil(bootstrapPreview.expires_in_seconds / 60)} min.
                </p>
              </div>
              <dl className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs">
                {(['create', 'update', 'unchanged', 'retained', 'rejected'] as const).map((action) => (
                  <div key={action} className="rounded-lg border border-indigo-200/80 dark:border-indigo-900 bg-white dark:bg-[#0e1014] px-3 py-2">
                    <dt className="capitalize text-slate-500 dark:text-slate-400">{action}</dt>
                    <dd className="font-semibold text-sm tabular-nums text-slate-900 dark:text-slate-100">{bootstrapPreview.summary[action] ?? 0}</dd>
                  </div>
                ))}
              </dl>
              <div className="max-h-72 overflow-auto rounded-lg border border-indigo-200/80 dark:border-indigo-900 bg-white dark:bg-[#0a0c0f] p-3 text-xs">
                <h4 className="font-semibold text-indigo-950 dark:text-indigo-100">Review all {bootstrapPreview.operations.length} entity operations</h4>
                <ul className="mt-2 space-y-2">
                  {bootstrapPreview.operations.map((operation, index) => (
                    <li key={`${operation.entity}:${operation.key}:${index}`} className="border-t border-slate-200 dark:border-[#23262d] pt-2">
                      <p>
                        <span className="font-semibold">{operation.entity}</span> · {operation.key} ·{' '}
                        <span className="uppercase">{operation.action}</span>
                        {operation.row_id ? ` · row ${operation.row_id}` : ''}
                      </p>
                      {operation.message && (
                        <p className="mt-1 text-rose-700 dark:text-rose-300">
                          {operation.code ? `${operation.code}: ` : ''}{operation.message}
                        </p>
                      )}
                      {Object.keys(operation.fields ?? {}).length > 0 && (
                        <ul className="mt-1 ml-4 list-disc">
                          {Object.entries(operation.fields ?? {}).map(([field, change]) => (
                            <li key={field}>
                              <code>{field}</code>: {JSON.stringify(change.before)} → {JSON.stringify(change.after)}
                            </li>
                          ))}
                        </ul>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
              <div className="flex flex-wrap justify-end gap-2">
                <button type="button" disabled={bootstrapping} onClick={onDiscardBootstrapPreview} className={UI_SECONDARY_BTN}>
                  Discard preview
                </button>
                <button
                  type="button"
                  disabled={bootstrapping || (bootstrapPreview.summary.rejected ?? 0) > 0}
                  onClick={onConfirmBootstrap}
                  className={UI_PRIMARY_BTN}
                >
                  {bootstrapping && bootstrapAction === 'confirm' && <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />}
                  Confirm reviewed changes and save
                </button>
              </div>
            </section>
          )}

          {bootstrapResult && (
            <div className="rounded-xl border border-emerald-200 dark:border-emerald-800/60 bg-emerald-50/70 dark:bg-emerald-950/25 p-4 text-xs text-emerald-900 dark:text-emerald-200 tabular-nums space-y-1.5">
              <p className="font-medium">
                Saved: {bootstrapResult.counts.rooms ?? 0} rooms · {bootstrapResult.counts.faculty ?? 0} faculty · {bootstrapResult.counts.subjects ?? 0} subjects ·{' '}
                {bootstrapResult.counts.sections ?? 0} sections · {bootstrapResult.counts.elective_baskets_created ?? 0} CBCS baskets.
              </p>
              {bootstrapResult.readback?.verified && (
                <p>Server read-back verified {bootstrapResult.readback.persisted.length} records.</p>
              )}
            </div>
          )}
        </div>

        {/* Always-visible readiness checklist & bulk tools footer (zero hidden accordions) */}
        <div className="px-6 py-4 bg-slate-50/60 dark:bg-[#121419] border-t border-slate-200/80 dark:border-[#23262d] space-y-3">
          {!payloadReady && !parseError && (
            <div
              role="status"
              aria-live="polite"
              className="rounded-lg border border-amber-200/90 dark:border-amber-800/60 bg-amber-50/70 dark:bg-amber-950/25 px-3.5 py-2.5 text-xs text-amber-950 dark:text-amber-100 space-y-1"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-semibold">
                  {missingCount} draft field{missingCount === 1 ? '' : 's'} needed before preview
                </div>
                {(stageMode === 'resources' || stageMode === 'curriculum') && invalidTextFields.length > 0 && (
                  <button
                    type="button"
                    onClick={() => { setLocalTab('org'); onSectionChange?.('org'); }}
                    className="text-xs font-semibold text-[#3d27d6] dark:text-[#b6adff] hover:underline cursor-pointer"
                  >
                    Fill structure in Stage 2 →
                  </button>
                )}
              </div>
              {invalidTextFields.length > 0 && (
                <p><strong>Required structure:</strong> {invalidTextFields.join(', ')}.</p>
              )}
              {(!academicYearValid || !semesterValid) && (
                <p><strong>Term bounds:</strong> Enter a whole academic year (2020–2100) and semester (1–4).</p>
              )}
              {configurationErrors.length > 0 && (
                <p><strong>Incomplete records:</strong> {configurationErrors.join('; ')}.</p>
              )}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2.5 text-xs">
              <span className="font-medium text-slate-600 dark:text-slate-400">Sample data &amp; bulk tools:</span>
              <button type="button" onClick={() => setConfirmStarterLoad(true)} className={UI_SECONDARY_BTN}>
                Load Demo Starter Pack (sample data)
              </button>
            </div>

            <button type="button" onClick={onRunBootstrap} disabled={bootstrapping || !payloadReady} className={UI_PRIMARY_BTN}>
            {bootstrapping && bootstrapAction === 'preview' ? (
              <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
            ) : (
              <FileSpreadsheet className="w-4 h-4" aria-hidden="true" />
            )}
            {bootstrapping && bootstrapAction === 'preview' ? 'Preparing preview…' : 'Preview bootstrap changes'}
            </button>
          </div>
        </div>
      </fieldset>
    </section>
  );
}
