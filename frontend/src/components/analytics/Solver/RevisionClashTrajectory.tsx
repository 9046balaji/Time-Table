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
import { ShieldCheck, History } from 'lucide-react';

interface TrajectoryPoint {
  version: string;
  room_clashes: number;
  faculty_clashes: number;
  total: number;
}

interface RevisionClashTrajectoryProps {
  data: TrajectoryPoint[];
  className?: string;
}

export function RevisionClashTrajectory({ data = [], className = '' }: RevisionClashTrajectoryProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-3xl p-5 shadow-xs ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Excel Revision Clash Trajectory (V1 → V6)
            </h3>
            <span className="px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 text-[10px] font-bold border border-emerald-200 dark:border-emerald-800/80 flex items-center gap-1">
              <ShieldCheck className="w-3 h-3" />
              <span>Zero-Clash Reached</span>
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            5 manual revisions produced 51 physical room clashes. The CP-SAT neuro-symbolic engine resolved 100% of clashes to 0.
          </p>
        </div>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 10, right: 20, bottom: 10, left: -10 }}>
            <defs>
              <linearGradient id="colorRoomClash" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#EF4444" stopOpacity={0.8} />
                <stop offset="95%" stopColor="#EF4444" stopOpacity={0.05} />
              </linearGradient>
              <linearGradient id="colorFacultyClash" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#F59E0B" stopOpacity={0.8} />
                <stop offset="95%" stopColor="#F59E0B" stopOpacity={0.05} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border, #E2E8F0)" opacity={0.6} />
            <XAxis
              dataKey="version"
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
              unit=" clashes"
            />
            <Tooltip
              content={({ active, payload, label }) => {
                if (active && payload && payload.length) {
                  return (
                    <div className="bg-slate-900 text-white p-3 rounded-xl shadow-xl text-xs border border-slate-800 min-w-[200px]">
                      <div className="font-bold text-slate-200 mb-1.5 flex items-center justify-between">
                        <span>{label}</span>
                        <History className="w-3.5 h-3.5 text-blue-400" />
                      </div>
                      <div className="space-y-1">
                        <div className="flex justify-between text-rose-300">
                          <span>Room Clashes:</span>
                          <span className="font-mono font-bold">{payload[0]?.value}</span>
                        </div>
                        <div className="flex justify-between text-amber-300">
                          <span>Faculty Clashes:</span>
                          <span className="font-mono font-bold">{payload[1]?.value}</span>
                        </div>
                        <div className="pt-1 border-t border-slate-800 flex justify-between font-bold text-white">
                          <span>Total Infeasible Clashes:</span>
                          <span className="font-mono text-emerald-400">
                            {Number(payload[0]?.value || 0) + Number(payload[1]?.value || 0)}
                          </span>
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
            <Area
              type="monotone"
              dataKey="room_clashes"
              name="Room Clashes"
              stroke="#EF4444"
              strokeWidth={2.5}
              fillOpacity={1}
              fill="url(#colorRoomClash)"
            />
            <Area
              type="monotone"
              dataKey="faculty_clashes"
              name="Faculty Clashes"
              stroke="#F59E0B"
              strokeWidth={2}
              fillOpacity={1}
              fill="url(#colorFacultyClash)"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>

      <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] text-slate-500">
        <span>V5 Physical Benchmark: 51 clashes</span>
        <span className="font-bold text-emerald-600 dark:text-emerald-400">V6 Resolution: 0 (100% Conflict Free)</span>
      </div>
    </div>
  );
}
