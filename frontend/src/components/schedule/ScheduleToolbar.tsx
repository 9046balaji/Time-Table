"use client";

import React from "react";
import {
  Grid,
  Columns,
  UserCheck,
  Building2,
  Search,
} from "lucide-react";

interface ScheduleToolbarProps {
  mode: 'matrix' | 'stack' | 'faculty' | 'compare' | 'inspector';
  setMode: (mode: 'matrix' | 'stack' | 'faculty' | 'compare' | 'inspector') => void;
  versions: any[];
  selectedVersionId: number;
  setSelectedVersionId: (id: number) => void;
  onOpenInspector: () => void;
  onExportICal: () => void;
  sectionYearFilter: string;
  setSectionYearFilter: (val: string) => void;
  sectionBranchFilter: string;
  setSectionBranchFilter: (val: string) => void;
  sectionSortBy: string;
  setSectionSortBy: (val: string) => void;
  selectedSection: string;
  setSelectedSection: (val: string) => void;
  compareSection?: string;
  setCompareSection?: (val: string) => void;
  filteredAndSortedSections: any[];
  gridSearchQuery?: string;
  setGridSearchQuery?: (val: string) => void;
  isSidePanelCollapsed?: boolean;
  setIsSidePanelCollapsed?: (fn: (prev: boolean) => boolean) => void;
}

export const ScheduleToolbar: React.FC<ScheduleToolbarProps> = ({
  mode,
  setMode,
  versions,
  selectedVersionId,
  setSelectedVersionId,
  onOpenInspector,
  onExportICal,
  sectionYearFilter,
  setSectionYearFilter,
  sectionBranchFilter,
  setSectionBranchFilter,
  sectionSortBy,
  setSectionSortBy,
  selectedSection,
  setSelectedSection,
  compareSection,
  setCompareSection,
  filteredAndSortedSections,
  gridSearchQuery,
  setGridSearchQuery,
}) => {
  return (
    <div className="space-y-1">
      {/* Top Header & Navigation Bar */}
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-3 py-0.5">
        <div className="shrink-0 min-w-max">
          <h1 className="text-xl sm:text-2xl font-black text-slate-900 dark:text-slate-100 tracking-tight whitespace-nowrap">
            Timetable Schedule Workbench
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 whitespace-nowrap">
            Interactive Section Grids, Side-by-Side Comparison &amp; Faculty Schedules
          </p>
        </div>

        {/* Global Quick Search across Sections */}
        {setGridSearchQuery && (
          <div className="relative shrink-0 w-full sm:w-56 md:w-64">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              placeholder="Search section / cohort..."
              value={gridSearchQuery || ""}
              onChange={(e) => setGridSearchQuery(e.target.value)}
              className="w-full pl-8 pr-6 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-800 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-blue-500 shadow-2xs"
            />
            {gridSearchQuery && (
              <button
                onClick={() => setGridSearchQuery("")}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 text-xs font-bold"
              >
                ✕
              </button>
            )}
          </div>
        )}

        {/* Mode Selector */}
        <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800/80 p-1 rounded-xl border border-slate-200 dark:border-slate-700 shadow-2xs shrink-0 overflow-x-auto">
          <button
            onClick={() => setMode('matrix')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'matrix' ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-2xs' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <Grid className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" /> Section Grid
          </button>

          <button
            onClick={() => setMode('compare')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'compare' ? 'bg-purple-600 text-white shadow-2xs' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <Columns className="w-3.5 h-3.5" /> Compare 2 Sections
          </button>

          <button
            onClick={() => setMode('faculty')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'faculty' ? 'bg-indigo-600 text-white shadow-2xs' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <UserCheck className="w-3.5 h-3.5" /> Faculty Schedules
          </button>

          <button
            onClick={() => setMode('inspector')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'inspector' ? 'bg-emerald-600 text-white shadow-2xs' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >

            <Building2 className="w-4 h-4" /> Free Venues &amp; Resources
          </button>
        </div>
      </div>

    </div>
  );
};
