"use client";

import { confirmMasterDeletion } from '@/lib/master-delete-review';
import { MasterRecordHistory } from "@/components/ui/MasterRecordHistory";
import { SectionSchedulingProfileSection } from "./SectionSchedulingProfileSection";
import { useDirtyForm, confirmDiscardMasterChanges } from "@/hooks/useDirtyForm";
import { formatApiError } from "@/lib/api-errors";
import React, { useCallback, useState, useEffect, useRef } from "react";
import {
  GraduationCap,
  X,
  CheckCircle2,
  Users,
  Sparkles,
  Trash2,
  Loader2
} from "lucide-react";
import { AcademicYearMaster, BranchMaster, Room, Section } from "@/lib/types";
import { timetableApi } from "@/lib/api";
import { useFocusTrap } from "@/hooks/useFocusTrap";
import { parseAcademicYearLevel } from "@/lib/academicYearLevel";

const YEAR_ROMAN = ["", "I", "II", "III", "IV", "V", "VI"];

interface SectionEditModalProps {
  isOpen: boolean;
  editingSection: Partial<Section> | null;
  onClose: () => void;
  onSave: (payload: Partial<Section>) => Promise<void> | void;
  onDelete?: (id: number) => Promise<void> | void;
}

function getMutationError(error: unknown): string {
  return formatApiError(error);
}

export const SectionEditModal: React.FC<SectionEditModalProps> = ({
  isOpen,
  editingSection,
  onClose,
  onSave,
  onDelete,
}) => {
  const [formData, setFormData, resetForm] = useDirtyForm({
    name: "",
    label: "",
    year_level: null as number | null,
    branch_id: null as number | null,
    academic_year_id: null as number | null,
    anchor_room_id: null as number | null,
    anchor_room_code: '',
    strength: null as number | null,
    whatsapp_chat_id: "",
    is_active: true
  }, isOpen);
  const [branches, setBranches] = useState<BranchMaster[]>([]);
  const [academicYears, setAcademicYears] = useState<AcademicYearMaster[]>([]);
  const [rooms, setRooms] = useState<Room[]>([]);
  const [referenceError, setReferenceError] = useState<string | null>(null);
  const [loadingReferences, setLoadingReferences] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const mutationErrorRef = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    if (mutationError) mutationErrorRef.current?.focus();
  }, [mutationError]);

  const loadReferences = useCallback(async () => {
    setLoadingReferences(true);
    setReferenceError(null);
    try {
      const [branchResponse, yearResponse, roomResponse] = await Promise.all([timetableApi.getBranches(), timetableApi.getAcademicYears(), timetableApi.getRooms()]);
      const branchRows = Array.isArray(branchResponse.data) ? branchResponse.data : [];
      const yearRows = Array.isArray(yearResponse.data) ? yearResponse.data : [];
      const roomRows = Array.isArray(roomResponse.data) ? roomResponse.data : [];
      setBranches(branchRows);
      setAcademicYears(yearRows);
      setRooms(roomRows);
      resetForm((current) => ({
        ...current,
        anchor_room_id: current.anchor_room_id ?? roomRows.find((room) => room.code === current.anchor_room_code)?.id ?? null,
      }));
    } catch (error: unknown) {
      setReferenceError(getMutationError(error));
    } finally {
      setLoadingReferences(false);
    }
  }, [editingSection, resetForm]);

  useEffect(() => {
    setMutationError(null);
    setIsSaving(false);
    setIsDeleting(false);
    if (editingSection) {
      resetForm({
        name: editingSection.name || "",
        label: editingSection.label ?? "",
        year_level: parseAcademicYearLevel(editingSection.year_level) ?? null,
        branch_id: editingSection.branch_id ?? null,
        academic_year_id: editingSection.academic_year_id ?? null,
        anchor_room_id: editingSection.anchor_room_id ?? null,
        anchor_room_code: editingSection.anchor_room_code || '',
        strength: editingSection.strength ?? null,
        whatsapp_chat_id: editingSection.whatsapp_chat_id || "",
        is_active: editingSection.is_active ?? true
      });
    } else {
      resetForm({
        name: "",
        label: "",
        year_level: null,
        branch_id: null,
        academic_year_id: null,
        anchor_room_id: null,
        anchor_room_code: '',
        strength: null,
        whatsapp_chat_id: "",
        is_active: true
      });
    }
    if (isOpen) void loadReferences();
  }, [editingSection, isOpen, loadReferences, resetForm]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSaving || isDeleting) return;
    if (!formData.branch_id || !formData.academic_year_id) {
      setMutationError("Choose an existing branch and academic period before saving the section.");
      return;
    }
    if (!Number.isSafeInteger(formData.year_level) || Number(formData.year_level) < 1) {
      setMutationError("Enter a positive whole-number year level configured by the institution.");
      return;
    }
    if (!formData.label.trim()) {
      setMutationError("Enter the institution's section label.");
      return;
    }
    if (!Number.isSafeInteger(formData.strength) || Number(formData.strength) < 1) {
      setMutationError("Enter the section's positive student strength.");
      return;
    }
    setIsSaving(true);
    setMutationError(null);
    try {
      const payload: Partial<Section> = {
        name: formData.name,
        label: formData.label,
        year_level: Number(formData.year_level),
        branch_id: Number(formData.branch_id),
        academic_year_id: Number(formData.academic_year_id),
        anchor_room_id: formData.anchor_room_id,
        anchor_room_code: formData.anchor_room_id ? rooms.find((room) => room.id === formData.anchor_room_id)?.code || formData.anchor_room_code : null,
        strength: Number(formData.strength),
        whatsapp_chat_id: formData.whatsapp_chat_id.trim() || null,
        is_active: formData.is_active
      };
      await onSave(payload);
    } catch (error: unknown) {
      setMutationError(getMutationError(error));
    } finally {
      setIsSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!editingSection || !editingSection.id || !onDelete || isSaving || isDeleting) return;
    setIsDeleting(true);
    setMutationError(null);
    try {
      if (!await confirmMasterDeletion('sections', editingSection.id, `section ${editingSection.name}`)) return;
      await onDelete(editingSection.id);
    } catch (error: unknown) {
      setMutationError(getMutationError(error));
    } finally {
      setIsDeleting(false);
    }
  };

  const handleClose = () => {
    if (!isSaving && !isDeleting && confirmDiscardMasterChanges()) onClose();
  };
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
        aria-labelledby="section-edit-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-2xl bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-2xl shadow-2xl p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 motion-reduce:animate-none my-auto max-h-[92vh] overflow-y-auto overscroll-contain focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
      >
        {/* MODAL HEADER WITH LIVE PREVIEW */}
        <div className="flex items-start justify-between pb-5 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-4">
            {/* Cohort Icon */}
            <div className="w-12 h-12 rounded-xl shrink-0 flex items-center justify-center bg-[#533afd] text-white shadow-sm border border-indigo-500/40">
              <GraduationCap className="w-5 h-5" aria-hidden="true" />
            </div>

            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h3 id="section-edit-title" className="font-semibold text-slate-900 dark:text-white text-lg tracking-tight">
                  {editingSection ? "Edit Section Cohort" : "Register Student Section"}
                </h3>
                {formData.name && (
                  <span className="px-2.5 py-0.5 rounded-full bg-amber-50 dark:bg-amber-950/80 text-amber-700 dark:text-amber-300 font-semibold text-xs border border-amber-200 dark:border-amber-800">
                    {formData.name}
                  </span>
                )}
                <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/80 text-blue-700 dark:text-blue-300 font-semibold text-xs border border-blue-200 dark:border-blue-800">
                {formData.strength == null ? "Strength not set" : `${formData.strength} Students Allotted`}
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

          {/* SECTION 1: COHORT IDENTIFICATION */}
          <div className="space-y-3">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              <GraduationCap className="w-4 h-4 text-amber-600 dark:text-amber-400" />
              <span>Cohort Identification</span>
            </div>

            {referenceError && <div role="alert" className="rounded-lg border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 p-3 text-sm text-red-800 dark:text-red-200"><p>{referenceError}</p><button type="button" onClick={() => void loadReferences()} className="mt-2 min-h-10 rounded-lg border border-red-300 dark:border-red-800 px-3 font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-500">Retry reference data</button></div>}

            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                Branch / program <span className="text-red-600">*</span>
                <select required aria-label="Branch / program" value={formData.branch_id ?? ""} onChange={(event) => setFormData({ ...formData, branch_id: event.target.value ? Number(event.target.value) : null })} disabled={loadingReferences || branches.length === 0} className="mt-1 min-h-10 w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pl-3 pr-8 text-sm text-slate-900 dark:text-white truncate focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500">
                  <option value="">{loadingReferences ? "Loading branches…" : "Choose a branch"}</option>
                  {branches.map((branch) => <option key={branch.id} value={branch.id}>{branch.code} · {branch.name}</option>)}
                </select>
              </label>
              <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                Academic period <span className="text-red-600">*</span>
                <select required aria-label="Academic period" value={formData.academic_year_id ?? ""} onChange={(event) => setFormData({ ...formData, academic_year_id: event.target.value ? Number(event.target.value) : null })} disabled={loadingReferences || academicYears.length === 0} className="mt-1 min-h-10 w-full rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pl-3 pr-8 text-sm text-slate-900 dark:text-white truncate focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500">
                  <option value="">{loadingReferences ? "Loading academic periods…" : "Choose an academic period"}</option>
                  {academicYears.map((year) => <option key={year.id} value={year.id}>{year.label || `${year.year}-${String(year.year + 1).slice(-2)} · Semester ${year.semester}`}{year.is_current ? " · Current" : ""}</option>)}
                </select>
              </label>
            </div>
            {!loadingReferences && (branches.length === 0 || academicYears.length === 0) && !referenceError && <p role="alert" className="text-sm text-amber-800 dark:text-amber-200">Create at least one branch and academic period in Institution &amp; Time before registering a section.</p>}

            <div className="space-y-1.5">
              <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                Section Name / Designation <span className="text-red-600">*</span>
              </label>
              <div className="relative">
                <GraduationCap className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
                <input
                  type="text"
                  required
                  placeholder="Use the section name used by this institution"
                  value={formData.name}
                  onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                  className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] transition-colors motion-reduce:transition-none"
                />
              </div>
            </div>

            <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
              Section label <span className="text-red-600">*</span>
              <input
                type="text"
                required
                maxLength={50}
                aria-label="Section label"
                placeholder="Use this institution's section label"
                value={formData.label}
                onChange={(event) => setFormData({ ...formData, label: event.target.value })}
                className="mt-1 min-h-10 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 text-sm text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 dark:border-slate-700 dark:bg-slate-800 dark:text-white"
              />
            </label>

            {/* Name suggestions use the selected branch reference and never overwrite the name automatically. */}
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
              <span className="text-xs text-slate-600 dark:text-slate-400 font-bold">Suggested name:</span>
              {(() => {
                const yr = formData.year_level == null ? null : YEAR_ROMAN[formData.year_level] || `Year ${formData.year_level}`;
                const lbl = formData.label.trim();
                const branch = branches.find((item) => item.id === formData.branch_id);
                return branch && yr && lbl ? [`${yr} ${branch.code}-${lbl}`] : [];
              })().map((presetName) => (
                <button
                  key={presetName}
                  type="button"
                  onClick={() => setFormData({ ...formData, name: presetName })}
                  className={`text-xs font-semibold px-2.5 py-0.5 rounded-lg border transition-colors motion-reduce:transition-none cursor-pointer ${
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

          {/* SECTION 2: INSTITUTION-DEFINED YEAR LEVEL */}
          <div className="space-y-2.5 pt-1">
            <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
              Configured year level
            </label>
            <div className="max-w-xs">
              <label htmlFor="section-year-level" className="block text-xs font-semibold text-slate-600 dark:text-slate-300">
                Year level number
              </label>
              <input
                id="section-year-level"
                type="number"
                min={1}
                step={1}
                required
                value={formData.year_level ?? ""}
                onChange={(event) => setFormData({ ...formData, year_level: event.target.value === "" ? null : Number(event.target.value) })}
                className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 dark:border-slate-700 dark:bg-slate-800 dark:text-white"
              />
            </div>
          </div>

          {/* SECTION 3: INSTITUTION-DEFINED STUDENT STRENGTH */}
          <div className="space-y-3 pt-1">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-700 dark:text-slate-300">
                <Users className="w-4 h-4 text-orange-600 dark:text-orange-400" />
                <span>Student Strength</span>
              </div>
              <span className="font-semibold text-xs text-amber-700 dark:text-amber-400 bg-amber-50 dark:bg-amber-950/80 px-2.5 py-0.5 rounded-lg border border-amber-200 dark:border-amber-800">
                {formData.strength ?? "Not set"} Enrolled Students
              </span>
            </div>

            <div className="p-4 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-200 dark:border-slate-700 space-y-3">
              <label htmlFor="section-strength" className="block text-xs font-semibold text-slate-600 dark:text-slate-300">
                Student strength
              </label>
              <input
                id="section-strength"
                type="number"
                min={1}
                step={1}
                required
                aria-label="Student strength"
                value={formData.strength ?? ""}
                onChange={(event) => setFormData({ ...formData, strength: event.target.value === "" ? null : Number(event.target.value) })}
                className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 dark:border-slate-700 dark:bg-slate-800 dark:text-white"
              />
              <div className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center gap-1">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                <span>{formData.strength == null ? "Enter strength to check venue capacity." : `${rooms.filter((room) => room.is_available && room.capacity >= formData.strength!).length} available venues can seat this section. Review equipment and venue type separately.`}</span>
              </div>
            </div>
          </div>

          <label className="block text-sm font-semibold text-slate-700 dark:text-slate-200">Anchor venue (optional)<select value={formData.anchor_room_id ?? ''} onChange={(event) => setFormData((current) => ({ ...current, anchor_room_id: event.target.value ? Number(event.target.value) : null, anchor_room_code: rooms.find((room) => room.id === Number(event.target.value))?.code || '' }))} className="mt-1 min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900"><option value="">No anchor venue</option>{rooms.map((room) => <option key={room.id} value={room.id}>{room.code} · {room.capacity} seats{room.is_available ? '' : ' · Unavailable'}</option>)}</select></label>

          <label className="block text-sm font-semibold text-slate-700 dark:text-slate-200">
            Section WhatsApp group chat ID (optional)
            <input
              type="text"
              autoComplete="off"
              value={formData.whatsapp_chat_id}
              onChange={(event) => setFormData((current) => ({ ...current, whatsapp_chat_id: event.target.value }))}
              placeholder="e.g. 120363012345678901@g.us"
              aria-describedby="section-whatsapp-help"
              className="mt-1 min-h-11 w-full rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900"
            />
            <span id="section-whatsapp-help" className="mt-1 block text-xs font-normal text-slate-500 dark:text-slate-400">Enter the WAHA group chat ID ending in @g.us. Leave blank to skip section delivery.</span>
          </label>

          {/* MODAL FOOTER ACTIONS BAR */}
          {mutationError && (
            <p ref={mutationErrorRef} role="alert" tabIndex={-1} className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm font-medium text-red-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
              {mutationError}
            </p>
          )}

          <div className="flex flex-wrap items-center justify-between pt-5 border-t border-slate-200 dark:border-slate-800 gap-3">
            {editingSection && onDelete ? (
              <button
                type="button"
                onClick={handleDelete}
                disabled={isSaving || isDeleting}
                className="px-4 py-2.5 bg-red-50 hover:bg-red-100 dark:bg-red-950/50 dark:hover:bg-red-900/60 text-red-700 dark:text-red-400 rounded-2xl text-xs font-bold flex items-center gap-1.5 cursor-pointer transition-colors motion-reduce:transition-none border border-red-200 dark:border-red-900 shadow-sm hover:shadow-sm"
              >
                <Trash2 className="w-4 h-4" />
                <span>{isDeleting ? "Deleting…" : "Delete Section"}</span>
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
                disabled={isSaving || isDeleting || loadingReferences || branches.length === 0 || academicYears.length === 0}
                className="it-button it-button-primary"
              >
                {isSaving ? <Loader2 className="w-4 h-4 animate-spin motion-reduce:animate-none" /> : <Sparkles className="w-4 h-4" />}
                <span>{isSaving ? "Saving…" : editingSection ? "Update Section Cohort" : "Register Student Section"}</span>
              </button>
            </div>
          </div>

        </form>
        {editingSection?.id && <SectionSchedulingProfileSection key={`profile-${editingSection.id}`} sectionId={editingSection.id} academicYearId={editingSection.academic_year_id} />}
        {editingSection?.id && <MasterRecordHistory key={editingSection.id} entityType="sections" entityId={editingSection.id} />}
      </div>
    </div>
  );
};
