'use client';

import React from 'react';
import type { ConstraintEvidence } from '@/lib/analyticsTypes';

type ConstraintScore = ConstraintEvidence;

interface ConstraintRadarChartProps {
  data: ConstraintScore[];
  className?: string;
}

export function ConstraintRadarChart({ data = [], className = '' }: ConstraintRadarChartProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Recorded constraint evidence
            </h3>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            A clash count is not a completed audit. Unknown values remain unmeasured until a complete rule evaluation is recorded.
          </p>
        </div>
      </div>

      {data.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">Constraint scores not measured.</p>
      ) : <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead><tr className="border-b border-slate-200 dark:border-slate-700 text-slate-500"><th className="py-2 pr-3">Rule</th><th className="py-2 pr-3">Type</th><th className="py-2 pr-3">Recorded findings</th><th className="py-2">Evidence</th></tr></thead>
          <tbody>{data.map((item) => <tr key={item.constraint} className="border-b border-slate-100 dark:border-slate-800"><th scope="row" className="py-2 pr-3 font-semibold">{item.constraint} · {item.name}</th><td className="py-2 pr-3">{item.type}</td><td className="py-2 pr-3">{item.violations ?? 'Not measured'}</td><td className="py-2">{item.status.replaceAll('_', ' ').toLowerCase()}</td></tr>)}</tbody>
        </table>
      </div>}

      <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] text-slate-500">
        <span>{data.length ? `${data.filter((item) => item.type === 'Hard').length} hard rules listed` : 'No score data'}</span>
        <span className="font-semibold text-slate-600 dark:text-slate-300">Score: not measured</span>
      </div>
    </div>
  );
}
