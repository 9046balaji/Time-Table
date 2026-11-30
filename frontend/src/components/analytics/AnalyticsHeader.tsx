'use client';

import React from 'react';
import Link from 'next/link';
import { motion } from 'motion/react';
import {
  BarChart3,
  Building2,
  Users,
  BookOpen,
  HeartHandshake,
  Cpu,
  RefreshCw,
  Download,
  FileSpreadsheet,
  Printer,
  CalendarDays,
  FlaskConical,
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
  onExportCsv: () => void;
  onPrint: () => void;
  versions?: {
    id: number;
    version_label: string;
    notes?: string;
    is_active?: boolean;
    slots_count?: number;
  }[];
  metrics?: {
    total_students?: number | null;
    total_sections?: number | null;
    total_faculty?: number | null;
    total_rooms?: number | null;
    total_clashes?: number | null;
    zero_clash_gate?: boolean | null;
    version_label?: string | null;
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
  onExportCsv,
  onPrint,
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
    <div className="relative mb-4 w-full min-w-0 overflow-hidden rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_13px_27px_-5px_rgba(50,50,93,0.08),0_8px_16px_-8px_rgba(0,0,0,0.05)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none">
      <div
        className="pointer-events-none absolute inset-0 opacity-65 dark:opacity-20"
        style={{
          background:
            'radial-gradient(520px circle at 0% 0%, rgba(83, 58, 253, 0.08), transparent 60%), radial-gradient(420px circle at 90% 10%, rgba(0, 212, 182, 0.08), transparent 55%)',
        }}
        aria-hidden="true"
      />
      {/* Top row: Title & Controls */}
      <div className="relative z-10 flex flex-col justify-between gap-3 border-b border-[#e3e8ee] pb-3 dark:border-[#23252a] lg:flex-row lg:items-center">
        <div className="min-w-0 flex-1">
          <h1 className="max-w-full break-words text-xl font-bold tracking-tight text-[#0d253d] dark:text-[#f7f8f8] sm:text-2xl">
            Institutional Analytics &amp; Optimization Observatory
          </h1>
        </div>

        {/* Action Controls */}
        <div className="analytics-no-print flex max-w-full flex-wrap items-center gap-2 self-start lg:self-center">
          <Link
            href="/analytics/scenarios"
            className="flex min-h-9 items-center gap-1.5 rounded-full border border-[#e3e8ee] bg-white px-3.5 text-xs font-semibold text-[#0d253d] shadow-sm transition-colors hover:border-[#533afd]/40 hover:bg-[#f6f9fc] hover:text-[#533afd] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] motion-reduce:transition-none dark:border-[#23252a] dark:bg-[#141516] dark:text-[#f7f8f8] dark:hover:bg-[#18191a]"
          >
            <FlaskConical className="h-3.5 w-3.5 text-[#533afd] dark:text-indigo-400" aria-hidden="true" />
            <span>What-if</span>
          </Link>
          <Link
            href="/analytics/reports"
            className="flex min-h-9 items-center gap-1.5 rounded-full border border-[#e3e8ee] bg-white px-3.5 text-xs font-semibold text-[#0d253d] shadow-sm transition-colors hover:border-[#533afd]/40 hover:bg-[#f6f9fc] hover:text-[#533afd] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] motion-reduce:transition-none dark:border-[#23252a] dark:bg-[#141516] dark:text-[#f7f8f8] dark:hover:bg-[#18191a]"
          >
            <CalendarDays className="h-3.5 w-3.5 text-[#533afd] dark:text-indigo-400" aria-hidden="true" />
            <span>Scheduled reports</span>
          </Link>
          {/* Version Selector */}
          <div className="flex min-h-9 items-center gap-1.5 rounded-full border border-[#e3e8ee] bg-[#f6f9fc] px-3 py-1 text-xs dark:border-[#23252a] dark:bg-[#141516]">
            <span className="text-[11px] font-medium text-[#64748d] dark:text-[#8a8f98]">Version:</span>
            <select
              aria-label="Select Timetable Version"
              value={selectedVersionId ?? ''}
              onChange={(e) => onVersionChange(Number(e.target.value))}
              className="cursor-pointer bg-transparent text-xs font-semibold text-[#0d253d] focus:outline-none dark:text-[#f7f8f8]"
            >
              {versions && versions.length > 0 ? (
                versions.map((v) => (
                  <option key={v.id} value={v.id} className="bg-white text-[#0d253d] dark:bg-[#141516] dark:text-[#f7f8f8]">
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
            className="cursor-pointer rounded-full border border-[#e3e8ee] bg-white p-2 text-[#64748d] transition-colors hover:bg-[#f6f9fc] hover:text-[#533afd] disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] dark:border-[#23252a] dark:bg-[#141516] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8]"
            title="Refresh Analytics Cache"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin text-[#533afd]' : ''}`} />
          </button>

          {/* Export Button */}
          <button
            type="button"
            onClick={onExportCsv}
            className="flex min-h-9 cursor-pointer items-center gap-1.5 rounded-full border border-[#e3e8ee] bg-white px-3.5 py-1.5 text-xs font-semibold text-[#0d253d] transition-colors hover:bg-[#f6f9fc] hover:text-[#533afd] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] motion-reduce:transition-none dark:border-[#23252a] dark:bg-[#141516] dark:text-[#f7f8f8] dark:hover:bg-[#18191a]"
          >
            <FileSpreadsheet className="h-3.5 w-3.5" />
            <span>Export CSV</span>
          </button>
          <button
            type="button"
            onClick={onPrint}
            title="Print the selected analytics view or save it as PDF"
            className="flex min-h-9 cursor-pointer items-center gap-1.5 rounded-full border border-[#e3e8ee] bg-white px-3.5 py-1.5 text-xs font-semibold text-[#0d253d] transition-colors hover:bg-[#f6f9fc] hover:text-[#533afd] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] motion-reduce:transition-none dark:border-[#23252a] dark:bg-[#141516] dark:text-[#f7f8f8] dark:hover:bg-[#18191a]"
          >
            <Printer className="h-3.5 w-3.5" />
            <span>Print / PDF</span>
          </button>
          <button
            type="button"
            onClick={onExport}
            className="flex min-h-9 cursor-pointer items-center gap-1.5 rounded-full bg-[#533afd] px-4 py-1.5 text-xs font-semibold text-white shadow-sm shadow-[#533afd]/25 transition-colors hover:bg-[#4434d4] active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
          >
            <Download className="h-3.5 w-3.5" />
            <span>Export Analytics</span>
          </button>
        </div>
      </div>

      {/* Analytics Section Navigation */}
      <nav
        aria-label="Analytics sections"
        className="analytics-no-print relative z-10 mt-3 grid min-w-0 grid-cols-3 gap-1.5 rounded-xl bg-[#f6f9fc] p-1 dark:bg-[#141516] sm:grid-cols-6"
      >
        {tabs.map((tab) => {
          const isActive = activeTab === tab.id;
          return (
            <motion.button
              key={tab.id}
              type="button"
              onClick={() => onTabChange(tab.id)}
              whileHover={{ y: -1 }}
              whileTap={{ scale: 0.98 }}
              aria-pressed={isActive}
              aria-label={tab.label}
              className={`flex min-h-9 min-w-0 cursor-pointer items-center justify-center gap-1.5 rounded-lg px-2 py-1.5 text-center text-xs font-semibold motion-safe:transition-[transform,color,background-color,box-shadow] motion-safe:duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-1 lg:justify-start lg:text-left ${
                isActive
                  ? 'bg-[#533afd] text-white shadow-sm shadow-[#533afd]/25'
                  : 'text-[#64748d] hover:bg-white hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:bg-[#18191a] dark:hover:text-[#f7f8f8]'
              }`}
            >
              <span className="hidden shrink-0 lg:block">{tab.icon}</span>
              <span className="min-w-0 whitespace-nowrap leading-tight sm:hidden">{tab.compactLabel}</span>
              <span className="hidden min-w-0 whitespace-nowrap leading-tight sm:inline">{tab.label}</span>
            </motion.button>
          );
        })}
      </nav>
    </div>
  );
}
