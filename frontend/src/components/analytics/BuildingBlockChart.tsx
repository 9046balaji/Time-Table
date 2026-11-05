"use client";

import React, { useState, useEffect } from "react";
import { analyticsApi, timetableApi } from "@/lib/api";

export interface BuildingBlockData {
  name: string;
  classrooms: number;
  computerLabs: number;
  gpuLabs: number;
  totalCapacity: number;
  occupancyRate: number; // 0-100
}

interface BuildingBlockChartProps {
  blocks?: BuildingBlockData[];
}

export const BuildingBlockChart: React.FC<BuildingBlockChartProps> = ({ blocks: propBlocks }) => {
  const [dbBlocks, setDbBlocks] = useState<BuildingBlockData[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (propBlocks && propBlocks.length > 0) return;

    setLoading(true);
    analyticsApi.getSpace()
      .then((res) => {
        const liveBlocks = res.data?.building_blocks;
        if (Array.isArray(liveBlocks) && liveBlocks.length > 0) {
          setDbBlocks(liveBlocks);
          return;
        }

        // Fallback to room query if space analytics is empty
        return timetableApi.getRooms().then((roomRes) => {
          const rooms: any[] = Array.isArray(roomRes.data) ? roomRes.data : [];
          if (!rooms.length) return;

          const blockMap = new Map<string, { classrooms: number; computerLabs: number; gpuLabs: number; totalCapacity: number }>();

          rooms.forEach((r) => {
            const rawBlock = String(r.block || "Aryabhatta Bhavan / U-Block").trim();
            if (!blockMap.has(rawBlock)) {
              blockMap.set(rawBlock, { classrooms: 0, computerLabs: 0, gpuLabs: 0, totalCapacity: 0 });
            }
            const b = blockMap.get(rawBlock)!;
            const cap = Number(r.capacity) || 60;
            b.totalCapacity += cap;

            const rType = String(r.room_type || r.type || "").toLowerCase();
            const isGpu = Boolean(r.gpu_capable) || String(r.room_type || "").toLowerCase() === "gpu_lab";
            if (isGpu) {
              b.gpuLabs += 1;
            } else if (rType.includes("lab")) {
              b.computerLabs += 1;
            } else {
              b.classrooms += 1;
            }
          });

          const computed: BuildingBlockData[] = Array.from(blockMap.entries()).map(([name, data]) => {
            return {
              name,
              classrooms: data.classrooms,
              computerLabs: data.computerLabs,
              gpuLabs: data.gpuLabs,
              totalCapacity: data.totalCapacity,
              occupancyRate: 0,
            };
          });

          computed.sort((a, b) => b.totalCapacity - a.totalCapacity);
          setDbBlocks(computed);
        });
      })
      .catch(() => {
        setDbBlocks([]);
      })
      .finally(() => setLoading(false));
  }, [propBlocks]);

  const blocks = propBlocks && propBlocks.length > 0 ? propBlocks : dbBlocks;

  const totalClassrooms = blocks.reduce((acc, b) => acc + b.classrooms, 0);
  const totalLabs = blocks.reduce((acc, b) => acc + b.computerLabs, 0);
  const totalGpuLabs = blocks.reduce((acc, b) => acc + b.gpuLabs, 0);
  const totalCapacity = blocks.reduce((acc, b) => acc + b.totalCapacity, 0);
  const avgOccupancy = blocks.length
    ? Math.round(blocks.reduce((acc, b) => acc + b.occupancyRate, 0) / blocks.length)
    : 0;

  return (
    <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4 shadow-sm space-y-3">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-sm font-bold text-slate-900 dark:text-white">
            Building Block &amp; Venue Capacity
          </h3>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            Real-time block occupancy &amp; seat distribution from PostgreSQL DB
          </p>
        </div>
        <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
          {loading ? "Loading DB..." : `${blocks.length} Blocks • ${totalCapacity.toLocaleString()} Seats`}
        </span>
      </div>

      {/* Compact Block List */}
      <div className="space-y-1 pt-1">
        {blocks.map((b, idx) => (
          <div
            key={idx}
            className="flex items-center justify-between gap-3 py-1.5 px-2 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-800/60 transition-colors border border-transparent hover:border-slate-200 dark:hover:border-slate-700/60"
          >
            {/* Block Info */}
            <div className="flex items-center gap-2 min-w-0 flex-1">
              <span className="text-xs font-semibold text-slate-800 dark:text-slate-200 truncate max-w-[170px]" title={b.name}>
                {b.name}
              </span>
              <div className="hidden sm:flex items-center gap-1 text-[10px] text-slate-500 dark:text-slate-400 font-medium shrink-0">
                <span>{b.classrooms} CR</span>
                <span>•</span>
                <span>{b.computerLabs} Lab</span>
                {b.gpuLabs > 0 && (
                  <>
                    <span>•</span>
                    <span className="text-purple-600 dark:text-purple-400 font-semibold">{b.gpuLabs} GPU</span>
                  </>
                )}
              </div>
            </div>

            {/* Progress Bar & Rate */}
            <div className="flex items-center gap-2.5 shrink-0">
              <div className="w-24 sm:w-32 bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden flex">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${
                    b.occupancyRate >= 90
                      ? "bg-amber-500"
                      : b.occupancyRate >= 75
                      ? "bg-blue-600 dark:bg-blue-500"
                      : "bg-emerald-500"
                  }`}
                  style={{ width: `${b.occupancyRate}%` }}
                />
              </div>

              <div className="flex items-center gap-2 text-[11px]">
                <span className="font-bold text-slate-800 dark:text-slate-200 w-8 text-right">
                  {b.occupancyRate}%
                </span>
                <span className="text-slate-500 dark:text-slate-400 w-14 text-right hidden sm:inline">
                  {b.totalCapacity} seats
                </span>
              </div>
            </div>
          </div>
        ))}
        {blocks.length === 0 && !loading && (
          <div className="py-4 text-center text-xs text-slate-500 dark:text-slate-400">No rooms loaded from database.</div>
        )}
      </div>

      {/* Footer Summary */}
      <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400 border-t border-slate-100 dark:border-slate-800/80 pt-2.5 px-1">
        <span className="truncate">
          Total: <strong className="text-slate-700 dark:text-slate-300 font-semibold">{totalClassrooms}</strong> CR •{" "}
          <strong className="text-slate-700 dark:text-slate-300 font-semibold">{totalLabs}</strong> Labs •{" "}
          <strong className="text-slate-700 dark:text-slate-300 font-semibold">{totalGpuLabs}</strong> GPU
        </span>
        <span className="font-semibold text-slate-700 dark:text-slate-300 shrink-0 ml-2">
          Avg Occupancy: {avgOccupancy}%
        </span>
      </div>
    </div>
  );
};
