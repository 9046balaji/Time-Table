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
      <div className="bg-gradient-to-br from-blue-950/40 via-slate-900 to-slate-900 border border-blue-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-blue-400">
            Faculty Headcount
          </span>
          <div className="w-8 h-8 rounded-xl bg-blue-500/10 text-blue-400 flex items-center justify-center">
            <Users className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-white">{kpiStats.total}</span>
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">instructors</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
          {kpiStats.profs} Profs • {kpiStats.assoc} Assoc • {kpiStats.asst} Asst
        </p>
      </div>

      <div className="bg-gradient-to-br from-indigo-950/40 via-slate-900 to-slate-900 border border-indigo-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-indigo-400">
            Avg Teaching Load
          </span>
          <div className="w-8 h-8 rounded-xl bg-indigo-500/10 text-indigo-400 flex items-center justify-center">
            <Clock className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-white">{kpiStats.avgLoad}</span>
          <span className="text-xs text-indigo-300 font-medium">hrs / faculty</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">Within standard university limits</p>
      </div>

      <div className="bg-gradient-to-br from-purple-950/40 via-slate-900 to-slate-900 border border-purple-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-purple-400">
            Professor Quotas
          </span>
          <div className="w-8 h-8 rounded-xl bg-purple-500/10 text-purple-400 flex items-center justify-center">
            <Award className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-white">12 – 14h</span>
          <span className="text-xs text-purple-300 font-medium">capped</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">Dedicated research window protected</p>
      </div>

      <div className="bg-gradient-to-br from-emerald-950/40 via-slate-900 to-slate-900 border border-emerald-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">
            Solver HC-02 Shield
          </span>
          <div className="w-8 h-8 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center">
            <Shield className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-emerald-400">100%</span>
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">Zero Overlaps</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">OR-Tools mathematical guarantee</p>
      </div>
    </div>
  );
}
