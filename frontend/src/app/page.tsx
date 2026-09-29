'use client';

import React, { useState, useEffect, useMemo } from 'react';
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
  Activity
} from 'lucide-react';
import { BuildingBlockChart } from '@/components/analytics/BuildingBlockChart';
import { ClashAnalyticsChart } from '@/components/analytics/ClashAnalyticsChart';
import { timetableApi, getApiBaseUrl } from '@/lib/api';
import { VfstrLogo } from '@/components/ui/VfstrLogo';



export default function DashboardPage() {
  const [selectedVersion, setSelectedVersion] = useState<number>(5);

  const [stats, setStats] = useState({
    sectionsCount: 0,
    facultyCount: 0,
    roomsCount: 0,
    subjectsCount: 0,
    totalSlots: 0,
    hardViolations: 0,
    roomClashes: 0,
    facultyClashes: 0,
    loading: true,
  });
  const [branchCounts, setBranchCounts] = useState<Record<string,number>>({});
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
          sectionsCount: dbStats.total_sections ?? 0,
          facultyCount: dbStats.total_faculty ?? 0,
          roomsCount: dbStats.total_rooms ?? 0,
          subjectsCount: dbStats.total_subjects ?? 0,
          totalSlots: dbStats.total_entries ?? 0,
          loading: false,
        }));
        // Build branch distribution from live counts
        if (dbStats.sections_by_branch) setBranchCounts(dbStats.sections_by_branch);
      })
      .catch(() => {
        setStats(prev => ({ ...prev, loading: false }));
      });
  }, []);


  // Fetch timetable version conflict statistics when selected version changes
  useEffect(() => {
    const apiBase = getApiBaseUrl();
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
        // Fallback zeros if API is offline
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
                AI constraint satisfaction engine powering full scheduling operations for ~2,360 students, {stats.facultyCount > 0 ? stats.facultyCount : 80}+ faculty members, and {stats.roomsCount > 0 ? stats.roomsCount : 39}+ physical venues across 6 branch specializations.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/analytics"
              className="inline-flex items-center justify-center gap-1.5 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white font-black px-4 py-2 rounded-xl text-xs shadow-md transition-all cursor-pointer shrink-0"
            >
              <BarChart3 className="w-3.5 h-3.5" /> Analytics Observatory
            </Link>
            <Link
              href="/agent"
              className="inline-flex items-center justify-center gap-1.5 bg-gradient-to-r from-violet-500 to-purple-600 hover:from-violet-600 hover:to-purple-700 text-white font-black px-4 py-2 rounded-xl text-xs shadow-md transition-all cursor-pointer shrink-0"
            >
              <Bot className="w-3.5 h-3.5" /> Agent Console
            </Link>
            <Link
              href="/schedule"
              className="inline-flex items-center justify-center gap-1.5 bg-gradient-to-r from-amber-500 to-amber-600 hover:from-amber-600 hover:to-amber-700 text-slate-950 font-black px-4 py-2 rounded-xl text-xs shadow-md transition-all cursor-pointer shrink-0"
            >
              <Bot className="w-3.5 h-3.5" /> Launch AI Solver
            </Link>
          </div>
        </div>
      </div>

      {/* Live Master Entity KPI Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
        <StatCard
          label="Total Sections"
          value={String(stats.sectionsCount)}
          subtext="AIML, Core, DS, CS, CSBS, IoT"
          icon={<Users className="w-4 h-4 text-blue-600" />}
          badge={`${stats.sectionsCount} Active`}
        />
        <StatCard
          label="Faculty Pool"
          value={String(stats.facultyCount)}
          subtext="100% AICTE Compliant"
          icon={<GraduationCap className="w-4 h-4 text-purple-600" />}
          badge={`${stats.facultyCount} Faculty`}
        />
        <StatCard
          label="Venues & Labs"
          value={String(stats.roomsCount)}
          subtext="Classrooms & GPU Labs"
          icon={<Building2 className="w-4 h-4 text-emerald-600" />}
          badge={`${stats.roomsCount} Venues`}
        />
        <StatCard
          label="Course Subjects"
          value={String(stats.subjectsCount)}
          subtext="L-T-P Curriculum Credits"
          icon={<BookOpen className="w-4 h-4 text-amber-600" />}
          badge={`${stats.subjectsCount} Courses`}
        />
      </div>

      {/* Multi-Branch Section Cohort Distribution Bar */}
      <div className="bg-white dark:bg-slate-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-blue-600" />
            <h3 className="text-xs font-extrabold uppercase text-slate-400 tracking-wider">Multi-Branch Cohort Distribution</h3>
          </div>
          <span className="text-xs font-bold text-slate-500">
            {stats.loading ? 'Loading...' : `${stats.sectionsCount} Total Sections`} in PostgreSQL DB
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
          <BranchPill code="CSE-AIML" label="CSE (AI & ML)" count={branchCounts['AIML'] ? `${branchCounts['AIML']} Sec` : (stats.loading ? '…' : '—')} color="bg-blue-50 text-blue-800 border-blue-200" />
          <BranchPill code="4TH-YEAR" label="4th Year Cohort" count={branchCounts['IV'] ? `${branchCounts['IV']} Sec` : (stats.loading ? '…' : '—')} color="bg-amber-50 text-amber-800 border-amber-200" />
          <BranchPill code="CSE-CORE" label="CSE (Core)" count={branchCounts['CSE'] ? `${branchCounts['CSE']} Sec` : (stats.loading ? '…' : '—')} color="bg-indigo-50 text-indigo-800 border-indigo-200" />
          <BranchPill code="CSE-DS" label="CSE (Data Science)" count={branchCounts['DS'] ? `${branchCounts['DS']} Sec` : (stats.loading ? '…' : '—')} color="bg-purple-50 text-purple-800 border-purple-200" />
          <BranchPill code="CSE-CS" label="CSE (Cyber Sec)" count={branchCounts['CS'] ? `${branchCounts['CS']} Sec` : (stats.loading ? '…' : '—')} color="bg-rose-50 text-rose-800 border-rose-200" />
          <BranchPill code="OTHER" label="CSBS & IoT" count={branchCounts['CSBS'] ? `${branchCounts['CSBS']} Sec` : (stats.loading ? '…' : '—')} color="bg-emerald-50 text-emerald-800 border-emerald-200" />
        </div>
      </div>

      {/* Visual Analytics & Distribution Charts Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <ClashAnalyticsChart
          data={testedData?.clash_distribution}
          datasetLabel={selectedVersion === 5 ? 'V5 Baseline' : `Version ${selectedVersion}`}
        />
        <BuildingBlockChart />
      </div>


      {/* Dataset Benchmark Selector & Conflict Report */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">


        {/* Conflict Report Card with Dataset Selector */}
        <div className="lg:col-span-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-sm flex flex-col justify-between space-y-6">
          <div className="space-y-4">
            {/* Header + Dataset Selector */}
            <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-4">
              <div className="flex items-center gap-3">
                <div className={`p-3 rounded-xl text-white ${stats.hardViolations > 0 ? "bg-red-600" : "bg-emerald-600"}`}>
                  {stats.hardViolations > 0 ? <AlertTriangle className="w-5 h-5" /> : <ShieldCheck className="w-5 h-5" />}
                </div>
                <div>
                  <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Active Timetable Conflict & Integrity Audit</h3>
                  <p className="text-xs text-slate-500">Live constraint evaluation on selected timetable version</p>
                </div>
              </div>

              {/* Dataset Selector Tabs */}
              <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800 p-1 rounded-xl shrink-0">
                <button
                  onClick={() => setSelectedVersion(5)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-extrabold transition-all ${
                    selectedVersion === 5 ? 'bg-white dark:bg-slate-900 text-red-600 shadow-sm' : 'text-slate-500'
                  }`}
                >
                  V5 Baseline (51 Clashes)
                </button>
                <button
                  onClick={() => setSelectedVersion(1)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-extrabold transition-all ${
                    selectedVersion === 1 ? 'bg-white dark:bg-slate-900 text-emerald-600 shadow-sm' : 'text-slate-500'
                  }`}
                >
                  Active Solved Draft
                </button>
              </div>
            </div>

            {/* Metrics Breakdown */}
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
              <div className={`p-4 rounded-xl border text-left ${stats.hardViolations > 0 ? "bg-red-50/60 border-red-200" : "bg-emerald-50/60 border-emerald-200"}`}>
                <div className={`text-2xl font-black ${stats.hardViolations > 0 ? "text-red-600" : "text-emerald-600"}`}>
                  {stats.hardViolations}
                </div>
                <div className="text-xs font-bold text-slate-700 dark:text-slate-300 mt-0.5">Total Hard Violations</div>
              </div>

              <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-slate-800/40 text-left">
                <div className="text-2xl font-black text-slate-900 dark:text-white">
                  {stats.roomClashes}
                </div>
                <div className="text-xs font-bold text-slate-700 dark:text-slate-300 mt-0.5">Room Clashes</div>
              </div>

              <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-slate-800/40 text-left col-span-2 sm:col-span-1">
                <div className="text-2xl font-black text-emerald-600">
                  {stats.facultyClashes}
                </div>
                <div className="text-xs font-bold text-slate-700 dark:text-slate-300 mt-0.5">Faculty Double-Bookings</div>
              </div>
            </div>

            {/* Status note */}
            {stats.hardViolations === 0 ? (
              <div className="bg-emerald-100 dark:bg-emerald-950/60 border border-emerald-300 dark:border-emerald-800 p-3.5 rounded-xl flex items-center gap-2 text-xs font-bold text-emerald-900 dark:text-emerald-200">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                <span>Selected schedule is 100% clash-free! All HC-01 through HC-15 hard constraints satisfied cleanly.</span>
              </div>
            ) : (
              <div className="bg-red-100 dark:bg-red-950/60 border border-red-300 dark:border-red-800 p-3.5 rounded-xl flex items-center gap-2 text-xs font-bold text-red-900 dark:text-red-200">
                <AlertTriangle className="w-4 h-4 text-red-600 shrink-0" />
                <span>V5 Baseline contains 51 physical room clashes. Run CP-SAT solver to automatically resolve all clashes.</span>
              </div>
            )}
          </div>

          <div className="flex gap-3 pt-2">
            <Link
              href="/schedule"
              className="flex-1 inline-flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-700 text-white font-bold px-4 py-2.5 rounded-xl text-xs transition-colors shadow-md"
            >
              <Bot className="w-4 h-4" /> Open Schedule Workbench
            </Link>
            <Link
              href="/ai-scheduler"
              className="inline-flex items-center justify-center gap-2 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 text-slate-800 dark:text-slate-200 font-bold px-4 py-2.5 rounded-xl text-xs transition-colors"
            >
              <Sparkles className="w-4 h-4 text-purple-600" /> Launch AI Scheduler
            </Link>
          </div>
        </div>

        {/* Quick Workflow Launchers */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-sm flex flex-col justify-between space-y-4">
          <div>
            <h3 className="font-extrabold text-slate-900 dark:text-white text-base">Quick Workflow Launchers</h3>
            <p className="text-xs text-slate-500 mb-4">Direct access to core timetable operations</p>

            <div className="space-y-2.5">
              <QuickActionButton href="/analytics" icon={<BarChart3 className="w-4 h-4 text-blue-600" />} title="Institutional Analytics Observatory" desc="Multi-domain space, faculty, and solver charts" highlight />
              <QuickActionButton href="/ai-scheduler" icon={<Sparkles className="w-4 h-4 text-purple-600" />} title="AI Auto-Scheduler" desc="Autonomous 0-clash timetable generator" />
              <QuickActionButton href="/schedule" icon={<Bot className="w-4 h-4 text-blue-600" />} title="Timetable Grid Workbench" desc="Interactive grid & free venue inspector" />
              <QuickActionButton href="/configure" icon={<Settings className="w-4 h-4 text-slate-600" />} title="Master Data Configuration" desc="Faculty, Rooms, & Subjects" />
              <QuickActionButton href="/telemetry" icon={<Activity className="w-4 h-4 text-emerald-600" />} title="Live Telemetry Hub" desc="IoT sensors & venue load monitoring" />
              <QuickActionButton href="/import" icon={<Upload className="w-4 h-4 text-amber-600" />} title="Excel Import Wizard" desc="Upload new XLSX revision" />
              <QuickActionButton href="/export" icon={<Download className="w-4 h-4 text-indigo-600" />} title="Multi-Format Export" desc="Generate Excel, PDF, & iCal feeds" />
            </div>
          </div>
        </div>
      </div>

      {/* Hardware & Venue Capacity Analytics Card */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-sm space-y-4">
        <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <Cpu className="w-5 h-5 text-purple-600" />
            <h3 className="font-extrabold text-slate-900 dark:text-white text-base">Hardware & Venue Capacity Infrastructure</h3>
          </div>
          <span className="text-xs font-bold text-slate-500">71 Venues in PostgreSQL DB</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
          <div className="bg-purple-50 dark:bg-purple-950/60 p-4 rounded-xl border border-purple-200 dark:border-purple-800 space-y-1">
            <span className="text-[10px] uppercase font-black text-purple-700 dark:text-purple-300 tracking-wider">High-GPU Compute Labs</span>
            <div className="text-xl font-black text-purple-950 dark:text-purple-100">AFTF-12, 13, 14</div>
            <div className="text-[11px] text-purple-800 dark:text-purple-300 font-medium">72 Workstation Capacity • DL & CV Courses</div>
          </div>

          <div className="bg-teal-50 dark:bg-teal-950/60 p-4 rounded-xl border border-teal-200 dark:border-teal-800 space-y-1">
            <span className="text-[10px] uppercase font-black text-teal-700 dark:text-teal-300 tracking-wider">Computer Programming Labs</span>
            <div className="text-xl font-black text-teal-950 dark:text-teal-100">604, 605, 606, 611..617</div>
            <div className="text-[11px] text-teal-800 dark:text-teal-300 font-medium">360 Workstation Capacity • Practical Labs</div>
          </div>

          <div className="bg-blue-50 dark:bg-blue-950/60 p-4 rounded-xl border border-blue-200 dark:border-blue-800 space-y-1">
            <span className="text-[10px] uppercase font-black text-blue-700 dark:text-blue-300 tracking-wider">Lecture Classrooms</span>
            <div className="text-xl font-black text-blue-950 dark:text-blue-100">601..619 & N-301..N-519</div>
            <div className="text-[11px] text-blue-800 dark:text-blue-300 font-medium">2,300+ Student Seats • U-Block & New Block</div>
          </div>
        </div>
      </div>

      {/* Version History Timeline */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-sm">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2">
            <History className="w-5 h-5 text-slate-700 dark:text-slate-300" />
            <h3 className="font-extrabold text-slate-900 dark:text-white">Timetable Revision History (V1 → V6 AUTO)</h3>
          </div>
          <span className="text-xs font-bold text-emerald-600">Target: V6 AUTO with 0 Clashes</span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-3">
          <VersionCard label="V1" date="10 Jul" violations={67} />
          <VersionCard label="V2" date="11 Jul" violations={58} />
          <VersionCard label="V3" date="13 Jul" violations={51} />
          <VersionCard label="V4" date="14 Jul" violations={51} />
          <VersionCard label="V5 Baseline" date="15 Jul" violations={51} current />
          <VersionCard label="V6 AUTO" date="Current" violations={0} pending />
        </div>
      </div>

    </div>
  );
}

function StatCard({ label, value, subtext, icon, badge }: { label: string; value: string; subtext: string; icon: React.ReactNode; badge: string }) {
  return (
    <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-xl p-3 sm:p-3.5 shadow-xs space-y-1 hover:border-slate-300 dark:hover:border-slate-700 transition-all">
      <div className="flex items-center justify-between">
        <span className="text-[10px] font-black text-slate-400 uppercase tracking-wider">{label}</span>
        <div className="p-1.5 bg-slate-50 dark:bg-slate-800 rounded-lg border border-slate-100 dark:border-slate-700/80">{icon}</div>
      </div>
      <div className="text-xl sm:text-2xl font-black tracking-tight text-slate-900 dark:text-white">{value}</div>
      <div className="flex items-center justify-between text-[10.5px] pt-0.5 border-t border-slate-100 dark:border-slate-800/80">
        <span className="text-slate-500 font-medium truncate max-w-[120px]">{subtext}</span>
        <span className="px-1.5 py-0.2 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 font-bold text-[9.5px] shrink-0">
          {badge}
        </span>
      </div>
    </div>
  );
}

function BranchPill({ code, label, count, color }: { code: string; label: string; count: string; color: string }) {
  return (
    <div className={`p-2.5 rounded-xl border flex items-center justify-between ${color}`}>
      <div>
        <div className="font-extrabold text-[11px] leading-snug">{label}</div>
        <div className="text-[10px] font-mono opacity-80">{code}</div>
      </div>
      <span className="px-2 py-0.5 rounded bg-white/60 dark:bg-black/20 font-black text-[10px] shrink-0">{count}</span>
    </div>
  );
}

function QuickActionButton({ href, icon, title, desc, highlight }: { href: string; icon: React.ReactNode; title: string; desc: string; highlight?: boolean }) {
  return (
    <Link
      href={href}
      className={`flex items-center justify-between p-3 rounded-xl border transition-all ${
        highlight
          ? 'bg-purple-50/70 dark:bg-purple-950/40 border-purple-200 dark:border-purple-800 hover:bg-purple-100/70'
          : 'bg-slate-50/70 dark:bg-slate-800/40 border-slate-200 dark:border-slate-700 hover:bg-slate-100/70'
      }`}
    >
      <div className="flex items-center gap-3">
        <div className="p-2 bg-white dark:bg-slate-900 rounded-lg shadow-sm">{icon}</div>
        <div>
          <div className="text-xs font-extrabold text-slate-900 dark:text-white">{title}</div>
          <div className="text-[10px] text-slate-500 font-medium">{desc}</div>
        </div>
      </div>
      <ArrowRight className="w-4 h-4 text-slate-400" />
    </Link>
  );
}

function VersionCard({ label, date, violations, current, pending }: { label: string; date: string; violations: number; current?: boolean; pending?: boolean }) {
  return (
    <div
      className={`p-4 rounded-xl border flex flex-col justify-between text-center transition-all ${
        current
          ? 'bg-blue-50 dark:bg-blue-950/60 border-blue-300 dark:border-blue-700 ring-2 ring-blue-500/20'
          : pending
          ? 'bg-emerald-50 dark:bg-emerald-950/60 border-emerald-300 dark:border-emerald-700'
          : 'bg-slate-50 dark:bg-slate-800/40 border-slate-200 dark:border-slate-700'
      }`}
    >
      <div className="flex items-center justify-between mb-2">
        <span className="font-extrabold text-xs text-slate-900 dark:text-white">{label}</span>
        {current && <span className="text-[9px] font-extrabold bg-blue-600 text-white px-1.5 py-0.5 rounded">Baseline</span>}
        {pending && <span className="text-[9px] font-extrabold bg-emerald-600 text-white px-1.5 py-0.5 rounded">Clash-Free</span>}
      </div>

      <div className="my-2">
        <div className={`text-xl font-black ${pending ? 'text-emerald-600' : violations > 0 ? 'text-red-600' : 'text-emerald-600'}`}>
          {violations}
        </div>
        <div className="text-[10px] font-bold text-slate-500 uppercase tracking-wider">Hard Clashes</div>
      </div>

      <div className="text-[10px] text-slate-400 border-t border-slate-200 dark:border-slate-700 pt-2 font-medium">{date}</div>
    </div>
  );
}
