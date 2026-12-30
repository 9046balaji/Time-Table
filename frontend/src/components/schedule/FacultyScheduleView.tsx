'use client';

import React from 'react';
import { AlertTriangle } from 'lucide-react';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';
import { Faculty, ConfiguredTimeSlot, PeriodConfigSlot } from '@/lib/types';
import type { ScheduleFilterOption } from '@/lib/scheduleSectionOptions';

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
  facultyDepartmentOptions?: ScheduleFilterOption[];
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
  timeSlots?: ConfiguredTimeSlot[];
  periodConfigs?: PeriodConfigSlot[];
}

export function FacultyScheduleView({
  facultyList: _facultyList,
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
  facultyDepartmentOptions,
  activeFacultyObject,
  facultyGridEntries,
  downloadingPdf: _downloadingPdf,
  onDownloadPdf,
  onCellClick,
  versions,
  selectedVersionId,
  onSelectVersionId,
  onOpenInspector,
  onExportICal,
  subjectList,
  timeSlots,
  periodConfigs,
}: FacultyScheduleViewProps) {
  const activeVersion = versions?.find((v) => v.id === selectedVersionId);
  const versionLabel = activeVersion?.version_label ? `V-${activeVersion.version_label}` : `V#${selectedVersionId || ''}`;

  return (
    <div className="w-full space-y-2">
      {/* Alert if selected faculty has 0 slots */}
      {activeFacultyObject && facultyGridEntries.length === 0 && (
        <div className="p-3 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-amber-800 dark:text-amber-200 text-xs flex items-center gap-2">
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
            facultyDepartmentOptions={facultyDepartmentOptions}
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
            timeSlots={timeSlots}
            periodConfigs={periodConfigs}
          />
        </div>
      ) : (
        <div className="py-16 text-center text-muted-foreground text-sm font-medium bg-card rounded-2xl border border-border">
          No faculty member selected or faculty directory is empty.
        </div>
      )}
    </div>
  );
}
