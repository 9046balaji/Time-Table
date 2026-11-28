"use client";

import React, { useState } from "react";
import {
  BookOpen,
  X,
  ChevronLeft,
  ChevronRight,
  Copy,
  Check,
  Edit,
  CheckCircle2,
  Cpu
} from "lucide-react";
import { Subject } from "@/lib/types";
import { useFocusTrap } from "@/hooks/useFocusTrap";

interface CurriculumDetailModalProps {
  selectedSubject: Subject | null;
  activeVersionLabel?: string;
  currentModalIndex: number;
  totalSubjects: number;
  onPrevSubject: () => void;
  onNextSubject: () => void;
  onClose: () => void;
  onOpenEdit: (sub: Subject) => void;
}

export const CurriculumDetailModal: React.FC<CurriculumDetailModalProps> = ({
  selectedSubject,
  activeVersionLabel,
  currentModalIndex,
  totalSubjects,
  onPrevSubject,
  onNextSubject,
  onClose,
  onOpenEdit,
}) => {
  const [modalTab, setModalTab] = useState<"credits" | "solver" | "venues">("credits");
  const [copiedSummary, setCopiedSummary] = useState(false);

  const dialogRef = useFocusTrap<HTMLDivElement>(Boolean(selectedSubject), onClose);
  if (!selectedSubject) return null;

  const handleCopySummary = async () => {
    const text = `VFSTR ACSE Course Curriculum Specs - ${selectedSubject.code}: ${selectedSubject.full_name || (selectedSubject as any).name}\n` +
      `Lecture: ${selectedSubject.lecture_hours || 0}h | Tutorial: ${selectedSubject.tutorial_hours || 0}h | Practical: ${selectedSubject.lab_hours || 0}h\n` +
      `Slot Type: ${selectedSubject.slot_type} | Consecutive: ${selectedSubject.requires_consecutive || 2} periods | GPU: ${selectedSubject.gpu_required ? 'Yes' : 'No'}`;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedSummary(true);
      setTimeout(() => setCopiedSummary(false), 2000);
    } catch {
      setCopiedSummary(false);
    }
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
        aria-labelledby="curriculum-detail-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-4xl bg-white dark:bg-slate-900 rounded-3xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[90vh] overflow-y-auto focus:outline-none"
      >
        {/* Modal Header Bar with Prev/Next Navigator & Prominent Edit Button */}
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 pb-5 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-3.5">
            <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-purple-600 to-indigo-600 flex items-center justify-center text-white font-extrabold text-base shadow-md shadow-purple-500/20 shrink-0">
              <BookOpen className="w-6 h-6" />
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs text-purple-600 dark:text-purple-400 font-bold bg-purple-50 dark:bg-purple-950/80 px-2.5 py-0.5 rounded-lg border border-purple-200 dark:border-purple-800 font-mono">
                  COURSE {selectedSubject.code}
                </span>
                <span className="text-xs text-slate-500 dark:text-slate-400 font-semibold">
                  {selectedSubject.slot_type === "P" ? "Practical Lab" : selectedSubject.slot_type === "T" ? "Tutorial" : "Lecture Course"} • {activeVersionLabel || "Current Curriculum"}
                </span>
              </div>
              <h2 id="curriculum-detail-title" className="text-xl sm:text-2xl font-black text-slate-900 dark:text-white mt-1">
                {selectedSubject.full_name || (selectedSubject as any).name}
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                B.Tech ACSE Core & Specialization Curriculum Track • {activeVersionLabel || "V14"}
              </p>
            </div>
          </div>

          {/* Action Buttons in Modal Header */}
          <div className="flex items-center gap-2 w-full sm:w-auto justify-between sm:justify-end">
            {/* Fast Course Switcher */}
            <div className="flex items-center bg-slate-100 dark:bg-slate-800 rounded-xl p-1 border border-slate-200 dark:border-slate-700">
              <button
                disabled={currentModalIndex <= 0}
                onClick={onPrevSubject}
                className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                title="Previous Course"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <span className="px-2 text-[10px] font-bold text-slate-500 dark:text-slate-400">
                {currentModalIndex + 1}/{totalSubjects}
              </span>
              <button
                disabled={currentModalIndex >= totalSubjects - 1}
                onClick={onNextSubject}
                className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                title="Next Course"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            <button
              onClick={handleCopySummary}
              className="p-2.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 rounded-xl text-xs font-bold transition-all cursor-pointer"
              title="Copy Course Syllabus Specs"
            >
              {copiedSummary ? <Check className="w-4 h-4 text-purple-500" /> : <Copy className="w-4 h-4" />}
            </button>

            {/* Prominent Edit Profile Button */}
            <button
              onClick={() => onOpenEdit(selectedSubject)}
              className="inline-flex items-center gap-2 bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-700 hover:to-indigo-700 text-white px-4 py-2 rounded-xl font-bold text-xs shadow-md shadow-purple-500/25 hover:shadow-lg transition-all cursor-pointer"
            >
              <Edit className="w-3.5 h-3.5" /> Edit Course Specs
            </button>

            <button
              onClick={onClose}
              aria-label="Close course details"
              className="p-2 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Teaching Hours Breakdown (L-T-P) Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
          <div className="p-4 bg-blue-50/60 dark:bg-blue-950/30 rounded-2xl border border-blue-100 dark:border-blue-900/50 text-center">
            <span className="text-[11px] text-blue-700 dark:text-blue-300 font-bold uppercase tracking-wider">Lecture (L)</span>
            <p className="text-2xl font-black text-blue-950 dark:text-blue-100 mt-1">
              {selectedSubject.lecture_hours || 0} <span className="text-xs font-semibold">Hours</span>
            </p>
            <span className="text-[10px] text-blue-500 block mt-0.5">Theory Concepts & Whiteboard</span>
          </div>

          <div className="p-4 bg-emerald-50/60 dark:bg-emerald-950/30 rounded-2xl border border-emerald-100 dark:border-emerald-900/50 text-center">
            <span className="text-[11px] text-emerald-700 dark:text-emerald-300 font-bold uppercase tracking-wider">Tutorial (T)</span>
            <p className="text-2xl font-black text-emerald-950 dark:text-emerald-100 mt-1">
              {selectedSubject.tutorial_hours || 0} <span className="text-xs font-semibold">Hours</span>
            </p>
            <span className="text-[10px] text-emerald-500 block mt-0.5">Problem Solving & Quizzes</span>
          </div>

          <div className="p-4 bg-purple-50/60 dark:bg-purple-950/30 rounded-2xl border border-purple-100 dark:border-purple-900/50 text-center">
            <span className="text-[11px] text-purple-700 dark:text-purple-300 font-bold uppercase tracking-wider">Practical (P)</span>
            <p className="text-2xl font-black text-purple-950 dark:text-purple-100 mt-1">
              {selectedSubject.lab_hours || 0} <span className="text-xs font-semibold">Hours</span>
            </p>
            <span className="text-[10px] text-purple-500 block mt-0.5">Hands-on Lab Experiments</span>
          </div>
        </div>

        {/* Internal Modal Navigation Tabs */}
        <div role="tablist" aria-label="Course dossier sections" className="flex border-b border-slate-200 dark:border-slate-800 gap-6 text-xs font-bold">
          <button
            type="button"
            role="tab"
            aria-selected={modalTab === "credits"}
            onClick={() => setModalTab("credits")}
            className={`pb-3 transition-colors cursor-pointer ${
              modalTab === "credits"
                ? "border-b-2 border-purple-600 text-purple-600 dark:text-purple-400"
                : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Curriculum Structure & Credits
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={modalTab === "solver"}
            onClick={() => setModalTab("solver")}
            className={`pb-3 transition-colors cursor-pointer ${
              modalTab === "solver"
                ? "border-b-2 border-purple-600 text-purple-600 dark:text-purple-400"
                : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Solver Rules & Consecutiveness (HC-08)
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={modalTab === "venues"}
            onClick={() => setModalTab("venues")}
            className={`pb-3 transition-colors cursor-pointer ${
              modalTab === "venues"
                ? "border-b-2 border-purple-600 text-purple-600 dark:text-purple-400"
                : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Hardware & Eligible Venues
          </button>
        </div>

        {/* TAB CONTENT 1: CREDITS & STRUCTURE */}
        {modalTab === "credits" && (
          <div className="space-y-4">
            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
              <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Total Weekly Contact Load</h4>
              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-500 dark:text-slate-400">Total Weekly Contact Hours:</span>
                <span className="font-extrabold text-slate-900 dark:text-white">
                  {(selectedSubject.lecture_hours || 0) + (selectedSubject.tutorial_hours || 0) + (selectedSubject.lab_hours || 0)} Contact Hours / Week
                </span>
              </div>
              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-500 dark:text-slate-400">Academic Slot Code:</span>
                <span className="font-bold text-purple-600 dark:text-purple-400 font-mono">
                  {selectedSubject.slot_type || (selectedSubject.is_lab ? "P" : "L")}
                </span>
              </div>
              <div className="flex items-center justify-between text-xs py-1">
                <span className="text-slate-500 dark:text-slate-400">Academic Department:</span>
                <span className="font-semibold text-slate-800 dark:text-slate-200">Applied Computer Science & Engineering (ACSE)</span>
              </div>
            </div>
          </div>
        )}

        {/* TAB CONTENT 2: SOLVER RULES */}
        {modalTab === "solver" && (
          <div className="space-y-3.5">
            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
              <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">CP-SAT Solver Scheduling Directives</h4>
              
              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-04 Subject Frequency:</span>
                <span className="font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
                  <CheckCircle2 className="w-3.5 h-3.5" /> Exact Weekly Hours Enforced
                </span>
              </div>

              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-08 Lab Consecutiveness:</span>
                <span className="font-bold text-purple-600 dark:text-purple-400">
                  {selectedSubject.requires_consecutive || 2} Continuous Periods (Merged Cell)
                </span>
              </div>

              <div className="flex items-center justify-between text-xs py-1">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">SC-01 Daily Workload Balance:</span>
                <span className="font-bold text-slate-800 dark:text-slate-200">Max 1 Lab Session Per Section / Day</span>
              </div>
            </div>
          </div>
        )}

        {/* TAB CONTENT 3: VENUES */}
        {modalTab === "venues" && (
          <div className="space-y-4">
            <div className="p-4 bg-purple-50/60 dark:bg-purple-950/30 rounded-2xl border border-purple-100 dark:border-purple-900/50 flex items-center gap-3">
              <Cpu className="w-5 h-5 text-purple-600 shrink-0" />
              <div className="text-xs">
                <strong className="text-slate-900 dark:text-white block">
                  {selectedSubject.gpu_required ? "Requires High-GPU Computing Cluster" : "Standard Lecture / General Lab Venue"}
                </strong>
                <span className="text-slate-500 dark:text-slate-400">
                  {selectedSubject.gpu_required ? "Mapped to AFTF-12, AFTF-13, and AFTF-14 high-throughput nodes." : "Mapped to general classrooms (601-619) or standard labs (604-617)."}
                </span>
              </div>
            </div>
          </div>
        )}

        {/* Modal Bottom Actions */}
        <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">
            Syllabus & credit allocations sync automatically with the scheduling engine.
          </span>
          <div className="flex gap-2">
            <button
              onClick={onClose}
              className="px-5 py-2.5 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
            >
              Close
            </button>
            <button
              onClick={() => onOpenEdit(selectedSubject)}
              className="px-5 py-2.5 bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-700 hover:to-indigo-700 text-white rounded-xl text-xs font-bold shadow-md cursor-pointer inline-flex items-center gap-2 transition-all"
            >
              <Edit className="w-3.5 h-3.5" /> Edit Course Specs
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
