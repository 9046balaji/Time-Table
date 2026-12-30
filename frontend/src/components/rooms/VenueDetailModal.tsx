"use client";

import React, { useEffect, useMemo, useState } from "react";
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
import { Room, RoomScheduleEntry } from "@/lib/types";
import { useFocusTrap } from "@/hooks/useFocusTrap";

interface VenueDetailModalProps {
  selectedRoom: Room | null;
  roomSchedule: RoomScheduleEntry[];
  loadingSchedule: boolean;
  scheduleError?: string | null;
  onRetrySchedule?: () => void;
  currentModalIndex: number;
  totalRooms: number;
  onPrevRoom: () => void;
  onNextRoom: () => void;
  onClose: () => void;
  onOpenEdit: (room: Room) => void;
  activeVersionLabel?: string;
  calendarDays?: string[];
  calendarPeriods?: number[];
  periodTimes?: Record<number, string>;
}


const DEFAULT_DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"];
const DAY_ORDER = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];
const sortDaysCanonically = (days: string[]) =>
  [...new Set(days.map((d) => d.trim().toUpperCase()).filter(Boolean))].sort((a, b) => {
    const ai = DAY_ORDER.indexOf(a.slice(0, 3));
    const bi = DAY_ORDER.indexOf(b.slice(0, 3));
    return (ai === -1 ? 99 : ai) - (bi === -1 ? 99 : bi) || a.localeCompare(b);
  });
const formatVenueTypeLabel = (raw?: string | null) => {
  const cleaned = (raw || "classroom").replaceAll("_", " ").trim().toLowerCase();
  return cleaned
    .replace(/\b\w/g, (ch) => ch.toUpperCase())
    .replace(/\bGpu\b/g, "GPU")
    .replace(/\bAi\b/g, "AI")
    .replace(/\bMl\b/g, "ML")
    .replace(/\bAv\b/g, "AV");
};
const formatFloorDetail = (floor?: string | number | null) => {
  const raw = String(floor ?? "").trim();
  if (!raw) return "Floor not recorded";
  return /^\d+$/.test(raw) ? `Floor ${raw}` : `Level ${raw}`;
};
const DEFAULT_PERIODS = [1, 2, 3, 4, 5, 6, 7, 8];

const roomSessionKey = (entry: RoomScheduleEntry) => [
  entry.day.trim().toUpperCase(),
  String(entry.section || "").trim().toUpperCase(),
  String(entry.subjectCode || entry.subject_name || entry.subject || "").trim().toUpperCase(),
  String(entry.entry_type || "").trim().toUpperCase(),
].join("|");

const projectedSpan = (entry: RoomScheduleEntry, entries: RoomScheduleEntry[]) => {
  const span = Math.max(1, Number(entry.span_periods || entry.spanPeriods || 1));
  if (span <= 1) return 1;
  const sessionKey = roomSessionKey(entry);
  const hasSiblingCoordinate = entries.some((sibling) => {
    if (sibling === entry || roomSessionKey(sibling) !== sessionKey) return false;
    const offset = Number(sibling.period) - Number(entry.period);
    return offset !== 0 && Math.abs(offset) < span;
  });
  // Persisted period rows repeat span_periods as session metadata. When an
  // adjacent coordinate for this same session exists, keep this row at its
  // stored coordinate instead of expanding the repeated span again.
  return hasSiblingCoordinate ? 1 : span;
};

const projectRoomPeriodCoordinates = (entries: RoomScheduleEntry[]) => {
  const occupancy = new Map<string, number>();
  entries.forEach((entry) => {
    const span = projectedSpan(entry, entries);
    for (let offset = 0; offset < span; offset += 1) {
      const key = `${entry.day.trim().toUpperCase()}-${Number(entry.period) + offset}`;
      occupancy.set(key, (occupancy.get(key) || 0) + 1);
    }
  });
  return occupancy;
};

export const VenueDetailModal: React.FC<VenueDetailModalProps> = ({
  selectedRoom,
  roomSchedule,
  loadingSchedule,
  scheduleError = null,
  onRetrySchedule,
  currentModalIndex,
  totalRooms,
  onPrevRoom,
  onNextRoom,
  onClose,
  onOpenEdit,
  activeVersionLabel,
  calendarDays,
  calendarPeriods,
  periodTimes,
}) => {
  const [modalTab, setModalTab] = useState<"schedule" | "hardware" | "compliance">("schedule");
  const [selectedSlotDetails, setSelectedSlotDetails] = useState<(RoomScheduleEntry & { empty?: boolean }) | null>(null);
  const [copiedSchedule, setCopiedSchedule] = useState(false);
  const [copyError, setCopyError] = useState<string | null>(null);
  const dialogRef = useFocusTrap<HTMLDivElement>(Boolean(selectedRoom), onClose);
  const detailTabs = ["schedule", "hardware", "compliance"] as const;
  const handleTabKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>, currentTab: typeof detailTabs[number]) => {
    const currentIndex = detailTabs.indexOf(currentTab);
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") nextIndex = (currentIndex + 1) % detailTabs.length;
    if (event.key === "ArrowLeft") nextIndex = (currentIndex - 1 + detailTabs.length) % detailTabs.length;
    if (event.key === "Home") nextIndex = 0;
    if (event.key === "End") nextIndex = detailTabs.length - 1;
    if (nextIndex === null) return;
    event.preventDefault();
    setModalTab(detailTabs[nextIndex]);
    event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[nextIndex]?.focus();
  };

  useEffect(() => {
    setModalTab("schedule");
    setSelectedSlotDetails(null);
    setCopyError(null);
  }, [selectedRoom?.id]);

  const activeDays = useMemo(() => {
    if (calendarDays && calendarDays.length > 0) return sortDaysCanonically(calendarDays);
    const seen = roomSchedule.map((s) => String(s.day || "").trim().toUpperCase()).filter(Boolean);
    if (seen.length === 0) return DEFAULT_DAYS;
    return sortDaysCanonically([...DEFAULT_DAYS, ...seen]);
  }, [calendarDays, roomSchedule]);
  const activePeriods = useMemo(() => {
    if (calendarPeriods && calendarPeriods.length > 0) return [...calendarPeriods].sort((a, b) => a - b);
    const maxObserved = roomSchedule.reduce((max, s) => Math.max(max, Number(s.period) || 0), 0);
    if (maxObserved <= DEFAULT_PERIODS.length) return DEFAULT_PERIODS;
    return Array.from({ length: maxObserved }, (_, i) => i + 1);
  }, [calendarPeriods, roomSchedule]);
  const totalWeeklySlots = activeDays.length * activePeriods.length;

  const roomOccupancy = useMemo(() => projectRoomPeriodCoordinates(roomSchedule), [roomSchedule]);
  const occupiedPeriods = roomOccupancy.size;
  const overlapCount = Array.from(roomOccupancy.values()).filter((count) => count > 1).length;

  if (!selectedRoom) return null;

  const handleCopySchedule = async () => {
    const text = `Venue Schedule - Room ${selectedRoom.code} (${(selectedRoom.room_type || "UNSPECIFIED").toUpperCase()}) [${activeVersionLabel || 'Active Schedule'}]\n` +
      `Total Occupied Periods: ${occupiedPeriods}/${totalWeeklySlots} (${roomSchedule.length} sessions)\n` +

      roomSchedule.map(s => `${s.day} P${s.period}: ${s.subject} (${s.section || 'Cohort'}) - ${Array.isArray(s.faculty) ? s.faculty.join(', ') : s.faculty || 'Faculty'}`).join('\n');
    try {
      await navigator.clipboard.writeText(text);
      setCopyError(null);
      setCopiedSchedule(true);
      setTimeout(() => setCopiedSchedule(false), 2000);
    } catch {
      setCopyError("Clipboard access was denied. Use the timetable export instead.");
    }
  };

  const getScheduledSlot = (day: string, period: number) => {
    return roomSchedule.find((entry) => {
      if (entry.day.toUpperCase() !== day) return false;
      const start = Number(entry.period);
      const span = projectedSpan(entry, roomSchedule);
      return period >= start && period < start + span;
    });
  };

  return (
    <div 
      onClick={onClose}
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-3 sm:p-6 animate-in fade-in duration-200 motion-reduce:animate-none"
    >
      <div 
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="venue-detail-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-4xl bg-white dark:bg-[#0f1011] rounded-2xl shadow-2xl border border-[#e3e8ee] dark:border-[#23252a] p-4 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 motion-reduce:animate-none my-auto max-h-[90vh] overflow-y-auto overscroll-contain focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
      >
        {/* Modal Header Bar with Prev/Next Navigator & Prominent Edit Button */}
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 pb-5 border-b border-[#e3e8ee] dark:border-[#23252a]">
          <div className="flex items-center gap-3.5">
            <div className="w-12 h-12 rounded-xl bg-[#533afd] flex items-center justify-center text-white font-bold text-base shrink-0">
              <Building2 className="w-6 h-6" aria-hidden="true" />
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs text-[#533afd] dark:text-indigo-300 font-bold bg-indigo-50/70 dark:bg-indigo-950/60 px-2.5 py-0.5 rounded-lg border border-indigo-200/80 dark:border-indigo-800/70 font-mono whitespace-nowrap">
                  ROOM {selectedRoom.code}
                </span>
                <span className="text-xs text-[#475569] dark:text-[#8a8f98] font-semibold whitespace-nowrap">
                  {formatVenueTypeLabel(selectedRoom.room_type || selectedRoom.type)}
                </span>
              </div>
              <h2 id="venue-detail-title" className="text-xl sm:text-2xl font-bold text-[#0d253d] dark:text-[#f7f8f8] mt-1">
                Venue {selectedRoom.code}
              </h2>
              <p className="text-xs text-[#475569] dark:text-[#8a8f98]">
                {selectedRoom.block || "Block not recorded"} · {formatFloorDetail(selectedRoom.floor)}
              </p>
            </div>
          </div>

          {/* Action Buttons in Modal Header */}
          <div className="flex items-center gap-2 w-full sm:w-auto justify-between sm:justify-end">
            {/* Fast Venue Switcher */}
            <div className="flex items-center bg-[#f6f9fc] dark:bg-[#141516] rounded-xl p-1 border border-[#e3e8ee] dark:border-[#23252a]">
              <button
                type="button"
                disabled={currentModalIndex <= 0}
                onClick={onPrevRoom}
                aria-label="Previous venue"
                className="p-1.5 rounded-lg hover:bg-white dark:hover:bg-[#18191a] text-[#475569] dark:text-[#8a8f98] disabled:opacity-30 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                title="Previous Venue"
              >
                <ChevronLeft className="w-4 h-4" aria-hidden="true" />
              </button>
              <span className="px-2 text-[10px] font-bold tabular-nums text-[#475569] dark:text-[#8a8f98]">
                {currentModalIndex + 1}/{totalRooms}
              </span>
              <button
                type="button"
                disabled={currentModalIndex >= totalRooms - 1}
                onClick={onNextRoom}
                aria-label="Next venue"
                className="p-1.5 rounded-lg hover:bg-white dark:hover:bg-[#18191a] text-[#475569] dark:text-[#8a8f98] disabled:opacity-30 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                title="Next Venue"
              >
                <ChevronRight className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            <button
              type="button"
              onClick={() => void handleCopySchedule()}
              aria-label="Copy weekly venue schedule"
              className="p-2.5 bg-[#f6f9fc] dark:bg-[#141516] hover:bg-[#eef2f7] dark:hover:bg-[#18191a] text-[#0d253d] dark:text-[#f7f8f8] border border-[#e3e8ee] dark:border-[#23252a] rounded-xl text-xs font-bold transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
              title="Copy Weekly Schedule"
            >
              {copiedSchedule ? <Check className="w-4 h-4 text-emerald-500" aria-hidden="true" /> : <Copy className="w-4 h-4" aria-hidden="true" />}
            </button>

            {/* Prominent Edit Profile Button */}
            <button
              onClick={() => onOpenEdit(selectedRoom)}
              className="it-button it-button-primary whitespace-nowrap shrink-0"
            >
              <Edit className="w-3.5 h-3.5 shrink-0" aria-hidden="true" /> Edit Venue Specs
            </button>

            <button
              type="button"
              onClick={onClose}
              aria-label="Close venue details"
              className="p-2 text-[#475569] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8] rounded-xl hover:bg-[#f6f9fc] dark:hover:bg-[#141516] transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
            >
              <X className="w-5 h-5" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Quick Venue Specs Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#475569] dark:text-[#8a8f98] font-bold uppercase">Seating Capacity</span>
            <p className="text-lg font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{selectedRoom.capacity} Students</p>
          </div>
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#475569] dark:text-[#8a8f98] font-bold uppercase tracking-wide">Venue Type</span>
            <p className="text-lg font-bold text-[#0d253d] dark:text-[#f7f8f8]">
              {formatVenueTypeLabel(selectedRoom.room_type || selectedRoom.type)}
            </p>
          </div>
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#475569] dark:text-[#8a8f98] font-bold uppercase tracking-wide">Occupancy Load</span>
            <p className="text-lg font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">
              {scheduleError ? "Not evaluated" : loadingSchedule ? "Loading…" : `${occupiedPeriods} / ${totalWeeklySlots} periods`}
            </p>
          </div>
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#475569] dark:text-[#8a8f98] font-bold uppercase tracking-wide whitespace-nowrap">Overlap Check (HC-01)</span>
            <p className={`text-lg font-bold flex items-center gap-1 ${overlapCount > 0 ? "text-red-700 dark:text-red-400" : scheduleError || loadingSchedule ? "text-[#475569] dark:text-[#8a8f98]" : "text-emerald-700 dark:text-emerald-400"}`}>
              <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" /> {scheduleError ? "Not evaluated" : loadingSchedule ? "Loading…" : overlapCount > 0 ? `${overlapCount} overlap(s)` : "No overlaps"}
            </p>
          </div>
        </div>

        {/* Internal Modal Navigation Tabs */}
        <div role="tablist" aria-label="Venue detail sections" className="flex overflow-x-auto border-b border-slate-200 dark:border-slate-800 gap-6 text-xs font-bold">
          <button
            id="venue-tab-schedule"
            onClick={() => setModalTab("schedule")}
            role="tab"
            aria-selected={modalTab === "schedule"}
            aria-controls="venue-panel-schedule"
            tabIndex={modalTab === "schedule" ? 0 : -1}
            onKeyDown={(event) => handleTabKeyDown(event, "schedule")}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              modalTab === "schedule"
                ? "border-b-2 border-emerald-700 text-emerald-700 dark:text-emerald-400"
                : "text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Weekly Occupancy Matrix ({scheduleError ? "Not evaluated" : loadingSchedule ? "Loading…" : `${occupiedPeriods} periods`})
          </button>
          <button
            id="venue-tab-hardware"
            onClick={() => setModalTab("hardware")}
            role="tab"
            aria-selected={modalTab === "hardware"}
            aria-controls="venue-panel-hardware"
            tabIndex={modalTab === "hardware" ? 0 : -1}
            onKeyDown={(event) => handleTabKeyDown(event, "hardware")}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              modalTab === "hardware"
                ? "border-b-2 border-emerald-700 text-emerald-700 dark:text-emerald-400"
                : "text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Hardware & Rig Infrastructure
          </button>
          <button
            id="venue-tab-compliance"
            onClick={() => setModalTab("compliance")}
            role="tab"
            aria-selected={modalTab === "compliance"}
            aria-controls="venue-panel-compliance"
            tabIndex={modalTab === "compliance" ? 0 : -1}
            onKeyDown={(event) => handleTabKeyDown(event, "compliance")}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              modalTab === "compliance"
                ? "border-b-2 border-emerald-700 text-emerald-700 dark:text-emerald-400"
                : "text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-slate-200"
            }`}
          >
            Solver Rules & Capacity Quotas
          </button>
        </div>

        {/* TAB CONTENT 1: WEEKLY OCCUPANCY SCHEDULE */}
        <div id="venue-panel-schedule" role="tabpanel" aria-labelledby="venue-tab-schedule" tabIndex={0} hidden={modalTab !== "schedule"} className="space-y-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
            <div className="flex items-center justify-between">
              <span className="text-xs text-slate-500 dark:text-slate-400">
                Click on any occupied period slot to inspect cohort, course details, and instructor assignment.
              </span>
              {loadingSchedule && <Loader2 className="w-4 h-4 text-emerald-600 animate-spin motion-reduce:animate-none" />}
            </div>

            {scheduleError && (
              <div role="alert" className="flex items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
                <span>{scheduleError}</span>
                {onRetrySchedule && <button onClick={onRetrySchedule} className="rounded-lg bg-red-600 px-3 py-1.5 font-bold text-white">Retry</button>}
              </div>
            )}
            {copyError && <p role="alert" className="text-xs font-semibold text-red-600 dark:text-red-400">{copyError}</p>}

            {loadingSchedule && !scheduleError && <p role="status" className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">Loading this venue’s schedule…</p>}
            {!loadingSchedule && !scheduleError && <div role="region" tabIndex={0} className="overflow-x-auto rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]" aria-label="Weekly occupancy matrix; scroll horizontally to view all days">
            <div className="grid min-w-[680px] gap-1.5 bg-slate-50 dark:bg-slate-800/60 p-3 rounded-2xl border border-slate-200 dark:border-slate-800" style={{ gridTemplateColumns: `44px repeat(${Math.max(1, activeDays.length)}, minmax(0, 1fr))` }}>
              <div className="text-[10px] font-bold text-slate-500 dark:text-slate-400 uppercase flex items-center justify-center">Per</div>
              {activeDays.map((day) => (
                <div key={day} className="py-1.5 px-2 bg-slate-200/80 dark:bg-slate-700/80 rounded-lg text-center">
                  <span className="text-[11px] font-bold text-slate-800 dark:text-slate-200">{day}</span>
                </div>
              ))}
              {activePeriods.map((p) => (
                <React.Fragment key={p}>
                  <div className="flex flex-col items-center justify-center text-[10px] font-bold tabular-nums text-slate-600 dark:text-slate-300">
                    <span>P{p}</span>
                    {periodTimes?.[p] && <span className="text-[8px] font-normal text-slate-500 dark:text-slate-400">{periodTimes[p].split('-')[0]}</span>}
                  </div>
                  {activeDays.map((day) => {
                    const slot = getScheduledSlot(day, p);
                    if (slot) {
                      const facLabel = Array.isArray(slot.faculty) ? slot.faculty.join(", ") : slot.faculty || "";
                      const tooltip = [slot.subject || `P${p}`, slot.section, facLabel].filter(Boolean).join(" · ");
                      return (
                        <button
                          type="button"
                          key={`${day}-${p}`}
                          onClick={() => setSelectedSlotDetails({ ...slot, day, period: p })}
                          title={tooltip}
                          className="min-w-0 min-h-[54px] w-full py-1.5 px-2 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-left shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer flex flex-col justify-center overflow-hidden transition-colors motion-reduce:transition-none"
                        >
                          <span className="block truncate font-semibold text-[10px] leading-tight">{slot.subject || `P${p}`}</span>
                          {slot.section && <span className="block truncate opacity-95 text-[9px] font-medium leading-tight mt-0.5">{slot.section}</span>}
                          {facLabel && <span className="block truncate opacity-85 text-[8.5px] leading-tight">{facLabel}</span>}
                        </button>
                      );
                    }

                    return (
                      <button
                        type="button"
                        key={`${day}-${p}`}
                        onClick={() => setSelectedSlotDetails({ day, period: p, empty: true })}
                        className="min-h-[54px] w-full px-1 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-[10px] font-medium text-slate-600 dark:text-slate-400 hover:border-emerald-600 cursor-pointer transition-colors motion-reduce:transition-none flex items-center justify-center"
                      >
                        Free
                      </button>
                    );
                  })}
                </React.Fragment>
              ))}
            </div>
            </div>}

            {/* Interactive Slot Inspector Detail Card */}
            {!scheduleError && selectedSlotDetails && (
              <div className="p-4 bg-emerald-50/70 dark:bg-emerald-950/40 rounded-2xl border border-emerald-200 dark:border-emerald-800/60 animate-in fade-in duration-150 motion-reduce:animate-none">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded-lg bg-emerald-700 text-white text-[10px] font-bold">
                      {selectedSlotDetails.day} Period {selectedSlotDetails.period}{periodTimes?.[selectedSlotDetails.period] ? ` (${periodTimes[selectedSlotDetails.period]})` : ""}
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
                      <span className={overlapCount > 0 ? "font-bold text-red-700" : "font-bold text-emerald-700"}>
                        {overlapCount > 0 ? "Overlap detected in loaded schedule" : "No overlap detected in loaded schedule"}
                      </span>
                    </div>
                  </div>
                )}
              </div>
            )}
        </div>

        {/* TAB CONTENT 2: HARDWARE & INFRASTRUCTURE */}
        <div id="venue-panel-hardware" role="tabpanel" aria-labelledby="venue-tab-hardware" tabIndex={0} hidden={modalTab !== "hardware"} className="space-y-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-2">
                <span className="text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider block">Compute Rig Type</span>
                <p className="text-sm font-black text-slate-900 dark:text-white">
                  {selectedRoom.gpu_capable ? "GPU-capable venue" : "No GPU capability recorded"}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  This value comes from the venue master record and is used by solver room matching.
                </p>
              </div>

              <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-2">
                <span className="text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider block">Acoustics & Visual Facilities</span>
                <p className="text-sm font-black text-slate-900 dark:text-white">Not recorded</p>
                <p className="text-xs text-slate-500 dark:text-slate-400">Projector, smart-board, network, power and accessibility equipment require an authoritative facilities inventory.</p>
              </div>
            </div>

            <div className={`p-4 rounded-2xl border flex items-center gap-3 ${selectedRoom.is_available === false ? "bg-amber-50 dark:bg-amber-950/30 border-amber-200 dark:border-amber-900" : "bg-emerald-50/60 dark:bg-emerald-950/30 border-emerald-100 dark:border-emerald-900/50"}`}>
              <CheckCircle2 className={`w-5 h-5 shrink-0 ${selectedRoom.is_available === false ? "text-amber-600" : "text-emerald-600"}`} />
              <div className="text-xs">
                <strong className="text-slate-900 dark:text-white block">{selectedRoom.is_available === false ? "Unavailable for new schedules" : "Available for scheduling"}</strong>
                <span className="text-slate-500 dark:text-slate-400">No inspection or equipment certification record is currently stored.</span>
              </div>
            </div>
        </div>

        {/* TAB CONTENT 3: SOLVER COMPLIANCE & RULES */}
        <div id="venue-panel-compliance" role="tabpanel" aria-labelledby="venue-tab-compliance" tabIndex={0} hidden={modalTab !== "compliance"} className="space-y-3.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
              <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Applied Mathematical Constraints (OR-Tools CP-SAT)</h4>
              
              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-01 Room Double-Booking:</span>
                <span className="font-bold text-emerald-700 dark:text-emerald-400 flex items-center gap-1">
                  <Shield className="w-3.5 h-3.5" /> {scheduleError ? "Not evaluated" : overlapCount > 0 ? `${overlapCount} loaded overlap(s)` : "No loaded overlaps"}
                </span>
              </div>

              <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-05 Capacity Upper Limit:</span>
                <span className="font-bold text-slate-900 dark:text-white">Configured capacity: {selectedRoom.capacity} students</span>
              </div>

              <div className="flex items-center justify-between text-xs py-1">
                <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-06 Room Type Matching:</span>
                <span className="font-bold text-slate-600 dark:text-slate-300">Rule enabled; per-session evaluation not returned by this endpoint</span>
              </div>
            </div>
        </div>

        {/* Modal Bottom Actions */}
        <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">
            Saved availability, aliases, type, capacity and location are loaded into the next solver run.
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
              className="it-button it-button-primary"
            >
              <Edit className="w-3.5 h-3.5" /> Edit Venue Specs
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
