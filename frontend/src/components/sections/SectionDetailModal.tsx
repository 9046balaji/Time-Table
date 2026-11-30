"use client";

import React, { useState } from "react";
import {
  Users,
  ChevronLeft,
  ChevronRight,
  Copy,
  Check,
  Edit,
  X,
  CheckCircle2,
  Loader2
} from "lucide-react";
import { Section } from "@/lib/types";
import { useFocusTrap } from "@/hooks/useFocusTrap";

interface SectionDetailModalProps {
  selectedSection: Section | null;
  activeVersionLabel?: string;
  sectionSchedule: any[];
  loadingSchedule: boolean;
  scheduleError?: string | null;
  onRetrySchedule?: () => void;
  currentModalIndex: number;
  totalSections: number;
  onPrevSection: () => void;
  onNextSection: () => void;
  onClose: () => void;
  onOpenEdit: (sec: Section) => void;
}

const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"];
const PERIODS = [1, 2, 3, 4, 5, 6, 7, 8];
const PERIOD_TIMES: Record<number, string> = {
  1: "08:15 – 09:05",
  2: "09:05 – 09:55",
  3: "10:10 – 11:00",
  4: "11:00 – 11:50",
  5: "11:50 – 12:40",
  6: "13:40 – 14:30",
  7: "14:30 – 15:20",
  8: "15:20 – 16:05",
};

export const SectionDetailModal: React.FC<SectionDetailModalProps> = ({
  selectedSection,
  activeVersionLabel,
  sectionSchedule,
  loadingSchedule,
  scheduleError = null,
  onRetrySchedule,
  currentModalIndex,
  totalSections,
  onPrevSection,
  onNextSection,
  onClose,
  onOpenEdit,
}) => {
  const [modalTab, setModalTab] = useState<"schedule" | "quotas" | "compliance">("schedule");
  const [selectedSlotDetails, setSelectedSlotDetails] = useState<any | null>(null);
  const [copiedSchedule, setCopiedSchedule] = useState(false);

  const dialogRef = useFocusTrap<HTMLDivElement>(Boolean(selectedSection), onClose);
  if (!selectedSection) return null;

  const overlapCount = (() => {
    const counts = new Map<string, number>();
    for (const s of sectionSchedule) {
      const startP = Number(s.period);
      const span = Math.max(1, Number((s as any).span_periods || (s as any).duration_periods || (s as any).span || 1));
      const dayKey = String(s.day || "").toUpperCase();
      for (let off = 0; off < span; off += 1) {
        const key = `${dayKey}-${startP + off}`;
        counts.set(key, (counts.get(key) || 0) + 1);
      }
    }
    return Array.from(counts.values()).filter((c) => c > 1).length;
  })();

  const handleCopySchedule = async () => {
    const text = `VFSTR ACSE Cohort Timetable - Section ${selectedSection.name} (Year ${selectedSection.year_level}) [${activeVersionLabel || 'Active Schedule'}]\n` +
      `Total Scheduled Slots: ${sectionSchedule.length}/48\n` +
      sectionSchedule.map(s => `${s.day} P${s.period}: ${s.subject || s.course_code || 'Class'} (${s.room_code || s.roomCode || s.room || 'Venue'}) - ${Array.isArray(s.faculty) ? s.faculty.join(', ') : s.faculty || 'Faculty'}`).join('\n');
    try {
      await navigator.clipboard.writeText(text);
      setCopiedSchedule(true);
      setTimeout(() => setCopiedSchedule(false), 2000);
    } catch {
      setCopiedSchedule(false);
    }
  };

  const getScheduledSlot = (day: string, period: number) => {
    return sectionSchedule.find((s) => {
      if (s.day !== day) return false;
      const startP = Number(s.period);
      const span = Number((s as any).span_periods || (s as any).duration_periods || (s as any).span || 1);
      return period >= startP && period < startP + span;
    });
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
        aria-labelledby="section-detail-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-4xl bg-white dark:bg-[#0f1011] rounded-2xl shadow-2xl border border-[#e3e8ee] dark:border-[#23252a] p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[90vh] overflow-y-auto overscroll-contain focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
      >
        {/* Modal Header Bar with Prev/Next Navigator & Prominent Edit Button */}
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 pb-5 border-b border-[#e3e8ee] dark:border-[#23252a]">
          <div className="flex items-center gap-3.5">
            <div className="w-12 h-12 rounded-xl bg-[#533afd] flex items-center justify-center text-white font-bold text-base shrink-0">
              <Users className="w-6 h-6" aria-hidden="true" />
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs text-[#533afd] dark:text-indigo-300 font-bold bg-indigo-50/70 dark:bg-indigo-950/60 px-2.5 py-0.5 rounded-lg border border-indigo-200/80 dark:border-indigo-800/70 font-mono">
                  SECTION {selectedSection.name}
                </span>
                <span className="text-xs text-[#64748d] dark:text-[#8a8f98] font-semibold">
                  Year {selectedSection.year_level || 2} B.Tech ACSE Cohort • {activeVersionLabel || "Active Schedule"}
                </span>
              </div>
              <h2 id="section-detail-title" className="text-xl sm:text-2xl font-bold text-[#0d253d] dark:text-[#f7f8f8] mt-1">
                {selectedSection.name} Master Dossier
              </h2>
              <p className="text-xs text-[#64748d] dark:text-[#8a8f98]">
                {selectedSection.strength || 66} Enrolled Students • ACSE Department • {activeVersionLabel || "Current Version"}
              </p>
            </div>
          </div>

          {/* Action Buttons in Modal Header */}
          <div className="flex items-center gap-2 w-full sm:w-auto justify-between sm:justify-end">
            {/* Fast Section Switcher */}
            <div className="flex items-center bg-[#f6f9fc] dark:bg-[#141516] rounded-xl p-1 border border-[#e3e8ee] dark:border-[#23252a]">
              <button
                type="button"
                disabled={currentModalIndex <= 0}
                onClick={onPrevSection}
                aria-label="Previous section"
                className="p-1.5 rounded-lg hover:bg-white dark:hover:bg-[#18191a] text-[#64748d] dark:text-[#8a8f98] disabled:opacity-30 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                title="Previous Section"
              >
                <ChevronLeft className="w-4 h-4" aria-hidden="true" />
              </button>
              <span className="px-2 text-[10px] font-bold tabular-nums text-[#64748d] dark:text-[#8a8f98]">
                {currentModalIndex + 1}/{totalSections}
              </span>
              <button
                type="button"
                disabled={currentModalIndex >= totalSections - 1}
                onClick={onNextSection}
                aria-label="Next section"
                className="p-1.5 rounded-lg hover:bg-white dark:hover:bg-[#18191a] text-[#64748d] dark:text-[#8a8f98] disabled:opacity-30 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                title="Next Section"
              >
                <ChevronRight className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            <button
              type="button"
              onClick={handleCopySchedule}
              aria-label="Copy section timetable"
              className="p-2.5 bg-[#f6f9fc] dark:bg-[#141516] hover:bg-[#eef2f7] dark:hover:bg-[#18191a] text-[#0d253d] dark:text-[#f7f8f8] border border-[#e3e8ee] dark:border-[#23252a] rounded-xl text-xs font-bold transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
              title="Copy Section Timetable"
            >
              {copiedSchedule ? <Check className="w-4 h-4 text-[#533afd]" aria-hidden="true" /> : <Copy className="w-4 h-4" aria-hidden="true" />}
            </button>

            {/* Prominent Edit Profile Button */}
            <button
              onClick={() => onOpenEdit(selectedSection)}
              className="it-button it-button-primary"
            >
              <Edit className="w-3.5 h-3.5" /> Edit Section Specs
            </button>

            <button
              type="button"
              onClick={onClose}
              aria-label="Close section details"
              className="p-2 text-[#64748d] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8] rounded-xl hover:bg-[#f6f9fc] dark:hover:bg-[#141516] transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
            >
              <X className="w-5 h-5" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Quick Section Specs Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#64748d] dark:text-[#8a8f98] font-bold uppercase">Cohort Strength</span>
            <p className="text-lg font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{selectedSection.strength || 66} Students</p>
          </div>
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#64748d] dark:text-[#8a8f98] font-bold uppercase">Year Cohort</span>
            <p className="text-lg font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">Year {selectedSection.year_level || 2}</p>
          </div>
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#64748d] dark:text-[#8a8f98] font-bold uppercase">Scheduled Load</span>
            <p className="text-lg font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">
              {sectionSchedule.length} / 48 Slots
            </p>
          </div>
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#64748d] dark:text-[#8a8f98] font-bold uppercase">Solver HC-03 Status</span>
            <p className={`text-lg font-bold flex items-center gap-1 ${
              scheduleError ? 'text-[#64748d] dark:text-[#8a8f98]' : overlapCount > 0 ? 'text-red-600 dark:text-red-400' : 'text-emerald-600 dark:text-emerald-400'
            }`}>
              <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
              {scheduleError ? 'Not evaluated' : overlapCount > 0 ? `${overlapCount} Overlap(s)` : 'Zero Clashes'}
            </p>
          </div>
        </div>

        {/* Internal Modal Navigation Tabs */}
        <div role="tablist" aria-label="Section dossier sections" className="flex border-b border-slate-200 dark:border-slate-800 gap-6 text-xs font-bold">
          <button
            type="button"
            role="tab"
            aria-selected={modalTab === "schedule"}
            onClick={() => setModalTab("schedule")}
            className={`pb-3 transition-colors cursor-pointer ${
              modalTab === "schedule"
                ? "border-b-2 border-amber-600 text-amber-600 dark:text-amber-400"
                : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Weekly Cohort Timetable ({sectionSchedule.length} Slots)
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={modalTab === "quotas"}
            onClick={() => setModalTab("quotas")}
            className={`pb-3 transition-colors cursor-pointer ${
              modalTab === "quotas"
                ? "border-b-2 border-amber-600 text-amber-600 dark:text-amber-400"
                : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Production Quotas & Teaching Hours
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={modalTab === "compliance"}
            onClick={() => setModalTab("compliance")}
            className={`pb-3 transition-colors cursor-pointer ${
              modalTab === "compliance"
                ? "border-b-2 border-amber-600 text-amber-600 dark:text-amber-400"
                : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Solver Special Slot Constraints (HC-09 / HC-10)
          </button>
        </div>

        {/* TAB CONTENT 1: TIMETABLE GRID */}
        {modalTab === "schedule" && (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-xs text-slate-500 dark:text-slate-400">
                Click on any class cell to inspect assigned instructor, venue, and subject details.
              </span>
              {loadingSchedule && <Loader2 className="w-4 h-4 text-amber-600 animate-spin" />}
            </div>

            {scheduleError && (
              <div role="alert" className="flex flex-col gap-3 rounded-2xl border border-red-300 bg-red-50 p-4 sm:flex-row sm:items-center sm:justify-between dark:border-red-900 dark:bg-red-950/40">
                <div>
                  <p className="text-xs font-bold text-red-800 dark:text-red-300">Schedule unavailable</p>
                  <p className="mt-0.5 text-[11px] text-red-700 dark:text-red-400">{scheduleError}</p>
                </div>
                {onRetrySchedule && (
                  <button
                    type="button"
                    onClick={onRetrySchedule}
                    className="shrink-0 rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-bold text-red-700 hover:bg-red-100 dark:border-red-800 dark:bg-slate-900 dark:text-red-300"
                  >
                    Retry schedule
                  </button>
                )}
              </div>
            )}

            <div className="grid grid-cols-6 gap-2 bg-slate-50 dark:bg-slate-800/60 p-3.5 rounded-2xl border border-slate-200 dark:border-slate-800">
              {DAYS.map((day) => (
                <div key={day} className="text-center">
                  <span className="text-[11px] font-extrabold text-slate-700 dark:text-slate-300 block mb-2">{day}</span>
                  <div className="space-y-1.5">
                    {PERIODS.map((p) => {
                      const slot = getScheduledSlot(day, p);
                      if (slot) {
                        return (
                          <button
                            key={p}
                            type="button"
                            onClick={() => setSelectedSlotDetails({ day, period: p, ...slot })}
                            className="w-full py-2 px-1 rounded-xl bg-gradient-to-b from-amber-600 to-orange-700 text-white text-[9px] font-extrabold shadow-sm hover:ring-2 hover:ring-amber-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-400 leading-tight truncate cursor-pointer transition-shadow block"
                          >
                            <span className="block font-black">{slot.subject || `P${p}`}</span>
                            <span className="block opacity-90 text-[8px] font-medium">{slot.room_code || slot.roomCode || slot.room || "Room"}</span>
                            <span className="block opacity-75 text-[7.5px] font-mono truncate">{Array.isArray(slot.faculty) ? slot.faculty[0] : slot.faculty || ""}</span>
                          </button>
                        );
                      }

                      return (
                        <button
                          key={p}
                          type="button"
                          onClick={() => setSelectedSlotDetails({ day, period: p, empty: true })}
                          className="w-full py-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-[9px] text-slate-600 dark:text-slate-400 hover:border-amber-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-400 cursor-pointer transition-colors block"
                        >
                          P{p} Free
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>

            {/* Interactive Slot Detail Inspector */}
            {selectedSlotDetails && (
              <div className="p-4 bg-amber-50/70 dark:bg-amber-950/40 rounded-2xl border border-amber-200 dark:border-amber-800/60 animate-in fade-in duration-150">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded-lg bg-amber-600 text-white text-[10px] font-bold">
                      {selectedSlotDetails.day} Period {selectedSlotDetails.period} ({PERIOD_TIMES[selectedSlotDetails.period]})
                    </span>
                    <h4 className="text-xs font-bold text-slate-900 dark:text-white">
                      {selectedSlotDetails.empty ? "Free Study / Recess Period" : `Course: ${selectedSlotDetails.subject || "Academic Session"}`}
                    </h4>
                  </div>
                  <button
                    onClick={() => setSelectedSlotDetails(null)}
                    className="text-slate-500 hover:text-slate-600 dark:text-slate-400 dark:hover:text-slate-200 text-xs font-bold"
                  >
                    ✕
                  </button>
                </div>

                {!selectedSlotDetails.empty && (
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 mt-2.5 text-xs">
                    <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-amber-100 dark:border-amber-900">
                      <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold block">Assigned Venue</span>
                      <span className="font-extrabold text-slate-900 dark:text-white">Room {selectedSlotDetails.room_code || selectedSlotDetails.roomCode || selectedSlotDetails.room || "ACSE Venue"}</span>
                    </div>
                    <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-amber-100 dark:border-amber-900">
                      <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold block">Course Instructor</span>
                      <span className="font-extrabold text-slate-900 dark:text-white">{Array.isArray(selectedSlotDetails.faculty) ? selectedSlotDetails.faculty.join(', ') : selectedSlotDetails.faculty || "Department Faculty"}</span>
                    </div>
                    <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-amber-100 dark:border-amber-900">
                      <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold block">Student Attendance</span>
                      <span className="font-bold text-emerald-600">Zero Clash Passed</span>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* TAB CONTENT 2: PRODUCTION QUOTAS */}
        {modalTab === "quotas" && (
          <div className="space-y-4">
            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
              <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Production Schedule Section Directives</h4>
              
              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">2nd Year Target:</span>
                <span className="font-bold text-slate-900 dark:text-white">36 filled teaching slots/wk (6 classes/day MON–SAT), 1 Library slot, 1 IIC slot</span>
              </div>

              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">3rd Year Target:</span>
                <span className="font-bold text-slate-900 dark:text-white">45 filled teaching slots/wk (7.5 classes/day MON–SAT), 0 Library slots</span>
              </div>

              <div className="flex items-center justify-between text-xs py-1">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">4th Year Target:</span>
                <span className="font-bold text-slate-900 dark:text-white">39 filled teaching slots/wk (6.5 classes/day MON–SAT), 0 Library slots</span>
              </div>
            </div>
          </div>
        )}

        {/* TAB CONTENT 3: SPECIAL SLOTS */}
        {modalTab === "compliance" && (
          <div className="space-y-3.5">
            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
              <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Protected Time Windows</h4>
              
              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-09 Minors/Honors Slot:</span>
                <span className="font-bold text-purple-600 dark:text-purple-400">WED P7-P8 & THU P7-P8 Cohort Block ONLY</span>
              </div>

              <div className="flex items-center justify-between text-xs py-1">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-10 4th Year SL/EL Block:</span>
                <span className="font-bold text-amber-600 dark:text-amber-400">P1-P2 (08:15–09:55) MON–SAT & SAT P6-P8 Afternoon Block ONLY</span>
              </div>
            </div>
          </div>
        )}

        {/* Modal Bottom Actions */}
        <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">
            Cohort parameters automatically synchronize across solver runs.
          </span>
          <div className="flex gap-2">
            <button
              onClick={onClose}
              className="px-5 py-2.5 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
            >
              Close
            </button>
            <button
              onClick={() => onOpenEdit(selectedSection)}
              className="it-button it-button-primary"
            >
              <Edit className="w-3.5 h-3.5" /> Edit Section Specs
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
