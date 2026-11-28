"use client";

import React from "react";
import { BookOpen, Clock, Cpu, Shield } from "lucide-react";

export interface CurriculumKpiStats {
  totalCourses: number;
  totalHours: number;
  labCourses: number;
  gpuCourses: number;
  lecCourses: number;
}

interface CurriculumStatsProps {
  stats: CurriculumKpiStats;
}

export const CurriculumStats: React.FC<CurriculumStatsProps> = ({ stats }) => {
  return (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
      <div className="bg-white dark:bg-slate-900 bg-gradient-to-br from-purple-50/80 via-white to-white dark:from-purple-950/40 dark:via-slate-900 dark:to-slate-900 border border-purple-200 dark:border-purple-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-purple-700 dark:text-purple-400">Total Courses</span>
          <div className="w-8 h-8 rounded-xl bg-purple-100 dark:bg-purple-500/10 text-purple-600 dark:text-purple-400 flex items-center justify-center">
            <BookOpen className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-slate-900 dark:text-white">{stats.totalCourses}</span>
          <span className="text-xs text-slate-600 dark:text-slate-400 font-medium">registered</span>
        </div>
        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">
          {stats.lecCourses} Lecture Modules • {stats.labCourses} Labs
        </p>
      </div>

      <div className="bg-white dark:bg-slate-900 bg-gradient-to-br from-indigo-50/80 via-white to-white dark:from-indigo-950/40 dark:via-slate-900 dark:to-slate-900 border border-indigo-200 dark:border-indigo-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-indigo-700 dark:text-indigo-400">Contact Hours</span>
          <div className="w-8 h-8 rounded-xl bg-indigo-100 dark:bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 flex items-center justify-center">
            <Clock className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-slate-900 dark:text-white">{stats.totalHours}</span>
          <span className="text-xs text-indigo-700 dark:text-indigo-300 font-medium">hrs / week</span>
        </div>
        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">Cumulative departmental workload</p>
      </div>

      <div className="bg-white dark:bg-slate-900 bg-gradient-to-br from-amber-50/80 via-white to-white dark:from-amber-950/40 dark:via-slate-900 dark:to-slate-900 border border-amber-200 dark:border-amber-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-amber-700 dark:text-amber-400">GPU Labs Required</span>
          <div className="w-8 h-8 rounded-xl bg-amber-100 dark:bg-amber-500/10 text-amber-600 dark:text-amber-400 flex items-center justify-center">
            <Cpu className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-slate-900 dark:text-white">{stats.gpuCourses}</span>
          <span className="text-xs text-amber-700 dark:text-amber-300 font-medium">AI/ML Core</span>
        </div>
        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">DL, CV, MLOP, GenAI compute modules</p>
      </div>

      <div className="bg-white dark:bg-slate-900 bg-gradient-to-br from-emerald-50/80 via-white to-white dark:from-emerald-950/40 dark:via-slate-900 dark:to-slate-900 border border-emerald-200 dark:border-emerald-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-400">Solver HC-08 Policy</span>
          <div className="w-8 h-8 rounded-xl bg-emerald-100 dark:bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
            <Shield className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-emerald-700 dark:text-emerald-400">100%</span>
          <span className="text-xs text-slate-600 dark:text-slate-400 font-medium">Horizontal Lab Span</span>
        </div>
        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">2–3 continuous periods strictly grouped</p>
      </div>
    </div>
  );
};
