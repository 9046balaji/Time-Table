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
  PieChart,
  Pie,
  Cell,
  Legend,
} from 'recharts';

interface RoomTypeItem {
  type: string;
  hours: number;
  rooms: number;
}

interface BlockItem {
  block: string;
  hours: number;
  rooms: number;
}

interface RoomTypeDistributionProps {
  roomTypes: RoomTypeItem[];
  blocks: BlockItem[];
  className?: string;
}

const COLORS = ['#1E40AF', '#7C3AED', '#059669', '#D97706', '#0891B2'];

export function RoomTypeDistribution({
  roomTypes = [],
  blocks = [],
  className = '',
}: RoomTypeDistributionProps) {
  return (
    <div className={`grid grid-cols-1 lg:grid-cols-2 gap-4 ${className}`}>
      {/* Chart 1: Room Types */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none">
        <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-1">
          Instructional Hours by Venue Category
        </h4>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-4">
          Weekly teaching hours delivered across classrooms, programming labs, and GPU clusters.
        </p>

        <div className="h-56 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={roomTypes} margin={{ top: 10, right: 10, bottom: 20, left: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" className="dark:opacity-20" />
              <XAxis dataKey="type" tick={{ fontSize: 10, fill: '#64748b' }} />
              <YAxis tick={{ fontSize: 10, fill: '#64748b' }} />
              <Tooltip
                contentStyle={{
                  backgroundColor: '#0f172a',
                  borderRadius: '12px',
                  border: '1px solid #334155',
                  color: '#fff',
                  fontSize: '11px',
                }}
              />
              <Bar dataKey="hours" name="Weekly Hours" fill="#3B82F6" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Chart 2: Campus Building Blocks */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none">
        <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-1">
          Campus Zone Allocation Distribution
        </h4>
        <p className="text-[11px] text-slate-500 dark:text-slate-400 mb-4">
          Load distribution across Aryabhatta (U-Block), Divisional (H-Block), and New Block.
        </p>

        <div className="h-56 w-full">
          {blocks.every((b) => !b.hours) ? (
            <div className="flex h-full items-center justify-center text-center text-xs text-slate-500 dark:text-slate-400">
              No room-assigned teaching hours recorded for this version.
            </div>
          ) : (
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={blocks}
                dataKey="hours"
                nameKey="block"
                cx="50%"
                cy="50%"
                innerRadius={50}
                outerRadius={80}
                paddingAngle={4}
              >
                {blocks.map((entry, index) => (
                  <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                ))}
              </Pie>
              <Tooltip
                contentStyle={{
                  backgroundColor: '#0f172a',
                  borderRadius: '12px',
                  border: '1px solid #334155',
                  color: '#fff',
                  fontSize: '11px',
                }}
              />
              <Legend wrapperStyle={{ fontSize: '11px', paddingTop: '10px' }} />
            </PieChart>
          </ResponsiveContainer>
          )}
        </div>
      </div>
    </div>
  );
}
