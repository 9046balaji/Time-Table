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
    <div className="w-full min-w-0 bg-card border border-border rounded-2xl p-3 mb-3 shadow-2xs">
      {/* Top row: Title, Academic Badge, Controls */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-2 pb-2 border-b border-border">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
              <span className="px-2 py-0.5 rounded-full bg-muted text-muted-foreground text-[11px] font-semibold border border-border">
                Institutional analytics
              </span>
          </div>

          <h1 className="max-w-full text-xl sm:text-2xl font-black text-foreground tracking-tight mt-0.5 break-words">
            Institutional Analytics &amp; Optimization Observatory
          </h1>
        </div>

        {/* Action Controls */}
        <div className="flex max-w-full items-center gap-2 self-start lg:self-center flex-wrap">
          {/* Version Selector */}
          <div className="flex items-center gap-1.5 bg-muted px-2.5 py-1 rounded-xl border border-border text-xs">
            <span className="text-muted-foreground font-medium text-[11px]">Version:</span>
            <select
              aria-label="Select Timetable Version"
              value={selectedVersionId ?? ''}
              onChange={(e) => onVersionChange(Number(e.target.value))}
              className="bg-transparent font-bold text-foreground focus:outline-none cursor-pointer text-xs"
            >
              {versions && versions.length > 0 ? (
                versions.map((v) => (
                  <option key={v.id} value={v.id} className="bg-card text-foreground">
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
            type="button"
            onClick={onRefresh}
            disabled={loading}
            aria-label="Refresh Analytics Cache"
            className="p-2 rounded-xl border border-border hover:bg-muted text-muted-foreground hover:text-foreground transition-colors disabled:opacity-50 cursor-pointer"
            title="Refresh Analytics Cache"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin text-primary' : ''}`} />
          </button>

          {/* Export Button */}
          <button
            type="button"
            onClick={onExport}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-primary hover:bg-primary-hover text-primary-foreground text-xs font-bold shadow-xs transition-colors active:scale-[0.98] cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Export Analytics</span>
          </button>
        </div>
      </div>

      {/* Analytics Section Navigation */}
      <nav
        aria-label="Analytics sections"
        className="mt-2 grid min-w-0 grid-cols-3 sm:grid-cols-6 gap-1 rounded-2xl bg-muted/50 p-1"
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
              className={`flex min-h-10 min-w-0 items-center justify-center gap-1 rounded-lg border px-1.5 py-1.5 text-center text-[11px] font-bold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-1 cursor-pointer md:rounded-xl md:px-2 lg:justify-start lg:gap-1.5 lg:text-left ${
                isActive
                  ? 'border-foreground bg-foreground text-background shadow-xs'
                  : 'border-transparent text-muted-foreground hover:border-border hover:bg-card hover:text-foreground'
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
