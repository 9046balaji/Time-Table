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
} from 'recharts';
import { Bot } from 'lucide-react';

interface AgentDecision {
  agent: string;
  decisions: number;
  type: string;
}

interface MultiAgentDecisionsChartProps {
  data: AgentDecision[];
  className?: string;
}

export function MultiAgentDecisionsChart({ data = [], className = '' }: MultiAgentDecisionsChartProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Recorded agent activity
            </h3>
            <span className="px-2 py-0.5 rounded-full bg-violet-50 dark:bg-violet-950/60 text-violet-700 dark:text-violet-300 text-[10px] font-bold border border-violet-200 dark:border-violet-800/80 flex items-center gap-1">
              <Bot className="w-3 h-3" aria-hidden="true" />
              <span>{data.length ? `${data.length} activity records` : 'Not measured'}</span>
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Counts shown here are only activity records supplied by the analytics service; they do not prove consensus or execution.
          </p>
        </div>
      </div>

      {data.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">Agent activity not measured.</p>
      ) : <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={data}
            layout="vertical"
            margin={{ top: 10, right: 30, bottom: 10, left: 60 }}
          >
            <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="var(--border, #E2E8F0)" opacity={0.6} />
            <XAxis
              type="number"
              stroke="#64748B"
              fontSize={11}
              tickLine={false}
              axisLine={false}
              unit=" audits"
            />
            <YAxis
              type="category"
              dataKey="agent"
              stroke="#64748B"
              fontSize={10}
              tickLine={false}
              axisLine={false}
              width={110}
            />
            <Tooltip
              content={({ active, payload }) => {
                if (active && payload && payload.length) {
                  const d = payload[0].payload as AgentDecision;
                  return (
                    <div className="bg-slate-900 text-white p-3 rounded-xl shadow-xl text-xs border border-slate-800">
                      <div className="font-bold text-slate-200 mb-1 flex items-center gap-1.5">
                        <Bot className="w-3.5 h-3.5 text-violet-400" />
                        <span>{d.agent}</span>
                      </div>
                      <div className="text-slate-500 dark:text-slate-400 text-[11px] mb-1.5">{d.type}</div>
                      <div className="flex justify-between gap-4 text-violet-300 font-bold">
                        <span>Executed Audits:</span>
                        <span>{d.decisions}</span>
                      </div>
                    </div>
                  );
                }
                return null;
              }}
            />
            <Bar
              dataKey="decisions"
              name="Evaluated Decisions"
              fill="#8B5CF6"
              radius={[0, 6, 6, 0]}
              maxBarSize={22}
            />
          </BarChart>
        </ResponsiveContainer>
      </div>}

      <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] text-slate-500">
        <span>{data.length} activity records reported</span>
        <span className="font-semibold text-violet-600 dark:text-violet-400">Consensus status: not measured</span>
      </div>
    </div>
  );
}
