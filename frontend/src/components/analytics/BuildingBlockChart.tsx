'use client';

import React from 'react';

export interface BuildingBlockData {
  name: string;
  classrooms: number;
  computerLabs: number;
  gpuLabs: number;
  totalCapacity: number | null;
  occupancyRate: number | null;
}

interface BuildingBlockChartProps {
  blocks?: BuildingBlockData[];
}

export const BuildingBlockChart: React.FC<BuildingBlockChartProps> = ({ blocks }) => {
  const data = blocks ?? [];
  const totalClassrooms = data.reduce((acc, block) => acc + block.classrooms, 0);
  const totalLabs = data.reduce((acc, block) => acc + block.computerLabs, 0);
  const totalGpuLabs = data.reduce((acc, block) => acc + block.gpuLabs, 0);
  const capacities = data.map((block) => block.totalCapacity).filter((value): value is number => value != null);
  const totalCapacity = capacities.length === data.length ? capacities.reduce((sum, value) => sum + value, 0) : null;
  const measuredOccupancy = data.map((block) => block.occupancyRate).filter((value): value is number => value != null);
  const averageOccupancy = measuredOccupancy.length === data.length && data.length
    ? Math.round(measuredOccupancy.reduce((sum, value) => sum + value, 0) / data.length)
    : null;

  return (
    <section className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-4 shadow-sm space-y-3" aria-labelledby="building-block-heading">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h3 id="building-block-heading" className="text-sm font-bold text-slate-900 dark:text-white">Building Block &amp; Venue Capacity</h3>
          <p className="text-[11px] text-slate-600 dark:text-slate-400">Selected timetable version; capacity and occupancy are shown only when measurable.</p>
        </div>
        <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-semibold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
          {data.length} blocks · {totalCapacity == null ? 'capacity not measured' : `${totalCapacity.toLocaleString()} seats`}
        </span>
      </div>

      <div className="space-y-1 pt-1">
        {data.map((block) => (
          <div key={block.name} className="flex items-center justify-between gap-3 py-1.5 px-2 rounded-lg border border-transparent">
            <div className="flex items-center gap-2 min-w-0 flex-1">
              <span className="text-xs font-semibold text-slate-800 dark:text-slate-200 truncate max-w-[170px]" title={block.name}>{block.name}</span>
              <div className="hidden sm:flex items-center gap-1 text-[10px] text-slate-600 dark:text-slate-400 font-medium shrink-0">
                <span>{block.classrooms} classrooms</span><span>·</span><span>{block.computerLabs} labs</span><span>·</span><span>{block.gpuLabs} GPU labs</span>
              </div>
            </div>
            <div className="flex items-center gap-2.5 shrink-0">
              <div className="w-24 sm:w-32 bg-slate-100 dark:bg-slate-800 rounded-full h-1.5 overflow-hidden">
                {block.occupancyRate != null && <div className="h-full rounded-full bg-blue-600" style={{ width: `${Math.min(100, Math.max(0, block.occupancyRate))}%` }} />}
              </div>
              <div className="flex items-center gap-2 text-[11px]">
                <span className="font-bold text-slate-800 dark:text-slate-200 w-12 text-right">{block.occupancyRate == null ? 'N/A' : `${block.occupancyRate}%`}</span>
                <span className="text-slate-600 dark:text-slate-400 w-20 text-right hidden sm:inline">{block.totalCapacity == null ? 'Capacity N/A' : `${block.totalCapacity} seats`}</span>
              </div>
            </div>
          </div>
        ))}
        {data.length === 0 && <p role="status" className="py-4 text-center text-xs text-slate-600 dark:text-slate-400">Building block analytics not measured for this version.</p>}
      </div>

      <div className="flex items-center justify-between text-[11px] text-slate-600 dark:text-slate-400 border-t border-slate-100 dark:border-slate-800/80 pt-2.5 px-1">
        <span>Total: <strong className="font-semibold">{totalClassrooms}</strong> classrooms · <strong className="font-semibold">{totalLabs}</strong> labs · <strong className="font-semibold">{totalGpuLabs}</strong> GPU labs</span>
        <span className="font-semibold shrink-0 ml-2">Avg occupancy: {averageOccupancy == null ? 'not measured' : `${averageOccupancy}%`}</span>
      </div>
    </section>
  );
};
