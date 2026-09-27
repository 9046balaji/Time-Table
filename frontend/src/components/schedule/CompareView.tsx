'use client';

import React from 'react';
import {
  Columns,
  LayoutList,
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
  compareViewType: 'interleaved' | 'sideBySide';
  setCompareViewType: (type: 'interleaved' | 'sideBySide') => void;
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
  onOpenInspector?: () => void;
  onExportICal?: () => void;
  onDownloadPdf?: () => void;
  onPrint?: () => void;
}

const DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];

export function CompareView({
  selectedSection,
  setSelectedSection,
  compareSection,
  setCompareSection,
  entries,
  compareEntries,
  compareViewType,
  setCompareViewType,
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
  onOpenInspector,
  onExportICal,
  onDownloadPdf,
  onPrint,
}: CompareViewProps) {
  return (
    <div className="space-y-6">
      {/* 1. Sleek Comparison Telemetry & Control Ribbon (Matching Single Grid & Faculty View) */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 w-full">
        {/* Card 1: Cohort Overview & Layout Selector */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2.5 rounded-xl bg-gradient-to-br from-purple-600 to-indigo-700 text-white shadow-md shadow-purple-500/20 shrink-0">
                <Columns className="w-5 h-5" />
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <h3 className="text-sm font-black text-slate-900 dark:text-white truncate">
                    Cohort Comparison Suite
                  </h3>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-purple-100 text-purple-800 dark:bg-purple-950/80 dark:text-purple-300 font-bold border border-purple-200 dark:border-purple-800">
                    LIVE
                  </span>
                </div>
                <div className="flex items-center gap-1.5 mt-0.5 text-xs">
                  <span className="font-extrabold text-blue-600 dark:text-blue-400">{selectedSection}</span>
                  <span className="text-slate-400 font-bold">vs</span>
                  <span className="font-extrabold text-purple-600 dark:text-purple-400">{compareSection}</span>
                </div>
              </div>
            </div>

            {/* Clash Beacon */}
            {comparisonInsights && (
              <div
                className={`px-2.5 py-1 rounded-xl text-xs font-black border flex items-center gap-1 shrink-0 ${
                  (comparisonInsights.roomClashes > 0 || comparisonInsights.facultyClashes > 0)
                    ? 'bg-rose-50 dark:bg-rose-950/60 text-rose-600 border-rose-200 dark:border-rose-800 animate-pulse'
                    : 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 border-emerald-200 dark:border-emerald-800'
                }`}
              >
                {(comparisonInsights.roomClashes > 0 || comparisonInsights.facultyClashes > 0) ? (
                  <>
                    <AlertTriangle className="w-3.5 h-3.5" />
                    <span>{comparisonInsights.roomClashes + comparisonInsights.facultyClashes} Conflicts</span>
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
                    <span>0 Clashes</span>
                  </>
                )}
              </div>
            )}
          </div>

          {/* View Mode Segmented Switcher */}
          <div className="flex items-center bg-slate-100 dark:bg-slate-800/80 p-1 rounded-xl border border-slate-200 dark:border-slate-700/80 w-full text-xs">
            <button
              type="button"
              onClick={() => setCompareViewType('interleaved')}
              className={`flex-1 flex items-center justify-center gap-1.5 py-1.5 rounded-lg font-bold transition-all cursor-pointer ${
                compareViewType === 'interleaved'
                  ? 'bg-purple-600 text-white shadow-xs font-black'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              <LayoutList className="w-3.5 h-3.5" />
              Day Diff
            </button>
            <button
              type="button"
              onClick={() => setCompareViewType('sideBySide')}
              className={`flex-1 flex items-center justify-center gap-1.5 py-1.5 rounded-lg font-bold transition-all cursor-pointer ${
                compareViewType === 'sideBySide'
                  ? 'bg-purple-600 text-white shadow-xs font-black'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              <Columns className="w-3.5 h-3.5" />
              Dual Column
            </button>
          </div>
        </div>

        {/* Card 2: Comparative Resource Telemetry */}
        <div className="lg:col-span-2 bg-gradient-to-r from-slate-950 via-slate-900 to-indigo-950 border border-indigo-800/40 rounded-2xl p-4 shadow-md text-white flex flex-col justify-center">
          {comparisonInsights ? (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 w-full">
              {/* Shared Faculty */}
              <div className="flex flex-col">
                <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Shared Faculty</span>
                <span className="font-black text-sm text-white flex items-center gap-1.5 mt-0.5">
                  <Users className="w-4 h-4 text-indigo-400" />
                  {comparisonInsights.sharedFaculty.length} Instructors
                </span>
                <span className="text-[10px] text-slate-400 mt-1">Cross-assigned</span>
              </div>

              {/* Concurrent Labs */}
              <div className="flex flex-col">
                <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Concurrent Labs</span>
                <span className="font-black text-sm text-white flex items-center gap-1.5 mt-0.5">
                  <FlaskConical className="w-4 h-4 text-purple-400" />
                  {comparisonInsights.simultaneousLabs} Lab Slots
                </span>
                <span className="text-[10px] text-slate-400 mt-1">Parallel practicals</span>
              </div>

              {/* Total Slots A vs B */}
              <div className="flex flex-col">
                <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Teaching Volume</span>
                <span className="font-black text-sm text-white flex items-center gap-1 mt-0.5">
                  <span className="text-blue-400 font-bold">{comparisonInsights.totalSlotsA}</span>
                  <span className="text-slate-500 font-normal">vs</span>
                  <span className="text-purple-400 font-bold">{comparisonInsights.totalSlotsB}</span>
                  <span className="text-[11px] text-slate-400 font-normal">slots</span>
                </span>
                <span className="text-[10px] text-slate-400 mt-1">Section A vs B</span>
              </div>

              {/* Clash Analysis */}
              <div className="flex flex-col">
                <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Clash Breakdown</span>
                <span className="font-black text-sm text-white flex items-center gap-1 mt-0.5">
                  <Building2 className="w-4 h-4 text-amber-400" />
                  <span>{comparisonInsights.roomClashes} Room • {comparisonInsights.facultyClashes} Fac</span>
                </span>
                <span className="text-[10px] text-slate-400 mt-1">Physical overlap</span>
              </div>
            </div>
          ) : (
            <div className="text-center text-slate-400 text-xs py-4">Calculating comparative insights...</div>
          )}
        </div>
      </div>

      {/* 2. Unified Command & Scope Toolbar (Matching Single Grid & Faculty View Pattern) */}
      <div className="px-4 sm:px-6 py-2.5 bg-slate-50/95 dark:bg-slate-900/95 border border-slate-300 dark:border-slate-700 rounded-2xl shadow-xs flex flex-wrap lg:flex-nowrap items-center justify-between gap-2.5 text-xs">
        {/* Left: Scope Selectors */}
        <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
          {/* Version Selector */}
          {versions && versions.length > 0 && onSelectVersionId && (
            <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2.5 py-1 rounded-xl shadow-2xs">
              <Layers className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
              <select
                value={selectedVersionId}
                onChange={(e) => onSelectVersionId(Number(e.target.value))}
                className="bg-transparent text-slate-800 dark:text-slate-100 font-bold text-xs outline-none cursor-pointer max-w-[170px] truncate"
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
              className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
              title="Filter by Academic Year"
            >
              <option value="ALL" className="bg-white dark:bg-slate-900">All Years</option>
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
              className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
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
              <div className="flex items-center gap-1 bg-blue-50 dark:bg-blue-950/80 border border-blue-300 dark:border-blue-700 px-2.5 py-1 rounded-xl shadow-2xs">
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

              <div className="flex items-center gap-1 bg-purple-50 dark:bg-purple-950/80 border border-purple-300 dark:border-purple-700 px-2.5 py-1 rounded-xl shadow-2xs">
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
              className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
              title="Sort Sections Order"
            >
              <option value="NAME_ASC" className="bg-white dark:bg-slate-900">Sort A-Z</option>
              <option value="NAME_DESC" className="bg-white dark:bg-slate-900">Sort Z-A</option>
            </select>
          )}

          {/* Section Count Badge */}
          {filteredAndSortedSections && (
            <span className="text-[10.5px] font-bold text-slate-400 bg-slate-200/70 dark:bg-slate-800 px-2 py-0.5 rounded-lg hidden xl:inline">
              {filteredAndSortedSections.length} Sec
            </span>
          )}
        </div>

        {/* Right: Actions Cluster */}
        <div className="flex items-center gap-1.5 shrink-0">
          {onOpenInspector && (
            <button
              onClick={onOpenInspector}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-slate-900 dark:bg-slate-800 text-white text-xs font-bold hover:bg-slate-800 dark:hover:bg-slate-700 transition-all shadow-2xs cursor-pointer border border-slate-700 whitespace-nowrap"
              title="Open Free Slot & Room Inspector Drawer"
            >
              <Search className="w-3 h-3 text-blue-400" /> Free Venue Inspector
            </button>
          )}
          {onExportICal && (
            <button
              onClick={onExportICal}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-bold text-slate-700 dark:text-slate-200 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 transition-colors cursor-pointer shadow-2xs whitespace-nowrap"
              title="Export Comparison iCal"
            >
              <Calendar className="w-3.5 h-3.5 text-purple-600" /> iCal (.ics)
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

      {/* VIEW TYPE 1: DAY-BY-DAY INTERLEAVED DIFF (FULL WIDTH) */}
      {compareViewType === 'interleaved' && comparisonInsights && (
        <div className="w-full overflow-x-auto rounded-2xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 shadow-md">
          <table className="w-full border-collapse text-xs table-fixed min-w-[1050px]">
            <colgroup>
              <col className="w-[110px]" />
              <col className="w-[105px]" />
              <col className="w-[105px]" />
              <col className="w-[32px]" />
              <col className="w-[105px]" />
              <col className="w-[105px]" />
              <col className="w-[105px]" />
              <col className="w-[32px]" />
              <col className="w-[105px]" />
              <col className="w-[105px]" />
              <col className="w-[105px]" />
            </colgroup>
            <thead>
              <tr className="bg-slate-100 dark:bg-slate-900 border-b border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 text-center font-black">
                <th className="p-2 border-r border-slate-300 dark:border-slate-700 bg-slate-200/90 dark:bg-slate-950 text-xs uppercase tracking-wider text-slate-800 dark:text-slate-200">
                  Day / Cohort
                </th>
                <th className="p-2 border-r border-slate-300 dark:border-slate-700">
                  Period 1<br />
                  <span className="text-[10px] font-mono text-slate-500 font-normal">08:15–09:05</span>
                </th>
                <th className="p-2 border-r border-slate-300 dark:border-slate-700">
                  Period 2<br />
                  <span className="text-[10px] font-mono text-slate-500 font-normal">09:05–09:55</span>
                </th>
                <th className="p-0.5 border-r border-slate-300 dark:border-slate-700 bg-amber-100/90 dark:bg-amber-950/50 text-[9px] text-amber-900 dark:text-amber-300 font-black">
                  B
                </th>
                <th className="p-2 border-r border-slate-300 dark:border-slate-700">
                  Period 3<br />
                  <span className="text-[10px] font-mono text-slate-500 font-normal">10:10–11:00</span>
                </th>
                <th className="p-2 border-r border-slate-300 dark:border-slate-700">
                  Period 4<br />
                  <span className="text-[10px] font-mono text-slate-500 font-normal">11:00–11:50</span>
                </th>
                <th className="p-2 border-r border-slate-300 dark:border-slate-700">
                  Period 5<br />
                  <span className="text-[10px] font-mono text-slate-500 font-normal">11:50–12:40</span>
                </th>
                <th className="p-0.5 border-r border-slate-300 dark:border-slate-700 bg-indigo-100/90 dark:bg-indigo-950/50 text-[9px] text-indigo-900 dark:text-indigo-300 font-black">
                  L
                </th>
                <th className="p-2 border-r border-slate-300 dark:border-slate-700">
                  Period 6<br />
                  <span className="text-[10px] font-mono text-slate-500 font-normal">01:40–02:30</span>
                </th>
                <th className="p-2 border-r border-slate-300 dark:border-slate-700">
                  Period 7<br />
                  <span className="text-[10px] font-mono text-slate-500 font-normal">02:30–03:20</span>
                </th>
                <th className="p-2">
                  Period 8<br />
                  <span className="text-[10px] font-mono text-slate-500 font-normal">03:20–04:05</span>
                </th>
              </tr>
            </thead>

            <tbody className="divide-y divide-slate-300 dark:divide-slate-700">
              {DAYS.map((day) => {
                const renderCell = (
                  entry: SlotEntry | undefined,
                  otherEntry: SlotEntry | undefined,
                  cohortColor: 'blue' | 'purple',
                  pId: number
                ) => {
                  const isRoomClash =
                    entry &&
                    otherEntry &&
                    entry.roomCode &&
                    otherEntry.roomCode &&
                    entry.roomCode === otherEntry.roomCode &&
                    entry.roomCode !== 'VIRTUAL_LIBRARY';
                  const fA = entry?.facultyName || (entry?.facultyNames && entry.facultyNames[0]);
                  const fB = otherEntry?.facultyName || (otherEntry?.facultyNames && otherEntry.facultyNames[0]);
                  const isFacClash = fA && fB && fA === fB && fA !== 'Unassigned';
                  const isClash = isRoomClash || isFacClash || entry?.hasClash;

                  if (!entry) {
                    return (
                      <td
                        key={pId}
                        className="border-r border-slate-300 dark:border-slate-700 p-1.5 align-middle bg-slate-50/30 dark:bg-slate-900/20 text-center"
                      >
                        <div className="h-12 rounded-lg border border-dashed border-slate-200 dark:border-slate-800 flex items-center justify-center text-slate-400 dark:text-slate-600 text-[10.5px]">
                          Free
                        </div>
                      </td>
                    );
                  }

                  const isLab = entry.subjectType === 'P' || entry.subjectCode?.includes('(P)');
                  const isTut = entry.subjectType === 'T' || entry.subjectCode?.includes('(T)');
                  const borderLeftColor = isClash
                    ? 'border-l-rose-600'
                    : isLab
                    ? 'border-l-purple-600'
                    : isTut
                    ? 'border-l-emerald-600'
                    : 'border-l-blue-600';

                  const bgColor = isClash
                    ? 'bg-rose-50/80 dark:bg-rose-950/40'
                    : isLab
                    ? 'bg-purple-50/60 dark:bg-purple-950/25'
                    : isTut
                    ? 'bg-emerald-50/60 dark:bg-emerald-950/25'
                    : 'bg-blue-50/60 dark:bg-blue-950/25';

                  const facShort =
                    entry.facultyName || (Array.isArray(entry.facultyNames) && entry.facultyNames[0]) || '';

                  return (
                    <td
                      key={pId}
                      onClick={() => onCellClick(entry)}
                      className="border-r border-slate-300 dark:border-slate-700 p-1.5 align-middle cursor-pointer transition-all hover:scale-[1.01] hover:z-10"
                    >
                      <div
                        className={`h-12 p-1.5 rounded-lg border-l-[3.5px] ${borderLeftColor} border-t border-r border-b border-slate-300 dark:border-slate-700 ${bgColor} flex flex-col justify-between shadow-2xs`}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-black text-slate-950 dark:text-white text-xs truncate">
                            {entry.subjectCode}
                          </span>
                          {isClash && (
                            <span className="text-[8.5px] font-black px-1 rounded bg-rose-600 text-white animate-pulse">
                              {isRoomClash ? `CLASH R:${entry.roomCode}` : 'FAC CLASH'}
                            </span>
                          )}
                          {isLab && !isClash && (
                            <span className="text-[8.5px] font-black px-1 rounded bg-purple-200 dark:bg-purple-900 text-purple-900 dark:text-purple-200">
                              LAB
                            </span>
                          )}
                        </div>

                        <div className="flex items-center justify-between gap-1 text-[9.5px]">
                          {entry.roomCode ? (
                            <span className="font-bold px-1 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-300 dark:border-slate-700 font-mono">
                              {entry.roomCode}
                            </span>
                          ) : (
                            <span />
                          )}
                          {facShort && (
                            <span className="text-slate-600 dark:text-slate-400 font-semibold truncate max-w-[65px] text-right">
                              {facShort}
                            </span>
                          )}
                        </div>
                      </div>
                    </td>
                  );
                };

                return (
                  <React.Fragment key={day}>
                    {/* Day Header Row */}
                    <tr className="bg-slate-100/90 dark:bg-slate-800/90 border-t-2 border-b border-slate-300 dark:border-slate-700">
                      <td
                        colSpan={11}
                        className="py-2 px-3 font-black text-xs uppercase tracking-wider text-slate-800 dark:text-slate-200"
                      >
                        <span className="inline-flex items-center gap-2">
                          <Calendar className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
                          {day} • Dual Cohort Period Alignment
                        </span>
                      </td>
                    </tr>

                    {/* Row 1: Section A */}
                    <tr className="hover:bg-blue-50/20 dark:hover:bg-blue-950/10 transition-colors">
                      <td className="p-2 border-r border-slate-300 dark:border-slate-700 bg-blue-50/60 dark:bg-blue-950/30 text-center align-middle">
                        <span
                          className="font-black text-xs text-blue-900 dark:text-blue-200 block truncate"
                          title={selectedSection}
                        >
                          {selectedSection}
                        </span>
                        <span className="text-[9.5px] font-mono text-blue-600 dark:text-blue-400 font-bold block">
                          Section A
                        </span>
                      </td>
                      {renderCell(
                        comparisonInsights.slotMapA.get(`${day}_1`),
                        comparisonInsights.slotMapB.get(`${day}_1`),
                        'blue',
                        1
                      )}
                      {renderCell(
                        comparisonInsights.slotMapA.get(`${day}_2`),
                        comparisonInsights.slotMapB.get(`${day}_2`),
                        'blue',
                        2
                      )}
                      <td className="border-r border-slate-300 dark:border-slate-700 bg-amber-50/70 dark:bg-amber-950/30 text-center font-bold text-[9px] text-amber-900 dark:text-amber-400 p-0.5">
                        B
                      </td>
                      {renderCell(
                        comparisonInsights.slotMapA.get(`${day}_3`),
                        comparisonInsights.slotMapB.get(`${day}_3`),
                        'blue',
                        3
                      )}
                      {renderCell(
                        comparisonInsights.slotMapA.get(`${day}_4`),
                        comparisonInsights.slotMapB.get(`${day}_4`),
                        'blue',
                        4
                      )}
                      {renderCell(
                        comparisonInsights.slotMapA.get(`${day}_5`),
                        comparisonInsights.slotMapB.get(`${day}_5`),
                        'blue',
                        5
                      )}
                      <td className="border-r border-slate-300 dark:border-slate-700 bg-slate-100/90 dark:bg-slate-900/90 text-center font-bold text-[9px] text-indigo-900 dark:text-indigo-300 p-0.5">
                        L
                      </td>
                      {renderCell(
                        comparisonInsights.slotMapA.get(`${day}_6`),
                        comparisonInsights.slotMapB.get(`${day}_6`),
                        'blue',
                        6
                      )}
                      {renderCell(
                        comparisonInsights.slotMapA.get(`${day}_7`),
                        comparisonInsights.slotMapB.get(`${day}_7`),
                        'blue',
                        7
                      )}
                      {renderCell(
                        comparisonInsights.slotMapA.get(`${day}_8`),
                        comparisonInsights.slotMapB.get(`${day}_8`),
                        'blue',
                        8
                      )}
                    </tr>

                    {/* Row 2: Section B */}
                    <tr className="border-b border-slate-300 dark:border-slate-700 hover:bg-purple-50/20 dark:hover:bg-purple-950/10 transition-colors">
                      <td className="p-2 border-r border-slate-300 dark:border-slate-700 bg-purple-50/60 dark:bg-purple-950/30 text-center align-middle">
                        <span
                          className="font-black text-xs text-purple-900 dark:text-purple-200 block truncate"
                          title={compareSection}
                        >
                          {compareSection}
                        </span>
                        <span className="text-[9.5px] font-mono text-purple-600 dark:text-purple-400 font-bold block">
                          Section B
                        </span>
                      </td>
                      {renderCell(
                        comparisonInsights.slotMapB.get(`${day}_1`),
                        comparisonInsights.slotMapA.get(`${day}_1`),
                        'purple',
                        1
                      )}
                      {renderCell(
                        comparisonInsights.slotMapB.get(`${day}_2`),
                        comparisonInsights.slotMapA.get(`${day}_2`),
                        'purple',
                        2
                      )}
                      <td className="border-r border-slate-300 dark:border-slate-700 bg-amber-50/70 dark:bg-amber-950/30 text-center font-bold text-[9px] text-amber-900 dark:text-amber-400 p-0.5">
                        B
                      </td>
                      {renderCell(
                        comparisonInsights.slotMapB.get(`${day}_3`),
                        comparisonInsights.slotMapA.get(`${day}_3`),
                        'purple',
                        3
                      )}
                      {renderCell(
                        comparisonInsights.slotMapB.get(`${day}_4`),
                        comparisonInsights.slotMapA.get(`${day}_4`),
                        'purple',
                        4
                      )}
                      {renderCell(
                        comparisonInsights.slotMapB.get(`${day}_5`),
                        comparisonInsights.slotMapA.get(`${day}_5`),
                        'purple',
                        5
                      )}
                      <td className="border-r border-slate-300 dark:border-slate-700 bg-slate-100/90 dark:bg-slate-900/90 text-center font-bold text-[9px] text-indigo-900 dark:text-indigo-300 p-0.5">
                        L
                      </td>
                      {renderCell(
                        comparisonInsights.slotMapB.get(`${day}_6`),
                        comparisonInsights.slotMapA.get(`${day}_6`),
                        'purple',
                        6
                      )}
                      {renderCell(
                        comparisonInsights.slotMapB.get(`${day}_7`),
                        comparisonInsights.slotMapA.get(`${day}_7`),
                        'purple',
                        7
                      )}
                      {renderCell(
                        comparisonInsights.slotMapB.get(`${day}_8`),
                        comparisonInsights.slotMapA.get(`${day}_8`),
                        'purple',
                        8
                      )}
                    </tr>
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* VIEW TYPE 2: SYNCHRONIZED DUAL COLUMN */}
      {compareViewType === 'sideBySide' && (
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
            />
          </div>
        </div>
      )}
    </div>
  );
}
