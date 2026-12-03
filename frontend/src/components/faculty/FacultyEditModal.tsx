'use client';

import { MasterRecordHistory } from "@/components/ui/MasterRecordHistory";
import { confirmDiscardMasterChanges } from "@/hooks/useDirtyForm";
import React from 'react';
import {
  User,
  Hash,
  Mail,
  Phone,
  SlidersHorizontal,
  X,
  Check,
  Trash2,
  Sparkles,
  Loader2,
  AlertTriangle,
  CalendarClock,
} from 'lucide-react';
import { Faculty } from '@/lib/types';
import { useFocusTrap } from '@/hooks/useFocusTrap';
import { FACULTY_AVAILABILITY_STATES, facultyAvailabilityState, setFacultyAvailabilityState, type FacultyAvailabilityState } from './facultyAvailabilityGrid';
import { facultyAvailabilityPolicyForScope, GLOBAL_FACULTY_AVAILABILITY_SCOPE, setFacultyAvailabilityStateForScope, type FacultyAvailabilityValue } from './facultyAvailabilityScope';
import { FacultyCompetencyEditor } from './FacultyCompetencyEditor';

export interface FacultyFormData {
  name: string;
  employee_id: string;
  designation: string;
  cadre: string;
  admin_role: string;
  relief_hours: number;
  phone: string;
  email: string;
  max_hours_per_week: number;
  max_daily_classes: number;
  is_external: boolean;
  subjects_taught_str: string;
  subject_preferences_str: string;
  availability: FacultyAvailabilityValue;
}

interface FacultyAvailabilityScopeOption {
  id: string;
  label: string;
}

interface FacultyEditModalProps {
  show: boolean;
  onClose: () => void;
  editingFaculty: Partial<Faculty> | null;
  formData: FacultyFormData;
  setFormData: React.Dispatch<React.SetStateAction<FacultyFormData>>;
  onSave: (e: React.FormEvent) => Promise<void>;
  onDelete?: () => Promise<void>;
  isSaving?: boolean;
  isDeleting?: boolean;
  mutationError?: string | null;
  availabilityPeriodsByDay?: Record<string, number[]> | null;
  availabilityScopeOptions?: FacultyAvailabilityScopeOption[];
  availabilityScopeId?: string;
  onAvailabilityScopeChange?: (scopeId: string) => void;
  availabilityGridStatus?: 'loading' | 'ready' | 'unavailable';
  availabilityGridError?: string | null;
  onAvailabilityChange?: () => void;
  onFacultyLimitsChange?: () => void;
}

const DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];
const PERIODS = Array.from({ length: 16 }, (_, index) => index + 1);
const CADRE_OPTIONS = [
  ['CADRE_PROF_DIRECTOR', 'Professor / Director'],
  ['CADRE_PROF_DEAN', 'Professor / Dean'],
  ['CADRE_PROF', 'Professor'],
  ['CADRE_ASSOC_PROF', 'Associate Professor'],
  ['CADRE_REGULAR_ASST_PROF', 'Assistant Professor'],
  ['CADRE_SENIOR_ASST_PROF', 'Senior Assistant Professor'],
  ['CADRE_ACADEMIC_LEAD', 'Academic Lead'],
  ['CADRE_TEACHING_ASSOCIATE', 'Teaching Associate'],
  ['CADRE_TEACHING_ASSISTANT', 'Teaching Assistant'],
  ['CADRE_CONTRACT', 'Contract Faculty'],
  ['CADRE_EXTERNAL', 'External / Visiting Faculty'],
] as const;

export function facultyCadreLabel(cadre?: string | null): string {
  if (!cadre) return 'Not recorded';
  const option = CADRE_OPTIONS.find(([value]) => value === cadre);
  return option?.[1] ?? `Other cadre (${cadre})`;
}

export function FacultyEditModal({
  show,
  onClose,
  editingFaculty,
  formData,
  setFormData,
  onSave,
  onDelete,
  isSaving = false,
  isDeleting = false,
  mutationError = null,
  availabilityPeriodsByDay,
  availabilityScopeOptions = [],
  availabilityScopeId = GLOBAL_FACULTY_AVAILABILITY_SCOPE,
  onAvailabilityScopeChange,
  availabilityGridStatus,
  availabilityGridError = null,
  onAvailabilityChange,
  onFacultyLimitsChange,
}: FacultyEditModalProps) {
  const [confirmingDelete, setConfirmingDelete] = React.useState(false);
  const closeWhenIdle = () => {
    if (!isSaving && !isDeleting && confirmDiscardMasterChanges()) onClose();
  };
  const dialogRef = useFocusTrap<HTMLDivElement>(show, closeWhenIdle);


  if (!show) return null;

  const activeSubjects = formData.subjects_taught_str
    ? formData.subjects_taught_str
        .split(',')
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean)
    : [];
  const gridForDisplay = availabilityPeriodsByDay ?? Object.fromEntries(DAYS.map((day) => [day, PERIODS]));
  const activeAvailabilityPolicy = facultyAvailabilityPolicyForScope(formData.availability, availabilityScopeId);
  const displayedPeriods = Array.from(new Set([
    ...Object.values(gridForDisplay).flat(),
    ...Object.entries(activeAvailabilityPolicy).flatMap(([day, rule]) =>
      Array.isArray(rule) ? rule : Object.keys(rule).map(Number).filter((period) => gridForDisplay[day]?.includes(period)),
    ),
  ])).sort((left, right) => left - right);
  const displayedDays = Object.entries(gridForDisplay)
    .sort(([left], [right]) => DAYS.indexOf(left) - DAYS.indexOf(right));

  const handleSelectDesignation = (desig: 'Professor' | 'Associate Professor' | 'Assistant Professor') => {
    const capHours = desig === 'Professor' ? 12 : desig === 'Associate Professor' ? 14 : 16;
    onFacultyLimitsChange?.();
    setFormData((prev) => ({
      ...prev,
      designation: desig,
      max_hours_per_week: capHours,
    }));
  };

  return (
    <div
      onClick={closeWhenIdle}
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200 motion-reduce:animate-none"
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="faculty-edit-title"
        onClick={(e) => e.stopPropagation()}
        tabIndex={-1}
        className="relative w-full max-w-2xl bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-2xl shadow-2xl p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 motion-reduce:animate-none my-auto max-h-[92vh] overflow-y-auto overscroll-contain focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
      >
        {/* Modal Header Bar with Live Avatar Preview */}
        <div className="flex justify-between items-start pb-5 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-4">
            <div className="w-14 h-14 rounded-2xl bg-gradient-to-tr from-blue-600 via-indigo-600 to-purple-600 flex items-center justify-center text-white font-semibold text-lg shadow-xl shadow-blue-500/25 ring-4 ring-blue-50 dark:ring-blue-950/50 shrink-0">
              {formData.name.trim() ? formData.name.slice(0, 2).toUpperCase() : 'VF'}
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap mb-1">
                <span className="text-xs font-semibold uppercase tracking-wider text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/80 px-2.5 py-0.5 rounded-lg border border-blue-200 dark:border-blue-800 font-mono">
                  {formData.employee_id || 'NEW INSTRUCTOR'}
                </span>
                <span className="text-xs font-bold text-slate-600 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 px-2.5 py-0.5 rounded-lg border border-slate-200 dark:border-slate-700">
                  {formData.designation}
                </span>
                {formData.is_external && (
                  <span className="text-xs font-bold text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 rounded-lg border border-amber-200 dark:border-amber-800">
                    Adjunct / Visiting
                  </span>
                )}
              </div>
              <h3 id="faculty-edit-title" className="text-xl sm:text-2xl font-semibold text-slate-900 dark:text-white tracking-tight">
                {editingFaculty ? 'Edit Faculty Dossier' : 'Register New Instructor'}
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {editingFaculty
                  ? `Updating credentials, rank, and teaching quotas for ${formData.name || 'faculty member'}`
                  : 'Add an instructor to the Department of ACSE timetable engine'}
              </p>
            </div>
          </div>

          <button
            onClick={closeWhenIdle}
            disabled={isSaving || isDeleting}
            aria-label="Close modal"
            className="p-2 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 rounded-2xl hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
            title="Close Modal"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={onSave} className="space-y-6">
          {/* SECTION 1: CORE CREDENTIALS & DESIGNATION */}
          <div className="space-y-4">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              <User className="w-4 h-4 text-blue-600 dark:text-blue-400" />
              <span>Instructor Identity &amp; Designation</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div className="space-y-1.5">
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Full Name <span className="text-red-600">*</span>
                </label>
                <div className="relative">
                  <User className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
                  <input
                    type="text"
                    required
                    placeholder="e.g. Dr. K. Venkata Reddy"
                    value={formData.name}
                    onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                    className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] transition-colors motion-reduce:transition-none"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Employee ID / Code
                </label>
                <div className="relative">
                  <Hash className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
                  <input
                    type="text"
                    maxLength={30}
                    placeholder="e.g. VF-ACSE-105"
                    value={formData.employee_id}
                    onChange={(e) => setFormData({ ...formData, employee_id: e.target.value })}
                    className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-mono font-bold text-slate-900 dark:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] transition-colors motion-reduce:transition-none"
                  />
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-3">
              <div className="space-y-1.5 sm:col-span-2">
                <label htmlFor="faculty-cadre" className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Institutional Cadre
                </label>
                <select
                  id="faculty-cadre"
                  value={formData.cadre}
                  onChange={(e) => setFormData({ ...formData, cadre: e.target.value })}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs font-bold text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:border-slate-700 dark:bg-slate-800/90 dark:text-white"
                >
                  {!formData.cadre && <option value="">Not recorded (leave unchanged)</option>}
                  {formData.cadre && !CADRE_OPTIONS.some(([value]) => value === formData.cadre) && (
                    <option value={formData.cadre}>{facultyCadreLabel(formData.cadre)} (leave unchanged)</option>
                  )}
                  {CADRE_OPTIONS.map(([value, label]) => (
                    <option key={value} value={value}>{label}</option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="faculty-relief-hours" className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Admin Relief
                </label>
                <input
                  id="faculty-relief-hours"
                  type="number"
                  min={0}
                  max={20}
                  value={formData.relief_hours}
                  onChange={(e) => { onFacultyLimitsChange?.(); setFormData({ ...formData, relief_hours: Number(e.target.value) }); }}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs font-bold text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:border-slate-700 dark:bg-slate-800/90 dark:text-white"
                />
              </div>
            </div>

            <div className="space-y-1.5">
              <label htmlFor="faculty-admin-role" className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                Administrative Role
              </label>
              <input
                id="faculty-admin-role"
                type="text"
                maxLength={60}
                placeholder="e.g. Dean, HoD, Academic Lead, or leave blank"
                value={formData.admin_role}
                onChange={(e) => setFormData({ ...formData, admin_role: e.target.value })}
                className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs font-semibold text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:border-slate-700 dark:bg-slate-800/90 dark:text-white"
              />
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Relief hours reduce the effective teaching cap used by workload and substitution checks.
              </p>
            </div>

            {/* Interactive Designation Selection Cards */}
            <div className="space-y-2">
              <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                Academic Rank &amp; Benchmark Quota
              </label>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                {[
                  { title: 'Professor' as const, hours: 12, desc: '12h Cap • Research Window Protected' },
                  { title: 'Associate Professor' as const, hours: 14, desc: '14h Cap • Core Lecture/Lab Load' },
                  { title: 'Assistant Professor' as const, hours: 16, desc: '16h Cap • Full Academic Teaching' },
                ].map((item) => {
                  const isSelected = formData.designation === item.title;
                  return (
                    <button
                      key={item.title}
                      type="button"
                      aria-pressed={isSelected}
                      onClick={() => handleSelectDesignation(item.title)}
                      className={`p-3.5 rounded-2xl border text-left transition-colors cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${
                        isSelected
                          ? 'bg-blue-50/90 dark:bg-blue-950/60 border-blue-600 dark:border-blue-500 ring-2 ring-blue-500/20 shadow-sm'
                          : 'bg-slate-50/70 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600'
                      }`}
                    >
                      <div className="flex items-start justify-between w-full">
                        <span className="font-semibold text-xs text-slate-900 dark:text-white">{item.title}</span>
                        <div
                          className={`w-4 h-4 rounded-full flex items-center justify-center ${
                            isSelected ? 'bg-blue-600 text-white' : 'border border-slate-300 dark:border-slate-600'
                          }`}
                        >
                          {isSelected && <Check className="w-3 h-3 stroke-[3]" />}
                        </div>
                      </div>
                      <span className="text-xs text-slate-500 dark:text-slate-400 mt-2 font-medium">
                        {item.desc}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          {/* SECTION 2: OFFICIAL CONTACT DETAILS */}
          <div className="space-y-3 pt-2">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              <Mail className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
              <span>Communication Channels</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div className="space-y-1.5">
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Official University Email
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
                  <input
                    type="email"
                    maxLength={100}
                    placeholder="e.g. faculty@vignan.ac.in"
                    value={formData.email}
                    onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                    className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold text-slate-900 dark:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] transition-colors motion-reduce:transition-none"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Phone Number / Extension
                </label>
                <div className="relative">
                  <Phone className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
                  <input
                    type="tel"
                    maxLength={30}
                    placeholder="e.g. +91 98765 43210"
                    value={formData.phone}
                    onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                    className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold text-slate-900 dark:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] transition-colors motion-reduce:transition-none"
                  />
                </div>
              </div>
            </div>
          </div>

          {/* SECTION 3: WORKLOAD LIMITS & DAILY CLASS SLIDERS */}
          <div className="space-y-4 pt-2">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              <SlidersHorizontal className="w-4 h-4 text-purple-600 dark:text-purple-400" />
              <span>Workload Quotas &amp; Teaching Capacities</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 p-4 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-200 dark:border-slate-700">
              {/* Max Weekly Hours Slider */}
              <div className="space-y-2">
                <div className="flex justify-between items-center text-xs">
                  <span className="font-bold text-slate-700 dark:text-slate-300">Max Weekly Hours</span>
                  <span className="font-semibold text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-950/80 px-2.5 py-0.5 rounded-lg border border-blue-200 dark:border-blue-800">
                    {formData.max_hours_per_week} Hours / Week
                  </span>
                </div>

                <input
                  type="range"
                  min={6}
                  max={30}
                  step={1}
                  value={formData.max_hours_per_week}
                  onChange={(e) => { onFacultyLimitsChange?.(); setFormData({ ...formData, max_hours_per_week: Number(e.target.value) }); }}
                  className="w-full h-2 bg-slate-200 dark:bg-slate-700 rounded-lg appearance-none cursor-pointer accent-blue-600"
                />

                <div className="flex justify-between text-xs text-slate-500 dark:text-slate-400 font-semibold">
                  <span>Min: 6h</span>
                  <span>
                    Norm:{' '}
                    {formData.designation === 'Professor'
                      ? '12h'
                      : formData.designation === 'Associate Professor'
                      ? '14h'
                      : '16h'}
                  </span>
                  <span>Max: 30h</span>
                </div>
              </div>

              {/* Max Daily Classes Stepper */}
              <div className="space-y-2">
                <div className="flex justify-between items-center text-xs">
                  <span className="font-bold text-slate-700 dark:text-slate-300">Max Daily Classes</span>
                  <span className="font-semibold text-purple-600 dark:text-purple-400 bg-purple-50 dark:bg-purple-950/80 px-2.5 py-0.5 rounded-lg border border-purple-200 dark:border-purple-800">
                    Max {formData.max_daily_classes} Periods / Day
                  </span>
                </div>

                <div className="flex items-center gap-1.5 pt-1">
                  {[1, 2, 3, 4, 5, 6, 7, 8].map((num) => (
                    <button
                      key={num}
                      type="button"
                      onClick={() => { onFacultyLimitsChange?.(); setFormData({ ...formData, max_daily_classes: num }); }}
                      className={`flex-1 py-1.5 rounded-lg text-xs font-bold transition-colors motion-reduce:transition-none cursor-pointer ${
                        formData.max_daily_classes === num
                          ? 'bg-purple-600 text-white shadow-sm'
                          : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700'
                      }`}
                    >
                      {num}
                    </button>
                  ))}
                </div>
                <p className="text-xs text-slate-500 dark:text-slate-400">Standard VFSTR policy: 4 to 5 periods per day</p>
              </div>
            </div>
          </div>

          {/* SECTION 4: AVAILABILITY */}
          <div className="space-y-3 pt-2">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              <CalendarClock className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
              <span>Weekly Teaching Availability</span>
            </div>

            <div role="group" aria-label="Weekly teaching availability" className="rounded-2xl border border-slate-200 bg-slate-50 p-2 dark:border-slate-700 dark:bg-slate-800/50 sm:p-3">
              <label className="mb-3 flex flex-col gap-1 text-xs font-medium text-slate-700 dark:text-slate-300 sm:max-w-xl">
                Availability applies to
                <select
                  aria-label="Availability calendar scope"
                  value={availabilityScopeId}
                  onChange={(event) => onAvailabilityScopeChange?.(event.target.value)}
                  className="min-h-10 rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 dark:border-slate-600 dark:bg-slate-900 dark:text-white"
                >
                  <option value={GLOBAL_FACULTY_AVAILABILITY_SCOPE}>All calendars (global default)</option>
                  {availabilityScopeOptions.map((scope) => <option key={scope.id} value={scope.id}>{scope.label}</option>)}
                </select>
              </label>
              {availabilityGridStatus === 'loading' && <p role="status" className="mb-2 text-xs text-slate-600 dark:text-slate-300">Loading the configured weekday and period grid…</p>}
              {availabilityGridError && <p role="alert" className="mb-2 text-xs text-rose-700 dark:text-rose-300">{availabilityGridError}</p>}
              {availabilityPeriodsByDay === null ? <p className="text-xs text-slate-600 dark:text-slate-300">Availability controls are unavailable until the configured teaching calendar loads. Other faculty details can still be saved.</p> : (
              <div className="space-y-2">
                <div className="hidden grid-cols-[44px_repeat(16,minmax(0,1fr))] gap-1 text-center text-[10px] font-bold text-slate-500 dark:text-slate-400 sm:grid">
                  <span className="text-left">Day</span>
                  {displayedPeriods.map((period) => <span key={period}>P{period}</span>)}
                </div>
                {displayedDays.map(([day, configuredPeriods]) => (
                  <div key={day} role="group" aria-label={`${day} availability`} className="grid grid-cols-4 items-center gap-1 sm:grid-cols-[44px_repeat(16,minmax(0,1fr))]">
                    <span className="col-span-4 text-xs font-bold text-slate-700 dark:text-slate-300 sm:col-span-1">{day}</span>
                    {displayedPeriods.map((period) => {
                      const periodIsConfigured = configuredPeriods.includes(period);
                      const state = facultyAvailabilityState(activeAvailabilityPolicy, day, period);
                      const periodHasSavedRule = state !== 'AVAILABLE';
                      if (!periodIsConfigured && !periodHasSavedRule) {
                        return <span key={period} aria-hidden="true" className="hidden sm:block" />;
                      }
                      const stateIndex = FACULTY_AVAILABILITY_STATES.indexOf(state);
                      const nextState = FACULTY_AVAILABILITY_STATES[(stateIndex + 1) % FACULTY_AVAILABILITY_STATES.length];
                      const stateStyle: Record<FacultyAvailabilityState, string> = {
                        AVAILABLE: 'border-slate-200 bg-white text-slate-600 dark:border-slate-700 dark:bg-slate-900',
                        PREFERRED: 'border-emerald-400 bg-emerald-50 text-emerald-800 dark:border-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-200',
                        DISCOURAGED: 'border-amber-400 bg-amber-50 text-amber-800 dark:border-amber-700 dark:bg-amber-950/50 dark:text-amber-200',
                        UNAVAILABLE: 'border-rose-400 bg-rose-50 text-rose-800 dark:border-rose-700 dark:bg-rose-950/50 dark:text-rose-200',
                      };
                      return (
                        <button key={period} type="button"
                          title={`${day} P${period}: ${state.toLowerCase()}. Activate to set ${nextState.toLowerCase()}.`}
                          aria-label={`${day} period ${period}: ${state.toLowerCase()}`} aria-pressed={state !== 'AVAILABLE'}
                          onClick={() => {
                            onAvailabilityChange?.();
                            setFormData((previous) => ({
                              ...previous,
                              availability: setFacultyAvailabilityStateForScope(
                                previous.availability,
                                availabilityScopeId,
                                day,
                                period,
                                nextState,
                                setFacultyAvailabilityState,
                              ),
                            }));
                          }}
                          className={`flex min-h-9 items-center justify-center rounded-lg border text-[9px] font-semibold hover:ring-2 hover:ring-blue-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 motion-reduce:transition-none sm:min-h-8 ${stateStyle[state]}`}>
                          <span className="sm:hidden">P{period}</span>
                          <span className="hidden sm:inline" aria-hidden="true">{state === 'AVAILABLE' ? 'A' : state === 'PREFERRED' ? '+' : state === 'DISCOURAGED' ? '−' : '×'}</span>
                        </button>
                      );
                    })}
                  </div>
                ))}
              </div>
              )}
            </div>

            <div className="rounded-xl border border-blue-200 bg-blue-50 p-3 text-xs text-blue-800 dark:border-blue-900 dark:bg-blue-950/40 dark:text-blue-300">
              <p className="font-bold">Availability state legend</p>
              <div className="mt-2 flex flex-wrap gap-2" aria-label="Availability state legend">
                <span className="rounded-md border border-slate-300 bg-white px-2 py-1 text-slate-700 dark:border-slate-600 dark:bg-slate-900 dark:text-slate-200">A · Available</span>
                <span className="rounded-md border border-emerald-400 bg-emerald-50 px-2 py-1 text-emerald-800 dark:border-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-200">+ · Preferred</span>
                <span className="rounded-md border border-amber-400 bg-amber-50 px-2 py-1 text-amber-800 dark:border-amber-700 dark:bg-amber-950/50 dark:text-amber-200">− · Discouraged</span>
                <span className="rounded-md border border-rose-400 bg-rose-50 px-2 py-1 text-rose-800 dark:border-rose-700 dark:bg-rose-950/50 dark:text-rose-200">× · Unavailable</span>
              </div>
              <p className="mt-0.5 text-xs">
                Activate a period repeatedly to cycle through Available, Preferred, Discouraged, and Unavailable. Preferred and Discouraged are soft solver preferences; Unavailable is a hard restriction. Global entries are the fallback for each year/shift. A year/shift policy starts from the global entries and can then be changed independently. Periods up to 16 are supported. Assigned subjects below come from the selected timetable and stay read-only; the ranked subject preference list above is editable. L/T/P competency mappings are managed separately.
              </p>
              {activeSubjects.length > 0 && (
                <p className="mt-2 font-semibold">Current version: {activeSubjects.join(', ')}</p>
              )}
              <div className="mt-4 space-y-1.5">
                <label htmlFor="faculty-subject-preferences" className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Ranked subject preferences
                </label>
                <input
                  id="faculty-subject-preferences"
                  type="text"
                  value={formData.subject_preferences_str}
                  onChange={(event) => setFormData({ ...formData, subject_preferences_str: event.target.value })}
                  placeholder="e.g. CS301, CS204, MA201"
                  aria-label="Ranked subject preferences"
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs font-mono font-bold text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:border-slate-700 dark:bg-slate-800/90 dark:text-white"
                />
                <p className="text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">
                  Enter up to five subject codes from strongest to weakest, separated by commas. These preferences are saved for reference only and currently do not influence generated assignments or faculty eligibility.
                </p>
              </div>
            </div>
          </div>

          {editingFaculty?.id ? (
            <FacultyCompetencyEditor facultyId={editingFaculty.id} />
          ) : (
            <p className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600 dark:border-slate-700 dark:bg-slate-800/50 dark:text-slate-300">
              Save this faculty profile first to configure subject component competency.
            </p>
          )}

          {mutationError && (
            <div role="alert" className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{mutationError}</span>
            </div>
          )}

          {/* MODAL FOOTER ACTIONS BAR */}
          <div className="flex items-center justify-between pt-5 border-t border-slate-200 dark:border-slate-800 gap-3">
            {editingFaculty && onDelete ? (
              confirmingDelete ? (
                <div className="flex items-center gap-2" role="group" aria-label="Confirm instructor deletion">
                  <button type="button" disabled={isSaving || isDeleting} onClick={() => setConfirmingDelete(false)} className="inline-flex min-h-10 items-center rounded-lg border border-slate-200 px-3 text-sm font-semibold text-slate-700 disabled:opacity-50 dark:border-slate-700 dark:text-slate-200">Keep Instructor</button>
                  <button type="button" disabled={isSaving || isDeleting} onClick={() => void onDelete()} className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-red-300 bg-red-50 px-3 text-sm font-semibold text-red-700 disabled:opacity-50 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300">
                    {isDeleting ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : <Trash2 className="h-4 w-4" />}
                    {isDeleting ? 'Deleting…' : 'Confirm delete'}
                  </button>
                </div>
              ) : (
                <button type="button" disabled={isSaving || isDeleting} onClick={() => setConfirmingDelete(true)} className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-red-200 px-3 text-sm font-semibold text-red-700 disabled:opacity-50 dark:border-red-900 dark:text-red-300">
                  <Trash2 className="h-4 w-4" />Delete Instructor
                </button>
              )
            ) : <div />}

            <div className="flex items-center gap-2.5">
              <button
                type="button"
                disabled={isSaving || isDeleting}
                onClick={closeWhenIdle}
                className="px-5 py-2.5 border border-slate-200 dark:border-slate-700 rounded-2xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors disabled:cursor-not-allowed disabled:opacity-50"
              >
                Cancel
              </button>

              <button
                type="submit"
                disabled={isSaving || isDeleting}
                className="it-button it-button-primary"
              >
                {isSaving ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" /> : <Sparkles className="w-4 h-4" />}
                <span>{isSaving ? 'Saving…' : editingFaculty ? 'Save Faculty Dossier' : 'Register Instructor'}</span>
              </button>
            </div>
          </div>
        </form>
        {editingFaculty?.id && <MasterRecordHistory key={editingFaculty.id} entityType="faculty" entityId={editingFaculty.id} />}
      </div>
    </div>
  );
}
