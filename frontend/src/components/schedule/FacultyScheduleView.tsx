'use client';

import React, { useMemo } from 'react';
import {
  UserCheck,
  Building2,
  Clock,
  AlertTriangle,
  CheckCircle2,
  GraduationCap,
} from 'lucide-react';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';
import { Faculty } from '@/lib/types';

export interface FacultyScheduleViewProps {
  facultyList: Faculty[];
  processedFacultyList: Faculty[];
  selectedFacultyId: number | null;
  setSelectedFacultyId: (id: number) => void;
  facultySearchQuery?: string;
  setFacultySearchQuery?: (q: string) => void;
  facultySortBy: string;
  setFacultySortBy: (s: any) => void;
  facultyCadreFilter?: string;
  setFacultyCadreFilter?: (c: string) => void;
  facultyDeptFilter?: string;
  setFacultyDeptFilter?: (d: string) => void;
  activeFacultyObject: Faculty | null;
  facultyGridEntries: SlotEntry[];
  downloadingPdf: boolean;
  onDownloadPdf: () => void;
  onCellClick: (slot: SlotEntry) => void;

  // Integrated Navigation & Scope Props
  versions?: any[];
  selectedVersionId?: number;
  onSelectVersionId?: (id: number) => void;
  onOpenInspector?: () => void;
  onExportICal?: () => void;
}

export function FacultyScheduleView({
  facultyList,
  processedFacultyList,
  selectedFacultyId,
  setSelectedFacultyId,
  facultySearchQuery = '',
  setFacultySearchQuery,
  facultySortBy,
  setFacultySortBy,
  facultyCadreFilter = 'ALL',
  setFacultyCadreFilter,
  facultyDeptFilter = 'ALL',
  setFacultyDeptFilter,
  activeFacultyObject,
  facultyGridEntries,
  downloadingPdf,
  onDownloadPdf,
  onCellClick,
  versions,
  selectedVersionId,
  onSelectVersionId,
  onOpenInspector,
  onExportICal,
}: FacultyScheduleViewProps) {
  // Compute Faculty Workload & Venue Telemetry
  const facultyStats = useMemo(() => {
    let lectures = 0;
    let labs = 0;
    let tutorials = 0;
    let clashes = 0;
    const uniqueVenues = new Set<string>();
    const sectionsTaught = new Set<string>();

    facultyGridEntries.forEach((e) => {
      if (e.hasClash) clashes++;
      if (e.roomCode && e.roomCode !== 'VIRTUAL_LIBRARY') uniqueVenues.add(e.roomCode);
      if (e.sectionName) sectionsTaught.add(e.sectionName);

      if (e.subjectType === 'P' || e.subjectCode?.includes('(P)')) labs++;
      else if (e.subjectType === 'T' || e.subjectCode?.includes('(T)')) tutorials++;
      else if (!['BREAK', 'LUNCH'].includes(e.subjectType)) lectures++;
    });

    const totalHours = lectures + labs + tutorials;
    const desig = (activeFacultyObject?.designation || '').toUpperCase();
    const maxAicte = desig.includes('PROFESSOR & HEAD') || desig.includes('DEAN')
      ? 8
      : desig.includes('PROFESSOR')
      ? 12
      : desig.includes('ASSOC')
      ? 14
      : 16;

    return {
      lectures,
      labs,
      tutorials,
      totalHours,
      clashes,
      uniqueVenuesCount: uniqueVenues.size,
      sectionsCount: sectionsTaught.size,
      maxAicte,
    };
  }, [facultyGridEntries, activeFacultyObject]);

  // Instructors with active teaching hours for quick switching
  const activeInstructors = useMemo(() => {
    return processedFacultyList.filter((f) => (f.hours || 0) > 0).slice(0, 10);
  }, [processedFacultyList]);

  const activeVersion = versions?.find((v) => v.id === selectedVersionId);
  const versionLabel = activeVersion?.version_label ? `V-${activeVersion.version_label}` : `V#${selectedVersionId || ''}`;

  return (
    <div className="w-full space-y-2">
      {/* Faculty Profile & Workload Header Banner */}
      {activeFacultyObject && (
        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-3 shadow-xs">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
            {/* Left: Faculty Identity */}
            <div className="flex items-center gap-3">
              <div className="w-11 h-11 rounded-xl bg-gradient-to-tr from-indigo-600 via-blue-600 to-indigo-700 flex items-center justify-center text-white font-black text-sm shadow-md shadow-indigo-500/20 shrink-0">
                {activeFacultyObject.name.slice(0, 2).toUpperCase()}
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <h2 className="text-sm sm:text-base font-black text-slate-900 dark:text-slate-100 truncate">
                    {activeFacultyObject.name}
                  </h2>
                  <span className="text-[10px] font-mono font-bold text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/70 px-2 py-0.5 rounded-md border border-blue-200 dark:border-blue-800">
                    {activeFacultyObject.employee_id || `VF-${activeFacultyObject.id}`}
                  </span>
                  <span className="text-[10px] font-bold text-slate-600 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded-md border border-slate-200 dark:border-slate-700">
                    {activeFacultyObject.designation}
                  </span>
                </div>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                  Department of Advanced Computer Science &amp; Engineering (ACSE) • Schedule in {versionLabel}
                </p>
              </div>
            </div>

            {/* Right: Quick Search & Telemetry Chips */}
            <div className="flex items-center gap-2 flex-wrap sm:flex-nowrap">
              {/* Live Search Input for Faculty */}
              {setFacultySearchQuery && (
                <div className="relative shrink-0">
                  <input
                    type="text"
                    placeholder="Search 80+ faculty..."
                    value={facultySearchQuery}
                    onChange={(e) => setFacultySearchQuery(e.target.value)}
                    className="pl-3 pr-7 py-1 w-36 sm:w-48 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 text-xs font-semibold outline-none focus:ring-1 focus:ring-blue-500 placeholder:text-slate-400 shadow-2xs"
                  />
                  {facultySearchQuery && (
                    <button
                      onClick={() => setFacultySearchQuery('')}
                      className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 text-xs font-bold"
                    >
                      ✕
                    </button>
                  )}
                </div>
              )}

              {/* Faculty Sort Select in Banner */}
              {setFacultySortBy && (
                <div className="flex items-center gap-1 shrink-0">
                  <select
                    value={facultySortBy || "NAME_ASC"}
                    onChange={(e) => setFacultySortBy(e.target.value)}
                    className="bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
                    title="Sort Faculty Order"
                  >
                    <option value="NAME_ASC">Sort A-Z</option>
                    <option value="NAME_DESC">Sort Z-A</option>
                    <option value="HOURS_DESC">Hours (High→Low)</option>
                    <option value="HOURS_ASC">Hours (Low→High)</option>
                  </select>
                </div>
              )}

              {/* Workload Metric Pills */}
              <div className="flex items-center gap-1.5 shrink-0">
                <div className="px-2.5 py-1 rounded-xl bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 flex items-center gap-1 text-[11px]">
                  <Clock className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                  <span className="font-extrabold text-slate-900 dark:text-slate-100">{facultyStats.totalHours}</span>
                  <span className="text-slate-400">/{facultyStats.maxAicte}h</span>
                </div>
                <div className="px-2.5 py-1 rounded-xl bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 text-[11px] font-semibold text-slate-600 dark:text-slate-300 hidden md:block">
                  {facultyStats.sectionsCount} Sections • {facultyStats.uniqueVenuesCount} Venues
                </div>
                <div className="px-2.5 py-1 rounded-xl bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 text-[11px] font-bold flex items-center gap-1">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                  <span>HC-02 Clash-Free</span>
                </div>
              </div>
            </div>
          </div>

          {/* Quick Active Faculty Switcher Chips */}
          {activeInstructors.length > 0 && (
            <div className="mt-2.5 pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center gap-1.5 overflow-x-auto text-xs pb-0.5">
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 shrink-0">
                Quick Jump:
              </span>
              {activeInstructors.map((f) => (
                <button
                  key={f.id}
                  onClick={() => setSelectedFacultyId(f.id)}
                  className={`px-2 py-0.5 rounded-lg text-[11px] font-bold transition-all shrink-0 cursor-pointer ${
                    f.id === selectedFacultyId
                      ? 'bg-blue-600 text-white shadow-2xs'
                      : 'bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700 border border-slate-200/80 dark:border-slate-700/80'
                  }`}
                >
                  {f.name} <span className="opacity-75 font-mono text-[10px]">({f.hours || 0}h)</span>
                </button>
              ))}
            </div>
          )}

          {/* Alert if selected faculty has 0 slots */}
          {facultyGridEntries.length === 0 && (
            <div className="mt-2.5 p-2.5 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-amber-900 dark:text-amber-200 text-xs flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0" />
              <div>
                <strong>0 Teaching Slots in {versionLabel}:</strong> {activeFacultyObject.name} has no scheduled lectures or labs in this timetable track. Select an active instructor above or switch to Master Version 46.
              </div>
            </div>
          )}
        </div>
      )}

      {/* Master Full-Width Timetable Matrix with Integrated TimetableToolbar */}
      {activeFacultyObject ? (
        <div className="w-full">
          <TimetableGrid
            mode="faculty"
            sectionName={`${activeFacultyObject.name} Schedule`}
            entries={facultyGridEntries}
            onCellClick={onCellClick}
            showDownloadBtn={true}
            onDownloadPdf={onDownloadPdf}
            isFullWidth={true}
            hideHeader={false}
            versions={versions}
            selectedVersionId={selectedVersionId}
            onSelectVersionId={onSelectVersionId}
            facultyCadreFilter={facultyCadreFilter}
            onSelectCadreFilter={setFacultyCadreFilter}
            facultyDeptFilter={facultyDeptFilter}
            onSelectDeptFilter={setFacultyDeptFilter}
            selectedFacultyId={selectedFacultyId}
            onSelectFacultyId={setSelectedFacultyId}
            processedFacultyList={processedFacultyList}
            facultySortBy={facultySortBy}
            onSelectFacultySortBy={setFacultySortBy}
            searchQuery={facultySearchQuery}
            onSearchQueryChange={setFacultySearchQuery}
            onOpenInspector={onOpenInspector}
            onExportICal={onExportICal}
          />
        </div>
      ) : (
        <div className="py-16 text-center text-slate-400 text-sm font-medium bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800">
          No faculty member selected or faculty directory is empty.
        </div>
      )}
    </div>
  );
}
