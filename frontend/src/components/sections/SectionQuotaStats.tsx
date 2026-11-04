"use client";

import React from "react";
import { Users, GraduationCap, BookOpen, Shield } from "lucide-react";

export interface SectionKpiStats {
  totalSections: number;
  totalStudents: number;
  y2Count: number;
  y3Count: number;
  y4Count: number;
}

interface SectionQuotaStatsProps {
  stats: SectionKpiStats;
}

export const SectionQuotaStats: React.FC<SectionQuotaStatsProps> = ({ stats }) => {
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
      <div className="bg-gradient-to-br from-amber-950/40 via-slate-900 to-slate-900 border border-amber-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-amber-400">Section Cohorts</span>
          <div className="w-8 h-8 rounded-xl bg-amber-500/10 text-amber-400 flex items-center justify-center">
            <Users className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-white">{stats.totalSections}</span>
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">cohorts</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
          Y2: {stats.y2Count} • Y3: {stats.y3Count} • Y4: {stats.y4Count}
        </p>
      </div>

      <div className="bg-gradient-to-br from-orange-950/40 via-slate-900 to-slate-900 border border-orange-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-orange-400">Total Enrollment</span>
          <div className="w-8 h-8 rounded-xl bg-orange-500/10 text-orange-400 flex items-center justify-center">
            <GraduationCap className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-white">{stats.totalStudents.toLocaleString()}</span>
          <span className="text-xs text-orange-300 font-medium">students</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">Avg 60–66 per class section</p>
      </div>

      <div className="bg-gradient-to-br from-blue-950/40 via-slate-900 to-slate-900 border border-blue-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-blue-400">2nd Year Quota</span>
          <div className="w-8 h-8 rounded-xl bg-blue-500/10 text-blue-400 flex items-center justify-center">
            <BookOpen className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-white">36 Slots</span>
          <span className="text-xs text-blue-300 font-medium">+ Lib + IIC</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">6 teaching periods/day (MON–SAT)</p>
      </div>

      <div className="bg-gradient-to-br from-emerald-950/40 via-slate-900 to-slate-900 border border-emerald-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">Solver HC-03 Shield</span>
          <div className="w-8 h-8 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center">
            <Shield className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-emerald-400">100%</span>
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">Zero Cohort Clashes</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">No dual period allocation per section</p>
      </div>
    </div>
  );
};
