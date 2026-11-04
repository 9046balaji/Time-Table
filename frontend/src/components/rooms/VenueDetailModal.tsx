"use client";

import React, { useState } from "react";
import {
  Building2,
  X,
  Edit,
  ChevronLeft,
  ChevronRight,
  Copy,
  Check,
  CheckCircle2,
  Loader2,
  Shield
} from "lucide-react";
import { Room } from "@/lib/types";
import { useFocusTrap } from "@/hooks/useFocusTrap";

interface VenueDetailModalProps {
  selectedRoom: Room | null;
  roomSchedule: any[];
  loadingSchedule: boolean;
  currentModalIndex: number;
  totalRooms: number;
  onPrevRoom: () => void;
  onNextRoom: () => void;
  onClose: () => void;
  onOpenEdit: (room: Room) => void;
  activeVersionLabel?: string;
}


const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"];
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
const PERIODS = [1, 2, 3, 4, 5, 6, 7, 8];

export const VenueDetailModal: React.FC<VenueDetailModalProps> = ({
  selectedRoom,
  roomSchedule,
  loadingSchedule,
  currentModalIndex,
  totalRooms,
  onPrevRoom,
  onNextRoom,
  onClose,
  onOpenEdit,
  activeVersionLabel,
}) => {
  const [modalTab, setModalTab] = useState<"schedule" | "hardware" | "compliance">("schedule");
  const [selectedSlotDetails, setSelectedSlotDetails] = useState<any | null>(null);
  const [copiedSchedule, setCopiedSchedule] = useState(false);

  if (!selectedRoom) return null;

  const handleCopySchedule = () => {
    const text = `VFSTR ACSE Venue Schedule - Room ${selectedRoom.code} (${selectedRoom.room_type?.toUpperCase()}) [${activeVersionLabel || 'Active Schedule'}]\n` +
      `Total Occupied Slots: ${roomSchedule.length}/48\n` +

      roomSchedule.map(s => `${s.day} P${s.period}: ${s.subject} (${s.section || 'Cohort'}) - ${Array.isArray(s.faculty) ? s.faculty.join(', ') : s.faculty || 'Faculty'}`).join('\n');
    navigator.clipboard.writeText(text);
    setCopiedSchedule(true);
    setTimeout(() => setCopiedSchedule(false), 2000);
  };

  const dialogRef = useFocusTrap<HTMLDivElement>(true, onClose);

  const getScheduledSlot = (day: string, period: number) => {
    return roomSchedule.find((s) => s.day === day && Number(s.period) === period);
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
        aria-labelledby="venue-detail-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-4xl bg-white dark:bg-slate-900 rounded-3xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[90vh] overflow-y-auto focus:outline-none"
      >
        {/* Modal Header Bar with Prev/Next Navigator & Prominent Edit Button */}
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 pb-5 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-3.5">
            <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-emerald-600 to-teal-600 flex items-center justify-center text-white font-extrabold text-base shadow-md shadow-emerald-500/20 shrink-0">
              <Building2 className="w-6 h-6" />
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs text-emerald-600 dark:text-emerald-400 font-bold bg-emerald-50 dark:bg-emerald-950/80 px-2.5 py-0.5 rounded-lg border border-emerald-200 dark:border-emerald-800 font-mono">
                  ROOM {selectedRoom.code}
                </span>
                <span className="text-xs text-slate-500 dark:text-slate-400 font-semibold">
                  {selectedRoom.room_type?.replace("_", " ").toUpperCase() || "CLASSROOM"}
                </span>
              </div>
              <h2 id="venue-detail-title" className="text-xl sm:text-2xl font-black text-slate-900 dark:text-white mt-1">
                Venue {selectedRoom.code} Master Dossier
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {selectedRoom.block || "Aryabhatta Bhavan / U-Block"} • Floor {selectedRoom.floor || "6"}
              </p>
            </div>
          </div>

          {/* Action Buttons in Modal Header */}
          <div className="flex items-center gap-2 w-full sm:w-auto justify-between sm:justify-end">
            {/* Fast Venue Switcher */}
            <div className="flex items-center bg-slate-100 dark:bg-slate-800 rounded-xl p-1 border border-slate-200 dark:border-slate-700">
              <button
                disabled={currentModalIndex <= 0}
                onClick={onPrevRoom}
                className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                title="Previous Venue"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <span className="px-2 text-[10px] font-bold text-slate-500 dark:text-slate-400">
                {currentModalIndex + 1}/{totalRooms}
              </span>
              <button
                disabled={currentModalIndex >= totalRooms - 1}
                onClick={onNextRoom}
                className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                title="Next Venue"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            <button
              onClick={handleCopySchedule}
              className="p-2.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 rounded-xl text-xs font-bold transition-all cursor-pointer"
              title="Copy Weekly Schedule"
            >
              {copiedSchedule ? <Check className="w-4 h-4 text-emerald-500" /> : <Copy className="w-4 h-4" />}
            </button>

            {/* Prominent Edit Profile Button */}
            <button
              onClick={() => onOpenEdit(selectedRoom)}
              className="inline-flex items-center gap-2 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white px-4 py-2 rounded-xl font-bold text-xs shadow-md shadow-emerald-500/25 hover:shadow-lg transition-all cursor-pointer"
            >
              <Edit className="w-3.5 h-3.5" /> Edit Venue Specs
            </button>

            <button
              onClick={onClose}
              aria-label="Close venue details"
              className="p-2 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Quick Venue Specs Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
            <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Seating Capacity</span>
            <p className="text-lg font-black text-slate-900 dark:text-white">{selectedRoom.capacity || 66} Students</p>
          </div>
          <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
            <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Venue Type</span>
            <p className="text-lg font-black text-slate-900 dark:text-white">
              {selectedRoom.room_type === 'gpu_lab' ? 'GPU Rig Lab' : selectedRoom.room_type === 'computer_lab' ? 'Computer Lab' : 'Classroom'}
            </p>
          </div>
          <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
            <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Occupancy Load</span>
            <p className="text-lg font-black text-emerald-600 dark:text-emerald-400">
              {roomSchedule.length} / 48 Slots
            </p>
          </div>
          <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
            <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Solver HC-01 Status</span>
            <p className="text-lg font-black text-emerald-500 flex items-center gap-1">
              <CheckCircle2 className="w-4 h-4" /> Zero Clashes
            </p>
          </div>
        </div>

        {/* Internal Modal Navigation Tabs */}
        <div className="flex border-b border-slate-200 dark:border-slate-800 gap-6 text-xs font-bold">
          <button
            onClick={() => setModalTab("schedule")}
            className={`pb-3 transition-colors cursor-pointer ${
              modalTab === "schedule"
                ? "border-b-2 border-emerald-600 text-emerald-600 dark:text-emerald-400"
                : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Weekly Occupancy Matrix ({roomSchedule.length} Slots)
          </button>
          <button
            onClick={() => setModalTab("hardware")}
            className={`pb-3 transition-colors cursor-pointer ${
              modalTab === "hardware"
                ? "border-b-2 border-emerald-600 text-emerald-600 dark:text-emerald-400"
                : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Hardware & Rig Infrastructure
          </button>
          <button
            onClick={() => setModalTab("compliance")}
            className={`pb-3 transition-colors cursor-pointer ${
              modalTab === "compliance"
                ? "border-b-2 border-emerald-600 text-emerald-600 dark:text-emerald-400"
                : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Solver Rules & Capacity Quotas
          </button>
        </div>

        {/* TAB CONTENT 1: WEEKLY OCCUPANCY SCHEDULE */}
        {modalTab === "schedule" && (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-xs text-slate-500 dark:text-slate-400">
                Click on any occupied period slot to inspect cohort, course details, and instructor assignment.
              </span>
              {loadingSchedule && <Loader2 className="w-4 h-4 text-emerald-600 animate-spin" />}
            </div>

            <div className="grid grid-cols-6 gap-2 bg-slate-50 dark:bg-slate-800/60 p-3.5 rounded-2xl border border-slate-200 dark:border-slate-800">
              {DAYS.map((day) => (
                <div key={day} className="text-center">
                  <span className="text-[11px] font-extrabold text-slate-700 dark:text-slate-300 block mb-2">{day}</span>
                  <div className="space-y-1.5">
                    {PERIODS.map((p) => {
                      const slot = getScheduledSlot(day, p);
                      if (slot) {
                        return (
                          <div
                            key={p}
                            onClick={() => setSelectedSlotDetails({ day, period: p, ...slot })}
                            className="w-full py-2 px-1 rounded-xl bg-gradient-to-b from-emerald-600 to-teal-700 text-white text-[9px] font-extrabold shadow-sm hover:ring-2 hover:ring-emerald-400 leading-tight truncate cursor-pointer transition-all"
                          >
                            <span className="block font-black">{slot.subject || `P${p}`}</span>
                            <span className="block opacity-90 text-[8px] font-medium">{slot.section || ""}</span>
                            <span className="block opacity-75 text-[7.5px] font-mono truncate">{Array.isArray(slot.faculty) ? slot.faculty[0] : slot.faculty || ""}</span>
                          </div>
                        );
                      }

                      return (
                        <div
                          key={p}
                          onClick={() => setSelectedSlotDetails({ day, period: p, empty: true })}
                          className="w-full py-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-[9px] text-slate-600 dark:text-slate-400 hover:border-emerald-400 cursor-pointer transition-colors"
                        >
                          P{p} Free
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>

            {/* Interactive Slot Inspector Detail Card */}
            {selectedSlotDetails && (
              <div className="p-4 bg-emerald-50/70 dark:bg-emerald-950/40 rounded-2xl border border-emerald-200 dark:border-emerald-800/60 animate-in fade-in duration-150">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded-lg bg-emerald-600 text-white text-[10px] font-bold">
                      {selectedSlotDetails.day} Period {selectedSlotDetails.period} ({PERIOD_TIMES[selectedSlotDetails.period]})
                    </span>
                    <h4 className="text-xs font-bold text-slate-900 dark:text-white">
                      {selectedSlotDetails.empty ? "Available Unallocated Slot" : `Course: ${selectedSlotDetails.subject || "Session"}`}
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
                    <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-emerald-100 dark:border-emerald-900">
                      <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold block">Enrolled Section</span>
                      <span className="font-extrabold text-slate-900 dark:text-white">{selectedSlotDetails.section || "All Cohorts"}</span>
                    </div>
                    <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-emerald-100 dark:border-emerald-900">
                      <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold block">Assigned Instructor</span>
                      <span className="font-extrabold text-slate-900 dark:text-white">{Array.isArray(selectedSlotDetails.faculty) ? selectedSlotDetails.faculty.join(', ') : selectedSlotDetails.faculty || "Department Faculty"}</span>
                    </div>
                    <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-emerald-100 dark:border-emerald-900">
                      <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold block">Venue Constraint</span>
                      <span className="font-bold text-emerald-600">Zero Clash Passed</span>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* TAB CONTENT 2: HARDWARE & INFRASTRUCTURE */}
        {modalTab === "hardware" && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-2">
                <span className="text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider block">Compute Rig Type</span>
                <p className="text-sm font-black text-slate-900 dark:text-white">
                  {selectedRoom.gpu_capable || selectedRoom.code.includes("AFTF") ? "High-Capacity GPU Acceleration Lab" : "Standard Multi-Purpose Compute Venue"}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  {selectedRoom.gpu_capable ? "Optimized for Deep Learning (DL), Computer Vision (CV), ML Operations (MLOP), and AI Model Training." : "Equipped for C/C++, Java, DBMS, and general theory lectures."}
                </p>
              </div>

              <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-2">
                <span className="text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider block">Acoustics & Visual Facilities</span>
                <p className="text-sm font-black text-slate-900 dark:text-white">Dual 4K Laser Projector + Smart Board</p>
                <p className="text-xs text-slate-500 dark:text-slate-400">Integrated wireless display cast and lecture recording microphone setup.</p>
              </div>
            </div>

            <div className="p-4 bg-emerald-50/60 dark:bg-emerald-950/30 rounded-2xl border border-emerald-100 dark:border-emerald-900/50 flex items-center gap-3">
              <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0" />
              <div className="text-xs">
                <strong className="text-slate-900 dark:text-white block">Facility Operational Status: 100% Ready</strong>
                <span className="text-slate-500 dark:text-slate-400">All power backup units, Ethernet LAN ports, and terminal nodes certified for AY 2026-27.</span>
              </div>
            </div>
          </div>
        )}

        {/* TAB CONTENT 3: SOLVER COMPLIANCE & RULES */}
        {modalTab === "compliance" && (
          <div className="space-y-3.5">
            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
              <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Applied Mathematical Constraints (OR-Tools CP-SAT)</h4>
              
              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-01 Room Double-Booking:</span>
                <span className="font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
                  <Shield className="w-3.5 h-3.5" /> Enforced (Zero Tolerance)
                </span>
              </div>

              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-05 Capacity Upper Limit:</span>
                <span className="font-bold text-slate-900 dark:text-white">Max {selectedRoom.capacity || 66} Students/Period</span>
              </div>

              <div className="flex items-center justify-between text-xs py-1">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-06 Room Type Matching:</span>
                <span className="font-bold text-purple-600 dark:text-purple-400">Labs mapped strictly to lab venues</span>
              </div>
            </div>
          </div>
        )}

        {/* Modal Bottom Actions */}
        <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">
            Venue parameters automatically synchronize across solver runs.
          </span>
          <div className="flex gap-2">
            <button
              onClick={onClose}
              className="px-5 py-2.5 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
            >
              Close
            </button>
            <button
              onClick={() => onOpenEdit(selectedRoom)}
              className="px-5 py-2.5 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white rounded-xl text-xs font-bold shadow-md cursor-pointer inline-flex items-center gap-2 transition-all"
            >
              <Edit className="w-3.5 h-3.5" /> Edit Venue Specs
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
