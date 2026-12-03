'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { FileSpreadsheet, Loader2, Plus, Trash2, UploadCloud } from 'lucide-react';
import type { BootstrapApplyResponse, BootstrapPreviewResponse, InstitutionBootstrapPayload, InstitutionSummary } from '@/lib/institutionsApi';
import {
  buildStarterBootstrap,
  UI_CARD,
  UI_INPUT,
  UI_PRIMARY_BTN,
  UI_SECONDARY_BTN,
  UI_SURFACE,
} from './onboardingPresets';

interface BootstrapStructuredEditorProps {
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
}

type BootstrapSubTab = 'org' | 'rooms' | 'faculty' | 'subjects' | 'assignments' | 'json';
type InstitutionBootstrapDraft = Partial<InstitutionBootstrapPayload>;
type BootstrapRequiredTextField = 'department_code' | 'department_name' | 'branch_code' | 'branch_name'
  | 'academic_label' | 'campus_code' | 'campus_name' | 'building_code' | 'building_name';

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
}: BootstrapStructuredEditorProps) {
  const [subTab, setSubTab] = useState<BootstrapSubTab>('org');
  const [confirmStarterLoad, setConfirmStarterLoad] = useState(false);

  const { parsed, parseError } = useMemo(() => {
    try {
      const candidate: unknown = JSON.parse(bootstrapJson || '{}');
      if (!candidate || typeof candidate !== 'object' || Array.isArray(candidate)) {
        throw new Error('Payload must be a JSON object.');
      }
      const obj = candidate as InstitutionBootstrapDraft;
      return { parsed: obj, parseError: null as string | null };
    } catch (e) {
      return {
        parsed: {},
        parseError: e instanceof Error ? e.message : 'Invalid JSON',
      };
    }
  }, [bootstrapJson, institution.short_name]);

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
  const invalidTextFields = REQUIRED_TEXT_FIELDS
    .filter(({ key, minLength, maxLength }) => {
      const value = parsed[key];
      if (typeof value !== 'string') return true;
      const length = value.trim().length;
      return length < minLength || length > maxLength;
    })
    .map(({ label, minLength, maxLength }) => `${label} (${minLength}–${maxLength} characters)`);
  const academicYearValid = Number.isInteger(parsed.academic_year)
    && (parsed.academic_year ?? 0) >= 2020
    && (parsed.academic_year ?? 0) <= 2100;
  const semesterValid = Number.isInteger(parsed.semester)
    && (parsed.semester ?? 0) >= 1
    && (parsed.semester ?? 0) <= 4;
  const payloadReady = !parseError && invalidTextFields.length === 0 && academicYearValid && semesterValid;

  const updateIntegerField = (key: 'academic_year' | 'semester', value: string) => {
    const numberValue = value === '' ? undefined : Number(value);
    updatePayload((draft) => {
      const next = { ...draft };
      if (Number.isInteger(numberValue)) {
        next[key] = numberValue;
      } else {
        delete next[key];
      }
      return next;
    });
  };

  return (
    <section className={`${UI_CARD} p-6 space-y-5`}>
      <fieldset disabled={bootstrapping} className="contents">
        <legend className="sr-only">Bootstrap configuration and review</legend>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
            Structured Bootstrap &amp; CBCS Mapping
          </h2>
          <p className="text-sm text-slate-600 dark:text-slate-400">
            Configure campus hierarchy, rooms, hardware tags, faculty, curriculum courses, elective baskets, and section assignments for{' '}
            <span className="font-semibold text-slate-900 dark:text-slate-100">{institution.short_name}</span>.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setConfirmStarterLoad(true)}
            className={UI_SECONDARY_BTN}
          >
            Load Demo Starter Pack (sample data)
          </button>
          <button type="button" onClick={() => void onSwitchSession()} className={UI_SECONDARY_BTN}>
            <UploadCloud className="w-3.5 h-3.5" />
            Switch Session for Bulk CSV
          </button>
          <Link href="/import" className={UI_SECONDARY_BTN}>
            Bulk Import Excel
          </Link>
        </div>
      </div>

      {confirmStarterLoad && (
        <div role="alertdialog" aria-modal="true" aria-labelledby="starter-pack-confirm-title" className="rounded-lg border border-amber-300 dark:border-amber-700/60 bg-amber-50 dark:bg-amber-950/30 p-4 space-y-3">
          <h3 id="starter-pack-confirm-title" className="text-sm font-semibold text-amber-900 dark:text-amber-100">Load fictional demo data?</h3>
          <p className="text-xs text-amber-800 dark:text-amber-200">This replaces the current bootstrap draft with example CSE rooms, faculty, courses, and sections. Review and edit every value before saving; these are not institution records.</p>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setConfirmStarterLoad(false)} className={UI_SECONDARY_BTN}>Keep current draft</button>
            <button type="button" onClick={() => {
              onChangeBootstrapJson(JSON.stringify(buildStarterBootstrap(institution.short_name), null, 2));
              setConfirmStarterLoad(false);
            }} className={UI_PRIMARY_BTN}>Load sample data</button>
          </div>
        </div>
      )}

      {/* Mode Switcher Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-[#e3e8ee] dark:border-[#23252a] pb-3">
        {(
          [
            ['org', 'Campus & Hierarchy'],
            ['rooms', `Rooms (${rooms.length})`],
            ['faculty', `Faculty (${faculty.length})`],
            ['subjects', `Courses & Baskets (${subjects.length})`],
            ['assignments', `Sections & Assign (${assignments.length})`],
            ['json', 'Advanced JSON Payload'],
          ] as Array<[BootstrapSubTab, string]>
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setSubTab(id)}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
              subTab === id
                ? 'border-[#533afd] bg-[#533afd] text-white'
                : 'border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#16181c] text-slate-700 dark:text-slate-300 hover:border-[#533afd]/50'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {parseError && (
        <div className="rounded-lg border border-amber-300 dark:border-amber-700/60 bg-amber-50 dark:bg-amber-950/30 p-3 text-xs text-amber-800 dark:text-amber-200">
          JSON payload syntax issue detected ({parseError}). Correct the JSON or reload the sample pack before previewing.
        </div>
      )}

      {/* Sub-Tab 1: Hierarchy */}
      {subTab === 'org' && (
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
          <label className="space-y-1">
            <span className="font-medium text-slate-700 dark:text-slate-300">Department Code <span aria-hidden="true">*</span></span>
            <input
              value={parsed.department_code || ''}
              onChange={(e) => updatePayload((d) => ({ ...d, department_code: e.target.value.toUpperCase() }))}
              className={UI_INPUT}
              required
            />
          </label>
          <label className="space-y-1">
            <span className="font-medium text-slate-700 dark:text-slate-300">Department Name <span aria-hidden="true">*</span></span>
            <input
              value={parsed.department_name || ''}
              onChange={(e) => updatePayload((d) => ({ ...d, department_name: e.target.value }))}
              className={UI_INPUT}
              required
            />
          </label>
          <label className="space-y-1">
            <span className="font-medium text-slate-700 dark:text-slate-300">Program / Branch Code <span aria-hidden="true">*</span></span>
            <input
              value={parsed.branch_code || ''}
              onChange={(e) => updatePayload((d) => ({ ...d, branch_code: e.target.value.toUpperCase() }))}
              className={UI_INPUT}
              required
            />
          </label>
          <label className="space-y-1">
            <span className="font-medium text-slate-700 dark:text-slate-300">Program / Branch Name <span aria-hidden="true">*</span></span>
            <input
              value={parsed.branch_name || ''}
              onChange={(e) => updatePayload((d) => ({ ...d, branch_name: e.target.value }))}
              className={UI_INPUT}
              required
            />
          </label>
          <label className="space-y-1">
            <span className="font-medium text-slate-700 dark:text-slate-300">Academic Year <span aria-hidden="true">*</span></span>
            <input
              type="number"
              min={2020}
              max={2100}
              step={1}
              value={parsed.academic_year ?? ''}
              onChange={(e) => updateIntegerField('academic_year', e.target.value)}
              className={UI_INPUT}
              required
              aria-invalid={!academicYearValid}
            />
          </label>
          <label className="space-y-1">
            <span className="font-medium text-slate-700 dark:text-slate-300">Semester <span aria-hidden="true">*</span></span>
            <input
              type="number"
              min={1}
              max={4}
              step={1}
              value={parsed.semester ?? ''}
              onChange={(e) => updateIntegerField('semester', e.target.value)}
              className={UI_INPUT}
              required
              aria-invalid={!semesterValid}
            />
          </label>
          <label className="space-y-1">
            <span className="font-medium text-slate-700 dark:text-slate-300">Academic Term Label <span aria-hidden="true">*</span></span>
            <input
              value={parsed.academic_label || ''}
              onChange={(e) => updatePayload((d) => ({ ...d, academic_label: e.target.value }))}
              className={UI_INPUT}
              required
            />
          </label>
          <label className="space-y-1">
            <span className="font-medium text-slate-700 dark:text-slate-300">Campus Code <span aria-hidden="true">*</span></span>
            <input
              value={parsed.campus_code || ''}
              onChange={(e) => updatePayload((d) => ({ ...d, campus_code: e.target.value.toUpperCase() }))}
              className={UI_INPUT}
              required
            />
          </label>
          <label className="space-y-1">
            <span className="font-medium text-slate-700 dark:text-slate-300">Campus Name <span aria-hidden="true">*</span></span>
            <input
              value={parsed.campus_name || ''}
              onChange={(e) => updatePayload((d) => ({ ...d, campus_name: e.target.value }))}
              className={UI_INPUT}
              required
            />
          </label>
          <label className="space-y-1">
            <span className="font-medium text-slate-700 dark:text-slate-300">Building Code <span aria-hidden="true">*</span></span>
            <input
              value={parsed.building_code || ''}
              onChange={(e) => updatePayload((d) => ({ ...d, building_code: e.target.value.toUpperCase() }))}
              className={UI_INPUT}
              required
            />
          </label>
          <label className="space-y-1">
            <span className="font-medium text-slate-700 dark:text-slate-300">Building Name <span aria-hidden="true">*</span></span>
            <input
              value={parsed.building_name || ''}
              onChange={(e) => updatePayload((d) => ({ ...d, building_name: e.target.value }))}
              className={UI_INPUT}
              required
            />
          </label>
        </div>
      )}

      {/* Sub-Tab 2: Rooms */}
      {subTab === 'rooms' && (
        <div className="space-y-3">
          <div className="flex justify-between items-center">
            <span className="text-xs font-medium text-slate-600 dark:text-slate-400">
              Define physical lecture rooms and specialized laboratory venues with capacity &amp; shift access.
            </span>
            <button
              type="button"
              onClick={() =>
                updatePayload((d) => ({
                  ...d,
                  rooms: [
                    ...(d.rooms || []),
                    {
                      code: `${institution.short_name}-R${(d.rooms || []).length + 101}`,
                      room_type: 'classroom',
                      capacity: 60,
                      block: d.building_code || 'BLK-A',
                      equipment_tags: ['PROJECTOR'],
                      allowed_shift_codes: ['REGULAR'],
                    },
                  ],
                }))
              }
              className={UI_SECONDARY_BTN}
            >
              <Plus className="w-3.5 h-3.5" /> Add Room
            </button>
          </div>
          <div className="space-y-2">
            {rooms.map((rm, idx) => (
              <div key={idx} className={`${UI_SURFACE} p-3 grid sm:grid-cols-6 gap-2 items-end text-xs`}>
                <label className="space-y-1">
                  <span className="text-slate-500">Room Code</span>
                  <input
                    value={rm.code}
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
                  <span className="text-slate-500">Type</span>
                  <select
                    value={rm.room_type}
                    onChange={(e) =>
                      updatePayload((d) => {
                        const copy = [...(d.rooms || [])];
                        copy[idx] = { ...copy[idx], room_type: e.target.value };
                        return { ...d, rooms: copy };
                      })
                    }
                    className={UI_INPUT}
                  >
                    <option value="classroom">Classroom</option>
                    <option value="computer_lab">Computer Lab</option>
                    <option value="lecture_hall">Lecture Hall</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-slate-500">Capacity</span>
                  <input
                    type="number"
                    min={1}
                    value={rm.capacity}
                    onChange={(e) =>
                      updatePayload((d) => {
                        const copy = [...(d.rooms || [])];
                        copy[idx] = { ...copy[idx], capacity: Number(e.target.value) || 30 };
                        return { ...d, rooms: copy };
                      })
                    }
                    className={UI_INPUT}
                  />
                </label>
                <label className="space-y-1 sm:col-span-2">
                  <span className="text-slate-500">Equipment Tags (comma)</span>
                  <input
                    value={(rm.equipment_tags || []).join(', ')}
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
                <label className="space-y-1 sm:col-span-2">
                  <span className="text-slate-500">Allowed Shift Codes (comma)</span>
                  <input
                    value={(rm.allowed_shift_codes || []).join(', ')}
                    placeholder="REGULAR, EVENING"
                    aria-label={`Allowed shift codes for ${rm.code}`}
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
                <button
                  type="button"
                  onClick={() => updatePayload((d) => ({ ...d, rooms: (d.rooms || []).filter((_, i) => i !== idx) }))}
                  className={`${UI_SECONDARY_BTN} text-rose-600 dark:text-rose-400`}
                  aria-label={`Remove room ${rm.code}`}
                >
                  <Trash2 className="w-3.5 h-3.5" /> Remove
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Sub-Tab 3: Faculty */}
      {subTab === 'faculty' && (
        <div className="space-y-3">
          <div className="flex justify-between items-center">
            <span className="text-xs font-medium text-slate-600 dark:text-slate-400">
              Instructors receive weekly hour quotas (`max_hours_per_week`) and daily class caps.
            </span>
            <button
              type="button"
              onClick={() =>
                updatePayload((d) => ({
                  ...d,
                  faculty: [
                    ...(d.faculty || []),
                    {
                      employee_id: `${institution.short_name}-F${(d.faculty || []).length + 1}`,
                      name: `Prof. Instructor ${(d.faculty || []).length + 1}`,
                      max_hours_per_week: 18,
                      max_daily_classes: 4,
                    },
                  ],
                }))
              }
              className={UI_SECONDARY_BTN}
            >
              <Plus className="w-3.5 h-3.5" /> Add Faculty
            </button>
          </div>
          <div className="space-y-2">
            {faculty.map((f, idx) => (
              <div key={idx} className={`${UI_SURFACE} p-3 grid sm:grid-cols-5 gap-2 items-end text-xs`}>
                <label className="space-y-1">
                  <span className="text-slate-500">Employee ID</span>
                  <input
                    value={f.employee_id}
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
                  <span className="text-slate-500">Full Name</span>
                  <input
                    value={f.name}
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
                  <span className="text-slate-500">Max Hrs/Wk</span>
                  <input
                    type="number"
                    min={1}
                    value={f.max_hours_per_week ?? 18}
                    onChange={(e) =>
                      updatePayload((d) => {
                        const copy = [...(d.faculty || [])];
                        copy[idx] = { ...copy[idx], max_hours_per_week: Number(e.target.value) || 18 };
                        return { ...d, faculty: copy };
                      })
                    }
                    className={UI_INPUT}
                  />
                </label>
                <button
                  type="button"
                  onClick={() => updatePayload((d) => ({ ...d, faculty: (d.faculty || []).filter((_, i) => i !== idx) }))}
                  className={`${UI_SECONDARY_BTN} text-rose-600 dark:text-rose-400`}
                >
                  <Trash2 className="w-3.5 h-3.5" /> Remove
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Sub-Tab 4: Subjects & Baskets */}
      {subTab === 'subjects' && (
        <div className="space-y-4">
          <div className="flex justify-between items-center">
            <span className="text-xs font-medium text-slate-600 dark:text-slate-400">
              Subjects and elective baskets synchronize synchronous CBCS slot blocks.
            </span>
            <button
              type="button"
              onClick={() =>
                updatePayload((d) => ({
                  ...d,
                  subjects: [
                    ...(d.subjects || []),
                    {
                      code: `CS${300 + (d.subjects || []).length}`,
                      full_name: 'New Curriculum Course',
                      lecture_hours: 3,
                      slot_type: 'L',
                      delivery_modality: 'THEORY',
                      requires_consecutive: 1,
                    },
                  ],
                }))
              }
              className={UI_SECONDARY_BTN}
            >
              <Plus className="w-3.5 h-3.5" /> Add Course
            </button>
          </div>
          <div className="space-y-2">
            {subjects.map((sub, idx) => (
              <div key={idx} className={`${UI_SURFACE} p-3 grid sm:grid-cols-6 gap-2 items-end text-xs`}>
                <label className="space-y-1">
                  <span className="text-slate-500">Code</span>
                  <input
                    value={sub.code}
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
                  <span className="text-slate-500">Title</span>
                  <input
                    value={sub.full_name}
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
                  <span className="text-slate-500">L / P Hrs</span>
                  <div className="flex gap-1">
                    <input
                      type="number"
                      min={0}
                      value={sub.lecture_hours ?? 0}
                      onChange={(e) =>
                        updatePayload((d) => {
                          const copy = [...(d.subjects || [])];
                          copy[idx] = { ...copy[idx], lecture_hours: Number(e.target.value) || 0 };
                          return { ...d, subjects: copy };
                        })
                      }
                      className={UI_INPUT}
                      aria-label={`${sub.code} lecture hours`}
                    />
                    <input
                      type="number"
                      min={0}
                      value={sub.lab_hours ?? 0}
                      onChange={(e) =>
                        updatePayload((d) => {
                          const copy = [...(d.subjects || [])];
                          const lh = Number(e.target.value) || 0;
                          copy[idx] = { ...copy[idx], lab_hours: lh, is_lab: lh > 0, slot_type: lh > 0 ? 'P' : 'L' };
                          return { ...d, subjects: copy };
                        })
                      }
                      className={UI_INPUT}
                      aria-label={`${sub.code} lab hours`}
                    />
                  </div>
                </label>
                <label className="space-y-1">
                  <span className="text-slate-500">Req. Tags</span>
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
                <button
                  type="button"
                  onClick={() => updatePayload((d) => ({ ...d, subjects: (d.subjects || []).filter((_, i) => i !== idx) }))}
                  className={`${UI_SECONDARY_BTN} text-rose-600 dark:text-rose-400`}
                >
                  <Trash2 className="w-3.5 h-3.5" /> Remove
                </button>
              </div>
            ))}
          </div>

          {baskets.length > 0 && (
            <div className="pt-2 space-y-2">
              <div className="text-xs font-semibold text-slate-700 dark:text-slate-300">Elective Baskets ({baskets.length})</div>
              {baskets.map((bk, bidx) => (
                <div key={bidx} className={`${UI_SURFACE} p-3 grid sm:grid-cols-4 gap-2 text-xs`}>
                  <div className="font-semibold text-slate-900 dark:text-slate-100">{bk.code} — {bk.name}</div>
                  <div className="text-slate-600 dark:text-slate-400 tabular-nums">Year {bk.year_level} • {bk.slots_per_week} slots/wk</div>
                  <div className="sm:col-span-2 text-slate-700 dark:text-slate-300">Courses: {bk.subject_codes.join(', ')}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Sub-Tab 5: Sections & Assignments */}
      {subTab === 'assignments' && (
        <div className="space-y-4">
          <div className="grid sm:grid-cols-2 gap-3">
            {sections.map((sec, sidx) => (
              <div key={sidx} className={`${UI_SURFACE} p-3 text-xs space-y-2`}>
                <div className="flex items-center justify-between font-semibold text-slate-900 dark:text-slate-100">
                  <span>{sec.name} (Yr {sec.year_level})</span>
                  <span className="tabular-nums text-slate-500">{sec.strength} students • {sec.shift_code || 'REGULAR'}</span>
                </div>
                <label className="block max-w-xs space-y-1">
                  <span className="text-slate-500">Assigned calendar shift</span>
                  <input
                    value={sec.shift_code || 'REGULAR'}
                    placeholder="REGULAR"
                    aria-label={`Calendar shift for ${sec.name}`}
                    onChange={(event) =>
                      updatePayload((d) => {
                        const copy = [...(d.sections || [])];
                        copy[sidx] = { ...copy[sidx], shift_code: event.target.value.toUpperCase() };
                        return { ...d, sections: copy };
                      })
                    }
                    className={UI_INPUT}
                  />
                  <span className="block text-[10px] text-slate-500">Use a shift code configured for this academic period.</span>
                </label>
                <div className="text-[11px] text-slate-600 dark:text-slate-400">
                  Sub-batches: {(sec.batches || []).map((b) => `${b.batch_name}(${b.student_count})`).join(', ') || 'None'}
                </div>
              </div>
            ))}
          </div>

          <div className="flex justify-between items-center">
            <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
              Section-Course-Faculty Assignments ({assignments.length})
            </span>
            <button
              type="button"
              onClick={() =>
                updatePayload((d) => ({
                  ...d,
                  assignments: [
                    ...(d.assignments || []),
                    {
                      section_name: sections[0]?.name || `${institution.short_name}-CSE-A`,
                      subject_code: subjects[0]?.code || 'CS201',
                      lecture_slots: 3,
                      lecture_faculty_emp_id: faculty[0]?.employee_id || null,
                    },
                  ],
                }))
              }
              className={UI_SECONDARY_BTN}
            >
              <Plus className="w-3.5 h-3.5" /> Add Assignment
            </button>
          </div>
          <div className="space-y-2">
            {assignments.map((asgn, aidx) => (
              <div key={aidx} className={`${UI_SURFACE} p-3 grid sm:grid-cols-6 gap-2 items-end text-xs`}>
                <label className="space-y-1">
                  <span className="text-slate-500">Section</span>
                  <select
                    value={asgn.section_name}
                    onChange={(e) =>
                      updatePayload((d) => {
                        const copy = [...(d.assignments || [])];
                        copy[aidx] = { ...copy[aidx], section_name: e.target.value };
                        return { ...d, assignments: copy };
                      })
                    }
                    className={UI_INPUT}
                  >
                    {sections.map((s) => (
                      <option key={s.name} value={s.name}>{s.name}</option>
                    ))}
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-slate-500">Subject</span>
                  <select
                    value={asgn.subject_code}
                    onChange={(e) =>
                      updatePayload((d) => {
                        const copy = [...(d.assignments || [])];
                        copy[aidx] = { ...copy[aidx], subject_code: e.target.value };
                        return { ...d, assignments: copy };
                      })
                    }
                    className={UI_INPUT}
                  >
                    {subjects.map((s) => (
                      <option key={s.code} value={s.code}>{s.code}</option>
                    ))}
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-slate-500">L / P Slots</span>
                  <div className="flex gap-1">
                    <input
                      type="number"
                      min={0}
                      value={asgn.lecture_slots ?? 0}
                      onChange={(e) =>
                        updatePayload((d) => {
                          const copy = [...(d.assignments || [])];
                          copy[aidx] = { ...copy[aidx], lecture_slots: Number(e.target.value) || 0 };
                          return { ...d, assignments: copy };
                        })
                      }
                      className={UI_INPUT}
                    />
                    <input
                      type="number"
                      min={0}
                      value={asgn.lab_slots ?? 0}
                      onChange={(e) =>
                        updatePayload((d) => {
                          const copy = [...(d.assignments || [])];
                          copy[aidx] = { ...copy[aidx], lab_slots: Number(e.target.value) || 0 };
                          return { ...d, assignments: copy };
                        })
                      }
                      className={UI_INPUT}
                    />
                  </div>
                </label>
                <label className="space-y-1 sm:col-span-2">
                  <span className="text-slate-500">Lead Faculty ID</span>
                  <select
                    value={(asgn.lab_slots ?? 0) > 0 ? (asgn.lab_faculty_emp_id || '') : (asgn.lecture_faculty_emp_id || '')}
                    onChange={(e) =>
                      updatePayload((d) => {
                        const copy = [...(d.assignments || [])];
                        const val = e.target.value || null;
                        if ((copy[aidx].lab_slots ?? 0) > 0) {
                          copy[aidx] = { ...copy[aidx], lab_faculty_emp_id: val };
                        } else {
                          copy[aidx] = { ...copy[aidx], lecture_faculty_emp_id: val };
                        }
                        return { ...d, assignments: copy };
                      })
                    }
                    className={UI_INPUT}
                  >
                    <option value="">-- Unassigned --</option>
                    {faculty.map((f) => (
                      <option key={f.employee_id} value={f.employee_id}>{f.employee_id} • {f.name}</option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  onClick={() => updatePayload((d) => ({ ...d, assignments: (d.assignments || []).filter((_, i) => i !== aidx) }))}
                  className={`${UI_SECONDARY_BTN} text-rose-600 dark:text-rose-400`}
                >
                  <Trash2 className="w-3.5 h-3.5" /> Remove
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Sub-Tab 6: Raw JSON Payload */}
      {subTab === 'json' && (
        <div>
          <label htmlFor="bootstrap-json" className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
            Bootstrap Payload JSON (Rooms, Equipment Tags, Faculty, Subjects, Sections, Lab Batches, CBCS Elective Baskets, Demands)
          </label>
          <textarea
            id="bootstrap-json"
            value={bootstrapJson}
            onChange={(e) => onChangeBootstrapJson(e.target.value)}
            rows={14}
            className={`${UI_INPUT} font-mono text-xs`}
          />
        </div>
      )}

      {bootstrapReadbackWarning && (
        <div role="alert" className="rounded-lg border border-amber-300 dark:border-amber-700/60 bg-amber-50 dark:bg-amber-950/30 p-3 text-xs text-amber-900 dark:text-amber-100">
          {bootstrapReadbackWarning}
        </div>
      )}

      {bootstrapPreview && (
        <section aria-labelledby="bootstrap-preview-title" className="rounded-lg border border-indigo-300 dark:border-indigo-800 bg-indigo-50 dark:bg-indigo-950/30 p-4 space-y-3">
          <div>
            <h3 id="bootstrap-preview-title" className="font-semibold text-sm text-indigo-950 dark:text-indigo-100">Review server bootstrap preview</h3>
            <p className="mt-1 text-xs text-indigo-900 dark:text-indigo-200">
              Institution #{bootstrapPreview.institution_id} · Year {bootstrapPreview.academic_year}, Semester {bootstrapPreview.semester} · source revision {bootstrapPreview.source_revision}. No data has been saved. This confirmation expires in {Math.ceil(bootstrapPreview.expires_in_seconds / 60)} minutes.
            </p>
          </div>
          <dl className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs">
            {(['create', 'update', 'unchanged', 'retained', 'rejected'] as const).map((action) => (
              <div key={action} className="rounded border border-indigo-200 dark:border-indigo-900 bg-white/70 dark:bg-black/20 p-2">
                <dt className="capitalize text-slate-600 dark:text-slate-300">{action}</dt>
                <dd className="font-semibold tabular-nums">{bootstrapPreview.summary[action] ?? 0}</dd>
              </div>
            ))}
          </dl>
          <details open className="max-h-72 overflow-auto rounded border border-indigo-200 dark:border-indigo-900 bg-white dark:bg-slate-950 p-3 text-xs">
            <summary className="cursor-pointer font-medium">Review all {bootstrapPreview.operations.length} entity operations</summary>
            <ul className="mt-2 space-y-2">
              {bootstrapPreview.operations.map((operation, index) => (
                <li key={`${operation.entity}:${operation.key}:${index}`} className="border-t border-slate-200 dark:border-slate-800 pt-2">
                  <p><span className="font-semibold">{operation.entity}</span> · {operation.key} · <span className="uppercase">{operation.action}</span>{operation.row_id ? ` · row ${operation.row_id}` : ''}</p>
                  {operation.message && <p className="mt-1 text-rose-700 dark:text-rose-300">{operation.code ? `${operation.code}: ` : ''}{operation.message}</p>}
                  {Object.keys(operation.fields ?? {}).length > 0 && (
                    <ul className="mt-1 ml-4 list-disc">
                      {Object.entries(operation.fields ?? {}).map(([field, change]) => (
                        <li key={field}><code>{field}</code>: {JSON.stringify(change.before)} → {JSON.stringify(change.after)}</li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          </details>
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" disabled={bootstrapping} onClick={onDiscardBootstrapPreview} className={UI_SECONDARY_BTN}>Discard preview</button>
            <button
              type="button"
              disabled={bootstrapping || (bootstrapPreview.summary.rejected ?? 0) > 0}
              onClick={onConfirmBootstrap}
              className={UI_PRIMARY_BTN}
            >
              {bootstrapping && bootstrapAction === 'confirm' && <Loader2 className="w-4 h-4 animate-spin" />}
              Confirm reviewed changes and save
            </button>
          </div>
        </section>
      )}

      {bootstrapResult && (
        <div className="rounded-lg border border-emerald-200 dark:border-emerald-800/60 bg-emerald-50 dark:bg-emerald-950/30 p-3 text-xs text-emerald-800 dark:text-emerald-200 tabular-nums">
          <p>Saved: {bootstrapResult.counts.rooms ?? 0} rooms • {bootstrapResult.counts.faculty ?? 0} faculty • {bootstrapResult.counts.subjects ?? 0} subjects •{' '}
            {bootstrapResult.counts.sections ?? 0} sections • {bootstrapResult.counts.elective_baskets_created ?? 0} CBCS baskets.</p>
          {bootstrapResult.readback?.verified && <p className="mt-1">Server read-back verified {bootstrapResult.readback.persisted.length} records, including:</p>}
          {bootstrapResult.readback?.verified && (
            <ul className="mt-1 grid sm:grid-cols-2 gap-x-4 list-disc ml-4">
              {bootstrapResult.readback.persisted.map((record) => (
                <li key={`${record.entity}:${record.key}:${record.row_id}`}>
                  {record.entity} · {record.key} · row {record.row_id}
                  {record.values && ` · ${Object.entries(record.values).map(([key, value]) => `${key}=${JSON.stringify(value)}`).join(', ')}`}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {!payloadReady && !parseError && (
        <p role="status" aria-live="polite" className="text-xs text-amber-800 dark:text-amber-200">
          {invalidTextFields.length > 0 && <>Complete each required field within its length limit: {invalidTextFields.join(', ')}. </>}
          {(!academicYearValid || !semesterValid) && <>Enter a whole academic year from 2020–2100 and semester 1–4 before previewing.</>}
        </p>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
        <span className="text-xs text-slate-500 dark:text-slate-400">
          Need 100+ rooms or legacy Excel uploads? Switch session and open Import Excel or Data Management.
        </span>
        <button type="button" onClick={onRunBootstrap} disabled={bootstrapping || !payloadReady} className={UI_PRIMARY_BTN}>
          {bootstrapping && bootstrapAction === 'preview' ? <Loader2 className="w-4 h-4 animate-spin" /> : <FileSpreadsheet className="w-4 h-4" />}
          {bootstrapping && bootstrapAction === 'preview' ? 'Preparing preview…' : 'Preview bootstrap changes'}
        </button>
      </div>
      </fieldset>
    </section>
  );
}
