"use client";

import React, { useState, useEffect } from "react";
import { analyticsApi } from "@/lib/api";

export interface RankWorkloadSummary {
  rank: string;
  totalFaculty: number;
  maxCapHours: number;
  avgAssignedHours: number;
  utilizationRate: number; // 0-100
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function finiteNumber(value: unknown): number | undefined {
  const parsed = typeof value === 'number' ? value : typeof value === 'string' && value.trim() ? Number(value) : NaN;
  return Number.isFinite(parsed) ? parsed : undefined;
}

interface FacultyWorkloadChartProps {
  ranks?: RankWorkloadSummary[];
  versionId?: number;
}

export const FacultyWorkloadChart: React.FC<FacultyWorkloadChartProps> = ({ ranks: propRanks, versionId }) => {
  const [liveRanks, setLiveRanks] = useState<RankWorkloadSummary[]>([]);
  const [loading, setLoading] = useState<boolean>(false);

  useEffect(() => {
    if (propRanks && propRanks.length > 0) {
      setLiveRanks(propRanks);
      return;
    }

    setLoading(true);
    analyticsApi.getFaculty(versionId)
      .then((res) => {
        const data = res?.data || res;
        const complianceList: unknown[] = Array.isArray(data?.aicte_cap_compliance) ? data.aicte_cap_compliance : [];
        if (complianceList.length > 0) {
          const mapped: RankWorkloadSummary[] = complianceList.flatMap((item) => {
            if (!isRecord(item)) return [];
            const cap = finiteNumber(item.aicte_cap);
            const assigned = finiteNumber(item.assigned_hours);
            const facultyCount = finiteNumber(item.faculty_count);
            if (cap == null || cap <= 0 || assigned == null || facultyCount == null || facultyCount <= 0) return [];
            return [{
              rank: typeof item.cadre === 'string' && item.cadre.trim() ? item.cadre : 'Unspecified cadre',
              totalFaculty: facultyCount,
              maxCapHours: cap,
              avgAssignedHours: Number(assigned.toFixed(1)),
              utilizationRate: Math.min(100, Math.round((assigned / cap) * 100)),
            }];
          });
          setLiveRanks(mapped);
        } else {
          setLiveRanks([]);
        }
      })
      .catch(() => {
        setLiveRanks([]);
      })
      .finally(() => {
        setLoading(false);
      });
  }, [propRanks, versionId]);

  const displayRanks = propRanks && propRanks.length > 0 ? propRanks : liveRanks;
  const totalMonitored = displayRanks.reduce((acc, r) => acc + r.totalFaculty, 0);

  if (loading) {
    return (
      <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none space-y-4 animate-pulse">
        <div className="h-6 bg-slate-200 dark:bg-slate-800 rounded w-1/3" />
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-28 bg-slate-100 dark:bg-slate-800/60 rounded-xl" />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-base font-semibold text-slate-900 dark:text-white">
            Faculty Rank &amp; Teaching Workload Distribution
          </h3>
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Reported teaching workload by cadre. This view does not evaluate statutory compliance.
          </p>
        </div>
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800">
          {totalMonitored > 0 ? `${totalMonitored} faculty represented` : "Workload data not measured"}
        </span>
      </div>

      {displayRanks.length === 0 ? (
        <div className="p-6 text-center text-xs text-slate-600 dark:text-slate-400 bg-slate-50 dark:bg-slate-800/40 rounded-xl">
          No complete faculty workload records are available for this version; compliance is not measured.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2">
          {displayRanks.map((r, idx) => {
            const colorClass =
              r.rank.toLowerCase().includes("prof") && !r.rank.toLowerCase().includes("assist") && !r.rank.toLowerCase().includes("assoc")
                ? "bg-purple-600"
                : r.rank.toLowerCase().includes("assoc")
                ? "bg-blue-600"
                : "bg-emerald-600";

            return (
              <div key={idx} className="p-4 bg-slate-50 dark:bg-slate-800/50 rounded-xl border border-slate-100 dark:border-slate-800 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-900 dark:text-white truncate max-w-[130px]">{r.rank}</span>
                  <span className="text-xs font-semibold px-2 py-0.5 rounded bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300">
                    {r.totalFaculty} Faculty
                  </span>
                </div>

                <div className="space-y-1">
                  <div className="flex items-baseline justify-between text-xs">
                    <span className="text-slate-600 dark:text-slate-400">Avg Assigned</span>
                    <span className="font-semibold text-slate-900 dark:text-white">
                      {r.avgAssignedHours}h / {r.maxCapHours}h
                    </span>
                  </div>
                  <div className="w-full bg-slate-200 dark:bg-slate-700 rounded-full h-2 overflow-hidden">
                    <div
                      className={`h-full ${colorClass} transition-[width,height,background-color,border-color] duration-500`}
                      style={{ width: `${Math.min(100, r.utilizationRate)}%` }}
                    />
                  </div>
                </div>

                <div className="flex items-center justify-between text-[11px] text-slate-600 dark:text-slate-400 pt-1">
                  <span>Max Cap: {r.maxCapHours} hrs/wk</span>
                  <span className="text-slate-600 dark:text-slate-400 font-medium">Compliance not evaluated</span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
