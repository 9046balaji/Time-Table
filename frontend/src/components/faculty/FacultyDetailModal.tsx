'use client';

import React from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Printer,
  Check,
  Copy,
  Edit,
  X,
  Calendar,
  BarChart3,
  BookOpen,
  Sliders,
  Loader2,
  Info,
  CheckSquare,
} from 'lucide-react';
import { Faculty, FacultyScheduleEntry } from '@/lib/types';
import { useFocusTrap } from '@/hooks/useFocusTrap';
import { facultyAvailabilityGlobalPolicy, facultyAvailabilityPolicyForScope, isFacultyAvailabilityEnvelope, type FacultyAvailabilityValue } from './facultyAvailabilityScope';

const DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
const AVAILABILITY_DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];
const PERIODS = [1, 2, 3, 4, 5, 6, 7, 8];

function formatAvailabilityForDay(availability: Faculty['availability'], day: string, scopeId = 'global'): string {
  const value = availability as FacultyAvailabilityValue | null | undefined;
  const policy = (scopeId === 'global' ? facultyAvailabilityGlobalPolicy(value) : facultyAvailabilityPolicyForScope(value, scopeId))[day];
  if (Array.isArray(policy)) return policy.length ? policy.map((period) => `P${period}`).join(', ') : 'Unavailable';
  if (!policy || typeof policy !== 'object') return 'All periods available';
  return Object.entries(policy)
    .map(([period, status]) => `P${period} ${String(status).toLowerCase()}`)
    .join(', ') || 'All periods available';
}

const PERIOD_TIMINGS: Record<number, { label: string; time: string; type: string }> = {
  1: { label: 'Period 1', time: '08:15 – 09:05', type: 'CORE' },
  2: { label: 'Period 2', time: '09:05 – 09:55', type: 'CORE' },
  3: { label: 'Period 3', time: '10:10 – 11:00', type: 'THEORY' },
  4: { label: 'Period 4', time: '11:00 – 11:50', type: 'THEORY' },
  5: { label: 'Period 5', time: '11:50 – 12:40', type: 'THEORY' },
  6: { label: 'Period 6', time: '01:40 – 02:30', type: 'PRACTICAL' },
  7: { label: 'Period 7', time: '02:30 – 03:20', type: 'PRACTICAL' },
  8: { label: 'Period 8', time: '03:20 – 04:05', type: 'EXTENDED' },
};

interface FacultyDetailModalProps {
  selectedFaculty: Faculty | null;
  selectedFacultyIndex: number | null;
  filteredFacultyLength: number;
  onClose: () => void;
  onPrevFaculty: () => void;
  onNextFaculty: () => void;
  onOpenEditModal: (faculty: Faculty) => void;
  activeModalTab: 'SCHEDULE' | 'ANALYTICS' | 'COURSES' | 'PREFERENCES';
  setActiveModalTab: (tab: 'SCHEDULE' | 'ANALYTICS' | 'COURSES' | 'PREFERENCES') => void;
  facultySchedule: FacultyScheduleEntry[];
  loadingSchedule: boolean;
  selectedSlotDetail: FacultyScheduleEntry | null;
  setSelectedSlotDetail: (slot: FacultyScheduleEntry | null) => void;
  onCopySchedule: () => void;
  onPrintSchedule: () => void;
  copiedToast: boolean;
  activeVersionLabel?: string;
  scheduleError?: string | null;
  onRetrySchedule?: () => void;
}

const FACULTY_MODAL_TABS = ['SCHEDULE', 'ANALYTICS', 'COURSES', 'PREFERENCES'] as const;

function handleFacultyTabKeyDown(
  event: React.KeyboardEvent<HTMLButtonElement>,
  currentTab: (typeof FACULTY_MODAL_TABS)[number],
  setActiveModalTab: FacultyDetailModalProps['setActiveModalTab'],
) {
  const currentIndex = FACULTY_MODAL_TABS.indexOf(currentTab);
  let nextIndex: number | null = null;
  if (event.key === 'ArrowRight') nextIndex = (currentIndex + 1) % FACULTY_MODAL_TABS.length;
  if (event.key === 'ArrowLeft') nextIndex = (currentIndex - 1 + FACULTY_MODAL_TABS.length) % FACULTY_MODAL_TABS.length;
  if (event.key === 'Home') nextIndex = 0;
  if (event.key === 'End') nextIndex = FACULTY_MODAL_TABS.length - 1;
  if (nextIndex === null) return;

  event.preventDefault();
  const nextTab = FACULTY_MODAL_TABS[nextIndex];
  setActiveModalTab(nextTab);
  document.getElementById(`faculty-tab-${nextTab.toLowerCase()}`)?.focus();
}

export function FacultyDetailModal({
  selectedFaculty,
  selectedFacultyIndex,
  filteredFacultyLength,
  onClose,
  onPrevFaculty,
  onNextFaculty,
  onOpenEditModal,
  activeModalTab,
  setActiveModalTab,
  facultySchedule,
  loadingSchedule,
  selectedSlotDetail,
  setSelectedSlotDetail,
  onCopySchedule,
  onPrintSchedule,
  copiedToast,
  activeVersionLabel,
  scheduleError = null,
  onRetrySchedule,
}: FacultyDetailModalProps) {
  const dialogRef = useFocusTrap<HTMLDivElement>(Boolean(selectedFaculty), onClose);

  if (!selectedFaculty) return null;

  const getScheduledSlot = (day: string, period: number) => {
    const dUpper = day.toUpperCase().slice(0, 3);
    // 1. Direct match first
    const direct = facultySchedule.find((s) => {
      const sDay = String(s.day || '').toUpperCase().slice(0, 3);
      return sDay === dUpper && Number(s.period) === period;
    });
    if (direct) return direct;

    // 2. Only expand from the START of a multi-period session within the same group
    const periodGroups = [[1, 2], [3, 4, 5], [6, 7, 8]];
    const targetGroup = periodGroups.find((g) => g.includes(period));

    return facultySchedule.find((s) => {
      const sDay = String(s.day || '').toUpperCase().slice(0, 3);
      if (sDay !== dUpper) return false;
      const sPeriod = Number(s.period);
      if (!targetGroup || !targetGroup.includes(sPeriod)) return false;

      // If s is preceded by a slot of same subject, s is a continuation and should not expand
      const isContinuation = facultySchedule.some(
        (o) =>
          String(o.day || '').toUpperCase().slice(0, 3) === dUpper &&
          Number(o.period) === sPeriod - 1 &&
          (o.subjectCode || o.subject || '') === (s.subjectCode || s.subject || '')
      );
      if (isContinuation) return false;

      const span = Number(s.span_periods || s.spanPeriods || 1);
      return period >= sPeriod && period < sPeriod + span;
    });
  };

  const scheduledHours = facultySchedule.reduce(
    (total, entry) => total + Math.max(1, Number(entry.span_periods || entry.spanPeriods || 1)),
    0,
  );
  const reportedHours = selectedFaculty.current_weekly_hours ?? selectedFaculty.hours_this_week ?? 0;
  const workloadHours = facultySchedule.length > 0 ? scheduledHours : reportedHours;

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200 motion-reduce:animate-none"
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="faculty-detail-title"
        onClick={(e) => e.stopPropagation()}
        tabIndex={-1}
        className="relative w-full max-w-4xl bg-white dark:bg-[#0f1011] rounded-2xl shadow-2xl border border-[#e3e8ee] dark:border-[#23252a] p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 motion-reduce:animate-none my-auto max-h-[92vh] overflow-y-auto overscroll-contain focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
      >
        {/* Modal Top Header Bar */}
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 pb-5 border-b border-[#e3e8ee] dark:border-[#23252a]">
          <div className="flex items-center gap-4">
            <div className="w-12 h-12 rounded-xl bg-[#533afd] flex items-center justify-center text-white font-bold text-base shrink-0">
              {selectedFaculty.name.slice(0, 2).toUpperCase()}
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-[11px] font-bold text-[#533afd] dark:text-indigo-300 bg-indigo-50/70 dark:bg-indigo-950/60 px-2.5 py-0.5 rounded-lg border border-indigo-200/80 dark:border-indigo-800/70 font-mono">
                  {selectedFaculty.employee_id || `VF-ACSE-${selectedFaculty.id}`}
                </span>
                <span className="text-[11px] font-bold text-[#0d253d] dark:text-[#f7f8f8] bg-[#f6f9fc] dark:bg-[#141516] px-2.5 py-0.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a]">
                  {selectedFaculty.designation}
                </span>
                <span className="text-xs text-[#64748d] dark:text-[#8a8f98] hidden md:inline">
                  • Department of ACSE
                </span>
              </div>
              <h2 id="faculty-detail-title" className="text-xl sm:text-2xl font-bold text-[#0d253d] dark:text-[#f7f8f8] tracking-tight mt-1">
                {selectedFaculty.name}
              </h2>
            </div>
          </div>

          {/* Action Controls in Header */}
          <div className="flex items-center gap-2 w-full sm:w-auto justify-between sm:justify-end">
            {/* Fast Instructor Switcher */}
            <div className="flex items-center bg-[#f6f9fc] dark:bg-[#141516] rounded-xl p-1 border border-[#e3e8ee] dark:border-[#23252a]">
              <button
                type="button"
                disabled={selectedFacultyIndex === 0}
                onClick={onPrevFaculty}
                aria-label="Previous instructor"
                className="p-1.5 rounded-lg hover:bg-white dark:hover:bg-[#18191a] text-[#64748d] dark:text-[#8a8f98] disabled:opacity-30 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                title="Previous Instructor"
              >
                <ChevronLeft className="w-4 h-4" aria-hidden="true" />
              </button>
              <span className="px-2 text-[10px] font-bold tabular-nums text-[#64748d] dark:text-[#8a8f98]">
                {(selectedFacultyIndex ?? 0) + 1}/{filteredFacultyLength}
              </span>
              <button
                type="button"
                disabled={selectedFacultyIndex === filteredFacultyLength - 1}
                onClick={onNextFaculty}
                aria-label="Next instructor"
                className="p-1.5 rounded-lg hover:bg-white dark:hover:bg-[#18191a] text-[#64748d] dark:text-[#8a8f98] disabled:opacity-30 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                title="Next Instructor"
              >
                <ChevronRight className="w-4 h-4" aria-hidden="true" />
              </button>
            </div>

            <button
              type="button"
              onClick={onPrintSchedule}
              aria-label="Print timetable dossier"
              className="p-2 text-[#64748d] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8] rounded-xl hover:bg-[#f6f9fc] dark:hover:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
              title="Print Timetable Dossier"
            >
              <Printer className="w-4 h-4" />
            </button>

            <button
              type="button"
              onClick={onCopySchedule}
              aria-label="Copy timetable to clipboard"
              className="p-2 text-[#64748d] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8] rounded-xl hover:bg-[#f6f9fc] dark:hover:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
              title="Copy Timetable to Clipboard"
            >
              {copiedToast ? <Check className="w-4 h-4 text-[#533afd]" aria-hidden="true" /> : <Copy className="w-4 h-4" aria-hidden="true" />}
            </button>

            <button
              onClick={() => {
                onClose();
                onOpenEditModal(selectedFaculty);
              }}
              className="it-button it-button-primary"
            >
              <Edit className="w-3.5 h-3.5" aria-hidden="true" /> Edit Profile
            </button>

            <button
              type="button"
              onClick={onClose}
              aria-label="Close faculty details"
              className="p-2 text-[#64748d] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8] rounded-xl hover:bg-[#f6f9fc] dark:hover:bg-[#141516] transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
            >
              <X className="w-5 h-5" aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Quick Metrics Bar (4 Cards) */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3 bg-[#f6f9fc] dark:bg-[#141516] rounded-xl border border-[#e3e8ee] dark:border-[#23252a]">
            <span className="text-[10px] text-[#64748d] dark:text-[#8a8f98] font-bold uppercase">
              Weekly Teaching Load
            </span>
            <p className="text-lg font-black text-blue-600 dark:text-blue-400 mt-0.5">
              {workloadHours} /{' '}
              {selectedFaculty.max_hours_per_week || 16}h
            </p>
          </div>

          <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
            <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">
              Weekly Maximum Cap
            </span>
            <p className="text-lg font-black text-slate-900 dark:text-white mt-0.5">
              {selectedFaculty.max_hours_per_week || 16} Hours
            </p>
          </div>

          <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
            <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">
              Daily Class Limit
            </span>
            <p className="text-lg font-black text-slate-900 dark:text-white mt-0.5">
              Max {selectedFaculty.max_daily_classes || 5} Classes
            </p>
          </div>

          <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
            <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">
              Solver Compliance
            </span>
            <p className="text-sm font-black text-slate-600 dark:text-slate-300 mt-1 flex items-center gap-1">
              <Info className="w-4 h-4" /> Not evaluated
            </p>
          </div>
        </div>

        {/* Modal Internal Navigation Tabs */}
        <div role="tablist" aria-label="Faculty dossier sections" className="flex border-b border-slate-200 dark:border-slate-800 gap-6 text-xs font-bold overflow-x-auto">
          <button
            id="faculty-tab-schedule"
            role="tab"
            aria-selected={activeModalTab === 'SCHEDULE'}
            aria-controls="faculty-panel-schedule"
            tabIndex={activeModalTab === 'SCHEDULE' ? 0 : -1}
            onClick={() => setActiveModalTab('SCHEDULE')}
            onKeyDown={(event) => handleFacultyTabKeyDown(event, 'SCHEDULE', setActiveModalTab)}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer flex items-center gap-1.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              activeModalTab === 'SCHEDULE'
                ? 'border-b-2 border-blue-600 text-blue-600 dark:text-blue-400'
                : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <Calendar className="w-4 h-4" />
            <span>Weekly Schedule ({facultySchedule.length} Slots)</span>
          </button>

          <button
            id="faculty-tab-analytics"
            role="tab"
            aria-selected={activeModalTab === 'ANALYTICS'}
            aria-controls="faculty-panel-analytics"
            tabIndex={activeModalTab === 'ANALYTICS' ? 0 : -1}
            onClick={() => setActiveModalTab('ANALYTICS')}
            onKeyDown={(event) => handleFacultyTabKeyDown(event, 'ANALYTICS', setActiveModalTab)}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer flex items-center gap-1.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              activeModalTab === 'ANALYTICS'
                ? 'border-b-2 border-blue-600 text-blue-600 dark:text-blue-400'
                : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <BarChart3 className="w-4 h-4" />
            <span>Workload &amp; Compliance</span>
          </button>

          <button
            id="faculty-tab-courses"
            role="tab"
            aria-selected={activeModalTab === 'COURSES'}
            aria-controls="faculty-panel-courses"
            tabIndex={activeModalTab === 'COURSES' ? 0 : -1}
            onClick={() => setActiveModalTab('COURSES')}
            onKeyDown={(event) => handleFacultyTabKeyDown(event, 'COURSES', setActiveModalTab)}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer flex items-center gap-1.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              activeModalTab === 'COURSES'
                ? 'border-b-2 border-blue-600 text-blue-600 dark:text-blue-400'
                : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <BookOpen className="w-4 h-4" />
            <span>Assigned Courses</span>
          </button>

          <button
            id="faculty-tab-preferences"
            role="tab"
            aria-selected={activeModalTab === 'PREFERENCES'}
            aria-controls="faculty-panel-preferences"
            tabIndex={activeModalTab === 'PREFERENCES' ? 0 : -1}
            onClick={() => setActiveModalTab('PREFERENCES')}
            onKeyDown={(event) => handleFacultyTabKeyDown(event, 'PREFERENCES', setActiveModalTab)}
            className={`pb-3 transition-colors motion-reduce:transition-none cursor-pointer flex items-center gap-1.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              activeModalTab === 'PREFERENCES'
                ? 'border-b-2 border-blue-600 text-blue-600 dark:text-blue-400'
                : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <Sliders className="w-4 h-4" />
            <span>Policy Preferences</span>
          </button>
        </div>

        {/* TAB CONTENT 1: WEEKLY SCHEDULE MATRIX */}
        <div id="faculty-panel-schedule" role="tabpanel" aria-labelledby="faculty-tab-schedule" tabIndex={0} hidden={activeModalTab !== 'SCHEDULE'} className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
          {activeModalTab === 'SCHEDULE' && (
          <div className="space-y-4 animate-in fade-in motion-reduce:animate-none">
            <div className="flex items-center justify-between">
              <div>
                <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">
                  Teaching Matrix (Monday – Saturday)
                </h4>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Click any occupied slot to inspect its room, section, and period details
                </p>
              </div>
              {loadingSchedule && (
                <div className="flex items-center gap-1.5 text-xs text-blue-600 font-bold">
                  <Loader2 className="w-3.5 h-3.5 animate-spin motion-reduce:animate-none" />
                  <span>Fetching schedule...</span>
                </div>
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
                    className="shrink-0 rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-bold text-red-700 hover:bg-red-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-500 dark:border-red-800 dark:bg-slate-900 dark:text-red-300"
                  >
                    Retry schedule
                  </button>
                )}
              </div>
            )}

            {!loadingSchedule && !scheduleError && facultySchedule.length === 0 && (
              <div className="p-3.5 bg-amber-500/10 dark:bg-amber-500/15 border border-amber-500/30 rounded-2xl flex items-center gap-3">
                <div className="p-2 bg-amber-500/20 text-amber-800 dark:text-amber-300 rounded-xl shrink-0">
                  <Info className="w-4 h-4" />
                </div>
                <div className="text-xs">
                  <p className="font-bold text-amber-800 dark:text-amber-300">
                    Open Roster / Available Instructor (0 Teaching Slots in {activeVersionLabel || 'Current Schedule'})
                  </p>
                  <p className="text-slate-500 dark:text-slate-400 text-[11px] mt-0.5">
                    This instructor has no active lecture/lab hours assigned in {activeVersionLabel || 'the current schedule'}. All 48
                    weekly slots are open and available for allocation.
                  </p>

                </div>
              </div>
            )}

            {!loadingSchedule && !scheduleError && (
            <div className="grid grid-cols-6 gap-2 bg-slate-50 dark:bg-slate-800/60 p-4 rounded-3xl border border-slate-200 dark:border-slate-800">
              {DAYS.map((day) => (
                <div key={day} className="text-center">
                  <div className="py-1.5 px-2 mb-2 bg-slate-200/80 dark:bg-slate-700/80 rounded-xl">
                    <span className="text-[11px] font-black text-slate-800 dark:text-slate-200 block">{day}</span>
                  </div>
                  <div className="space-y-1.5">
                    {PERIODS.map((p) => {
                      const slot = getScheduledSlot(day, p);
                      const timingInfo = PERIOD_TIMINGS[p];
                      if (slot) {
                        return (
                          <button
                            type="button"
                            key={p}
                            onClick={() => setSelectedSlotDetail({ ...slot, day, period: p, timing: timingInfo })}
                            title={`Click to inspect ${slot.subject || 'Slot'} (${slot.section || ''})`}
                            className="w-full py-2.5 px-1.5 rounded-xl bg-[#533afd] hover:bg-[#4434d4] text-white text-[9px] font-bold shadow-sm border border-[#533afd]/30 leading-tight truncate transition-[background-color,box-shadow] motion-reduce:transition-none cursor-pointer block focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                          >
                            <span className="block font-black text-[10px]">{slot.subject || `P${p}`}</span>
                            <span className="block opacity-90 text-[8px] font-medium">{slot.section || ''}</span>
                            <span className="block opacity-75 text-[7.5px] font-mono">{slot.room || ''}</span>
                          </button>
                        );
                      }

                      return (
                        <div
                          key={p}
                          title={`Period ${p} (${timingInfo?.time || ''}) - Available / Free`}
                          className="w-full py-2 px-1 rounded-xl bg-emerald-500/10 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 text-[9px] font-semibold flex items-center justify-center border border-emerald-500/20 hover:bg-emerald-500/25 transition-colors cursor-default"
                        >
                          Free (P{p})
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
            )}

            {/* Selected Slot Inspector Detail Card */}
            {selectedSlotDetail && (
              <div className="p-4 bg-blue-50/80 dark:bg-blue-950/40 rounded-2xl border border-blue-200 dark:border-blue-900/60 animate-in fade-in motion-reduce:animate-none flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="p-3 bg-blue-600 text-white rounded-xl">
                    <CheckSquare className="w-5 h-5" />
                  </div>
                  <div>
                    <h5 className="font-extrabold text-xs text-slate-900 dark:text-white">
                      {selectedSlotDetail.subject} • {selectedSlotDetail.day} Period {selectedSlotDetail.period} (
                      {selectedSlotDetail.timing?.time})
                    </h5>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      Section:{' '}
                      <span className="font-bold text-blue-600">
                        {selectedSlotDetail.section || 'General Cohort'}
                      </span>{' '}
                      | Venue:{' '}
                      <span className="font-bold text-slate-800 dark:text-slate-200">
                        Room {selectedSlotDetail.room}
                      </span>{' '}
                      | Compliance: <span className="font-bold text-slate-600 dark:text-slate-300">Not evaluated</span>
                    </p>
                  </div>
                </div>
                <button
                  onClick={() => setSelectedSlotDetail(null)}
                  className="text-xs font-bold text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 px-3 py-1.5 rounded-lg hover:bg-white dark:hover:bg-slate-900 cursor-pointer"
                >
                  Dismiss
                </button>
              </div>
            )}
          </div>
          )}
        </div>

        {/* TAB CONTENT 2: ANALYTICS & COMPLIANCE */}
        <div id="faculty-panel-analytics" role="tabpanel" aria-labelledby="faculty-tab-analytics" tabIndex={0} hidden={activeModalTab !== 'ANALYTICS'} className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
          {activeModalTab === 'ANALYTICS' && (
          <div className="space-y-4 animate-in fade-in motion-reduce:animate-none">
            <div className="flex items-start gap-3 rounded-3xl border border-amber-300 bg-amber-50 p-5 dark:border-amber-900 dark:bg-amber-950/40">
              <Info className="mt-0.5 h-5 w-5 shrink-0 text-amber-600 dark:text-amber-400" />
              <div>
                <h4 className="text-sm font-extrabold text-amber-900 dark:text-amber-200">Compliance evaluation not available</h4>
                <p className="mt-1 text-xs text-amber-800 dark:text-amber-300">
                  This view no longer assumes that HC-02, HC-07, HC-08, or soft-constraint targets passed. A future version-scoped audit endpoint must evaluate them before a verified result is displayed.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 dark:border-slate-800 dark:bg-slate-800/60">
                <span className="text-[10px] font-bold uppercase text-slate-500 dark:text-slate-400">Scheduled hours</span>
                <p className="mt-1 text-lg font-black text-slate-900 dark:text-white">{workloadHours}</p>
              </div>
              <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 dark:border-slate-800 dark:bg-slate-800/60">
                <span className="text-[10px] font-bold uppercase text-slate-500 dark:text-slate-400">Weekly cap</span>
                <p className="mt-1 text-lg font-black text-slate-900 dark:text-white">{selectedFaculty.max_hours_per_week || 16}</p>
              </div>
              <div className="rounded-2xl border border-slate-200 bg-slate-50 p-4 dark:border-slate-800 dark:bg-slate-800/60">
                <span className="text-[10px] font-bold uppercase text-slate-500 dark:text-slate-400">Audit status</span>
                <p className="mt-1 text-sm font-black text-slate-600 dark:text-slate-300">Not evaluated</p>
              </div>
            </div>
          </div>
          )}
        </div>

        {/* TAB CONTENT 3: ASSIGNED COURSES & LABS */}
        <div id="faculty-panel-courses" role="tabpanel" aria-labelledby="faculty-tab-courses" tabIndex={0} hidden={activeModalTab !== 'COURSES'} className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
          {activeModalTab === 'COURSES' && (
          <div className="space-y-4 animate-in fade-in motion-reduce:animate-none">
            <div className="flex items-center justify-between">
              <div>
                <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">
                  Assigned Subject Allotments
                </h4>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Core courses and elective tracks taught by {selectedFaculty.name}
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {(() => {
                const courses = Array.from(new Set([
                  ...(selectedFaculty.subjects_taught || []),
                  ...(facultySchedule || []).map((s) => s.subject || s.subjectCode).filter(Boolean)
                ])).filter(Boolean);

                if (courses.length === 0) {
                  return (
                    <div className="col-span-2 p-6 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 text-center space-y-1">
                      <p className="text-xs font-bold text-slate-700 dark:text-slate-300">No courses assigned</p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400">This instructor has no active course allotments in {activeVersionLabel || 'the current schedule'}.</p>
                    </div>
                  );
                }

                return courses.map((course, idx) => (
                  <div
                    key={idx}
                    className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 flex items-center justify-between"
                  >
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 rounded-xl bg-purple-100 dark:bg-purple-950/80 text-purple-700 dark:text-purple-300 flex items-center justify-center font-bold text-xs">
                        {course}
                      </div>
                      <div>
                        <h5 className="font-extrabold text-xs text-slate-900 dark:text-white">
                          Subject Code {course}
                        </h5>
                        <span className="text-[11px] text-slate-500 dark:text-slate-400">ACSE Department Core</span>
                      </div>
                    </div>
                    <span className="px-2.5 py-1 rounded-lg bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 text-[10px] font-bold border border-blue-200 dark:border-blue-800">
                      Assigned
                    </span>
                  </div>
                ));
              })()}
            </div>

          </div>
          )}
        </div>

        {/* TAB CONTENT 4: POLICY PREFERENCES */}
        <div id="faculty-panel-preferences" role="tabpanel" aria-labelledby="faculty-tab-preferences" tabIndex={0} hidden={activeModalTab !== 'PREFERENCES'} className="focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
          {activeModalTab === 'PREFERENCES' && (
          <div className="space-y-4 animate-in fade-in motion-reduce:animate-none">
            <div className="p-5 bg-slate-50 dark:bg-slate-800/60 rounded-3xl border border-slate-200 dark:border-slate-800 space-y-4">
              <div className="flex items-center gap-3">
                <div className="p-3 bg-indigo-600 text-white rounded-2xl">
                  <Sliders className="w-5 h-5" />
                </div>
                <div>
                  <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">
                    Instructor Availability Policy
                  </h4>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {isFacultyAvailabilityEnvelope(selectedFaculty.availability)
                      ? `Showing global fallback policy. ${Object.keys(selectedFaculty.availability.scoped).length} year/shift override(s) are saved.`
                      : 'Showing the legacy global policy for weekday and period numbers.'}
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 pt-2 text-xs sm:grid-cols-2">
                {selectedFaculty.availability && Object.keys(selectedFaculty.availability).length > 0 ? (
                  AVAILABILITY_DAYS.map((day) => (
                    <div key={day} className="flex items-center justify-between rounded-2xl border border-slate-200 bg-white p-3.5 dark:border-slate-700 dark:bg-slate-900">
                      <span className="font-bold text-slate-900 dark:text-white">{day}</span>
                      <span className="text-[11px] font-semibold text-slate-600 dark:text-slate-300">
                        {formatAvailabilityForDay(selectedFaculty.availability, day)}
                      </span>
                    </div>
                  ))
                ) : (
                  <div className="sm:col-span-2 rounded-2xl border border-slate-200 bg-white p-4 text-slate-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300">
                    No explicit availability policy is stored. Edit the profile to record available periods before relying on availability-based solver or substitute decisions.
                  </div>
                )}
              </div>
              {isFacultyAvailabilityEnvelope(selectedFaculty.availability) && Object.entries(selectedFaculty.availability.scoped).length > 0 && (
                <div className="mt-3 space-y-2 rounded-xl border border-slate-200 bg-white p-3 text-xs dark:border-slate-700 dark:bg-slate-900">
                  <h5 className="font-bold text-slate-800 dark:text-slate-200">Year/shift overrides</h5>
                  {Object.entries(selectedFaculty.availability.scoped).map(([scopeId]) => (
                    <div key={scopeId} className="border-t border-slate-100 pt-2 first:border-0 first:pt-0 dark:border-slate-800">
                      <p className="font-semibold text-slate-700 dark:text-slate-300">{scopeId.replace(':', ' · ')}</p>
                      <p className="mt-1 text-slate-600 dark:text-slate-400">
                        {AVAILABILITY_DAYS.map((day) => `${day}: ${formatAvailabilityForDay(selectedFaculty.availability, day, scopeId)}`).join(' · ')}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
          )}
        </div>

        {/* Modal Bottom Actions */}
        <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">
            Faculty workload allocations automatically sync with the solver.
          </span>
          <div className="flex gap-2">
            <button
              onClick={onClose}
              className="px-5 py-2.5 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
            >
              Close
            </button>
            <button
              onClick={() => {
                onClose();
                onOpenEditModal(selectedFaculty);
              }}
              className="it-button it-button-primary"
            >
              <Edit className="w-3.5 h-3.5" /> Edit Profile
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
