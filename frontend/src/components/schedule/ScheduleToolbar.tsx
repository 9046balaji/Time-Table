'use client';

import React from 'react';
import {
  Grid,
  Columns,
  UserCheck,
  Building2,
  Layers,
  Calendar,
  Sparkles,
  Search,
  CheckCircle2,
  AlertTriangle,
  Radio,
} from 'lucide-react';
import { formatIndian12Hour } from '@/lib/dateUtils';

interface ScheduleToolbarProps {
  mode: 'matrix' | 'stack' | 'faculty' | 'compare' | 'inspector';
  setMode: (mode: 'matrix' | 'stack' | 'faculty' | 'compare' | 'inspector') => void;
  versions: any[];
  selectedVersionId: number;
  setSelectedVersionId: (id: number) => void;
  onExportICal: () => void;
  sectionYearFilter?: string;
  setSectionYearFilter?: (val: string) => void;
  sectionBranchFilter?: string;
  setSectionBranchFilter?: (val: string) => void;
  sectionSortBy?: string;
  setSectionSortBy?: (val: string) => void;
  selectedSection?: string;
  setSelectedSection?: (val: string) => void;
  compareSection?: string;
  setCompareSection?: (val: string) => void;
  filteredAndSortedSections?: any[];
  gridSearchQuery?: string;
  setGridSearchQuery?: (val: string) => void;
  isSidePanelCollapsed?: boolean;
  setIsSidePanelCollapsed?: (fn: (prev: boolean) => boolean) => void;
  facultyCadreFilter?: string;
  setFacultyCadreFilter?: (val: string) => void;
  facultyDeptFilter?: string;
  setFacultyDeptFilter?: (val: string) => void;
  facultySortBy?: string;
  setFacultySortBy?: (val: string) => void;
  selectedFacultyId?: number | null;
  setSelectedFacultyId?: (id: number) => void;
  processedFacultyList?: any[];
}

export const ScheduleToolbar: React.FC<ScheduleToolbarProps> = ({
  mode,
  setMode,
  versions,
  selectedVersionId,
  setSelectedVersionId,
  onExportICal,
  gridSearchQuery,
  setGridSearchQuery,
}) => {
  const activeVersion = versions?.find((v) => v.id === selectedVersionId) || versions?.[0];
  const clashCount = activeVersion?.hard_violations_count ?? 0;
  const versionLabel = activeVersion?.version_label
    ? `V-${activeVersion.version_label}`
    : selectedVersionId
      ? `V#${selectedVersionId}`
      : 'Loading…';

  const modes = [
    {
      id: 'matrix',
      label: 'Section Matrix',
      icon: Grid,
      desc: 'Single section interactive grid with drag-and-drop',
      badgeColor: 'text-blue-600 dark:text-blue-400',
    },
    {
      id: 'compare',
      label: 'Compare Sections',
      icon: Columns,
      desc: 'Side-by-side cohort comparison & clash audit',
      badgeColor: 'text-purple-600 dark:text-purple-400',
    },
    {
      id: 'faculty',
      label: 'Faculty Schedules',
      icon: UserCheck,
      desc: 'Instructor weekly workload & master timetables',
      badgeColor: 'text-indigo-600 dark:text-indigo-400',
    },
    {
      id: 'inspector',
      label: 'Venue Inspector',
      icon: Building2,
      desc: 'Real-time room availability & weekly venue matrix',
      badgeColor: 'text-emerald-600 dark:text-emerald-400',
    },
    {
      id: 'stack',
      label: 'Cohort Stack',
      icon: Layers,
      desc: 'Vertical cohort overview across sections',
      badgeColor: 'text-amber-600 dark:text-amber-400',
    },
  ] as const;

  return (
    <div className="w-full bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-2.5 sm:p-3 shadow-2xs space-y-2">
      {/* Compact Title Row */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-2.5">
        {/* Left: Title & Active Model Telemetry */}
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 border border-blue-100 dark:border-blue-800/80 shrink-0">
            <Calendar className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-[11px] font-bold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                VFSTR ACSE • Academic Operations
              </span>
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-mono font-bold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                <Sparkles className="w-3 h-3 text-blue-500" />
                {versionLabel}
              </span>
              <span
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-bold border ${
                  clashCount > 0
                    ? 'bg-rose-50 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-800'
                    : 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800'
                }`}
              >
                {clashCount > 0 ? (
                  <>
                    <AlertTriangle className="w-3 h-3 text-rose-500" /> {clashCount} Clashes
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-3 h-3 text-emerald-500" /> 0 Clashes
                  </>
                )}
              </span>
            </div>
            <h1 className="text-lg sm:text-xl font-black text-slate-900 dark:text-white tracking-tight mt-0.5">
              Smart Timetable Management
            </h1>
          </div>
        </div>

      </div>

      {/* Compact Options Row */}
      <div className="flex flex-col gap-1.5 border-t border-slate-100 pt-2 dark:border-slate-800 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 items-center gap-1 overflow-x-auto rounded-xl border border-slate-200/80 bg-slate-100/90 p-0.5 scrollbar-none dark:border-slate-700/80 dark:bg-slate-800/80">
          {modes.map((m) => {
            const Icon = m.icon;
            const isActive = mode === m.id;
            return (
              <button
                key={m.id}
                onClick={() => setMode(m.id as any)}
                className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
                  isActive
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs border border-slate-200/80 dark:border-slate-700'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200 hover:bg-white/60 dark:hover:bg-slate-700/60'
                }`}
                title={m.desc}
              >
                <Icon className={`w-3.5 h-3.5 ${isActive ? m.badgeColor : 'text-slate-500 dark:text-slate-400'}`} />
                <span>{m.label}</span>
              </button>
            );
          })}
        </div>
        {onExportICal && (
          <button
            onClick={onExportICal}
            className="inline-flex items-center justify-center gap-1.5 self-start rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-bold text-slate-700 shadow-2xs transition-all hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800/80 dark:text-slate-200 dark:hover:bg-slate-800 sm:self-auto"
            title="Subscribe via Apple / Google / Outlook Calendar (.ics feed)"
          >
            <Radio className="w-3.5 h-3.5 text-indigo-500" />
            <span>Calendar Feed</span>
          </button>
        )}
      </div>
    </div>
  );
};
