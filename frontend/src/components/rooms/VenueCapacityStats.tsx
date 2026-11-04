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
    <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
      <div className="bg-gradient-to-br from-emerald-950/40 via-slate-900 to-slate-900 border border-emerald-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">Total Venues</span>
          <div className="w-8 h-8 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center">
            <Building2 className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-white">{stats.totalVenues}</span>
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">registered</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
          {stats.classVenues} Classrooms • {stats.labVenues} Labs
        </p>
      </div>

      <div className="bg-gradient-to-br from-teal-950/40 via-slate-900 to-slate-900 border border-teal-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-teal-400">Total Seating</span>
          <div className="w-8 h-8 rounded-xl bg-teal-500/10 text-teal-400 flex items-center justify-center">
            <Users className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-white">{stats.totalCapacity.toLocaleString()}</span>
          <span className="text-xs text-teal-300 font-medium">seats</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
          Avg {Math.round(stats.totalCapacity / (stats.totalVenues || 1))} seats/venue
        </p>
      </div>

      <div className="bg-gradient-to-br from-amber-950/40 via-slate-900 to-slate-900 border border-amber-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-amber-400">GPU Compute Labs</span>
          <div className="w-8 h-8 rounded-xl bg-amber-500/10 text-amber-400 flex items-center justify-center">
            <Cpu className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-white">{stats.gpuVenues}</span>
          <span className="text-xs text-amber-300 font-medium">AFTF Rigs</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">AFTF-12, 13, 14 GPU clusters</p>
      </div>

      <div className="bg-gradient-to-br from-blue-950/40 via-slate-900 to-slate-900 border border-blue-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-bold uppercase tracking-wider text-blue-400">Solver Shield (HC-01)</span>
          <div className="w-8 h-8 rounded-xl bg-blue-500/10 text-blue-400 flex items-center justify-center">
            <Shield className="w-4 h-4" />
          </div>
        </div>
        <div className="mt-2 flex items-baseline gap-2">
          <span className="text-2xl font-black text-emerald-400">100%</span>
          <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">Zero Double-Booking</span>
        </div>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">OR-Tools hard room constraint active</p>
      </div>
    </div>
  );
};
