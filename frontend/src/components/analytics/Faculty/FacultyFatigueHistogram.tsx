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

interface FatigueDayItem {
  day: string;
  'Observed 1-2h'?: number | null;
  'Observed 3-4h'?: number | null;
  'Light (1-2h)'?: number | null;
  'Moderate (3-4h)'?: number | null;
  'Observed exactly 5h': number | null;
  'Observed over 5h': number | null;
}

interface FacultyFatigueHistogramProps {
  data: FatigueDayItem[];
  className?: string;
}

export function FacultyFatigueHistogram({
  data = [],
  className = '',
}: FacultyFatigueHistogramProps) {
  const normalizedData = data.map((item) => ({
    ...item,
    'Observed 1-2h': item['Observed 1-2h'] ?? item['Light (1-2h)'] ?? null,
    'Observed 3-4h': item['Observed 3-4h'] ?? item['Moderate (3-4h)'] ?? null,
  }));
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="mb-4">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
            Faculty Daily Teaching Fatigue Distribution (SC-02)
          </h3>
          <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 text-[10px] font-bold border border-blue-200 dark:border-blue-800/80">
            Observed daily hours
          </span>
        </div>
        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-0.5">
            Counts faculty by observed teaching periods per day. This chart reports schedule data and does not assess fatigue or policy compliance.
        </p>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={normalizedData} margin={{ top: 10, right: 10, bottom: 10, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" className="dark:opacity-20" />
            <XAxis dataKey="day" tick={{ fontSize: 11, fill: '#64748b' }} />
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
            <Bar dataKey="Observed 1-2h" name="1–2 periods" stackId="a" fill="#10B981" radius={[0, 0, 0, 0]} />
            <Bar dataKey="Observed 3-4h" name="3–4 periods" stackId="a" fill="#3B82F6" radius={[0, 0, 0, 0]} />
            <Bar dataKey="Observed exactly 5h" name="Exactly 5 periods" stackId="a" fill="#F59E0B" radius={[0, 0, 0, 0]} />
            <Bar dataKey="Observed over 5h" name="Over 5 periods" stackId="a" fill="#EF4444" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="mt-2 text-xs text-slate-600 dark:text-slate-300">
        <summary className="cursor-pointer rounded focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">View daily counts</summary>
        <div className="overflow-x-auto"><table className="mt-2 w-full text-left"><thead><tr><th>Day</th><th>1–2</th><th>3–4</th><th>5</th><th>&gt;5</th></tr></thead><tbody>{normalizedData.map((item) => <tr key={item.day}><th scope="row">{item.day}</th><td>{item['Observed 1-2h'] ?? 'N/A'}</td><td>{item['Observed 3-4h'] ?? 'N/A'}</td><td>{item['Observed exactly 5h'] ?? 'N/A'}</td><td>{item['Observed over 5h'] ?? 'N/A'}</td></tr>)}</tbody></table></div>
      </details>
    </div>
  );
}
