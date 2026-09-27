"use client";

import React from "react";
import Link from "next/link";
import {
  Grid,
  Columns,
  UserCheck,
  Sparkles,
  Bot,
  Layers,
  Search,
  Calendar,
  PanelRightOpen,
  Maximize2
} from "lucide-react";

interface ScheduleToolbarProps {
  mode: 'matrix' | 'stack' | 'faculty' | 'compare';
  setMode: (mode: 'matrix' | 'stack' | 'faculty' | 'compare') => void;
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
  gridSearchQuery: string;
  setGridSearchQuery: (val: string) => void;
  isSidePanelCollapsed: boolean;
  setIsSidePanelCollapsed: (fn: (prev: boolean) => boolean) => void;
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
  isSidePanelCollapsed,
  setIsSidePanelCollapsed,
}) => {
  return (
    <div className="space-y-4">
      {/* Top Header & Navigation Bar */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-100">Timetable Schedule Workbench</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">Interactive Section Grids, Side-by-Side Comparison & Free Venue Inspector</p>
        </div>

        {/* Mode Selector */}
        <div className="flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800/80 p-1.5 rounded-2xl border border-slate-200 dark:border-slate-700 shadow-sm shrink-0 overflow-x-auto">
          <button
            onClick={() => setMode('matrix')}
            className={`flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'matrix' ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-sm' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <Grid className="w-4 h-4 text-blue-600 dark:text-blue-400" /> Section Grid
          </button>

          <button
            onClick={() => setMode('compare')}
            className={`flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'compare' ? 'bg-purple-600 text-white shadow-md' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <Columns className="w-4 h-4" /> Compare 2 Sections
          </button>

          <button
            onClick={() => setMode('faculty')}
            className={`flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'faculty' ? 'bg-indigo-600 text-white shadow-md' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <UserCheck className="w-4 h-4" /> Faculty Schedules
          </button>

          <Link
            href="/ai-scheduler"
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap text-purple-700 dark:text-purple-300 bg-purple-50 dark:bg-purple-950/40 border border-purple-200 dark:border-purple-800 hover:bg-purple-100 dark:hover:bg-purple-900/60"
          >
            <Sparkles className="w-4 h-4 text-purple-600 dark:text-purple-400" /> AI Draft Wizard
          </Link>

          <Link
            href="/agent"
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap text-indigo-700 dark:text-indigo-300 bg-indigo-50 dark:bg-indigo-950/40 border border-indigo-200 dark:border-indigo-800 hover:bg-indigo-100 dark:hover:bg-indigo-900/60"
          >
            <Bot className="w-4 h-4 text-indigo-600 dark:text-indigo-400" /> 7-Agent Policy Studio
          </Link>
        </div>
      </div>

      {/* Version Selector & Free Slot Inspector Trigger Bar */}
      <div className="bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2.5 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 rounded-xl border border-blue-200 dark:border-blue-800/60">
            <Layers className="w-5 h-5" />
          </div>
          <div>
            <label className="text-xs font-bold text-slate-700 dark:text-slate-300 block">Timetable Version Track:</label>
            <select
              value={selectedVersionId}
              onChange={(e) => setSelectedVersionId(Number(e.target.value))}
              className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 px-4 py-1.5 rounded-xl text-xs font-bold shadow-sm focus:outline-none cursor-pointer mt-0.5"
            >
              {versions.map((v) => (
                <option key={v.id} value={v.id}>
                  Version {v.version_label} ({v.effective_date}) — {v.hard_violations_count} Hard Clashes
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Free Slot Inspector Trigger Button & iCal Exporter */}
        <div className="flex items-center gap-2">
          <button
            onClick={onOpenInspector}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900 text-white text-xs font-bold hover:bg-slate-800 transition-all shadow-sm cursor-pointer"
          >
            <Search className="w-3.5 h-3.5 text-blue-400" /> Free Venue Inspector
          </button>
          <button
            onClick={onExportICal}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-bold text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors cursor-pointer"
          >
            <Calendar className="w-3.5 h-3.5 text-purple-600" /> iCal (.ics)
          </button>
        </div>
      </div>

      {/* SHARED SECTION FILTERING & SORTING BAR FOR MATRIX AND COMPARE MODES */}
      {(mode === 'matrix' || mode === 'compare') && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm gap-4">
          <div className="flex flex-wrap items-center gap-2.5 w-full sm:w-auto">
            {/* Year Filter */}
            <select
              value={sectionYearFilter}
              onChange={(e) => setSectionYearFilter(e.target.value)}
              className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 px-3 py-1.5 rounded-xl text-xs font-bold shadow-sm focus:outline-none cursor-pointer"
            >
              <option value="ALL">All Academic Years</option>
              <option value="II">II Year (Sem I)</option>
              <option value="III">III Year (Sem I)</option>
              <option value="IV">IV Year (Sem I)</option>
            </select>

            {/* Branch Filter */}
            <select
              value={sectionBranchFilter}
              onChange={(e) => setSectionBranchFilter(e.target.value)}
              className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 px-3 py-1.5 rounded-xl text-xs font-bold shadow-sm focus:outline-none cursor-pointer"
            >
              <option value="ALL">All Branches</option>
              <option value="AIML">AIML (AI & ML)</option>
              <option value="CS">CS (Core CSE)</option>
              <option value="DS">DS (Data Science)</option>
              <option value="CSBS">CSBS (Business Systems)</option>
              <option value="IOT">IOT (Internet of Things)</option>
              <option value="BS(DS)">BS(DS) (B.Sc Data Science)</option>
              <option value="MSC(DS)">MSC(DS) (M.Sc Data Science)</option>
              <option value="M.TECH">M.TECH (Master of Tech)</option>
              <option value="MINORHONORS">Minors & Honors</option>
            </select>

            {/* Section Sort */}
            <select
              value={sectionSortBy}
              onChange={(e) => setSectionSortBy(e.target.value)}
              className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 px-3 py-1.5 rounded-xl text-xs font-bold shadow-sm focus:outline-none cursor-pointer"
            >
              <option value="NAME_ASC">Sort: Section (A-Z)</option>
              <option value="NAME_DESC">Sort: Section (Z-A)</option>
            </select>

            {mode === 'matrix' && (
              <div className="flex items-center gap-1.5">
                <label className="text-xs font-bold text-slate-600 dark:text-slate-400">Section:</label>
                <select
                  value={selectedSection}
                  onChange={(e) => setSelectedSection(e.target.value)}
                  className="bg-blue-50 dark:bg-blue-950/80 border border-blue-300 dark:border-blue-700 text-blue-900 dark:text-blue-100 px-4 py-1.5 rounded-xl text-xs font-black shadow-sm focus:outline-none cursor-pointer"
                >
                  {filteredAndSortedSections.map((s, idx) => {
                    const secName = typeof s === 'string' ? s : (s.name || s.section_name || String(s));
                    return (
                      <option key={idx} value={secName}>
                        {secName}
                      </option>
                    );
                  })}
                </select>
              </div>
            )}

            {mode === 'compare' && (
              <div className="flex items-center gap-3">
                <div className="flex items-center gap-1.5">
                  <label className="text-xs font-bold text-slate-600 dark:text-slate-400">Section A:</label>
                  <select
                    value={selectedSection}
                    onChange={(e) => setSelectedSection(e.target.value)}
                    className="bg-blue-50 dark:bg-blue-950/80 border border-blue-300 dark:border-blue-700 text-blue-900 dark:text-blue-100 px-3 py-1.5 rounded-xl text-xs font-black shadow-sm focus:outline-none cursor-pointer"
                  >
                    {filteredAndSortedSections.map((s, idx) => {
                      const secName = typeof s === 'string' ? s : (s.name || s.section_name || String(s));
                      return (
                        <option key={idx} value={secName}>
                          {secName}
                        </option>
                      );
                    })}
                  </select>
                </div>

                <span className="text-xs font-extrabold text-purple-600 dark:text-purple-400">VS</span>

                <div className="flex items-center gap-1.5">
                  <label className="text-xs font-bold text-slate-600 dark:text-slate-400">Section B:</label>
                  <select
                    value={compareSection || selectedSection}
                    onChange={(e) => setCompareSection && setCompareSection(e.target.value)}
                    className="bg-purple-50 dark:bg-purple-950/80 border border-purple-300 dark:border-purple-700 text-purple-900 dark:text-purple-100 px-3 py-1.5 rounded-xl text-xs font-black shadow-sm focus:outline-none cursor-pointer"
                  >
                    {filteredAndSortedSections.map((s, idx) => {
                      const secName = typeof s === 'string' ? s : (s.name || s.section_name || String(s));
                      return (
                        <option key={idx} value={secName}>
                          {secName}
                        </option>
                      );
                    })}
                  </select>
                </div>
              </div>
            )}

            {/* Grid Live Search Box */}
            <div className="relative w-full sm:w-64">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                placeholder="Search subject, room, or faculty..."
                value={gridSearchQuery}
                onChange={(e) => setGridSearchQuery(e.target.value)}
                className="w-full pl-8 pr-7 py-1.5 text-xs bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none font-medium"
              />
              {gridSearchQuery && (
                <button onClick={() => setGridSearchQuery("")} className="absolute right-2.5 top-2 text-slate-400 hover:text-slate-600 dark:hover:text-white font-bold text-xs">
                  ✕
                </button>
              )}
            </div>

            {/* Expand / Collapse Side Panel Button */}
            {mode === 'matrix' && (
              <button
                onClick={() => setIsSidePanelCollapsed((prev) => !prev)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all shadow-sm cursor-pointer border ${
                  isSidePanelCollapsed
                    ? "bg-purple-600 text-white border-purple-500 hover:bg-purple-700"
                    : "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 border-slate-300 dark:border-slate-700 hover:bg-slate-200"
                }`}
                title={isSidePanelCollapsed ? "Show Metrics & Solver Panel" : "Expand Timetable Grid to 100% Full Screen Width"}
              >
                {isSidePanelCollapsed ? (
                  <>
                    <PanelRightOpen className="w-3.5 h-3.5 text-purple-200" /> Show Metrics
                  </>
                ) : (
                  <>
                    <Maximize2 className="w-3.5 h-3.5 text-blue-600" /> Full Width Grid
                  </>
                )}
              </button>
            )}
          </div>

          <div className="flex items-center gap-2 text-xs font-semibold text-slate-500">
            <span>Available Sections: {filteredAndSortedSections.length}</span>
          </div>
        </div>
      )}
    </div>
  );
};
