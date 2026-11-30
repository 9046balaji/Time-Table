'use client';

import React, { useState } from 'react';
import { Layers, Calendar, Clock, ChevronRight, X, Building } from 'lucide-react';

interface SlotDetail {
  period: number;
  occupied_rooms: number;
  total_rooms: number;
  available_rooms: number;
  rate: number | null;
  status: 'MEASURED' | 'NOT_MEASURED';
}

interface HeatmapDay {
  day: string;
  slots: SlotDetail[];
}

interface PeriodOccupancyHeatmapProps {
  data: HeatmapDay[];
  title?: string;
  className?: string;
}

export function PeriodOccupancyHeatmap({
  data = [],
  title = '6-Day × 8-Period Campus Venue Occupancy Heatmap',
  className = '',
}: PeriodOccupancyHeatmapProps) {
  const [selectedSlot, setSelectedSlot] = useState<{ day: string; slot: SlotDetail } | null>(null);

  const getHeatmapColor = (rate: number | null) => {
    if (rate == null) return 'bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400';
    if (rate >= 90) return 'bg-red-500 text-white dark:bg-red-600';
    if (rate >= 75) return 'bg-amber-500 text-white dark:bg-amber-600';
    if (rate >= 50) return 'bg-blue-600 text-white dark:bg-blue-500';
    if (rate >= 25) return 'bg-blue-400 text-white dark:bg-blue-700/80';
    if (rate > 0) return 'bg-blue-100 text-blue-900 dark:bg-blue-950/60 dark:text-blue-200';
    return 'bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400';
  };

  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              {title}
            </h3>
            <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 text-[10px] font-bold border border-blue-200 dark:border-blue-800/80">
              48 Discrete Slots
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Click any period tile to inspect room allocations and discover free venues.
          </p>
        </div>

        {/* Legend */}
        <div className="flex items-center gap-2 text-[10px] font-medium text-slate-500 dark:text-slate-400">
          <span>0%</span>
          <div className="flex items-center gap-1">
            <span className="w-3.5 h-3.5 rounded bg-blue-100 dark:bg-blue-950" />
            <span className="w-3.5 h-3.5 rounded bg-blue-300 dark:bg-blue-800" />
            <span className="w-3.5 h-3.5 rounded bg-blue-500" />
            <span className="w-3.5 h-3.5 rounded bg-amber-500" />
            <span className="w-3.5 h-3.5 rounded bg-red-500" />
          </div>
          <span>100%</span>
        </div>
      </div>

      {/* Grid Container */}
      <div className="overflow-x-auto">
        <div className="min-w-[620px]">
          {/* Header Row: Period Labels */}
          <div className="grid grid-cols-9 gap-1.5 pb-2 text-center text-[11px] font-bold text-slate-500 dark:text-slate-400 border-b border-slate-100 dark:border-slate-800">
            <div className="text-left font-black pl-2">Day / Period</div>
            {[1, 2, 3, 4, 5, 6, 7, 8].map((p) => (
              <div key={p}>P{p}</div>
            ))}
          </div>

          {/* Day Rows */}
          <div className="space-y-1.5 pt-2">
            {data.map((dayItem) => (
              <div key={dayItem.day} className="grid grid-cols-9 gap-1.5 items-center">
                <div className="text-xs font-black text-slate-900 dark:text-slate-100 pl-2">
                  {dayItem.day}
                </div>
                {dayItem.slots.map((slot) => {
                  const isSelected =
                    selectedSlot?.day === dayItem.day && selectedSlot?.slot.period === slot.period;
                  return (
                    <button
                      key={slot.period}
                      onClick={() => setSelectedSlot({ day: dayItem.day, slot })}
                      aria-label={`${dayItem.day} period ${slot.period}: ${slot.rate == null ? 'occupancy not measured' : `${slot.rate}% occupied`}`}
                      className={`h-11 rounded-xl flex flex-col items-center justify-center p-1 font-mono transition-[width,height,background-color,border-color] cursor-pointer border ${
                        isSelected
                          ? 'ring-2 ring-blue-600 scale-105 z-10 shadow-md'
                          : 'hover:scale-102 border-transparent'
                      } ${getHeatmapColor(slot.rate)}`}
                    >
                      <span className="text-[11px] font-extrabold">{slot.rate == null ? 'N/A' : `${slot.rate}%`}</span>
                      <span className="text-[9px] opacity-80">{slot.occupied_rooms} rms</span>
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Drilldown Drawer for Selected Slot */}
      {selectedSlot && (
        <div className="mt-4 p-4 rounded-2xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-700/80 flex items-center justify-between text-xs animate-in fade-in duration-150">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-xl bg-blue-100 dark:bg-blue-900/40 text-blue-600 dark:text-blue-300">
              <Building className="w-4 h-4" />
            </div>
            <div>
              <span className="font-extrabold text-slate-900 dark:text-white">
                {selectedSlot.day} — Period {selectedSlot.slot.period} Detail
              </span>
              <div className="text-slate-500 dark:text-slate-400 text-[11px] mt-0.5">
                Occupied: <strong>{selectedSlot.slot.occupied_rooms}</strong> of {selectedSlot.slot.available_rooms} available rooms ({selectedSlot.slot.rate == null ? 'not measured' : `${selectedSlot.slot.rate}%`}) • Free available venues: <strong>{Math.max(0, selectedSlot.slot.available_rooms - selectedSlot.slot.occupied_rooms)}</strong>
              </div>
            </div>
          </div>

          <button
            onClick={() => setSelectedSlot(null)}
            className="p-1 text-slate-500 hover:text-slate-600 dark:text-slate-400 dark:hover:text-slate-200"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}
    </div>
  );
}
