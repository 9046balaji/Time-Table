'use client';

import React from 'react';
import {
  Treemap,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import { BookOpen, Layers } from 'lucide-react';

interface LtpItem {
  name: string;
  size: number | null;
  color: string;
}

interface CurriculumLtpTreemapProps {
  data: LtpItem[];
  className?: string;
}

const CustomizedContent = (props: any) => {
  const { depth, x, y, width, height, name, size, color } = props;

  if (depth === 0 || width < 16 || height < 16) return null;

  const canShowFullLabel = width >= 96 && height >= 44;
  const canShowShortLabel = !canShowFullLabel && width >= 48 && height >= 36;
  const shortLabel = typeof name === 'string'
    ? (name.match(/\(([^)]+)\)/)?.[1] ?? name.split(' ')[0])
    : '';

  return (
    <g>
      <rect
        x={x}
        y={y}
        width={width}
        height={height}
        style={{
          fill: color || '#3B82F6',
          stroke: '#fff',
          strokeWidth: 2,
          strokeOpacity: 0.85,
          rx: 8,
          ry: 8,
        }}
      />
      {(canShowFullLabel || canShowShortLabel) && (
        <>
          <text
            x={x + width / 2}
            y={y + height / 2 - 4}
            textAnchor="middle"
            fill="#fff"
            fontSize={canShowFullLabel && width > 125 ? 12 : 10}
            fontWeight="bold"
          >
            {canShowFullLabel ? name : shortLabel}
          </text>
          <text
            x={x + width / 2}
            y={y + height / 2 + 12}
            textAnchor="middle"
            fill="#ffffff"
            opacity={0.9}
            fontSize={10}
            fontWeight="500"
          >
            {size} hrs
          </text>
        </>
      )}
    </g>
  );
};

export function CurriculumLtpTreemap({ data = [], className = '' }: CurriculumLtpTreemapProps) {
  const measuredData = data.filter((item): item is LtpItem & { size: number } => item.size != null);
  const totalHours = measuredData.reduce((acc, curr) => acc + curr.size, 0);

  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Master Curriculum L-T-P and Recorded Special Entries
            </h3>
            <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 text-[10px] font-bold border border-blue-200 dark:border-blue-800/80">
              {measuredData.length} / {data.length} categories measured
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            L-T-P values come from tenant master-subject records; SL/EL, Minors/Honors and Library values come from the selected schedule.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[10px]">
          {data.map((item, idx) => (
            <div key={idx} className="flex items-center gap-1.5 px-2 py-1 rounded-md bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
              <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: item.color }} />
              <span className="font-semibold text-slate-700 dark:text-slate-300">{item.name}: {item.size == null ? 'Not measured' : `${item.size} periods`}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <Treemap
            data={measuredData.filter((item) => item.size > 0)}
            dataKey="size"
            aspectRatio={4 / 3}
            stroke="#fff"
            content={<CustomizedContent />}
          >
            <Tooltip
              formatter={(value: number) => [`${value} hrs`, 'Demand']}
              contentStyle={{
                borderRadius: '10px',
                border: '1px solid #e3e8ee',
                fontSize: '12px',
              }}
            />
          </Treemap>
        </ResponsiveContainer>
      </div>
      <p className="text-xs text-slate-500">Measured L-T-P categories total {totalHours} hours of master-subject demand. This is not a selected-version coverage total.</p>
    </div>
  );
}
