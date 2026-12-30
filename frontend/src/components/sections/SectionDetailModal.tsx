"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Users,
  Layers,
  ChevronLeft,
  ChevronRight,
  Copy,
  Check,
  Edit,
  X,
  AlertCircle,
  CheckCircle2,
  Loader2
} from "lucide-react";
import { PeriodConfigSlot, Section } from "@/lib/types";
import { PeriodCalendarSnapshot, periodConfigsFromHistoricalSnapshot } from "@/lib/historicalCalendar";
import { useFocusTrap } from "@/hooks/useFocusTrap";

interface SectionDetailModalProps {
  selectedSection: Section | null;
  activeVersionLabel?: string;
  sectionSchedule: any[];
  calendarSnapshot?: PeriodCalendarSnapshot | null;
  calendarStatus?: 'loading' | 'VERIFIED' | 'UNAVAILABLE_LEGACY' | 'UNVERIFIED' | 'ERROR';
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

const DAY_ORDER = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];

function calendarShiftKeys(snapshot: PeriodCalendarSnapshot): string[] {
  if (snapshot.schema_version === 2 && snapshot.shift_calendars) return Object.keys(snapshot.shift_calendars);
  return snapshot.shift_code ? [snapshot.shift_code] : [];
}

function resolveSectionShift(snapshot: PeriodCalendarSnapshot, schedule: any[]): string | undefined {
  const shifts = calendarShiftKeys(snapshot);
  if (shifts.length === 1) return shifts[0];
  const explicit = Array.from(new Set(schedule.map((entry) => String(entry.shift_code || entry.shift_id || '').trim().toUpperCase()).filter(Boolean)));
  if (explicit.length === 1 && shifts.includes(explicit[0])) return explicit[0];
  if (explicit.length > 1) return undefined;
  const slotIds = new Set(schedule.map((entry) => Number(entry.time_slot_id)).filter((id) => Number.isInteger(id) && id > 0));
  if (slotIds.size === 0) return undefined;
  const matches = shifts.filter((shift) => {
    const teaching = snapshot.schema_version === 2
      ? snapshot.shift_calendars?.[shift]?.teaching_slots
      : snapshot.teaching_slots;
    return Array.isArray(teaching) && teaching.some((slot) => slotIds.has(Number(slot.id)));
  });
  return matches.length === 1 ? matches[0] : undefined;
}

function formatTime(value?: string | null): string | null {
  if (!value) return null;
  const match = value.match(/^(\d{1,2}:\d{2})/);
  return match?.[1] || null;
}

function formatTimeRange(slot?: Pick<PeriodConfigSlot, 'start_time' | 'end_time'> | null): string | null {
  if (!slot) return null;
  const start = formatTime(slot.start_time);
  const end = formatTime(slot.end_time);
  return start && end ? `${start}–${end}` : null;
}

export const SectionDetailModal: React.FC<SectionDetailModalProps> = ({
  selectedSection,
  activeVersionLabel,
  sectionSchedule,
  calendarSnapshot = null,
  calendarStatus = 'UNAVAILABLE_LEGACY',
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

  useEffect(() => {
    setSelectedSlotDetails(null);
  }, [selectedSection?.id, activeVersionLabel]);

  const dialogRef = useFocusTrap<HTMLDivElement>(Boolean(selectedSection), onClose);
  const effectiveCalendar = useMemo(() => {
    if (calendarStatus !== 'VERIFIED' || !calendarSnapshot) return null;
    const shift = resolveSectionShift(calendarSnapshot, sectionSchedule);
    if (!shift) return null;
    const resolved = periodConfigsFromHistoricalSnapshot(calendarSnapshot, shift, selectedSection?.academic_year_id);
    if (!resolved) return null;
    const teachingRows = resolved.rows.filter((row) => !row.is_blocked && Number(row.period) > 0);
    if (teachingRows.length === 0) return null;
    const days = Array.from(new Set(teachingRows.map((row) => row.day.toUpperCase()))).sort((a, b) => {
      const ai = DAY_ORDER.indexOf(a);
      const bi = DAY_ORDER.indexOf(b);
      return (ai < 0 ? DAY_ORDER.length : ai) - (bi < 0 ? DAY_ORDER.length : bi) || a.localeCompare(b);
    });
    const slotsByDay = new Map<string, PeriodConfigSlot[]>();
    for (const day of days) {
      slotsByDay.set(day, teachingRows.filter((row) => row.day.toUpperCase() === day).sort((a, b) => a.period - b.period));
    }
    return { shiftId: resolved.shiftId, days, slotsByDay, capacity: teachingRows.length };
  }, [calendarSnapshot, calendarStatus, sectionSchedule, selectedSection?.academic_year_id]);

  const scheduledPeriodCount = useMemo(() => {
    const occupied = new Set<string>();
    for (const entry of sectionSchedule) {
      const startPeriod = Number(entry.period);
      const day = String(entry.day || '').trim().toUpperCase();
      if (!day || !Number.isInteger(startPeriod) || startPeriod <= 0) continue;
      const rawSpan = Number(entry.span_periods || entry.duration_periods || entry.span || 1);
      const span = Number.isFinite(rawSpan) && rawSpan > 0 ? Math.floor(rawSpan) : 1;
      for (let offset = 0; offset < span; offset += 1) occupied.add(`${day}-${startPeriod + offset}`);
    }
    return occupied.size;
  }, [sectionSchedule]);

  const overlapCount = useMemo(() => {
    const counts = new Map<string, number>();
    for (const entry of sectionSchedule) {
      const startPeriod = Number(entry.period);
      if (!Number.isInteger(startPeriod) || startPeriod <= 0) continue;
      const rawSpan = Number(entry.span_periods || entry.duration_periods || entry.span || 1);
      const span = Number.isFinite(rawSpan) && rawSpan > 0 ? Math.floor(rawSpan) : 1;
      const day = String(entry.day || '').trim().toUpperCase();
      for (let offset = 0; offset < span; offset += 1) {
        const key = `${day}-${startPeriod + offset}`;
        counts.set(key, (counts.get(key) || 0) + 1);
      }
    }
    return Array.from(counts.values()).filter((count) => count > 1).length;
  }, [sectionSchedule]);

  if (!selectedSection) return null;

  const handleTabKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    const tabs = ["schedule", "quotas", "compliance"] as const;
    const currentIndex = tabs.indexOf(modalTab);
    const nextIndex = event.key === "ArrowRight" ? (currentIndex + 1) % tabs.length
      : event.key === "ArrowLeft" ? (currentIndex - 1 + tabs.length) % tabs.length
        : event.key === "Home" ? 0
          : event.key === "End" ? tabs.length - 1 : -1;
    if (nextIndex < 0) return;
    event.preventDefault();
    const nextTab = tabs[nextIndex];
    setModalTab(nextTab);
    document.getElementById(`section-dossier-tab-${nextTab}`)?.focus();
  };

  const handleCopySchedule = async () => {
    const yearLabel = selectedSection.year_level == null ? 'Year not recorded' : `Year ${selectedSection.year_level}`;
    const programLabel = selectedSection.branch?.trim() || 'Program not recorded';
    const text = `Section ${selectedSection.name} Timetable - ${programLabel} (${yearLabel}) [${activeVersionLabel || 'Active Schedule'}]\n` +
      `Total Scheduled Periods: ${scheduledPeriodCount}\n` +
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
      if (String(s.day || '').toUpperCase() !== day) return false;
      const startP = Number(s.period);
      const span = Number((s as any).span_periods || (s as any).duration_periods || (s as any).span || 1);
      return period >= startP && period < startP + span;
    });
  };

  const calendarUnavailableMessage = calendarStatus === 'loading'
    ? 'Loading the saved timetable calendar…'
    : calendarStatus === 'ERROR'
      ? 'The saved calendar could not be checked. Free periods are not inferred.'
      : calendarStatus === 'UNVERIFIED'
        ? 'This version’s calendar did not pass verification. Free periods are not inferred.'
        : calendarStatus === 'UNAVAILABLE_LEGACY'
          ? 'This version has no verified calendar snapshot. Free periods are not inferred.'
          : calendarSnapshot && calendarShiftKeys(calendarSnapshot).length > 1
            ? 'This version has multiple shifts and this section’s shift could not be identified. Free periods are not inferred.'
            : 'A verified teaching calendar is unavailable for this version. Free periods are not inferred.';

  const programLabel = selectedSection.branch?.trim() || 'Program not recorded';


  return (
    <div 
      onClick={onClose}
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200 motion-reduce:animate-none"
    >
      <div 
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="section-detail-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-4xl bg-white dark:bg-[#0f1011] rounded-2xl shadow-2xl border border-[#e3e8ee] dark:border-[#23252a] p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 motion-reduce:animate-none my-auto max-h-[90vh] overflow-y-auto overscroll-contain focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
      >
        {/* Modal Header Bar with Prev/Next Navigator & Prominent Edit Button */}
        <div className="flex flex-col lg:flex-row justify-between items-start lg:items-center gap-4 pb-5 border-b border-[#e3e8ee] dark:border-[#23252a]">
          <div className="flex items-center gap-3.5 min-w-0">
            <div className="w-11 h-11 rounded-xl bg-[#533afd] flex items-center justify-center text-white font-bold text-base shrink-0">
              <Users className="w-5 h-5" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs text-[#533afd] dark:text-indigo-300 font-bold bg-indigo-50/70 dark:bg-indigo-950/60 px-2.5 py-0.5 rounded-md border border-indigo-200/80 dark:border-indigo-800/70 font-mono whitespace-nowrap">
                  {selectedSection.name}
                </span>
                <span className="text-xs text-[#475569] dark:text-[#8a8f98] font-medium whitespace-nowrap">
                  {selectedSection.year_level == null ? "Year n/a" : `Year ${selectedSection.year_level}`}{activeVersionLabel ? ` · ${activeVersionLabel}` : ""}
                </span>
              </div>
              <h2 id="section-detail-title" className="text-xl font-bold text-[#0d253d] dark:text-[#f7f8f8] mt-1 truncate">
                {selectedSection.name}
              </h2>
              <p className="text-xs text-[#475569] dark:text-[#8a8f98]">
                {selectedSection.strength == null ? "Student count not recorded" : `${selectedSection.strength} students`}
                {selectedSection.branch?.trim() ? ` · ${programLabel}` : ""}
              </p>
            </div>
          </div>

          {/* Action Buttons in Modal Header */}
          <div className="flex items-center gap-2 w-full lg:w-auto justify-between lg:justify-end shrink-0">
            {/* Fast Section Switcher */}
            <div className="flex items-center bg-[#f6f9fc] dark:bg-[#141516] rounded-xl p-1 border border-[#e3e8ee] dark:border-[#23252a]">
              <button
                type="button"
                disabled={currentModalIndex <= 0}
                onClick={onPrevSection}
                aria-label="Previous section"
                className="p-1.5 rounded-lg hover:bg-white dark:hover:bg-[#18191a] text-[#475569] dark:text-[#8a8f98] disabled:opacity-30 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                title="Previous Section"
              >
                <ChevronLeft className="w-4 h-4" aria-hidden="true" />
              </button>
              <span className="px-2 text-[10px] font-bold tabular-nums text-[#475569] dark:text-[#8a8f98]">
                {currentModalIndex + 1}/{totalSections}
              </span>
              <button
                type="button"
                disabled={currentModalIndex >= totalSections - 1}
                onClick={onNextSection}
                aria-label="Next section"
                className="p-1.5 rounded-lg hover:bg-white dark:hover:bg-[#18191a] text-[#475569] dark:text-[#8a8f98] disabled:opacity-30 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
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

            {selectedSection.id != null && (
              <Link
                href={`/configure?tab=assignments&section_id=${selectedSection.id}`}
                className="it-button whitespace-nowrap shrink-0"
              >
                <Layers className="w-3.5 h-3.5 shrink-0" aria-hidden="true" /> Assignments
              </Link>
            )}

            {/* Prominent Edit Profile Button */}
            <button
              onClick={() => onOpenEdit(selectedSection)}
              className="it-button it-button-primary whitespace-nowrap shrink-0"
            >
              <Edit className="w-3.5 h-3.5 shrink-0" aria-hidden="true" /> Edit Section
            </button>

            <button
              type="button"
              onClick={onClose}
              aria-label="Close section details"
              className="p-2 text-[#475569] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8] rounded-xl hover:bg-[#f6f9fc] dark:hover:bg-[#141516] transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
            >
              <X className="w-5 h-5" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Quick Section Specs Strip */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#475569] dark:text-[#8a8f98] font-bold uppercase">Cohort Strength</span>
            <p className="text-lg font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{selectedSection.strength == null ? 'Not recorded' : `${selectedSection.strength} Students`}</p>
          </div>
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#475569] dark:text-[#8a8f98] font-bold uppercase">Year Cohort</span>
            <p className="text-lg font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{selectedSection.year_level == null ? 'Not recorded' : `Year ${selectedSection.year_level}`}</p>
          </div>
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#475569] dark:text-[#8a8f98] font-bold uppercase">Scheduled Load</span>
            <p className="text-lg font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">
              {scheduledPeriodCount} {effectiveCalendar ? `/ ${effectiveCalendar.capacity} available periods` : 'scheduled periods'}
            </p>
          </div>
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#475569] dark:text-[#8a8f98] font-bold uppercase">Section overlap check</span>
            <p className={`text-lg font-bold flex items-center gap-1.5 ${
              loadingSchedule || scheduleError ? 'text-[#475569] dark:text-[#8a8f98]' : overlapCount > 0 ? 'text-red-700 dark:text-red-400' : 'text-emerald-700 dark:text-emerald-400'
            }`}>
              {overlapCount > 0 ? <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" /> : <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />}
              {loadingSchedule || scheduleError ? 'Not evaluated' : `${overlapCount} overlap(s)`}
            </p>
            <p className="mt-1 text-[10px] leading-4 text-[#475569] dark:text-[#8a8f98]">Local section check; not a full solver validation.</p>
          </div>
        </div>

        {/* Internal Modal Navigation Tabs */}
        <div role="tablist" aria-label="Section dossier sections" className="flex flex-wrap border-b border-slate-200 dark:border-slate-800 gap-x-6 gap-y-2 text-xs font-bold">
          <button
            type="button"
            role="tab"
            id="section-dossier-tab-schedule"
            aria-controls="section-dossier-panel-schedule"
            tabIndex={modalTab === "schedule" ? 0 : -1}
            aria-selected={modalTab === "schedule"}
            onKeyDown={handleTabKeyDown}
            onClick={() => setModalTab("schedule")}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 ${
              modalTab === "schedule"
                ? "border-b-2 border-amber-700 text-amber-700 dark:text-amber-300"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
            }`}
          >
            Timetable ({sectionSchedule.length} entries)
          </button>
          <button
            type="button"
            role="tab"
            id="section-dossier-tab-quotas"
            aria-controls="section-dossier-panel-quotas"
            tabIndex={modalTab === "quotas" ? 0 : -1}
            aria-selected={modalTab === "quotas"}
            onKeyDown={handleTabKeyDown}
            onClick={() => setModalTab("quotas")}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 ${
              modalTab === "quotas"
                ? "border-b-2 border-amber-700 text-amber-700 dark:text-amber-300"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
            }`}
          >
            Quota policy
          </button>
          <button
            type="button"
            role="tab"
            id="section-dossier-tab-compliance"
            aria-controls="section-dossier-panel-compliance"
            tabIndex={modalTab === "compliance" ? 0 : -1}
            aria-selected={modalTab === "compliance"}
            onKeyDown={handleTabKeyDown}
            onClick={() => setModalTab("compliance")}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 ${
              modalTab === "compliance"
                ? "border-b-2 border-amber-700 text-amber-700 dark:text-amber-300"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
            }`}
          >
            Protected-time policy
          </button>
        </div>

        {/* TAB CONTENT 1: TIMETABLE GRID */}
        {modalTab === "schedule" && (
          <div id="section-dossier-panel-schedule" role="tabpanel" aria-labelledby="section-dossier-tab-schedule" tabIndex={0} className="space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-xs text-slate-500 dark:text-slate-400">
                Click on any class cell to inspect assigned instructor, venue, and subject details.
              </span>
              {loadingSchedule && (
                <span role="status" className="inline-flex items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
                  <Loader2 aria-hidden="true" className="w-4 h-4 text-amber-600 animate-spin motion-reduce:animate-none" />
                  Loading timetable…
                </span>
              )}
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

            {!loadingSchedule && !scheduleError && effectiveCalendar && (() => {
              const allPeriods = Array.from(
                new Set(effectiveCalendar.days.flatMap((d) => (effectiveCalendar.slotsByDay.get(d) || []).map((s) => s.period)))
              ).sort((a, b) => a - b);
              return (
              <div role="region" aria-label="Verified timetable calendar, scroll horizontally" tabIndex={0} className="overflow-x-auto rounded-2xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
                <div className="grid w-full min-w-[680px] gap-1.5 bg-slate-50 dark:bg-slate-800/60 p-3 rounded-2xl border border-slate-200 dark:border-slate-800" style={{ gridTemplateColumns: `44px repeat(${effectiveCalendar.days.length}, minmax(0, 1fr))` }}>
                  <div className="text-[10px] font-bold text-slate-500 dark:text-slate-400 uppercase flex items-center justify-center">Per</div>
                  {effectiveCalendar.days.map((day) => (
                    <div key={day} className="py-1.5 px-2 bg-slate-200/80 dark:bg-slate-700/80 rounded-lg text-center">
                      <span className="text-[11px] font-bold text-slate-800 dark:text-slate-200">{day}</span>
                    </div>
                  ))}
                  {allPeriods.map((p) => (
                    <React.Fragment key={p}>
                      <div className="flex flex-col items-center justify-center text-[10px] font-bold tabular-nums text-slate-600 dark:text-slate-300">
                        <span>P{p}</span>
                      </div>
                      {effectiveCalendar.days.map((day) => {
                        const calendarSlot = (effectiveCalendar.slotsByDay.get(day) || []).find((s) => s.period === p);
                        if (!calendarSlot) {
                          return <div key={`${day}-${p}`} className="min-h-[56px] rounded-lg bg-slate-100/70 dark:bg-slate-900/40" aria-hidden="true" />;
                        }
                        const slot = getScheduledSlot(day, p);
                        const timeRange = formatTimeRange(calendarSlot);
                        if (slot) {
                          const roomLabel = slot.room_code || slot.roomCode || slot.room || "Room";
                          const facLabel = Array.isArray(slot.faculty) ? slot.faculty.join(", ") : slot.faculty || "";
                          const tooltip = [slot.subject || `P${p}`, timeRange, roomLabel, facLabel].filter(Boolean).join(" · ");
                          return (
                            <button
                              key={`${day}-${p}`}
                              type="button"
                              onClick={() => setSelectedSlotDetails({ day, period: p, timeRange, ...slot })}
                              title={tooltip}
                              className="min-w-0 min-h-[56px] w-full py-1.5 px-2 rounded-lg bg-amber-700 hover:bg-amber-800 text-white text-left shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-400 cursor-pointer flex flex-col justify-center overflow-hidden transition-colors motion-reduce:transition-none"
                            >
                              <span className="block truncate font-semibold text-[10px] leading-tight">{slot.subject || `P${p}`}</span>
                              <span className="block truncate opacity-95 text-[9px] font-medium leading-tight mt-0.5">{roomLabel}</span>
                              {facLabel && <span className="block truncate opacity-85 text-[8.5px] leading-tight">{facLabel}</span>}
                            </button>
                          );
                        }
                        return (
                          <button
                            key={`${day}-${p}`}
                            type="button"
                            onClick={() => setSelectedSlotDetails({ day, period: p, timeRange, empty: true })}
                            aria-label={`No class scheduled in ${day} period ${p}${timeRange ? `, ${timeRange}` : ''}`}
                            className="min-h-[56px] w-full px-1 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-[10px] font-medium text-slate-600 dark:text-slate-400 hover:border-amber-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 cursor-pointer transition-colors motion-reduce:transition-none flex items-center justify-center"
                          >
                            Free
                          </button>
                        );
                      })}
                    </React.Fragment>
                  ))}
                </div>
              </div>
              );
            })()}

            {!loadingSchedule && !scheduleError && !effectiveCalendar && <div className="space-y-3">
              <p role="status" className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">{calendarUnavailableMessage}</p>
              {sectionSchedule.length === 0 ? <p className="rounded-xl border border-slate-200 bg-white px-3 py-3 text-sm text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">No scheduled entries are recorded for this section in the selected version.</p> : <ul aria-label="Recorded scheduled placements" className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white dark:divide-slate-800 dark:border-slate-800 dark:bg-slate-900">
                {sectionSchedule.slice().sort((a, b) => String(a.day || '').localeCompare(String(b.day || '')) || Number(a.period || 0) - Number(b.period || 0)).map((slot, index) => <li key={`${slot.id ?? 'entry'}-${index}`}>
                  <button type="button" onClick={() => setSelectedSlotDetails({ ...slot, day: String(slot.day || 'Day not recorded').toUpperCase(), period: Number(slot.period) || null })} className="flex w-full flex-wrap items-center justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 dark:hover:bg-slate-800">
                    <span className="font-semibold text-slate-800 dark:text-slate-100">{String(slot.day || 'Day not recorded').toUpperCase()} · {slot.period == null ? 'Period not recorded' : `P${slot.period}`} · {slot.subject || slot.course_code || 'Class'}</span>
                    <span className="text-slate-600 dark:text-slate-300">{slot.room_code || slot.roomCode || slot.room || 'Venue not recorded'} · {Array.isArray(slot.faculty) ? slot.faculty.join(', ') || 'Instructor not recorded' : slot.faculty || 'Instructor not recorded'}</span>
                  </button>
                </li>)}
              </ul>}
            </div>}

            {/* Interactive Slot Detail Inspector */}
            {selectedSlotDetails && (
              <div className="p-4 bg-amber-50/70 dark:bg-amber-950/40 rounded-2xl border border-amber-200 dark:border-amber-800/60 animate-in fade-in duration-150 motion-reduce:animate-none">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded-lg bg-amber-600 text-white text-[10px] font-bold">
                      {selectedSlotDetails.day} {selectedSlotDetails.period ? `Period ${selectedSlotDetails.period}` : ''}{selectedSlotDetails.timeRange ? ` (${selectedSlotDetails.timeRange})` : ''}
                    </span>
                    <h4 className="text-xs font-bold text-slate-900 dark:text-white">
                      {selectedSlotDetails.empty ? "No class scheduled" : `Course: ${selectedSlotDetails.subject || "Academic Session"}`}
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
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mt-2.5 text-xs">
                    <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-amber-100 dark:border-amber-900">
                      <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold block">Venue</span>
                      <span className="font-extrabold text-slate-900 dark:text-white">{selectedSlotDetails.room_code || selectedSlotDetails.roomCode || selectedSlotDetails.room || "Not recorded"}</span>
                    </div>
                    <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-amber-100 dark:border-amber-900">
                      <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold block">Course Instructor</span>
                      <span className="font-extrabold text-slate-900 dark:text-white">{Array.isArray(selectedSlotDetails.faculty) ? selectedSlotDetails.faculty.join(', ') : selectedSlotDetails.faculty || "Not recorded"}</span>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* TAB CONTENT 2: QUOTA POLICY */}
        {modalTab === "quotas" && (
          <div id="section-dossier-panel-quotas" role="tabpanel" aria-labelledby="section-dossier-tab-quotas" tabIndex={0} className="space-y-4">
            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
              <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Quota policy for this timetable version</h4>
              <p className="text-sm leading-6 text-slate-600 dark:text-slate-300">An approved, section-scoped quota policy is not available in this section detail view. No target is inferred from the year label or current schedule.</p>
            </div>
          </div>
        )}

        {/* TAB CONTENT 3: SPECIAL SLOTS */}
        {modalTab === "compliance" && (
          <div id="section-dossier-panel-compliance" role="tabpanel" aria-labelledby="section-dossier-tab-compliance" tabIndex={0} className="space-y-3.5">
            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
              <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Protected-time policy for this timetable version</h4>
              <p className="text-sm leading-6 text-slate-600 dark:text-slate-300">Verified, section-scoped protected-time rules are not available in this view. The values shown in the timetable come from the saved version calendar only.</p>
            </div>
          </div>
        )}

        {/* Modal Bottom Actions */}
        <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">
            This dossier shows stored section and timetable data; it does not certify solver validation.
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
