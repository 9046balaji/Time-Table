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

interface CadreItem {
  cadre: string;
  assigned_hours: number | null;
  relief_hours: number;
  aicte_cap: number | null;
  total_effective: number | null;
}

interface FacultyAicteCapChartProps {
  data: CadreItem[];
  className?: string;
}

export function FacultyAicteCapChart({ data = [], className = '' }: FacultyAicteCapChartProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Cadre Workload vs. Policy Weekly Caps
            </h3>
          </div>
          <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-0.5">
            Shows reported cadre workload figures. This chart does not certify statutory compliance.
          </p>
        </div>

        <div role="status" className="text-xs font-semibold text-slate-600 dark:text-slate-400">
          {data.length ? `${data.length} cadre workload summaries reported` : 'Workload data not measured'}
        </div>
      </div>

      {data.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-600 dark:text-slate-400">Policy cap comparison not measured.</p>
      ) : <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" className="dark:opacity-20" />
            <XAxis dataKey="cadre" tick={{ fontSize: 11, fill: '#64748b' }} />
            <YAxis tick={{ fontSize: 11, fill: '#64748b' }} domain={[0, 26]} />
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
            <Bar dataKey="assigned_hours" name="Teaching Hours" fill="#3B82F6" radius={[4, 4, 0, 0]} />
            <Bar dataKey="relief_hours" name="Admin Relief (R_admin)" fill="#10B981" radius={[4, 4, 0, 0]} />
            <Bar dataKey="aicte_cap" name="Policy Cap Ceiling" fill="#94A3B8" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>}
    </div>
  );
}
