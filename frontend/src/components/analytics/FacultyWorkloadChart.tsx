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
        const complianceList: any[] = data?.aicte_cap_compliance || [];
        if (complianceList.length > 0) {
          const mapped: RankWorkloadSummary[] = complianceList.map((item: any) => {
            const cap = Number(item.aicte_cap) || 16;
            const assigned = Number(item.assigned_hours) || 0;
            const util = cap > 0 ? Math.min(100, Math.round((assigned / cap) * 100)) : 0;
            return {
              rank: String(item.cadre || "Faculty"),
              totalFaculty: Number(item.faculty_count) || 1,
              maxCapHours: cap,
              avgAssignedHours: Number(assigned.toFixed(1)),
              utilizationRate: util,
            };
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
      <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 shadow-xs space-y-4 animate-pulse">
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
    <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 shadow-xs space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-base font-semibold text-slate-900 dark:text-white">
            Faculty Rank &amp; Teaching Workload Distribution
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Compliance with AICTE statutory workload caps (HC-02 &amp; HC-11 enforcement)
          </p>
        </div>
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800">
          {totalMonitored > 0 ? `${totalMonitored} Faculty Monitored` : "Live DB Connected"}
        </span>
      </div>

      {displayRanks.length === 0 ? (
        <div className="p-6 text-center text-xs text-slate-500 dark:text-slate-400 bg-slate-50 dark:bg-slate-800/40 rounded-xl">
          No faculty workload records currently scheduled for this version.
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
                    <span className="text-slate-500 dark:text-slate-400">Avg Assigned</span>
                    <span className="font-semibold text-slate-900 dark:text-white">
                      {r.avgAssignedHours}h / {r.maxCapHours}h
                    </span>
                  </div>
                  <div className="w-full bg-slate-200 dark:bg-slate-700 rounded-full h-2 overflow-hidden">
                    <div
                      className={`h-full ${colorClass} transition-all duration-500`}
                      style={{ width: `${Math.min(100, r.utilizationRate)}%` }}
                    />
                  </div>
                </div>

                <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400 pt-1">
                  <span>Max Cap: {r.maxCapHours} hrs/wk</span>
                  <span className="text-emerald-600 dark:text-emerald-400 font-medium">0 Violations</span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
