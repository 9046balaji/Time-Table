"use client";

import React, { useState, useEffect } from "react";
import { analyticsApi } from "@/lib/api";

export interface HourlySlotOccupancy {
  period: string; // "P1 (08:15-09:05)", ...
  occupancyRate: number; // 0-100
  occupiedRooms?: number;
  totalRooms?: number;
}

interface RoomUtilizationHeatmapProps {
  slots?: HourlySlotOccupancy[];
  versionId?: number;
}

const PERIOD_LABELS: Record<number, string> = {
  1: "P1 (08:15-09:05)",
  2: "P2 (09:05-09:55)",
  3: "P3 (10:10-11:00)",
  4: "P4 (11:00-11:50)",
  5: "P5 (11:50-12:40)",
  6: "P6 (13:40-14:30)",
  7: "P7 (14:30-15:20)",
  8: "P8 (15:20-16:05)",
};

export const RoomUtilizationHeatmap: React.FC<RoomUtilizationHeatmapProps> = ({ slots: propSlots, versionId }) => {
  const [liveSlots, setLiveSlots] = useState<HourlySlotOccupancy[]>([]);
  const [peakPeriod, setPeakPeriod] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);

  useEffect(() => {
    if (propSlots && propSlots.length > 0) {
      setLiveSlots(propSlots);
      return;
    }

    setLoading(true);
    analyticsApi.getSpace(versionId)
      .then((res) => {
        const data = res?.data || res;
        const matrix: any[] = data?.occupancy_heatmap || [];
        if (matrix.length > 0) {
          // Aggregate period occupancy across all days
          const totalVenuesCount = Number(data?.total_venues) || 0;
          const periodTotals: Record<number, { sumRate: number; count: number; occupied: number; total: number }> = {};
          for (let p = 1; p <= 8; p++) {
            periodTotals[p] = { sumRate: 0, count: 0, occupied: 0, total: totalVenuesCount };
          }

          matrix.forEach((dayRow: any) => {
            (dayRow.slots || []).forEach((s: any) => {
              const p = Number(s.period);
              if (periodTotals[p]) {
                periodTotals[p].sumRate += Number(s.rate || 0);
                periodTotals[p].count += 1;
                periodTotals[p].occupied += Number(s.occupied_rooms || 0);
                if (s.total_rooms) periodTotals[p].total = Number(s.total_rooms);
              }
            });
          });

          const computedSlots: HourlySlotOccupancy[] = [];
          let maxRate = -1;
          let maxP = "";

          for (let p = 1; p <= 8; p++) {
            const item = periodTotals[p];
            const avgRate = item.count > 0 ? Math.round(item.sumRate / item.count) : 0;
            const avgOcc = item.count > 0 ? Math.round(item.occupied / item.count) : 0;
            const label = PERIOD_LABELS[p] || `P${p}`;
            computedSlots.push({
              period: label,
              occupancyRate: Math.min(100, avgRate),
              occupiedRooms: avgOcc,
              totalRooms: item.total,
            });
            if (avgRate > maxRate) {
              maxRate = avgRate;
              maxP = `P${p} (${avgRate}%)`;
            }
          }

          setLiveSlots(computedSlots);
          setPeakPeriod(maxP);
        } else {
          setLiveSlots([]);
        }
      })
      .catch(() => {
        setLiveSlots([]);
      })
      .finally(() => {
        setLoading(false);
      });
  }, [propSlots, versionId]);

  const displaySlots = propSlots && propSlots.length > 0 ? propSlots : liveSlots;

  if (loading) {
    return (
      <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none space-y-4 animate-pulse">
        <div className="h-6 bg-slate-200 dark:bg-slate-800 rounded w-1/3" />
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 pt-2">
          {[1, 2, 3, 4, 5, 6, 7, 8].map((i) => (
            <div key={i} className="h-20 bg-slate-100 dark:bg-slate-800/60 rounded-lg" />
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
            Period-Wise Room Occupancy Matrix Heatmap
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Average hourly venue utilization rates grounded in live PostgreSQL records (Periods 1 to 8)
          </p>
        </div>
        {peakPeriod && (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
            Peak Occupancy: {peakPeriod}
          </span>
        )}
      </div>

      {displaySlots.length === 0 ? (
        <div className="p-6 text-center text-xs text-slate-500 dark:text-slate-400 bg-slate-50 dark:bg-slate-800/40 rounded-xl">
          No room occupancy records available for the active timetable.
        </div>
      ) : (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 pt-2">
          {displaySlots.map((s, idx) => {
            const bgClass =
              s.occupancyRate >= 95
                ? "bg-red-50 dark:bg-red-950/40 border-red-200 dark:border-red-800 text-red-900 dark:text-red-200"
                : s.occupancyRate >= 80
                ? "bg-amber-50 dark:bg-amber-950/40 border-amber-200 dark:border-amber-800 text-amber-900 dark:text-amber-200"
                : "bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800 text-emerald-900 dark:text-emerald-200";

            return (
              <div key={idx} className={`p-3 rounded-lg border space-y-1 ${bgClass}`}>
                <div className="text-[11px] font-semibold text-slate-700 dark:text-slate-300">{s.period}</div>
                <div className="flex items-baseline justify-between">
                  <span className="text-lg font-bold">{s.occupancyRate}%</span>
                  <span className="text-[10px] font-medium text-slate-500 dark:text-slate-400">
                    {s.occupiedRooms !== undefined ? `${s.occupiedRooms}/${s.totalRooms || 'All'} Venues` : "Occupied"}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
