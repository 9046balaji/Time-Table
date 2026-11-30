'use client';

import React from 'react';
import {
  ScatterChart,
  Scatter,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  ZAxis,
  ReferenceLine,
} from 'recharts';
import { Building, Sparkles, CheckCircle2, AlertTriangle } from 'lucide-react';
import type { VenueScatterPoint } from '@/lib/analyticsTypes';

type ScatterItem = VenueScatterPoint;

interface VenueCapacityScatterProps {
  data: ScatterItem[];
  title?: string;
  className?: string;
}

function CustomTooltip({ active, payload }: any) {
  if (active && payload && payload.length) {
    const item = payload[0].payload as ScatterItem;
    return (
      <div className="bg-slate-900 text-white p-3 rounded-xl shadow-xl border border-slate-700 text-xs space-y-1 max-w-xs">
        <div className="flex items-center justify-between border-b border-slate-800 pb-1.5 font-bold">
          <span className="text-blue-400">Venue {item.room_code}</span>
          <span
            className={`px-1.5 py-0.5 rounded text-[10px] uppercase font-black ${
              item.fit_status === 'capacity_sufficient'
                ? 'bg-emerald-900/60 text-emerald-300'
                : item.fit_status === 'capacity_shortfall'
                  ? 'bg-red-900/60 text-red-300'
                  : 'bg-slate-700 text-slate-200'
            }`}
          >
            {item.fit_status}
          </span>
        </div>
        <div className="pt-1 space-y-0.5 text-slate-300">
          <div><strong className="text-white">Section:</strong> {item.section_name} ({item.strength} students)</div>
          <div><strong className="text-white">Room Capacity:</strong> {item.capacity} seats</div>
          <div><strong className="text-white">Course:</strong> {item.subject_code}</div>
          <div><strong className="text-white">Room / section ratio:</strong> {item.ratio == null ? 'Not measured' : `${item.ratio.toFixed(2)}×`}</div>
          <div className="text-[10px] text-slate-500 dark:text-slate-400">{item.block}</div>
        </div>
      </div>
    );
  }
  return null;
}

export function VenueCapacityScatter({
  data = [],
  title = 'Venue Capacity vs Section Size Fit Band',
  className = '',
}: VenueCapacityScatterProps) {
  const sufficientPoints = data.filter((d) => d.fit_status === 'capacity_sufficient');
  const shortfallPoints = data.filter((d) => d.fit_status === 'capacity_shortfall');
  const unmeasuredPoints = data.filter((d) => d.fit_status === 'not_measured');

  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              {title}
            </h3>
            <span className="px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 text-[10px] font-bold border border-emerald-200 dark:border-emerald-800/80">
              {data.length ? `${data.length} scheduled room records` : 'No scheduled room records'}
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Compares recorded section strength with room capacity. Status indicates capacity sufficiency only.
          </p>
        </div>

        <div className="flex items-center gap-3 text-[11px] font-medium text-slate-600 dark:text-slate-300">
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" />
            <span>Capacity sufficient ({sufficientPoints.length})</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-red-500" />
            <span>Shortfall ({shortfallPoints.length})</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-red-500" />
            <span>Not measured ({unmeasuredPoints.length})</span>
          </div>
        </div>
      </div>

      <div className="h-72 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 20, right: 20, bottom: 20, left: 10 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" className="dark:opacity-20" />
            <XAxis
              type="number"
              dataKey="strength"
              name="Section Strength"
              unit=" std"
              domain={[30, 85]}
              tick={{ fontSize: 11, fill: '#64748b' }}
              label={{ value: 'Section Enrolled Strength', position: 'bottom', offset: 0, fontSize: 11, fill: '#64748b' }}
            />
            <YAxis
              type="number"
              dataKey="capacity"
              name="Room Capacity"
              unit=" seats"
              domain={[35, 120]}
              tick={{ fontSize: 11, fill: '#64748b' }}
              label={{ value: 'Physical Room Capacity', angle: -90, position: 'left', offset: 5, fontSize: 11, fill: '#64748b' }}
            />
            <ZAxis range={[50, 140]} />
            <Tooltip content={<CustomTooltip />} />
            {/* Ideal 1:1 Diagonal reference */}
            <ReferenceLine y={60} stroke="#94a3b8" strokeDasharray="4 4" label={{ value: 'Avg Class Size (60)', fill: '#94a3b8', fontSize: 10 }} />
            <Scatter name="Capacity sufficient" data={sufficientPoints} fill="#10B981" fillOpacity={0.85} />
            <Scatter name="Capacity shortfall" data={shortfallPoints} fill="#EF4444" fillOpacity={0.85} />
            <Scatter name="Not measured" data={unmeasuredPoints} fill="#64748b" fillOpacity={0.85} />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
