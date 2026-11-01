'use client';

import React, { useState } from 'react';
import {
  Columns,
  Users,
  Building2,
  AlertTriangle,
  FlaskConical,
  Calendar,
  Grid,
  Layers,
  Search,
  Printer,
  Download,
  CheckCircle2,
} from 'lucide-react';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';

export interface ComparisonInsights {
  sharedFaculty: string[];
  roomClashes: number;
  facultyClashes: number;
  simultaneousLabs: number;
  totalSlotsA: number;
  totalSlotsB: number;
  slotMapA: Map<string, SlotEntry>;
  slotMapB: Map<string, SlotEntry>;
}

export interface CompareViewProps {
  selectedSection: string;
  setSelectedSection?: (sec: string) => void;
  compareSection: string;
  setCompareSection?: (sec: string) => void;
  entries: SlotEntry[];
  compareEntries: SlotEntry[];
  compareViewType?: 'interleaved' | 'sideBySide';
  setCompareViewType?: (type: 'interleaved' | 'sideBySide') => void;
  comparisonInsights: ComparisonInsights | null;
  onCellClick: (slot: SlotEntry) => void;

  // Integrated Navigation & Filter Props
  versions?: any[];
  selectedVersionId?: number;
  onSelectVersionId?: (id: number) => void;
  sectionYearFilter?: string;
  onSelectYearFilter?: (val: string) => void;
  sectionBranchFilter?: string;
  onSelectBranchFilter?: (val: string) => void;
  sectionSortBy?: string;
  onSelectSortBy?: (val: string) => void;
  filteredAndSortedSections?: any[];
  searchQuery?: string;
  setSearchQuery?: (val: string) => void;
  onOpenInspector?: () => void;
  onExportICal?: () => void;
  onDownloadPdf?: () => void;
  onPrint?: () => void;
  subjectList?: any[];
}

export function CompareView({
  selectedSection,
  setSelectedSection,
  compareSection,
  setCompareSection,
  entries,
  compareEntries,
  comparisonInsights,
  onCellClick,
  versions,
  selectedVersionId,
  onSelectVersionId,
  sectionYearFilter,
  onSelectYearFilter,
  sectionBranchFilter,
  onSelectBranchFilter,
  sectionSortBy,
  onSelectSortBy,
  filteredAndSortedSections,
  searchQuery: externalSearchQuery,
  setSearchQuery,
  onOpenInspector,
  onExportICal,
  onDownloadPdf,
  onPrint,
  subjectList,
}: CompareViewProps) {
  const [localSearchQuery, setLocalSearchQuery] = useState<string>('');
  const activeSearchQuery = externalSearchQuery !== undefined ? externalSearchQuery : localSearchQuery;
  const handleSearchChange = setSearchQuery || setLocalSearchQuery;
  return (
    <div className="w-full rounded-2xl border-2 border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-950 shadow-xl overflow-hidden transition-all print:shadow-none print:border-none">
      {/* 1. EXECUTIVE INSTITUTIONAL BANNER (Matching Section Grid Pattern) */}
      <div className="py-2 px-3 sm:px-4 bg-gradient-to-r from-slate-950 via-slate-900 to-purple-950 text-white border-b border-purple-900/40 flex flex-col xl:flex-row items-start xl:items-center justify-between gap-2.5 relative overflow-hidden">
        {/* Ambient Glow */}
        <div className="absolute top-0 right-0 w-96 h-96 bg-purple-500/10 rounded-full blur-3xl pointer-events-none -mr-20 -mt-20"></div>

        {/* Left: Brand Identity & Title */}
        <div className="flex items-center gap-3 relative z-10">
          <div className="p-2 bg-purple-500/20 backdrop-blur-md rounded-xl border border-purple-500/30 text-purple-400 shadow-md shrink-0">
            <Columns className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[10px] font-black uppercase tracking-wider text-purple-300 bg-purple-900/70 px-2 py-0.5 rounded border border-purple-700/70">
                VFSTR ACSE • COHORT COMPARISON MATRIX
              </span>
              <span className="text-slate-500 text-xs">•</span>
              <span className="text-xs font-semibold text-slate-300">
                {selectedSection} vs {compareSection}
              </span>
            </div>

            <div className="mt-0.5 flex flex-wrap items-center gap-2.5">
              <h1 className="text-lg sm:text-xl font-black tracking-tight text-white flex items-center gap-2">
                Cohort Comparison Suite
              </h1>
              {comparisonInsights && (
                <span className={`text-[10px] font-mono px-2.5 py-0.5 rounded-full font-bold flex items-center gap-1.5 shadow-2xs ${
                  (comparisonInsights.roomClashes > 0 || comparisonInsights.facultyClashes > 0)
                    ? 'bg-rose-500/20 text-rose-300 border border-rose-500/40 animate-pulse'
                    : 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                }`}>
                  {(comparisonInsights.roomClashes > 0 || comparisonInsights.facultyClashes > 0) ? (
                    <>
                      <AlertTriangle className="w-3 h-3 text-rose-400" />
                      <span>{comparisonInsights.roomClashes + comparisonInsights.facultyClashes} Conflicts</span>
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                      <span>0 Clashes</span>
                    </>
                  )}
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Right: High-Visibility Summary KPI Chips */}
        <div className="flex flex-wrap items-center gap-2 w-full xl:w-auto relative z-10">
          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <Users className="w-3.5 h-3.5 text-indigo-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">Shared Faculty:</span>
            <span className="font-black text-white text-xs">{comparisonInsights?.sharedFaculty.length || 0}</span>
          </div>

          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <FlaskConical className="w-3.5 h-3.5 text-purple-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">Concurrent Labs:</span>
            <span className="font-black text-white text-xs">{comparisonInsights?.simultaneousLabs || 0}</span>
          </div>

          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <Grid className="w-3.5 h-3.5 text-blue-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">Volume:</span>
            <span className="font-black text-white text-xs">{comparisonInsights?.totalSlotsA || 0} vs {comparisonInsights?.totalSlotsB || 0}</span>
          </div>

          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <Building2 className="w-3.5 h-3.5 text-amber-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">Clashes:</span>
            <span className="font-black text-white text-xs">{comparisonInsights?.roomClashes || 0} Room • {comparisonInsights?.facultyClashes || 0} Fac</span>
          </div>
        </div>
      </div>

      {/* 2. Unified Command & Scope Toolbar (Matching Single Grid Pattern) */}
      <div className="px-3 sm:px-4 py-1.5 bg-slate-50/95 dark:bg-slate-900/95 border-b border-slate-300 dark:border-slate-700 shadow-2xs flex flex-wrap lg:flex-nowrap items-center justify-between gap-2.5 text-xs">

        {/* Left: Scope Selectors */}
        <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
          {/* Version Selector */}
          {versions && versions.length > 0 && onSelectVersionId && (
            <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2 py-0.5 rounded-xl shadow-2xs">
              <Layers className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
              <select
                value={selectedVersionId}
                onChange={(e) => onSelectVersionId(Number(e.target.value))}
                className="bg-transparent text-slate-800 dark:text-slate-100 font-bold text-xs outline-none cursor-pointer max-w-[140px] truncate"
                title="Select Timetable Version Track"
              >
                {versions.map((v) => (
                  <option key={v.id} value={v.id} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100">
                    V-{v.version_label} ({v.hard_violations_count} Clashes)
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Academic Year Filter */}
          {onSelectYearFilter && (
            <select
              value={sectionYearFilter || "ALL"}
              onChange={(e) => onSelectYearFilter(e.target.value)}
              className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2 py-0.5 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
              title="Filter by Academic Year"
            >
              <option value="ALL" className="bg-white dark:bg-slate-900">All Years</option>
              <option value="I" className="bg-white dark:bg-slate-900">I Year</option>
              <option value="II" className="bg-white dark:bg-slate-900">II Year</option>
              <option value="III" className="bg-white dark:bg-slate-900">III Year</option>
              <option value="IV" className="bg-white dark:bg-slate-900">IV Year</option>
            </select>
          )}

          {/* Branch Filter */}
          {onSelectBranchFilter && (
            <select
              value={sectionBranchFilter || "ALL"}
              onChange={(e) => onSelectBranchFilter(e.target.value)}
              className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2 py-0.5 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
              title="Filter by Branch"
            >
              <option value="ALL" className="bg-white dark:bg-slate-900">All Branches</option>
              <option value="AIML" className="bg-white dark:bg-slate-900">AIML</option>
              <option value="CS" className="bg-white dark:bg-slate-900">CS</option>
              <option value="DS" className="bg-white dark:bg-slate-900">DS</option>
              <option value="CSBS" className="bg-white dark:bg-slate-900">CSBS</option>
              <option value="IOT" className="bg-white dark:bg-slate-900">IOT</option>
              <option value="BS(DS)" className="bg-white dark:bg-slate-900">BS(DS)</option>
              <option value="MSC(DS)" className="bg-white dark:bg-slate-900">MSC(DS)</option>
              <option value="M.TECH" className="bg-white dark:bg-slate-900">M.TECH</option>
              <option value="MINORHONORS" className="bg-white dark:bg-slate-900">Minors</option>
            </select>
          )}

          {/* Section A vs Section B */}
          {filteredAndSortedSections && (
            <div className="flex items-center gap-1.5">
              <div className="flex items-center gap-1 bg-blue-50 dark:bg-blue-950/80 border border-blue-300 dark:border-blue-700 px-2.5 py-0.5 rounded-xl shadow-2xs">
                <Grid className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
                <span className="text-[10px] font-black uppercase text-blue-700 dark:text-blue-300">A:</span>
                <select
                  value={selectedSection}
                  onChange={(e) => setSelectedSection && setSelectedSection(e.target.value)}
                  className="bg-transparent text-blue-950 dark:text-blue-100 font-black text-xs outline-none cursor-pointer"
                  title="Select Section A"
                >
                  {filteredAndSortedSections.map((s, idx) => {
                    const secName = typeof s === 'string' ? s : (s.name || s.section_name || String(s));
                    return (
                      <option key={idx} value={secName} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 font-bold">
                        {secName}
                      </option>
                    );
                  })}
                </select>
              </div>

              <span className="text-xs font-black text-purple-600 dark:text-purple-400">VS</span>

              <div className="flex items-center gap-1 bg-purple-50 dark:bg-purple-950/80 border border-purple-300 dark:border-purple-700 px-2.5 py-0.5 rounded-xl shadow-2xs">
                <Grid className="w-3.5 h-3.5 text-purple-600 dark:text-purple-400 shrink-0" />
                <span className="text-[10px] font-black uppercase text-purple-700 dark:text-purple-300">B:</span>
                <select
                  value={compareSection || selectedSection}
                  onChange={(e) => setCompareSection && setCompareSection(e.target.value)}
                  className="bg-transparent text-purple-950 dark:text-purple-100 font-black text-xs outline-none cursor-pointer"
                  title="Select Section B"
                >
                  {filteredAndSortedSections.map((s, idx) => {
                    const secName = typeof s === 'string' ? s : (s.name || s.section_name || String(s));
                    return (
                      <option key={idx} value={secName} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 font-bold">
                        {secName}
                      </option>
                    );
                  })}
                </select>
              </div>
            </div>
          )}

          {/* Section Sort */}
          {onSelectSortBy && (
            <select
              value={sectionSortBy || "NAME_ASC"}
              onChange={(e) => onSelectSortBy(e.target.value)}
              className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 px-2 py-0.5 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
              title="Sort Sections Order"
            >
              <option value="NAME_ASC" className="bg-white dark:bg-slate-900">Sort A-Z</option>
              <option value="NAME_DESC" className="bg-white dark:bg-slate-900">Sort Z-A</option>
              <option value="YEAR_ASC" className="bg-white dark:bg-slate-900">Year (I→IV)</option>
              <option value="YEAR_DESC" className="bg-white dark:bg-slate-900">Year (IV→I)</option>
            </select>
          )}

          {/* Section Count Badge */}
          {filteredAndSortedSections && (
            <span className="text-[10.5px] font-bold text-slate-400 bg-slate-200/70 dark:bg-slate-800 px-1.5 py-0.5 rounded-lg hidden xl:inline">
              {filteredAndSortedSections.length} Sec
            </span>
          )}
        </div>

        {/* Right: Quick Search & Actions Cluster */}
        <div className="flex items-center gap-1.5 shrink-0">
          {/* Quick Search across compared slots */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              placeholder="Find in compared slots..."
              value={activeSearchQuery}
              onChange={(e) => handleSearchChange(e.target.value)}
              className="pl-7 pr-6 py-1 w-32 sm:w-44 rounded-xl bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 text-xs font-semibold outline-none focus:ring-1 focus:ring-purple-500 placeholder:text-slate-400 shadow-2xs"
            />
            {activeSearchQuery && (
              <button
                onClick={() => handleSearchChange('')}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 text-xs font-bold"
              >
                ✕
              </button>
            )}
          </div>

          {onExportICal && (
            <button
              onClick={onExportICal}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-bold text-slate-700 dark:text-slate-200 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors cursor-pointer shadow-2xs whitespace-nowrap"
              title="Export Comparison iCal"
            >
              <Calendar className="w-3.5 h-3.5 text-purple-600" /> iCal
            </button>
          )}
          {onPrint && (
            <button
              onClick={onPrint}
              title="Print Comparison Matrix"
              className="p-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 cursor-pointer shadow-2xs transition-colors"
            >
              <Printer className="w-3.5 h-3.5" />
            </button>
          )}
          {onDownloadPdf && (
            <button
              onClick={onDownloadPdf}
              title="Download Comparison PDF"
              className="flex items-center gap-1 px-2.5 py-1 rounded-xl bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-700 hover:to-indigo-700 text-white font-black text-xs shadow-md shadow-purple-500/20 cursor-pointer transition-all whitespace-nowrap"
            >
              <Download className="w-3 h-3" />
              <span>PDF</span>
            </button>
          )}
        </div>
      </div>

      {/* DUAL COLUMN SIDE-BY-SIDE COMPARISON */}
      <div className="p-4 sm:p-5">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="space-y-2.5">
            <div className="flex items-center justify-between px-4 py-2.5 bg-blue-50 dark:bg-blue-950/60 rounded-2xl border border-blue-200 dark:border-blue-800 shadow-xs">
              <div className="flex items-center gap-2">
                <Grid className="w-4 h-4 text-blue-600" />
                <h3 className="font-black text-sm text-blue-900 dark:text-blue-100">{selectedSection}</h3>
              </div>
              <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-full bg-blue-100 dark:bg-blue-900/80 text-blue-800 dark:text-blue-200">
                {entries.length} Slots
              </span>
            </div>
            <TimetableGrid
              sectionName={selectedSection}
              entries={entries}
              onCellClick={onCellClick}
              hideHeader={true}
              hideToolbar={true}
              hideRoster={true}
              compact={true}
              searchQuery={activeSearchQuery}
              subjectList={subjectList}
            />
          </div>

          <div className="space-y-2.5">
            <div className="flex items-center justify-between px-4 py-2.5 bg-purple-50 dark:bg-purple-950/60 rounded-2xl border border-purple-200 dark:border-purple-800 shadow-xs">
              <div className="flex items-center gap-2">
                <Grid className="w-4 h-4 text-purple-600" />
                <h3 className="font-black text-sm text-purple-900 dark:text-purple-100">{compareSection}</h3>
              </div>
              <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-full bg-purple-100 dark:bg-purple-900/80 text-purple-800 dark:text-purple-200">
                {compareEntries.length} Slots
              </span>
            </div>
            <TimetableGrid
              sectionName={compareSection}
              entries={compareEntries}
              onCellClick={onCellClick}
              hideHeader={true}
              hideToolbar={true}
              hideRoster={true}
              compact={true}
              searchQuery={activeSearchQuery}
              subjectList={subjectList}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
