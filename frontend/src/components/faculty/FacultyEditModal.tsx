'use client';

import React, { useState } from 'react';
import {
  User,
  Hash,
  Mail,
  Phone,
  SlidersHorizontal,
  BookOpen,
  Tag,
  X,
  Plus,
  Check,
  Trash2,
  Sparkles,
} from 'lucide-react';
import { Faculty } from '@/lib/types';
import { useFocusTrap } from '@/hooks/useFocusTrap';

export interface FacultyFormData {
  name: string;
  employee_id: string;
  designation: string;
  phone: string;
  email: string;
  max_hours_per_week: number;
  max_daily_classes: number;
  is_external: boolean;
  subjects_taught_str: string;
}


interface FacultyEditModalProps {
  show: boolean;
  onClose: () => void;
  editingFaculty: Partial<Faculty> | null;
  formData: FacultyFormData;
  setFormData: React.Dispatch<React.SetStateAction<FacultyFormData>>;
  onSave: (e: React.FormEvent) => void;
  onDelete?: () => void;
  popularSubjects?: string[];
}

export function FacultyEditModal({
  show,
  onClose,
  editingFaculty,
  formData,
  setFormData,
  onSave,
  onDelete,
  popularSubjects = [],
}: FacultyEditModalProps) {
  const [newSubjectInput, setNewSubjectInput] = useState('');
  const dialogRef = useFocusTrap<HTMLDivElement>(show, onClose);

  if (!show) return null;

  const activeSubjects = formData.subjects_taught_str
    ? formData.subjects_taught_str
        .split(',')
        .map((s) => s.trim().toUpperCase())
        .filter(Boolean)
    : [];

  const handleSelectDesignation = (desig: 'Professor' | 'Associate Professor' | 'Assistant Professor') => {
    const capHours = desig === 'Professor' ? 12 : desig === 'Associate Professor' ? 14 : 16;
    setFormData((prev) => ({
      ...prev,
      designation: desig,
      max_hours_per_week: capHours,
    }));
  };

  const handleAddSubjectTag = (subj: string) => {
    const trimmed = subj.trim().toUpperCase();
    if (!trimmed) return;
    if (!activeSubjects.includes(trimmed)) {
      const updated = [...activeSubjects, trimmed];
      setFormData((prev) => ({ ...prev, subjects_taught_str: updated.join(', ') }));
    }
    setNewSubjectInput('');
  };

  const handleRemoveSubjectTag = (subjectToRemove: string) => {
    const updated = activeSubjects.filter((s) => s.toUpperCase() !== subjectToRemove.toUpperCase());
    setFormData((prev) => ({ ...prev, subjects_taught_str: updated.join(', ') }));
  };

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200"
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="faculty-edit-title"
        onClick={(e) => e.stopPropagation()}
        tabIndex={-1}
        className="relative w-full max-w-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800/80 rounded-3xl shadow-2xl p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[92vh] overflow-y-auto focus:outline-none"
      >
        {/* Modal Header Bar with Live Avatar Preview */}
        <div className="flex justify-between items-start pb-5 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-4">
            <div className="w-14 h-14 rounded-2xl bg-gradient-to-tr from-blue-600 via-indigo-600 to-purple-600 flex items-center justify-center text-white font-black text-lg shadow-xl shadow-blue-500/25 ring-4 ring-blue-50 dark:ring-blue-950/50 shrink-0">
              {formData.name.trim() ? formData.name.slice(0, 2).toUpperCase() : 'VF'}
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap mb-1">
                <span className="text-[10px] font-black uppercase tracking-wider text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/80 px-2.5 py-0.5 rounded-lg border border-blue-200 dark:border-blue-800 font-mono">
                  {formData.employee_id || 'NEW INSTRUCTOR'}
                </span>
                <span className="text-[10px] font-bold text-slate-600 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 px-2.5 py-0.5 rounded-lg border border-slate-200 dark:border-slate-700">
                  {formData.designation}
                </span>
                {formData.is_external && (
                  <span className="text-[10px] font-bold text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 rounded-lg border border-amber-200 dark:border-amber-800">
                    Adjunct / Visiting
                  </span>
                )}
              </div>
              <h3 id="faculty-edit-title" className="text-xl sm:text-2xl font-black text-slate-900 dark:text-white tracking-tight">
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
            onClick={onClose}
            aria-label="Close modal"
            className="p-2 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 rounded-2xl hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
            title="Close Modal"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={onSave} className="space-y-6">
          {/* SECTION 1: CORE CREDENTIALS & DESIGNATION */}
          <div className="space-y-4">
            <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
              <User className="w-4 h-4 text-blue-600 dark:text-blue-400" />
              <span>Instructor Identity &amp; Designation</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div className="space-y-1.5">
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Full Name <span className="text-red-500">*</span>
                </label>
                <div className="relative">
                  <User className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
                  <input
                    type="text"
                    required
                    placeholder="e.g. Dr. K. Venkata Reddy"
                    value={formData.name}
                    onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                    className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500/30 transition-all"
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
                    placeholder="e.g. VF-ACSE-105"
                    value={formData.employee_id}
                    onChange={(e) => setFormData({ ...formData, employee_id: e.target.value })}
                    className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-mono font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500/30 transition-all"
                  />
                </div>
              </div>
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
                    <div
                      key={item.title}
                      onClick={() => handleSelectDesignation(item.title)}
                      className={`p-3.5 rounded-2xl border transition-all cursor-pointer flex flex-col justify-between ${
                        isSelected
                          ? 'bg-blue-50/90 dark:bg-blue-950/60 border-blue-600 dark:border-blue-500 ring-2 ring-blue-500/20 shadow-sm'
                          : 'bg-slate-50/70 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600'
                      }`}
                    >
                      <div className="flex items-start justify-between">
                        <span className="font-extrabold text-xs text-slate-900 dark:text-white">{item.title}</span>
                        <div
                          className={`w-4 h-4 rounded-full flex items-center justify-center ${
                            isSelected ? 'bg-blue-600 text-white' : 'border border-slate-300 dark:border-slate-600'
                          }`}
                        >
                          {isSelected && <Check className="w-3 h-3 stroke-[3]" />}
                        </div>
                      </div>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400 mt-2 font-medium">
                        {item.desc}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* SECTION 2: OFFICIAL CONTACT DETAILS */}
          <div className="space-y-3 pt-2">
            <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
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
                    placeholder="e.g. faculty@vignan.ac.in"
                    value={formData.email}
                    onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                    className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500/30 transition-all"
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
                    placeholder="e.g. +91 98765 43210"
                    value={formData.phone}
                    onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                    className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500/30 transition-all"
                  />
                </div>
              </div>
            </div>
          </div>

          {/* SECTION 3: WORKLOAD LIMITS & DAILY CLASS SLIDERS */}
          <div className="space-y-4 pt-2">
            <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
              <SlidersHorizontal className="w-4 h-4 text-purple-600 dark:text-purple-400" />
              <span>Workload Quotas &amp; Teaching Capacities</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 p-4 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-200 dark:border-slate-700">
              {/* Max Weekly Hours Slider */}
              <div className="space-y-2">
                <div className="flex justify-between items-center text-xs">
                  <span className="font-bold text-slate-700 dark:text-slate-300">Max Weekly Hours</span>
                  <span className="font-black text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-950/80 px-2.5 py-0.5 rounded-lg border border-blue-200 dark:border-blue-800">
                    {formData.max_hours_per_week} Hours / Week
                  </span>
                </div>

                <input
                  type="range"
                  min={6}
                  max={24}
                  step={1}
                  value={formData.max_hours_per_week}
                  onChange={(e) => setFormData({ ...formData, max_hours_per_week: Number(e.target.value) })}
                  className="w-full h-2 bg-slate-200 dark:bg-slate-700 rounded-lg appearance-none cursor-pointer accent-blue-600"
                />

                <div className="flex justify-between text-[10px] text-slate-500 dark:text-slate-400 font-semibold">
                  <span>Min: 6h</span>
                  <span>
                    Norm:{' '}
                    {formData.designation === 'Professor'
                      ? '12h'
                      : formData.designation === 'Associate Professor'
                      ? '14h'
                      : '16h'}
                  </span>
                  <span>Max: 24h</span>
                </div>
              </div>

              {/* Max Daily Classes Stepper */}
              <div className="space-y-2">
                <div className="flex justify-between items-center text-xs">
                  <span className="font-bold text-slate-700 dark:text-slate-300">Max Daily Classes</span>
                  <span className="font-black text-purple-600 dark:text-purple-400 bg-purple-50 dark:bg-purple-950/80 px-2.5 py-0.5 rounded-lg border border-purple-200 dark:border-purple-800">
                    Max {formData.max_daily_classes} Periods / Day
                  </span>
                </div>

                <div className="flex items-center gap-1.5 pt-1">
                  {[1, 2, 3, 4, 5, 6, 7, 8].map((num) => (
                    <button
                      key={num}
                      type="button"
                      onClick={() => setFormData({ ...formData, max_daily_classes: num })}
                      className={`flex-1 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                        formData.max_daily_classes === num
                          ? 'bg-purple-600 text-white shadow-xs'
                          : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700'
                      }`}
                    >
                      {num}
                    </button>
                  ))}
                </div>
                <p className="text-[10px] text-slate-500 dark:text-slate-400">Standard VFSTR policy: 4 to 5 periods per day</p>
              </div>
            </div>
          </div>

          {/* SECTION 4: ASSIGNED SUBJECT SPECIALIZATIONS */}
          <div className="space-y-3 pt-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                <BookOpen className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                <span>Assigned Subjects &amp; Specializations</span>
              </div>
              <span className="text-[11px] font-bold text-slate-600 dark:text-slate-400">
                {activeSubjects.length} subjects allotted
              </span>
            </div>

            {/* Active Subject Badge Chips */}
            <div className="p-3.5 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-200 dark:border-slate-700 min-h-[52px] flex flex-wrap gap-2 items-center">
              {activeSubjects.length === 0 ? (
                <span className="text-xs text-slate-500 dark:text-slate-400 italic">
                  No subject codes mapped. Pick from suggestions below or type a code.
                </span>
              ) : (
                activeSubjects.map((sub) => (
                  <span
                    key={sub}
                    className="inline-flex items-center gap-1.5 bg-blue-600 text-white px-3 py-1 rounded-xl text-xs font-bold shadow-2xs group transition-all"
                  >
                    <Tag className="w-3 h-3 opacity-75" />
                    <span>{sub}</span>
                    <button
                      type="button"
                      onClick={() => handleRemoveSubjectTag(sub)}
                      className="text-blue-200 hover:text-white hover:bg-blue-700/80 rounded-full p-0.5 cursor-pointer transition-colors"
                      title={`Remove ${sub}`}
                    >
                      <X className="w-3 h-3" />
                    </button>
                  </span>
                ))
              )}
            </div>

            {/* Inline Add Subject Input */}
            <div className="flex gap-2">
              <div className="relative flex-1">
                <Tag className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
                <input
                  type="text"
                  placeholder="Type custom subject code (e.g. DL, CV, WT) and press Add or Enter..."
                  value={newSubjectInput}
                  onChange={(e) => setNewSubjectInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      handleAddSubjectTag(newSubjectInput);
                    }
                  }}
                  className="w-full pl-10 pr-3.5 py-2 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500/30"
                />
              </div>

              <button
                type="button"
                onClick={() => handleAddSubjectTag(newSubjectInput)}
                className="px-4 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-200 text-xs font-bold rounded-xl border border-slate-200 dark:border-slate-700 transition-colors cursor-pointer inline-flex items-center gap-1.5"
              >
                <Plus className="w-3.5 h-3.5" /> Add
              </button>
            </div>

            {/* Quick Department Suggestion Cloud */}
            <div className="space-y-1.5 pt-1">
              <span className="text-[11px] font-bold text-slate-600 dark:text-slate-400 block">Popular ACSE Core &amp; Lab Tracks:</span>
              <div className="flex flex-wrap gap-1.5">
                {popularSubjects.map((code) => {
                  const isAdded = activeSubjects.includes(code);
                  return (
                    <button
                      key={code}
                      type="button"
                      onClick={() => (isAdded ? handleRemoveSubjectTag(code) : handleAddSubjectTag(code))}
                      className={`px-2.5 py-1 rounded-lg text-xs font-bold border transition-all cursor-pointer inline-flex items-center gap-1 ${
                        isAdded
                          ? 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border-emerald-300 dark:border-emerald-800'
                          : 'bg-white dark:bg-slate-800/80 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700'
                      }`}
                    >
                      {isAdded ? (
                        <Check className="w-3 h-3 text-emerald-600" />
                      ) : (
                        <Plus className="w-3 h-3 text-slate-500 dark:text-slate-400" />
                      )}
                      <span>{code}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          {/* MODAL FOOTER ACTIONS BAR */}
          <div className="flex items-center justify-between pt-5 border-t border-slate-200 dark:border-slate-800 gap-3">
            {editingFaculty && onDelete ? (
              <button
                type="button"
                onClick={onDelete}
                className="px-4 py-2.5 bg-red-50 hover:bg-red-100 dark:bg-red-950/50 dark:hover:bg-red-900/60 text-red-600 dark:text-red-400 rounded-2xl text-xs font-bold flex items-center gap-1.5 cursor-pointer transition-all border border-red-200 dark:border-red-900 shadow-2xs hover:shadow-sm"
              >
                <Trash2 className="w-4 h-4" />
                <span>Delete Instructor</span>
              </button>
            ) : (
              <div />
            )}

            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={onClose}
                className="px-5 py-2.5 border border-slate-200 dark:border-slate-700 rounded-2xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
              >
                Cancel
              </button>

              <button
                type="submit"
                className="px-6 py-2.5 bg-gradient-to-r from-blue-600 via-indigo-600 to-purple-600 hover:from-blue-700 hover:via-indigo-700 hover:to-purple-700 text-white rounded-2xl text-xs font-extrabold shadow-lg shadow-blue-500/25 hover:shadow-xl hover:shadow-blue-500/35 cursor-pointer transition-all inline-flex items-center gap-2 hover:-translate-y-0.5 active:translate-y-0"
              >
                <Sparkles className="w-4 h-4" />
                <span>{editingFaculty ? 'Save Faculty Dossier' : 'Register Instructor'}</span>
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
