'use client';

import React, { useState, useMemo, useEffect, useRef } from 'react';
import { GraduationCap, ChevronUp, ChevronDown, ArrowUpDown, ArrowUp, ArrowDown } from 'lucide-react';
import { getSavedState, saveState } from '@/lib/persistence';

export interface SubjectEntry {
  code: string;
  fullName: string;
  type: 'L' | 'P' | 'T' | 'T&P';
  faculty: string;
}

interface TimetableRosterProps {
  sectionName: string;
  allocationRows: SubjectEntry[];
  showRoster: boolean;
  setShowRoster: (show: boolean) => void;
}

type SortColumn = 'index' | 'code' | 'title' | 'type' | 'faculty';
type SortDirection = 'asc' | 'desc';

export const TimetableRoster = React.memo(function TimetableRoster({
  sectionName,
  allocationRows,
  showRoster,
  setShowRoster,
}: TimetableRosterProps) {
  const [sortColumn, setSortColumn] = useState<SortColumn>('index');
  const [sortDirection, setSortDirection] = useState<SortDirection>('asc');
  const hydratedRef = useRef(false);

  useEffect(() => {
    const savedCol = getSavedState('vfstr_roster_sort_column', undefined, 'index');
    if (['index', 'code', 'title', 'type', 'faculty'].includes(savedCol)) {
      setSortColumn(savedCol as SortColumn);
    }
    const savedDir = getSavedState<string>('vfstr_roster_sort_dir', undefined, 'asc');
    if (savedDir === 'asc' || savedDir === 'desc') {
      setSortDirection(savedDir);
    }
    hydratedRef.current = true;
  }, []);

  useEffect(() => {
    if (!hydratedRef.current) return;
    saveState('vfstr_roster_sort_column', sortColumn);
    saveState('vfstr_roster_sort_dir', sortDirection);
  }, [sortColumn, sortDirection]);

  const handleSort = (col: SortColumn) => {
    if (sortColumn === col) {
      setSortDirection((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortColumn(col);
      setSortDirection('asc');
    }
  };

  const sortedRows = useMemo(() => {
    const rows = [...allocationRows];
    const typeOrder: Record<string, number> = { L: 0, T: 1, P: 2, 'T&P': 3 };

    return rows.sort((a, b) => {
      let cmp = 0;
      if (sortColumn === 'code') {
        cmp = a.code.localeCompare(b.code, undefined, { numeric: true });
      } else if (sortColumn === 'title') {
        cmp = a.fullName.localeCompare(b.fullName, undefined, { numeric: true });
      } else if (sortColumn === 'type') {
        cmp = (typeOrder[a.type] ?? 99) - (typeOrder[b.type] ?? 99);
      } else if (sortColumn === 'faculty') {
        cmp = a.faculty.localeCompare(b.faculty);
      }
      return sortDirection === 'desc' ? -cmp : cmp;
    });
  }, [allocationRows, sortColumn, sortDirection]);

  const renderSortIndicator = (col: SortColumn) => {
    if (sortColumn !== col) {
      return <ArrowUpDown className="w-3 h-3 text-slate-400 opacity-60 inline ml-1 shrink-0" />;
    }
    return sortDirection === 'asc' ? (
      <ArrowUp className="w-3 h-3 text-blue-600 dark:text-blue-400 inline ml-1 shrink-0" />
    ) : (
      <ArrowDown className="w-3 h-3 text-blue-600 dark:text-blue-400 inline ml-1 shrink-0" />
    );
  };

  return (
    <div className="border-t border-border bg-slate-50/90 dark:bg-slate-900/60">
      <div
        onClick={() => setShowRoster(!showRoster)}
        className="px-4 sm:px-6 py-3 flex items-center justify-between cursor-pointer hover:bg-slate-100/80 dark:hover:bg-slate-800/60 transition-colors"
      >
        <div className="flex items-center gap-2.5">
          <div className="p-1.5 rounded-lg bg-blue-100 dark:bg-blue-950 text-blue-700 dark:text-blue-300">
            <GraduationCap className="w-4 h-4" />
          </div>
          <div>
            <h4 className="text-xs font-black uppercase tracking-wider text-slate-900 dark:text-white">
              Faculty &amp; Course Allocation Matrix — {sectionName}
            </h4>
            <span className="text-[10px] text-slate-500 dark:text-slate-400">
              Institutional Instructor Assignments ({allocationRows.length} Courses Registered) • Click column headers to sort
            </span>
          </div>
        </div>
        <button
          aria-label={showRoster ? 'Collapse roster' : 'Expand roster'}
          className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 rounded-lg cursor-pointer"
        >
          {showRoster ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>
      </div>

      {showRoster && (
        <div className="px-4 sm:px-6 pb-4 overflow-x-auto">
          {allocationRows.length === 0 ? (
            <p className="py-3 text-xs italic text-slate-500 dark:text-slate-400">
              All section slots assigned to department instructors.
            </p>
          ) : (
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="border-b border-border text-slate-500 dark:text-slate-400 text-[10.5px] select-none">
                  <th
                    onClick={() => handleSort('index')}
                    className="text-left py-2.5 pr-4 font-black w-12 cursor-pointer hover:text-blue-600 transition-colors"
                    title="Sort by Number"
                  >
                    <span>#</span>
                    {renderSortIndicator('index')}
                  </th>
                  <th
                    onClick={() => handleSort('code')}
                    className="text-left py-2.5 pr-4 font-black w-28 cursor-pointer hover:text-blue-600 transition-colors"
                    title="Sort by Course Code"
                  >
                    <span>Course Code</span>
                    {renderSortIndicator('code')}
                  </th>
                  <th
                    onClick={() => handleSort('title')}
                    className="text-left py-2.5 pr-4 font-black cursor-pointer hover:text-blue-600 transition-colors"
                    title="Sort by Course Title"
                  >
                    <span>Course Title</span>
                    {renderSortIndicator('title')}
                  </th>
                  <th
                    onClick={() => handleSort('type')}
                    className="text-center py-2.5 pr-4 font-black w-28 cursor-pointer hover:text-blue-600 transition-colors"
                    title="Sort by Category (L, T, P)"
                  >
                    <span>Category</span>
                    {renderSortIndicator('type')}
                  </th>
                  <th
                    onClick={() => handleSort('faculty')}
                    className="text-left py-2.5 font-black cursor-pointer hover:text-blue-600 transition-colors"
                    title="Sort by Faculty In-Charge"
                  >
                    <span>Faculty In-Charge</span>
                    {renderSortIndicator('faculty')}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {sortedRows.map((row, i) => {
                  const badgeClass: Record<string, string> = {
                    L: 'bg-blue-100 text-blue-800 dark:bg-blue-950/80 dark:text-blue-300 border-blue-200 dark:border-blue-800',
                    T: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/80 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800',
                    P: 'bg-violet-100 text-violet-800 dark:bg-violet-950/80 dark:text-violet-300 border-violet-200 dark:border-violet-800',
                    'T&P':
                      'bg-indigo-100 text-indigo-800 dark:bg-indigo-950/80 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800',
                  };
                  return (
                    <tr key={i} className="hover:bg-white dark:hover:bg-slate-800/50 transition-colors">
                      <td className="py-2.5 pr-4 text-slate-500 font-mono text-[10px]">{i + 1}.</td>
                      <td className="py-2.5 pr-4 font-black text-slate-900 dark:text-slate-100 font-mono text-xs">
                        {row.code}
                      </td>
                      <td className="py-2.5 pr-4 text-slate-800 dark:text-slate-200 font-semibold">{row.fullName}</td>
                      <td className="py-2.5 pr-4 text-center">
                        <span
                          className={`px-2.5 py-0.5 rounded-full text-[10px] font-black border ${
                            badgeClass[row.type] ?? 'bg-slate-100 text-slate-800'
                          }`}
                        >
                          {row.type}
                        </span>
                      </td>
                      <td className="py-2.5 text-slate-800 dark:text-slate-200 font-semibold flex items-center gap-2">
                        <span className="w-6 h-6 rounded-full bg-gradient-to-br from-blue-500 to-indigo-600 text-white flex items-center justify-center text-[10px] font-black shrink-0 shadow-2xs">
                          {row.faculty ? row.faculty.charAt(0).toUpperCase() : 'D'}
                        </span>
                        <span>
                          {row.faculty || (
                            <span className="italic text-slate-600 dark:text-slate-400 font-normal">Department Instructor</span>
                          )}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
});
