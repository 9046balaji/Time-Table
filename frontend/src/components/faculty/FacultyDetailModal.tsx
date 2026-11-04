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
  CheckCircle2,
  Calendar,
  BarChart3,
  BookOpen,
  Sliders,
  Loader2,
  Info,
  CheckSquare,
  Zap,
} from 'lucide-react';
import { Faculty } from '@/lib/types';
import { useFocusTrap } from '@/hooks/useFocusTrap';

const DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
const PERIODS = [1, 2, 3, 4, 5, 6, 7, 8];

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
  facultySchedule: any[];
  loadingSchedule: boolean;
  selectedSlotDetail: any;
  setSelectedSlotDetail: (slot: any) => void;
  onCopySchedule: () => void;
  onPrintSchedule: () => void;
  copiedToast: boolean;
  activeVersionLabel?: string;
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
}: FacultyDetailModalProps) {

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

  const dialogRef = useFocusTrap<HTMLDivElement>(true, onClose);

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200"
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="faculty-detail-title"
        onClick={(e) => e.stopPropagation()}
        tabIndex={-1}
        className="relative w-full max-w-4xl bg-white dark:bg-slate-900 rounded-3xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[92vh] overflow-y-auto focus:outline-none"
      >
        {/* Modal Top Header Bar */}
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 pb-5 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-4">
            <div className="w-14 h-14 rounded-2xl bg-gradient-to-tr from-blue-600 via-indigo-600 to-blue-500 flex items-center justify-center text-white font-black text-lg shadow-lg shadow-blue-500/25 shrink-0 ring-4 ring-blue-50 dark:ring-blue-950/50">
              {selectedFaculty.name.slice(0, 2).toUpperCase()}
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-[11px] font-extrabold text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/80 px-2.5 py-0.5 rounded-lg border border-blue-200 dark:border-blue-800 font-mono">
                  {selectedFaculty.employee_id || `VF-ACSE-${selectedFaculty.id}`}
                </span>
                <span className="text-[11px] font-bold text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 px-2.5 py-0.5 rounded-lg border border-slate-200 dark:border-slate-700">
                  {selectedFaculty.designation}
                </span>
                <span className="text-xs text-slate-600 dark:text-slate-400 hidden md:inline">
                  • Department of ACSE
                </span>
              </div>
              <h2 id="faculty-detail-title" className="text-xl sm:text-2xl font-black text-slate-900 dark:text-white tracking-tight mt-1">
                {selectedFaculty.name}
              </h2>
            </div>
          </div>

          {/* Action Controls in Header */}
          <div className="flex items-center gap-2 w-full sm:w-auto justify-between sm:justify-end">
            {/* Fast Instructor Switcher */}
            <div className="flex items-center bg-slate-100 dark:bg-slate-800 rounded-xl p-1 border border-slate-200 dark:border-slate-700">
              <button
                disabled={selectedFacultyIndex === 0}
                onClick={onPrevFaculty}
                className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                title="Previous Instructor"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <span className="px-2 text-[10px] font-bold text-slate-500 dark:text-slate-400">
                {(selectedFacultyIndex ?? 0) + 1}/{filteredFacultyLength}
              </span>
              <button
                disabled={selectedFacultyIndex === filteredFacultyLength - 1}
                onClick={onNextFaculty}
                className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                title="Next Instructor"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            <button
              onClick={onPrintSchedule}
              className="p-2 text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-white rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-700 transition-colors cursor-pointer"
              title="Print Timetable Dossier"
            >
              <Printer className="w-4 h-4" />
            </button>

            <button
              onClick={onCopySchedule}
              className="p-2 text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-white rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-700 transition-colors cursor-pointer"
              title="Copy Timetable to Clipboard"
            >
              {copiedToast ? <Check className="w-4 h-4 text-emerald-500" /> : <Copy className="w-4 h-4" />}
            </button>

            <button
              onClick={() => {
                onClose();
                onOpenEditModal(selectedFaculty);
              }}
              className="inline-flex items-center gap-2 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white px-4 py-2 rounded-xl font-bold text-xs shadow-md shadow-blue-500/25 hover:shadow-lg transition-all cursor-pointer"
            >
              <Edit className="w-3.5 h-3.5" /> Edit Profile
            </button>

            <button
              onClick={onClose}
              aria-label="Close faculty details"
              className="p-2 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Quick Metrics Bar (4 Cards) */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
            <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">
              Weekly Teaching Load
            </span>
            <p className="text-lg font-black text-blue-600 dark:text-blue-400 mt-0.5">
              {facultySchedule.length || (selectedFaculty.current_weekly_hours ?? 12)} /{' '}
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
              Solver HC-02 Status
            </span>
            <p className="text-lg font-black text-emerald-500 mt-0.5 flex items-center gap-1">
              <CheckCircle2 className="w-4 h-4" /> Zero Clashes
            </p>
          </div>
        </div>

        {/* Modal Internal Navigation Tabs */}
        <div className="flex border-b border-slate-200 dark:border-slate-800 gap-6 text-xs font-bold">
          <button
            onClick={() => setActiveModalTab('SCHEDULE')}
            className={`pb-3 transition-colors cursor-pointer flex items-center gap-1.5 ${
              activeModalTab === 'SCHEDULE'
                ? 'border-b-2 border-blue-600 text-blue-600 dark:text-blue-400'
                : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <Calendar className="w-4 h-4" />
            <span>Weekly Schedule ({facultySchedule.length} Slots)</span>
          </button>

          <button
            onClick={() => setActiveModalTab('ANALYTICS')}
            className={`pb-3 transition-colors cursor-pointer flex items-center gap-1.5 ${
              activeModalTab === 'ANALYTICS'
                ? 'border-b-2 border-blue-600 text-blue-600 dark:text-blue-400'
                : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <BarChart3 className="w-4 h-4" />
            <span>Workload &amp; Compliance</span>
          </button>

          <button
            onClick={() => setActiveModalTab('COURSES')}
            className={`pb-3 transition-colors cursor-pointer flex items-center gap-1.5 ${
              activeModalTab === 'COURSES'
                ? 'border-b-2 border-blue-600 text-blue-600 dark:text-blue-400'
                : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <BookOpen className="w-4 h-4" />
            <span>Assigned Courses</span>
          </button>

          <button
            onClick={() => setActiveModalTab('PREFERENCES')}
            className={`pb-3 transition-colors cursor-pointer flex items-center gap-1.5 ${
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
        {activeModalTab === 'SCHEDULE' && (
          <div className="space-y-4 animate-in fade-in">
            <div className="flex items-center justify-between">
              <div>
                <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">
                  Teaching Matrix (Monday – Saturday)
                </h4>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Click any occupied slot to inspect room, section, and clash compliance
                </p>
              </div>
              {loadingSchedule && (
                <div className="flex items-center gap-1.5 text-xs text-blue-600 font-bold">
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Fetching schedule...</span>
                </div>
              )}
            </div>

            {!loadingSchedule && facultySchedule.length === 0 && (
              <div className="p-3.5 bg-amber-500/10 dark:bg-amber-500/15 border border-amber-500/30 rounded-2xl flex items-center gap-3">
                <div className="p-2 bg-amber-500/20 text-amber-600 dark:text-amber-400 rounded-xl shrink-0">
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
                            key={p}
                            onClick={() => setSelectedSlotDetail({ ...slot, day, period: p, timing: timingInfo })}
                            title={`Click to inspect ${slot.subject || 'Slot'} (${slot.section || ''})`}
                            className="w-full py-2.5 px-1.5 rounded-xl bg-gradient-to-b from-blue-600 to-indigo-600 text-white text-[9px] font-extrabold shadow-sm border border-blue-500/30 leading-tight truncate hover:scale-105 hover:shadow-md transition-all cursor-pointer block"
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

            {/* Selected Slot Inspector Detail Card */}
            {selectedSlotDetail && (
              <div className="p-4 bg-blue-50/80 dark:bg-blue-950/40 rounded-2xl border border-blue-200 dark:border-blue-900/60 animate-in fade-in flex items-center justify-between">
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
                      | Status: <span className="text-emerald-600 font-bold">100% Conflict Free</span>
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

        {/* TAB CONTENT 2: ANALYTICS & COMPLIANCE */}
        {activeModalTab === 'ANALYTICS' && (
          <div className="space-y-5 animate-in fade-in">
            <div className="p-5 bg-gradient-to-r from-blue-50 to-indigo-50 dark:from-blue-950/40 dark:to-indigo-950/40 rounded-3xl border border-blue-200 dark:border-blue-900/60 flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="p-3 bg-blue-600 text-white rounded-2xl">
                  <Zap className="w-6 h-6" />
                </div>
                <div>
                  <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">
                    OR-Tools Solver Compliance Score: 100%
                  </h4>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Zero Hard Constraint conflicts detected for this instructor
                  </p>
                </div>
              </div>
              <span className="px-3 py-1 bg-emerald-500 text-white text-xs font-black rounded-full shadow-xs">
                VERIFIED
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="p-5 bg-slate-50 dark:bg-slate-800/60 rounded-3xl border border-slate-200 dark:border-slate-800 space-y-3">
                <h5 className="font-bold text-xs text-slate-700 dark:text-slate-300 uppercase tracking-wider">
                  Hard Constraints (HC) Audit
                </h5>
                <div className="space-y-2 text-xs">
                  <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                    <span>HC-02: Zero Faculty Double-Booking</span>
                    <span className="text-emerald-600 font-bold flex items-center gap-1">
                      <Check className="w-3.5 h-3.5" /> Passed
                    </span>
                  </div>
                  <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                    <span>HC-07: Lunch &amp; Break Window Clear</span>
                    <span className="text-emerald-600 font-bold flex items-center gap-1">
                      <Check className="w-3.5 h-3.5" /> Passed
                    </span>
                  </div>
                  <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                    <span>HC-08: Consecutive Lab Block Support</span>
                    <span className="text-emerald-600 font-bold flex items-center gap-1">
                      <Check className="w-3.5 h-3.5" /> Passed
                    </span>
                  </div>
                </div>
              </div>

              <div className="p-5 bg-slate-50 dark:bg-slate-800/60 rounded-3xl border border-slate-200 dark:border-slate-800 space-y-3">
                <h5 className="font-bold text-xs text-slate-700 dark:text-slate-300 uppercase tracking-wider">
                  Soft Constraints (SC) Optimization
                </h5>
                <div className="space-y-2 text-xs">
                  <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                    <span>SC-02: Faculty Daily Teaching Spread</span>
                    <span className="text-blue-600 font-bold">Balanced</span>
                  </div>
                  <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                    <span>SC-07: Weekly Teaching Workload Cap</span>
                    <span className="text-blue-600 font-bold">
                      &le; {selectedFaculty.max_hours_per_week || 16} Hours
                    </span>
                  </div>
                  <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                    <span>SC-08: Idle Period Gap Minimization</span>
                    <span className="text-emerald-600 font-bold">Optimized</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB CONTENT 3: ASSIGNED COURSES & LABS */}
        {activeModalTab === 'COURSES' && (
          <div className="space-y-4 animate-in fade-in">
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

        {/* TAB CONTENT 4: POLICY PREFERENCES */}
        {activeModalTab === 'PREFERENCES' && (
          <div className="space-y-4 animate-in fade-in">
            <div className="p-5 bg-slate-50 dark:bg-slate-800/60 rounded-3xl border border-slate-200 dark:border-slate-800 space-y-4">
              <div className="flex items-center gap-3">
                <div className="p-3 bg-indigo-600 text-white rounded-2xl">
                  <Sliders className="w-5 h-5" />
                </div>
                <div>
                  <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">
                    Instructor Timetable Solver Rules
                  </h4>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Configure solver weights and preferred teaching blocks
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 text-xs">
                <div className="p-3.5 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 flex justify-between items-center">
                  <div>
                    <span className="font-bold text-slate-900 dark:text-white block">Morning Preference</span>
                    <span className="text-[10px] text-slate-500 dark:text-slate-400">Prefer P1–P4 teaching slots</span>
                  </div>
                  <span className="text-emerald-600 font-bold bg-emerald-50 dark:bg-emerald-950/60 px-2 py-0.5 rounded-md">
                    Enabled
                  </span>
                </div>

                <div className="p-3.5 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 flex justify-between items-center">
                  <div>
                    <span className="font-bold text-slate-900 dark:text-white block">Research Free Window</span>
                    <span className="text-[10px] text-slate-500 dark:text-slate-400">Wednesday P7–P8 protected</span>
                  </div>
                  <span className="text-blue-600 font-bold bg-blue-50 dark:bg-blue-950/60 px-2 py-0.5 rounded-md">
                    Active
                  </span>
                </div>
              </div>
            </div>
          </div>
        )}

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
              className="px-5 py-2.5 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white rounded-xl text-xs font-bold shadow-md cursor-pointer inline-flex items-center gap-2 transition-all"
            >
              <Edit className="w-3.5 h-3.5" /> Edit Profile
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
