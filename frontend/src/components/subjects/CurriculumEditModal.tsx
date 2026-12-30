"use client";

import { confirmMasterDeletion } from '@/lib/master-delete-review';
import { MasterRecordHistory } from "@/components/ui/MasterRecordHistory";
import { SubjectDeliveryProfileSection } from "./SubjectDeliveryProfileSection";
import { useDirtyForm, confirmDiscardMasterChanges } from "@/hooks/useDirtyForm";
import { formatApiError } from "@/lib/api-errors";
import React, { useState, useEffect, useLayoutEffect, useRef, useCallback } from "react";
import {
  BookOpen,
  Sparkles,
  X,
  Hash,
  Check,
  SlidersHorizontal,
  Cpu,
  Trash2,
  Loader2
} from "lucide-react";
import { Subject } from "@/lib/types";
import { useFocusTrap } from "@/hooks/useFocusTrap";

interface CurriculumEditModalProps {
  isOpen: boolean;
  editingSubject: Partial<Subject> | null;
  onClose: () => void;
  onSave: (payload: Partial<Subject>) => Promise<void> | void;
  onDelete?: (id: number) => Promise<void> | void;
}

function getMutationError(error: unknown): string {
  return formatApiError(error);
}

const STANDARD_SLOT_TYPES = ["L", "P", "T", "T&P"] as const;
const SUPPORTED_SPECIAL_SLOT_TYPES = new Set(["LIBRARY", "IIC", "SL_EL", "OE", "CRT", "IDP", "M_H"]);

export const CurriculumEditModal: React.FC<CurriculumEditModalProps> = ({
  isOpen,
  editingSubject,
  onClose,
  onSave,
  onDelete,
}) => {
  const [formData, setFormData, resetForm] = useDirtyForm({
    code: "",
    full_name: "",
    lecture_hours: 3,
    tutorial_hours: 0,
    lab_hours: 0,
    slot_type: "L",
    requires_consecutive: "" as string,
    gpu_required: false
  }, isOpen);
  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const mutationErrorRef = useRef<HTMLParagraphElement>(null);
  const [categoryNeedsReview, setCategoryNeedsReview] = useState(false);
  const [categoryConfirmed, setCategoryConfirmed] = useState(false);

  useLayoutEffect(() => {
    if (mutationError) mutationErrorRef.current?.focus();
  }, [mutationError]);

  useEffect(() => {
    setMutationError(null);
    setIsSaving(false);
    setIsDeleting(false);
    if (editingSubject) {
      const category = editingSubject.slot_type || (editingSubject.is_lab ? "P" : "L");
      const categoryRequiresLab = category === "P" || category === "T&P";
      const isStandardCategory = STANDARD_SLOT_TYPES.includes(category as (typeof STANDARD_SLOT_TYPES)[number]);
      setCategoryNeedsReview(
        isStandardCategory && (
          Boolean(editingSubject.is_lab) !== categoryRequiresLab ||
          Boolean(editingSubject.lab_hours) !== categoryRequiresLab
        )
      );
      setCategoryConfirmed(false);
      resetForm({
        code: editingSubject.code || "",
        full_name: editingSubject.full_name || (editingSubject as Partial<Subject> & { name?: string }).name || "",
        lecture_hours: editingSubject.lecture_hours ?? 3,
        tutorial_hours: editingSubject.tutorial_hours ?? 0,
        lab_hours: editingSubject.lab_hours ?? 0,
        slot_type: category,
        requires_consecutive: editingSubject.requires_consecutive != null ? String(editingSubject.requires_consecutive) : "",
        gpu_required: editingSubject.gpu_required ?? false
      });
    } else {
      setCategoryNeedsReview(false);
      setCategoryConfirmed(false);
      resetForm({
        code: "",
        full_name: "",
        lecture_hours: 3,
        tutorial_hours: 0,
        lab_hours: 0,
        slot_type: "L",
        requires_consecutive: "",
        gpu_required: false
      });
    }
  }, [editingSubject, isOpen, resetForm]);


  const handleSelectSlotType = (type: "L" | "P" | "T" | "T&P") => {
    setFormData((prev) => {
      let lec = prev.lecture_hours;
      let tut = prev.tutorial_hours;
      let lab = prev.lab_hours;
      let gpu = prev.gpu_required;
      let consecutive = prev.requires_consecutive;

      if (type === "L") {
        lec = lec || 3;
        lab = 0;
        tut = 0;
      } else if (type === "P") {
        lab = lab || 3;
        consecutive = consecutive || "2";
      } else if (type === "T") {
        tut = tut || 1;
        lab = 0;
      } else if (type === "T&P") {
        tut = tut || 1;
        lab = lab || 2;
        consecutive = consecutive || "2";
      }

      return {
        ...prev,
        slot_type: type,
        lecture_hours: lec,
        tutorial_hours: tut,
        lab_hours: lab,
        gpu_required: gpu,
        requires_consecutive: consecutive
      };
    });
    setCategoryConfirmed(true);
    setMutationError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSaving || isDeleting) return;
    if (categoryNeedsReview && !categoryConfirmed) {
      setMutationError("The saved slot category conflicts with the lab requirement. Choose a category to review and resolve this before saving.");
      return;
    }
    setIsSaving(true);
    setMutationError(null);
    const originalCategory = editingSubject?.slot_type || (editingSubject?.is_lab ? "P" : "L");
    const categoryIsUnchanged = Boolean(editingSubject) && formData.slot_type === originalCategory;
    const isLab = categoryIsUnchanged
      ? Boolean(editingSubject?.is_lab)
      : formData.slot_type === "P" || formData.slot_type === "T&P";
    try {
      await onSave({
        code: formData.code,
        full_name: formData.full_name,
        lecture_hours: Number(formData.lecture_hours),
        tutorial_hours: Number(formData.tutorial_hours),
        lab_hours: Number(formData.lab_hours),
        slot_type: formData.slot_type,
        is_lab: isLab,
        requires_consecutive: formData.requires_consecutive.trim() ? Number(formData.requires_consecutive) : null,
        gpu_required: formData.gpu_required
      });
    } catch (error: unknown) {
      setMutationError(getMutationError(error));
    } finally {
      setIsSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!editingSubject || !editingSubject.id || !onDelete || isSaving || isDeleting) return;
    setIsDeleting(true);
    setMutationError(null);
    try {
      if (!await confirmMasterDeletion('subjects', editingSubject.id, `course ${editingSubject.code}`)) return;
      await onDelete(editingSubject.id);
    } catch (error: unknown) {
      setMutationError(getMutationError(error));
    } finally {
      setIsDeleting(false);
    }
  };

  const handleClose = useCallback(() => {
    if (!isSaving && !isDeleting && confirmDiscardMasterChanges()) onClose();
  }, [isSaving, isDeleting, onClose]);
  const dialogRef = useFocusTrap<HTMLDivElement>(isOpen, handleClose);

  if (!isOpen) return null;

  return (
    <div 
      onClick={handleClose}
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200 motion-reduce:animate-none"
    >
      <div 
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="curriculum-edit-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-2xl bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-2xl shadow-2xl p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 motion-reduce:animate-none my-auto max-h-[92vh] overflow-y-auto overscroll-contain focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
      >
        {/* MODAL HEADER WITH LIVE PREVIEW */}
        <div className="flex items-start justify-between pb-5 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-4">
            {/* Dynamic Subject Icon */}
            <div className={`w-12 h-12 rounded-xl shrink-0 flex items-center justify-center font-semibold shadow-sm border transition-colors motion-reduce:transition-none ${
              formData.gpu_required
                ? "bg-purple-700 text-white border-purple-500/40"
                : formData.slot_type === "P"
                ? "bg-indigo-700 text-white border-indigo-500/40"
                : formData.slot_type === "T"
                ? "bg-amber-700 text-white border-amber-500/40"
                : "bg-[#533afd] text-white border-indigo-500/40"
            }`}>
              <BookOpen className="w-5 h-5" aria-hidden="true" />
            </div>

            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h3 id="curriculum-edit-title" className="font-semibold text-slate-900 dark:text-white text-lg tracking-tight">
                  {editingSubject ? "Edit Course Curriculum" : "Add Master Course"}
                </h3>
                {formData.code && (
                  <span className="px-2.5 py-0.5 rounded-full bg-purple-50 dark:bg-purple-950/80 text-purple-700 dark:text-purple-300 font-semibold text-xs border border-purple-200 dark:border-purple-800">
                    {formData.code}
                  </span>
                )}
                <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/80 text-blue-700 dark:text-blue-300 font-semibold text-xs border border-blue-200 dark:border-blue-800">
                  Total {Number(formData.lecture_hours || 0) + Number(formData.tutorial_hours || 0) + Number(formData.lab_hours || 0)}h / Wk
                </span>
                {formData.gpu_required && (
                  <span className="px-2 py-0.5 rounded-full bg-purple-100 dark:bg-purple-950/80 text-purple-700 dark:text-purple-300 font-semibold text-xs border border-purple-200 dark:border-purple-800 flex items-center gap-1">
                    <Sparkles className="w-3 h-3 text-purple-600" /> GPU Lab Required
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 font-medium">
                {editingSubject 
                  ? "Update course code, title, and L-T-P lecture credit hours" 
                  : "Register a new core/elective course to the curriculum space"}
              </p>
            </div>
          </div>

          <button 
            type="button"
            onClick={handleClose}
            disabled={isSaving || isDeleting}
            aria-label="Close modal"
            className="w-8 h-8 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 flex items-center justify-center transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* MODAL BODY FORM */}
        <form onSubmit={handleSubmit} className="space-y-5">

          {/* SECTION 1: COURSE IDENTIFICATION */}
          <div className="space-y-3">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              <Hash className="w-4 h-4 text-purple-600 dark:text-purple-400" />
              <span>Course Identification</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
              {/* Course Code */}
              <div className="space-y-1.5 sm:col-span-1">
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Course Code <span className="text-red-600">*</span>
                </label>
                <div className="relative">
                  <Hash className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
                  <input
                    type="text"
                    required
                    maxLength={30}
                    placeholder="e.g. DS, AI, WT"
                    value={formData.code}
                    onChange={(e) => setFormData({ ...formData, code: e.target.value.toUpperCase() })}
                    className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] transition-colors motion-reduce:transition-none uppercase tracking-wider"
                  />
                </div>
              </div>

              {/* Full Course Title */}
              <div className="space-y-1.5 sm:col-span-2">
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Full Course Title <span className="text-red-600">*</span>
                </label>
                <div className="relative">
                  <BookOpen className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
                  <input
                    type="text"
                    required
                    placeholder="e.g. Data Structures & Algorithms"
                    value={formData.full_name}
                    onChange={(e) => setFormData({ ...formData, full_name: e.target.value })}
                    className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold text-slate-900 dark:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] transition-colors motion-reduce:transition-none"
                  />
                </div>
              </div>
            </div>
          </div>

          {/* SECTION 2: INTERACTIVE SLOT TYPE SELECTION CARDS */}
          <div className="space-y-2.5 pt-1">
            <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
              Pedagogy Slot Category & Delivery Type
            </label>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5" aria-label="Pedagogy slot category">
              {[
                {
                  type: "L",
                  title: "Theory Lecture (L)",
                  desc: "Core Theory Sessions • Standard Classroom",
                  badge: "Lecture"
                },
                {
                  type: "P",
                  title: "Practical Lab (P)",
                  desc: "Up to 2 Consecutive Periods • Computer / GPU Lab",
                  badge: "Lab Block"
                },
                {
                  type: "T",
                  title: "Tutorial (T)",
                  desc: "Problem Solving & Discussion • Classroom",
                  badge: "Tutorial"
                },
                {
                  type: "T&P",
                  title: "Combined (T&P)",
                  desc: "Integrated Tutorial & Lab Sessions",
                  badge: "Combined"
                }
              ].map((item) => {
                const isSelected = formData.slot_type === item.type;
                return (
                  <button
                    type="button"
                    key={item.type}
                    aria-pressed={isSelected}
                    onClick={() => handleSelectSlotType(item.type as "L" | "P" | "T" | "T&P")}
                    className={`p-3 rounded-2xl border transition-colors motion-reduce:transition-none cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                      isSelected
                        ? "bg-purple-50/90 dark:bg-purple-950/60 border-purple-600 dark:border-purple-500 ring-2 ring-purple-500/20 shadow-sm"
                        : "bg-slate-50/70 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600"
                    }`}
                  >
                    <div className="flex items-start justify-between">
                      <span className="font-semibold text-xs text-slate-900 dark:text-white">
                        {item.title}
                      </span>
                      <div className={`w-4 h-4 rounded-full flex items-center justify-center shrink-0 ${
                        isSelected ? "bg-purple-600 text-white" : "border border-slate-300 dark:border-slate-600"
                      }`}>
                        {isSelected && <Check className="w-3 h-3 stroke-[3]" />}
                      </div>
                    </div>
                    <span className={`text-xs mt-1.5 font-medium text-left ${isSelected ? "text-slate-700 dark:text-slate-200" : "text-slate-600 dark:text-slate-400"}`}>
                      {item.desc}
                    </span>
                  </button>
                );
              })}
            </div>
            {editingSubject?.slot_type && !STANDARD_SLOT_TYPES.includes(editingSubject.slot_type as (typeof STANDARD_SLOT_TYPES)[number]) && (
              <p role="status" className="rounded-xl border border-sky-200 bg-sky-50 px-3 py-2 text-xs font-medium text-sky-900 dark:border-sky-900 dark:bg-sky-950/40 dark:text-sky-200">
                {SUPPORTED_SPECIAL_SLOT_TYPES.has(editingSubject.slot_type)
                  ? `Saved catalog category “${editingSubject.slot_type}” is preserved unless you explicitly choose a standard category.`
                  : `Unknown legacy category “${editingSubject.slot_type}” will be kept unchanged unless you explicitly choose a standard category.`}
              </p>
            )}
            {categoryNeedsReview && !categoryConfirmed && (
              <p role="alert" className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-900 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200">
                The saved slot category, practical hours, and lab requirement disagree. Choose a category to resolve the conflict before saving. Lecture or tutorial clears practical hours; practical or combined requires lab delivery.
              </p>
            )}
          </div>

          {/* SECTION 3: L-T-P CREDIT DISTRIBUTION INTERACTIVE STEPPERS */}
          <div className="space-y-3 pt-1">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-700 dark:text-slate-300">
                <SlidersHorizontal className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
                <span>L-T-P Teaching Hours Breakdown</span>
              </div>
              <span className="font-semibold text-xs text-purple-600 dark:text-purple-400 bg-purple-50 dark:bg-purple-950/80 px-2.5 py-0.5 rounded-lg border border-purple-200 dark:border-purple-800">
                {formData.lecture_hours}L + {formData.tutorial_hours}T + {formData.lab_hours}P = {Number(formData.lecture_hours) + Number(formData.tutorial_hours) + Number(formData.lab_hours)} Hours/Wk
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 p-4 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-200 dark:border-slate-700">
              {/* Lecture (L) Stepper */}
              <div className="space-y-2">
                <div className="flex justify-between items-center text-xs">
                  <span className="font-bold text-slate-700 dark:text-slate-300">Lecture (L) Hrs</span>
                  <span className="font-semibold text-blue-600 dark:text-blue-400">{formData.lecture_hours} h/wk</span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    aria-label="Decrease lecture hours"
                    onClick={() => setFormData({ ...formData, lecture_hours: Math.max(0, formData.lecture_hours - 1) })}
                    className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                  >
                    -
                  </button>
                  <input
                    type="number"
                    aria-label="Lecture hours per week"
                    min={0}
                    max={10}
                    value={formData.lecture_hours}
                    onChange={(e) => setFormData({ ...formData, lecture_hours: Number(e.target.value) })}
                    className="flex-1 text-center py-1.5 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg text-xs font-bold text-slate-900 dark:text-white"
                  />
                  <button
                    type="button"
                    aria-label="Increase lecture hours"
                    onClick={() => setFormData({ ...formData, lecture_hours: Math.min(10, formData.lecture_hours + 1) })}
                    className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                  >
                    +
                  </button>
                </div>
              </div>

              {/* Tutorial (T) Stepper */}
              <div className="space-y-2">
                <div className="flex justify-between items-center text-xs">
                  <span className="font-bold text-slate-700 dark:text-slate-300">Tutorial (T) Hrs</span>
                  <span className="font-semibold text-amber-700 dark:text-amber-400">{formData.tutorial_hours} h/wk</span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    aria-label="Decrease tutorial hours"
                    onClick={() => setFormData({ ...formData, tutorial_hours: Math.max(0, formData.tutorial_hours - 1) })}
                    className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                  >
                    -
                  </button>
                  <input
                    type="number"
                    aria-label="Tutorial hours per week"
                    min={0}
                    max={5}
                    value={formData.tutorial_hours}
                    onChange={(e) => setFormData({ ...formData, tutorial_hours: Number(e.target.value) })}
                    className="flex-1 text-center py-1.5 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg text-xs font-bold text-slate-900 dark:text-white"
                  />
                  <button
                    type="button"
                    aria-label="Increase tutorial hours"
                    onClick={() => setFormData({ ...formData, tutorial_hours: Math.min(5, formData.tutorial_hours + 1) })}
                    className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                  >
                    +
                  </button>
                </div>
              </div>

              {/* Practical (P) Stepper */}
              <div className="space-y-2">
                <div className="flex justify-between items-center text-xs">
                  <span className="font-bold text-slate-700 dark:text-slate-300">Practical (P) Hrs</span>
                  <span className="font-semibold text-indigo-600 dark:text-indigo-400">{formData.lab_hours} h/wk</span>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    aria-label="Decrease practical hours"
                    onClick={() => setFormData({ ...formData, lab_hours: Math.max(0, formData.lab_hours - 1) })}
                    className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                  >
                    -
                  </button>
                  <input
                    type="number"
                    aria-label="Practical hours per week"
                    min={0}
                    max={10}
                    step={1}
                    value={formData.lab_hours}
                    onChange={(e) => setFormData({ ...formData, lab_hours: Math.min(10, Math.max(0, Number(e.target.value) || 0)) })}
                    className="flex-1 text-center py-1.5 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg text-xs font-bold text-slate-900 dark:text-white"
                  />
                  <button
                    type="button"
                    aria-label="Increase practical hours"
                    onClick={() => setFormData({ ...formData, lab_hours: Math.min(10, formData.lab_hours + 1) })}
                    className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                  >
                    +
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* SECTION 3B: OPTIONAL CONSECUTIVE PERIODS OVERRIDE (1-12) */}
          <div className="p-4 bg-slate-50/80 dark:bg-slate-800/40 rounded-2xl border border-slate-200 dark:border-slate-700/70 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <label htmlFor="subject-requires-consecutive" className="text-xs font-semibold text-slate-900 dark:text-white block">
                Consecutive Periods (Optional)
              </label>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Leave blank to follow the programme&apos;s approved Academic Regulation default (technical ceiling: 12).
              </p>
            </div>
            <input
              id="subject-requires-consecutive"
              type="number"
              min={1}
              max={12}
              step={1}
              placeholder="Policy default"
              value={formData.requires_consecutive}
              onChange={(e) => {
                const v = e.target.value;
                setFormData({ ...formData, requires_consecutive: v === "" ? "" : String(Math.min(12, Math.max(1, Number(v) || 1))) });
              }}
              className="w-full sm:w-32 text-center py-1.5 px-2.5 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg text-xs font-bold text-slate-900 dark:text-white"
            />
          </div>

          {/* SECTION 4: GPU ACCELERATION TOGGLE CARD */}
          <button
            type="button"
            role="switch"
            aria-checked={formData.gpu_required}
            onClick={() => setFormData({ ...formData, gpu_required: !formData.gpu_required })}
            className={`w-full text-left p-4 rounded-2xl border transition-colors cursor-pointer flex items-center justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-purple-500 ${
              formData.gpu_required
                ? "bg-purple-50/90 dark:bg-purple-950/60 border-purple-400 dark:border-purple-600 ring-2 ring-purple-500/20"
                : "bg-slate-50 dark:bg-slate-800/50 border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600"
            }`}
          >
            <div className="flex items-center gap-3">
              <div className={`w-9 h-9 rounded-xl flex items-center justify-center ${
                formData.gpu_required ? "bg-purple-600 text-white" : "bg-slate-200 dark:bg-slate-700 text-slate-500"
              }`}>
                <Cpu className="w-5 h-5" />
              </div>
              <div>
                <h4 className="text-xs font-semibold text-slate-900 dark:text-white">
                  Requires High-Performance GPU Hardware Acceleration
                </h4>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Instructs solver to allocate compatible GPU-enabled laboratory rooms configured for this institution.
                </p>
              </div>
            </div>

            <div className={`w-11 h-6 rounded-full transition-colors relative flex items-center p-0.5 shrink-0 ${
              formData.gpu_required ? "bg-purple-600" : "bg-slate-300 dark:bg-slate-700"
            }`}>
              <div className={`w-5 h-5 rounded-full bg-white shadow-md transform transition-transform motion-reduce:transition-none ${
                formData.gpu_required ? "translate-x-5" : "translate-x-0"
              }`} />
            </div>
          </button>

          {/* MODAL FOOTER ACTIONS BAR */}
          {mutationError && (
            <p ref={mutationErrorRef} role="alert" tabIndex={-1} className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm font-medium text-red-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
              {mutationError}
            </p>
          )}

          <div className="flex flex-wrap items-center justify-between pt-5 border-t border-slate-200 dark:border-slate-800 gap-3">
            {editingSubject && onDelete ? (
              <button
                type="button"
                onClick={handleDelete}
                disabled={isSaving || isDeleting}
                className="px-4 py-2.5 bg-red-50 hover:bg-red-100 dark:bg-red-950/50 dark:hover:bg-red-900/60 text-red-700 dark:text-red-400 rounded-2xl text-xs font-bold flex items-center gap-1.5 cursor-pointer transition-colors motion-reduce:transition-none border border-red-200 dark:border-red-900 shadow-sm hover:shadow-sm"
              >
                <Trash2 className="w-4 h-4" />
                <span>{isDeleting ? "Deleting…" : "Delete Course"}</span>
              </button>
            ) : <div />}

            <div className="flex flex-wrap items-center justify-end gap-2.5">
              <button
                type="button"
                onClick={handleClose}
                disabled={isSaving || isDeleting}
                className="px-5 py-2.5 border border-slate-200 dark:border-slate-700 rounded-2xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
              >
                Cancel
              </button>

              <button
                type="submit"
                disabled={isSaving || isDeleting}
                className="it-button it-button-primary"
              >
                {isSaving ? <Loader2 className="w-4 h-4 animate-spin motion-reduce:animate-none" /> : <Sparkles className="w-4 h-4" />}
                <span>{isSaving ? "Saving…" : editingSubject ? "Update Course Specification" : "Register Master Course"}</span>
              </button>
            </div>
          </div>

        </form>
        {editingSubject?.id && <SubjectDeliveryProfileSection key={`profile-${editingSubject.id}`} subjectId={editingSubject.id} />}
        {editingSubject?.id && <MasterRecordHistory key={editingSubject.id} entityType="subjects" entityId={editingSubject.id} />}
      </div>
    </div>
  );
};
