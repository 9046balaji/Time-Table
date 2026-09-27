"use client";

import React from "react";
import { AlertTriangle, CheckCircle2, Bot, Loader2, Sparkles } from "lucide-react";
import { SlotEntry } from "@/components/timetable/TimetableGrid";

interface SectionSolverRibbonProps {
  selectedSection?: string;
  entries?: SlotEntry[];
  solverState: {
    isSolving: boolean;
    isComplete: boolean;
    message?: string;
  };
  onRunSolver: (engine: string) => void;
  showSectionMetrics?: boolean;
}

export const SectionSolverRibbon: React.FC<SectionSolverRibbonProps> = ({
  selectedSection,
  entries = [],
  solverState,
  onRunSolver,
  showSectionMetrics = false,
}) => {
  const clashCount = entries.filter((e) => e.hasClash).length;
  const labCount = entries.filter((e) => e.subjectType === "P").length;

  return (
    <div className={`w-full ${showSectionMetrics ? "grid grid-cols-1 lg:grid-cols-3 gap-3" : ""}`}>
      {/* Optional Section Live Metrics (only shown if requested) */}
      {showSectionMetrics && selectedSection && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-3.5 shadow-sm flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400 border border-amber-200 dark:border-amber-800">
              <AlertTriangle className="w-4 h-4" />
            </div>
            <div>
              <h3 className="font-extrabold text-xs text-slate-800 dark:text-slate-200">
                Section {selectedSection}
              </h3>
              <div className="flex items-center gap-3 mt-1 text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                <span>Total: <strong className="text-slate-900 dark:text-white">{entries.length}</strong></span>
                <span>•</span>
                <span>Labs: <strong className="text-purple-600 dark:text-purple-400">{labCount}</strong></span>
              </div>
            </div>
          </div>

          <div className={`px-3 py-1.5 rounded-xl text-xs font-black border flex items-center gap-1.5 ${
            clashCount > 0
              ? 'bg-rose-50 dark:bg-rose-950/60 text-rose-600 border-rose-200 dark:border-rose-800 animate-pulse'
              : 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 border-emerald-200 dark:border-emerald-800'
          }`}>
            {clashCount > 0 ? (
              <>
                <AlertTriangle className="w-3.5 h-3.5" />
                <span>{clashCount} Clashes</span>
              </>
            ) : (
              <>
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
                <span>0 Clashes</span>
              </>
            )}
          </div>
        </div>
      )}

      {/* CP-SAT Solver Control Card */}
      <div className={`${showSectionMetrics ? "lg:col-span-2" : "w-full"} bg-gradient-to-r from-slate-950 via-slate-900 to-indigo-950 border border-indigo-800/40 rounded-2xl p-3.5 sm:p-4 shadow-md text-white flex flex-col sm:flex-row items-center justify-between gap-4`}>
        <div className="flex items-center gap-3">
          <div className={`p-2.5 rounded-xl shrink-0 ${solverState.isComplete ? 'bg-emerald-600' : solverState.isSolving ? 'bg-purple-600 animate-pulse' : 'bg-blue-600'}`}>
            {solverState.isSolving ? <Loader2 className="w-5 h-5 animate-spin" /> : solverState.isComplete ? <CheckCircle2 className="w-5 h-5" /> : <Bot className="w-5 h-5" />}
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="font-extrabold text-sm leading-tight text-white">Google OR-Tools CP-SAT</h3>
              <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-md bg-blue-500/20 text-blue-300 border border-blue-500/30">
                8 THREADS
              </span>
            </div>
            <p className="text-[11px] text-slate-300 mt-0.5 truncate max-w-md">
              {solverState.message || "Fast parallel constraint engine ready to optimize full section cohort."}
            </p>
          </div>
        </div>

        <button
          onClick={() => onRunSolver('CP-SAT')}
          disabled={solverState.isSolving}
          className="w-full sm:w-auto shrink-0 inline-flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-500 disabled:bg-slate-700 text-white font-black text-xs px-5 py-2.5 rounded-xl transition-all shadow-md cursor-pointer"
        >
          {solverState.isSolving ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" /> Solving...
            </>
          ) : (
            <>
              <Sparkles className="w-3.5 h-3.5 text-blue-200" /> Run AI Solver Engine
            </>
          )}
        </button>
      </div>
    </div>
  );
};
