import React from 'react';

export default function ScheduleLoading() {
  return (
    <div className="space-y-5 animate-pulse p-1 sm:p-2">
      {/* Schedule Top Controls Skeleton */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-blue-100 dark:bg-blue-900/40" />
          <div className="space-y-1.5">
            <div className="h-4 w-44 bg-slate-200 dark:bg-slate-800 rounded" />
            <div className="h-3 w-64 bg-slate-100 dark:bg-slate-800/60 rounded" />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="h-9 w-48 bg-slate-100 dark:bg-slate-800 rounded-xl" />
          <div className="h-9 w-32 bg-slate-100 dark:bg-slate-800 rounded-xl" />
          <div className="h-9 w-28 bg-blue-200 dark:bg-blue-900/50 rounded-xl" />
        </div>
      </div>

      {/* Grid Wireframe (6 Days x 8 Periods) */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs overflow-x-auto">
        <div className="min-w-[850px] space-y-2">
          {/* Header row: Day + 8 periods */}
          <div className="grid grid-cols-9 gap-2 pb-3 border-b border-slate-100 dark:border-slate-800">
            <div className="h-8 bg-slate-200 dark:bg-slate-800 rounded-lg" />
            {[1, 2, 3, 4, 5, 6, 7, 8].map((p) => (
              <div key={p} className="h-8 bg-slate-100 dark:bg-slate-800/60 rounded-lg" />
            ))}
          </div>

          {/* 6 Day Rows */}
          {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map((day) => (
            <div key={day} className="grid grid-cols-9 gap-2 py-1">
              <div className="h-20 bg-slate-200/80 dark:bg-slate-800/80 rounded-xl flex items-center justify-center font-bold text-xs text-transparent">
                {day}
              </div>
              {[1, 2, 3, 4, 5, 6, 7, 8].map((p) => (
                <div
                  key={p}
                  className="h-20 bg-slate-50 dark:bg-slate-800/40 border border-slate-100 dark:border-slate-800/80 rounded-xl p-2 space-y-1.5"
                >
                  <div className="h-3 w-14 bg-slate-200 dark:bg-slate-700 rounded" />
                  <div className="h-2.5 w-18 bg-slate-100 dark:bg-slate-800 rounded" />
                  <div className="h-2 w-10 bg-slate-100 dark:bg-slate-800/60 rounded" />
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
