'use client';

import React, { useMemo } from 'react';
import {
  UserCheck,
  Search,
  Download,
  Printer,
  Calendar,
  Layers,
  GraduationCap,
  Building2,
  Clock,
  AlertTriangle,
  CheckCircle2,
  BookOpen,
  FlaskConical,
  Bookmark,
  Users,
} from 'lucide-react';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';
import { Faculty } from '@/lib/types';
import { VfstrLogo } from '@/components/ui/VfstrLogo';

export interface FacultyScheduleViewProps {
  facultyList: Faculty[];
  processedFacultyList: Faculty[];
  selectedFacultyId: number | null;
  setSelectedFacultyId: (id: number) => void;
  facultySearchQuery: string;
  setFacultySearchQuery: (q: string) => void;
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
  facultySearchQuery,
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

  const handlePrint = () => {
    window.print();
  };

  return (
    <div className="space-y-6">
      {/* Faculty Command & Scope Header */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 sm:p-5 shadow-sm space-y-4">
        {/* Top Info Banner */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <div className="p-2.5 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-800">
              <UserCheck className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-base font-black text-slate-900 dark:text-white">
                  Faculty Individual Schedule Matrix
                </h3>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-blue-100 text-blue-800 dark:bg-blue-950/80 dark:text-blue-300 font-bold border border-blue-200 dark:border-blue-800">
                  PERSONAL WORKLOAD
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Audit weekly teaching commitments, AICTE workload caps, and room allocations across student sections.
              </p>
            </div>
          </div>

          {/* Quick Search */}
          <div className="relative w-full sm:w-64">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search faculty name or ID..."
              value={facultySearchQuery}
              onChange={(e) => setFacultySearchQuery(e.target.value)}
              className="w-full pl-8 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500 shadow-2xs"
            />
            {facultySearchQuery && (
              <button
                onClick={() => setFacultySearchQuery('')}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 text-xs"
              >
                ✕
              </button>
            )}
          </div>
        </div>

        {/* Unified 2-Tier Command & Scope Deck */}
        <div className="pt-3 border-t border-slate-100 dark:border-slate-800 flex flex-col gap-2.5 text-xs">
          <div className="flex flex-wrap lg:flex-nowrap items-center justify-between gap-2.5">
            {/* Left: Scope Selectors */}
            <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
              {/* Version Selector */}
              {versions && versions.length > 0 && onSelectVersionId && (
                <div className="flex items-center gap-1 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2.5 py-1 rounded-xl shadow-2xs">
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

              {/* Cadre Filter */}
              {setFacultyCadreFilter && (
                <select
                  value={facultyCadreFilter}
                  onChange={(e) => setFacultyCadreFilter(e.target.value)}
                  className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
                  title="Filter by Academic Cadre"
                >
                  <option value="ALL">All Cadres</option>
                  <option value="PROF">Professors</option>
                  <option value="ASSOC">Associate Prof</option>
                  <option value="ASST">Assistant Prof</option>
                  <option value="HOD_DEAN">Deans &amp; HoD</option>
                </select>
              )}

              {/* Department Filter */}
              {setFacultyDeptFilter && (
                <select
                  value={facultyDeptFilter}
                  onChange={(e) => setFacultyDeptFilter(e.target.value)}
                  className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
                  title="Filter by Department"
                >
                  <option value="ALL">All Departments</option>
                  <option value="ACSE">ACSE (Core)</option>
                  <option value="AIML">AI &amp; ML</option>
                  <option value="DS">Data Science</option>
                  <option value="CSBS">CSBS</option>
                </select>
              )}

              {/* Faculty Selector */}
              <div className="flex items-center gap-1.5 bg-blue-50 dark:bg-blue-950/80 border border-blue-300 dark:border-blue-700 px-2.5 py-1 rounded-xl shadow-2xs">
                <Users className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
                <span className="text-[10px] font-extrabold uppercase text-blue-700 dark:text-blue-300 hidden sm:inline">Faculty:</span>
                <select
                  value={selectedFacultyId || ''}
                  onChange={(e) => setSelectedFacultyId(Number(e.target.value))}
                  className="bg-transparent text-blue-950 dark:text-blue-100 font-black text-xs outline-none cursor-pointer max-w-[200px] truncate"
                  title="Select Target Instructor"
                >
                  {processedFacultyList.map((f) => (
                    <option key={f.id} value={f.id} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 font-bold">
                      {f.name} ({f.employee_id || `VF-${f.id}`})
                    </option>
                  ))}
                </select>
              </div>

              {/* Faculty Sort */}
              <select
                value={facultySortBy}
                onChange={(e) => setFacultySortBy(e.target.value)}
                className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
                title="Sort Faculty Order"
              >
                <option value="NAME_ASC">Sort: Name (A-Z)</option>
                <option value="NAME_DESC">Sort: Name (Z-A)</option>
                <option value="HOURS_DESC">Sort: Hours (High→Low)</option>
                <option value="HOURS_ASC">Sort: Hours (Low→High)</option>
              </select>

              {/* Faculty Count Badge */}
              <span className="text-[10.5px] font-bold text-slate-400 bg-slate-200/70 dark:bg-slate-800 px-2 py-0.5 rounded-lg hidden xl:inline">
                {processedFacultyList.length} Faculty
              </span>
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
                  title="Export Faculty Calendar (.ics)"
                >
                  <Calendar className="w-3.5 h-3.5 text-purple-600" /> iCal (.ics)
                </button>
              )}
              <button
                onClick={handlePrint}
                title="Print Faculty Matrix"
                className="p-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 cursor-pointer shadow-2xs transition-colors"
              >
                <Printer className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={onDownloadPdf}
                disabled={downloadingPdf}
                title="Download Official Faculty Schedule PDF"
                className="flex items-center gap-1 px-2.5 py-1 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white font-black text-xs shadow-md shadow-blue-500/20 cursor-pointer transition-all whitespace-nowrap"
              >
                <Download className="w-3 h-3" />
                <span>{downloadingPdf ? 'Generating...' : 'PDF'}</span>
              </button>
            </div>
          </div>
        </div>

        {/* Executive Faculty Telemetry Ribbon */}
        {activeFacultyObject && (
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-5 gap-3 pt-3 border-t border-slate-100 dark:border-slate-800 text-xs">
            <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <span className="text-[10px] font-bold text-slate-400 uppercase block">Weekly Teaching Hours</span>
              <span className="font-black text-slate-900 dark:text-white text-xs flex items-center gap-1.5 mt-0.5">
                <Clock className="w-3.5 h-3.5 text-blue-600" />
                {facultyStats.totalHours} / {facultyStats.maxAicte} hrs
              </span>
            </div>

            <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <span className="text-[10px] font-bold text-slate-400 uppercase block">Lectures / Labs</span>
              <span className="font-black text-slate-900 dark:text-white text-xs flex items-center gap-1 mt-0.5">
                <span className="text-blue-600 font-bold">{facultyStats.lectures}L</span>
                <span className="text-slate-400">/</span>
                <span className="text-purple-600 font-bold">{facultyStats.labs}P</span>
                <span className="text-slate-400">/</span>
                <span className="text-emerald-600 font-bold">{facultyStats.tutorials}T</span>
              </span>
            </div>

            <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <span className="text-[10px] font-bold text-slate-400 uppercase block">Sections Taught</span>
              <span className="font-black text-slate-900 dark:text-white text-xs flex items-center gap-1 mt-0.5">
                <GraduationCap className="w-3.5 h-3.5 text-indigo-600" />
                {facultyStats.sectionsCount} Cohorts
              </span>
            </div>

            <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
              <span className="text-[10px] font-bold text-slate-400 uppercase block">Allocated Venues</span>
              <span className="font-black text-slate-900 dark:text-white text-xs flex items-center gap-1 mt-0.5">
                <Building2 className="w-3.5 h-3.5 text-amber-600" />
                {facultyStats.uniqueVenuesCount} Rooms
              </span>
            </div>

            <div
              className={`p-2.5 rounded-xl border col-span-2 sm:col-span-1 ${
                facultyStats.clashes > 0
                  ? 'bg-rose-50 dark:bg-rose-950/40 border-rose-200 dark:border-rose-800 text-rose-700 dark:text-rose-300 animate-pulse'
                  : 'bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-300'
              }`}
            >
              <span className="text-[10px] font-bold uppercase block opacity-80">Clash Integrity</span>
              <span className="font-black text-xs flex items-center gap-1 mt-0.5">
                {facultyStats.clashes > 0 ? (
                  <>
                    <AlertTriangle className="w-3.5 h-3.5 text-rose-600" />
                    {facultyStats.clashes} Clashes
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                    0 Clashes • Verified
                  </>
                )}
              </span>
            </div>
          </div>
        )}
      </div>

      {/* Faculty Timetable Grid */}
      {activeFacultyObject ? (
        <TimetableGrid
          sectionName={`${activeFacultyObject.name} Schedule`}
          entries={facultyGridEntries}
          onCellClick={onCellClick}
          hideHeader={false}
          showDownloadBtn={true}
          onDownloadPdf={onDownloadPdf}
        />
      ) : (
        <div className="py-16 text-center text-slate-400 text-sm font-medium bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800">
          No faculty member selected or faculty directory is empty.
        </div>
      )}
    </div>
  );
}
