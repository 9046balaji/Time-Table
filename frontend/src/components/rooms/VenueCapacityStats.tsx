"use client";

import React from "react";
import { Building2, Users, Cpu, Shield } from "lucide-react";

export interface VenueKpiStats {
  totalVenues: number;
  totalCapacity: number;
  labVenues: number;
  gpuVenues: number;
  classVenues: number;
}

interface VenueCapacityStatsProps {
  stats: VenueKpiStats;
}

export const VenueCapacityStats: React.FC<VenueCapacityStatsProps> = ({ stats }) => {
  return (
    <div className="grid grid-cols-1 min-[480px]:grid-cols-2 md:grid-cols-4 gap-3.5">
      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">Total Venues</span>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] text-[#533afd] dark:border-[#23252a] dark:bg-[#141516] dark:text-indigo-400">
            <Building2 className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-bold tracking-tight tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{stats.totalVenues}</span>
          <span className="text-xs font-medium text-[#475569] dark:text-[#8a8f98]">registered</span>
        </div>
        <p className="mt-1 text-[11px] text-[#475569] dark:text-[#8a8f98] tabular-nums">
          {stats.classVenues} Classrooms · {stats.labVenues} Labs
        </p>
      </div>

      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">Total Seating</span>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] text-teal-600 dark:border-[#23252a] dark:bg-[#141516] dark:text-teal-400">
            <Users className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-bold tracking-tight tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{stats.totalCapacity.toLocaleString()}</span>
          <span className="text-xs font-medium text-[#475569] dark:text-[#8a8f98]">seats</span>
        </div>
        <p className="mt-1 text-[11px] text-[#475569] dark:text-[#8a8f98] tabular-nums">
          Avg {Math.round(stats.totalCapacity / (stats.totalVenues || 1))} seats/venue
        </p>
      </div>

      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">GPU Compute Labs</span>
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] text-amber-600 dark:border-[#23252a] dark:bg-[#141516] dark:text-amber-400">
            <Cpu className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-bold tracking-tight tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{stats.gpuVenues}</span>
          <span className="text-xs font-medium text-[#475569] dark:text-[#8a8f98]">GPU venues</span>
        </div>
        <p className="mt-1 text-[11px] text-[#475569] dark:text-[#8a8f98]">Flagged for high-GPU practical labs</p>
      </div>

      <div className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-[#475569] dark:text-[#8a8f98]">Solver HC-01 Shield</span>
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
