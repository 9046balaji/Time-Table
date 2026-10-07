'use client';

import React, { useState } from 'react';
import {
  UserX,
  Users,
  Calendar,
  AlertTriangle,
  Play,
  HeartPulse,
  Award,
  Sparkles,
  ArrowRight,
  ShieldCheck,
  CheckCircle2,
} from 'lucide-react';
import { DrillScenarioId } from './types';

interface FacultyIncidentPanelProps {
  sortedFaculty: string[];
  selectedFacultyName: string;
  setSelectedFacultyName: (val: string) => void;
  onTriggerScenario: (
    scenarioType: DrillScenarioId,
    targetCode?: string,
    affectedSections?: string[],
    extra?: Record<string, any>
  ) => Promise<void>;
  loading: boolean;
  activeScenarioId: string | null;
  onNavigateToSubstituteTab?: () => void;
}

export function FacultyIncidentPanel({
  sortedFaculty,
  selectedFacultyName,
  setSelectedFacultyName,
  onTriggerScenario,
  loading,
  activeScenarioId,
  onNavigateToSubstituteTab,
}: FacultyIncidentPanelProps) {
  const [absenceScope, setAbsenceScope] = useState<'SINGLE_DAY' | 'FULL_WEEK'>('SINGLE_DAY');
  const [leaveReason, setLeaveReason] = useState<string>('Emergency Medical Leave');
  const [selectedDay, setSelectedDay] = useState<string>('WED');

  const isSimulatingThis = (id: string) => activeScenarioId === id && loading;

  return (
    <div className="space-y-4">
      {/* Informational Sub-header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-2xl bg-gradient-to-r from-amber-50/70 via-orange-50/40 to-indigo-50/50 dark:from-amber-950/20 dark:via-orange-950/10 dark:to-indigo-950/20 border border-amber-200/60 dark:border-amber-900/40 text-xs">
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded-xl bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20 shrink-0">
            <UserX className="w-4 h-4" />
          </div>
          <div>
            <h3 className="font-extrabold text-slate-900 dark:text-white">Faculty Leave &amp; Staff Contingency Drills</h3>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Simulate sudden instructor absences. The solver immediately audits AICTE workloads and reallocates slots or identifies eligible substitutes.
            </p>
          </div>
        </div>
        <span className="text-[10px] font-mono font-bold px-2.5 py-1 rounded-full bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-800 shrink-0 self-start sm:self-auto shadow-2xs">
          Audited by: FacultyWorkloadAgent (HC-02 &amp; SC-01)
        </span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3.5">
        {/* Main Incident Card: Emergency Absence Simulation */}
        <div className="lg:col-span-2 rounded-2xl border-2 border-amber-200/80 dark:border-amber-900/60 bg-white dark:bg-slate-900 p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between gap-3 relative overflow-hidden">
          <div className="space-y-3">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-xl bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400 border border-amber-200 dark:border-amber-800 shrink-0">
                  <HeartPulse className="w-4 h-4" />
                </div>
                <div>
                  <h4 className="font-black text-sm text-slate-900 dark:text-white">Sudden Faculty Absence Drill</h4>
                  <span className="text-[10px] font-semibold text-amber-600 dark:text-amber-400 uppercase tracking-wider block">
                    Zero Class Cancellation Target
                  </span>
                </div>
              </div>
              <span className="text-[9.5px] font-mono font-bold px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300">
                HC-02 &amp; AICTE Gate
              </span>
            </div>

            <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-snug">
              Tests contingency dispatch when a faculty member reports unavailable. The solver protects student quotas and reassigns parallel qualified faculty without violating the 4–5 daily class fatigue cap.
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-slate-100 dark:border-slate-800 text-xs">
              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Target Faculty Member:
                </label>
                <select
                  value={selectedFacultyName}
                  onChange={(e) => setSelectedFacultyName(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white font-bold text-xs rounded-xl px-2.5 py-1.5 outline-none cursor-pointer focus:ring-2 focus:ring-amber-500"
                >
                  {sortedFaculty.map((f) => (
                    <option key={f} value={f}>
                      {f}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Absence Scope:
                </label>
                <div className="grid grid-cols-2 gap-1.5 bg-slate-100 dark:bg-slate-800 p-0.5 rounded-xl border border-slate-200 dark:border-slate-700">
                  <button
                    type="button"
                    onClick={() => setAbsenceScope('SINGLE_DAY')}
                    className={`py-1 px-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                      absenceScope === 'SINGLE_DAY'
                        ? 'bg-amber-600 text-white shadow-xs'
                        : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
                    }`}
                  >
                    Single Day
                  </button>
                  <button
                    type="button"
                    onClick={() => setAbsenceScope('FULL_WEEK')}
                    className={`py-1 px-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                      absenceScope === 'FULL_WEEK'
                        ? 'bg-amber-600 text-white shadow-xs'
                        : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
                    }`}
                  >
                    Full Week
                  </button>
                </div>
              </div>

              {absenceScope === 'SINGLE_DAY' && (
                <div>
                  <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                    Affected Day:
                  </label>
                  <select
                    value={selectedDay}
                    onChange={(e) => setSelectedDay(e.target.value)}
                    className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white font-bold text-xs rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
                  >
                    {['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'].map((d) => (
                      <option key={d} value={d}>
                        {d} (Full Day Shift)
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Reason for Leave:
                </label>
                <select
                  value={leaveReason}
                  onChange={(e) => setLeaveReason(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 font-medium text-xs rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
                >
                  <option value="Emergency Medical Leave">Emergency Medical Leave</option>
                  <option value="AICTE / NAAC Accreditation Duty">AICTE / NAAC Accreditation Duty</option>
                  <option value="Conference Presentation / Travel">Conference Presentation / Travel</option>
                  <option value="Personal Family Emergency">Personal Family Emergency</option>
                </select>
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled={loading}
            onClick={() =>
              onTriggerScenario('faculty_absence', selectedFacultyName, [], {
                reason: leaveReason,
                scope: absenceScope,
                day: absenceScope === 'SINGLE_DAY' ? selectedDay : undefined,
              })
            }
            className="w-full mt-2 py-2 px-3 rounded-xl bg-gradient-to-r from-amber-600 to-amber-700 hover:from-amber-700 hover:to-amber-800 text-white font-bold text-xs shadow-md shadow-amber-600/20 flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50 transition-all"
          >
            <Play className={`w-3.5 h-3.5 ${isSimulatingThis('faculty_absence') ? 'animate-spin' : ''}`} />
            <span>
              {isSimulatingThis('faculty_absence')
                ? 'Resolving Workloads & Substitutes...'
                : 'Simulate Absence & Reallocate Slots'}
            </span>
          </button>
        </div>

        {/* Side Card: AICTE Safeguards & Substitute Bridge */}
        <div className="rounded-2xl border-2 border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm flex flex-col justify-between gap-3 text-xs">
          <div className="space-y-2.5">
            <div className="flex items-center gap-2">
              <div className="p-2 rounded-xl bg-indigo-50 dark:bg-indigo-950/60 text-indigo-600 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800 shrink-0">
                <ShieldCheck className="w-4 h-4" />
              </div>
              <div>
                <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">AICTE Safeguards</h4>
                <span className="text-[10px] text-slate-400">Automated Reallocation Limits</span>
              </div>
            </div>

            <ul className="space-y-1.5 text-[11px] text-slate-600 dark:text-slate-300">
              <li className="flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                <span>Professors capped at 12h / week</span>
              </li>
              <li className="flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                <span>Associate Professors: 14h / week</span>
              </li>
              <li className="flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                <span>Assistant Professors: 16h / week</span>
              </li>
              <li className="flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                <span>Daily teaching cap: $\le$ 4-5 classes</span>
              </li>
            </ul>
          </div>

          <div className="p-3 rounded-xl bg-indigo-50/60 dark:bg-indigo-950/40 border border-indigo-200 dark:border-indigo-800 space-y-2">
            <span className="text-[10px] font-bold uppercase tracking-wider text-indigo-700 dark:text-indigo-300 flex items-center gap-1">
              <Sparkles className="w-3 h-3" /> WhatsApp / SMS Dispatch
            </span>
            <p className="text-[10px] text-slate-500 dark:text-slate-400 leading-snug">
              Need to send automated WhatsApp invitations directly to substitute candidates?
            </p>
            {onNavigateToSubstituteTab && (
              <button
                type="button"
                onClick={onNavigateToSubstituteTab}
                className="w-full py-1 px-2 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white font-bold text-[11px] flex items-center justify-center gap-1 cursor-pointer transition-all"
              >
                <span>Open Substitute Dispatcher</span>
                <ArrowRight className="w-3 h-3" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
