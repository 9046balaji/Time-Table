"use client";

import React, { useState, useEffect } from "react";
import {
  GraduationCap,
  X,
  Check,
  CheckCircle2,
  Users,
  Sparkles,
  Trash2
} from "lucide-react";
import { Section } from "@/lib/types";
import { useFocusTrap } from "@/hooks/useFocusTrap";

interface SectionEditModalProps {
  isOpen: boolean;
  editingSection: Partial<Section> | null;
  onClose: () => void;
  onSave: (payload: Partial<Section>) => void;
  onDelete?: (id: number) => void;
}

export const SectionEditModal: React.FC<SectionEditModalProps> = ({
  isOpen,
  editingSection,
  onClose,
  onSave,
  onDelete,
}) => {
  const [formData, setFormData] = useState({
    name: "",
    label: "A",
    year_level: 2,
    strength: 66,
    is_active: true
  });

  useEffect(() => {
    if (editingSection) {
      setFormData({
        name: editingSection.name || "",
        label: editingSection.label || editingSection.name?.slice(-1) || "A",
        year_level: Number(editingSection.year_level) || 2,
        strength: editingSection.strength || 66,
        is_active: editingSection.is_active ?? true
      });
    } else {
      setFormData({
        name: "",
        label: "A",
        year_level: 2,
        strength: 66,
        is_active: true
      });
    }
  }, [editingSection, isOpen]);

  if (!isOpen) return null;

  const handleSelectYearLevel = (yr: number) => {
    setFormData((prev) => ({
      ...prev,
      year_level: yr
    }));
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onSave({
      name: formData.name,
      label: formData.label,
      year_level: Number(formData.year_level),
      strength: Number(formData.strength),
      is_active: formData.is_active
    });
  };

  const handleDelete = () => {
    if (!editingSection || !editingSection.id || !onDelete) return;
    const confirmDelete = window.confirm(
      `Are you sure you want to permanently delete section cohort "${editingSection.name}"? This will unlink it from student timetables.`
    );
    if (confirmDelete) {
      onDelete(editingSection.id);
    }
  };

  const dialogRef = useFocusTrap<HTMLDivElement>(isOpen, onClose);

  return (
    <div 
      onClick={onClose}
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200"
    >
      <div 
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="section-edit-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800/80 rounded-3xl shadow-2xl p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[92vh] overflow-y-auto focus:outline-none"
      >
        {/* MODAL HEADER WITH LIVE PREVIEW */}
        <div className="flex items-start justify-between pb-5 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-4">
            {/* Dynamic Cohort Avatar */}
            <div className={`w-14 h-14 rounded-2xl flex flex-col items-center justify-center font-black shadow-md border transition-all ${
              formData.year_level === 4
                ? "bg-gradient-to-br from-purple-600 to-indigo-700 text-white border-purple-400/40 shadow-purple-500/20"
                : formData.year_level === 3
                ? "bg-gradient-to-br from-blue-600 to-indigo-700 text-white border-blue-400/40 shadow-blue-500/20"
                : "bg-gradient-to-br from-amber-600 to-orange-700 text-white border-amber-400/40 shadow-amber-500/20"
            }`}>
              <GraduationCap className="w-5 h-5 mb-0.5 opacity-90" />
              <span className="text-xs font-black tracking-tight leading-none truncate max-w-[50px]">
                {formData.name ? formData.name.split(" ").pop() : "SEC"}
              </span>
            </div>

            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h3 id="section-edit-title" className="font-extrabold text-slate-900 dark:text-white text-lg tracking-tight">
                  {editingSection ? "Edit Section Cohort" : "Register Student Section"}
                </h3>
                {formData.name && (
                  <span className="px-2.5 py-0.5 rounded-full bg-amber-50 dark:bg-amber-950/80 text-amber-700 dark:text-amber-300 font-black text-[11px] border border-amber-200 dark:border-amber-800">
                    {formData.name}
                  </span>
                )}
                <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/80 text-blue-700 dark:text-blue-300 font-extrabold text-[10px] border border-blue-200 dark:border-blue-800">
                  {formData.strength} Students Allotted
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 font-medium">
                {editingSection 
                  ? "Update cohort name, year level, and strength quota" 
                  : "Register a new section cohort to the department master space"}
              </p>
            </div>
          </div>

          <button 
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="w-8 h-8 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 flex items-center justify-center transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* MODAL BODY FORM */}
        <form onSubmit={handleSubmit} className="space-y-5">

          {/* SECTION 1: COHORT IDENTIFICATION */}
          <div className="space-y-3">
            <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
              <GraduationCap className="w-4 h-4 text-amber-600 dark:text-amber-400" />
              <span>Cohort Identification</span>
            </div>

            <div className="space-y-1.5">
              <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                Section Name / Designation <span className="text-red-500">*</span>
              </label>
              <div className="relative">
                <GraduationCap className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
                <input
                  type="text"
                  required
                  placeholder="e.g. II AIML-A, III AIML-B, IV AIML-C"
                  value={formData.name}
                  onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                  className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-amber-500/30 transition-all"
                />
              </div>
            </div>

            {/* Quick Section Name Suggestions */}
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
              <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold">Quick Presets:</span>
              {(() => {
                const yr = formData.year_level === 2 ? "II" : formData.year_level === 3 ? "III" : formData.year_level === 4 ? "IV" : "I";
                const lbl = formData.label || "A";
                return ["AIML", "CSE", "CSBS", "DS", "IOT"].map((branch) => `${yr} ${branch}-${lbl}`);
              })().map((presetName) => (
                <button
                  key={presetName}
                  type="button"
                  onClick={() => setFormData({ ...formData, name: presetName })}
                  className={`text-[10px] font-semibold px-2.5 py-0.5 rounded-lg border transition-all cursor-pointer ${
                    formData.name === presetName
                      ? "bg-amber-50 dark:bg-amber-950/80 text-amber-700 dark:text-amber-300 border-amber-300 dark:border-amber-800"
                      : "bg-slate-50 dark:bg-slate-800 text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 border-slate-200 dark:border-slate-700"
                  }`}
                >
                  {presetName}
                </button>
              ))}
            </div>
          </div>

          {/* SECTION 2: INTERACTIVE ACADEMIC YEAR LEVEL SELECTION CARDS */}
          <div className="space-y-2.5 pt-1">
            <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
              Academic Year Level & Production Schedule Quota
            </label>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              {[
                {
                  year: 2,
                  title: "Year II (Sophomore)",
                  desc: "36 Teaching Slots/Wk (6/day) • 1 Library • 1 IIC Slot",
                  badge: "36 Slots"
                },
                {
                  year: 3,
                  title: "Year III (Junior)",
                  desc: "45 Teaching Slots/Wk (7.5/day) • 0 Library Slots",
                  badge: "45 Slots"
                },
                {
                  year: 4,
                  title: "Year IV (Senior)",
                  desc: "39 Teaching Slots/Wk (6.5/day) • Morning SL/EL Block",
                  badge: "39 Slots"
                }
              ].map((item) => {
                const isSelected = formData.year_level === item.year;
                return (
                  <div
                    key={item.year}
                    onClick={() => handleSelectYearLevel(item.year)}
                    className={`p-3.5 rounded-2xl border transition-all cursor-pointer flex flex-col justify-between ${
                      isSelected
                        ? "bg-amber-50/90 dark:bg-amber-950/60 border-amber-600 dark:border-amber-500 ring-2 ring-amber-500/20 shadow-sm"
                        : "bg-slate-50/70 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600"
                    }`}
                  >
                    <div className="flex items-start justify-between">
                      <span className="font-extrabold text-xs text-slate-900 dark:text-white">
                        {item.title}
                      </span>
                      <div className={`w-4 h-4 rounded-full flex items-center justify-center shrink-0 ${
                        isSelected ? "bg-amber-600 text-white" : "border border-slate-300 dark:border-slate-600"
                      }`}>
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

          {/* SECTION 3: STUDENT STRENGTH RANGE SLIDER & PRESETS */}
          <div className="space-y-3 pt-1">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                <Users className="w-4 h-4 text-orange-600 dark:text-orange-400" />
                <span>Student Strength & Room Allocation Quota</span>
              </div>
              <span className="font-black text-xs text-amber-600 dark:text-amber-400 bg-amber-50 dark:bg-amber-950/80 px-2.5 py-0.5 rounded-lg border border-amber-200 dark:border-amber-800">
                {formData.strength} Enrolled Students
              </span>
            </div>

            <div className="p-4 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-200 dark:border-slate-700 space-y-3">
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => setFormData({ ...formData, strength: Math.max(10, formData.strength - 1) })}
                  className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                >
                  -
                </button>
                <input
                  type="range"
                  min={20}
                  max={120}
                  step={1}
                  value={formData.strength}
                  onChange={(e) => setFormData({ ...formData, strength: Number(e.target.value) })}
                  className="flex-1 h-2 bg-slate-200 dark:bg-slate-700 rounded-lg appearance-none cursor-pointer accent-amber-600"
                />
                <button
                  type="button"
                  onClick={() => setFormData({ ...formData, strength: Math.min(120, formData.strength + 1) })}
                  className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                >
                  +
                </button>
              </div>

              {/* Quick Strength Presets */}
              <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold">Presets:</span>
                  {[
                    { label: "50 Students", val: 50 },
                    { label: "60 Students", val: 60 },
                    { label: "66 (ACSE Standard)", val: 66 },
                    { label: "70 Students", val: 70 },
                    { label: "75 Students", val: 75 }
                  ].map((preset) => (
                    <button
                      key={preset.val}
                      type="button"
                      onClick={() => setFormData({ ...formData, strength: preset.val })}
                      className={`text-xs font-bold px-2.5 py-1 rounded-lg border transition-all cursor-pointer ${
                        formData.strength === preset.val
                          ? "bg-amber-600 text-white border-amber-600 shadow-xs"
                          : "bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700"
                      }`}
                    >
                      {preset.label}
                    </button>
                  ))}
                </div>

                <div className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 flex items-center gap-1">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                  <span>{formData.strength <= 66 ? "Fully compatible with all 35 ACSE venues" : "Requires dual room or large gallery venue"}</span>
                </div>
              </div>
            </div>
          </div>

          {/* MODAL FOOTER ACTIONS BAR */}
          <div className="flex items-center justify-between pt-5 border-t border-slate-200 dark:border-slate-800 gap-3">
            {editingSection && onDelete ? (
              <button
                type="button"
                onClick={handleDelete}
                className="px-4 py-2.5 bg-red-50 hover:bg-red-100 dark:bg-red-950/50 dark:hover:bg-red-900/60 text-red-600 dark:text-red-400 rounded-2xl text-xs font-bold flex items-center gap-1.5 cursor-pointer transition-all border border-red-200 dark:border-red-900 shadow-2xs hover:shadow-sm"
              >
                <Trash2 className="w-4 h-4" />
                <span>Delete Section</span>
              </button>
            ) : <div />}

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
                className="px-6 py-2.5 bg-gradient-to-r from-amber-600 via-orange-600 to-rose-600 hover:from-amber-700 hover:via-orange-700 hover:to-rose-700 text-white rounded-2xl text-xs font-extrabold shadow-lg shadow-amber-500/25 hover:shadow-xl hover:shadow-amber-500/35 cursor-pointer transition-all inline-flex items-center gap-2 hover:-translate-y-0.5 active:translate-y-0"
              >
                <Sparkles className="w-4 h-4" />
                <span>{editingSection ? "Update Section Cohort" : "Register Student Section"}</span>
              </button>
            </div>
          </div>

        </form>
      </div>
    </div>
  );
};
