'use client';

import React from 'react';
import {
  RadarChart,
  PolarGrid,
  PolarAngleAxis,
  PolarRadiusAxis,
  Radar,
  ResponsiveContainer,
  Tooltip,
  Legend,
} from 'recharts';

interface RadarItem {
  subject: string;
  score: number;
  benchmark: number;
}

interface FacultyRadarScoreProps {
  data: RadarItem[];
  className?: string;
}

export function FacultyRadarScore({ data = [], className = '' }: FacultyRadarScoreProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="mb-2">
        <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
          Faculty Multi-Attribute Well-Being & Equity Radar
        </h3>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
          Published multi-attribute scores will appear when approved targets and measured inputs are available.
        </p>
      </div>

      {data.length === 0 ? <p role="status" className="py-8 text-center text-xs text-slate-500">Faculty score targets and results not measured.</p> : <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <RadarChart cx="50%" cy="50%" outerRadius="75%" data={data}>
            <PolarGrid stroke="#cbd5e1" className="dark:opacity-20" />
            <PolarAngleAxis dataKey="subject" tick={{ fontSize: 10, fill: '#64748b' }} />
            <PolarRadiusAxis angle={30} domain={[0, 100]} tick={{ fontSize: 9, fill: '#94a3b8' }} />
            <Tooltip
              contentStyle={{
                backgroundColor: '#0f172a',
                borderRadius: '12px',
                border: '1px solid #334155',
                color: '#fff',
                fontSize: '11px',
              }}
            />
            <Radar name="Active Timetable Score" dataKey="score" stroke="#3B82F6" fill="#3B82F6" fillOpacity={0.45} />
            <Radar name="AICTE Benchmark" dataKey="benchmark" stroke="#94A3B8" fill="#94A3B8" fillOpacity={0.15} />
            <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '8px' }} />
          </RadarChart>
        </ResponsiveContainer>
      </div>}
    </div>
  );
}
