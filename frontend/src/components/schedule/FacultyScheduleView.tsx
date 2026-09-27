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

  return (
    <div className="space-y-5 w-full">
      {/* Sleek Faculty Workload & Identity Ribbon (Matching SectionSolverRibbon Pattern) */}
      {activeFacultyObject && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 w-full">
          {/* Faculty Profile & Integrity Card */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2.5 rounded-xl bg-gradient-to-br from-blue-600 to-indigo-700 text-white shadow-md shadow-blue-500/20 shrink-0">
                <UserCheck className="w-5 h-5" />
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <h3 className="text-sm font-black text-slate-900 dark:text-white truncate">
                    {activeFacultyObject.name}
                  </h3>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-blue-100 text-blue-800 dark:bg-blue-950/80 dark:text-blue-300 font-bold border border-blue-200 dark:border-blue-800">
                    {activeFacultyObject.employee_id || `VF-${activeFacultyObject.id}`}
                  </span>
                </div>
                <div className="flex items-center gap-2 mt-1 text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                  <span className="truncate max-w-[160px]">{activeFacultyObject.designation || 'Faculty Member'}</span>
                  <span>•</span>
                  <span className="font-bold text-slate-700 dark:text-slate-300">{activeFacultyObject.department || 'ACSE'}</span>
                </div>
              </div>
            </div>

            <div
              className={`px-3 py-1.5 rounded-xl text-xs font-black border flex items-center gap-1.5 shrink-0 ${
                facultyStats.clashes > 0
                  ? 'bg-rose-50 dark:bg-rose-950/60 text-rose-600 border-rose-200 dark:border-rose-800 animate-pulse'
                  : 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 border-emerald-200 dark:border-emerald-800'
              }`}
            >
              {facultyStats.clashes > 0 ? (
                <>
                  <AlertTriangle className="w-3.5 h-3.5" />
                  <span>{facultyStats.clashes} Clashes</span>
                </>
              ) : (
                <>
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
                  <span>0 Clashes</span>
                </>
              )}
            </div>
          </div>

          {/* Faculty Workload Telemetry Card */}
          <div className="lg:col-span-2 bg-gradient-to-r from-slate-950 via-slate-900 to-indigo-950 border border-indigo-800/40 rounded-2xl p-4 shadow-md text-white flex flex-col sm:flex-row items-center justify-between gap-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 w-full">
              {/* Teaching Hours */}
              <div className="flex flex-col">
                <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Teaching Hours</span>
                <span className="font-black text-sm text-white flex items-center gap-1.5 mt-0.5">
                  <Clock className="w-4 h-4 text-blue-400" />
                  {facultyStats.totalHours} / {facultyStats.maxAicte} hrs
                </span>
                <div className="w-full bg-slate-800 rounded-full h-1.5 mt-1.5 overflow-hidden">
                  <div
                    className={`h-full rounded-full ${
                      facultyStats.totalHours > facultyStats.maxAicte
                        ? 'bg-amber-400'
                        : 'bg-blue-500'
                    }`}
                    style={{
                      width: `${Math.min(100, (facultyStats.totalHours / (facultyStats.maxAicte || 16)) * 100)}%`,
                    }}
                  />
                </div>
              </div>

              {/* L / P / T Breakdown */}
              <div className="flex flex-col">
                <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Class Split</span>
                <span className="font-black text-sm text-white flex items-center gap-1 mt-0.5">
                  <span className="text-blue-400 font-bold">{facultyStats.lectures}L</span>
                  <span className="text-slate-500">/</span>
                  <span className="text-purple-400 font-bold">{facultyStats.labs}P</span>
                  <span className="text-slate-500">/</span>
                  <span className="text-emerald-400 font-bold">{facultyStats.tutorials}T</span>
                </span>
                <span className="text-[10px] text-slate-400 mt-1">Theory / Practical / Tut</span>
              </div>

              {/* Sections Taught */}
              <div className="flex flex-col">
                <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Assigned Cohorts</span>
                <span className="font-black text-sm text-white flex items-center gap-1.5 mt-0.5">
                  <GraduationCap className="w-4 h-4 text-indigo-400" />
                  {facultyStats.sectionsCount} Sections
                </span>
                <span className="text-[10px] text-slate-400 mt-1">Student cohorts</span>
              </div>

              {/* Unique Venues */}
              <div className="flex flex-col">
                <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Allocated Venues</span>
                <span className="font-black text-sm text-white flex items-center gap-1.5 mt-0.5">
                  <Building2 className="w-4 h-4 text-amber-400" />
                  {facultyStats.uniqueVenuesCount} Rooms
                </span>
                <span className="text-[10px] text-slate-400 mt-1">Across campus</span>
              </div>
            </div>
          </div>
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
