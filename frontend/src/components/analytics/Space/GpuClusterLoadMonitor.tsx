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
  ReferenceLine,
} from 'recharts';
import { Cpu, ShieldCheck } from 'lucide-react';

interface GpuClusterItem {
  cluster: string;
  weekly_hours: number;
  max_capacity: number | null;
}

interface GpuClusterLoadMonitorProps {
  data: GpuClusterItem[];
  className?: string;
}

export function GpuClusterLoadMonitor({ data = [], className = '' }: GpuClusterLoadMonitorProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h4 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Scheduled GPU Venue Use
            </h4>
            <span className="px-2 py-0.5 rounded-full bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 text-[10px] font-bold border border-purple-200 dark:border-purple-800/80 flex items-center gap-1">
              <Cpu className="w-3 h-3" />
              <span>{data.length} venues with records</span>
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Recorded scheduled hours by GPU-capable venue. Capacity and maintenance telemetry are not available from this source.
          </p>
        </div>

        <div className="flex items-center gap-2 text-xs font-semibold text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-950/40 px-3 py-1.5 rounded-xl border border-emerald-200 dark:border-emerald-800/60">
          <ShieldCheck className="w-3.5 h-3.5" />
          <span>Schedule records only</span>
        </div>
      </div>

      <div className="h-56 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" className="dark:opacity-20" />
            <XAxis dataKey="cluster" tick={{ fontSize: 11, fill: '#64748b' }} />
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
            <Bar dataKey="weekly_hours" name="Scheduled Hours" fill="#8B5CF6" radius={[6, 6, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      {data.length === 0 && <p role="status" className="py-2 text-center text-xs text-slate-500">GPU venue schedule records not measured.</p>}
    </div>
  );
}
