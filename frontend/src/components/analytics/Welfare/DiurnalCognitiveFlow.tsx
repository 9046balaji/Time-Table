'use client';

import React from 'react';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from 'recharts';
import { Brain, Sparkles } from 'lucide-react';

interface CognitiveFlowItem {
  period: string;
  core_theory: number | null;
  active_lab: number | null;
  sl_el_freshness: number | null;
}

interface DiurnalCognitiveFlowProps {
  data: CognitiveFlowItem[];
  className?: string;
}

export function DiurnalCognitiveFlow({ data = [], className = '' }: DiurnalCognitiveFlowProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Diurnal Cognitive Demand & Pedagogical Shift
            </h3>
            <span className="px-2 py-0.5 rounded-full bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 text-[10px] font-bold border border-purple-200 dark:border-purple-800/80 flex items-center gap-1">
              <Brain className="w-3 h-3" />
              <span>Cognitive Rhythm</span>
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Illustrates morning core theory focus (P3-P5) transitioning into afternoon kinesthetic laboratory sessions (P6-P8).
          </p>
        </div>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
            <defs>
              <linearGradient id="colorTheory" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#1E40AF" stopOpacity={0.8} />
                <stop offset="95%" stopColor="#1E40AF" stopOpacity={0.05} />
              </linearGradient>
              <linearGradient id="colorLab" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#7C3AED" stopOpacity={0.8} />
                <stop offset="95%" stopColor="#7C3AED" stopOpacity={0.05} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" className="dark:opacity-20" />
            <XAxis dataKey="period" tick={{ fontSize: 11, fill: '#64748b' }} />
            <YAxis tick={{ fontSize: 11, fill: '#64748b' }} unit="%" />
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
            <Area
              type="monotone"
              dataKey="core_theory"
              name="Core Theory Peak (%)"
              stroke="#1E40AF"
              fillOpacity={1}
              fill="url(#colorTheory)"
            />
            <Area
              type="monotone"
              dataKey="active_lab"
              name="Active Labs & Practicals (%)"
              stroke="#7C3AED"
              fillOpacity={1}
              fill="url(#colorLab)"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
