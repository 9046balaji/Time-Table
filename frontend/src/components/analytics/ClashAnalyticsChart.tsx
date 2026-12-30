"use client";

import React from "react";

export interface ClashDistribution {
  day: string;
  roomClashes: number;
  facultyClashes: number;
  sectionClashes: number;
  total: number;
}

interface ClashAnalyticsChartProps {
  data?: ClashDistribution[];
  datasetLabel?: string;
}

export const ClashAnalyticsChart: React.FC<ClashAnalyticsChartProps> = ({
  data: propData,
  datasetLabel = "Selected Timetable"
}) => {
  const data = propData ?? [];

  const maxClash = Math.max(...data.map((d) => d.total), 1);
  const totalClashes = data.reduce((acc, d) => acc + d.total, 0);
  const totalRoom = data.reduce((acc, d) => acc + d.roomClashes, 0);
  const totalFaculty = data.reduce((acc, d) => acc + d.facultyClashes, 0);
  const totalSection = data.reduce((acc, d) => acc + d.sectionClashes, 0);

  const peakItem = data.length > 0
    ? data.reduce((prev, curr) => (curr.total > prev.total ? curr : prev), data[0])
    : undefined;

  return (
    <div className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-base font-semibold text-slate-900 dark:text-white">
            Day-Wise Hard Violation Breakdown ({datasetLabel})
          </h3>
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Clash distribution from the selected timetable data
          </p>
        </div>
        <span role="status"
          className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
            totalClashes > 0
              ? "bg-red-50 dark:bg-red-950/60 text-red-700 dark:text-red-300 border-red-200 dark:border-red-800"
            : "bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700"
          }`}
        >
          {!data.length ? 'Clash data not measured' : `${totalClashes} clashes recorded`}
        </span>
      </div>

      {data.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-600 dark:text-slate-400">No clash distribution data is available for this selection.</p>
      ) : <div className="pt-2 grid grid-cols-6 gap-3 text-center">
        {data.map((d, idx) => {
          const heightPercent = totalClashes > 0 ? (d.total / maxClash) * 100 : 0;
          return (
            <div key={idx} className="flex flex-col items-center gap-2">
              <span className={`text-xs font-bold ${d.total > 0 ? "text-red-600 dark:text-red-400" : "text-slate-600 dark:text-slate-400"}`}>
                {d.total}
              </span>
              <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-lg h-32 flex items-end p-1">
                <div
                  className={`w-full rounded-md transition-[width,height,background-color,border-color] duration-500 ${
                    d.total > 0
                      ? "bg-red-500 hover:bg-red-600"
                      : "bg-emerald-500/20 h-1"
                  }`}
                  style={{ height: d.total > 0 ? `${Math.max(heightPercent, 8)}%` : "4px" }}
                />
              </div>
              <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">{d.day}</span>
            </div>
          );
        })}
      </div>}

      <div className="flex flex-col sm:flex-row sm:items-center justify-between text-xs text-slate-600 dark:text-slate-400 border-t border-slate-100 dark:border-slate-800 pt-3 gap-2">
        <div className="flex items-center gap-4 flex-wrap">
          <span className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-red-500 inline-block" />
            HC-01 Room Conflicts ({totalRoom})
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-amber-500 inline-block" />
            HC-02 Faculty Conflicts ({totalFaculty})
          </span>
          <span className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-blue-500 inline-block" />
            HC-03 Section Conflicts ({totalSection})
          </span>
        </div>
        <span className="font-semibold text-slate-800 dark:text-slate-200">
          {peakItem ? `Peak recorded day: ${peakItem.day} (${peakItem.total})` : 'Peak not measured'}
        </span>
      </div>
    </div>
  );
};
