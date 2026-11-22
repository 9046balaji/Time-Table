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
import { History } from 'lucide-react';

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
              Recorded clash counts by version
            </h3>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Displays clash counts returned for the selected timetable versions. Counts alone do not establish full constraint feasibility.
          </p>
        </div>
      </div>

      {data.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">Version clash history not measured.</p>
      ) : <div className="h-64 w-full">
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
                          <span>Total Reported Clashes:</span>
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
      </div>}

      <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] text-slate-500">
        <span>{data.length} version records</span>
        <span className="font-semibold text-slate-600 dark:text-slate-300">
          {data.length ? `Latest recorded total: ${data[data.length - 1].total}` : 'Latest count not measured'}
        </span>
      </div>
    </div>
  );
}
