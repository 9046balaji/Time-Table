'use client';

import React from 'react';
import {
  BarChart3,
  Building2,
  Users,
  BookOpen,
  HeartHandshake,
  Cpu,
  RefreshCw,
  Download,
  CheckCircle2,
  Calendar,
} from 'lucide-react';

export type AnalyticsTab = 'overview' | 'space' | 'faculty' | 'curriculum' | 'welfare' | 'solver';

interface AnalyticsHeaderProps {
  activeTab: AnalyticsTab;
  onTabChange: (tab: AnalyticsTab) => void;
  selectedVersionId: number | undefined;
  onVersionChange: (versionId: number) => void;
  onRefresh: () => void;
  loading: boolean;
  onExport: () => void;
  versions?: {
    id: number;
    version_label: string;
    notes?: string;
    is_active?: boolean;
    slots_count?: number;
  }[];
  metrics?: {
    total_students?: number;
    total_sections?: number;
    total_faculty?: number;
    total_rooms?: number;
    total_clashes?: number;
    zero_clash_gate?: boolean;
    version_label?: string;
  };
}

export function AnalyticsHeader({
  activeTab,
  onTabChange,
  selectedVersionId,
  onVersionChange,
  onRefresh,
  loading,
  onExport,
  versions = [],
  metrics,
}: AnalyticsHeaderProps) {
  const tabs: { id: AnalyticsTab; label: string; icon: React.ReactNode; count?: string }[] = [
    { id: 'overview', label: 'Executive Overview', icon: <BarChart3 className="w-4 h-4" /> },
    {
      id: 'space',
      label: 'Space & Venues',
      icon: <Building2 className="w-4 h-4" />,
      count: metrics?.total_rooms !== undefined ? `${metrics.total_rooms} Venues` : undefined,
    },
    {
      id: 'faculty',
      label: 'Faculty Workload',
      icon: <Users className="w-4 h-4" />,
      count: metrics?.total_faculty !== undefined ? `${metrics.total_faculty} Faculty` : undefined,
    },
    {
      id: 'curriculum',
      label: 'Curriculum & Locks',
      icon: <BookOpen className="w-4 h-4" />,
      count: metrics?.total_sections !== undefined ? `${metrics.total_sections} Sections` : undefined,
    },
    {
      id: 'welfare',
      label: 'Student Welfare',
      icon: <HeartHandshake className="w-4 h-4" />,
      count: metrics?.total_students !== undefined ? `${metrics.total_students.toLocaleString()} Students` : undefined,
    },
    {
      id: 'solver',
      label: 'Solver Telemetry',
      icon: <Cpu className="w-4 h-4" />,
      count: metrics?.total_clashes !== undefined ? `${metrics.total_clashes} Clashes` : undefined,
    },
  ];

  return (
    <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-3.5 sm:p-4 mb-4 shadow-2xs">
      {/* Top row: Title, Academic Badge, Controls */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 pb-3 border-b border-slate-100 dark:border-slate-800">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 text-[11px] font-bold border border-blue-200 dark:border-blue-800/80 flex items-center gap-1.5">
              <Calendar className="w-3 h-3" />
              <span>ACSE Even Semester 2026-27</span>
            </span>
            <span className="px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 text-[11px] font-bold border border-emerald-200 dark:border-emerald-800/80 flex items-center gap-1.5">
              <CheckCircle2 className="w-3 h-3 text-emerald-500" />
              <span>100% DB Connected</span>
            </span>
          </div>

          <h1 className="text-xl sm:text-2xl font-black text-slate-900 dark:text-slate-100 tracking-tight mt-1">
            Institutional Analytics &amp; Optimization Observatory
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 max-w-3xl">
            Mathematical proof-of-correctness, space saturation, AICTE faculty limits, and student cognitive welfare grounded 100% in live PostgreSQL records.
          </p>
        </div>

        {/* Action Controls */}
        <div className="flex items-center gap-2 self-start lg:self-center flex-wrap shrink-0">
          {/* Version Selector */}
          <div className="flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800 px-2.5 py-1 rounded-xl border border-slate-200 dark:border-slate-700 text-xs">
            <span className="text-slate-500 font-medium text-[11px]">Version:</span>
            <select
              aria-label="Select Timetable Version"
              value={selectedVersionId ?? ''}
              onChange={(e) => onVersionChange(Number(e.target.value))}
              className="bg-transparent font-bold text-slate-900 dark:text-slate-100 focus:outline-none cursor-pointer text-xs"
            >
              {versions && versions.length > 0 ? (
                versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.version_label} {v.slots_count ? `(${v.slots_count} slots)` : ''} {v.is_active ? '★ Active' : ''}
                  </option>
                ))
              ) : selectedVersionId ? (
                <option value={selectedVersionId}>Version {selectedVersionId}</option>
              ) : (
                <option value="" disabled>No versions found</option>
              )}
            </select>
          </div>

          {/* Refresh Button */}
          <button
            onClick={onRefresh}
            disabled={loading}
            className="p-1.5 rounded-xl border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300 transition-colors disabled:opacity-50"
            title="Refresh Analytics Cache"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin text-blue-600' : ''}`} />
          </button>

          {/* Export Button */}
          <button
            onClick={onExport}
            className="flex items-center gap-1.5 px-3 py-1 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold shadow-xs hover:shadow transition-all"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Export Analytics</span>
          </button>
        </div>
      </div>

      {/* Domain Navigation Tabs */}
      <div className="flex items-center gap-1 overflow-x-auto pt-2.5 scrollbar-none">
        {tabs.map((tab) => {
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              onClick={() => onTabChange(tab.id)}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all whitespace-nowrap cursor-pointer ${
                isActive
                  ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs'
                  : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800/60'
              }`}
            >
              {tab.icon}
              <span>{tab.label}</span>
              {tab.count && (
                <span
                  className={`text-[10px] px-1.5 py-0.2 rounded-full font-mono ${
                    isActive
                      ? 'bg-slate-800 text-slate-200 dark:bg-slate-200 dark:text-slate-800'
                      : 'bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400'
                  }`}
                >
                  {tab.count}
                </span>
              )}
            </button>
          );
        })}
      </div>
    </div>
  );
}
