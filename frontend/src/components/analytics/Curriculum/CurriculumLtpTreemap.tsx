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
  size: number;
  color: string;
}

interface CurriculumLtpTreemapProps {
  data: LtpItem[];
  className?: string;
}

const CustomizedContent = (props: any) => {
  const { root, depth, x, y, width, height, index, name, size, color } = props;

  if (width < 30 || height < 25) return null;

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
          strokeOpacity: 0.8,
          rx: 8,
          ry: 8,
        }}
      />
      <text
        x={x + width / 2}
        y={y + height / 2 - 4}
        textAnchor="middle"
        fill="#fff"
        fontSize={width > 120 ? 12 : 10}
        fontWeight="bold"
      >
        {name}
      </text>
      <text
        x={x + width / 2}
        y={y + height / 2 + 12}
        textAnchor="middle"
        fill="#ffffff"
        opacity={0.85}
        fontSize={10}
        fontWeight="500"
      >
        {size} hrs
      </text>
    </g>
  );
};

export function CurriculumLtpTreemap({ data = [], className = '' }: CurriculumLtpTreemapProps) {
  const totalHours = data.reduce((acc, curr) => acc + curr.size, 0);

  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-3xl p-5 shadow-xs ${className}`}>
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
              Curriculum L-T-P Composition (Lecture, Tutorial, Lab)
            </h3>
            <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 text-[10px] font-bold border border-blue-200 dark:border-blue-800/80">
              Total {totalHours} hrs/wk
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Credit breakdown across curriculum subjects including core theory, laboratory practicals, and experiential learning.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[10px]">
          {data.map((item, idx) => (
            <div key={idx} className="flex items-center gap-1.5 px-2 py-1 rounded-md bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
              <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: item.color }} />
              <span className="font-semibold text-slate-700 dark:text-slate-300">{item.name}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="h-64 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <Treemap
            data={data}
            dataKey="size"
            aspectRatio={4 / 3}
            stroke="#fff"
            content={<CustomizedContent />}
          />
        </ResponsiveContainer>
      </div>
    </div>
  );
}
