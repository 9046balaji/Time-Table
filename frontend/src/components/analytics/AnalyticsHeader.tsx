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
}: AnalyticsHeaderProps) {
  const tabs: { id: AnalyticsTab; label: string; compactLabel: string; icon: React.ReactNode }[] = [
    { id: 'overview', label: 'Executive Overview', compactLabel: 'Overview', icon: <BarChart3 className="w-4 h-4" /> },
    {
      id: 'space',
      label: 'Space & Venues',
      compactLabel: 'Venues',
      icon: <Building2 className="w-4 h-4" />,
    },
    {
      id: 'faculty',
      label: 'Faculty Workload',
      compactLabel: 'Faculty',
      icon: <Users className="w-4 h-4" />,
    },
    {
      id: 'curriculum',
      label: 'Curriculum & Locks',
      compactLabel: 'Curriculum',
      icon: <BookOpen className="w-4 h-4" />,
    },
    {
      id: 'welfare',
      label: 'Student Welfare',
      compactLabel: 'Welfare',
      icon: <HeartHandshake className="w-4 h-4" />,
    },
    {
      id: 'solver',
      label: 'Solver Telemetry',
      compactLabel: 'Solver',
      icon: <Cpu className="w-4 h-4" />,
    },
  ];

  return (
    <div className="w-full min-w-0 bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-3 mb-3 shadow-2xs">
      {/* Top row: Title, Academic Badge, Controls */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-2 pb-2 border-b border-slate-100 dark:border-slate-800">
        <div className="min-w-0 flex-1">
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

          <h1 className="max-w-full text-xl sm:text-2xl font-black text-slate-900 dark:text-slate-100 tracking-tight mt-0.5 break-words">
            Institutional Analytics &amp; Optimization Observatory
          </h1>
        </div>

        {/* Action Controls */}
        <div className="flex max-w-full items-center gap-2 self-start lg:self-center flex-wrap">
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

      {/* Analytics Section Navigation */}
      <nav
        aria-label="Analytics sections"
        className="mt-2 grid min-w-0 grid-cols-6 gap-1 rounded-2xl bg-slate-50 p-1 dark:bg-slate-950/50"
      >
        {tabs.map((tab) => {
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => onTabChange(tab.id)}
              aria-pressed={isActive}
              aria-label={tab.label}
              className={`flex min-h-9 min-w-0 items-center justify-center gap-1 rounded-lg border px-1 py-1 text-center text-[9px] font-bold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-1 cursor-pointer sm:text-[10px] md:min-h-10 md:rounded-xl md:px-2 md:text-[10px] lg:justify-start lg:gap-1.5 lg:text-left lg:text-[11px] ${
                isActive
                  ? 'border-slate-900 bg-slate-900 text-white shadow-xs dark:border-slate-100 dark:bg-slate-100 dark:text-slate-900'
                  : 'border-transparent text-slate-600 hover:border-slate-200 hover:bg-white hover:text-slate-900 dark:text-slate-400 dark:hover:border-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-100'
              }`}
            >
              <span className="hidden shrink-0 lg:block">{tab.icon}</span>
              <span className="min-w-0 whitespace-nowrap leading-tight sm:hidden">{tab.compactLabel}</span>
              <span className="min-w-0 whitespace-nowrap leading-tight hidden sm:inline">{tab.label}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
}
