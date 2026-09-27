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
}: TimetableToolbarProps) {
  return (
    <div className="px-4 sm:px-6 py-3.5 bg-slate-50/90 dark:bg-slate-900/95 border-b border-slate-300 dark:border-slate-700 flex flex-col gap-3 text-xs">
      {/* Upper Row: Filter Pills & Search */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        {/* Category Filter Pills */}
        <div className="flex flex-wrap items-center gap-1.5">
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
              className={`px-3 py-1 rounded-xl font-bold transition-all cursor-pointer ${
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
        <div className="flex flex-wrap items-center gap-2.5">
          {/* Display Mode Switcher */}
          <div className="flex items-center bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl p-0.5 shadow-xs">
            <button
              onClick={() => setDisplayMode('standard')}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-colors cursor-pointer flex items-center gap-1 ${
                displayMode === 'standard'
                  ? 'bg-indigo-600 text-white shadow-xs'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
              }`}
            >
              <LayoutGrid className="w-3 h-3" /> Standard
            </button>

            <button
              onClick={() => setDisplayMode('faculty')}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-colors cursor-pointer flex items-center gap-1 ${
                displayMode === 'faculty'
                  ? 'bg-indigo-600 text-white shadow-xs'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
              }`}
            >
              <Users className="w-3 h-3" /> Faculty
            </button>

            <button
              onClick={() => setDisplayMode('venue')}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-colors cursor-pointer flex items-center gap-1 ${
                displayMode === 'venue'
                  ? 'bg-indigo-600 text-white shadow-xs'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
              }`}
            >
              <MapPin className="w-3 h-3" /> Room
            </button>

            <button
              onClick={() => setDisplayMode('course_hue')}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-colors cursor-pointer flex items-center gap-1 ${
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
              className="pl-8 pr-3 py-1 w-44 sm:w-56 rounded-xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 text-xs outline-none focus:ring-2 focus:ring-indigo-500 font-semibold placeholder:text-slate-400 shadow-xs"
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
          <div className="hidden md:flex items-center bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-xl p-0.5">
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

          {/* Export & Print */}
          <button
            onClick={onPrint}
            title="Print Timetable Matrix"
            className="p-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 cursor-pointer shadow-xs transition-colors"
          >
            <Printer className="w-4 h-4" />
          </button>

          {showDownloadBtn && onDownloadPdf && (
            <button
              onClick={onDownloadPdf}
              title="Download Official Timetable PDF"
              className="flex items-center gap-1.5 px-3.5 py-1 rounded-xl bg-gradient-to-r from-indigo-600 to-purple-600 hover:from-indigo-700 hover:to-purple-700 text-white font-black text-xs shadow-md shadow-indigo-500/20 cursor-pointer transition-all"
            >
              <Download className="w-3.5 h-3.5" />
              <span>PDF</span>
            </button>
          )}

          {onToggleFullWidth && (
            <button
              onClick={onToggleFullWidth}
              title={isFullWidth ? 'Collapse Grid View' : 'Expand to Full Screen Width'}
              className="p-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 cursor-pointer shadow-xs transition-colors"
            >
              {isFullWidth ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
            </button>
          )}
        </div>
      </div>

      {/* Lower Row: Quick Subject Highlight Pills for High-Speed Inspection */}
      {distinctSubjects.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-200/80 dark:border-slate-800">
          <span className="text-[10.5px] font-black uppercase tracking-wider text-slate-400">
            Quick Focus:
          </span>
          {highlightSubject && (
            <button
              onClick={() => setHighlightSubject(null)}
              className="px-2 py-0.5 rounded-md bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 text-[10px] font-black cursor-pointer flex items-center gap-1"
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
                className={`px-2 py-0.5 rounded-md text-[10.5px] font-mono font-bold transition-all cursor-pointer truncate max-w-[130px] ${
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
