'use client';
import { authenticatedFetch } from '@/lib/auth';

import React, { useState, useEffect, useCallback, useRef } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { useSearchParams, useRouter } from 'next/navigation';
import { analyticsApi, timetableApi, getApiBaseUrl } from '@/lib/api';
import { AnalyticsHeader, AnalyticsTab } from '@/components/analytics/AnalyticsHeader';
import { getSavedState, saveState, saveActiveVersion, getActiveVersion } from '@/lib/persistence';
import { sortVersionsByOrder, pickDefaultVersion } from '@/lib/versionSort';
import { MetricRibbon } from '@/components/analytics/MetricRibbon';
import { isAnalyticsTab } from '@/lib/analyticsTypes';
import type { AnalyticsDashboardPayload } from '@/lib/analyticsTypes';
import type { AnalyticsAuditHistory, AnalyticsVersionComparison } from '@/lib/analyticsTypes';
import type { TimetableVersionInfo } from '@/lib/types';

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
import { ClashAnalyticsChart, type ClashDistribution } from '@/components/analytics/ClashAnalyticsChart';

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

function isClashDistribution(value: unknown): value is ClashDistribution {
  if (typeof value !== 'object' || value === null) return false;
  const row = value as Record<string, unknown>;
  return typeof row.day === 'string'
    && typeof row.roomClashes === 'number'
    && typeof row.facultyClashes === 'number'
    && typeof row.sectionClashes === 'number'
    && typeof row.total === 'number';
}

interface ClashDetailEvidence {
  clash_type: string;
  day: string;
  period: number;
  room: string;
  section_a: string;
  subject_a: string;
  section_b: string;
  subject_b: string;
  message: string;
}

function isClashDetail(value: unknown): value is ClashDetailEvidence {
  if (typeof value !== 'object' || value === null) return false;
  const row = value as Record<string, unknown>;
  return typeof row.clash_type === 'string' && typeof row.day === 'string'
    && typeof row.period === 'number' && typeof row.message === 'string'
    && typeof row.section_a === 'string' && typeof row.section_b === 'string';
}

interface AnalyticsRouteMetric {
  scope: 'shared_redis_rolling_7d' | 'process_local_fallback_latest_1000_samples';
  percentile_method: 'fixed_histogram_bucket_upper_bound' | 'exact_process_sample';
  rolling_sample_count: number;
  latency_ms_p50: number;
  latency_ms_p95: number;
  response_bytes_mean: number;
  database_queries_mean?: number;
  cache_hit_rate?: number | null;
}

const comparisonMetricLabels: Record<string, string> = {
  solver_objective: 'Solver incumbent objective',
  solver_best_bound: 'Solver best bound',
  recorded_clashes: 'Recorded clash rows',
  room_capacity_shortfalls: 'Room capacity shortfalls',
  faculty_assignment_coverage: 'Normalized faculty assignment entries',
  aicte_compliance_rate: 'AICTE compliance rate',
  scheduled_slots: 'Scheduled slots',
  occupancy_rate: 'Room occupancy',
};

function parseAnalyticsRouteMetric(value: unknown): AnalyticsRouteMetric | null {
  if (typeof value !== 'object' || value === null) return null;
  const row = value as Record<string, unknown>;
  const scope = row.scope;
  const routes = row.routes;
  if ((scope !== 'shared_redis_rolling_7d' && scope !== 'process_local_fallback_latest_1000_samples')
    || typeof routes !== 'object' || routes === null) return null;
  const route = (routes as Record<string, unknown>)['/api/v1/analytics/full'];
  if (typeof route !== 'object' || route === null) return null;
  const metric = route as Record<string, unknown>;
  const percentileMethod = metric.percentile_method;
  if ((percentileMethod !== 'fixed_histogram_bucket_upper_bound' && percentileMethod !== 'exact_process_sample')
    || typeof metric.rolling_sample_count !== 'number' || typeof metric.latency_ms_p50 !== 'number'
    || typeof metric.latency_ms_p95 !== 'number' || typeof metric.response_bytes_mean !== 'number') return null;
  return {
    scope,
    percentile_method: percentileMethod,
    rolling_sample_count: metric.rolling_sample_count,
    latency_ms_p50: metric.latency_ms_p50,
    latency_ms_p95: metric.latency_ms_p95,
    response_bytes_mean: metric.response_bytes_mean,
    ...(typeof metric.database_queries_mean === 'number' ? { database_queries_mean: metric.database_queries_mean } : {}),
    ...(typeof metric.cache_hit_rate === 'number' || metric.cache_hit_rate === null ? { cache_hit_rate: metric.cache_hit_rate } : {}),
  };
}

export default function AnalyticsPage() {
  const searchParams = useSearchParams();
  const router = useRouter();

  const [activeTab, setActiveTabState] = useState<AnalyticsTab>('overview');

  useEffect(() => {
    const requestedTab = searchParams.get('tab') || getSavedState('vfstr_analytics_tab', 'tab', 'overview');
    const tabParam = isAnalyticsTab(requestedTab) ? requestedTab : 'overview';
    setActiveTabState(tabParam);
  }, [searchParams]);

  const setActiveTab = (tab: AnalyticsTab) => {
    setActiveTabState(tab);
    saveState('vfstr_analytics_tab', tab, 'tab');
  };
  const [selectedVersionId, setSelectedVersionId] = useState<number | undefined>(undefined);
  const [versions, setVersions] = useState<TimetableVersionInfo[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [dashboardMeta, setDashboardMeta] = useState<Pick<AnalyticsDashboardPayload, 'version_id' | 'generated_at' | 'source_as_of' | 'metric_definition_version' | 'domain_status'> | null>(null);

  // Analytical Data States
  const [overviewData, setOverviewData] = useState<AnalyticsDashboardPayload['overview'] | null>(null);
  const [spaceData, setSpaceData] = useState<AnalyticsDashboardPayload['space'] | null>(null);
  const [facultyData, setFacultyData] = useState<AnalyticsDashboardPayload['faculty'] | null>(null);
  const [curriculumData, setCurriculumData] = useState<AnalyticsDashboardPayload['curriculum'] | null>(null);
  const [welfareData, setWelfareData] = useState<AnalyticsDashboardPayload['welfare'] | null>(null);
  const [solverData, setSolverData] = useState<AnalyticsDashboardPayload['solver'] | null>(null);
  const [clashDistribution, setClashDistribution] = useState<ClashDistribution[]>([]);
  const [clashDetails, setClashDetails] = useState<ClashDetailEvidence[]>([]);
  const [validationStatus, setValidationStatus] = useState<'loading' | 'available' | 'unavailable' | 'empty'>('loading');
  const [auditHistory, setAuditHistory] = useState<AnalyticsAuditHistory | null>(null);
  const [auditBusy, setAuditBusy] = useState(false);
  const [auditMessage, setAuditMessage] = useState<string | null>(null);
  const [compareVersionId, setCompareVersionId] = useState<number | undefined>(undefined);
  const [comparison, setComparison] = useState<AnalyticsVersionComparison | null>(null);
  const [comparisonBusy, setComparisonBusy] = useState(false);
  const [fullRequestMetric, setFullRequestMetric] = useState<AnalyticsRouteMetric | null>(null);
  const [showAllUnassigned, setShowAllUnassigned] = useState(false);
  const [showAllClashes, setShowAllClashes] = useState(false);
  const requestSequence = useRef(0);
  const comparisonSequence = useRef(0);

  // Fetch available versions from API
  useEffect(() => {
    timetableApi.getVersions()
      .then((res) => {
        const data = res.data;
        if (Array.isArray(data) && data.length > 0) {
          const sortedData = sortVersionsByOrder(data);
          setVersions(sortedData);
          const savedVer = getActiveVersion();
          const matched = savedVer ? sortedData.find((v) => String(v.id) === String(savedVer)) : null;
          const active = matched || pickDefaultVersion(sortedData) || sortedData[0];
          setSelectedVersionId(active.id);
          setCompareVersionId(sortedData.find((version) => version.id !== active.id)?.id);
          saveActiveVersion(active.id, 'version_id', active.version_label || `V#${active.id}`, active.created_at_ist || undefined);
        } else {
          setVersions([]);
          setError('No timetable versions are available for analytics.');
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        console.error('Failed to load timetable versions:', err);
        setError('Could not load timetable versions. Refresh the page and try again.');
        setLoading(false);
      });
  }, []);

  // Sync tab with URL
  const handleTabChange = (tab: AnalyticsTab) => {
    setActiveTab(tab);
    router.push(`/analytics?tab=${tab}`, { scroll: false });
  };

  const handleVersionChange = (versionId: number) => {
    requestSequence.current += 1;
    comparisonSequence.current += 1;
    setOverviewData(null);
    setDashboardMeta(null);
    setSpaceData(null);
    setFacultyData(null);
    setCurriculumData(null);
    setWelfareData(null);
    setSolverData(null);
    setClashDistribution([]);
    setClashDetails([]);
    setAuditHistory(null);
    setAuditMessage(null);
    setComparison(null);
    setValidationStatus('loading');
    setSelectedVersionId(versionId);
    const picked = versions.find((v) => v.id === versionId);
    saveActiveVersion(versionId, 'version_id', picked?.version_label || `V#${versionId}`, picked?.created_at_ist || undefined);
  };

  const fetchAnalytics = useCallback(async (nocache = false) => {
    if (selectedVersionId === undefined) return;
    const requestId = ++requestSequence.current;
    const requestedVersion = selectedVersionId;
    setLoading(true);
    setError(null);
    setOverviewData(null);
    setDashboardMeta(null);
    setSpaceData(null);
    setFacultyData(null);
    setCurriculumData(null);
    setWelfareData(null);
    setSolverData(null);
    setClashDistribution([]);
    setClashDetails([]);
    setAuditHistory(null);
    setAuditMessage(null);
    setValidationStatus('loading');
    try {
      const res = await analyticsApi.getFull(requestedVersion, nocache);
      const data = res.data;
      if (requestId === requestSequence.current) {
        setDashboardMeta({
          version_id: data.version_id,
          generated_at: data.generated_at,
          source_as_of: data.source_as_of,
          metric_definition_version: data.metric_definition_version,
          domain_status: data.domain_status,
        });
        setOverviewData(data.overview);
        setSpaceData(data.space);
        setFacultyData(data.faculty);
        setCurriculumData(data.curriculum);
        setWelfareData(data.welfare);
        setSolverData(data.solver);
      }

      void analyticsApi.getAuditHistory(requestedVersion)
        .then((history) => {
          if (requestId === requestSequence.current) setAuditHistory(history.data);
        })
        .catch(() => {
          if (requestId === requestSequence.current) setAuditHistory({ latest: null, runs: [] });
        });

      void authenticatedFetch(`${getApiBaseUrl()}/api/v1/telemetry/metrics`)
        .then(async (response) => {
          if (!response.ok) return null;
          const payload: unknown = await response.json();
          if (typeof payload !== 'object' || payload === null || !('analytics_requests' in payload)) return null;
          const analyticsMetrics = (payload as { analytics_requests?: unknown }).analytics_requests;
          return parseAnalyticsRouteMetric(analyticsMetrics);
        })
        .then((metric) => {
          if (requestId === requestSequence.current) setFullRequestMetric(metric);
        })
        .catch(() => {
          if (requestId === requestSequence.current) setFullRequestMetric(null);
        });

      // Fetch clash distribution for solver tab
      if (requestId === requestSequence.current) {
        const apiBase = getApiBaseUrl();
        try {
          const response = await authenticatedFetch(`${apiBase}/api/v1/validate/report/${requestedVersion}`);
          if (response.ok) {
            const report: unknown = await response.json();
            if (requestId === requestSequence.current && report && typeof report === 'object' && 'clash_distribution' in report && Array.isArray(report.clash_distribution)) {
              const isEmpty = 'status' in report && report.status === 'EMPTY';
              setClashDistribution(isEmpty ? [] : report.clash_distribution.filter(isClashDistribution));
              if ('details' in report && Array.isArray(report.details)) setClashDetails(report.details.filter(isClashDetail));
              setValidationStatus(isEmpty ? 'empty' : 'available');
            } else if (requestId === requestSequence.current) {
              setValidationStatus('unavailable');
            }
          } else if (requestId === requestSequence.current) {
            setValidationStatus('unavailable');
          }
        } catch {
          if (requestId === requestSequence.current) setValidationStatus('unavailable');
        }
      }
    } catch (err: unknown) {
      if (requestId !== requestSequence.current) return;
      console.error('Failed to load analytical observatory records:', err);
      setError('Failed to aggregate real-time analytical records from database.');
      setValidationStatus('unavailable');
    } finally {
      if (requestId === requestSequence.current) setLoading(false);
    }
  }, [selectedVersionId]);

  const runIndependentAudit = async () => {
    if (selectedVersionId === undefined || auditBusy) return;
    const auditVersion = selectedVersionId;
    setAuditBusy(true);
    setAuditMessage(null);
    try {
      await analyticsApi.createAuditRun(auditVersion);
      const history = await analyticsApi.getAuditHistory(auditVersion);
      if (selectedVersionId === auditVersion) {
        setAuditHistory(history.data);
        setAuditMessage('Audit evidence saved. Review rule coverage before interpreting its findings.');
      }
    } catch (err: unknown) {
      console.error('Could not persist analytics audit evidence:', err);
      if (selectedVersionId === auditVersion) setAuditMessage('Audit could not be saved. Check the backend migration and try again.');
    } finally {
      setAuditBusy(false);
    }
  };

  const compareSelectedVersions = async () => {
    if (selectedVersionId === undefined || compareVersionId === undefined || comparisonBusy) return;
    const requestId = ++comparisonSequence.current;
    const candidateVersion = selectedVersionId;
    const baselineVersion = compareVersionId;
    setComparisonBusy(true);
    setComparison(null);
    try {
      const result = await analyticsApi.compareVersions(baselineVersion, candidateVersion);
      if (requestId === comparisonSequence.current && selectedVersionId === candidateVersion && compareVersionId === baselineVersion) {
        setComparison(result.data);
      }
    } catch (err: unknown) {
      console.error('Could not compare timetable versions:', err);
      if (requestId === comparisonSequence.current) setError('Version comparison could not be loaded. Confirm both versions are available.');
    } finally {
      if (requestId === comparisonSequence.current) setComparisonBusy(false);
    }
  };

  useEffect(() => {
    if (selectedVersionId !== undefined) {
      fetchAnalytics();
    }
  }, [selectedVersionId, fetchAnalytics]);

  const handleExport = () => {
    const selectedVersion = versions.find((item) => item.id === selectedVersionId);
    const fullPayload = {
      schema_version: '1.0',
      metric_definition_version: dashboardMeta?.metric_definition_version ?? null,
      exported_at: new Date().toISOString(),
      version_id: selectedVersionId,
      version_label: selectedVersion?.version_label ?? overviewData?.version_label ?? null,
      institution_scope: 'Authenticated institution; internal ID omitted',
      source_as_of: dashboardMeta?.source_as_of ?? null,
      generated_at: dashboardMeta?.generated_at ?? null,
      domain_status: dashboardMeta?.domain_status ?? null,
      audit_history: auditHistory,
      clash_audit_status: overviewData?.clash_audit_status ?? 'NOT_LOADED',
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

  const handleExportCsv = () => {
    const rows: Array<[string, string, string, string]> = [
      ['version', 'domain', 'metric', 'value'],
    ];
    const add = (domain: string, metric: string, value: number | string | boolean | null | undefined) => {
      rows.push([String(selectedVersionId ?? ''), domain, metric, value == null ? 'NOT_MEASURED' : String(value)]);
    };
    add('overview', 'version_label', overviewData?.version_label);
    add('overview', 'scheduled_slots', overviewData?.scheduled_slots);
    add('overview', 'occupancy_rate_percent', overviewData?.occupancy_rate);
    add('overview', 'recorded_clashes', overviewData?.total_clashes);
    add('overview', 'clash_audit_status', overviewData?.clash_audit_status);
    add('space', 'available_venues', spaceData?.available_venues);
    add('space', 'unavailable_venues', spaceData?.unavailable_venues);
    add('faculty', 'normalized_assignment_entries', facultyData?.faculty_assignment_coverage.normalized_assignment_entries);
    add('faculty', 'legacy_assignment_entries', facultyData?.faculty_assignment_coverage.legacy_assignment_entries);
    add('faculty', 'unassigned_teaching_entries', facultyData?.faculty_assignment_coverage.unassigned_teaching_entries);
    add('curriculum', 'sections_with_quota_measurement', curriculumData?.section_quota_tracker.filter((item) => item.target_quota != null).length);
    add('audit', 'latest_audit_status', auditHistory?.latest?.status);
    const csv = rows.map((row) => row.map((value) => `"${value.replaceAll('"', '""')}"`).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `vfstr_acse_analytics_v${selectedVersionId ?? 'active'}_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="analytics-report-root mx-auto w-full min-w-0 max-w-none px-0 py-2">
      {/* Top Header & Navigation */}
      <AnalyticsHeader
        activeTab={activeTab}
        onTabChange={handleTabChange}
        selectedVersionId={selectedVersionId}
        onVersionChange={handleVersionChange}
        onRefresh={() => selectedVersionId === undefined ? window.location.reload() : fetchAnalytics(true)}
        loading={loading}
        onExport={handleExport}
        onExportCsv={handleExportCsv}
        onPrint={() => window.print()}
        versions={versions}
        metrics={overviewData ?? undefined}
      />

      {dashboardMeta && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#e3e8ee] bg-white px-3.5 py-2 text-[11px] text-[#64748d] shadow-sm dark:border-[#23252a] dark:bg-[#0f1011] dark:text-[#8a8f98]" role="status" aria-label="Analytics source status">
          <span>Generated {new Date(dashboardMeta.generated_at).toLocaleString()} · source updated {dashboardMeta.source_as_of ? new Date(dashboardMeta.source_as_of).toLocaleString() : 'unknown'}</span>
          <span className="flex flex-wrap gap-1.5">{Object.entries(dashboardMeta.domain_status).map(([domain, status]) => <span key={domain} className="rounded-full bg-[#f6f9fc] px-2.5 py-0.5 font-semibold text-[#0d253d] dark:bg-[#141516] dark:text-[#f7f8f8]">{domain}: {status.toLowerCase().replaceAll('_', ' ')}</span>)}</span>
        </div>
      )}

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

      {/* TAB CONTENT */}
      <AnimatePresence mode="wait" initial={false}>
      <motion.div
        key={activeTab}
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -4 }}
        transition={{ duration: 0.18, ease: 'easeOut' }}
      >

      {/* 1. OVERVIEW TAB */}
      {activeTab === 'overview' && (
        <div className="space-y-4">
          <MetricRibbon data={overviewData || {}} loading={loading} />
          {/* Key Analytical Ratio Cards */}
          {overviewData?.key_ratios && (
            <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5 tabular-nums">
              <div className="bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-xl p-2.5 sm:p-3 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none">
                <span className="text-[11px] text-[#64748d] dark:text-[#8a8f98] font-bold uppercase tracking-wider">Student-Faculty Ratio</span>
                <div className="text-lg font-black text-[#0d253d] dark:text-[#f7f8f8] mt-0.5">
                  {overviewData.key_ratios.student_faculty_ratio}
                </div>
                <div className="text-[11px] text-[#64748d] dark:text-[#8a8f98] font-semibold mt-0.5">Observed master-data ratio</div>
              </div>
              <div className="bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-xl p-2.5 sm:p-3 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none">
                <span className="text-[11px] text-[#64748d] dark:text-[#8a8f98] font-bold uppercase tracking-wider">Available Room Occupancy</span>
                <div className="text-lg font-black text-[#0d253d] dark:text-[#f7f8f8] mt-0.5">
                  {overviewData.key_ratios.avg_seat_utilization}
                </div>
                <div className="text-[11px] text-[#64748d] dark:text-[#8a8f98] font-semibold mt-0.5">Occupied room-periods / available capacity</div>
              </div>
              <div className="bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-xl p-2.5 sm:p-3 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none">
                <span className="text-[11px] text-[#64748d] dark:text-[#8a8f98] font-bold uppercase tracking-wider">Weekly Total Periods</span>
                <div className="text-lg font-black text-[#0d253d] dark:text-[#f7f8f8] mt-0.5">
                  {overviewData.key_ratios.weekly_total_periods}
                </div>
                <div className="text-[11px] text-indigo-600 dark:text-indigo-400 font-semibold mt-0.5">
                  Across {overviewData?.total_sections ?? 0} Sections
                </div>
              </div>
              <div className="bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-xl p-2.5 sm:p-3 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none">
                <span className="text-[11px] text-[#64748d] dark:text-[#8a8f98] font-bold uppercase tracking-wider">4th-Yr Protected SL/EL</span>
                <div className="text-lg font-black text-[#0d253d] dark:text-[#f7f8f8] mt-0.5">
                  {overviewData.key_ratios.sl_el_protected_hours} hrs
                </div>
                <div className="text-[11px] text-[#64748d] dark:text-[#8a8f98] font-semibold mt-0.5">Observed SL/EL periods; lock status not evaluated</div>
              </div>
            </div>
          )}

          <section className="grid grid-cols-1 gap-3 xl:grid-cols-2" aria-label="Analytics comparison and data quality">
            <div className="rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] bg-card p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-sm font-bold text-[#0d253d] dark:text-[#f7f8f8]">Compare timetable versions</h2>
                  <p className="mt-1 text-xs text-[#64748d] dark:text-[#8a8f98]">Differences use the same analytics definitions. Recorded clashes remain partial unless both audit records cover the required rules.</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <label className="sr-only" htmlFor="analytics-baseline-version">Baseline version</label>
                  <select id="analytics-baseline-version" aria-label="Baseline version" value={compareVersionId ?? ''} onChange={(event) => { comparisonSequence.current += 1; setComparison(null); setCompareVersionId(Number(event.target.value)); }} className="min-h-9 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-background px-2 text-xs text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">
                    {versions.filter((version) => version.id !== selectedVersionId).map((version) => <option key={version.id} value={version.id}>{version.version_label}</option>)}
                  </select>
                  <button type="button" onClick={compareSelectedVersions} disabled={comparisonBusy || compareVersionId == null || selectedVersionId == null} className="min-h-9 rounded-lg bg-primary px-3 text-xs font-semibold text-primary-foreground transition-colors hover:bg-primary-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:opacity-50 motion-reduce:transition-none">
                    {comparisonBusy ? 'Comparing…' : 'Compare to selected'}
                  </button>
                </div>
              </div>
              {comparison && (
                <div className="mt-4 overflow-x-auto">
                  <p className="mb-2 text-xs text-[#64748d] dark:text-[#8a8f98]" role="status">
                    {comparison.baseline_version_label} → {comparison.candidate_version_label}; {comparison.comparison_status} evidence.
                    {' '}Academic year: {comparison.context.academic_year}; policy snapshots: {comparison.context.policy}; solver: {comparison.context.solver_algorithm}; parameters: {comparison.context.solver_parameters}.
                    {' '}Room and faculty metrics use the current shared tenant master-data snapshot.
                  </p>
                  <table className="w-full min-w-[430px] text-left text-xs">
                    <thead className="text-[#64748d] dark:text-[#8a8f98]"><tr><th scope="col" className="py-2 font-semibold">Metric</th><th scope="col" className="py-2 font-semibold">Baseline</th><th scope="col" className="py-2 font-semibold">Selected</th><th scope="col" className="py-2 font-semibold">Change</th></tr></thead>
                    <tbody>{Object.entries(comparison.metrics).map(([key, item]) => <tr key={key} className="border-t border-[#e3e8ee] dark:border-[#23252a]"><th scope="row" className="py-2 font-medium text-[#0d253d] dark:text-[#f7f8f8]">{comparisonMetricLabels[key] ?? key.replaceAll('_', ' ')}</th><td className="py-2 text-[#64748d] dark:text-[#8a8f98]">{item.baseline ?? 'Not measured'}</td><td className="py-2 text-[#64748d] dark:text-[#8a8f98]">{item.candidate ?? 'Not measured'}</td><td className="py-2 font-semibold text-[#0d253d] dark:text-[#f7f8f8]">{item.delta == null ? <><span>{item.status.replaceAll('_', ' ')}</span>{item.reason && <span className="mt-1 block font-normal text-[#64748d] dark:text-[#8a8f98]">{item.reason}</span>}</> : `${item.delta > 0 ? '+' : ''}${item.delta}`}</td></tr>)}</tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] bg-card p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none" aria-labelledby="analytics-data-health-title">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 id="analytics-data-health-title" className="text-sm font-bold text-[#0d253d] dark:text-[#f7f8f8]">Data health &amp; planning cues</h2>
                <span className="text-[11px] text-[#64748d] dark:text-[#8a8f98]">Evidence-backed observations only</span>
              </div>
              <ul className="mt-3 grid gap-2 text-xs sm:grid-cols-2">
                <li className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Faculty assignments without a resolved instructor</span><strong className="mt-1 block text-[#0d253d] dark:text-[#f7f8f8]">{facultyData?.faculty_assignment_coverage.unassigned_teaching_entries ?? 'Not measured'}</strong></li>
                <li className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Sections missing approved quota targets</span><strong className="mt-1 block text-[#0d253d] dark:text-[#f7f8f8]">{curriculumData ? curriculumData.section_quota_tracker.filter((item) => item.target_quota == null).length : 'Not measured'}</strong></li>
                <li className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Unavailable venues excluded from occupancy</span><strong className="mt-1 block text-[#0d253d] dark:text-[#f7f8f8]">{spaceData?.unavailable_venues ?? 'Not measured'}</strong></li>
                <li className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Latest saved audit coverage</span><strong className="mt-1 block text-[#0d253d] dark:text-[#f7f8f8]">{auditHistory?.latest ? `${auditHistory.latest.status}; ${auditHistory.latest.rule_coverage.evaluated.length}/${auditHistory.latest.rule_coverage.required.length} rules` : 'No saved audit'}</strong></li>
                <li className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Analytics API /full ({fullRequestMetric?.scope === 'shared_redis_rolling_7d' ? 'shared 7-day' : fullRequestMetric ? 'process-local fallback' : 'telemetry'})</span><strong className="mt-1 block text-[#0d253d] dark:text-[#f7f8f8]">{fullRequestMetric ? `p50 ${fullRequestMetric.latency_ms_p50} ms · p95 ${fullRequestMetric.latency_ms_p95} ms` : 'No samples recorded'}</strong><span className="mt-1 block text-[#64748d] dark:text-[#8a8f98]">{fullRequestMetric ? `${fullRequestMetric.rolling_sample_count} samples · ${fullRequestMetric.percentile_method === 'fixed_histogram_bucket_upper_bound' ? 'histogram bucket estimates' : 'exact local sample percentiles'} · ${Math.round(fullRequestMetric.response_bytes_mean / 1024)} KB average response · ${fullRequestMetric.database_queries_mean ?? '—'} DB queries/request · ${fullRequestMetric.cache_hit_rate == null ? 'cache not sampled' : `${Math.round(fullRequestMetric.cache_hit_rate * 100)}% cache hits`}` : 'Telemetry is unavailable or no requests have been sampled yet'}</span></li>
              </ul>
              <p className="mt-3 border-t border-[#e3e8ee] dark:border-[#23252a] pt-3 text-xs text-[#64748d] dark:text-[#8a8f98]">
                {facultyData?.faculty_assignment_coverage.unassigned_teaching_entries ? 'Review unassigned teaching rows before using faculty workload for planning.' : 'Planning suggestions will appear when the selected version contains measured shortfalls.'}
                {spaceData?.scatter_fit.filter((point) => point.fit_status === 'capacity_shortfall').length ? ` ${spaceData.scatter_fit.filter((point) => point.fit_status === 'capacity_shortfall').length} venue assignments show capacity shortfalls; inspect venue details before changing assignments.` : ''}
              </p>
              {spaceData?.scatter_fit.some((point) => point.fit_status === 'capacity_shortfall') && (
                <details className="mt-3 rounded-lg border border-[#e3e8ee] dark:border-[#23252a]">
                  <summary className="cursor-pointer px-3 py-2 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">Review measured capacity shortfalls</summary>
                  <ul className="grid gap-2 border-t border-[#e3e8ee] dark:border-[#23252a] p-3 text-xs sm:grid-cols-2">
                    {spaceData.scatter_fit.filter((point) => point.fit_status === 'capacity_shortfall').slice(0, 10).map((point) => <li key={point.entry_id} className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><strong className="text-[#0d253d] dark:text-[#f7f8f8]">{point.section_name}</strong><span className="block text-[#64748d] dark:text-[#8a8f98]">{point.subject_code ?? 'Unmapped subject'} · {point.room_code}: {point.capacity ?? 'unknown'} seats for {point.strength ?? 'unknown'} students</span><span className="mt-1 block font-mono text-[#64748d] dark:text-[#8a8f98]">Source entry #{point.entry_id}</span></li>)}
                  </ul>
                  {spaceData.scatter_fit.filter((point) => point.fit_status === 'capacity_shortfall').length > 10 && <p className="px-3 pb-3 text-xs text-[#64748d] dark:text-[#8a8f98]">Showing 10 of {spaceData.scatter_fit.filter((point) => point.fit_status === 'capacity_shortfall').length}. Review the Space tab for the full dataset.</p>}
                </details>
              )}
            </div>
          </section>

          {/* 5-Domain Executive Health Deck */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
            {/* Domain 1: Space & Venues */}
            <button
              type="button"
              onClick={() => handleTabChange('space')}
              className="group text-left p-3.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none hover:border-blue-300 dark:hover:border-blue-700 transition-[width,height,background-color,border-color] cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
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
                  {overviewData?.available_rooms ?? '—'} available of {overviewData?.total_rooms ?? '—'} physical venues. Room audit: {overviewData?.clash_audit_status?.replaceAll('_', ' ').toLowerCase() ?? 'not measured'}.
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
              className="group text-left p-3.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none hover:border-purple-300 dark:hover:border-purple-700 transition-[width,height,background-color,border-color] cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-purple-500"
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
                  AICTE compliance: {overviewData?.aicte_compliance_status?.replaceAll('_', ' ').toLowerCase() ?? 'not evaluated'}. Assignment coverage: {facultyData?.faculty_assignment_coverage?.status?.replaceAll('_', ' ').toLowerCase() ?? 'not loaded'}.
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
              className="group text-left p-3.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none hover:border-emerald-300 dark:hover:border-emerald-700 transition-[width,height,background-color,border-color] cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500"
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
                  {curriculumData?.section_quota_tracker?.length ?? 0} section records. Quota targets and protected locks require approved policy evidence.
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
              className="group text-left p-3.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none hover:border-teal-300 dark:hover:border-teal-700 transition-[width,height,background-color,border-color] cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-500"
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
                  {welfareData?.idle_gaps_comparison?.filter((item) => item.observed_idle_gaps != null).length ?? 0} observed idle-gap groups. Transit and compactness targets are not approved.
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
              className="group text-left p-3.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none hover:border-indigo-300 dark:hover:border-indigo-700 transition-[width,height,background-color,border-color] cursor-pointer flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
            >
              <div>
                <div className="flex items-center justify-between mb-2">
                  <div className="p-2 rounded-xl bg-indigo-50 dark:bg-indigo-950/60 text-indigo-600 dark:text-indigo-400">
                    <Cpu className="w-4 h-4" />
                  </div>
                  <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-indigo-100/70 dark:bg-indigo-900/50 text-indigo-700 dark:text-indigo-300">
                    {overviewData?.total_clashes != null ? `${overviewData.total_clashes} recorded` : 'Not recorded'}
                  </span>
                </div>
                <h4 className="font-extrabold text-xs text-slate-900 dark:text-white">Solver Telemetry</h4>
                <p className="text-[11px] text-slate-500 mt-1 leading-snug">
                  Audit status: {overviewData?.clash_audit_status?.replaceAll('_', ' ').toLowerCase() ?? 'not evaluated'}. Solver run: {solverData?.solver_run?.status ?? 'not recorded'}.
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
            <div className="lg:col-span-5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none flex flex-col justify-between space-y-3">
              <div>
                <div className="flex items-center gap-2 mb-1.5">
                  <ShieldCheck className="w-4 h-4 text-emerald-600" />
                  <h3 className="font-extrabold text-sm text-slate-900 dark:text-white">
                    Institutional Invariant Guarantees
                  </h3>
                </div>
                <p className="text-[11px] text-slate-500 leading-relaxed mb-3">
                  Only recorded findings are shown here. This page does not certify all 15 constraints or claim a complete independent audit.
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
                    <span className="font-extrabold text-slate-600">Not evaluated</span>
                  </div>
                  <div className="flex items-center justify-between p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-800">
                    <span className="font-bold text-slate-700 dark:text-slate-300">HC-10 4th-Yr Self-Learning</span>
                    <span className="font-extrabold text-slate-600">{curriculumData?.protected_locks?.find((lock) => lock.code === 'HC-10')?.status ?? 'Not evaluated'}</span>
                  </div>
                  <div className="flex items-center justify-between p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-800">
                    <span className="font-bold text-slate-700 dark:text-slate-300">HC-11 Senior Leadership</span>
                    <span className="font-extrabold text-slate-600">Not evaluated</span>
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
          {spaceData && spaceData.room_assignment_coverage.status !== 'MEASURED' && spaceData.room_assignment_coverage.status !== 'NOT_MEASURED' && (
            <section role="status" aria-live="polite" className="flex items-start gap-3 rounded-xl border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] p-4 text-[#0d253d] dark:text-[#f7f8f8]">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#64748d] dark:text-[#8a8f98]" aria-hidden="true" />
              <div>
                <h3 className="text-sm font-semibold">Room assignments are incomplete</h3>
                <p className="mt-1 text-sm text-[#64748d] dark:text-[#8a8f98]">
                  {spaceData.room_assignment_coverage.room_assigned_entries.toLocaleString()} of {spaceData.room_assignment_coverage.scheduled_entries.toLocaleString()} scheduled entries have a room. Utilization charts include assigned entries in currently available venues; {spaceData.room_assignment_coverage.roomless_entries.toLocaleString()} entries still need room assignments.
                </p>
              </div>
            </section>
          )}
          {spaceData && spaceData.room_assignment_coverage.status === 'NOT_MEASURED' && (
            <section role="status" aria-live="polite" className="rounded-xl border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] p-4 text-sm text-[#64748d] dark:text-[#8a8f98]">
              Room assignment coverage is not measured because this version has no scheduled entry records.
            </section>
          )}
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

          {facultyData?.faculty_assignment_coverage && (
            <section className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none" aria-labelledby="faculty-data-health-heading">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 id="faculty-data-health-heading" className="text-sm font-bold text-[#0d253d] dark:text-[#f7f8f8]">Faculty assignment data health</h3>
                <span role="status" className="text-xs text-[#64748d] dark:text-[#8a8f98]">{facultyData.faculty_assignment_coverage.status.replaceAll('_', ' ').toLowerCase()}</span>
              </div>
              <p className="mt-1 text-xs text-[#64748d] dark:text-[#8a8f98]">Workload counts use normalized entry assignments first, then recorded legacy faculty IDs. Unassigned teaching entries are called out below.</p>
              <dl className="mt-3 grid grid-cols-1 gap-2 text-xs sm:grid-cols-3">
                <div className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><dt className="text-[#64748d] dark:text-[#8a8f98]">Normalized assignment entries</dt><dd className="mt-1 font-semibold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{facultyData.faculty_assignment_coverage.normalized_assignment_entries}</dd></div>
                <div className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><dt className="text-[#64748d] dark:text-[#8a8f98]">Legacy assignment entries</dt><dd className="mt-1 font-semibold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{facultyData.faculty_assignment_coverage.legacy_assignment_entries}</dd></div>
                <div className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><dt className="text-[#64748d] dark:text-[#8a8f98]">Unassigned teaching entries</dt><dd className="mt-1 font-semibold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{facultyData.faculty_assignment_coverage.unassigned_teaching_entries}</dd></div>
              </dl>
              {facultyData.faculty_assignment_coverage.unassigned_teaching_rows.length > 0 && (() => {
                const allRows = facultyData.faculty_assignment_coverage.unassigned_teaching_rows;
                const visibleRows = showAllUnassigned ? allRows : allRows.slice(0, 25);
                return (
                  <details className="mt-3 rounded-lg border border-[#e3e8ee] dark:border-[#23252a]">
                    <summary className="cursor-pointer px-3 py-2 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
                      Review unassigned source entries ({allRows.length})
                    </summary>
                    <div className="max-h-72 overflow-auto border-t border-[#e3e8ee] dark:border-[#23252a]">
                      <table className="w-full min-w-[480px] text-left text-xs">
                        <thead className="sticky top-0 z-10 bg-[#f6f9fc] text-[#64748d] dark:bg-[#141516] dark:text-[#8a8f98]">
                          <tr><th scope="col" className="px-3 py-2">Entry</th><th scope="col" className="px-3 py-2">Section</th><th scope="col" className="px-3 py-2">Subject</th><th scope="col" className="px-3 py-2">Slot</th></tr>
                        </thead>
                        <tbody>
                          {visibleRows.map((row) => (
                            <tr key={row.entry_id} className="border-t border-[#e3e8ee] dark:border-[#23252a]">
                              <td className="px-3 py-2 font-mono text-[#0d253d] dark:text-[#f7f8f8]">#{row.entry_id}</td>
                              <td className="px-3 py-2 text-[#0d253d] dark:text-[#f7f8f8]">{row.section}</td>
                              <td className="px-3 py-2 text-[#0d253d] dark:text-[#f7f8f8]">{row.subject} · {row.entry_type}</td>
                              <td className="px-3 py-2 text-[#64748d] dark:text-[#8a8f98]">{row.day ?? 'Day unknown'} {row.period ? `P${row.period}` : ''}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {allRows.length > 25 && (
                      <div className="flex items-center justify-between border-t border-[#e3e8ee] bg-[#f6f9fc] px-3 py-2 text-xs dark:border-[#23252a] dark:bg-[#141516]">
                        <span className="text-[#64748d] dark:text-[#8a8f98]">Showing {visibleRows.length} of {allRows.length}</span>
                        <button
                          type="button"
                          onClick={() => setShowAllUnassigned((prev) => !prev)}
                          className="font-semibold text-[#533afd] hover:underline dark:text-indigo-300"
                        >
                          {showAllUnassigned ? 'Show first 25' : `Show all (${allRows.length})`}
                        </button>
                      </div>
                    )}
                  </details>
                );
              })()}
            </section>
          )}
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
            <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none">
              <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight mb-1">
                Pedagogical Spaced Repetition & Lecture Distribution (SC-04)
              </h3>
              <p className="text-[11px] text-slate-500 mb-4">
                Core theory lectures scheduled across alternating days (Mon-Wed-Fri or Tue-Thu-Sat) to maximize spaced memory retention.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                {curriculumData.spaced_repetition.map((item, idx) => (
                  <div key={idx} className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-700">
                    <span className="text-xs font-bold text-slate-700 dark:text-slate-300">{item.pattern}</span>
                    <div className="flex items-baseline gap-2 mt-2">
                      <span className="text-2xl font-black text-blue-600 dark:text-blue-400">{item.percentage}%</span>
                      <span className="text-[11px] text-slate-500">
                        {item.target != null ? `Target: ${item.target}%` : 'Target not configured'}
                      </span>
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
          <div className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none">
            <div className="flex items-center gap-2 mb-1">
              <Footprints className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
              <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
                Campus Block Locality & Physical Transit Burden (SC-07)
              </h3>
            </div>
            <p className="text-[11px] text-slate-500 mb-4">
              Recorded consecutive-period room changes for this version. Lunch-decoupling policy is not evaluated by this report.
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {(welfareData?.campus_transit_burden || []).map((t, idx) => (
                <div key={idx} className="p-4 rounded-2xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-700">
                  <div className="text-xs font-bold text-slate-800 dark:text-slate-200">{t.transition}</div>
                  <div className="mt-2 text-[11px] text-slate-500">
                    Frequency: <span className="font-bold text-slate-700 dark:text-slate-300">{t.frequency_weekly} / week</span>
                  </div>
                  <div className="mt-1 flex items-center gap-1.5 text-xs font-bold text-emerald-600 dark:text-emerald-400">
                    <span className="text-slate-500">{t.status?.replaceAll('_', ' ').toLowerCase() ?? 'Not evaluated'}</span>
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
          {validationStatus === 'unavailable' && <p role="status" className="text-xs text-[#64748d] dark:text-[#8a8f98]">Clash distribution report unavailable for this version. Other analytics were loaded independently.</p>}
          {validationStatus === 'empty' && <p role="status" className="text-xs text-[#64748d] dark:text-[#8a8f98]">This version has no entries to validate. Clash counts are not presented as a zero-clash result.</p>}
          {clashDetails.length > 0 && (() => {
            const visibleClashes = showAllClashes ? clashDetails : clashDetails.slice(0, 15);
            return (
              <section className="overflow-hidden rounded-2xl border border-[#e3e8ee] bg-white shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none" aria-labelledby="clash-details-title">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#e3e8ee] p-4 dark:border-[#23252a]">
                  <div>
                    <h2 id="clash-details-title" className="text-sm font-bold text-[#0d253d] dark:text-[#f7f8f8]">Recorded validation findings</h2>
                    <p className="mt-1 text-xs text-[#64748d] dark:text-[#8a8f98]">Only the findings returned by the current ConflictChecker are listed. This does not establish full hard-rule coverage.</p>
                  </div>
                  <span className="rounded-full bg-[#f6f9fc] px-2.5 py-0.5 text-xs font-semibold tabular-nums text-[#0d253d] dark:bg-[#141516] dark:text-[#f7f8f8]">{clashDetails.length} findings</span>
                </div>
                <div className="max-h-80 overflow-auto">
                  <table className="w-full min-w-[660px] text-left text-xs">
                    <thead className="sticky top-0 z-10 bg-[#f6f9fc] text-[#64748d] dark:bg-[#141516] dark:text-[#8a8f98]">
                      <tr><th scope="col" className="px-3 py-2">Rule</th><th scope="col" className="px-3 py-2">Day / period</th><th scope="col" className="px-3 py-2">Sections / subject</th><th scope="col" className="px-3 py-2">Finding</th></tr>
                    </thead>
                    <tbody>
                      {visibleClashes.map((detail, index) => (
                        <tr key={`${detail.clash_type}-${detail.day}-${detail.period}-${index}`} className="border-t border-[#e3e8ee] dark:border-[#23252a]">
                          <td className="px-3 py-2 font-semibold text-[#0d253d] dark:text-[#f7f8f8]">{detail.clash_type}</td>
                          <td className="px-3 py-2 text-[#64748d] dark:text-[#8a8f98]">{detail.day} P{detail.period}</td>
                          <td className="px-3 py-2 text-[#0d253d] dark:text-[#f7f8f8]">{detail.section_a} {detail.subject_a && `· ${detail.subject_a}`}<br />{detail.section_b} {detail.subject_b && `· ${detail.subject_b}`}</td>
                          <td className="px-3 py-2 text-[#64748d] dark:text-[#8a8f98]">{detail.message}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {clashDetails.length > 15 && (
                  <div className="flex items-center justify-between border-t border-[#e3e8ee] bg-[#f6f9fc] px-4 py-2 text-xs dark:border-[#23252a] dark:bg-[#141516]">
                    <span className="text-[#64748d] dark:text-[#8a8f98]">Showing {visibleClashes.length} of {clashDetails.length}</span>
                    <button
                      type="button"
                      onClick={() => setShowAllClashes((prev) => !prev)}
                      className="font-semibold text-[#533afd] hover:underline dark:text-indigo-300"
                    >
                      {showAllClashes ? 'Show first 15' : `Show all (${clashDetails.length})`}
                    </button>
                  </div>
                )}
              </section>
            );
          })()}

          <section className="rounded-2xl border border-[#e3e8ee] bg-white p-4 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none" aria-labelledby="audit-history-title">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
            <h2 id="audit-history-title" className="text-sm font-bold text-[#0d253d] dark:text-[#f7f8f8]">Persisted validation audit history</h2>
                <p className="mt-1 text-xs text-[#64748d] dark:text-[#8a8f98]">Each run records ConflictChecker coverage, tenant-scoped source and policy hashes, and an evidence hash. The current rule coverage is partial, so it cannot pass the zero-clash gate.</p>
              </div>
              <button type="button" onClick={runIndependentAudit} disabled={auditBusy || selectedVersionId == null} className="min-h-9 rounded-lg bg-primary px-3 text-xs font-semibold text-primary-foreground transition-colors hover:bg-primary-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 disabled:opacity-50 motion-reduce:transition-none">
                {auditBusy ? 'Validating…' : 'Run & save validation'}
              </button>
            </div>
            {auditMessage && <p role="status" className="mt-3 text-xs text-[#64748d] dark:text-[#8a8f98]">{auditMessage}</p>}
            {auditHistory?.latest ? (
              <div className="mt-3 grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Latest status</span><strong className="mt-1 block text-[#0d253d] dark:text-[#f7f8f8]">{auditHistory.latest.status.toUpperCase()}</strong></div>
                <div className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Rule coverage</span><strong className="mt-1 block text-[#0d253d] dark:text-[#f7f8f8]">{auditHistory.latest.rule_coverage.evaluated.length}/{auditHistory.latest.rule_coverage.required.length} required rules</strong></div>
                <div className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Hard findings</span><strong className="mt-1 block text-[#0d253d] dark:text-[#f7f8f8]">{auditHistory.latest.summary.hard_violations ?? 'Not measured'}</strong></div>
                <div className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3"><span className="block text-[#64748d] dark:text-[#8a8f98]">Evidence SHA-256</span><code className="mt-1 block truncate text-[#0d253d] dark:text-[#f7f8f8]" title={auditHistory.latest.evidence_sha256}>{auditHistory.latest.evidence_sha256.slice(0, 16)}…</code></div>
              </div>
            ) : (
              <p className="mt-3 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3 text-xs text-[#64748d] dark:text-[#8a8f98]">{auditHistory ? 'No persisted audit exists for this version yet.' : 'Loading audit history…'}</p>
            )}
            {auditHistory && auditHistory.runs.length > 1 && <p className="mt-2 text-xs text-[#64748d] dark:text-[#8a8f98]">{auditHistory.runs.length} recent audit runs are retained for this version.</p>}
          </section>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <SolverConvergenceChart data={solverData?.solver_convergence || []} />
            <MultiAgentDecisionsChart data={solverData?.agent_decisions || []} />
          </div>

          {/* Recorded solver evidence */}
          <div className="p-5 rounded-2xl bg-linear-to-r from-blue-900/10 via-indigo-900/10 to-purple-900/10 border border-blue-200/80 dark:border-blue-900/40">
            <div className="flex items-center gap-2 mb-2">
              <Sparkles className="w-4 h-4 text-blue-600 dark:text-blue-400" />
              <h4 className="text-sm font-extrabold text-slate-900 dark:text-slate-100">
                Solver Run Evidence
              </h4>
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed mb-3">
              {solverData?.solver_run ? `Run ${solverData.solver_run.id}: ${solverData.solver_run.status} using ${solverData.solver_run.algorithm}.` : 'No solver run is linked to this timetable version.'} Detailed iteration telemetry: {solverData?.solver_convergence_status?.replaceAll('_', ' ').toLowerCase() ?? 'not measured'}. Agent decisions: {solverData?.agent_decisions_status?.replaceAll('_', ' ').toLowerCase() ?? 'not measured'}.
            </p>
            {solverData?.solver_run_events && solverData.solver_run_events.length > 0 && (
              <details className="mb-3 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-card">
                <summary className="cursor-pointer px-3 py-2 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary">Solver job status timeline ({solverData.solver_run_events.length} events)</summary>
                <ol className="grid gap-2 border-t border-[#e3e8ee] dark:border-[#23252a] p-3 sm:grid-cols-2">
                  {solverData.solver_run_events.map((event) => <li key={event.sequence} className="rounded-lg bg-[#f6f9fc] dark:bg-[#141516] p-3 text-xs"><strong className="text-[#0d253d] dark:text-[#f7f8f8]">{event.event_type.replaceAll('_', ' ')}</strong><span className="ml-2 rounded-full border border-[#e3e8ee] dark:border-[#23252a] px-2 py-0.5 text-[#64748d] dark:text-[#8a8f98]">{event.status}</span><time className="mt-1 block text-[#64748d] dark:text-[#8a8f98]">{event.at ? new Date(event.at).toLocaleString() : 'Time not recorded'}</time></li>)}
                </ol>
                <p className="px-3 pb-3 text-[11px] text-[#64748d] dark:text-[#8a8f98]">This is durable job status history; no per-iteration incumbent or bound samples are stored yet.</p>
              </details>
            )}
            <div className="flex flex-wrap gap-2 text-[11px] font-mono">
              {(solverData?.constraint_radar || []).map((rule) => (
                <span key={rule.constraint} className="px-2 py-1 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300">
                  {rule.constraint}: {rule.violations == null ? 'Not measured' : `${rule.violations} recorded findings`}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}
      </motion.div>
      </AnimatePresence>
    </div>
  );
}
