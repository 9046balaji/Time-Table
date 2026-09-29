'use client';

import React from 'react';
import {
  Filter,
  LayoutGrid,
  Users,
  MapPin,
  Sparkles,
  Search,
  Printer,
  Download,
  Minimize2,
  Maximize2,
  Layers,
  Calendar,
  Grid,
  GraduationCap,
} from 'lucide-react';

interface TimetableToolbarProps {
  activeFilter: string;
  setActiveFilter: (filter: string) => void;
  stats: {
    clashes: number;
    [key: string]: any;
  };
  displayMode: 'standard' | 'faculty' | 'venue' | 'course_hue';
  setDisplayMode: (mode: 'standard' | 'faculty' | 'venue' | 'course_hue') => void;
  searchQuery: string;
  setSearchQuery: (query: string) => void;
  density: 'compact' | 'normal' | 'spacious';
  setDensity: (density: 'compact' | 'normal' | 'spacious') => void;
  onPrint: () => void;
  showDownloadBtn?: boolean;
  onDownloadPdf?: () => void;
  isFullWidth?: boolean;
  onToggleFullWidth?: () => void;
  distinctSubjects: string[];
  highlightSubject: string | null;
  setHighlightSubject: (subj: string | null) => void;

  // Integrated Dropdown & Navigation Props (Space-Saving)
  versions?: any[];
  selectedVersionId?: number;
  onSelectVersionId?: (id: number) => void;
  sectionYearFilter?: string;
  onSelectYearFilter?: (val: string) => void;
  sectionBranchFilter?: string;
  onSelectBranchFilter?: (val: string) => void;
  sectionSortBy?: string;
  onSelectSortBy?: (val: string) => void;
  selectedSection?: string;
  onSelectSection?: (val: string) => void;
  filteredAndSortedSections?: any[];
  onOpenInspector?: () => void;
  onExportICal?: () => void;

  // Faculty Mode Specific Props
  mode?: 'section' | 'faculty';
  facultyCadreFilter?: string;
  onSelectCadreFilter?: (cadre: string) => void;
  facultyDeptFilter?: string;
  onSelectDeptFilter?: (dept: string) => void;
  selectedFacultyId?: number | null;
  onSelectFacultyId?: (id: number) => void;
  processedFacultyList?: any[];
  facultySortBy?: string;
  onSelectFacultySortBy?: (val: string) => void;
}

export function TimetableToolbar({
  activeFilter,
  setActiveFilter,
  stats,
  displayMode,
  setDisplayMode,
  searchQuery,
  setSearchQuery,
  density,
  setDensity,
  onPrint,
  showDownloadBtn,
  onDownloadPdf,
  isFullWidth,
  onToggleFullWidth,
  distinctSubjects,
  highlightSubject,
  setHighlightSubject,
  versions,
  selectedVersionId,
  onSelectVersionId,
  sectionYearFilter,
  onSelectYearFilter,
  sectionBranchFilter,
  onSelectBranchFilter,
  sectionSortBy,
  onSelectSortBy,
  selectedSection,
  onSelectSection,
  filteredAndSortedSections,
  onOpenInspector,
  onExportICal,
  mode = 'section',
  facultyCadreFilter,
  onSelectCadreFilter,
  facultyDeptFilter,
  onSelectDeptFilter,
  selectedFacultyId,
  onSelectFacultyId,
  processedFacultyList,
  facultySortBy,
  onSelectFacultySortBy,
}: TimetableToolbarProps) {
  const isFacultyMode = mode === 'faculty' || Boolean(onSelectFacultyId);
  const hasDropdowns = Boolean(onSelectSection || versions || onSelectFacultyId);

  return (
    <div className="px-3 sm:px-4 py-1.5 bg-slate-50/95 dark:bg-slate-900/95 border-b border-slate-300 dark:border-slate-700 flex flex-col gap-1.5 text-xs">

      
      {/* 1. TIER 1: Scope Selectors (Left) & Primary Actions (Right) */}
      {hasDropdowns && (
        <div className="flex flex-wrap lg:flex-nowrap items-center justify-between gap-2.5 pb-2 border-b border-slate-200/90 dark:border-slate-800">
          {/* Left: Scope Selectors */}
          <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
            {/* Version Selector */}
            {versions && versions.length > 0 && onSelectVersionId && (
              <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2.5 py-1 rounded-xl shadow-2xs">
                <Layers className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
                <select
                  value={selectedVersionId}
                  onChange={(e) => onSelectVersionId(Number(e.target.value))}
                  className="bg-transparent text-slate-800 dark:text-slate-100 font-bold text-xs outline-none cursor-pointer max-w-[180px] truncate"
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

            {/* FACULTY MODE: Cadre, Department, Faculty Select, Sort & Count */}
            {isFacultyMode ? (
              <>
                {/* Cadre Filter */}
                {onSelectCadreFilter && (
                  <select
                    value={facultyCadreFilter || "ALL"}
                    onChange={(e) => onSelectCadreFilter(e.target.value)}
                    className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
                    title="Filter by Academic Cadre"
                  >
                    <option value="ALL" className="bg-white dark:bg-slate-900">All Cadres</option>
                    <option value="PROF" className="bg-white dark:bg-slate-900">Professors</option>
                    <option value="ASSOC" className="bg-white dark:bg-slate-900">Associate Prof</option>
                    <option value="ASST" className="bg-white dark:bg-slate-900">Assistant Prof</option>
                    <option value="HOD_DEAN" className="bg-white dark:bg-slate-900">Deans &amp; HoD</option>
                  </select>
                )}

                {/* Department Filter */}
                {onSelectDeptFilter && (
                  <select
                    value={facultyDeptFilter || "ALL"}
                    onChange={(e) => onSelectDeptFilter(e.target.value)}
                    className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-200 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
                    title="Filter by Department"
                  >
                    <option value="ALL" className="bg-white dark:bg-slate-900">All Departments</option>
                    <option value="ACSE" className="bg-white dark:bg-slate-900">ACSE</option>
                    <option value="AIML" className="bg-white dark:bg-slate-900">AIML</option>
                    <option value="DS" className="bg-white dark:bg-slate-900">DS</option>
                    <option value="CSBS" className="bg-white dark:bg-slate-900">CSBS</option>
                  </select>
                )}

                {/* Faculty Selector */}
                {onSelectFacultyId && processedFacultyList && (
                  <div className="flex items-center gap-1.5 bg-blue-50 dark:bg-blue-950/80 border border-blue-300 dark:border-blue-700 px-2.5 py-1 rounded-xl shadow-2xs">
                    <Users className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
                    <span className="text-[10px] font-extrabold uppercase tracking-wider text-blue-700 dark:text-blue-300 hidden sm:inline">Faculty:</span>
                    <select
                      value={selectedFacultyId || ""}
                      onChange={(e) => onSelectFacultyId(Number(e.target.value))}
                      className="bg-transparent text-blue-950 dark:text-blue-100 font-black text-xs outline-none cursor-pointer max-w-[190px] truncate"
                      title="Select Target Faculty"
                    >
                      {processedFacultyList.map((f) => (
                        <option key={f.id} value={f.id} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 font-bold">
                          {f.name} ({f.employee_id || `VF-${f.id}`})
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                {/* Faculty Sort */}
                {onSelectFacultySortBy && (
                  <select
                    value={facultySortBy || "NAME_ASC"}
                    onChange={(e) => onSelectFacultySortBy(e.target.value)}
                    className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
                    title="Sort Faculty Order"
                  >
                    <option value="NAME_ASC" className="bg-white dark:bg-slate-900">Sort A-Z</option>
                    <option value="NAME_DESC" className="bg-white dark:bg-slate-900">Sort Z-A</option>
                    <option value="HOURS_DESC" className="bg-white dark:bg-slate-900">Sort Hours (High→Low)</option>
                    <option value="HOURS_ASC" className="bg-white dark:bg-slate-900">Sort Hours (Low→High)</option>
                  </select>
                )}

                {/* Faculty Count Badge */}
                {processedFacultyList && (
                  <span className="text-[10.5px] font-bold text-slate-400 bg-slate-200/70 dark:bg-slate-800 px-2 py-0.5 rounded-lg hidden xl:inline">
                    {processedFacultyList.length} Faculty
                  </span>
                )}
              </>
            ) : (
              /* SECTION MODE: Year, Branch, Section Select, Sort & Count */
              <>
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

                {/* Section Selector */}
                {onSelectSection && filteredAndSortedSections && (
                  <div className="flex items-center gap-1.5 bg-blue-50 dark:bg-blue-950/80 border border-blue-300 dark:border-blue-700 px-2.5 py-1 rounded-xl shadow-2xs">
                    <Grid className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 shrink-0" />
                    <span className="text-[10px] font-extrabold uppercase tracking-wider text-blue-700 dark:text-blue-300 hidden sm:inline">Section:</span>
                    <select
                      value={selectedSection}
                      onChange={(e) => onSelectSection(e.target.value)}
                      className="bg-transparent text-blue-950 dark:text-blue-100 font-black text-xs outline-none cursor-pointer"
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
              </>
            )}
          </div>

          {/* Right: Actions Cluster (Inspector, iCal, Print, PDF, FullWidth) */}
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
                title="Export iCalendar (.ics) Feed"
              >
                <Calendar className="w-3.5 h-3.5 text-purple-600" /> iCal (.ics)
              </button>
            )}
            <button
              onClick={onPrint}
              title="Print Timetable Matrix"
              className="p-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 cursor-pointer shadow-2xs transition-colors"
            >
              <Printer className="w-3.5 h-3.5" />
            </button>
            {showDownloadBtn && onDownloadPdf && (
              <button
                onClick={onDownloadPdf}
                title="Download Official Timetable PDF"
                className="flex items-center gap-1 px-2.5 py-1 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 hover:from-indigo-700 hover:to-purple-700 text-white font-black text-xs shadow-md shadow-indigo-500/20 cursor-pointer transition-all whitespace-nowrap"
              >
                <Download className="w-3 h-3" />
                <span>PDF</span>
              </button>
            )}
            {onToggleFullWidth && (
              <button
                onClick={onToggleFullWidth}
                title={isFullWidth ? 'Collapse Grid View' : 'Expand to Full Screen Width'}
                className="p-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 cursor-pointer shadow-2xs transition-colors"
              >
                {isFullWidth ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
              </button>
            )}
          </div>
        </div>
      )}

      {/* 2. TIER 2: Filter Category Pills (Left) & View Mode, Search, Density (Right) */}
      <div className="flex flex-wrap lg:flex-nowrap items-center justify-between gap-2.5">
        {/* Category Filter Pills */}
        <div className="flex flex-wrap items-center gap-1 sm:gap-1.5">
          <span className="font-extrabold text-slate-500 dark:text-slate-400 mr-1 flex items-center gap-1">
            <Filter className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" /> Filter:
          </span>
          {[
            { id: 'ALL', label: 'All Slots' },
            { id: 'LECTURE', label: '📘 Lectures (L)' },
            { id: 'LAB', label: '🔬 Labs (P)' },
            { id: 'TUTORIAL', label: '📗 Tutorials (T)' },
            { id: 'LIBRARY', label: '📚 Library' },
            ...(stats.clashes > 0 ? [{ id: 'CLASH', label: `⚠️ Clashes (${stats.clashes})` }] : []),
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveFilter(tab.id)}
              className={`px-2.5 py-1 rounded-xl font-bold transition-all cursor-pointer text-xs whitespace-nowrap ${
                activeFilter === tab.id
                  ? 'bg-indigo-600 text-white shadow-md shadow-indigo-600/20 ring-2 ring-indigo-500/50'
                  : 'text-slate-700 dark:text-slate-300 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Right Toolbar Controls: Display Mode & Search */}
        <div className="flex flex-wrap items-center gap-2">
          {/* Display Mode Switcher */}
          <div className="flex items-center bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl p-0.5 shadow-2xs">
            <button
              onClick={() => setDisplayMode('standard')}
              className={`px-2 py-0.5 rounded-lg text-xs font-bold transition-colors cursor-pointer flex items-center gap-1 ${
                displayMode === 'standard'
                  ? 'bg-indigo-600 text-white shadow-xs'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
              }`}
            >
              <LayoutGrid className="w-3 h-3" /> Standard
            </button>

            <button
              onClick={() => setDisplayMode('faculty')}
              className={`px-2 py-0.5 rounded-lg text-xs font-bold transition-colors cursor-pointer flex items-center gap-1 ${
                displayMode === 'faculty'
                  ? 'bg-indigo-600 text-white shadow-xs'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
              }`}
              title={isFacultyMode ? "Highlight Student Sections Taught" : "Highlight Faculty Instructors"}
            >
              {isFacultyMode ? (
                <>
                  <GraduationCap className="w-3 h-3" /> Section
                </>
              ) : (
                <>
                  <Users className="w-3 h-3" /> Faculty
                </>
              )}
            </button>

            <button
              onClick={() => setDisplayMode('venue')}
              className={`px-2 py-0.5 rounded-lg text-xs font-bold transition-colors cursor-pointer flex items-center gap-1 ${
                displayMode === 'venue'
                  ? 'bg-indigo-600 text-white shadow-xs'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
              }`}
            >
              <MapPin className="w-3 h-3" /> Room
            </button>

            <button
              onClick={() => setDisplayMode('course_hue')}
              className={`px-2 py-0.5 rounded-lg text-xs font-bold transition-colors cursor-pointer flex items-center gap-1 ${
                displayMode === 'course_hue'
                  ? 'bg-indigo-600 text-white shadow-xs'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
              }`}
            >
              <Sparkles className="w-3 h-3" /> Colors
            </button>
          </div>

          {/* Quick Search */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              placeholder="Find Subject / Room / Faculty..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="pl-8 pr-3 py-1 w-40 sm:w-48 rounded-xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 text-xs outline-none focus:ring-2 focus:ring-indigo-500 font-semibold placeholder:text-slate-400 shadow-2xs"
            />
            {searchQuery && (
              <button
                onClick={() => setSearchQuery('')}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
              >
                ✕
              </button>
            )}
          </div>

          {/* Density Picker */}
          <div className="hidden lg:flex items-center bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl p-0.5">
            {(['compact', 'normal', 'spacious'] as const).map((d) => (
              <button
                key={d}
                onClick={() => setDensity(d)}
                className={`px-2 py-0.5 rounded-lg text-[10px] font-black capitalize transition-colors ${
                  density === d
                    ? 'bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 shadow-xs'
                    : 'text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
                }`}
              >
                {d}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* 3. TIER 3: Quick Subject Highlight Pills (Horizontal Scroll Strip) */}
      {distinctSubjects.length > 0 && (
        <div className="flex items-center gap-1.5 pt-1 border-t border-slate-200/80 dark:border-slate-800 overflow-x-auto no-scrollbar py-0.5">
          <span className="text-[10px] font-black uppercase tracking-wider text-slate-400 shrink-0">
            Quick Focus:
          </span>
          {highlightSubject && (
            <button
              onClick={() => setHighlightSubject(null)}
              className="px-2 py-0.5 rounded-md bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 text-[10px] font-black cursor-pointer flex items-center gap-1 shrink-0"
            >
              ✕ Clear ({highlightSubject})
            </button>
          )}
          {distinctSubjects.map((code) => {
            const isSelected = highlightSubject === code;
            const displayCode = code.length > 12 ? `${code.slice(0, 10)}…` : code;
            return (
              <button
                key={code}
                title={code}
                onClick={() => setHighlightSubject(isSelected ? null : code)}
                className={`px-2 py-0.5 rounded-md text-[10.5px] font-mono font-bold transition-all cursor-pointer truncate shrink-0 ${
                  isSelected
                    ? 'bg-indigo-600 text-white ring-2 ring-indigo-400 shadow-sm'
                    : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:border-indigo-400'
                }`}
              >
                {displayCode}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
