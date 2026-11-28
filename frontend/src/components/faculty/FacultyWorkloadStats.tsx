'use client';

import React from 'react';
import { Users, Clock, Award, Shield } from 'lucide-react';

interface FacultyWorkloadStatsProps {
  kpiStats: {
    total: number;
    profs: number;
    assoc: number;
    asst: number;
    avgLoad: string;
  };
}

export function FacultyWorkloadStats({ kpiStats }: FacultyWorkloadStatsProps) {
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
      <div className="bg-white dark:bg-slate-900 bg-gradient-to-br from-blue-50/80 via-white to-white dark:from-blue-950/40 dark:via-slate-900 dark:to-slate-900 border border-blue-200 dark:border-blue-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-blue-700 dark:text-blue-400">
            Faculty Headcount
          </span>
          <div className="w-8 h-8 rounded-xl bg-blue-100 dark:bg-blue-500/10 text-blue-600 dark:text-blue-400 flex items-center justify-center">
            <Users className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-slate-900 dark:text-white">{kpiStats.total}</span>
          <span className="text-xs text-slate-600 dark:text-slate-400 font-medium">instructors</span>
        </div>
        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">
          {kpiStats.profs} Profs • {kpiStats.assoc} Assoc • {kpiStats.asst} Asst
        </p>
      </div>

      <div className="bg-white dark:bg-slate-900 bg-gradient-to-br from-indigo-50/80 via-white to-white dark:from-indigo-950/40 dark:via-slate-900 dark:to-slate-900 border border-indigo-200 dark:border-indigo-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-indigo-700 dark:text-indigo-400">
            Avg Teaching Load
          </span>
          <div className="w-8 h-8 rounded-xl bg-indigo-100 dark:bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 flex items-center justify-center">
            <Clock className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-slate-900 dark:text-white">{kpiStats.avgLoad}</span>
          <span className="text-xs text-indigo-700 dark:text-indigo-300 font-medium">hrs / faculty</span>
        </div>
        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">Calculated from the selected timetable version</p>
      </div>

      <div className="bg-white dark:bg-slate-900 bg-gradient-to-br from-purple-50/80 via-white to-white dark:from-purple-950/40 dark:via-slate-900 dark:to-slate-900 border border-purple-200 dark:border-purple-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-purple-700 dark:text-purple-400">
            Professor Quotas
          </span>
          <div className="w-8 h-8 rounded-xl bg-purple-100 dark:bg-purple-500/10 text-purple-600 dark:text-purple-400 flex items-center justify-center">
            <Award className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-slate-900 dark:text-white">12 – 14h</span>
          <span className="text-xs text-purple-700 dark:text-purple-300 font-medium">capped</span>
        </div>
        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">Policy benchmark; individual relief may differ</p>
      </div>

      <div className="bg-white dark:bg-slate-900 bg-gradient-to-br from-emerald-50/80 via-white to-white dark:from-emerald-950/40 dark:via-slate-900 dark:to-slate-900 border border-emerald-200 dark:border-emerald-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-400">
            Solver HC-02 Shield
          </span>
          <div className="w-8 h-8 rounded-xl bg-emerald-100 dark:bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
            <Shield className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-lg font-black text-slate-700 dark:text-slate-300">Not evaluated</span>
        </div>
        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">Run a version-scoped compliance audit</p>
      </div>
    </div>
  );
}
