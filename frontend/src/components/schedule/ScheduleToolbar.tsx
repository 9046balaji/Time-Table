"use client";

import React from "react";
import {
  Grid,
  Columns,
  UserCheck,
  Building2,
  Search,
} from "lucide-react";

interface ScheduleToolbarProps {
  mode: 'matrix' | 'stack' | 'faculty' | 'compare' | 'inspector';
  setMode: (mode: 'matrix' | 'stack' | 'faculty' | 'compare' | 'inspector') => void;
  versions: any[];
  selectedVersionId: number;
  setSelectedVersionId: (id: number) => void;
  onOpenInspector: () => void;
  onExportICal: () => void;
  sectionYearFilter: string;
  setSectionYearFilter: (val: string) => void;
  sectionBranchFilter: string;
  setSectionBranchFilter: (val: string) => void;
  sectionSortBy: string;
  setSectionSortBy: (val: string) => void;
  selectedSection: string;
  setSelectedSection: (val: string) => void;
  compareSection?: string;
  setCompareSection?: (val: string) => void;
  filteredAndSortedSections: any[];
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
  onOpenInspector,
  onExportICal,
  sectionYearFilter,
  setSectionYearFilter,
  sectionBranchFilter,
  setSectionBranchFilter,
  sectionSortBy,
  setSectionSortBy,
  selectedSection,
  setSelectedSection,
  compareSection,
  setCompareSection,
  filteredAndSortedSections,
  gridSearchQuery,
  setGridSearchQuery,
  facultyCadreFilter,
  setFacultyCadreFilter,
  facultyDeptFilter,
  setFacultyDeptFilter,
  facultySortBy,
  setFacultySortBy,
  selectedFacultyId,
  setSelectedFacultyId,
  processedFacultyList,
}) => {
  return (
    <div className="space-y-1">
      {/* Top Header & Navigation Bar */}
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-3 py-0.5">
        <div className="shrink-0 min-w-max">
          <h1 className="text-xl sm:text-2xl font-black text-slate-900 dark:text-slate-100 tracking-tight whitespace-nowrap">
            Timetable Schedule Workbench
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 whitespace-nowrap">
            Interactive Section Grids, Side-by-Side Comparison &amp; Faculty Schedules
          </p>
        </div>

        {/* Global Quick Search across Sections */}
        {setGridSearchQuery && (
          <div className="relative shrink-0 w-full sm:w-56 md:w-64">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              placeholder="Search section / cohort..."
              value={gridSearchQuery || ""}
              onChange={(e) => setGridSearchQuery(e.target.value)}
              className="w-full pl-8 pr-6 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-800 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-blue-500 shadow-2xs"
            />
            {gridSearchQuery && (
              <button
                onClick={() => setGridSearchQuery("")}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 text-xs font-bold"
              >
                ✕
              </button>
            )}
          </div>
        )}

        {/* Mode Selector */}
        <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800/80 p-1 rounded-xl border border-slate-200 dark:border-slate-700 shadow-2xs shrink-0 overflow-x-auto">
          <button
            onClick={() => setMode('matrix')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'matrix' ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-2xs' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <Grid className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" /> Section Grid
          </button>

          <button
            onClick={() => setMode('compare')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'compare' ? 'bg-purple-600 text-white shadow-2xs' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <Columns className="w-3.5 h-3.5" /> Compare 2 Sections
          </button>

          <button
            onClick={() => setMode('faculty')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'faculty' ? 'bg-indigo-600 text-white shadow-2xs' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <UserCheck className="w-3.5 h-3.5" /> Faculty Schedules
          </button>

          <button
            onClick={() => setMode('inspector')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'inspector' ? 'bg-emerald-600 text-white shadow-2xs' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <Building2 className="w-4 h-4" /> Free Venues &amp; Resources
          </button>
        </div>
      </div>

      {/* Tier 2: Integrated Scope Filters & Sorting Bar for Section and Compare modes */}
      {(mode === 'matrix' || mode === 'compare') && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 bg-slate-50 dark:bg-slate-900/90 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-2xs text-xs">
          <div className="flex flex-wrap items-center gap-2">
            {/* Version Track */}
            {versions && versions.length > 0 && (
              <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2.5 py-1 rounded-xl shadow-2xs">
                <span className="text-[10px] font-black uppercase text-slate-500">Track:</span>
                <select
                  value={selectedVersionId}
                  onChange={(e) => setSelectedVersionId(Number(e.target.value))}
                  className="bg-transparent text-slate-900 dark:text-slate-100 font-bold text-xs outline-none cursor-pointer max-w-[160px] truncate"
                  title="Select Timetable Version"
                >
                  {versions.map((v) => (
                    <option key={v.id} value={v.id} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100">
                      V-{v.version_label || v.id} ({v.hard_violations_count ?? 0} Clashes)
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* Academic Year Filter */}
            <select
              value={sectionYearFilter || "ALL"}
              onChange={(e) => setSectionYearFilter(e.target.value)}
              className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2.5 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
              title="Filter by Academic Year"
            >
              <option value="ALL" className="bg-white dark:bg-slate-900">All Years</option>
              <option value="I" className="bg-white dark:bg-slate-900">I Year</option>
              <option value="II" className="bg-white dark:bg-slate-900">II Year</option>
              <option value="III" className="bg-white dark:bg-slate-900">III Year</option>
              <option value="IV" className="bg-white dark:bg-slate-900">IV Year</option>
            </select>

            {/* Branch Filter */}
            <select
              value={sectionBranchFilter || "ALL"}
              onChange={(e) => setSectionBranchFilter(e.target.value)}
              className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2.5 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
              title="Filter by Department / Branch"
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
            </select>

            {/* Section A (Primary Section Selector) */}
            {filteredAndSortedSections && filteredAndSortedSections.length > 0 && (
              <div className="flex items-center gap-1.5 bg-blue-50 dark:bg-blue-950/80 border border-blue-300 dark:border-blue-700 px-2.5 py-0.5 rounded-xl shadow-2xs">
                <Grid className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
                <span className="text-[10px] font-extrabold uppercase text-blue-700 dark:text-blue-300">
                  {mode === 'compare' ? 'A:' : 'Section:'}
                </span>
                <select
                  value={selectedSection}
                  onChange={(e) => setSelectedSection(e.target.value)}
                  className="bg-transparent text-blue-950 dark:text-blue-100 font-black text-xs outline-none cursor-pointer max-w-[150px] truncate"
                  title="Select Target Student Section"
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
                <span className="text-[10px] font-bold text-blue-700 dark:text-blue-300 bg-blue-200/70 dark:bg-blue-900/60 px-1.5 py-0.2 rounded font-mono shrink-0">
                  {filteredAndSortedSections.length}
                </span>
              </div>
            )}

            {/* Section B (Compare Mode Only) */}
            {mode === 'compare' && compareSection !== undefined && setCompareSection && filteredAndSortedSections && (
              <div className="flex items-center gap-1.5 bg-purple-50 dark:bg-purple-950/80 border border-purple-300 dark:border-purple-700 px-2.5 py-0.5 rounded-xl shadow-2xs">
                <Grid className="w-3.5 h-3.5 text-purple-600 dark:text-purple-400 shrink-0" />
                <span className="text-[10px] font-extrabold uppercase text-purple-700 dark:text-purple-300">B:</span>
                <select
                  value={compareSection}
                  onChange={(e) => setCompareSection(e.target.value)}
                  className="bg-transparent text-purple-950 dark:text-purple-100 font-black text-xs outline-none cursor-pointer max-w-[150px] truncate"
                  title="Select Comparison Section B"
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
            )}
          </div>

          {/* Right: Section Sorting Dropdown with Indicator Icon */}
          <div className="flex items-center gap-1.5">
            <span className="text-[10px] font-black uppercase text-slate-400 flex items-center gap-1">
              Sort:
            </span>
            <select
              value={sectionSortBy || "NAME_ASC"}
              onChange={(e) => setSectionSortBy(e.target.value)}
              className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2.5 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
              title="Sort Student Sections Order"
            >
              <option value="NAME_ASC" className="bg-white dark:bg-slate-900">Name (A → Z)</option>
              <option value="NAME_DESC" className="bg-white dark:bg-slate-900">Name (Z → A)</option>
              <option value="YEAR_ASC" className="bg-white dark:bg-slate-900">Year Level (I → IV)</option>
              <option value="YEAR_DESC" className="bg-white dark:bg-slate-900">Year Level (IV → I)</option>
            </select>
          </div>
        </div>
      )}

      {/* Tier 2: Integrated Scope Filters & Sorting Bar for Faculty mode */}
      {mode === 'faculty' && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 bg-slate-50 dark:bg-slate-900/90 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-2xs text-xs">
          <div className="flex flex-wrap items-center gap-2">
            {/* Version Track */}
            {versions && versions.length > 0 && (
              <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2.5 py-1 rounded-xl shadow-2xs">
                <span className="text-[10px] font-black uppercase text-slate-500">Track:</span>
                <select
                  value={selectedVersionId}
                  onChange={(e) => setSelectedVersionId(Number(e.target.value))}
                  className="bg-transparent text-slate-900 dark:text-slate-100 font-bold text-xs outline-none cursor-pointer max-w-[160px] truncate"
                  title="Select Timetable Version"
                >
                  {versions.map((v) => (
                    <option key={v.id} value={v.id} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100">
                      V-{v.version_label || v.id} ({v.hard_violations_count ?? 0} Clashes)
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* Faculty Cadre Filter */}
            {setFacultyCadreFilter && (
              <select
                value={facultyCadreFilter || "ALL"}
                onChange={(e) => setFacultyCadreFilter(e.target.value)}
                className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2.5 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
                title="Filter by Academic Cadre"
              >
                <option value="ALL" className="bg-white dark:bg-slate-900">All Cadres</option>
                <option value="PROF" className="bg-white dark:bg-slate-900">Professors</option>
                <option value="ASSOC" className="bg-white dark:bg-slate-900">Associate Profs</option>
                <option value="ASST" className="bg-white dark:bg-slate-900">Assistant Profs</option>
                <option value="HOD_DEAN" className="bg-white dark:bg-slate-900">HoD / Deans</option>
              </select>
            )}

            {/* Faculty Dept / Specialization Filter */}
            {setFacultyDeptFilter && (
              <select
                value={facultyDeptFilter || "ALL"}
                onChange={(e) => setFacultyDeptFilter(e.target.value)}
                className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2.5 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
                title="Filter by Department or Branch Specialization"
              >
                <option value="ALL" className="bg-white dark:bg-slate-900">All Specializations</option>
                <option value="ACSE" className="bg-white dark:bg-slate-900">ACSE Core</option>
                <option value="AIML" className="bg-white dark:bg-slate-900">AI &amp; ML</option>
                <option value="DS" className="bg-white dark:bg-slate-900">Data Science</option>
                <option value="CSBS" className="bg-white dark:bg-slate-900">CSBS</option>
              </select>
            )}

            {/* Faculty Selector with Badge Count */}
            {processedFacultyList && processedFacultyList.length > 0 && setSelectedFacultyId && (
              <div className="flex items-center gap-1.5 bg-indigo-50 dark:bg-indigo-950/80 border border-indigo-300 dark:border-indigo-700 px-2.5 py-0.5 rounded-xl shadow-2xs">
                <UserCheck className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400 shrink-0" />
                <span className="text-[10px] font-extrabold uppercase text-indigo-700 dark:text-indigo-300">
                  Faculty:
                </span>
                <select
                  value={selectedFacultyId ?? ""}
                  onChange={(e) => setSelectedFacultyId(Number(e.target.value))}
                  className="bg-transparent text-indigo-950 dark:text-indigo-100 font-black text-xs outline-none cursor-pointer max-w-[180px] truncate"
                  title="Select Faculty Member"
                >
                  {processedFacultyList.map((f: any) => (
                    <option key={f.id} value={f.id} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 font-bold">
                      {f.name} ({f.hours || 0}h)
                    </option>
                  ))}
                </select>
                <span className="text-[10px] font-bold text-indigo-700 dark:text-indigo-300 bg-indigo-200/70 dark:bg-indigo-900/60 px-1.5 py-0.2 rounded font-mono shrink-0">
                  {processedFacultyList.length}
                </span>
              </div>
            )}
          </div>

          {/* Right: Faculty Sorting Dropdown */}
          {setFacultySortBy && (
            <div className="flex items-center gap-1.5">
              <span className="text-[10px] font-black uppercase text-slate-400 flex items-center gap-1">
                Sort:
              </span>
              <select
                value={facultySortBy || "NAME_ASC"}
                onChange={(e) => setFacultySortBy(e.target.value)}
                className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2.5 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
                title="Sort Faculty Order"
              >
                <option value="NAME_ASC" className="bg-white dark:bg-slate-900">Name (A → Z)</option>
                <option value="NAME_DESC" className="bg-white dark:bg-slate-900">Name (Z → A)</option>
                <option value="HOURS_DESC" className="bg-white dark:bg-slate-900">Hours (High → Low)</option>
                <option value="HOURS_ASC" className="bg-white dark:bg-slate-900">Hours (Low → High)</option>
              </select>
            </div>
          )}
        </div>
      )}

    </div>
  );
};
