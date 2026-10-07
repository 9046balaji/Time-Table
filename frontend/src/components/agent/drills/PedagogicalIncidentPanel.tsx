'use client';

import React, { useState } from 'react';
import {
  Sunrise,
  Scale,
  Calendar,
  Clock,
  Play,
  GraduationCap,
  Sparkles,
  ShieldCheck,
  CheckCircle2,
  AlertCircle,
} from 'lucide-react';
import { DrillScenarioId } from './types';

interface PedagogicalIncidentPanelProps {
  sortedSections: string[];
  selectedCohort: string;
  setSelectedCohort: (val: string) => void;
  onTriggerScenario: (
    scenarioType: DrillScenarioId,
    targetCode?: string,
    affectedSections?: string[],
    extra?: Record<string, any>
  ) => Promise<void>;
  loading: boolean;
  activeScenarioId: string | null;
}

export function PedagogicalIncidentPanel({
  sortedSections,
  selectedCohort,
  setSelectedCohort,
  onTriggerScenario,
  loading,
  activeScenarioId,
}: PedagogicalIncidentPanelProps) {
  const [priorityFocus, setPriorityFocus] = useState<string>('Campus Placement Drives & Technical Coding');
  const [labPolicyFocus, setLabPolicyFocus] = useState<string>('Strict 3-Hour Lab Consecutiveness & Lunch Guard');

  const isSimulatingThis = (id: string) => activeScenarioId === id && loading;

  return (
    <div className="space-y-4">
      {/* Informational Sub-header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-2xl bg-gradient-to-r from-emerald-50/70 via-teal-50/40 to-indigo-50/50 dark:from-emerald-950/20 dark:via-teal-950/10 dark:to-indigo-950/20 border border-emerald-200/60 dark:border-emerald-900/40 text-xs">
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded-xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20 shrink-0">
            <Sunrise className="w-4 h-4" />
          </div>
          <div>
            <h3 className="font-extrabold text-slate-900 dark:text-white">Pedagogical Flow &amp; Institutional Policy Drills</h3>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Test diurnal rhythm shifts, morning placement prioritization, and university-wide lab continuity guards.
            </p>
          </div>
        </div>
        <span className="text-[10px] font-mono font-bold px-2.5 py-1 rounded-full bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-800 shrink-0 self-start sm:self-auto shadow-2xs">
          Audited by: TemporalFlowAgent &amp; StudentWelfareAgent
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
        
        {/* Incident 1: Morning Diurnal Priority Re-route */}
        <div className="rounded-2xl border-2 border-emerald-200/80 dark:border-emerald-900/60 bg-white dark:bg-slate-900 p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between gap-3 relative overflow-hidden">
          <div className="space-y-2.5">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-xl bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400 border border-emerald-200 dark:border-emerald-800 shrink-0">
                  <Sunrise className="w-4 h-4" />
                </div>
                <div>
                  <h4 className="font-black text-sm text-slate-900 dark:text-white">Morning Diurnal Priority</h4>
                  <span className="text-[10px] font-semibold text-emerald-600 dark:text-emerald-400 uppercase tracking-wider block">
                    Placement &amp; Exam Alignment
                  </span>
                </div>
              </div>
              <span className="text-[9.5px] font-mono font-bold px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                SC-09 Pacing
              </span>
            </div>

            <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-snug">
              Prioritizes high-focus theory and placement training in morning slots (P1–P4) for graduating cohorts while enforcing Senior Leadership morning exclusions.
            </p>

            <div className="space-y-2 pt-1 border-t border-slate-100 dark:border-slate-800 text-xs">
              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Target Student Cohort:
                </label>
                <select
                  value={selectedCohort}
                  onChange={(e) => setSelectedCohort(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white font-bold text-xs rounded-xl px-2.5 py-1.5 outline-none cursor-pointer focus:ring-2 focus:ring-emerald-500"
                >
                  {sortedSections.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Pedagogical Focus:
                </label>
                <select
                  value={priorityFocus}
                  onChange={(e) => setPriorityFocus(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 font-medium text-xs rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
                >
                  <option value="Campus Placement Drives & Technical Coding">Campus Placement Drives &amp; Coding</option>
                  <option value="GATE & Competitive Exam Preparation">GATE &amp; Competitive Exam Preparation</option>
                  <option value="Industrial Internship / Capstone Project Prep">Industrial Internship / Capstone Prep</option>
                </select>
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled={loading}
            onClick={() =>
              onTriggerScenario('priority_reroute', selectedCohort, [selectedCohort], {
                focus: priorityFocus,
              })
            }
            className="w-full mt-2 py-2 px-3 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white font-bold text-xs shadow-md shadow-emerald-600/20 flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50 transition-all"
          >
            <Play className={`w-3.5 h-3.5 ${isSimulatingThis('priority_reroute') ? 'animate-spin' : ''}`} />
            <span>{isSimulatingThis('priority_reroute') ? 'Re-aligning Diurnal Slots...' : 'Simulate Morning Re-route'}</span>
          </button>
        </div>

        {/* Incident 2: Lab Continuity & Lunch Guard Policy Drill */}
        <div className="rounded-2xl border-2 border-purple-200/80 dark:border-purple-900/60 bg-white dark:bg-slate-900 p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between gap-3 relative overflow-hidden">
          <div className="space-y-2.5">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-xl bg-purple-50 dark:bg-purple-950/60 text-purple-600 dark:text-purple-400 border border-purple-200 dark:border-purple-800 shrink-0">
                  <Scale className="w-4 h-4" />
                </div>
                <div>
                  <h4 className="font-black text-sm text-slate-900 dark:text-white">Lab Continuity &amp; Lunch Guard</h4>
                  <span className="text-[10px] font-semibold text-purple-600 dark:text-purple-400 uppercase tracking-wider block">
                    Institutional Invariant Drill
                  </span>
                </div>
              </div>
              <span className="text-[9.5px] font-mono font-bold px-1.5 py-0.5 rounded bg-purple-100 text-purple-800 dark:bg-purple-950 dark:text-purple-300">
                HC-07 &amp; HC-08
              </span>
            </div>

            <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-snug">
              Tests universal compliance with university practical rules: 3-hour labs can only start at Period 3 or Period 6. Labs cannot split across the 12:40–13:40 lunch block.
            </p>

            <div className="space-y-2 pt-1 border-t border-slate-100 dark:border-slate-800 text-xs">
              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Policy Constraint Scope:
                </label>
                <div className="p-2 rounded-xl bg-purple-50/50 dark:bg-purple-950/30 border border-purple-200/60 dark:border-purple-800/60 space-y-1 text-[11px]">
                  <div className="flex items-center gap-1.5 font-bold text-slate-800 dark:text-slate-200">
                    <CheckCircle2 className="w-3.5 h-3.5 text-purple-600 shrink-0" />
                    <span>Global Constraint HC-08 (Consecutive Labs)</span>
                  </div>
                  <p className="text-[10px] text-slate-500 dark:text-slate-400">
                    Applies to all 44 sections and 15 physical computer &amp; GPU labs across campus.
                  </p>
                </div>
              </div>

              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Enforcement Strictness:
                </label>
                <select
                  value={labPolicyFocus}
                  onChange={(e) => setLabPolicyFocus(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 font-medium text-xs rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
                >
                  <option value="Strict 3-Hour Lab Consecutiveness & Lunch Guard">Strict 3-Hour Lab Consecutiveness &amp; Lunch Guard</option>
                  <option value="Anti-Homogenized Lab Start Periods [1, 3, 6, 4, 7]">Anti-Homogenized Lab Start Periods [1, 3, 6, 4, 7]</option>
                  <option value="Saturday Afternoon Server Maintenance Guard">Saturday Afternoon Server Maintenance Guard</option>
                </select>
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled={loading}
            onClick={() =>
              onTriggerScenario('constraint_adjustment', 'HC-08', ['ALL'], {
                policy_focus: labPolicyFocus,
              })
            }
            className="w-full mt-2 py-2 px-3 rounded-xl bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-700 hover:to-indigo-700 text-white font-bold text-xs shadow-md shadow-purple-600/20 flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50 transition-all"
          >
            <Play className={`w-3.5 h-3.5 ${isSimulatingThis('constraint_adjustment') ? 'animate-spin' : ''}`} />
            <span>{isSimulatingThis('constraint_adjustment') ? 'Auditing Global Pacing...' : 'Simulate Policy Audit'}</span>
          </button>
        </div>

      </div>
    </div>
  );
}
