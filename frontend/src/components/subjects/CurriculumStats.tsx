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
    <div className="grid grid-cols-1 min-[480px]:grid-cols-2 md:grid-cols-4 gap-3.5">
      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">Total Courses</span>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] text-[#533afd] dark:border-[#23252a] dark:bg-[#141516] dark:text-indigo-400">
            <BookOpen className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-bold tracking-tight tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{stats.totalCourses}</span>
          <span className="text-xs font-medium text-[#475569] dark:text-[#8a8f98]">registered</span>
        </div>
        <p className="mt-1 text-[11px] text-[#475569] dark:text-[#8a8f98] tabular-nums">
          {stats.lecCourses} Lecture Modules · {stats.labCourses} Labs
        </p>
      </div>

      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">Contact Hours</span>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] text-blue-600 dark:border-[#23252a] dark:bg-[#141516] dark:text-blue-400">
            <Clock className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-bold tracking-tight tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{stats.totalHours}</span>
          <span className="text-xs font-medium text-[#475569] dark:text-[#8a8f98]">hrs / week</span>
        </div>
        <p className="mt-1 text-[11px] text-[#475569] dark:text-[#8a8f98]">Catalog weekly hours summed across courses</p>
      </div>

      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">GPU Labs Required</span>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] text-amber-600 dark:border-[#23252a] dark:bg-[#141516] dark:text-amber-400">
            <Cpu className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-bold tracking-tight tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{stats.gpuCourses}</span>
          <span className="text-xs font-medium text-[#475569] dark:text-[#8a8f98]">GPU courses</span>
        </div>
        <p className="mt-1 text-[11px] text-[#475569] dark:text-[#8a8f98]">Modules flagged for GPU compute venues</p>
      </div>

      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">HC-08 Span Policy</span>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] text-emerald-600 dark:border-[#23252a] dark:bg-[#141516] dark:text-emerald-400">
            <Shield className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-lg font-bold tracking-tight text-[#0d253d] dark:text-[#f7f8f8]">1–2 periods</span>
        </div>
        <p className="mt-1 text-[11px] text-[#475569] dark:text-[#8a8f98]">Configured practical span cap for new edits</p>
      </div>
    </div>
  );
};
