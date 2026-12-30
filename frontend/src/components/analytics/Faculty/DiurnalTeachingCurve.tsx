'use client';

import React from 'react';
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
  ReferenceArea,
} from 'recharts';
import { Lock } from 'lucide-react';

interface DiurnalCurveItem {
  period: string;
  'Senior Leadership': number | null;
  'Faculty / Instructors': number | null;
}

interface DiurnalTeachingCurveProps {
  data: DiurnalCurveItem[];
  className?: string;
}

export function DiurnalTeachingCurve({
  data = [],
  className = '',
}: DiurnalTeachingCurveProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Diurnal Cadence & HC-11 Leadership Morning Exclusion
            </h3>
            <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 text-[10px] font-bold border border-blue-200 dark:border-blue-800/80 flex items-center gap-1">
              <Lock className="w-3 h-3" />
              <span>HC-11 Gate</span>
            </span>
          </div>
          <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-0.5">
            Shows reported teaching counts by period. This chart is descriptive and is not an independent HC-11 validation result.
          </p>
        </div>

        <div role="status" className="text-xs font-semibold text-slate-600 dark:text-slate-400">
          {data.length ? `${data.length} period records reported` : 'Period data not measured'}
        </div>
      </div>

      {data.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-600 dark:text-slate-400">Diurnal teaching data not measured.</p>
      ) : <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" className="dark:opacity-20" />
            <XAxis dataKey="period" tick={{ fontSize: 11, fill: '#64748b' }} />
            <YAxis tick={{ fontSize: 11, fill: '#64748b' }} />
            <Tooltip
              contentStyle={{
                backgroundColor: '#0f172a',
                borderRadius: '12px',
                border: '1px solid #334155',
                color: '#fff',
                fontSize: '11px',
              }}
            />
            <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '8px' }} />
            <ReferenceArea x1="P1" x2="P2" fill="#3B82F6" fillOpacity={0.06} label={{ value: 'HC-11 Protected Window', fill: '#3B82F6', fontSize: 10, position: 'insideTop' }} />
            <Line type="monotone" dataKey="Senior Leadership" stroke="#7C3AED" strokeWidth={3} dot={{ r: 4 }} activeDot={{ r: 6 }} />
            <Line type="monotone" dataKey="Faculty / Instructors" stroke="#3B82F6" strokeWidth={2} dot={{ r: 3 }} />
          </LineChart>
        </ResponsiveContainer>
      </div>}
    </div>
  );
}
