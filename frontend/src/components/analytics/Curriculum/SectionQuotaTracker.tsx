'use client';

import React from 'react';
import { CheckCircle2, AlertCircle } from 'lucide-react';

interface QuotaItem {
  section: string;
  year_level: number;
  actual_hours: number;
  target_quota: number;
  compliance: string;
}

interface SectionQuotaTrackerProps {
  data: QuotaItem[];
  className?: string;
}

export function SectionQuotaTracker({ data = [], className = '' }: SectionQuotaTrackerProps) {
  const measured = data.filter((item) => Number.isFinite(item.actual_hours) && Number.isFinite(item.target_quota) && item.target_quota > 0);
  const matching = measured.filter((item) => item.actual_hours === item.target_quota).length;
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-3xl p-5 shadow-xs ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Reported section hours vs. target
            </h3>
            <span className="px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 text-[10px] font-bold border border-emerald-200 dark:border-emerald-800/80">
              {measured.length ? `${matching} / ${measured.length} match reported target` : 'Not measured'}
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Descriptive comparison only; it does not establish full HC-12 or institutional quota compliance.
          </p>
        </div>

        <div role="status" className="text-xs font-semibold text-slate-500 dark:text-slate-400">
          {measured.length ? `${measured.length} sections have complete numeric records` : 'Quota data not measured'}
        </div>
      </div>

      {measured.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">Section quota comparison not measured.</p>
      ) : <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
        {measured.slice(0, 12).map((item, idx) => {
          const isMatched = item.actual_hours === item.target_quota;
          const percentage = Math.min(100, Math.round((item.actual_hours / item.target_quota) * 100));

          return (
            <div
              key={idx}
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
                  className={`h-full rounded-full transition-all ${
                    isMatched ? 'bg-emerald-500' : 'bg-blue-600'
                  }`}
                  style={{ width: `${percentage}%` }}
                />
              </div>

              <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                <span>
                  <strong>{item.actual_hours}h</strong> / {item.target_quota}h
                </span>
                <span className={`font-bold ${isMatched ? 'text-emerald-600 dark:text-emerald-400' : 'text-blue-600'}`}>
                  {item.compliance}
                </span>
              </div>
            </div>
          );
        })}
      </div>}
    </div>
  );
}
