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

interface FacultyLeaderboardItem {
  id: number;
  name: string;
  designation: string | null;
  hours: number | null;
  relief: number;
  max_cap: number | null;
  recorded_max_hours_per_week?: number | null;
}

interface TopFacultyLeaderboardProps {
  data: FacultyLeaderboardItem[];
  className?: string;
}

export function TopFacultyLeaderboard({ data = [], className = '' }: TopFacultyLeaderboardProps) {
  // Truncate names for clean horizontal bar display
  const formatted = data.slice(0, 10).map((f) => ({
    ...f,
    displayName: f.name.length > 16 ? `${f.name.substring(0, 15)}...` : f.name,
  }));

  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="mb-2">
        <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
          Top Faculty Teaching Load Allocations
        </h3>
        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-0.5">
          Top instructors ordered by weekly instructional hours. Demonstrates equity across all active departmental faculty.
        </p>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={formatted} layout="vertical" margin={{ top: 5, right: 20, bottom: 5, left: 20 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" className="dark:opacity-20" />
            <XAxis type="number" domain={[0, 24]} tick={{ fontSize: 10, fill: '#64748b' }} />
            <YAxis dataKey="displayName" type="category" width={110} tick={{ fontSize: 10, fill: '#64748b' }} />
            <Tooltip
              contentStyle={{
                backgroundColor: '#0f172a',
                borderRadius: '12px',
                border: '1px solid #334155',
                color: '#fff',
                fontSize: '11px',
              }}
              formatter={(val: any, name: any, item: any) => {
                const cap = item.payload.max_cap ?? item.payload.recorded_max_hours_per_week;
                return [
                  `${val} hrs (Relief: ${item.payload.relief}h, Cap: ${cap != null ? `${cap}h` : 'Not configured'})`,
                  'Teaching Hours',
                ];
              }}
            />
            <Bar dataKey="hours" name="Teaching Hours" fill="#7C3AED" radius={[0, 4, 4, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
