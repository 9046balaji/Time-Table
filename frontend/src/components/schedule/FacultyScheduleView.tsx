'use client';

import React from 'react';
import { AlertTriangle } from 'lucide-react';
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
  subjectList?: any[];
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
  subjectList,
}: FacultyScheduleViewProps) {
  const activeVersion = versions?.find((v) => v.id === selectedVersionId);
  const versionLabel = activeVersion?.version_label ? `V-${activeVersion.version_label}` : `V#${selectedVersionId || ''}`;

  return (
    <div className="w-full space-y-2">
      {/* Alert if selected faculty has 0 slots */}
      {activeFacultyObject && facultyGridEntries.length === 0 && (
        <div className="p-3 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-amber-900 dark:text-amber-200 text-xs flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0" />
          <div>
            <strong>0 Teaching Slots in {versionLabel}:</strong> {activeFacultyObject.name} has no scheduled lectures or labs in this timetable track. Select an active instructor from the faculty dropdown or switch to another version.
          </div>
        </div>
      )}

      {/* Master Full-Width Timetable Matrix with Integrated TimetableToolbar */}
      {activeFacultyObject ? (
        <div className="w-full">
          <TimetableGrid
            mode="faculty"
            sectionName={`${activeFacultyObject.name} Schedule`}
            facultyDesignation={activeFacultyObject.designation}
            facultyEmployeeId={activeFacultyObject.employee_id || `VF-${activeFacultyObject.id}`}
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
            subjectList={subjectList}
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
