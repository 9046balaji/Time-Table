'use client';

import React from 'react';
import { X, Search, Building2, Sparkles, FlaskConical, Layers, CheckCircle2 } from 'lucide-react';
import { Faculty } from '@/lib/types';
import { getVenueEnrichedMetadata } from '@/lib/constants/venueFeatures';
import { useFocusTrap } from '@/hooks/useFocusTrap';

const DAYS = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
const PERIODS_LIST = [1, 2, 3, 4, 5, 6, 7, 8];

interface FreeVenueInspectorProps {
  isOpen: boolean;
  onClose: () => void;
  inspectDay: string;
  setInspectDay: (d: string) => void;
  inspectPeriod: number;
  setInspectPeriod: (p: number) => void;
  inspectorSearchQuery: string;
  setInspectorSearchQuery: (q: string) => void;
  inspectorRoomTypeFilter: 'ALL' | 'CLASSROOM' | 'LAB' | 'GPU';
  setInspectorRoomTypeFilter: (f: 'ALL' | 'CLASSROOM' | 'LAB' | 'GPU') => void;
  vacantRooms: any[];
  availableFaculty?: Faculty[];
  occupiedRoomsCount: number;
}

export function FreeVenueInspector({
  isOpen,
  onClose,
  inspectDay,
  setInspectDay,
  inspectPeriod,
  setInspectPeriod,
  inspectorSearchQuery,
  setInspectorSearchQuery,
  inspectorRoomTypeFilter,
  setInspectorRoomTypeFilter,
  vacantRooms,
  occupiedRoomsCount,
}: FreeVenueInspectorProps) {
  const drawerRef = useFocusTrap<HTMLDivElement>({
    isOpen,
    onClose,
  });

  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-sm flex justify-end animate-in fade-in duration-200"
      role="dialog"
      aria-modal="true"
      aria-labelledby="free-venue-title"
    >
      <div
        ref={drawerRef}
        className="w-full max-w-lg bg-card h-full p-5 sm:p-6 shadow-2xl flex flex-col justify-between border-l border-border"
      >
        {/* Top Header */}
        <div className="space-y-4 shrink-0">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <div className="flex items-center gap-2.5">
              <div className="p-2 rounded-xl bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400 border border-emerald-200 dark:border-emerald-800">
                <Building2 className="w-5 h-5" />
              </div>
              <div>
                <h3 id="free-venue-title" className="font-black text-base text-slate-900 dark:text-white">
                  Free Venue Inspector
                </h3>
                <span className="text-[10.5px] font-semibold text-slate-500 dark:text-slate-400 block">
                  Physical Classroom &amp; Laboratory Availability
                </span>
              </div>
            </div>
            <button
              onClick={onClose}
              aria-label="Close free venue inspector"
              className="p-1.5 rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-400 hover:text-slate-700 dark:hover:text-white transition-colors cursor-pointer"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          {/* Time Slot Selectors */}
          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label htmlFor="free-venue-day" className="text-[11px] font-extrabold uppercase text-slate-500 dark:text-slate-400 block mb-1">
                Select Day:
              </label>
              <select
                id="free-venue-day"
                value={inspectDay}
                onChange={(e) => setInspectDay(e.target.value)}
                className="w-full px-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white outline-none focus:ring-1 focus:ring-emerald-500 cursor-pointer"
              >
                {DAYS.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="free-venue-period" className="text-[11px] font-extrabold uppercase text-slate-500 dark:text-slate-400 block mb-1">
                Select Period:
              </label>
              <select
                id="free-venue-period"
                value={inspectPeriod}
                onChange={(e) => setInspectPeriod(Number(e.target.value))}
                className="w-full px-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white outline-none focus:ring-1 focus:ring-emerald-500 cursor-pointer"
              >
                {PERIODS_LIST.map((p) => (
                  <option key={p} value={p}>
                    Period {p}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Search Box */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              placeholder="Search room by code, floor, type, or feature..."
              value={inspectorSearchQuery}
              onChange={(e) => setInspectorSearchQuery(e.target.value)}
              className="w-full pl-8 pr-7 py-2 text-xs bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-emerald-500 font-medium"
            />
            {inspectorSearchQuery && (
              <button
                onClick={() => setInspectorSearchQuery('')}
                className="absolute right-2.5 top-2.5 text-slate-400 hover:text-slate-600 dark:hover:text-white font-bold text-xs"
              >
                ✕
              </button>
            )}
          </div>

          {/* Type Filters */}
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-[11px] font-extrabold uppercase text-slate-500 dark:text-slate-400 mr-1 flex items-center gap-1">
              <Layers className="w-3 h-3 text-emerald-500" /> Type:
            </span>
            {(['ALL', 'CLASSROOM', 'LAB', 'GPU'] as const).map((f) => (
              <button
                key={f}
                onClick={() => setInspectorRoomTypeFilter(f)}
                className={`px-2.5 py-1 rounded-xl text-[11px] font-bold transition-all cursor-pointer ${
                  inspectorRoomTypeFilter === f
                    ? 'bg-emerald-600 text-white shadow-xs font-black'
                    : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700'
                }`}
              >
                {f === 'ALL' ? 'All Free' : f === 'CLASSROOM' ? 'Classrooms' : f === 'LAB' ? 'Computer Labs' : 'GPU AI Labs'}
              </button>
            ))}
          </div>

          {/* Subheader Status */}
          <div className="flex items-center justify-between text-xs font-bold text-slate-500 dark:text-slate-400 border-t border-slate-100 dark:border-slate-800 pt-2">
            <span className="flex items-center gap-1.5 text-emerald-600 dark:text-emerald-400 font-extrabold">
              <Building2 className="w-4 h-4" /> Vacant Venues ({vacantRooms.length})
            </span>
            <span className="text-[10.5px] font-mono text-slate-400">
              {inspectDay} P{inspectPeriod} · {occupiedRoomsCount} occupied
            </span>
          </div>
        </div>

        {/* Scrollable Room Cards Area */}
        <div className="flex-1 overflow-y-auto pr-1 my-3 space-y-2.5 no-scrollbar">
          {vacantRooms.length === 0 ? (
            <div className="py-16 text-center text-xs text-slate-400 font-medium bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-dashed border-slate-200 dark:border-slate-700">
              No vacant rooms matching this criteria for {inspectDay} Period {inspectPeriod}.
            </div>
          ) : (
            vacantRooms.map((rm: any, idx: number) => {
              const meta = getVenueEnrichedMetadata(rm);
              const code = meta.code;
              const cap = meta.capacity;
              const isGpu = meta.gpuCapable;
              const isLab = meta.roomType === 'computer_lab' || isGpu;

              return (
                <div
                  key={`drawer-rm-${code}-${idx}`}
                  className={`p-3.5 rounded-2xl border flex flex-col justify-between gap-2.5 shadow-2xs hover:shadow-md transition-all ${
                    isGpu
                      ? 'bg-purple-50/50 dark:bg-purple-950/20 border-purple-200 dark:border-purple-800/80'
                      : isLab
                      ? 'bg-blue-50/50 dark:bg-blue-950/20 border-blue-200 dark:border-blue-800/80'
                      : 'bg-emerald-50/50 dark:bg-emerald-950/20 border-emerald-200 dark:border-emerald-800/80'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <div
                        className={`p-2 rounded-xl shrink-0 ${
                          isGpu
                            ? 'bg-purple-100 dark:bg-purple-950 text-purple-700 dark:text-purple-300'
                            : isLab
                            ? 'bg-blue-100 dark:bg-blue-950 text-blue-700 dark:text-blue-300'
                            : 'bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300'
                        }`}
                      >
                        {isGpu ? (
                          <Sparkles className="w-4 h-4" />
                        ) : isLab ? (
                          <FlaskConical className="w-4 h-4" />
                        ) : (
                          <Building2 className="w-4 h-4" />
                        )}
                      </div>
                      <div>
                        <div className="flex items-center gap-1.5">
                          <h4 className="font-extrabold text-xs text-slate-900 dark:text-white">Room {code}</h4>
                          <span className="text-[10px] font-bold text-slate-500 dark:text-slate-400 bg-white dark:bg-slate-800 px-1.5 py-0.2 rounded border border-slate-200 dark:border-slate-700">
                            {meta.floorLabel}
                          </span>
                        </div>
                        <span className="text-[10.5px] font-semibold text-slate-500 dark:text-slate-400 block truncate max-w-[210px]">
                          {meta.block}
                        </span>
                      </div>
                    </div>

                    <div className="flex flex-col items-end gap-1 shrink-0">
                      <span
                        className={`text-[9px] font-black px-2 py-0.5 rounded-md uppercase tracking-wider ${
                          isGpu
                            ? 'bg-purple-200 text-purple-900 dark:bg-purple-900 dark:text-purple-200'
                            : isLab
                            ? 'bg-blue-200 text-blue-900 dark:bg-blue-900 dark:text-blue-200'
                            : 'bg-emerald-200 text-emerald-900 dark:bg-emerald-900 dark:text-emerald-200'
                        }`}
                      >
                        {isGpu ? 'GPU AI LAB' : isLab ? 'LAB' : 'CLASSROOM'}
                      </span>
                      <span className="text-[9px] font-extrabold text-emerald-700 dark:text-emerald-300 flex items-center gap-1">
                        <CheckCircle2 className="w-2.5 h-2.5" /> FREE
                      </span>
                    </div>
                  </div>

                  {/* Amenities / Feature Pills */}
                  <div className="flex flex-wrap items-center gap-1">
                    {meta.features.slice(0, 3).map((feat, fIdx) => (
                      <span
                        key={fIdx}
                        className="text-[9.5px] font-medium bg-white/80 dark:bg-slate-800/80 px-1.5 py-0.5 rounded-md border border-slate-200/80 dark:border-slate-700 text-slate-600 dark:text-slate-300"
                      >
                        {feat}
                      </span>
                    ))}
                    {meta.features.length > 3 && (
                      <span className="text-[9px] font-bold text-slate-400 px-1">
                        +{meta.features.length - 3} more
                      </span>
                    )}
                  </div>

                  {/* Capacity & Description Footer */}
                  <div className="flex items-center justify-between text-[10.5px] pt-1.5 border-t border-slate-200/50 dark:border-slate-700/50 font-semibold text-slate-500 dark:text-slate-400">
                    <span>{cap} Seats</span>
                    <span className="text-emerald-700 dark:text-emerald-300 font-bold truncate max-w-[190px]">
                      {meta.description}
                    </span>
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Bottom Action Button */}
        <div className="shrink-0 pt-2 border-t border-border">
          <button
            onClick={onClose}
            className="w-full py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white font-extrabold text-xs rounded-xl transition-all shadow-xs cursor-pointer"
          >
            Close Inspector
          </button>
        </div>
      </div>
    </div>
  );
}
