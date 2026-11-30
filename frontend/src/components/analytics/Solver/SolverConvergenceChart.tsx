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
} from 'recharts';
import { Cpu } from 'lucide-react';

interface ConvergencePoint {
  time_sec: number;
  integer_objective: number;
  best_lp_bound: number;
}

interface SolverConvergenceChartProps {
  data: ConvergencePoint[];
  className?: string;
}

export function SolverConvergenceChart({ data = [], className = '' }: SolverConvergenceChartProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Reported solver objective and bound
            </h3>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Displays objective and bound samples returned by the analytics service. This view does not certify optimality or a solver implementation path.
          </p>
        </div>
      </div>

      {data.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">Solver convergence data not measured.</p>
      ) : <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 10, right: 20, bottom: 10, left: -10 }}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border, #E2E8F0)" opacity={0.6} />
            <XAxis
              dataKey="time_sec"
              stroke="#64748B"
              fontSize={11}
              tickLine={false}
              axisLine={false}
              unit="s"
            />
            <YAxis
              stroke="#64748B"
              fontSize={11}
              tickLine={false}
              axisLine={false}
              domain={['auto', 'auto']}
            />
            <Tooltip
              content={({ active, payload, label }) => {
                if (active && payload && payload.length) {
                  const intObj = Number(payload[0]?.value);
                  const lpBound = Number(payload[1]?.value);
                  const hasMetrics = Number.isFinite(intObj) && Number.isFinite(lpBound) && intObj > 0;
                  const gap = hasMetrics ? (((intObj - lpBound) / intObj) * 100).toFixed(2) : undefined;
                  return (
                    <div className="bg-slate-900 text-white p-3 rounded-xl shadow-xl text-xs border border-slate-800 min-w-[210px]">
                      <div className="font-bold text-slate-200 mb-1.5 flex items-center justify-between">
                        <span>Elapsed: {label}s</span>
                        <Cpu className="w-3.5 h-3.5 text-indigo-400" />
                      </div>
                      <div className="space-y-1">
                        <div className="flex justify-between text-indigo-300">
                          <span>Integer Objective:</span>
                            <span className="font-mono font-bold">{hasMetrics ? intObj : 'Not measured'}</span>
                        </div>
                        <div className="flex justify-between text-cyan-300">
                          <span>Best LP Bound:</span>
                            <span className="font-mono font-bold">{hasMetrics ? lpBound : 'Not measured'}</span>
                        </div>
                        <div className="pt-1 border-t border-slate-800 flex justify-between font-bold text-white">
                          <span>Optimality Gap:</span>
                          <span className="font-mono text-emerald-400">{gap ? `${gap}%` : 'Not measured'}</span>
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
            <Line
              type="monotone"
              dataKey="integer_objective"
              name="Integer Primal Sol"
              stroke="#6366F1"
              strokeWidth={2.5}
              dot={{ r: 4, fill: '#6366F1' }}
              activeDot={{ r: 6 }}
            />
            <Line
              type="monotone"
              dataKey="best_lp_bound"
              name="Dual Relaxed Bound"
              stroke="#06B6D4"
              strokeWidth={2}
              strokeDasharray="4 4"
              dot={{ r: 3, fill: '#06B6D4' }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>}

      <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] text-slate-500">
        <span>{data.length} solver samples reported</span>
        <span className="font-semibold text-slate-600 dark:text-slate-300">Optimality status not measured</span>
      </div>
    </div>
  );
}
