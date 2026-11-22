'use client';

import React from 'react';
import {
  Radar,
  RadarChart,
  PolarGrid,
  PolarAngleAxis,
  PolarRadiusAxis,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import { ShieldAlert } from 'lucide-react';

interface ConstraintScore {
  constraint: string;
  score: number;
  type: string;
}

interface ConstraintRadarChartProps {
  data: ConstraintScore[];
  className?: string;
}

export function ConstraintRadarChart({ data = [], className = '' }: ConstraintRadarChartProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-3xl p-5 shadow-xs ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Constraint scores
            </h3>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Reported scores are informational. They do not replace independent hard-rule validation.
          </p>
        </div>
      </div>

      {data.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">Constraint scores not measured.</p>
      ) : <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <RadarChart cx="50%" cy="50%" outerRadius="75%" data={data}>
            <PolarGrid stroke="#CBD5E1" strokeDasharray="3 3" opacity={0.6} />
            <PolarAngleAxis
              dataKey="constraint"
              tick={{ fill: '#64748B', fontSize: 10, fontWeight: 500 }}
            />
            <PolarRadiusAxis
              angle={30}
              domain={[0, 100]}
              tick={{ fill: '#94A3B8', fontSize: 9 }}
              stroke="#E2E8F0"
            />
            <Tooltip
              content={({ active, payload }) => {
                if (active && payload && payload.length) {
                  const d = payload[0].payload as ConstraintScore;
                  return (
                    <div className="bg-slate-900 text-white p-2.5 rounded-xl shadow-xl text-xs border border-slate-800">
                      <div className="font-bold text-slate-200 mb-1 flex items-center gap-1.5">
                        <span className={`w-2 h-2 rounded-full ${d.type === 'Hard' ? 'bg-rose-400' : 'bg-blue-400'}`} />
                        <span>{d.constraint}</span>
                      </div>
                      <div className="flex justify-between gap-4 text-slate-300">
                        <span>Classification:</span>
                        <span className="font-semibold text-white">{d.type} Constraint</span>
                      </div>
                      <div className="flex justify-between gap-4 text-emerald-400 font-bold mt-1">
                        <span>Score:</span>
                        <span>{d.score}%</span>
                      </div>
                    </div>
                  );
                }
                return null;
              }}
            />
            <Radar
              name="Adherence Score"
              dataKey="score"
              stroke="#2563EB"
              fill="#3B82F6"
              fillOpacity={0.45}
            />
          </RadarChart>
        </ResponsiveContainer>
      </div>}

      <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] text-slate-500">
        <span>{data.length ? `${data.filter((item) => item.type === 'Hard').length} hard-rule scores reported` : 'No score data'}</span>
        <span className="font-semibold text-blue-600 dark:text-blue-400">
          {data.length ? `Mean reported score: ${(data.reduce((sum, item) => sum + item.score, 0) / data.length).toFixed(1)}%` : 'Overall fit not measured'}
        </span>
      </div>
    </div>
  );
}
