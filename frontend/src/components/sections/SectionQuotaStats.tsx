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
  const avgStrength = Math.round(stats.totalStudents / (stats.totalSections || 1));
  return (
    <div className="grid grid-cols-1 min-[480px]:grid-cols-2 md:grid-cols-4 gap-3.5">
      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">Section Cohorts</span>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] text-[#533afd] dark:border-[#23252a] dark:bg-[#141516] dark:text-indigo-400">
            <Users className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-bold tracking-tight tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{stats.totalSections}</span>
          <span className="text-xs font-medium text-[#475569] dark:text-[#8a8f98]">cohorts</span>
        </div>
        <p className="mt-1 text-[11px] text-[#475569] dark:text-[#8a8f98] tabular-nums">
          Y2: {stats.y2Count} · Y3: {stats.y3Count} · Y4: {stats.y4Count}
        </p>
      </div>

      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">Recorded Strength</span>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] text-amber-600 dark:border-[#23252a] dark:bg-[#141516] dark:text-amber-400">
            <GraduationCap className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-bold tracking-tight tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{stats.totalStudents.toLocaleString()}</span>
          <span className="text-xs font-medium text-[#475569] dark:text-[#8a8f98]">seats planned</span>
        </div>
        <p className="mt-1 text-[11px] text-[#475569] dark:text-[#8a8f98] tabular-nums">Avg {avgStrength} per configured section</p>
      </div>

      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">Cohort Breakdown</span>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] text-blue-600 dark:border-[#23252a] dark:bg-[#141516] dark:text-blue-400">
            <BookOpen className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-bold tracking-tight tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{stats.y2Count + stats.y3Count + stats.y4Count}</span>
          <span className="text-xs font-medium text-[#475569] dark:text-[#8a8f98]">Y2–Y4 sections</span>
        </div>
        <p className="mt-1 text-[11px] text-[#475569] dark:text-[#8a8f98]">Year-level quotas set per section record</p>
      </div>

      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">Solver HC-03 Shield</span>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] text-emerald-600 dark:border-[#23252a] dark:bg-[#141516] dark:text-emerald-400">
            <Shield className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-lg font-bold tracking-tight text-[#0d253d] dark:text-[#f7f8f8]">Not evaluated</span>
        </div>
        <p className="mt-1 text-[11px] text-[#475569] dark:text-[#8a8f98]">Run a version-scoped compliance audit</p>
      </div>
    </div>
  );
};
