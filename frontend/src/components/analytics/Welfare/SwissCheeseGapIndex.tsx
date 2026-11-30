'use client';

import React from 'react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from 'recharts';
import { Coffee } from 'lucide-react';

interface IdleGapItem {
  cohort: string;
  reference_baseline: number | null;
  observed_idle_gaps: number | null;
  comparison_status: string;
}

interface SwissCheeseGapIndexProps {
  data: IdleGapItem[];
  className?: string;
}

export function SwissCheeseGapIndex({ data = [], className = '' }: SwissCheeseGapIndexProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Student &ldquo;Swiss-Cheese&rdquo; Idle Gap Index (SC-11)
            </h3>
            <span role="status" className="text-[10px] font-semibold text-slate-500 dark:text-slate-400">
              {data.filter((item) => item.observed_idle_gaps != null).length} groups measured
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Counts open timetable periods between a section’s first and last scheduled period. Reference baselines are not configured, so no improvement claim is made.
          </p>
        </div>
      </div>

      {data.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">Idle gap comparison not measured.</p>
      ) : <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 10, right: 20, bottom: 10, left: -10 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border, #E2E8F0)" opacity={0.6} />
            <XAxis
              dataKey="cohort"
              stroke="#64748B"
              fontSize={11}
              tickLine={false}
              axisLine={false}
            />
            <YAxis
              stroke="#64748B"
              fontSize={11}
              tickLine={false}
              axisLine={false}
              domain={[0, 'auto']}
              unit=" gaps"
            />
            <Tooltip
              content={({ active, payload, label }) => {
                if (active && payload && payload.length) {
                  return (
                    <div className="bg-slate-900 text-white p-3 rounded-xl shadow-xl text-xs border border-slate-800 min-w-[200px]">
                      <div className="font-bold text-slate-200 mb-1.5 flex items-center justify-between">
                        <span>{label}</span>
                        <Coffee className="w-3.5 h-3.5 text-amber-400" />
                      </div>
                      <div className="space-y-1">
                        <div className="flex justify-between text-emerald-300">
                          <span>Observed gaps:</span>
                          <span className="font-mono font-bold">{payload[0]?.value ?? 'Not measured'}</span>
                        </div>
                      </div>
                    </div>
                  );
                }
                return null;
              }}
            />
            <Legend
              verticalAlign="top"
              align="right"
              wrapperStyle={{ paddingBottom: '10px', fontSize: '11px' }}
            />
            <Bar
              dataKey="observed_idle_gaps"
              name="Observed idle gaps"
              fill="#10B981"
              radius={[6, 6, 0, 0]}
              maxBarSize={32}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>}

      <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] text-slate-500">
        <span>Reference baseline: not configured</span>
        <span>{data.length ? 'Observed values are version scoped' : 'Student compactness not measured'}</span>
      </div>
      {data.length > 0 && <details className="mt-2 text-xs text-slate-600 dark:text-slate-300">
        <summary className="cursor-pointer rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">View observed gap values</summary>
        <ul className="mt-2 space-y-1">{data.map((item) => <li key={item.cohort} className="flex justify-between gap-3"><span>{item.cohort}</span><span>{item.observed_idle_gaps ?? 'Not measured'} · baseline {item.reference_baseline ?? 'not configured'}</span></li>)}</ul>
      </details>}
    </div>
  );
}
