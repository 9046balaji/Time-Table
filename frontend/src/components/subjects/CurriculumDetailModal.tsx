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

  const handleTabKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    const tabs = ["credits", "solver", "venues"] as const;
    const currentIndex = tabs.indexOf(modalTab);
    const nextIndex = event.key === "ArrowRight" ? (currentIndex + 1) % tabs.length
      : event.key === "ArrowLeft" ? (currentIndex - 1 + tabs.length) % tabs.length
        : event.key === "Home" ? 0
          : event.key === "End" ? tabs.length - 1 : -1;
    if (nextIndex < 0) return;
    event.preventDefault();
    const nextTab = tabs[nextIndex];
    setModalTab(nextTab);
    document.getElementById(`curriculum-dossier-tab-${nextTab}`)?.focus();
  };

  const handleCopySummary = async () => {
    const text = `Course Curriculum Specs - ${selectedSubject.code}: ${selectedSubject.full_name || (selectedSubject as any).name}\n` +
      `Lecture: ${selectedSubject.lecture_hours || 0}h | Tutorial: ${selectedSubject.tutorial_hours || 0}h | Practical: ${selectedSubject.lab_hours || 0}h\n` +
      `Slot Type: ${selectedSubject.slot_type} | Consecutive: ${selectedSubject.requires_consecutive ? `${selectedSubject.requires_consecutive} periods` : 'policy default'} | GPU: ${selectedSubject.gpu_required ? 'Yes' : 'No'}`;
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
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200 motion-reduce:animate-none"
    >
      <div 
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="curriculum-detail-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-4xl bg-white dark:bg-[#0f1011] rounded-2xl shadow-2xl border border-[#e3e8ee] dark:border-[#23252a] p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 motion-reduce:animate-none my-auto max-h-[90vh] overflow-y-auto overscroll-contain focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
      >
        {/* Modal Header Bar with Prev/Next Navigator & Prominent Edit Button */}
        <div className="flex flex-col lg:flex-row justify-between items-start lg:items-center gap-4 pb-5 border-b border-[#e3e8ee] dark:border-[#23252a]">
          <div className="flex items-start gap-3.5 min-w-0 flex-1">
            <div className="w-11 h-11 rounded-xl bg-[#533afd] flex items-center justify-center text-white font-bold text-base shrink-0">
              <BookOpen className="w-5 h-5" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs text-[#533afd] dark:text-indigo-300 font-bold bg-indigo-50/70 dark:bg-indigo-950/60 px-2.5 py-0.5 rounded-md border border-indigo-200/80 dark:border-indigo-800/70 font-mono whitespace-nowrap">
                  {selectedSubject.code}
                </span>
                <span className="text-xs text-[#475569] dark:text-[#8a8f98] font-medium whitespace-nowrap">
                  {(() => {
                    const parts: string[] = [];
                    if ((selectedSubject.lecture_hours || 0) > 0) parts.push("Lecture");
                    if ((selectedSubject.tutorial_hours || 0) > 0) parts.push("Tutorial");
                    if ((selectedSubject.lab_hours || 0) > 0 || selectedSubject.is_lab) parts.push("Practical");
                    return parts.length ? parts.join(" · ") : (selectedSubject.slot_type === "P" ? "Practical Lab" : selectedSubject.slot_type === "T" ? "Tutorial" : "Lecture");
                  })()}
                </span>
              </div>
              <h2 id="curriculum-detail-title" className="text-xl font-bold text-[#0d253d] dark:text-[#f7f8f8] mt-1 leading-snug">
                {selectedSubject.full_name || (selectedSubject as any).name}
              </h2>
              {activeVersionLabel && (
                <p className="text-xs text-[#475569] dark:text-[#8a8f98] mt-0.5">
                  Active schedule: {activeVersionLabel}
                </p>
              )}
            </div>
          </div>

          {/* Action Buttons in Modal Header */}
          <div className="flex items-center gap-2 w-full lg:w-auto justify-between lg:justify-end shrink-0">
            {/* Fast Course Switcher */}
            <div className="flex items-center bg-[#f6f9fc] dark:bg-[#141516] rounded-xl p-1 border border-[#e3e8ee] dark:border-[#23252a]">
              <button
                type="button"
                disabled={currentModalIndex <= 0}
                onClick={onPrevSubject}
                aria-label="Previous course"
                className="p-1.5 rounded-lg hover:bg-white dark:hover:bg-[#18191a] text-[#475569] dark:text-[#8a8f98] disabled:opacity-30 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                title="Previous Course"
              >
                <ChevronLeft className="w-4 h-4" aria-hidden="true" />
              </button>
              <span className="px-2 text-[10px] font-bold tabular-nums text-[#475569] dark:text-[#8a8f98]">
                {currentModalIndex + 1}/{totalSubjects}
              </span>
              <button
                type="button"
                disabled={currentModalIndex >= totalSubjects - 1}
                onClick={onNextSubject}
                aria-label="Next course"
                className="p-1.5 rounded-lg hover:bg-white dark:hover:bg-[#18191a] text-[#475569] dark:text-[#8a8f98] disabled:opacity-30 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                title="Next Course"
              >
                <ChevronRight className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            <button
              type="button"
              onClick={handleCopySummary}
              aria-label="Copy course syllabus specs"
              className="p-2.5 bg-[#f6f9fc] dark:bg-[#141516] hover:bg-[#eef2f7] dark:hover:bg-[#18191a] text-[#0d253d] dark:text-[#f7f8f8] border border-[#e3e8ee] dark:border-[#23252a] rounded-xl text-xs font-bold transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
              title="Copy Course Syllabus Specs"
            >
              {copiedSummary ? <Check className="w-4 h-4 text-[#533afd]" aria-hidden="true" /> : <Copy className="w-4 h-4" aria-hidden="true" />}
            </button>

            {/* Prominent Edit Profile Button */}
            <button
              onClick={() => onOpenEdit(selectedSubject)}
              className="it-button it-button-primary whitespace-nowrap shrink-0"
            >
              <Edit className="w-3.5 h-3.5 shrink-0" aria-hidden="true" /> Edit Course
            </button>

            <button
              onClick={onClose}
              aria-label="Close course details"
              className="p-2 text-[#475569] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8] rounded-xl hover:bg-[#f6f9fc] dark:hover:bg-[#141516] transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
            >
              <X className="w-5 h-5" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Teaching Hours Breakdown (L-T-P) Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
          <div className="p-4 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a] text-center">
            <span className="text-[11px] text-[#475569] dark:text-[#8a8f98] font-bold uppercase tracking-wider">Lecture (L)</span>
            <p className="text-2xl font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8] mt-1">
              {selectedSubject.lecture_hours || 0} <span className="text-xs font-semibold text-[#475569] dark:text-[#8a8f98]">Hours</span>
            </p>
            <span className="text-[10px] text-[#475569] dark:text-[#8a8f98] block mt-0.5">Theory Concepts &amp; Whiteboard</span>
          </div>

          <div className="p-4 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a] text-center">
            <span className="text-[11px] text-[#475569] dark:text-[#8a8f98] font-bold uppercase tracking-wider">Tutorial (T)</span>
            <p className="text-2xl font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8] mt-1">
              {selectedSubject.tutorial_hours || 0} <span className="text-xs font-semibold text-[#475569] dark:text-[#8a8f98]">Hours</span>
            </p>
            <span className="text-[10px] text-[#475569] dark:text-[#8a8f98] block mt-0.5">Problem Solving &amp; Quizzes</span>
          </div>

          <div className="p-4 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a] text-center">
            <span className="text-[11px] text-[#475569] dark:text-[#8a8f98] font-bold uppercase tracking-wider">Practical (P)</span>
            <p className="text-2xl font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8] mt-1">
              {selectedSubject.lab_hours || 0} <span className="text-xs font-semibold text-[#475569] dark:text-[#8a8f98]">Hours</span>
            </p>
            <span className="text-[10px] text-[#475569] dark:text-[#8a8f98] block mt-0.5">Hands-on Lab Experiments</span>
          </div>
        </div>

        {/* Internal Modal Navigation Tabs */}
        <div role="tablist" aria-label="Course dossier sections" className="flex flex-wrap border-b border-[#e3e8ee] dark:border-[#23252a] gap-6 text-xs font-semibold">
          <button
            type="button"
            role="tab"
            id="curriculum-dossier-tab-credits"
            aria-controls="curriculum-dossier-panel-credits"
            tabIndex={modalTab === "credits" ? 0 : -1}
            aria-selected={modalTab === "credits"}
            onKeyDown={handleTabKeyDown}
            onClick={() => setModalTab("credits")}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              modalTab === "credits"
                ? "border-b-2 border-[#533afd] text-[#533afd] dark:text-indigo-300 font-bold"
                : "text-[#475569] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            Curriculum Structure &amp; Credits
          </button>
          <button
            type="button"
            role="tab"
            id="curriculum-dossier-tab-solver"
            aria-controls="curriculum-dossier-panel-solver"
            tabIndex={modalTab === "solver" ? 0 : -1}
            aria-selected={modalTab === "solver"}
            onKeyDown={handleTabKeyDown}
            onClick={() => setModalTab("solver")}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              modalTab === "solver"
                ? "border-b-2 border-[#533afd] text-[#533afd] dark:text-indigo-300 font-bold"
                : "text-[#475569] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            Solver Rules &amp; Consecutiveness (HC-08)
          </button>
          <button
            type="button"
            role="tab"
            id="curriculum-dossier-tab-venues"
            aria-controls="curriculum-dossier-panel-venues"
            tabIndex={modalTab === "venues" ? 0 : -1}
            aria-selected={modalTab === "venues"}
            onKeyDown={handleTabKeyDown}
            onClick={() => setModalTab("venues")}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              modalTab === "venues"
                ? "border-b-2 border-[#533afd] text-[#533afd] dark:text-indigo-300 font-bold"
                : "text-[#475569] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            Hardware &amp; Eligible Venues
          </button>
        </div>

        {/* TAB CONTENT 1: CREDITS & STRUCTURE */}
        {modalTab === "credits" && (
          <div id="curriculum-dossier-panel-credits" role="tabpanel" aria-labelledby="curriculum-dossier-tab-credits" tabIndex={0} className="space-y-4">
            <div className="p-4 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a] space-y-3">
              <h4 className="text-xs font-bold text-[#0d253d] dark:text-[#f7f8f8] uppercase tracking-wider">Total Weekly Contact Load</h4>
              <div className="flex items-center justify-between text-xs py-1 border-b border-[#e3e8ee] dark:border-[#23252a]">
                <span className="text-[#475569] dark:text-[#8a8f98]">Total Weekly Contact Hours:</span>
                <span className="font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">
                  {(selectedSubject.lecture_hours || 0) + (selectedSubject.tutorial_hours || 0) + (selectedSubject.lab_hours || 0)} Contact Hours / Week
                </span>
              </div>
              <div className="flex items-center justify-between text-xs py-1 border-b border-[#e3e8ee] dark:border-[#23252a]">
                <span className="text-[#475569] dark:text-[#8a8f98]">Academic Slot Code:</span>
                <span className="font-bold text-[#533afd] dark:text-indigo-300 font-mono">
                  {selectedSubject.slot_type || (selectedSubject.is_lab ? "P" : "L")}
                </span>
              </div>
              <div className="flex items-center justify-between text-xs py-1">
                <span className="text-slate-500 dark:text-slate-400">Academic Department:</span>
                <span className="font-semibold text-slate-800 dark:text-slate-200">{(selectedSubject as any).department || "Configured Department"}</span>
              </div>
            </div>
          </div>
        )}

        {/* TAB CONTENT 2: SOLVER RULES */}
        {modalTab === "solver" && (
          <div id="curriculum-dossier-panel-solver" role="tabpanel" aria-labelledby="curriculum-dossier-tab-solver" tabIndex={0} className="space-y-3.5">
            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
              <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">CP-SAT Solver Scheduling Directives</h4>
              
              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-04 Subject Frequency:</span>
                <span className="font-bold text-emerald-700 dark:text-emerald-400 flex items-center gap-1">
                  <CheckCircle2 className="w-3.5 h-3.5" /> Exact Weekly Hours Enforced
                </span>
              </div>

              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-08 Lab Consecutiveness:</span>
                <span className="font-bold text-purple-600 dark:text-purple-400">
                  {selectedSubject.requires_consecutive
                    ? `${selectedSubject.requires_consecutive} Continuous Periods (Merged Cell)`
                    : "Programme Policy Default"}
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
          <div id="curriculum-dossier-panel-venues" role="tabpanel" aria-labelledby="curriculum-dossier-tab-venues" tabIndex={0} className="space-y-4">
            <div className="p-4 bg-purple-50/60 dark:bg-purple-950/30 rounded-2xl border border-purple-100 dark:border-purple-900/50 flex items-center gap-3">
              <Cpu className="w-5 h-5 text-purple-600 shrink-0" />
              <div className="text-xs">
                <strong className="text-slate-900 dark:text-white block">
                  {selectedSubject.gpu_required ? "Requires High-GPU Computing Cluster" : "Standard Lecture / General Lab Venue"}
                </strong>
                <span className="text-slate-500 dark:text-slate-400">
                  {selectedSubject.gpu_required
                    ? "Routed to GPU-capable labs configured in your institution's venue registry."
                    : "Routed to compatible classrooms or standard labs configured in your institution's venue registry."}
                </span>
              </div>
            </div>
          </div>
        )}

        {/* Modal Bottom Actions */}
        <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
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
              className="it-button it-button-primary whitespace-nowrap shrink-0"
            >
              <Edit className="w-3.5 h-3.5 shrink-0" aria-hidden="true" /> Edit Course
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
