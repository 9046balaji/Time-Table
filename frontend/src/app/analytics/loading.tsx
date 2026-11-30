import React from 'react';

export default function AnalyticsLoading() {
  return (
    <div className="container mx-auto px-4 py-6 max-w-7xl space-y-6 animate-pulse">
      {/* Header Skeleton */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 space-y-4">
        <div className="flex justify-between items-center pb-4 border-b border-slate-100 dark:border-slate-800">
          <div className="space-y-2">
            <div className="h-5 w-48 bg-slate-200 dark:bg-slate-800 rounded-full" />
            <div className="h-8 w-80 bg-slate-300 dark:bg-slate-700 rounded-lg" />
            <div className="h-4 w-96 max-w-full bg-slate-100 dark:bg-slate-800/60 rounded" />
          </div>
          <div className="flex gap-2">
            <div className="h-9 w-32 bg-slate-200 dark:bg-slate-800 rounded-2xl" />
            <div className="h-9 w-28 bg-slate-200 dark:bg-slate-800 rounded-2xl" />
          </div>
        </div>
        <div className="flex gap-2 pt-2">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div key={i} className="h-8 w-28 bg-slate-100 dark:bg-slate-800 rounded-2xl" />
          ))}
        </div>
      </div>

      {/* 5 Operational Cards Skeleton */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3.5">
        {[1, 2, 3, 4, 5].map((i) => (
          <div key={i} className="h-28 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4" />
        ))}
      </div>

      {/* Dual Chart Skeletons */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="h-80 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5" />
        <div className="h-80 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="h-80 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5" />
        <div className="h-80 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5" />
      </div>
    </div>
  );
}
