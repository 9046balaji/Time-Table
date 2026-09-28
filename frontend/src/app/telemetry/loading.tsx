import React from 'react';

export default function TelemetryLoading() {
  return (
    <div className="space-y-6 animate-pulse p-1 sm:p-2">
      {/* Top Banner Skeleton */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 dark:border-slate-800 pb-5">
        <div className="space-y-2">
          <div className="h-7 w-72 bg-slate-200 dark:bg-slate-800 rounded-lg" />
          <div className="h-4 w-96 max-w-full bg-slate-100 dark:bg-slate-800/60 rounded-md" />
        </div>
        <div className="h-9 w-44 bg-slate-200 dark:bg-slate-800 rounded-xl" />
      </div>

      {/* 4 System Metric Gauges Skeleton */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {[1, 2, 3, 4].map((i) => (
          <div
            key={i}
            className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 space-y-3"
          >
            <div className="flex justify-between items-center">
              <div className="h-4 w-28 bg-slate-200 dark:bg-slate-800 rounded" />
              <div className="w-7 h-7 rounded-lg bg-slate-100 dark:bg-slate-800" />
            </div>
            <div className="h-8 w-24 bg-slate-300 dark:bg-slate-700 rounded-lg" />
            <div className="h-2 w-full bg-slate-100 dark:bg-slate-800 rounded-full" />
          </div>
        ))}
      </div>

      {/* Main Stream Chart Skeleton */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 space-y-4">
        <div className="h-5 w-52 bg-slate-200 dark:bg-slate-800 rounded" />
        <div className="h-64 bg-slate-50 dark:bg-slate-950/60 rounded-xl border border-dashed border-slate-200 dark:border-slate-800" />
      </div>

      {/* Room IoT Grid Skeleton */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 space-y-4">
        <div className="h-5 w-60 bg-slate-200 dark:bg-slate-800 rounded" />
        <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8 gap-2.5">
          {Array.from({ length: 24 }).map((_, i) => (
            <div
              key={i}
              className="h-20 bg-slate-100 dark:bg-slate-800/60 rounded-xl p-2.5 space-y-2"
            >
              <div className="h-3 w-12 bg-slate-200 dark:bg-slate-700 rounded" />
              <div className="h-4 w-8 bg-slate-300 dark:bg-slate-600 rounded" />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
