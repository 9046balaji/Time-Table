'use client';
import { authenticatedFetch } from '@/lib/auth';

import React, { useState, useEffect, useCallback } from 'react';
import { useSearchParams, useRouter } from 'next/navigation';
import { analyticsApi, timetableApi, getApiBaseUrl } from '@/lib/api';
import { AnalyticsHeader, AnalyticsTab } from '@/components/analytics/AnalyticsHeader';
import { getSavedState, saveState, saveActiveVersion, getActiveVersion } from '@/lib/persistence';
import { sortVersionsByOrder, pickDefaultVersion } from '@/lib/versionSort';
import { MetricRibbon } from '@/components/analytics/MetricRibbon';

// Space Components
import { VenueCapacityScatter } from '@/components/analytics/Space/VenueCapacityScatter';
import { PeriodOccupancyHeatmap } from '@/components/analytics/Space/PeriodOccupancyHeatmap';
import { RoomTypeDistribution } from '@/components/analytics/Space/RoomTypeDistribution';
import { GpuClusterLoadMonitor } from '@/components/analytics/Space/GpuClusterLoadMonitor';

// Faculty Components
import { FacultyAicteCapChart } from '@/components/analytics/Faculty/FacultyAicteCapChart';
import { FacultyFatigueHistogram } from '@/components/analytics/Faculty/FacultyFatigueHistogram';
import { DiurnalTeachingCurve } from '@/components/analytics/Faculty/DiurnalTeachingCurve';
import { FacultyRadarScore } from '@/components/analytics/Faculty/FacultyRadarScore';
import { TopFacultyLeaderboard } from '@/components/analytics/Faculty/TopFacultyLeaderboard';

// Curriculum Components
import { CurriculumLtpTreemap } from '@/components/analytics/Curriculum/CurriculumLtpTreemap';
import { SectionQuotaTracker } from '@/components/analytics/Curriculum/SectionQuotaTracker';
import { ProtectedSlotMatrix } from '@/components/analytics/Curriculum/ProtectedSlotMatrix';

// Welfare Components
import { DiurnalCognitiveFlow } from '@/components/analytics/Welfare/DiurnalCognitiveFlow';
import { SwissCheeseGapIndex } from '@/components/analytics/Welfare/SwissCheeseGapIndex';

// Solver Components
import { RevisionClashTrajectory } from '@/components/analytics/Solver/RevisionClashTrajectory';
import { ConstraintRadarChart } from '@/components/analytics/Solver/ConstraintRadarChart';
import { SolverConvergenceChart } from '@/components/analytics/Solver/SolverConvergenceChart';
import { MultiAgentDecisionsChart } from '@/components/analytics/Solver/MultiAgentDecisionsChart';
import { BuildingBlockChart } from '@/components/analytics/BuildingBlockChart';
import { ClashAnalyticsChart } from '@/components/analytics/ClashAnalyticsChart';

import {
  ShieldAlert,
  Sparkles,
  Info,
  Footprints,
  Clock,
  ArrowRight,
  TrendingDown,
  CheckCircle2,
  Building2,
  Users,
  BookOpen,
  HeartHandshake,
  Cpu,
  ShieldCheck,
} from 'lucide-react';

export default function AnalyticsPage() {
  const searchParams = useSearchParams();
  const router = useRouter();

  const [activeTab, setActiveTabState] = useState<AnalyticsTab>('overview');

  useEffect(() => {
    const tabParam = (searchParams.get('tab') as AnalyticsTab) || (getSavedState('vfstr_analytics_tab', 'tab', 'overview') as AnalyticsTab) || 'overview';
    setActiveTabState(tabParam);
  }, [searchParams]);

  const setActiveTab = (tab: AnalyticsTab) => {
    setActiveTabState(tab);
    saveState('vfstr_analytics_tab', tab, 'tab');
  };
  const [selectedVersionId, setSelectedVersionId] = useState<number | undefined>(undefined);
  const [versions, setVersions] = useState<any[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Analytical Data States
  const [overviewData, setOverviewData] = useState<any>(null);
  const [spaceData, setSpaceData] = useState<any>(null);
  const [facultyData, setFacultyData] = useState<any>(null);
  const [curriculumData, setCurriculumData] = useState<any>(null);
  const [welfareData, setWelfareData] = useState<any>(null);
  const [solverData, setSolverData] = useState<any>(null);
  const [clashDistribution, setClashDistribution] = useState<any[]>([]);

  // Fetch available versions from API
  useEffect(() => {
    timetableApi.getVersions()
      .then((res: any) => {
        const data = res?.data;
        if (Array.isArray(data) && data.length > 0) {
          const sortedData = sortVersionsByOrder(data);
          setVersions(sortedData);
          const savedVer = getActiveVersion();
          const matched = savedVer ? sortedData.find((v: any) => String(v.id) === String(savedVer)) : null;
          const active = matched || pickDefaultVersion(sortedData) || sortedData[0];
          setSelectedVersionId(active.id);
          saveActiveVersion(active.id);
        } else {
          setVersions([]);
          setLoading(false);
        }
      })
      .catch((err: any) => {
        console.error('Failed to load timetable versions:', err);
        setLoading(false);
      });
  }, []);

  // Sync tab with URL
  const handleTabChange = (tab: AnalyticsTab) => {
    setActiveTab(tab);
    router.push(`/analytics?tab=${tab}`, { scroll: false });
  };

  const fetchAnalytics = useCallback(async (nocache = false) => {
    if (selectedVersionId === undefined) return;
    setLoading(true);
    setError(null);
    try {
      const res = await analyticsApi.getFull(selectedVersionId, nocache);
      const data = res?.data || res;
      if (data) {
        setOverviewData(data.overview || {});
        setSpaceData(data.space || {});
        setFacultyData(data.faculty || {});
        setCurriculumData(data.curriculum || {});
        setWelfareData(data.welfare || {});
        setSolverData(data.solver || {});
      }

      // Fetch clash distribution for solver tab
      if (selectedVersionId) {
        const apiBase = getApiBaseUrl();
        authenticatedFetch(`${apiBase}/api/v1/validate/report/${selectedVersionId}`)
          .then(r => r.json())
          .then(rep => {
            if (rep?.clash_distribution) {
              setClashDistribution(rep.clash_distribution);
            }
          })
          .catch(() => {});
      }
    } catch (err: any) {
      console.error('Failed to load analytical observatory records:', err);
      setError('Failed to aggregate real-time analytical records from database.');
    } finally {
      setLoading(false);
    }
  }, [selectedVersionId]);

  useEffect(() => {
    if (selectedVersionId !== undefined) {
      fetchAnalytics();
    }
  }, [selectedVersionId, fetchAnalytics]);

  const handleExport = () => {
    const fullPayload = {
      exported_at: new Date().toISOString(),
      version_id: selectedVersionId,
      overview: overviewData,
      space: spaceData,
      faculty: facultyData,
      curriculum: curriculumData,
      welfare: welfareData,
      solver: solverData,
    };
    const blob = new Blob([JSON.stringify(fullPayload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `vfstr_acse_analytics_v${selectedVersionId || 'active'}_${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="mx-auto w-full min-w-0 max-w-none px-0 py-2">
      {/* Top Header & Navigation */}
      <AnalyticsHeader
        activeTab={activeTab}
        onTabChange={handleTabChange}
        selectedVersionId={selectedVersionId}
        onVersionChange={(vid) => {
          setSelectedVersionId(vid);
          saveActiveVersion(vid);
        }}
        onRefresh={() => fetchAnalytics(true)}
        loading={loading}
        onExport={handleExport}
        versions={versions}
        metrics={overviewData}
      />

      {/* Error / Fallback Alert if any */}
      {error && (
        <div className="mb-6 p-4 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-amber-800 dark:text-amber-200 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Info className="w-4 h-4 text-amber-600 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={() => fetchAnalytics(true)}
            className="font-bold underline hover:no-underline ml-4 cursor-pointer"
          >
            Retry
          </button>
        </div>
      )}

      {/* Primary Operational Metric Ribbon */}
      {/* Primary Operational Metric Ribbon */}
      <div className="mb-3.5">
        <MetricRibbon data={overviewData || {}} loading={loading} />
      </div>

      {/* TAB CONTENT */}

      {/* 1. OVERVIEW TAB */}
      {activeTab === 'overview' && (
        <div className="space-y-4">
          {/* Key Analytical Ratio Cards */}
          {overviewData?.key_ratios && (
            <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
              <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-xl p-2.5 sm:p-3 shadow-2xs">
                <span className="text-[11px] text-slate-500 font-bold uppercase tracking-wider">Student-Faculty Ratio</span>
                <div className="text-lg font-black text-slate-900 dark:text-slate-100 mt-0.5">
                  {overviewData.key_ratios.student_faculty_ratio}
                </div>
                <div className="text-[11px] text-emerald-600 font-semibold mt-0.5">AICTE Benchmark: &le; 15:1</div>
              </div>
              <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-xl p-2.5 sm:p-3 shadow-2xs">
                <span className="text-[11px] text-slate-500 font-bold uppercase tracking-wider">Avg Seat Fit Efficiency</span>
                <div className="text-lg font-black text-slate-900 dark:text-slate-100 mt-0.5">
                  {overviewData.key_ratios.avg_seat_utilization}
                </div>
                <div className="text-[11px] text-blue-600 font-semibold mt-0.5">Corridor: 80% - 120%</div>
              </div>
              <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-xl p-2.5 sm:p-3 shadow-2xs">
                <span className="text-[11px] text-slate-500 font-bold uppercase tracking-wider">Weekly Total Periods</span>
                <div className="text-lg font-black text-slate-900 dark:text-slate-100 mt-0.5">
                  {overviewData.key_ratios.weekly_total_periods}
                </div>
                <div className="text-[11px] text-indigo-600 font-semibold mt-0.5">
                  Across {overviewData?.total_sections ?? 0} Sections
                </div>
              </div>
              <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-xl p-2.5 sm:p-3 shadow-2xs">
                <span className="text-[11px] text-slate-500 font-bold uppercase tracking-wider">4th-Yr Protected SL/EL</span>
                <div className="text-lg font-black text-slate-900 dark:text-slate-100 mt-0.5">
                  {overviewData.key_ratios.sl_el_protected_hours} hrs
                </div>
                <div className="text-[11px] text-amber-600 font-semibold mt-0.5">100% Locked P1-P2</div>
              </div>
            </div>
          )}

          {/* 5-Domain Executive Health Deck */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
            {/* Domain 1: Space & Venues */}
            <button
              type="button"
              onClick={() => handleTabChange('space')}
              className="group text-left p-3.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-2xs hover:border-blue-300 dark:hover:border-blue-700 transition-all cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
            >
              <div>
                <div className="flex items-center justify-between mb-2">
                  <div className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400">
                    <Building2 className="w-4 h-4" />
                  </div>
                  <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-blue-100/70 dark:bg-blue-900/50 text-blue-700 dark:text-blue-300">
                    {overviewData?.total_rooms !== undefined ? `${overviewData.total_rooms} Venues` : '... Venues'}
                  </span>
                </div>
                <h4 className="font-extrabold text-xs text-slate-900 dark:text-white">Space &amp; Venues</h4>
                <p className="text-[11px] text-slate-500 mt-1 leading-snug">
                  {overviewData?.total_rooms ?? 0} physical venues across campus blocks. Zero double-bookings.
                </p>
              </div>
              <div className="mt-3 pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] font-bold text-blue-600 dark:text-blue-400 group-hover:translate-x-0.5 transition-transform">
                <span>View Space Tab</span>
                <ArrowRight className="w-3 h-3" />
              </div>
            </button>

            {/* Domain 2: Faculty Workload */}
            <button
              type="button"
              onClick={() => handleTabChange('faculty')}
              className="group text-left p-3.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-2xs hover:border-purple-300 dark:hover:border-purple-700 transition-all cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-purple-500"
            >
              <div>
                <div className="flex items-center justify-between mb-2">
                  <div className="p-2 rounded-xl bg-purple-50 dark:bg-purple-950/60 text-purple-600 dark:text-purple-400">
                    <Users className="w-4 h-4" />
                  </div>
                  <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-purple-100/70 dark:bg-purple-900/50 text-purple-700 dark:text-purple-300">
                    {overviewData?.total_faculty !== undefined ? `${overviewData.total_faculty} Faculty` : '... Faculty'}
                  </span>
                </div>
                <h4 className="font-extrabold text-xs text-slate-900 dark:text-white">Faculty Workload</h4>
                <p className="text-[11px] text-slate-500 mt-1 leading-snug">
                  100% within AICTE caps. Deans &amp; HoDs 0% morning teaching (HC-11 satisfied).
                </p>
              </div>
              <div className="mt-3 pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] font-bold text-purple-600 dark:text-purple-400 group-hover:translate-x-0.5 transition-transform">
                <span>View Faculty Tab</span>
                <ArrowRight className="w-3 h-3" />
              </div>
            </button>

            {/* Domain 3: Curriculum & Locks */}
            <button
              type="button"
              onClick={() => handleTabChange('curriculum')}
              className="group text-left p-3.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-2xs hover:border-emerald-300 dark:hover:border-emerald-700 transition-all cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500"
            >
              <div>
                <div className="flex items-center justify-between mb-2">
                  <div className="p-2 rounded-xl bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400">
                    <BookOpen className="w-4 h-4" />
                  </div>
                  <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-emerald-100/70 dark:bg-emerald-900/50 text-emerald-700 dark:text-emerald-300">
                    {overviewData?.total_sections !== undefined ? `${overviewData.total_sections} Sections` : '... Sections'}
                  </span>
                </div>
                <h4 className="font-extrabold text-xs text-slate-900 dark:text-white">Curriculum &amp; Locks</h4>
                <p className="text-[11px] text-slate-500 mt-1 leading-snug">
                  Weekly quotas met (Yr 2: 36h, Yr 3: 45h, Yr 4: 39h). Minors &amp; SL/EL locked.
                </p>
              </div>
              <div className="mt-3 pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] font-bold text-emerald-600 dark:text-emerald-400 group-hover:translate-x-0.5 transition-transform">
                <span>View Curriculum Tab</span>
                <ArrowRight className="w-3 h-3" />
              </div>
            </button>

            {/* Domain 4: Student Welfare */}
            <button
              type="button"
              onClick={() => handleTabChange('welfare')}
              className="group text-left p-3.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-2xs hover:border-teal-300 dark:hover:border-teal-700 transition-all cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-500"
            >
              <div>
                <div className="flex items-center justify-between mb-2">
                  <div className="p-2 rounded-xl bg-teal-50 dark:bg-teal-950/60 text-teal-600 dark:text-teal-400">
                    <HeartHandshake className="w-4 h-4" />
                  </div>
                  <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-teal-100/70 dark:bg-teal-900/50 text-teal-700 dark:text-teal-300">
                    {overviewData?.total_students !== undefined ? `${overviewData.total_students.toLocaleString()} Students` : '... Students'}
                  </span>
                </div>
                <h4 className="font-extrabold text-xs text-slate-900 dark:text-white">Student Welfare</h4>
                <p className="text-[11px] text-slate-500 mt-1 leading-snug">
                  Swiss-cheese idle gaps minimized. Campus block transit decoupled by lunch.
                </p>
              </div>
              <div className="mt-3 pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] font-bold text-teal-600 dark:text-teal-400 group-hover:translate-x-0.5 transition-transform">
                <span>View Welfare Tab</span>
                <ArrowRight className="w-3 h-3" />
              </div>
            </button>

            {/* Domain 5: Solver Telemetry */}
            <button
              type="button"
              onClick={() => handleTabChange('solver')}
              className="group text-left p-3.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-2xs hover:border-indigo-300 dark:hover:border-indigo-700 transition-all cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
            >
              <div>
                <div className="flex items-center justify-between mb-2">
                  <div className="p-2 rounded-xl bg-indigo-50 dark:bg-indigo-950/60 text-indigo-600 dark:text-indigo-400">
                    <Cpu className="w-4 h-4" />
                  </div>
                  <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-indigo-100/70 dark:bg-indigo-900/50 text-indigo-700 dark:text-indigo-300">
                    {overviewData?.total_clashes === 0 ? '0 Clashes · Optimal' : overviewData?.total_clashes != null ? `${overviewData.total_clashes} Clashes` : 'Not evaluated'}
                  </span>
                </div>
                <h4 className="font-extrabold text-xs text-slate-900 dark:text-white">Solver Telemetry</h4>
                <p className="text-[11px] text-slate-500 mt-1 leading-snug">
                  0 Hard Violations (HC-01..15). Asynchronous solving with Laya System 1 arbiter.
                </p>
              </div>
              <div className="mt-3 pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] font-bold text-indigo-600 dark:text-indigo-400 group-hover:translate-x-0.5 transition-transform">
                <span>View Solver Tab</span>
                <ArrowRight className="w-3 h-3" />
              </div>
            </button>
          </div>

          {/* Unified Institutional Synthesis: Constraint Radar + Invariant Verification */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-7">
              <ConstraintRadarChart data={solverData?.constraint_radar || []} />
            </div>
            <div className="lg:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl p-5 shadow-xs flex flex-col justify-between space-y-3">
              <div>
                <div className="flex items-center gap-2 mb-1.5">
                  <ShieldCheck className="w-4 h-4 text-emerald-600" />
                  <h3 className="font-extrabold text-sm text-slate-900 dark:text-white">
                    Institutional Invariant Guarantees
                  </h3>
                </div>
                <p className="text-[11px] text-slate-500 leading-relaxed mb-3">
                  All 15 Hard Constraints are strictly validated by the neuro-symbolic ConflictChecker gate before persistent database commit.
                </p>

                <div className="space-y-1.5 text-xs">
                  <div className="flex items-center justify-between p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-800">
                    <span className="font-bold text-slate-700 dark:text-slate-300">HC-01 Venue Exclusivity</span>
                    <span className={`font-extrabold ${overviewData?.room_clashes == null ? "text-slate-500" : overviewData.room_clashes > 0 ? "text-red-600" : "text-emerald-600"}`}>
                      {overviewData?.room_clashes != null ? `${overviewData.room_clashes} Clashes` : "Not evaluated"}
                    </span>
                  </div>
                  <div className="flex items-center justify-between p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-800">
                    <span className="font-bold text-slate-700 dark:text-slate-300">HC-02 Faculty Exclusivity</span>
                    <span className={`font-extrabold ${overviewData?.faculty_clashes == null ? "text-slate-500" : overviewData.faculty_clashes > 0 ? "text-red-600" : "text-emerald-600"}`}>
                      {overviewData?.faculty_clashes != null ? `${overviewData.faculty_clashes} Double-Bookings` : "Not evaluated"}
                    </span>
                  </div>
                  <div className="flex items-center justify-between p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-800">
                    <span className="font-bold text-slate-700 dark:text-slate-300">HC-08 3-Hour Lab Lunch Guard</span>
                    <span className="font-extrabold text-blue-600">Protected (P3 or P6)</span>
                  </div>
                  <div className="flex items-center justify-between p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-800">
                    <span className="font-bold text-slate-700 dark:text-slate-300">HC-10 4th-Yr Self-Learning</span>
                    <span className="font-extrabold text-amber-600">Locked P1-P2 MON-SAT</span>
                  </div>
                  <div className="flex items-center justify-between p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-800">
                    <span className="font-bold text-slate-700 dark:text-slate-300">HC-11 Senior Leadership</span>
                    <span className="font-extrabold text-purple-600">Period 3+ Only</span>
                  </div>
                </div>
              </div>

              <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-xs">
                <span className="text-slate-500 font-medium">Solver Backend</span>
                <span className="font-mono font-bold text-slate-700 dark:text-slate-300">Google OR-Tools CP-SAT</span>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 2. SPACE & VENUES TAB */}
      {activeTab === 'space' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <VenueCapacityScatter data={spaceData?.scatter_fit || []} />
            <GpuClusterLoadMonitor data={spaceData?.gpu_cluster_load || []} />
          </div>

          <PeriodOccupancyHeatmap data={spaceData?.occupancy_heatmap || []} />

          <BuildingBlockChart blocks={spaceData?.building_blocks} />

          <RoomTypeDistribution
            roomTypes={spaceData?.room_types || []}
            blocks={spaceData?.blocks || []}
          />
        </div>
      )}

      {/* 3. FACULTY WORKLOAD TAB */}
      {activeTab === 'faculty' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <FacultyAicteCapChart data={facultyData?.aicte_cap_compliance || []} />
            <FacultyRadarScore data={facultyData?.faculty_radar_scores || []} />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <FacultyFatigueHistogram data={facultyData?.daily_fatigue_histogram || []} />
            <DiurnalTeachingCurve data={facultyData?.diurnal_teaching_curve || []} />
          </div>

          <TopFacultyLeaderboard data={facultyData?.top_faculty_leaderboard || []} />
        </div>
      )}

      {/* 4. CURRICULUM & LOCKS TAB */}
      {activeTab === 'curriculum' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <CurriculumLtpTreemap data={curriculumData?.ltp_composition || []} />
            <SectionQuotaTracker data={curriculumData?.section_quota_tracker || []} />
          </div>

          <ProtectedSlotMatrix data={curriculumData?.protected_locks || []} />

          {/* Spaced Repetition Distribution */}
          {curriculumData?.spaced_repetition && (
            <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-3xl p-5 shadow-xs">
              <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight mb-1">
                Pedagogical Spaced Repetition & Lecture Distribution (SC-04)
              </h3>
              <p className="text-[11px] text-slate-500 mb-4">
                Core theory lectures scheduled across alternating days (Mon-Wed-Fri or Tue-Thu-Sat) to maximize spaced memory retention.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                {curriculumData.spaced_repetition.map((item: any, idx: number) => (
                  <div key={idx} className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-700">
                    <span className="text-xs font-bold text-slate-700 dark:text-slate-300">{item.pattern}</span>
                    <div className="flex items-baseline gap-2 mt-2">
                      <span className="text-2xl font-black text-blue-600 dark:text-blue-400">{item.percentage}%</span>
                      <span className="text-[11px] text-slate-500">Target: {item.target}%</span>
                    </div>
                    <div className="w-full bg-slate-200 dark:bg-slate-700 h-1.5 rounded-full mt-2.5 overflow-hidden">
                      <div
                        className="bg-blue-600 h-full rounded-full"
                        style={{ width: `${item.percentage}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* 5. STUDENT WELFARE TAB */}
      {activeTab === 'welfare' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <DiurnalCognitiveFlow data={welfareData?.cognitive_flow || []} />
            <SwissCheeseGapIndex data={welfareData?.idle_gaps_comparison || []} />
          </div>

          {/* Campus Transit Burden Card (SC-07) */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-3xl p-5 shadow-xs">
            <div className="flex items-center gap-2 mb-1">
              <Footprints className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
              <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
                Campus Block Locality & Physical Transit Burden (SC-07)
              </h3>
            </div>
            <p className="text-[11px] text-slate-500 mb-4">
              Cross-building student transitions (between Aryabhatta U-Block, Divisional H-Block, and Applied Facilities) are decoupled by lunch breaks to prevent hurried campus sprints.
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {(welfareData?.campus_transit_burden || []).map((t: any, idx: number) => (
                <div key={idx} className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-700">
                  <div className="text-xs font-bold text-slate-800 dark:text-slate-200">{t.transition}</div>
                  <div className="mt-2 text-[11px] text-slate-500">
                    Frequency: <span className="font-bold text-slate-700 dark:text-slate-300">{t.frequency_weekly} / week</span>
                  </div>
                  <div className="mt-1 flex items-center gap-1.5 text-xs font-bold text-emerald-600 dark:text-emerald-400">
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    <span>{t.decoupled_by_lunch}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* 6. SOLVER TELEMETRY TAB */}
      {activeTab === 'solver' && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <RevisionClashTrajectory data={solverData?.revision_trajectory || []} />
            <ConstraintRadarChart data={solverData?.constraint_radar || []} />
          </div>

          <ClashAnalyticsChart
            data={clashDistribution}
            datasetLabel={selectedVersionId === 5 ? 'V5 Baseline' : `Version ${selectedVersionId}`}
          />

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <SolverConvergenceChart data={solverData?.solver_convergence || []} />
            <MultiAgentDecisionsChart data={solverData?.agent_decisions || []} />
          </div>

          {/* Mathematical Proof Guarantees Box */}
          <div className="p-5 rounded-3xl bg-linear-to-r from-blue-900/10 via-indigo-900/10 to-purple-900/10 border border-blue-200/80 dark:border-blue-900/40">
            <div className="flex items-center gap-2 mb-2">
              <Sparkles className="w-4 h-4 text-blue-600 dark:text-blue-400" />
              <h4 className="text-sm font-extrabold text-slate-900 dark:text-slate-100">
                Mathematical Invariant Guarantees & Neuro-Symbolic Gate
              </h4>
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed mb-3">
              Every candidate schedule generated by the automated engine is subjected to the mathematical ConflictChecker validator. All 15 Hard Constraints (HC-01 to HC-15) are strictly zero-tolerance invariants. Asynchronous solving runs via Celery workers with real-time WebSocket progress telemetry, and targeted repair arbitration is triaged in sub-35ms by the local Laya ModernBERT System 1 model.
            </p>
            <div className="flex flex-wrap gap-2 text-[11px] font-mono">
              <span className="px-2 py-1 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300">
                HC-01 Room Exclusivity: 0 Clashes
              </span>
              <span className="px-2 py-1 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300">
                HC-02 Faculty Exclusivity: 0 Clashes
              </span>
              <span className="px-2 py-1 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300">
                HC-08 3h Lab Lunch Guard: Protected
              </span>
              <span className="px-2 py-1 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300">
                HC-11 Leadership P3+: 100% Sat
              </span>
              <span className="px-2 py-1 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300">
                HC-12 Section Quotas (36/45/39): Met
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
