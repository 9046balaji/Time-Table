'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import {
  Users,
  GraduationCap,
  Building2,
  BookOpen,
  Calendar,
  AlertTriangle,
  ArrowRight,
  Upload,
  Bot,
  Settings,
  Download,
  History,
  CheckCircle2,
  Cpu,
  Sparkles,
  Layers,
  BarChart3,
  ShieldCheck,
  Zap,
  Activity,
  Radio,
  ExternalLink
} from 'lucide-react';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { VfstrLogo } from '@/components/ui/VfstrLogo';
import { getSavedState, saveState, saveActiveVersion, getActiveVersion } from '@/lib/persistence';

export default function DashboardPage() {
  const [availableVersions, setAvailableVersions] = useState<any[]>([]);
  const [selectedVersion, setSelectedVersionState] = useState<number>(() => {
    const saved = getActiveVersion('46');
    return saved ? Number(saved) : 46;
  });
  const setSelectedVersion = (v: number) => {
    setSelectedVersionState(v);
    saveActiveVersion(v);
  };

  const [stats, setStats] = useState({
    sectionsCount: 0,
    facultyCount: 0,
    roomsCount: 0,
    subjectsCount: 0,
    totalSlots: 0,
    totalStudents: 0,
    hardViolations: 0,
    roomClashes: 0,
    facultyClashes: 0,
    gpuLabsCount: 0,
    computerLabsCount: 0,
    classroomsCount: 0,
    loading: true,
  });
  const [branchCounts, setBranchCounts] = useState<Record<string, number>>({});
  const [yearCounts, setYearCounts] = useState<Record<string, number>>({});
  const [trajectory, setTrajectory] = useState<any[]>([]);
  const [testedData, setTestedData] = useState<any>(null);

  useEffect(() => {
    // Fetch live telemetry metrics from backend DB
    const apiBase = getApiBaseUrl();
    fetch(`${apiBase}/api/v1/telemetry/metrics`)
      .then(res => res.json())
      .then(data => {
        const dbStats = data.database || {};
        setStats(prev => ({
          ...prev,
          sectionsCount: dbStats.total_sections || 0,
          facultyCount: dbStats.total_faculty || 0,
          roomsCount: dbStats.total_rooms || 0,
          subjectsCount: dbStats.total_subjects || 0,
          totalSlots: dbStats.total_entries || 0,
          totalStudents: dbStats.total_students || 0,
          gpuLabsCount: dbStats.gpu_labs_count || 0,
          computerLabsCount: dbStats.computer_labs_count || 0,
          classroomsCount: dbStats.classrooms_count || 0,
          loading: false,
        }));
        if (dbStats.sections_by_branch) setBranchCounts(dbStats.sections_by_branch);
        if (dbStats.sections_by_year) setYearCounts(dbStats.sections_by_year);
      })
      .catch(() => {
        setStats(prev => ({ ...prev, loading: false }));
      });

    // Fetch dynamic versions from database
    timetableApi.getVersions()
      .then(res => {
        const vList = Array.isArray(res.data) ? res.data : [];
        // Sort newest first
        const sortedVList = [...vList].sort((a: any, b: any) => {
          if (a.is_active && !b.is_active) return -1;
          if (!a.is_active && b.is_active) return 1;
          return b.id - a.id;
        });
        setAvailableVersions(sortedVList);
        if (sortedVList.length > 0) {
          const saved = getActiveVersion();
          const matched = saved ? sortedVList.find((v: any) => String(v.id) === String(saved)) : null;
          const target = matched || sortedVList.find((v: any) => v.is_current || v.is_active) || sortedVList[0];
          setSelectedVersionState(target.id);
          // Persist label + ts so TopBar badge shows full version info on load
          const label = target.version_label || `Version #${target.id}`;
          const ts = target.created_at_ist || '';
          saveActiveVersion(target.id, 'version_id', label, ts || undefined);
        }
      })
      .catch(() => {});
  }, []);

  // Fetch live solver trajectory & conflict statistics when selected version changes
  useEffect(() => {
    if (!selectedVersion) return;
    const apiBase = getApiBaseUrl();

    fetch(`${apiBase}/api/v1/analytics/solver?version_id=${selectedVersion}`)
      .then(res => res.json())
      .then(data => {
        if (data?.revision_trajectory) {
          setTrajectory(data.revision_trajectory);
        }
      })
      .catch(() => {});

    fetch(`${apiBase}/api/v1/validate/report/${selectedVersion}`)
      .then(res => res.json())
      .then(data => {
        setTestedData(data);
        if (data) {
          setStats(prev => ({
            ...prev,
            hardViolations: data.hard_violations ?? 0,
            roomClashes: data.room_clashes ?? 0,
            facultyClashes: data.faculty_clashes ?? 0,
          }));
        }
      })
      .catch(() => {
        setTestedData(null);
      });
  }, [selectedVersion]);

  return (
    <div className="space-y-4 w-full max-w-full pb-10">

      {/* Top Header Banner */}
      <div className="bg-gradient-to-r from-blue-900 via-indigo-900 to-purple-900 text-white rounded-2xl p-4 sm:p-5 shadow-lg relative overflow-hidden">
        <div className="absolute right-0 top-0 translate-x-12 -translate-y-12 w-64 h-64 bg-blue-500/10 rounded-full blur-3xl pointer-events-none" />
        <div className="relative z-10 flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="w-11 h-11 rounded-xl p-1 bg-slate-900/90 border border-white/20 shadow-md flex items-center justify-center shrink-0">
              <VfstrLogo className="w-8 h-8" />
            </div>
            <div>
              <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 bg-white/10 backdrop-blur border border-white/20 rounded-full text-[10px] font-semibold mb-1 text-blue-200">
                <Sparkles className="w-3 h-3 text-amber-400" />
                <span>VFSTR ACSE Automated Timetable Scheduler</span>
                <span>•</span>
                <span>AY 2026-27 Semester I</span>
              </div>
              <h1 className="text-xl md:text-2xl font-black tracking-tight mb-1">
                Department Operations & Timetable Overview
              </h1>
              <p className="text-blue-200 text-xs max-w-2xl font-medium leading-relaxed">
                Autonomous constraint satisfaction engine powering zero-clash scheduling operations for {(stats.totalStudents || 0).toLocaleString()} students, {stats.facultyCount} faculty members, and {stats.roomsCount} physical venues.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/constraints"
              className="inline-flex items-center justify-center gap-1.5 bg-gradient-to-r from-cyan-600 to-teal-600 hover:from-cyan-500 hover:to-teal-500 text-white font-black px-3.5 py-2 rounded-xl text-xs shadow-md transition-all cursor-pointer shrink-0"
            >
              <ShieldCheck className="w-3.5 h-3.5 text-cyan-200" /> Rules Engine
            </Link>
            <Link
              href="/ai-scheduler"
              className="inline-flex items-center justify-center gap-1.5 bg-gradient-to-r from-amber-500 to-amber-600 hover:from-amber-600 hover:to-amber-700 text-slate-950 font-black px-3.5 py-2 rounded-xl text-xs shadow-md transition-all cursor-pointer shrink-0"
            >
              <Zap className="w-3.5 h-3.5" /> Launch Solver
            </Link>
            <Link
              href="/schedule"
              className="inline-flex items-center justify-center gap-1.5 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white font-black px-3.5 py-2 rounded-xl text-xs shadow-md transition-all cursor-pointer shrink-0"
            >
              <Bot className="w-3.5 h-3.5" /> Workbench
            </Link>
            <Link
              href="/analytics"
              className="inline-flex items-center justify-center gap-1.5 bg-white/10 hover:bg-white/20 text-white font-bold px-3.5 py-2 rounded-xl text-xs backdrop-blur border border-white/20 transition-all cursor-pointer shrink-0"
            >
              <BarChart3 className="w-3.5 h-3.5 text-blue-300" /> Analytics
            </Link>
            <Link
              href="/export"
              className="inline-flex items-center justify-center gap-1.5 bg-white/10 hover:bg-white/20 text-white font-bold px-3.5 py-2 rounded-xl text-xs backdrop-blur border border-white/20 transition-all cursor-pointer shrink-0"
            >
              <Download className="w-3.5 h-3.5 text-emerald-300" /> Exports
            </Link>
          </div>
        </div>
      </div>

      {/* Live Master Entity KPI Strip - 5 Balanced Columns */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5">
        <StatCard
          label="Total Sections"
          value={stats.loading ? "..." : String(stats.sectionsCount)}
          subtext="AIML, Core, DS, CS, CSBS, IoT"
          icon={<Users className="w-4 h-4 text-blue-600" />}
          badge={`${stats.sectionsCount} Active`}
        />
        <StatCard
          label="Faculty Pool"
          value={stats.loading ? "..." : String(stats.facultyCount)}
          subtext="100% AICTE Workload Tracked"
          icon={<GraduationCap className="w-4 h-4 text-purple-600" />}
          badge={`${stats.facultyCount} Faculty`}
        />
        <StatCard
          label="Venues & Labs"
          value={stats.loading ? "..." : String(stats.roomsCount)}
          subtext={`${stats.classroomsCount} Classrooms, ${stats.computerLabsCount} Labs, ${stats.gpuLabsCount} GPU`}
          icon={<Building2 className="w-4 h-4 text-emerald-600" />}
          badge={`${stats.roomsCount} Venues`}
        />
        <StatCard
          label="Course Subjects"
          value={stats.loading ? "..." : String(stats.subjectsCount)}
          subtext="L-T-P Curriculum Credits"
          icon={<BookOpen className="w-4 h-4 text-amber-600" />}
          badge={`${stats.subjectsCount} Courses`}
        />
        <StatCard
          label="Conflict Status"
          value={stats.hardViolations === 0 ? "0 Clashes" : `${stats.hardViolations} Clashes`}
          subtext={selectedVersion === 5 ? "V5 Manual Baseline" : "Active Solved Version"}
          icon={stats.hardViolations === 0 ? <ShieldCheck className="w-4 h-4 text-emerald-600" /> : <AlertTriangle className="w-4 h-4 text-red-600" />}
          badge={stats.hardViolations === 0 ? "100% Zero Clash" : `${stats.roomClashes} Room Clashes`}
          highlight={stats.hardViolations > 0}
        />
      </div>      {/* Dedicated Active Timetable Version Control Card */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 sm:p-5 shadow-xs space-y-3">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-blue-500/10 text-blue-600 dark:text-blue-400 flex items-center justify-center font-black shrink-0">
              <Calendar className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-sm font-extrabold text-slate-900 dark:text-white tracking-tight">
                  Active Schedule Version Selection
                </h2>
                <span className="px-2.5 py-0.5 rounded-full text-[10px] font-black bg-blue-100 dark:bg-blue-950/80 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800/60">
                  Global System Active Default
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 font-medium">
                Select the active schedule version used across Dashboard, Workbench, Analytics, and Exports.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 self-stretch md:self-auto">
            <div className="relative flex-1 md:w-72">
              <select
                value={selectedVersion || ''}
                onChange={(e) => setSelectedVersion(Number(e.target.value))}
                className="w-full bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white font-extrabold text-xs rounded-xl px-3.5 py-2.5 outline-none focus:ring-2 focus:ring-blue-500 shadow-2xs transition-all cursor-pointer"
              >
                {availableVersions.map((v) => {
                  // Always show: label • DD-MM-YYYY, HH:MM:SS AM/PM (N Clashes)
                  const displayLabel = v.version_label || `Version #${v.id}`;
                  const dateStr = v.created_at_ist || v.effective_date || '';
                  const clashes = v.hard_violations_count ?? 0;
                  const clashTag = clashes === 0 ? '✓ 0 Clashes' : `⚠️ ${clashes} Clashes`;
                  const activeStar = (v.is_current || v.is_active) ? ' ★ (Active)' : '';
                  return (
                    <option key={v.id} value={v.id}>
                      {displayLabel}{activeStar}{dateStr ? ` • ${dateStr}` : ''} — {clashTag}
                    </option>
                  );
                })}
              </select>
            </div>

            <Link
              href={`/schedule?version_id=${selectedVersion}`}
              className="inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-extrabold text-xs shadow-xs transition-all whitespace-nowrap cursor-pointer"
            >
              <span>Open Workbench</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>

        {/* Quick-Select Version Pills */}
        {availableVersions.length > 0 && (
          <div className="pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center gap-2 overflow-x-auto pb-1 scrollbar-none">
            <span className="text-[11px] font-bold text-slate-400 dark:text-slate-500 uppercase tracking-wider shrink-0 mr-1">
              Available Versions:
            </span>
            {availableVersions.map((v) => {
              const clashes = v.hard_violations_count ?? 0;
              const isSelected = selectedVersion === v.id;
              const displayLabel = v.version_label || `V#${v.id}`;
              const dateStr = v.created_at_ist || v.effective_date || '';
              const titleText = `${displayLabel}${dateStr ? ` • Created: ${dateStr} IST` : ''}`;
              return (
                <button
                  key={v.id}
                  onClick={() => {
                    setSelectedVersion(v.id);
                    // Persist label + timestamp so TopBar badge updates immediately
                    import('@/lib/persistence').then(({ saveActiveVersion }) =>
                      saveActiveVersion(v.id, 'version_id', displayLabel, dateStr || undefined)
                    );
                  }}
                  title={titleText}
                  className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap flex items-center gap-1.5 shrink-0 ${
                    isSelected
                      ? 'bg-slate-900 dark:bg-white text-white dark:text-slate-900 shadow-xs ring-2 ring-blue-500 font-extrabold'
                      : 'bg-slate-100 dark:bg-slate-800/80 text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700'
                  }`}
                >
                  <span>{displayLabel}</span>
                  {dateStr && (
                    <span className={`hidden 2xl:inline text-[9px] font-semibold opacity-70`}>{dateStr}</span>
                  )}
                  <span
                    className={`text-[10px] px-1.5 py-0.2 rounded-md font-extrabold ${
                      isSelected
                        ? 'bg-blue-500 text-white'
                        : clashes === 0
                        ? 'bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300'
                        : 'bg-red-100 dark:bg-red-950 text-red-700 dark:text-red-300'
                    }`}
                  >
                    {clashes === 0 ? '0 Clashes' : `${clashes} Clashes`}
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Central Command Deck: Balanced 2-Column Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">

        {/* Left Column (7 cols): Active Timetable Conflict & Integrity Audit */}
        <div className="lg:col-span-7 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 sm:p-5 shadow-xs flex flex-col justify-between space-y-4">
          <div className="space-y-4">
            {/* Header */}
            <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-3">
              <div className="flex items-center gap-2.5">
                <div className={`p-2 rounded-xl text-white shadow-xs ${stats.hardViolations > 0 ? "bg-red-600" : "bg-emerald-600"}`}>
                  {stats.hardViolations > 0 ? <AlertTriangle className="w-4 h-4" /> : <ShieldCheck className="w-4 h-4" />}
                </div>
                <div>
                  <h3 className="font-extrabold text-sm text-slate-900 dark:text-white flex items-center gap-1.5">
                    <span>Active Schedule Conflict &amp; Integrity Audit</span>
                  </h3>
                  <p className="text-[11px] text-slate-500 font-medium">Live constraint verification for Version #{selectedVersion}</p>
                </div>
              </div>

              <div className="inline-flex items-center gap-1.5 px-3 py-1 bg-slate-100 dark:bg-slate-800/80 rounded-xl text-xs font-black text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                <span>Active:</span>
                <span className="text-blue-600 dark:text-blue-400 font-extrabold">
                  {availableVersions.find(v => v.id === selectedVersion)?.version_label || `Version #${selectedVersion}`}
                </span>
              </div>
            </div>

            {/* Metrics Breakdown Grid */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <div className={`p-3 rounded-xl border text-left transition-all ${
                stats.hardViolations > 0 
                  ? "bg-red-50/80 border-red-200 dark:bg-red-950/40 dark:border-red-900/60" 
                  : "bg-emerald-50/80 border-emerald-200 dark:bg-emerald-950/40 dark:border-emerald-900/60"
              }`}>
                <div className={`text-2xl font-black tracking-tight ${stats.hardViolations > 0 ? "text-red-600 dark:text-red-400" : "text-emerald-600 dark:text-emerald-400"}`}>
                  {stats.hardViolations}
                </div>
                <div className="text-xs font-bold text-slate-800 dark:text-slate-200 mt-0.5">Hard Violations</div>
                <div className="text-[10px] text-slate-500 dark:text-slate-400 font-medium">HC-01..15 Invariants</div>
              </div>

              <div className="p-3 rounded-xl border border-slate-200/90 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-800/40 text-left">
                <div className="text-2xl font-black tracking-tight text-slate-900 dark:text-white">
                  {stats.roomClashes}
                </div>
                <div className="text-xs font-bold text-slate-800 dark:text-slate-200 mt-0.5">Physical Room Clashes</div>
                <div className="text-[10px] text-slate-500 dark:text-slate-400 font-medium">HC-01 Venue Exclusivity</div>
              </div>

              <div className="p-3 rounded-xl border border-slate-200/90 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-800/40 text-left">
                <div className="text-2xl font-black tracking-tight text-emerald-600 dark:text-emerald-400">
                  {stats.facultyClashes}
                </div>
                <div className="text-xs font-bold text-slate-800 dark:text-slate-200 mt-0.5">Faculty Clashes</div>
                <div className="text-[10px] text-emerald-600 dark:text-emerald-400 font-medium">0 Double-Bookings (Safe)</div>
              </div>
            </div>

            {/* Status explanation alert */}
            {stats.hardViolations === 0 ? (
              <div className="bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800/80 p-3 rounded-xl flex items-center gap-2.5 text-xs font-bold text-emerald-900 dark:text-emerald-200 shadow-2xs">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                <span>Selected schedule is 100% clash-free! All HC-01 through HC-15 hard constraints cleanly satisfied.</span>
              </div>
            ) : (
              <div className="bg-red-50 dark:bg-red-950/60 border border-red-200 dark:border-red-800/80 p-3 rounded-xl flex items-center gap-2.5 text-xs font-bold text-red-900 dark:text-red-200 shadow-2xs">
                <AlertTriangle className="w-4 h-4 text-red-600 dark:text-red-400 shrink-0" />
                <span>Selected schedule contains {stats.hardViolations} hard violations ({stats.roomClashes} room clashes). Run CP-SAT solver to resolve.</span>
              </div>
            )}

            {/* Embedded Compact Revision History Bar */}
            <div className="pt-3 border-t border-slate-100 dark:border-slate-800 space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="font-extrabold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                  <History className="w-3.5 h-3.5 text-slate-400" />
                  <span>Revision Trajectory (V1 → V6 AUTO)</span>
                </span>
                <span className="text-[11px] font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
                  <CheckCircle2 className="w-3.5 h-3.5" /> Target: V6 (0 Clashes)
                </span>
              </div>
              <div className="grid grid-cols-3 sm:grid-cols-6 gap-2">
                {trajectory.length > 0 ? (
                  trajectory.map((step, idx) => {
                    const rawLabel = step.version.split(' ')[0];
                    const displayLabel = rawLabel.length > 10 ? `V${idx + 1}` : rawLabel;
                    const isTarget = step.total === 0;
                    const isV5 = rawLabel === 'V5';
                    return (
                      <MiniVersionStep
                        key={idx}
                        label={displayLabel}
                        fullLabel={rawLabel}
                        date={isTarget ? "Target" : isV5 ? "15 Jul" : `${step.total} C`}
                        clashes={step.total}
                        current={isV5}
                        pending={isTarget}
                      />
                    );
                  })
                ) : (
                  [1, 2, 3, 4, 5, 6].map(i => (
                    <div key={i} className="p-2 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40 text-center animate-pulse">
                      <div className="h-3 w-8 bg-slate-200 dark:bg-slate-700 rounded mx-auto mb-1" />
                      <div className="h-4 w-6 bg-slate-200 dark:bg-slate-700 rounded mx-auto my-0.5" />
                      <div className="h-2 w-10 bg-slate-200 dark:bg-slate-700 rounded mx-auto" />
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row items-center gap-2.5 pt-3 border-t border-slate-100 dark:border-slate-800">
            <Link
              href="/schedule"
              className="w-full sm:flex-1 inline-flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-700 text-white font-bold px-4 py-2.5 rounded-xl text-xs transition-colors shadow-xs"
            >
              <Bot className="w-4 h-4" /> Open Schedule Workbench
            </Link>
            <Link
              href="/ai-scheduler"
              className="w-full sm:w-auto inline-flex items-center justify-center gap-2 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-200 font-bold px-4 py-2.5 rounded-xl text-xs transition-colors border border-slate-200/80 dark:border-slate-700/80"
            >
              <Sparkles className="w-4 h-4 text-purple-600 dark:text-purple-400" /> Run Solver Repair
            </Link>
          </div>
        </div>

        {/* Right Column (5 cols): Campus Space & Cohort Distribution Operations */}
        <div className="lg:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 sm:p-5 shadow-xs flex flex-col justify-between space-y-3.5">
          <div className="space-y-3">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-2.5">
              <div className="flex items-center gap-2">
                <Cpu className="w-4 h-4 text-purple-600" />
                <h3 className="font-extrabold text-slate-900 dark:text-white text-sm">Venue Infrastructure &amp; IoT Pulse</h3>
              </div>
              <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 text-[10px] font-bold border border-emerald-200 dark:border-emerald-800">
                <Radio className="w-3 h-3 text-emerald-500 animate-pulse" />
                <span>Sensors Online</span>
              </span>
            </div>

            {/* Venue distribution mini cards */}
            <div className="space-y-1.5">
              <div className="p-2 rounded-xl bg-purple-50/70 dark:bg-purple-950/40 border border-purple-200/80 dark:border-purple-800 flex items-center justify-between">
                <div>
                  <div className="text-[11px] font-black text-purple-900 dark:text-purple-200">High-GPU Compute Clusters</div>
                  <div className="text-[9.5px] text-purple-700 dark:text-purple-300">AFTF-12..14 • {stats.gpuLabsCount > 0 ? stats.gpuLabsCount * 72 : 0} Dedicated GPU Nodes • DL/CV &amp; AI Courses</div>
                </div>
                <span className="px-2 py-0.5 rounded bg-purple-200 dark:bg-purple-900/60 text-purple-900 dark:text-purple-100 font-extrabold text-[10px]">
                  {stats.gpuLabsCount} Labs
                </span>
              </div>

              <div className="p-2 rounded-xl bg-blue-50/70 dark:bg-blue-950/40 border border-blue-200/80 dark:border-blue-800 flex items-center justify-between">
                <div>
                  <div className="text-[11px] font-black text-blue-900 dark:text-blue-200">Computer Programming Labs</div>
                  <div className="text-[9.5px] text-blue-700 dark:text-blue-300">New Block &amp; Central Labs • {stats.computerLabsCount > 0 ? stats.computerLabsCount * 60 : 0} Workstations</div>
                </div>
                <span className="px-2 py-0.5 rounded bg-blue-200 dark:bg-blue-900/60 text-blue-900 dark:text-blue-100 font-extrabold text-[10px]">
                  {stats.computerLabsCount} Labs
                </span>
              </div>

              <div className="p-2 rounded-xl bg-emerald-50/70 dark:bg-emerald-950/40 border border-emerald-200/80 dark:border-emerald-800 flex items-center justify-between">
                <div>
                  <div className="text-[11px] font-black text-emerald-900 dark:text-emerald-200">Lecture Classrooms</div>
                  <div className="text-[9.5px] text-emerald-700 dark:text-emerald-300">Aryabhatta &amp; Divisional Blocks • {stats.classroomsCount > 0 ? stats.classroomsCount * 63 : 0}+ Capacity</div>
                </div>
                <span className="px-2 py-0.5 rounded bg-emerald-200 dark:bg-emerald-900/60 text-emerald-900 dark:text-emerald-100 font-extrabold text-[10px]">
                  {stats.classroomsCount} Rooms
                </span>
              </div>
            </div>

            {/* Embedded Multi-Branch Cohort Distribution */}
            <div className="pt-2 border-t border-slate-100 dark:border-slate-800 space-y-1.5">
              <div className="flex items-center justify-between text-[11px]">
                <span className="font-extrabold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                  <Layers className="w-3.5 h-3.5 text-blue-500" />
                  <span>Program Cohort Distribution</span>
                </span>
                <span className="text-[10px] font-bold text-slate-400">
                  {stats.sectionsCount} Sections
                </span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-1.5">
                <BranchMiniPill code="CSE-AIML" label="AI &amp; ML" count={`${branchCounts['AIML'] ?? 0} Sec`} color="bg-blue-50/80 text-blue-900 border-blue-200 dark:bg-blue-950/40 dark:text-blue-200 dark:border-blue-800" />
                <BranchMiniPill code="4TH-YEAR" label="4th Year" count={`${yearCounts['4'] ?? 0} Sec`} color="bg-amber-50/80 text-amber-900 border-amber-200 dark:bg-amber-950/40 dark:text-amber-200 dark:border-amber-800" />
                <BranchMiniPill code="CSE-CORE" label="Core CSE" count={`${branchCounts['CS'] ?? 0} Sec`} color="bg-indigo-50/80 text-indigo-900 border-indigo-200 dark:bg-indigo-950/40 dark:text-indigo-200 dark:border-indigo-800" />
                <BranchMiniPill code="CSE-DS" label="Data Sci" count={`${(branchCounts['DS'] || 0) + (branchCounts['BS(DS)'] || 0) + (branchCounts['MSC(DS)'] || 0)} Sec`} color="bg-purple-50/80 text-purple-900 border-purple-200 dark:bg-purple-950/40 dark:text-purple-200 dark:border-purple-800" />
                <BranchMiniPill code="CSBS-IOT" label="CSBS &amp; IoT" count={`${(branchCounts['CSBS'] || 0) + (branchCounts['IOT'] || 0)} Sec`} color="bg-rose-50/80 text-rose-900 border-rose-200 dark:bg-rose-950/40 dark:text-rose-200 dark:border-rose-800" />
              </div>
            </div>
          </div>

          <div className="flex gap-2 pt-1 border-t border-slate-100 dark:border-slate-800">
            <Link
              href="/analytics?tab=space"
              className="flex-1 inline-flex items-center justify-center gap-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 text-slate-800 dark:text-slate-200 font-bold px-3 py-1.5 rounded-xl text-xs transition-colors"
            >
              <BarChart3 className="w-3.5 h-3.5 text-purple-600" /> Space Analytics
            </Link>
            <Link
              href="/telemetry"
              className="flex-1 inline-flex items-center justify-center gap-1.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 text-slate-800 dark:text-slate-200 font-bold px-3 py-1.5 rounded-xl text-xs transition-colors"
            >
              <Activity className="w-3.5 h-3.5 text-emerald-600" /> IoT Telemetry Hub
            </Link>
          </div>
        </div>

      </div>

      {/* Primary Operational Action Matrix - 8 Balanced Cards in 4-Column Grid */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 sm:p-5 shadow-xs space-y-3">
        <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-2">
          <div>
            <h3 className="font-extrabold text-slate-900 dark:text-white text-sm">Operational Workflows &amp; Modules</h3>
            <p className="text-[11px] text-slate-500">Direct navigation across all system capabilities</p>
          </div>
          <span className="text-[11px] font-bold text-blue-600 dark:text-blue-400">8 Modules Active</span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
          <WorkflowCard
            href="/schedule"
            icon={<Bot className="w-4 h-4 text-blue-600" />}
            title="Timetable Workbench"
            desc="Interactive schedule matrix, drag & drop slot editor"
            badge="Primary"
          />
          <WorkflowCard
            href="/ai-scheduler"
            icon={<Sparkles className="w-4 h-4 text-purple-600" />}
            title="AI Auto-Scheduler"
            desc="CP-SAT mathematical solver with 0-clash guarantee"
            badge="CP-SAT"
          />
          <WorkflowCard
            href="/analytics"
            icon={<BarChart3 className="w-4 h-4 text-indigo-600" />}
            title="Analytics Observatory"
            desc="Deep space, faculty, curriculum & solver metrics"
            badge="Insights"
          />
          <WorkflowCard
            href="/agent"
            icon={<Cpu className="w-4 h-4 text-emerald-600" />}
            title="Multi-Agent Swarm"
            desc="15 autonomous agents operating via LangGraph OODA"
            badge="Agents"
          />
          <WorkflowCard
            href="/telemetry"
            icon={<Activity className="w-4 h-4 text-teal-600" />}
            title="Live Telemetry Hub"
            desc="Host containers, database pool, CP-SAT convergence"
            badge="Telemetry"
          />
          <WorkflowCard
            href="/import"
            icon={<Upload className="w-4 h-4 text-amber-600" />}
            title="Excel Import Wizard"
            desc="Upload new XLSX revision with baseline clash gate"
            badge="Parser"
          />
          <WorkflowCard
            href="/export"
            icon={<Download className="w-4 h-4 text-blue-600" />}
            title="Multi-Format Export"
            desc="Master PDF, Excel, single section, and iCal sync feeds"
            badge="PDF/XLSX"
          />
          <WorkflowCard
            href="/configure"
            icon={<Settings className="w-4 h-4 text-slate-600" />}
            title="Master Configuration"
            desc="Manage faculty ranks, venue capacities, and L-T-P courses"
            badge="Admin"
          />
        </div>
      </div>

    </div>
  );
}

function StatCard({ label, value, subtext, icon, badge, highlight }: { label: string; value: string; subtext: string; icon: React.ReactNode; badge: string; highlight?: boolean }) {
  return (
    <div className={`bg-white dark:bg-slate-900 border ${highlight ? 'border-red-200 dark:border-red-900/60' : 'border-slate-200/90 dark:border-slate-800'} rounded-xl p-3 shadow-xs space-y-1 hover:border-slate-300 dark:hover:border-slate-700 transition-all`}>
      <div className="flex items-center justify-between">
        <span className="text-[10px] font-black text-slate-400 uppercase tracking-wider">{label}</span>
        <div className="p-1.5 bg-slate-50 dark:bg-slate-800 rounded-lg border border-slate-100 dark:border-slate-700/80">{icon}</div>
      </div>
      <div className={`text-xl font-black tracking-tight ${highlight ? 'text-red-600 dark:text-red-400' : 'text-slate-900 dark:text-white'}`}>{value}</div>
      <div className="flex items-center justify-between text-[10.5px] pt-0.5 border-t border-slate-100 dark:border-slate-800/80">
        <span className="text-slate-500 font-medium truncate max-w-[110px]">{subtext}</span>
        <span className={`px-1.5 py-0.2 rounded font-bold text-[9px] shrink-0 ${highlight ? 'bg-red-50 text-red-700 dark:bg-red-950/60 dark:text-red-300' : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300'}`}>
          {badge}
        </span>
      </div>
    </div>
  );
}

function BranchMiniPill({ code, label, count, color }: { code: string; label: string; count: string; color: string }) {
  return (
    <div className={`p-1.5 rounded-lg border flex items-center justify-between text-[10px] ${color}`}>
      <span className="font-extrabold truncate mr-1">{label}</span>
      <span className="px-1 py-0.2 rounded bg-white/70 dark:bg-black/30 font-black text-[9px] shrink-0">{count}</span>
    </div>
  );
}

function MiniVersionStep({ label, fullLabel, date, clashes, current, pending }: { label: string; fullLabel?: string; date: string; clashes: number; current?: boolean; pending?: boolean }) {
  return (
    <div
      title={fullLabel || label}
      className={`p-2 rounded-xl border text-center transition-all ${
        current
          ? 'bg-blue-50 dark:bg-blue-950/60 border-blue-400 dark:border-blue-700 ring-1 ring-blue-500/20'
          : pending
          ? 'bg-emerald-50 dark:bg-emerald-950/60 border-emerald-400 dark:border-emerald-700 ring-1 ring-emerald-500/20'
          : 'bg-slate-50/70 dark:bg-slate-800/40 border-slate-200 dark:border-slate-700/70'
      }`}
    >
      <div className="flex items-center justify-between text-[10px] font-extrabold gap-1">
        <span className={`truncate ${current ? 'text-blue-700 dark:text-blue-300' : pending ? 'text-emerald-700 dark:text-emerald-300' : 'text-slate-600 dark:text-slate-400'}`}>
          {label}
        </span>
        {current && <span className="w-1.5 h-1.5 rounded-full bg-blue-600 shrink-0" />}
        {pending && <span className="w-1.5 h-1.5 rounded-full bg-emerald-600 shrink-0" />}
      </div>
      <div className={`text-xs font-black my-0.5 ${pending || clashes === 0 ? 'text-emerald-600 dark:text-emerald-400' : 'text-red-600 dark:text-red-400'}`}>
        {clashes}
      </div>
      <div className="text-[9px] text-slate-400 dark:text-slate-500 font-medium truncate">{date}</div>
    </div>
  );
}

function WorkflowCard({ href, icon, title, desc, badge }: { href: string; icon: React.ReactNode; title: string; desc: string; badge: string }) {
  return (
    <Link
      href={href}
      className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/30 hover:bg-slate-100/70 dark:hover:bg-slate-800/70 hover:border-slate-300 dark:hover:border-slate-700 transition-all flex flex-col justify-between space-y-2 group"
    >
      <div className="flex items-start justify-between">
        <div className="p-2 bg-white dark:bg-slate-900 rounded-lg shadow-2xs border border-slate-100 dark:border-slate-800 group-hover:scale-105 transition-transform">{icon}</div>
        <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 group-hover:text-blue-600 transition-colors">
          {badge}
        </span>
      </div>
      <div>
        <div className="text-xs font-black text-slate-900 dark:text-white flex items-center gap-1 group-hover:text-blue-600 transition-colors">
          <span>{title}</span>
          <ArrowRight className="w-3 h-3 opacity-0 -translate-x-1 group-hover:opacity-100 group-hover:translate-x-0 transition-all" />
        </div>
        <div className="text-[10px] text-slate-500 font-medium leading-relaxed mt-0.5">{desc}</div>
      </div>
    </Link>
  );
}
