'use client';

import { UserCheck, Search, Download } from 'lucide-react';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';
import { Faculty } from '@/lib/types';

interface FacultyScheduleViewProps {
  facultyList: Faculty[];
  processedFacultyList: Faculty[];
  selectedFacultyId: number | null;
  setSelectedFacultyId: (id: number) => void;
  facultySearchQuery: string;
  setFacultySearchQuery: (q: string) => void;
  facultySortBy: 'NAME_ASC' | 'HOURS_DESC';
  setFacultySortBy: (s: 'NAME_ASC' | 'HOURS_DESC') => void;
  activeFacultyObject: Faculty | null;
  facultyGridEntries: SlotEntry[];
  downloadingPdf: boolean;
  onDownloadPdf: () => void;
  onCellClick: (slot: SlotEntry) => void;
}

export function FacultyScheduleView({
  processedFacultyList,
  selectedFacultyId,
  setSelectedFacultyId,
  facultySearchQuery,
  setFacultySearchQuery,
  facultySortBy,
  setFacultySortBy,
  activeFacultyObject,
  facultyGridEntries,
  downloadingPdf,
  onDownloadPdf,
  onCellClick,
}: FacultyScheduleViewProps) {
  return (
    <div className="bg-white dark:bg-slate-900 p-6 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-6">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 border-b border-slate-200 dark:border-slate-800 pb-4">
        <div>
          <h3 className="text-lg font-extrabold text-slate-900 dark:text-white flex items-center gap-2">
            <UserCheck className="w-5 h-5 text-blue-600" /> Faculty Personal Schedule
          </h3>
          <p className="text-xs text-slate-500 mt-1">Select a faculty member to view their individual teaching matrix.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-48">
            <Search className="w-3 h-3 text-slate-400 absolute left-2.5 top-2.5" />
            <input
              type="text"
              placeholder="Search faculty..."
              value={facultySearchQuery}
              onChange={(e) => setFacultySearchQuery(e.target.value)}
              className="w-full pl-7 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none"
            />
          </div>
          <select
            value={facultySortBy}
            onChange={(e) => setFacultySortBy(e.target.value as 'NAME_ASC' | 'HOURS_DESC')}
            className="px-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white"
          >
            <option value="NAME_ASC">Sort: Name (A-Z)</option>
            <option value="HOURS_DESC">Sort: Hours (High→Low)</option>
          </select>
          <select
            value={selectedFacultyId || ''}
            onChange={(e) => setSelectedFacultyId(Number(e.target.value))}
            className="px-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white max-w-xs"
          >
            {processedFacultyList.map((f) => (
              <option key={f.id} value={f.id}>{f.name} ({f.employee_id || `VF-${f.id}`})</option>
            ))}
          </select>
          <button
            onClick={onDownloadPdf}
            disabled={downloadingPdf}
            className="px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold transition-colors cursor-pointer flex items-center gap-1.5"
          >
            <Download className="w-3.5 h-3.5" /> {downloadingPdf ? 'Generating...' : 'PDF'}
          </button>
        </div>
      </div>

      {activeFacultyObject ? (
        <TimetableGrid
          sectionName={`${activeFacultyObject.name} Schedule`}
          entries={facultyGridEntries}
          onCellClick={onCellClick}
          hideHeader={true}
        />
      ) : (
        <div className="py-12 text-center text-slate-400 text-sm font-medium">No faculty selected or faculty list is empty.</div>
      )}
    </div>
  );
}
