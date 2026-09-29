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
    <div className="w-full">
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
