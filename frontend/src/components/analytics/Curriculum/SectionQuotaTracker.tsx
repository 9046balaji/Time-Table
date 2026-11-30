'use client';

import React from 'react';
import { CheckCircle2, AlertCircle } from 'lucide-react';

interface QuotaItem {
  section: string;
  year_level: number;
  actual_hours: number | null;
  target_quota: number | null;
  compliance: string | null;
}

interface SectionQuotaTrackerProps {
  data: QuotaItem[];
  className?: string;
}

export function SectionQuotaTracker({ data = [], className = '' }: SectionQuotaTrackerProps) {
  const measured = data.filter((item) => Number.isFinite(item.actual_hours));
  const comparable = measured.filter((item) => Number.isFinite(item.target_quota) && (item.target_quota ?? 0) > 0);
  const matching = comparable.filter((item) => item.actual_hours === item.target_quota).length;
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Reported section hours vs. target
            </h3>
            <span className="px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 text-[10px] font-bold border border-emerald-200 dark:border-emerald-800/80">
              {comparable.length ? `${matching} / ${comparable.length} match configured target` : 'Targets not configured'}
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Actual scheduled hours are shown even when no approved target is configured. A target comparison does not establish full HC-12 compliance.
          </p>
        </div>

        <div role="status" className="text-xs font-semibold text-slate-500 dark:text-slate-400">
          {measured.length ? `${measured.length} sections with observed hours` : 'Quota data not measured'}
        </div>
      </div>

      {data.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">Section quota comparison not measured.</p>
      ) : <div className="grid max-h-[340px] grid-cols-1 gap-3 overflow-y-auto pr-1 md:grid-cols-2 lg:grid-cols-3">
        {data.map((item) => {
          const isMeasured = Number.isFinite(item.actual_hours);
          const hasTarget = Number.isFinite(item.target_quota) && (item.target_quota ?? 0) > 0;
          const isMatched = hasTarget && item.actual_hours === item.target_quota;
          const percentage = isMeasured && hasTarget ? Math.min(100, Math.round(((item.actual_hours ?? 0) / (item.target_quota ?? 1)) * 100)) : 0;

          return (
            <div
              key={item.section}
              className="p-3.5 rounded-2xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-700 space-y-2"
            >
              <div className="flex items-center justify-between text-xs">
                <span className="font-extrabold text-slate-900 dark:text-slate-100 truncate">
                  {item.section}
                </span>
                <span className="text-[10px] font-bold text-slate-500 dark:text-slate-400 bg-white dark:bg-slate-900 px-2 py-0.5 rounded-md border border-slate-200 dark:border-slate-800">
                  Year {item.year_level}
                </span>
              </div>

              <div className="w-full bg-slate-200 dark:bg-slate-700 h-2 rounded-full overflow-hidden">
                <div
                  className={`h-full rounded-full transition-[width,height,background-color,border-color] ${
                    isMatched ? 'bg-emerald-500' : 'bg-blue-600'
                  }`}
                  style={{ width: `${percentage}%` }}
                />
              </div>

              <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                <span>
                  <strong>{isMeasured ? `${item.actual_hours}h` : 'Not measured'}</strong> / {hasTarget ? `${item.target_quota}h target` : 'target not configured'}
                </span>
                <span className={`font-bold ${isMatched ? 'text-emerald-600 dark:text-emerald-400' : 'text-blue-600'}`}>
                  {hasTarget ? item.compliance : 'Comparison unavailable'}
                </span>
              </div>
            </div>
          );
        })}
      </div>}
    </div>
  );
}
