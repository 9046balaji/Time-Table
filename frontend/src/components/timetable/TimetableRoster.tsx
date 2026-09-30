'use client';

import React from 'react';
import { GraduationCap, ChevronUp, ChevronDown } from 'lucide-react';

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

export const TimetableRoster = React.memo(function TimetableRoster({
  sectionName,
  allocationRows,
  showRoster,
  setShowRoster,
}: TimetableRosterProps) {
  return (
    <div className="border-t border-slate-300 dark:border-slate-800 bg-slate-50/90 dark:bg-slate-900/60">
      <div
        onClick={() => setShowRoster(!showRoster)}
        className="px-4 sm:px-6 py-3.5 flex items-center justify-between cursor-pointer hover:bg-slate-100/80 dark:hover:bg-slate-800/60 transition-colors"
      >
        <div className="flex items-center gap-2.5">
          <div className="p-1.5 rounded-lg bg-indigo-100 dark:bg-indigo-950 text-indigo-700 dark:text-indigo-300">
            <GraduationCap className="w-4 h-4" />
          </div>
          <div>
            <h4 className="text-xs font-black uppercase tracking-wider text-slate-900 dark:text-white">
              Faculty &amp; Course Allocation Matrix — {sectionName}
            </h4>
            <span className="text-[10px] text-slate-500 dark:text-slate-400">
              Institutional Instructor Assignments ({allocationRows.length} Courses Registered)
            </span>
          </div>
        </div>
        <button
          aria-label={showRoster ? 'Collapse roster' : 'Expand roster'}
          className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 rounded-lg"
        >
          {showRoster ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>
      </div>

      {showRoster && (
        <div className="px-4 sm:px-6 pb-5 overflow-x-auto">
          {allocationRows.length === 0 ? (
            <p className="py-3 text-xs italic text-slate-400 dark:text-slate-500">
              All section slots assigned to department instructors.
            </p>
          ) : (
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-700 text-slate-500 dark:text-slate-400 text-[10.5px]">
                  <th className="text-left py-2.5 pr-4 font-black w-10">#</th>
                  <th className="text-left py-2.5 pr-4 font-black w-24">Course Code</th>
                  <th className="text-left py-2.5 pr-4 font-black">Course Title</th>
                  <th className="text-center py-2.5 pr-4 font-black w-24">Category</th>
                  <th className="text-left py-2.5 font-black">Faculty In-Charge</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60">
                {allocationRows.map((row, i) => {
                  const badgeClass: Record<string, string> = {
                    L: 'bg-blue-100 text-blue-800 dark:bg-blue-950/80 dark:text-blue-300 border-blue-200 dark:border-blue-800',
                    T: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/80 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800',
                    P: 'bg-violet-100 text-violet-800 dark:bg-violet-950/80 dark:text-violet-300 border-violet-200 dark:border-violet-800',
                    'T&P':
                      'bg-indigo-100 text-indigo-800 dark:bg-indigo-950/80 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800',
                  };
                  return (
                    <tr key={i} className="hover:bg-white dark:hover:bg-slate-800/50 transition-colors">
                      <td className="py-2.5 pr-4 text-slate-400 font-mono text-[10px]">{i + 1}.</td>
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
                        <span className="w-6 h-6 rounded-full bg-gradient-to-br from-indigo-500 to-purple-600 text-white flex items-center justify-center text-[10px] font-black shrink-0 shadow-xs">
                          {row.faculty ? row.faculty.charAt(0).toUpperCase() : 'D'}
                        </span>
                        <span>
                          {row.faculty || (
                            <span className="italic text-slate-400 font-normal">Department Instructor</span>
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
