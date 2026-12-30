'use client';

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { motion, useReducedMotion } from 'motion/react';
import {
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
} from 'recharts';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  Copy,
  Download,
  ExternalLink,
  FileDiff,
  FileJson,
  GitBranch,
  History,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import {
  academicPolicyApi,
  AcademicPolicyDecisionPayload,
  AcademicPolicyProposalPayload,
  AcademicPolicyReadiness,
  AcademicPolicyScope,
  AcademicPolicyTopicMetadata,
  AcademicPolicyVersion,
  ApprovedBellCalendar,
  getApiBaseUrl,
  timetableApi,
} from '@/lib/api';
import { AUTH_STATE_EVENT, fetchCurrentUser } from '@/lib/auth';
import { getSavedState, saveState } from '@/lib/persistence';
import { MAX_CALENDAR_PERIODS } from '@/lib/calendarLimits';
import {
  PolicyProvenanceFilter,
  useAcademicPolicyUiStore,
} from '@/lib/governanceUiStore';
import {
  UI_CARD,
  UI_GHOST_BTN,
  UI_INPUT,
  UI_PRIMARY_BTN,
  UI_SECONDARY_BTN,
  UI_SURFACE,
} from '@/components/onboarding/onboardingPresets';
import {
  ChartFrame,
  ConfirmDialog,
  downloadFile,
  GOV_CONTROL,
  KpiTile,
  StatusPill,
  toCsv,
} from '@/components/governance/GovernancePrimitives';

type Identity = { username: string; role: string };
type AcademicYear = { id: number; year: number; semester: number; label?: string | null; is_current: boolean };
type Shift = { code: string; name?: string; is_active?: boolean };
type CalendarRow = { day: string; period: number | null; is_blocked?: boolean };
type ShiftCalendar = { shift: Shift; rows: CalendarRow[]; calendar: ApprovedBellCalendar | null; issue?: string };
type DecisionFields = { reason: string; source_evidence: string };
type SlotDraft = { day: string; period: string };
type QuotaDraft = { sectionId: string; periods: string };
type TasDraft = { groupId: string; sectionIds: string; subjectCode: string; componentType: 'L' | 'T' | 'P'; periods: string; sourceRef: string; roomCode: string };
type GpuRoomDraft = { subjectCode: string; roomCodes: string };
type CadreLimitDraft = { cadre: string; weeklyLimit: string };

const EDITOR_ROLES = new Set(['ADMIN', 'INSTITUTION_ADMIN', 'SUPER_ADMIN', 'HOD', 'DEPT_COORDINATOR']);
const APPROVER_ROLES = new Set(['ADMIN', 'INSTITUTION_ADMIN', 'SUPER_ADMIN']);
const WEEKDAY_ORDER = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'];
const POLICY_TOPICS = [
  'COUNSELLING',
  'YEAR3_SL',
  'YEAR4_SL',
  'CREDITS',
  'LIBRARY',
  'SAT_P8',
  'LAB_SPAN',
  'WEEKLY_QUOTAS',
  'MINORS',
  'GPU_ROOMS',
  'TAS',
  'RELIEF',
  'BELL_TIMES',
] as const;

const TOPIC_LABELS: Record<string, string> = {
  COUNSELLING: 'Counselling slot',
  YEAR3_SL: 'Year 3 SL / EL',
  YEAR4_SL: 'Year 4 SL / EL',
  CREDITS: 'Credits manifest',
  LIBRARY: 'Library periods',
  SAT_P8: 'Saturday P8 rule',
  LAB_SPAN: 'Continuous lab span',
  WEEKLY_QUOTAS: 'Weekly quotas',
  MINORS: 'Minors & Honors',
  GPU_ROOMS: 'GPU lab rooms',
  TAS: 'Shared (TAS)',
  RELIEF: 'Faculty relief caps',
  BELL_TIMES: 'Bell times & shifts',
};

const PROVENANCE_SEED = 'AUTOMATED_SEED_PLACEHOLDERS_REQUIRE_OWNER_VERIFICATION';
const PROVENANCE_CHAIN = 'RECORDED_EVENT_CHAIN_EXTERNAL_EVIDENCE_NOT_VERIFIED';

const DONUT_COLORS: Record<string, string> = {
  SEED: '#f59e0b',
  APPROVED: '#10b981',
  PROPOSED: '#0ea5e9',
  REVIEWED: '#533afd',
  CLOSED: '#94a3b8',
};

function calendarFromRows(rows: CalendarRow[]): { calendar: ApprovedBellCalendar | null; issue?: string } {
  const days = [...new Set(rows.map((row) => String(row.day || '').trim().toUpperCase().slice(0, 3)).filter(Boolean))]
    .sort((left, right) => WEEKDAY_ORDER.indexOf(left) - WEEKDAY_ORDER.indexOf(right));
  const coordinates = [...new Set(rows
    .filter((row) => Number.isInteger(row.period) && Number(row.period) > 0)
    .map((row) => `${String(row.day).trim().toUpperCase().slice(0, 3)}:${Number(row.period)}`))]
    .map((key) => {
      const [day, period] = key.split(':');
      return { day, period: Number(period) };
    })
    .sort((a, b) => WEEKDAY_ORDER.indexOf(a.day) - WEEKDAY_ORDER.indexOf(b.day) || a.period - b.period);

  if (!days.length || !coordinates.length) {
    return { calendar: null, issue: 'This shift has no saved teaching-period coordinates for the selected year.' };
  }

  const periodsByDay = new Map<string, number[]>();
  coordinates.forEach(({ day, period }) => periodsByDay.set(day, [...(periodsByDay.get(day) || []), period]));
  for (const day of days) {
    const periods = periodsByDay.get(day) || [];
    if (!periods.length || periods.some((period, index) => period !== index + 1)) {
      return { calendar: null, issue: `${day} must have contiguous saved periods beginning at P1 before it can be proposed.` };
    }
  }

  return {
    calendar: {
      working_days: days,
      daily_periods: Math.max(...coordinates.map((item) => item.period)),
      periods: coordinates,
    },
  };
}

function sortedScope(scope: AcademicPolicyScope): AcademicPolicyScope {
  return {
    program_codes: [...scope.program_codes].map((item) => item.trim()).filter(Boolean).sort(),
    cohort_years: [...scope.cohort_years].sort((a, b) => a - b),
    section_ids: [...scope.section_ids].sort((a, b) => a - b),
    components: [...scope.components].sort(),
  };
}

function sameScope(left: AcademicPolicyScope, right: AcademicPolicyScope): boolean {
  return JSON.stringify(sortedScope(left)) === JSON.stringify(sortedScope(right));
}

function parsePositiveIds(raw: string): number[] | null {
  if (!raw.trim()) return [];
  const values = raw.split(',').map((item) => item.trim());
  const parsed = values.map(Number);
  if (parsed.some((value) => !Number.isInteger(value) || value < 1)) return null;
  return [...new Set(parsed)].sort((a, b) => a - b);
}

function formatScopeLabel(scope: AcademicPolicyScope): string {
  const parts: string[] = [];
  if (scope.section_ids.length) parts.push(`${scope.section_ids.length} section(s)`);
  if (scope.cohort_years.length) parts.push(`year ${scope.cohort_years.join(', ')}`);
  if (scope.program_codes.length) parts.push(scope.program_codes.join(', '));
  if (scope.components.length) parts.push(scope.components.join('/'));
  return parts.length ? parts.join(' · ') : 'institution-wide';
}

function formatParamValue(val: unknown): string {
  if (val === null || val === undefined) return '—';
  if (typeof val === 'boolean') return val ? 'Yes' : 'No';
  if (typeof val === 'number' || typeof val === 'string') return String(val);
  if (Array.isArray(val)) {
    if (val.length === 0) return 'None';
    if (val.every((x) => typeof x === 'string' || typeof x === 'number')) return val.join(', ');
    if (val.length <= 6 && val.every((x) => x && typeof x === 'object' && 'day' in x && 'period' in x)) {
      return val.map((x) => `${(x as { day: string }).day} P${(x as { period: number }).period}`).join(', ');
    }
    return `${val.length} item(s)`;
  }
  if (typeof val === 'object') {
    const keys = Object.keys(val as Record<string, unknown>);
    return `${keys.length} key(s): ${keys.slice(0, 4).join(', ')}${keys.length > 4 ? '…' : ''}`;
  }
  return String(val);
}

function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

export default function AcademicPoliciesPage() {
  const prefersReduced = useReducedMotion();
  const ui = useAcademicPolicyUiStore();
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [years, setYears] = useState<AcademicYear[]>([]);
  const [academicYearId, setAcademicYearId] = useState<number | null>(null);
  const [versions, setVersions] = useState<AcademicPolicyVersion[]>([]);
  const [topicMetadata, setTopicMetadata] = useState<AcademicPolicyTopicMetadata['parameter_schemas']>({});
  const [topicMetadataError, setTopicMetadataError] = useState<string | null>(null);
  const [topicMetadataRetry, setTopicMetadataRetry] = useState(0);

  // Proposal form state
  const [topic, setTopic] = useState<(typeof POLICY_TOPICS)[number]>('BELL_TIMES');
  const [parametersJson, setParametersJson] = useState('{\n  \n}');
  const [counsellingDay, setCounsellingDay] = useState('');
  const [counsellingPeriod, setCounsellingPeriod] = useState('');
  const [satP8Blocked, setSatP8Blocked] = useState(true);
  const [labSpanLimit, setLabSpanLimit] = useState('');
  const [slSlots, setSlSlots] = useState<SlotDraft[]>([{ day: '', period: '' }]);
  const [quotaDrafts, setQuotaDrafts] = useState<QuotaDraft[]>([{ sectionId: '', periods: '' }]);
  const [minorDays, setMinorDays] = useState<string[]>([]);
  const [minorPeriods, setMinorPeriods] = useState('');
  const [minorScopeMode, setMinorScopeMode] = useState<'global' | 'section_enrollment'>('global');
  const [libraryDrafts, setLibraryDrafts] = useState<QuotaDraft[]>([{ sectionId: '', periods: '' }]);
  const [libraryDays, setLibraryDays] = useState<string[]>([]);
  const [libraryPeriods, setLibraryPeriods] = useState('');
  const [creditsCount, setCreditsCount] = useState('');
  const [creditsDigest, setCreditsDigest] = useState('');
  const [creditsSourceRef, setCreditsSourceRef] = useState('');
  const [gpuRoomDrafts, setGpuRoomDrafts] = useState<GpuRoomDraft[]>([{ subjectCode: '', roomCodes: '' }]);
  const [tasDrafts, setTasDrafts] = useState<TasDraft[]>([{ groupId: '', sectionIds: '', subjectCode: '', componentType: 'L', periods: '', sourceRef: '', roomCode: '' }]);
  const [reliefFacultyCount, setReliefFacultyCount] = useState('');
  const [reliefDigest, setReliefDigest] = useState('');
  const [reliefSourceRef, setReliefSourceRef] = useState('');
  const [cadreLimits, setCadreLimits] = useState<CadreLimitDraft[]>([{ cadre: '', weeklyLimit: '' }]);
  const [notApplicable, setNotApplicable] = useState(false);
  const [notApplicableReason, setNotApplicableReason] = useState('');
  const [shiftCalendars, setShiftCalendars] = useState<ShiftCalendar[]>([]);
  const [selectedShifts, setSelectedShifts] = useState<string[]>([]);
  const [scopeMode, setScopeMode] = useState<'unset' | 'institution' | 'selected'>('unset');
  const [programCodes, setProgramCodes] = useState('');
  const [cohortYears, setCohortYears] = useState('');
  const [sectionIds, setSectionIds] = useState('');
  const [components, setComponents] = useState<AcademicPolicyScope['components']>([]);
  const [ruleVersion, setRuleVersion] = useState('');
  const [effectiveFrom, setEffectiveFrom] = useState('');
  const [effectiveTo, setEffectiveTo] = useState('');
  const [sourceAuthority, setSourceAuthority] = useState('');
  const [proposalReason, setProposalReason] = useState('');

  // Inbox & interactive controls
  const [decisionFields, setDecisionFields] = useState<Record<number, DecisionFields>>({});
  const [showHistory, setShowHistory] = useState(false);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [topicFilter, setTopicFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'NEEDS_ACTION' | 'APPROVED'>('NEEDS_ACTION');
  const [searchText, setSearchText] = useState('');
  const [page, setPage] = useState(1);
  const [expandedHistory, setExpandedHistory] = useState<Set<number>>(new Set());
  const [loadingHistory, setLoadingHistory] = useState<Set<number>>(new Set());
  const [expandedDiffs, setExpandedDiffs] = useState<Set<number>>(new Set());
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [confirmDecision, setConfirmDecision] = useState<{ version: AcademicPolicyVersion; action: 'REJECTED' | 'REVOKED' } | null>(null);

  // Live readiness check state
  const [readinessDate, setReadinessDate] = useState(todayIso);
  const [readinessLoading, setReadinessLoading] = useState(false);
  const [readinessResult, setReadinessResult] = useState<AcademicPolicyReadiness | null>(null);
  const [readinessError, setReadinessError] = useState<string | null>(null);

  const [loading, setLoading] = useState(true);
  const [loadingCalendars, setLoadingCalendars] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const policyRequestRef = useRef(0);
  const calendarRequestRef = useRef(0);
  const selectedYearRef = useRef<number | null>(null);
  const initialLoadRef = useRef(false);
  const pageRequestRef = useRef(0);
  const proposalSectionRef = useRef<HTMLElement | null>(null);

  const canEdit = EDITOR_ROLES.has(String(identity?.role || '').toUpperCase());
  const currentPolicyStatuses = useMemo(() => new Set(['PROPOSED', 'REVIEWED', 'APPROVED']), []);

  const matchingVersions = useMemo(() => {
    const query = searchText.trim().toLowerCase();
    return [...versions]
      .filter((version) => topicFilter === 'ALL' || version.topic === topicFilter)
      .filter((version) => showHistory || currentPolicyStatuses.has(version.status))
      .filter(
        (version) =>
          statusFilter === 'ALL' ||
          (statusFilter === 'NEEDS_ACTION' && ['PROPOSED', 'REVIEWED'].includes(version.status)) ||
          (statusFilter === 'APPROVED' && version.status === 'APPROVED'),
      )
      .filter((version) => {
        if (ui.provenanceFilter === 'SEED_PLACEHOLDER') {
          return version.approval_provenance_status === PROVENANCE_SEED;
        }
        if (ui.provenanceFilter === 'RECORDED_CHAIN') {
          return version.approval_provenance_status !== PROVENANCE_SEED;
        }
        return true;
      })
      .filter(
        (version) =>
          !query ||
          [
            version.topic,
            version.rule_version,
            version.proposer_email,
            version.source_authority,
            version.proposal_reason,
            version.status,
          ].some((value) => String(value || '').toLowerCase().includes(query)),
      )
      .sort((left, right) => right.id - left.id);
  }, [versions, topicFilter, showHistory, currentPolicyStatuses, statusFilter, ui.provenanceFilter, searchText]);

  const pageSize = 20;
  const pageCount = Math.max(1, Math.ceil(matchingVersions.length / pageSize));
  const safePage = Math.min(page, pageCount);
  const visibleVersions = matchingVersions.slice((safePage - 1) * pageSize, safePage * pageSize);

  const currentVersions = useMemo(
    () => versions.filter((v) => currentPolicyStatuses.has(v.status)),
    [versions, currentPolicyStatuses],
  );
  const historicalCount = historyLoaded
    ? versions.filter((v) => !currentPolicyStatuses.has(v.status) && (topicFilter === 'ALL' || v.topic === topicFilter)).length
    : 0;
  const needsActionCount = versions.filter((v) => ['PROPOSED', 'REVIEWED'].includes(v.status)).length;
  const approvedCount = versions.filter((v) => v.status === 'APPROVED').length;
  const seedPlaceholderCount = currentVersions.filter((v) => v.approval_provenance_status === PROVENANCE_SEED).length;

  const selectedCalendarsReady =
    selectedShifts.length > 0 &&
    selectedShifts.every((code) => shiftCalendars.some((value) => value.shift.code === code && value.calendar));

  const satP8CalendarsReady =
    !loadingCalendars &&
    shiftCalendars.length > 0 &&
    shiftCalendars.every(({ calendar }) =>
      Boolean(
        calendar?.periods.some(
          (slot) => String(slot.day).trim().toUpperCase().slice(0, 3) === 'SAT' && slot.period === 8,
        ),
      ),
    );

  // 13-topic live coverage summary
  const topicCoverage = useMemo(() => {
    return POLICY_TOPICS.map((t) => {
      const rows = versions.filter((v) => v.topic === t && currentPolicyStatuses.has(v.status));
      const approved = rows.find((v) => v.status === 'APPROVED');
      const pending = rows.filter((v) => ['PROPOSED', 'REVIEWED'].includes(v.status));
      const isSeed = approved?.approval_provenance_status === PROVENANCE_SEED;
      let state: 'verified' | 'seed' | 'pending' | 'missing' = 'missing';
      if (pending.length > 0) state = 'pending';
      else if (approved && isSeed) state = 'seed';
      else if (approved) state = 'verified';
      return {
        topic: t,
        label: TOPIC_LABELS[t] || t,
        state,
        pendingCount: pending.length,
        approvedRev: approved?.revision ?? null,
        totalCount: rows.length,
      };
    });
  }, [versions, currentPolicyStatuses]);

  const donutData = useMemo(() => {
    const counts = {
      APPROVED: currentVersions.filter((v) => v.status === 'APPROVED' && v.approval_provenance_status !== PROVENANCE_SEED).length,
      SEED: currentVersions.filter((v) => v.status === 'APPROVED' && v.approval_provenance_status === PROVENANCE_SEED).length,
      PROPOSED: currentVersions.filter((v) => v.status === 'PROPOSED').length,
      REVIEWED: currentVersions.filter((v) => v.status === 'REVIEWED').length,
    };
    return [
      { key: 'APPROVED', name: 'Owner-recorded approved', value: counts.APPROVED },
      { key: 'SEED', name: 'Placeholder seed', value: counts.SEED },
      { key: 'PROPOSED', name: 'Proposed', value: counts.PROPOSED },
      { key: 'REVIEWED', name: 'Reviewed', value: counts.REVIEWED },
    ].filter((d) => d.value > 0);
  }, [currentVersions]);

  const copyText = (id: string, text: string) => {
    if (typeof navigator === 'undefined' || !navigator.clipboard) return;
    void navigator.clipboard.writeText(text).then(() => {
      setCopiedId(id);
      setTimeout(() => setCopiedId((curr) => (curr === id ? null : curr)), 1600);
    });
  };

  const resetTopicDrafts = () => {
    setParametersJson('{\n  \n}');
    setCounsellingDay('');
    setCounsellingPeriod('');
    setLabSpanLimit('');
    setSatP8Blocked(true);
    setSlSlots([{ day: '', period: '' }]);
    setQuotaDrafts([{ sectionId: '', periods: '' }]);
    setMinorDays([]);
    setMinorPeriods('');
    setMinorScopeMode('global');
    setLibraryDrafts([{ sectionId: '', periods: '' }]);
    setLibraryDays([]);
    setLibraryPeriods('');
    setCreditsCount('');
    setCreditsDigest('');
    setCreditsSourceRef('');
    setGpuRoomDrafts([{ subjectCode: '', roomCodes: '' }]);
    setTasDrafts([{ groupId: '', sectionIds: '', subjectCode: '', componentType: 'L', periods: '', sourceRef: '', roomCode: '' }]);
    setReliefFacultyCount('');
    setReliefDigest('');
    setReliefSourceRef('');
    setCadreLimits([{ cadre: '', weeklyLimit: '' }]);
    setNotApplicable(false);
    setNotApplicableReason('');
  };

  const cloneIntoProposal = (version: AcademicPolicyVersion) => {
    const t = version.topic as (typeof POLICY_TOPICS)[number];
    if (POLICY_TOPICS.includes(t)) {
      resetTopicDrafts();
      setTopic(t);
    }
    const isInst =
      !version.scope.program_codes.length &&
      !version.scope.cohort_years.length &&
      !version.scope.section_ids.length &&
      !version.scope.components.length;
    if (isInst) {
      setScopeMode('institution');
    } else {
      setScopeMode('selected');
      setProgramCodes(version.scope.program_codes.join(', '));
      setCohortYears(version.scope.cohort_years.join(', '));
      setSectionIds(version.scope.section_ids.join(', '));
      setComponents([...version.scope.components]);
    }
    setRuleVersion(`${version.rule_version}-rev${version.revision + 1}`);
    setEffectiveFrom(version.effective_from);
    setEffectiveTo(version.effective_to);
    setSourceAuthority(version.source_authority);
    setProposalReason(`Successor proposal replacing ${version.topic} revision ${version.revision}.`);

    const p = version.parameters as Record<string, unknown>;
    if (p.applicable === false) {
      setNotApplicable(true);
      setNotApplicableReason(String(p.not_applicable_reason || ''));
    } else if (t === 'COUNSELLING') {
      setCounsellingDay(String(p.day || ''));
      setCounsellingPeriod(String(p.period || ''));
    } else if (t === 'SAT_P8') {
      setSatP8Blocked(Boolean(p.blocked ?? true));
    } else if (t === 'LAB_SPAN') {
      setLabSpanLimit(String(p.max_continuous_periods || ''));
    } else if ((t === 'YEAR3_SL' || t === 'YEAR4_SL') && Array.isArray(p.allowed_slots)) {
      setSlSlots(
        (p.allowed_slots as Array<{ day?: string; period?: number }>).map((s) => ({
          day: String(s.day || ''),
          period: String(s.period || ''),
        })),
      );
    } else if (t === 'CREDITS') {
      setCreditsCount(String(p.component_count || ''));
      setCreditsDigest(String(p.component_manifest_sha256 || ''));
      setCreditsSourceRef(String(p.source_ref || ''));
    } else if (t === 'RELIEF') {
      setReliefFacultyCount(String(p.faculty_count || ''));
      setReliefDigest(String(p.faculty_manifest_sha256 || ''));
      setReliefSourceRef(String(p.source_ref || ''));
      if (p.limits_by_cadre && typeof p.limits_by_cadre === 'object') {
        const rows = Object.entries(p.limits_by_cadre as Record<string, { weekly_limit?: number }>).map(([cadre, v]) => ({
          cadre,
          weeklyLimit: String(v?.weekly_limit ?? ''),
        }));
        if (rows.length) setCadreLimits(rows);
      }
    } else {
      setParametersJson(JSON.stringify(p, null, 2));
    }
    proposalSectionRef.current?.scrollIntoView({ behavior: prefersReduced ? 'auto' : 'smooth', block: 'start' });
    setNotice(`Pre-filled proposal form from ${version.topic} revision ${version.revision}. Update owner evidence before saving.`);
  };

  const loadPolicies = useCallback(async (yearId: number, includeClosed = false) => {
    const requestId = ++policyRequestRef.current;
    const result = await academicPolicyApi.list(yearId, false, !includeClosed);
    if (requestId !== policyRequestRef.current || selectedYearRef.current !== yearId) return;
    setVersions(result.data);
    setHistoryLoaded(includeClosed);
  }, []);

  const loadCalendars = useCallback(async (yearId: number) => {
    const requestId = ++calendarRequestRef.current;
    setLoadingCalendars(true);
    setShiftCalendars([]);
    setSelectedShifts([]);
    try {
      const shiftResult = await timetableApi.getCalendarShifts(yearId);
      const shifts: Shift[] = (shiftResult.data || [])
        .filter((shift) => shift.is_active !== false)
        .map((shift) => ({ code: shift.code, name: shift.name, is_active: shift.is_active }));
      const values = await Promise.all(
        shifts.map(async (shift) => {
          const result = await timetableApi.getPeriodConfigs(shift.code, yearId);
          const rows = (result.data || []).map((row) => ({
            day: row.day,
            period: Number.isInteger(row.period) && row.period > 0 ? row.period : null,
            is_blocked: row.is_blocked,
          }));
          const built = calendarFromRows(rows);
          return { shift, rows, calendar: built.calendar, issue: built.issue };
        }),
      );
      if (requestId !== calendarRequestRef.current || selectedYearRef.current !== yearId) return;
      setShiftCalendars(values);
      setSelectedShifts((current) => {
        const retained = current.filter((code) => values.some((value) => value.shift.code === code));
        return retained.length ? retained : values.map((value) => value.shift.code);
      });
    } catch (loadError) {
      if (requestId === calendarRequestRef.current && selectedYearRef.current === yearId) {
        setError(loadError instanceof Error ? loadError.message : 'Could not load saved shift calendars.');
      }
    } finally {
      if (requestId === calendarRequestRef.current) setLoadingCalendars(false);
    }
  }, []);

  const loadPage = useCallback(async () => {
    const requestId = ++pageRequestRef.current;
    setLoading(true);
    setError('');
    setShowHistory(false);
    try {
      const [identityResponse, yearResponse] = await Promise.all([
        fetchCurrentUser(getApiBaseUrl()),
        timetableApi.getAcademicYears(),
      ]);
      if (requestId !== pageRequestRef.current) return;
      if (!identityResponse.ok || !identityResponse.data) throw new Error('Sign in with an institutional account to manage academic policies.');
      const user = identityResponse.data as unknown as Identity;
      const yearList = yearResponse.data || [];
      setIdentity(user);
      setYears(yearList);
      const savedYearRaw = getSavedState<string>('vfstr_policies_year_id', undefined, '');
      const savedYearId = Number(savedYearRaw);
      const savedYear = Number.isInteger(savedYearId) && yearList.some((y) => y.id === savedYearId) ? savedYearId : null;
      const selectedYear = savedYear ?? yearList.find((year) => year.is_current)?.id ?? yearList[0]?.id ?? null;
      selectedYearRef.current = selectedYear;
      setAcademicYearId(selectedYear);
      if (selectedYear && EDITOR_ROLES.has(String(user.role || '').toUpperCase())) {
        await loadPolicies(selectedYear);
        void loadCalendars(selectedYear);
      }
    } catch (loadError) {
      if (requestId === pageRequestRef.current) {
        setError(loadError instanceof Error ? loadError.message : 'Could not load academic policy configuration.');
      }
    } finally {
      if (requestId === pageRequestRef.current) setLoading(false);
    }
  }, [loadCalendars, loadPolicies]);

  useEffect(() => {
    if (!initialLoadRef.current) {
      initialLoadRef.current = true;
      void loadPage();
    }
    const refresh = () => {
      void loadPage();
    };
    window.addEventListener(AUTH_STATE_EVENT, refresh);
    return () => window.removeEventListener(AUTH_STATE_EVENT, refresh);
  }, [loadPage]);

  useEffect(() => {
    let active = true;
    academicPolicyApi
      .topics()
      .then((response) => {
        const schemas = response.data?.parameter_schemas;
        if (!schemas || typeof schemas !== 'object' || Array.isArray(schemas)) {
          throw new Error('Policy topic metadata has an unexpected response format.');
        }
        if (active) {
          setTopicMetadata(schemas);
          setTopicMetadataError(null);
        }
      })
      .catch((loadError: unknown) => {
        if (active) {
          setTopicMetadata({});
          setTopicMetadataError(
            loadError instanceof Error ? loadError.message : 'Policy topic reference data could not be loaded.',
          );
        }
      });
    return () => {
      active = false;
    };
  }, [topicMetadataRetry]);

  const changeYear = async (yearId: number) => {
    selectedYearRef.current = yearId;
    setAcademicYearId(yearId);
    saveState('vfstr_policies_year_id', yearId ? String(yearId) : '');
    setVersions([]);
    setReadinessResult(null);
    setReadinessError(null);
    setHistoryLoaded(false);
    setShowHistory(false);
    setPage(1);
    setError('');
    setNotice('');
    try {
      await Promise.all([loadPolicies(yearId), loadCalendars(yearId)]);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : 'Could not load this academic period.');
    }
  };

  const toggleHistory = async (show: boolean) => {
    const requestedYearId = academicYearId;
    setPage(1);
    setStatusFilter('ALL');
    if (!show) {
      setShowHistory(false);
      return;
    }
    if (!historyLoaded && requestedYearId) {
      setHistoryLoading(true);
      setError('');
      try {
        await loadPolicies(requestedYearId, true);
      } catch (loadError) {
        setError(loadError instanceof Error ? loadError.message : 'Could not load older policy revisions.');
        return;
      } finally {
        setHistoryLoading(false);
      }
    }
    if (requestedYearId !== selectedYearRef.current) return;
    setShowHistory(true);
  };

  const runReadinessCheck = async () => {
    if (!academicYearId) return;
    setReadinessLoading(true);
    setReadinessError(null);
    try {
      const res = await academicPolicyApi.readiness(
        academicYearId,
        { program_codes: [], cohort_years: [], section_ids: [], components: [] },
        readinessDate,
      );
      setReadinessResult(res.data);
    } catch (err) {
      setReadinessResult(null);
      setReadinessError(err instanceof Error ? err.message : 'Readiness evaluation failed.');
    } finally {
      setReadinessLoading(false);
    }
  };

  const scope = (): AcademicPolicyScope | null => {
    if (scopeMode === 'unset') return null;
    if (scopeMode === 'institution') {
      return { program_codes: [], cohort_years: [], section_ids: [], components: [] };
    }
    const parsedYears = parsePositiveIds(cohortYears);
    const parsedSections = parsePositiveIds(sectionIds);
    if (parsedYears === null || parsedSections === null) return null;
    const selectedScope = sortedScope({
      program_codes: programCodes.split(',').map((item) => item.trim()).filter(Boolean),
      cohort_years: parsedYears,
      section_ids: parsedSections,
      components,
    });
    return selectedScope.program_codes.length ||
      selectedScope.cohort_years.length ||
      selectedScope.section_ids.length ||
      selectedScope.components.length
      ? selectedScope
      : null;
  };

  const submitProposal = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError('');
    setNotice('');
    const policyScope = scope();
    if (!academicYearId || !policyScope) {
      setError('Select an academic period and an explicit institution-wide or specific policy scope.');
      return;
    }
    const selected = selectedShifts.map((code) => shiftCalendars.find((value) => value.shift.code === code));
    if (topic === 'BELL_TIMES' && (!selected.length || selected.some((value) => !value?.calendar))) {
      setError('Select at least one shift with a complete saved calendar.');
      return;
    }
    if (topic === 'SAT_P8' && !notApplicable && !satP8CalendarsReady) {
      setError('SAT_P8 can only represent Saturday Period 8 across all active shifts. Each active shift must have that coordinate in its saved calendar.');
      return;
    }
    if (effectiveTo < effectiveFrom) {
      setError('The end date must be on or after the start date.');
      return;
    }
    let parameters: Record<string, unknown>;
    if (topic === 'BELL_TIMES') {
      parameters = { shift_calendars: Object.fromEntries(selected.map((value) => [value!.shift.code, value!.calendar!])) };
    } else if (notApplicable) {
      if (!notApplicableReason.trim()) {
        setError('An explicit source-backed reason is required when this topic does not apply.');
        return;
      }
      parameters = { applicable: false, not_applicable_reason: notApplicableReason.trim() };
    } else if (topic === 'COUNSELLING') {
      const period = Number(counsellingPeriod);
      if (!counsellingDay || !Number.isInteger(period) || period < 1 || period > MAX_CALENDAR_PERIODS) {
        setError(`Choose a weekday and a period from 1 through ${MAX_CALENDAR_PERIODS} for counselling.`);
        return;
      }
      parameters = { day: counsellingDay, period };
    } else if (topic === 'SAT_P8') {
      parameters = { blocked: satP8Blocked, day: 'SAT', period: 8 };
    } else if (topic === 'LAB_SPAN') {
      const maximum = Number(labSpanLimit);
      if (!Number.isInteger(maximum) || maximum < 1 || maximum > 8) {
        setError('Enter a lab span limit from 1 through 8.');
        return;
      }
      parameters = { max_continuous_periods: maximum };
    } else if (topic === 'YEAR3_SL' || topic === 'YEAR4_SL') {
      const allowed_slots = slSlots.map((slot) => ({ day: slot.day, period: Number(slot.period) }));
      if (!allowed_slots.length || allowed_slots.some((slot) => !slot.day || !Number.isInteger(slot.period) || slot.period < 1 || slot.period > MAX_CALENDAR_PERIODS)) {
        setError('Add at least one valid weekday and period coordinate for the SL window.');
        return;
      }
      parameters = { applicable: true, allowed_slots };
    } else if (topic === 'WEEKLY_QUOTAS') {
      const periods_by_section = Object.fromEntries(quotaDrafts.map((row) => [row.sectionId.trim(), Number(row.periods)]));
      if (
        !quotaDrafts.length ||
        quotaDrafts.some((row) => !/^\d+$/.test(row.sectionId.trim()) || !/^\d+$/.test(row.periods)) ||
        new Set(quotaDrafts.map((row) => row.sectionId.trim())).size !== quotaDrafts.length
      ) {
        setError('Enter unique section IDs and non-negative weekly period counts for the quota map.');
        return;
      }
      parameters = { periods_by_section };
    } else if (topic === 'MINORS') {
      const periods = minorPeriods.split(',').map((value) => Number(value.trim()));
      if (!minorDays.length || !minorPeriods.trim() || periods.some((period) => !Number.isInteger(period) || period < 1 || period > MAX_CALENDAR_PERIODS)) {
        setError(`Select at least one weekday and enter unique period numbers from 1 through ${MAX_CALENDAR_PERIODS}.`);
        return;
      }
      if (new Set(periods).size !== periods.length) {
        setError('Minors periods must be unique.');
        return;
      }
      parameters = { applicable: true, weekdays: minorDays, periods, scope_mode: minorScopeMode };
    } else if (topic === 'LIBRARY') {
      const required_periods_by_section = Object.fromEntries(libraryDrafts.map((row) => [row.sectionId.trim(), Number(row.periods)]));
      const allowed_periods = libraryPeriods.split(',').map((value) => Number(value.trim()));
      if (
        !libraryDrafts.length ||
        libraryDrafts.some((row) => !/^\d+$/.test(row.sectionId.trim()) || !/^\d+$/.test(row.periods)) ||
        new Set(libraryDrafts.map((row) => row.sectionId.trim())).size !== libraryDrafts.length ||
        !libraryDays.length ||
        !libraryPeriods.trim() ||
        allowed_periods.some((period) => !Number.isInteger(period) || period < 1 || period > MAX_CALENDAR_PERIODS) ||
        new Set(allowed_periods).size !== allowed_periods.length
      ) {
        setError(`Enter unique section counts, at least one allowed day, and unique allowed periods from 1 through ${MAX_CALENDAR_PERIODS}.`);
        return;
      }
      parameters = { required_periods_by_section, allowed_days: libraryDays, allowed_periods };
    } else if (topic === 'CREDITS') {
      if (!/^\d+$/.test(creditsCount) || Number(creditsCount) < 1 || !/^[0-9a-fA-F]{64}$/.test(creditsDigest) || !creditsSourceRef.trim()) {
        setError('Enter the positive component count, the verified 64-character manifest SHA-256, and its immutable source reference.');
        return;
      }
      parameters = {
        unit: 'weekly_periods',
        coverage_scope: 'all_selected_components',
        component_count: Number(creditsCount),
        component_manifest_sha256: creditsDigest.trim().toUpperCase(),
        source_ref: creditsSourceRef.trim(),
      };
    } else if (topic === 'GPU_ROOMS') {
      const entries = gpuRoomDrafts.map((row) => ({
        course: row.subjectCode.trim().toUpperCase(),
        rooms: row.roomCodes.split(',').map((code) => code.trim().toUpperCase()).filter(Boolean),
      }));
      if (
        !entries.length ||
        entries.some((item) => !item.course || !item.rooms.length || new Set(item.rooms).size !== item.rooms.length) ||
        new Set(entries.map((item) => item.course)).size !== entries.length
      ) {
        setError('Enter each exact GPU-required course once, with one or more unique compatible room codes.');
        return;
      }
      parameters = { applicable: true, course_room_codes: Object.fromEntries(entries.map((item) => [item.course, item.rooms])) };
    } else if (topic === 'TAS') {
      const required_joint_sessions = tasDrafts.map((row) => ({ row, parsedSectionIds: parsePositiveIds(row.sectionIds) }));
      if (
        !required_joint_sessions.length ||
        required_joint_sessions.some(
          ({ row, parsedSectionIds }) =>
            !row.groupId.trim() ||
            !parsedSectionIds ||
            parsedSectionIds.length < 2 ||
            !row.subjectCode.trim() ||
            new Set(row.sectionIds.split(',').map((value) => value.trim())).size !== parsedSectionIds.length ||
            !/^\d+$/.test(row.periods) ||
            Number(row.periods) < 1 ||
            !row.sourceRef.trim(),
        ) ||
        new Set(required_joint_sessions.map(({ row }) => row.groupId.trim()).values()).size !== required_joint_sessions.length
      ) {
        setError('Enter each joint-session group with at least two section IDs, exact course/component, weekly periods, and evidence reference.');
        return;
      }
      parameters = {
        required_joint_sessions: required_joint_sessions.map(({ row, parsedSectionIds }) => ({
          group_id: row.groupId.trim(),
          section_ids: parsedSectionIds!,
          subject_code: row.subjectCode.trim().toUpperCase(),
          component_type: row.componentType,
          periods: Number(row.periods),
          source_ref: row.sourceRef.trim(),
          faculty_mode: 'SHARED_LEAD',
          ...(row.roomCode.trim() ? { room_code: row.roomCode.trim().toUpperCase() } : {}),
        })),
        not_applicable_reason: '',
      };
    } else if (topic === 'RELIEF') {
      const limits_by_cadre = Object.fromEntries(
        cadreLimits.map((row) => [row.cadre.trim().toUpperCase(), { weekly_limit: Number(row.weeklyLimit) }]),
      );
      if (
        !/^\d+$/.test(reliefFacultyCount) ||
        Number(reliefFacultyCount) < 1 ||
        !/^[0-9a-fA-F]{64}$/.test(reliefDigest) ||
        !reliefSourceRef.trim() ||
        !cadreLimits.length ||
        cadreLimits.some((row) => !row.cadre.trim() || !/^\d+$/.test(row.weeklyLimit)) ||
        new Set(cadreLimits.map((row) => row.cadre.trim().toUpperCase())).size !== cadreLimits.length
      ) {
        setError('Enter the verified faculty count and manifest SHA-256, source reference, and one weekly limit per unique cadre.');
        return;
      }
      parameters = {
        unit: 'weekly_contact_periods',
        coverage_scope: 'all_solver_eligible_faculty',
        faculty_count: Number(reliefFacultyCount),
        faculty_manifest_sha256: reliefDigest.trim().toUpperCase(),
        limits_by_cadre,
        source_ref: reliefSourceRef.trim(),
      };
    } else {
      try {
        const parsed: unknown = JSON.parse(parametersJson);
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
          throw new Error('Policy parameters must be a JSON object.');
        }
        parameters = parsed as Record<string, unknown>;
      } catch (parseError) {
        setError(parseError instanceof Error ? parseError.message : 'Enter valid policy parameter JSON.');
        return;
      }
    }

    const currentApproved = versions.find(
      (version) => version.topic === topic && version.status === 'APPROVED' && sameScope(version.scope, policyScope),
    );
    const payload: AcademicPolicyProposalPayload = {
      academic_year_id: academicYearId,
      topic,
      scope: policyScope,
      rule_version: ruleVersion.trim(),
      effective_from: effectiveFrom,
      effective_to: effectiveTo,
      parameters,
      exceptions: [],
      source_authority: sourceAuthority.trim(),
      reason: proposalReason.trim(),
      ...(currentApproved ? { supersedes_id: currentApproved.id } : {}),
    };
    setSaving(true);
    try {
      await academicPolicyApi.propose(payload);
      await loadPolicies(academicYearId);
      setNotice(`${topic} proposal saved. It is not effective until a different authorized member reviews and approves it.`);
      setProposalReason('');
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : 'Proposal was not saved.');
    } finally {
      setSaving(false);
    }
  };

  const makeDecision = async (version: AcademicPolicyVersion, action: AcademicPolicyDecisionPayload['action']) => {
    const fields = decisionFields[version.id] || { reason: '', source_evidence: '' };
    if (!fields.reason.trim() || !fields.source_evidence.trim()) {
      setError('Each policy decision needs a reason and source evidence.');
      return;
    }
    setSaving(true);
    setError('');
    setNotice('');
    try {
      await academicPolicyApi.decide(version.id, {
        action,
        expected_sequence: version.event_sequence,
        reason: fields.reason.trim(),
        source_evidence: fields.source_evidence.trim(),
      });
      if (academicYearId) await loadPolicies(academicYearId, showHistory || historyLoaded);
      setNotice(`${action} recorded in the policy event history.`);
      setDecisionFields((current) => ({ ...current, [version.id]: { reason: '', source_evidence: '' } }));
    } catch (decisionError) {
      setError(
        decisionError instanceof Error
          ? decisionError.message
          : 'Policy decision was not recorded. Reload and review its event sequence.',
      );
    } finally {
      setSaving(false);
    }
  };

  const toggleAuditTrail = async (version: AcademicPolicyVersion) => {
    if (expandedHistory.has(version.id)) {
      setExpandedHistory((current) => {
        const next = new Set(current);
        next.delete(version.id);
        return next;
      });
      return;
    }
    if (!version.history.length) {
      setLoadingHistory((current) => new Set(current).add(version.id));
      try {
        const response = await academicPolicyApi.detail(version.id);
        setVersions((current) => current.map((item) => (item.id === version.id ? response.data : item)));
      } catch (historyError) {
        setError(historyError instanceof Error ? historyError.message : 'Could not load the policy audit trail.');
        setLoadingHistory((current) => {
          const next = new Set(current);
          next.delete(version.id);
          return next;
        });
        return;
      }
      setLoadingHistory((current) => {
        const next = new Set(current);
        next.delete(version.id);
        return next;
      });
    }
    setExpandedHistory((current) => new Set(current).add(version.id));
  };

  const toggleComponent = (component: AcademicPolicyScope['components'][number]) => {
    setComponents((current) =>
      current.includes(component) ? current.filter((value) => value !== component) : [...current, component],
    );
  };

  const exportCsv = () => {
    const csv = toCsv(
      ['ID', 'Topic', 'Revision', 'Status', 'Rule Version', 'Effective From', 'Effective To', 'Proposer', 'Source Authority', 'Provenance', 'Digest'],
      matchingVersions.map((v) => [
        v.id,
        v.topic,
        v.revision,
        v.status,
        v.rule_version,
        v.effective_from,
        v.effective_to,
        v.proposer_email,
        v.source_authority,
        v.approval_provenance_status || '',
        v.content_hash,
      ]),
    );
    downloadFile('academic-policies.csv', csv, 'text/csv;charset=utf-8');
  };

  if (loading) {
    return (
      <main className="mx-auto flex max-w-[1400px] items-center gap-2 p-8 text-[13px] text-slate-600 dark:text-slate-400" role="status">
        <Loader2 className="h-4 w-4 animate-spin text-[#533afd]" />
        Loading approved policy workflow…
      </main>
    );
  }

  if (!canEdit) {
    return (
      <main className="mx-auto max-w-4xl space-y-5 p-6 text-slate-900 dark:text-slate-100">
        <header className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#533afd]/10 text-[#533afd] dark:bg-[#533afd]/20 dark:text-[#a89aff]">
            <ClipboardCheck className="h-5 w-5" />
          </div>
          <h1 className="text-[22px] font-semibold tracking-tight text-slate-900 dark:text-white">
            Academic Policy Approvals
          </h1>
        </header>
        <div
          className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-[13px] text-amber-950 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-100"
          role="status"
        >
          This workflow requires an active institution member with policy editor permissions. The API enforces the same role and tenant checks.
        </div>
      </main>
    );
  }

  return (
    <main className="mx-auto flex max-w-[1400px] flex-col gap-5 p-6 text-slate-900 dark:text-slate-100">
      {/* Compact Header with Inline Period Switcher */}
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-[22px] font-semibold tracking-tight text-slate-900 dark:text-white">
              Academic Policy Approvals
            </h1>
            <span className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] font-medium text-slate-700 dark:border-[#2a2e38] dark:bg-[#14171c] dark:text-slate-300">
              <ShieldCheck className="h-3 w-3 text-[#533afd] dark:text-[#a89aff]" />
              Maker-Checker
            </span>
          </div>
          <p className="mt-1 text-[13px] text-slate-600 dark:text-slate-400">
            Versioned academic policy proposals compiled into a verified solver snapshot.{' '}
            <Link
              href="/constraints"
              className="inline-flex items-center gap-1 font-medium text-[#533afd] hover:underline dark:text-[#a89aff]"
            >
              Rules &amp; Constraints Engine
              <ExternalLink className="h-3 w-3" />
            </Link>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2">
            <label htmlFor="policy-year" className="text-[12px] font-medium text-slate-600 dark:text-slate-400 whitespace-nowrap">
              Academic period
            </label>
            <select
              id="policy-year"
              value={academicYearId ?? ''}
              onChange={(event) => void changeYear(Number(event.target.value))}
              className={`${GOV_CONTROL} w-52`}
            >
              <option value="" disabled>Select an academic period</option>
              {years.map((year) => (
                <option key={year.id} value={year.id}>
                  {year.label || `${year.year} · Semester ${year.semester}`}
                  {year.is_current ? ' (current)' : ''}
                </option>
              ))}
            </select>
          </div>
          <button
            type="button"
            onClick={() => proposalSectionRef.current?.scrollIntoView({ behavior: prefersReduced ? 'auto' : 'smooth', block: 'start' })}
            className={UI_PRIMARY_BTN}
          >
            <Plus className="h-3.5 w-3.5" />
            Propose policy
          </button>
          <button
            type="button"
            onClick={() =>
              academicYearId &&
              void Promise.all([loadPolicies(academicYearId, showHistory || historyLoaded), loadCalendars(academicYearId)]).catch((err) =>
                setError(err instanceof Error ? err.message : 'Unable to refresh academic policies and calendars.'),
              )
            }
            className={UI_SECONDARY_BTN}
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </header>

      {/* Alerts */}
      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-[13px] text-rose-900 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}
      {topicMetadataError && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-[12px] text-amber-950 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-100"
        >
          <span>Policy topic reference details are unavailable. Server-side validation still applies. {topicMetadataError}</span>
          <button
            type="button"
            onClick={() => setTopicMetadataRetry((current) => current + 1)}
            className={`${UI_SECONDARY_BTN} h-7 px-2.5 text-[12px]`}
          >
            Retry reference data
          </button>
        </div>
      )}
      {notice && (
        <div
          role="status"
          className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-[13px] text-emerald-900 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-200"
        >
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{notice}</span>
        </div>
      )}

      {/* KPI Strip */}
      <section className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-label="Policy approval summary">
        <KpiTile
          label="Current proposals"
          value={currentVersions.length}
          hint={`${POLICY_TOPICS.length} tracked topics`}
          icon={<ClipboardCheck className="h-4 w-4" />}
          tone="indigo"
          active={statusFilter === 'ALL' && ui.provenanceFilter === 'ALL'}
          onClick={() => {
            setStatusFilter('ALL');
            ui.setProvenanceFilter('ALL');
            setShowHistory(false);
            setPage(1);
          }}
        />
        <KpiTile
          label="Needs review or decision"
          value={needsActionCount}
          hint={needsActionCount > 0 ? 'Waiting for independent review' : 'Inbox clear'}
          icon={<GitBranch className="h-4 w-4" />}
          tone={needsActionCount > 0 ? 'info' : 'neutral'}
          active={statusFilter === 'NEEDS_ACTION'}
          onClick={() => {
            setStatusFilter('NEEDS_ACTION');
            setShowHistory(false);
            setPage(1);
          }}
        />
        <KpiTile
          label="Approved records"
          value={approvedCount}
          hint={seedPlaceholderCount > 0 ? `${approvedCount - seedPlaceholderCount} owner-recorded` : 'All owner-recorded'}
          icon={<CheckCircle2 className="h-4 w-4" />}
          tone="success"
          active={statusFilter === 'APPROVED'}
          onClick={() => {
            setStatusFilter('APPROVED');
            setShowHistory(false);
            setPage(1);
          }}
        />
        <KpiTile
          label="Seed placeholders"
          value={seedPlaceholderCount}
          hint={seedPlaceholderCount > 0 ? 'Require owner verification' : 'None flagged'}
          icon={<ShieldAlert className="h-4 w-4" />}
          tone={seedPlaceholderCount > 0 ? 'warning' : 'neutral'}
          active={ui.provenanceFilter === 'SEED_PLACEHOLDER'}
          onClick={() => {
            const next: PolicyProvenanceFilter = ui.provenanceFilter === 'SEED_PLACEHOLDER' ? 'ALL' : 'SEED_PLACEHOLDER';
            ui.setProvenanceFilter(next);
            if (next === 'SEED_PLACEHOLDER') setStatusFilter('ALL');
            setPage(1);
          }}
        />
      </section>

      {/* Analytics + Live Compiler Readiness Row */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Recharts Distribution Donut */}
        <div className={`${UI_CARD} p-5 lg:col-span-5 flex flex-col`}>
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-[14px] font-semibold text-slate-900 dark:text-slate-50">
              Policy provenance mix
            </h2>
            <span className="text-[11px] font-medium text-slate-600 dark:text-slate-400 tabular-nums">
              {currentVersions.length} active
            </span>
          </div>
          {donutData.length === 0 ? (
            <div className="flex flex-1 items-center justify-center py-6 text-[12px] text-slate-600 dark:text-slate-400">
              No active policy records for this period.
            </div>
          ) : (
            <div className="mt-3 flex flex-1 items-center gap-4">
              <ChartFrame className="h-[132px] w-[132px] shrink-0">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart accessibilityLayer={false}>
                    <Pie
                      data={donutData}
                      dataKey="value"
                      nameKey="name"
                      innerRadius={40}
                      outerRadius={60}
                      paddingAngle={2}
                      strokeWidth={0}
                    >
                      {donutData.map((d) => (
                        <Cell key={d.key} fill={DONUT_COLORS[d.key] || '#94a3b8'} />
                      ))}
                    </Pie>
                    <RechartsTooltip
                      contentStyle={{
                        borderRadius: '8px',
                        border: '1px solid rgba(148,163,184,0.35)',
                        fontSize: '12px',
                      }}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </ChartFrame>
              <div className="min-w-0 flex-1 space-y-2">
                {donutData.map((d) => {
                  const total = currentVersions.length || 1;
                  const pct = Math.round((d.value / total) * 100);
                  return (
                    <div key={d.key} className="flex items-center justify-between gap-2 text-[12px]">
                      <span className="flex min-w-0 items-center gap-2 text-slate-700 dark:text-slate-300">
                        <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: DONUT_COLORS[d.key] }} />
                        <span className="truncate">{d.name}</span>
                      </span>
                      <span className="shrink-0 font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                        {d.value} <span className="font-normal text-slate-600 dark:text-slate-400">({pct}%)</span>
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Live Compiler Readiness Check */}
        <div className={`${UI_CARD} p-5 lg:col-span-7 flex flex-col justify-between gap-3`}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-[14px] font-semibold text-slate-900 dark:text-slate-50">
                Snapshot compiler readiness
              </h2>
              <p className="mt-0.5 text-[12px] text-slate-600 dark:text-slate-400">
                Verifies all 13 topics compile into a solver snapshot. Approvals stay inactive until compiled.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="date"
                aria-label="Readiness check date"
                value={readinessDate}
                onChange={(e) => setReadinessDate(e.target.value)}
                className={`${GOV_CONTROL} h-8 w-36 text-[12px]`}
              />
              <button
                type="button"
                disabled={readinessLoading || !academicYearId}
                onClick={() => void runReadinessCheck()}
                className={`${UI_SECONDARY_BTN} h-8 px-3 text-[12px]`}
              >
                {readinessLoading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
                Run check
              </button>
            </div>
          </div>

          {readinessError && (
            <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[12px] text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">
              {readinessError}
            </p>
          )}

          {!readinessResult ? (
            <div className={`${UI_SURFACE} flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-[12px] text-slate-600 dark:text-slate-400`}>
              <span>Run the compiler check to test whether current approvals form a valid institution-wide snapshot.</span>
              <span className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-700 dark:border-[#2a2e38] dark:bg-[#0e1014] dark:text-slate-300">
                solver_effective: false
              </span>
            </div>
          ) : (
            <div className={`${UI_SURFACE} p-3.5 space-y-2.5`}>
              <div className="flex flex-wrap items-center gap-2">
                <StatusPill
                  label={readinessResult.approval_records_complete ? 'All 13 topics approved' : `${readinessResult.missing_topics.length} topic(s) missing`}
                  tone={readinessResult.approval_records_complete ? 'success' : 'warning'}
                />
                <StatusPill
                  label={readinessResult.compiler_ready ? 'Compiler ready' : 'Compiler blocked'}
                  tone={readinessResult.compiler_ready ? 'success' : 'danger'}
                />
                <StatusPill
                  label={`Coverage: ${readinessResult.execution_coverage_status.replaceAll('_', ' ')}`}
                  tone="neutral"
                />
                <StatusPill
                  label={readinessResult.publication_ready ? 'Publication ready' : 'Not publication ready'}
                  tone={readinessResult.publication_ready ? 'success' : 'warning'}
                />
              </div>
              {readinessResult.compiler_error && (
                <p className="text-[12px] font-medium text-rose-800 dark:text-rose-300">
                  {readinessResult.compiler_error}
                </p>
              )}
              {readinessResult.missing_topics.length > 0 && (
                <p className="text-[12px] text-slate-700 dark:text-slate-300">
                  <strong>Missing (institution-wide scope):</strong> {readinessResult.missing_topics.join(', ')}
                </p>
              )}
            </div>
          )}
        </div>
      </section>

      {/* Interactive 13-Topic Coverage Matrix */}
      <section className={`${UI_CARD} p-4`}>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="text-[14px] font-semibold text-slate-900 dark:text-slate-50">
              13-topic coverage matrix
            </h2>
            <span className="text-[11px] text-slate-600 dark:text-slate-400">
              Click a topic to filter inbox
            </span>
          </div>
          {topicFilter !== 'ALL' && (
            <button type="button" onClick={() => { setTopicFilter('ALL'); setPage(1); }} className={UI_GHOST_BTN}>
              Show all topics
            </button>
          )}
        </div>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-7">
          {topicCoverage.map((item) => {
            const active = topicFilter === item.topic;
            const dotCls =
              item.state === 'verified'
                ? 'bg-emerald-500'
                : item.state === 'seed'
                ? 'bg-amber-500'
                : item.state === 'pending'
                ? 'bg-sky-500'
                : 'bg-rose-500';
            const subLabel =
              item.state === 'verified'
                ? `Approved · r${item.approvedRev}`
                : item.state === 'seed'
                ? `Seed · r${item.approvedRev}`
                : item.state === 'pending'
                ? `${item.pendingCount} pending`
                : 'Missing';
            return (
              <button
                key={item.topic}
                type="button"
                aria-pressed={active}
                onClick={() => {
                  setTopicFilter(active ? 'ALL' : item.topic);
                  setStatusFilter('ALL');
                  setPage(1);
                }}
                className={`rounded-lg border px-2.5 py-2 text-left transition-colors cursor-pointer ${
                  active
                    ? 'border-[#533afd] bg-[#533afd]/5 ring-1 ring-[#533afd]/20 dark:border-[#7865ff] dark:bg-[#533afd]/15'
                    : 'border-slate-200/90 bg-slate-50/60 hover:border-slate-300 dark:border-[#24272e] dark:bg-[#14171c] dark:hover:border-[#343944]'
                }`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className={`h-2 w-2 shrink-0 rounded-full ${dotCls}`} />
                  <span className="text-[10px] font-medium text-slate-600 dark:text-slate-400 truncate">
                    {subLabel}
                  </span>
                </div>
                <span className="mt-1.5 block truncate text-[12px] font-semibold text-slate-900 dark:text-slate-100">
                  {item.label}
                </span>
              </button>
            );
          })}
          <button
            type="button"
            onClick={() => proposalSectionRef.current?.scrollIntoView({ behavior: prefersReduced ? 'auto' : 'smooth', block: 'start' })}
            className="flex flex-col items-center justify-center rounded-lg border border-dashed border-slate-300 bg-slate-50/40 px-2.5 py-2 text-[12px] font-medium text-[#533afd] transition-colors hover:border-[#533afd]/60 hover:bg-[#533afd]/5 dark:border-[#2e323c] dark:bg-[#12151b] dark:text-[#a89aff] dark:hover:border-[#7865ff]/60 cursor-pointer"
          >
            <Plus className="h-3.5 w-3.5" />
            <span className="mt-0.5">Propose</span>
          </button>
        </div>
      </section>

      {/* Policy Inbox Section */}
      <section className="space-y-3">
        <div className={`${UI_CARD} p-4 space-y-3`}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-[15px] font-semibold text-slate-900 dark:text-white">
                {statusFilter === 'NEEDS_ACTION'
                  ? 'Approval inbox'
                  : statusFilter === 'APPROVED'
                  ? 'Approved policies'
                  : 'Policy proposals'}
              </h2>
              <p className="text-[12px] text-slate-600 dark:text-slate-400">
                Showing {visibleVersions.length} of {matchingVersions.length} {showHistory ? 'records (including history)' : 'current records'}
                {historicalCount ? ` · ${historicalCount} older or closed revisions` : ''}. Audit events load only when opened.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={exportCsv}
                disabled={matchingVersions.length === 0}
                className={`${UI_SECONDARY_BTN} h-8 px-2.5 text-[12px]`}
              >
                <Download className="h-3.5 w-3.5" />
                CSV
              </button>
              <button
                type="button"
                onClick={() => downloadFile('academic-policies.json', JSON.stringify(matchingVersions, null, 2), 'application/json')}
                disabled={matchingVersions.length === 0}
                className={`${UI_SECONDARY_BTN} h-8 px-2.5 text-[12px]`}
              >
                <FileJson className="h-3.5 w-3.5" />
                JSON
              </button>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 pt-1">
            <label className="relative flex items-center gap-2 text-[12px] font-medium text-slate-700 dark:text-slate-300">
              <span>Search</span>
              <span className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                <input
                  type="search"
                  value={searchText}
                  onChange={(event) => {
                    setSearchText(event.target.value);
                    setPage(1);
                  }}
                  placeholder="Topic, authority, reason…"
                  className={`${GOV_CONTROL} h-8 pl-8 w-52`}
                />
              </span>
            </label>
            <label className="flex items-center gap-2 text-[12px] font-medium text-slate-700 dark:text-slate-300">
              <span>Topic</span>
              <select
                value={topicFilter}
                onChange={(event) => {
                  setTopicFilter(event.target.value);
                  setPage(1);
                }}
                className={`${GOV_CONTROL} h-8 w-40`}
              >
                <option value="ALL">All topics</option>
                {POLICY_TOPICS.map((item) => (
                  <option key={item} value={item}>{item}</option>
                ))}
              </select>
            </label>
            <label className="flex items-center gap-2 text-[12px] font-medium text-slate-700 dark:text-slate-300">
              <span>Status</span>
              <select
                value={statusFilter}
                onChange={(event) => {
                  setStatusFilter(event.target.value as typeof statusFilter);
                  setPage(1);
                }}
                className={`${GOV_CONTROL} h-8 w-36`}
              >
                <option value="ALL">All current</option>
                <option value="NEEDS_ACTION">Needs action</option>
                <option value="APPROVED">Approved</option>
              </select>
            </label>
            <label className="flex items-center gap-2 text-[12px] font-medium text-slate-700 dark:text-slate-300">
              <span>Provenance</span>
              <select
                value={ui.provenanceFilter}
                onChange={(event) => {
                  ui.setProvenanceFilter(event.target.value as PolicyProvenanceFilter);
                  setPage(1);
                }}
                className={`${GOV_CONTROL} h-8 w-40`}
              >
                <option value="ALL">All evidence</option>
                <option value="SEED_PLACEHOLDER">Seed placeholder</option>
                <option value="RECORDED_CHAIN">Recorded chain</option>
              </select>
            </label>
            <label className="inline-flex items-center gap-2 text-[12px] font-medium text-slate-700 dark:text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={showHistory}
                disabled={historyLoading}
                onChange={(event) => void toggleHistory(event.target.checked)}
                className="rounded border-slate-300 text-[#533afd] focus:ring-[#533afd]"
              />
              {historyLoading ? 'Loading older revisions…' : `Show older and closed revisions${historyLoaded ? ` (${historicalCount})` : ''}`}
            </label>
          </div>
        </div>

        {/* Policy Cards */}
        {versions.length === 0 ? (
          <div className={`${UI_CARD} p-8 text-center text-[13px] text-slate-600 dark:text-slate-400`}>
            No policy proposals are recorded for this academic period.
          </div>
        ) : visibleVersions.length === 0 ? (
          <div className={`${UI_CARD} p-8 text-center text-[13px] text-slate-600 dark:text-slate-400`}>
            {statusFilter === 'NEEDS_ACTION'
              ? 'Nothing is waiting for review or a decision.'
              : 'No current records match these filters. Enable historical revisions to inspect closed proposals.'}
          </div>
        ) : (
          <div className="space-y-3">
            {visibleVersions.map((version) => {
              const isProposer =
                String(identity?.username || '').trim().toLowerCase() ===
                String(version.proposer_email || '').trim().toLowerCase();
              const fields = decisionFields[version.id] || { reason: '', source_evidence: '' };
              const canReview = canEdit && !isProposer && version.status === 'PROPOSED';
              const canApprove = APPROVER_ROLES.has(String(identity?.role || '').toUpperCase()) && !isProposer && version.status === 'REVIEWED';
              const canReject = APPROVER_ROLES.has(String(identity?.role || '').toUpperCase()) && ['PROPOSED', 'REVIEWED'].includes(version.status);
              const canRevoke = APPROVER_ROLES.has(String(identity?.role || '').toUpperCase()) && version.status === 'APPROVED';
              const hasDecision = canReview || canApprove || canReject || canRevoke;
              const calendarCount = Object.keys(version.parameters?.shift_calendars || {}).length;
              const isSeed = version.approval_provenance_status === PROVENANCE_SEED;
              const isChain = version.approval_provenance_status === PROVENANCE_CHAIN;
              const compareApproved = versions.find(
                (v) =>
                  v.id !== version.id &&
                  v.topic === version.topic &&
                  v.status === 'APPROVED' &&
                  sameScope(v.scope, version.scope),
              );
              const diffOpen = expandedDiffs.has(version.id);
              const paramEntries = Object.entries((version.parameters || {}) as Record<string, unknown>);

              return (
                <article
                  key={version.id}
                  className={`${UI_CARD} px-4 py-3.5 transition-colors hover:border-slate-300 dark:hover:border-[#343944]`}
                >
                  {/* Compact Header Line */}
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2 min-w-0">
                      <h3 className="text-[14px] font-semibold tracking-tight text-slate-900 dark:text-white">
                        {version.topic} · revision {version.revision}
                      </h3>
                      <StatusPill label={version.status} />
                      {isSeed && <StatusPill label="Seed" tone="warning" />}
                      {isChain && <StatusPill label="Unverified" tone="neutral" />}
                      {isProposer && ['PROPOSED', 'REVIEWED'].includes(version.status) && (
                        <StatusPill label="Needs other reviewer" tone="indigo" />
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => void toggleAuditTrail(version)}
                        disabled={loadingHistory.has(version.id)}
                        className={`${UI_GHOST_BTN} h-7 px-2 text-[12px]`}
                      >
                        <History className="h-3.5 w-3.5" />
                        {loadingHistory.has(version.id)
                          ? 'Loading…'
                          : expandedHistory.has(version.id)
                          ? 'Hide audit trail'
                          : `View audit trail${version.history.length ? ` (${version.history.length} events)` : ''}`}
                      </button>
                      {compareApproved && (
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedDiffs((curr) => {
                              const next = new Set(curr);
                              if (next.has(version.id)) next.delete(version.id);
                              else next.add(version.id);
                              return next;
                            })
                          }
                          className={`${UI_GHOST_BTN} h-7 px-2 text-[12px]`}
                        >
                          <FileDiff className="h-3.5 w-3.5" />
                          {diffOpen ? 'Hide diff' : `Diff r${compareApproved.revision}`}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => cloneIntoProposal(version)}
                        className={`${UI_SECONDARY_BTN} h-7 px-2.5 text-[12px]`}
                      >
                        <Plus className="h-3 w-3" />
                        Successor
                      </button>
                      {canRevoke && (
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() => setConfirmDecision({ version, action: 'REVOKED' })}
                          className="h-7 rounded-lg border border-amber-300 bg-amber-50 px-2.5 text-[12px] font-medium text-amber-900 hover:bg-amber-100 disabled:opacity-50 dark:border-amber-500/40 dark:bg-amber-500/15 dark:text-amber-200 cursor-pointer"
                        >
                          Revoke
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Single Quiet Meta Line + Truncated Reason */}
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[12px] text-slate-600 dark:text-slate-400">
                    <span>{version.effective_from} → {version.effective_to}</span>
                    <span>·</span>
                    <span>{formatScopeLabel(version.scope)}</span>
                    <span>·</span>
                    <span className="truncate max-w-[200px]">{version.proposer_email}</span>
                    {version.topic === 'BELL_TIMES' && calendarCount > 0 && (
                      <>
                        <span>·</span>
                        <span>{calendarCount} shifts</span>
                      </>
                    )}
                    <button
                      type="button"
                      onClick={() => copyText(`hash-${version.id}`, version.content_hash)}
                      className="ml-auto inline-flex items-center gap-1 font-mono text-[11px] hover:text-[#533afd] dark:hover:text-[#a89aff] cursor-pointer"
                      title={`Copy SHA-256 digest: ${version.content_hash}`}
                    >
                      {version.content_hash.slice(0, 8)}…
                      {copiedId === `hash-${version.id}` ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
                    </button>
                  </div>

                  <p className="mt-1.5 line-clamp-1 text-[12px] text-slate-700 dark:text-slate-300" title={version.proposal_reason}>
                    {version.proposal_reason}
                  </p>

                  {isSeed && (
                    <p
                      role="status"
                      className="mt-2 flex items-center gap-1.5 rounded-md border border-amber-200/80 bg-amber-50/70 px-2.5 py-1 text-[11px] font-medium text-amber-900 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200"
                    >
                      <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                      <span>Placeholder seed evidence — cannot become solver authority until replaced with verified owner evidence.</span>
                    </p>
                  )}

                  {/* Collapsible Parameters + Metadata */}
                  <details className="mt-2.5">
                    <summary className="cursor-pointer text-[12px] font-medium text-[#533afd] hover:underline dark:text-[#a89aff]">
                      Inspect policy parameters
                    </summary>
                    <div className="mt-2 space-y-2.5 rounded-lg border border-slate-200 bg-slate-50/80 p-3 dark:border-[#24272e] dark:bg-[#12151b]">
                      <div className="flex flex-wrap gap-x-4 gap-y-1 border-b border-slate-200/80 pb-2 text-[11px] text-slate-600 dark:border-[#24272e] dark:text-slate-400">
                        <span><strong>Rule version:</strong> {version.rule_version}</span>
                        <span><strong>Source:</strong> {version.source_authority}</span>
                        <span><strong>Solver effective:</strong> {version.solver_effective ? 'Yes' : 'No'}</span>
                      </div>
                      <p className="text-[12px] text-slate-700 dark:text-slate-300">{version.proposal_reason}</p>
                      <dl className="grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-2 text-[12px]">
                        {paramEntries.map(([k, v]) => (
                          <div key={k}>
                            <dt className="font-medium text-slate-600 dark:text-slate-400">{k.replaceAll('_', ' ')}</dt>
                            <dd className="text-slate-900 dark:text-slate-100 break-words">{formatParamValue(v)}</dd>
                          </div>
                        ))}
                      </dl>
                      <details className="pt-2 border-t border-slate-200/80 dark:border-[#24272e]">
                        <summary className="cursor-pointer text-[11px] font-medium text-slate-600 dark:text-slate-400">
                          Raw JSON payload
                        </summary>
                        <pre className="mt-2 max-h-60 overflow-auto rounded bg-white p-2.5 text-[11px] text-slate-800 dark:bg-[#0a0c0f] dark:text-slate-300">
                          {JSON.stringify(version.parameters, null, 2)}
                        </pre>
                      </details>
                    </div>
                  </details>

                  {/* Diff Panel */}
                  {diffOpen && compareApproved && (
                    <div className="mt-2.5 grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50/70 p-3 md:grid-cols-2 dark:border-[#24272e] dark:bg-[#11141a]">
                      <div>
                        <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-600 dark:text-slate-400">
                          Current approved (r{compareApproved.revision})
                        </p>
                        <pre className="max-h-48 overflow-auto rounded border border-slate-200 bg-white p-2 text-[11px] text-slate-800 dark:border-[#24272e] dark:bg-[#0a0c0f] dark:text-slate-300">
                          {JSON.stringify(compareApproved.parameters, null, 2)}
                        </pre>
                      </div>
                      <div>
                        <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#533afd] dark:text-[#a89aff]">
                          This record (r{version.revision})
                        </p>
                        <pre className="max-h-48 overflow-auto rounded border border-[#533afd]/30 bg-white p-2 text-[11px] text-slate-800 dark:border-[#7865ff]/30 dark:bg-[#0a0c0f] dark:text-slate-300">
                          {JSON.stringify(version.parameters, null, 2)}
                        </pre>
                      </div>
                    </div>
                  )}

                  {/* Audit Trail Timeline */}
                  {expandedHistory.has(version.id) && (
                    <ol
                      className="mt-2.5 space-y-1.5 border-l-2 border-[#533afd]/30 pl-3.5"
                      aria-label={`Audit trail for ${version.topic} revision ${version.revision}`}
                    >
                      {version.history.map((entry) => (
                        <li
                          key={entry.sequence}
                          className="rounded-lg border border-slate-200 bg-slate-50/80 p-2.5 text-[12px] text-slate-800 dark:border-[#24272e] dark:bg-[#12151b] dark:text-slate-200"
                        >
                          <div className="flex flex-wrap items-center gap-2">
                            <StatusPill label={entry.action} />
                            <span className="font-medium">{entry.actor_email}</span>
                            <span className="text-[11px] text-slate-600 dark:text-slate-400">({entry.actor_role})</span>
                            {entry.created_at && (
                              <span className="ml-auto text-[11px] tabular-nums text-slate-600 dark:text-slate-400">
                                {new Date(entry.created_at).toLocaleString()}
                              </span>
                            )}
                          </div>
                          <p className="mt-1">{entry.reason}</p>
                          <p className="mt-0.5 text-[11px] text-slate-600 dark:text-slate-400">
                            Evidence: {entry.source_evidence}
                          </p>
                        </li>
                      ))}
                    </ol>
                  )}

                  {/* Slim Single-Row Decision Bar ONLY for open PROPOSED/REVIEWED items */}
                  {(canReview || canApprove || canReject) && (
                    <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-200/70 pt-2.5 dark:border-[#1f232b]">
                      <input
                        type="text"
                        aria-label="Decision reason"
                        value={fields.reason}
                        onChange={(event) =>
                          setDecisionFields((current) => ({
                            ...current,
                            [version.id]: { ...fields, reason: event.target.value },
                          }))
                        }
                        placeholder="Decision reason…"
                        className={`${GOV_CONTROL} h-8 flex-1 min-w-[180px] text-[12px]`}
                      />
                      <input
                        type="text"
                        aria-label="Source evidence"
                        value={fields.source_evidence}
                        onChange={(event) =>
                          setDecisionFields((current) => ({
                            ...current,
                            [version.id]: { ...fields, source_evidence: event.target.value },
                          }))
                        }
                        placeholder="Source evidence (minute / ref)…"
                        className={`${GOV_CONTROL} h-8 flex-1 min-w-[200px] text-[12px]`}
                      />
                      {canReview && (
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() => void makeDecision(version, 'REVIEWED')}
                          className="h-8 shrink-0 rounded-lg border border-sky-300 bg-sky-50 px-3 text-[12px] font-medium text-sky-800 hover:bg-sky-100 disabled:opacity-50 dark:border-sky-500/40 dark:bg-sky-500/15 dark:text-sky-200 cursor-pointer"
                        >
                          Record review
                        </button>
                      )}
                      {canApprove && (
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() => void makeDecision(version, 'APPROVED')}
                          className="h-8 shrink-0 rounded-lg bg-emerald-700 px-3 text-[12px] font-medium text-white hover:bg-emerald-800 disabled:opacity-50 cursor-pointer"
                        >
                          Approve
                        </button>
                      )}
                      {canReject && (
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() => setConfirmDecision({ version, action: 'REJECTED' })}
                          className="h-8 shrink-0 rounded-lg border border-rose-300 bg-rose-50 px-3 text-[12px] font-medium text-rose-800 hover:bg-rose-100 disabled:opacity-50 dark:border-rose-500/40 dark:bg-rose-500/15 dark:text-rose-200 cursor-pointer"
                        >
                          Reject
                        </button>
                      )}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}

        {/* Working Pagination Bar */}
        {pageCount > 1 && (
          <div className="flex items-center justify-between pt-1 text-[12px] text-slate-600 dark:text-slate-400">
            <span>
              Page <strong className="text-slate-900 dark:text-white">{safePage}</strong> of {pageCount} · {matchingVersions.length} total records
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className={`${UI_SECONDARY_BTN} h-8 px-2.5 text-[12px]`}
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Prev
              </button>
              <button
                type="button"
                disabled={safePage >= pageCount}
                onClick={() => setPage((p) => Math.min(pageCount, p + 1))}
                className={`${UI_SECONDARY_BTN} h-8 px-2.5 text-[12px]`}
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}
      </section>

      {/* Propose Academic Policy Form Card */}
      <motion.section
        ref={proposalSectionRef}
        initial={prefersReduced ? false : { opacity: 0.9 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.2 }}
        className={`${UI_CARD} p-6`}
      >
        <div className="mb-5 border-b border-slate-200/80 pb-4 dark:border-[#24272e]">
          <h2 className="text-[16px] font-semibold text-slate-900 dark:text-white">
            Propose an academic policy
          </h2>
          <p className="mt-1 text-[13px] text-slate-600 dark:text-slate-400">
            {topic === 'BELL_TIMES'
              ? 'Copies weekdays and period coordinates from the selected year’s saved calendars. Break rows remain governed by those calendars.'
              : 'Use the structured fields to record exact approved policy values. Generation stays blocked until compiled and validated.'}
          </p>
        </div>

        <form onSubmit={submitProposal} className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="policy-topic" className="mb-1 block text-[12px] font-medium text-slate-700 dark:text-slate-300">
                Policy topic
              </label>
              <select
                id="policy-topic"
                value={topic}
                onChange={(event) => {
                  setTopic(event.target.value as (typeof POLICY_TOPICS)[number]);
                  resetTopicDrafts();
                }}
                className={UI_INPUT}
              >
                {POLICY_TOPICS.map((item) => (
                  <option key={item} value={item}>{item}</option>
                ))}
              </select>
            </div>
            <label className="text-[12px] font-medium text-slate-700 dark:text-slate-300">
              Rule version
              <input
                required
                value={ruleVersion}
                onChange={(event) => setRuleVersion(event.target.value)}
                placeholder="e.g. 2026-calendar-v2"
                className={`${UI_INPUT} mt-1`}
              />
            </label>
            <div className="grid grid-cols-2 gap-2.5">
              <label className="text-[12px] font-medium text-slate-700 dark:text-slate-300">
                Effective from
                <input
                  required
                  type="date"
                  value={effectiveFrom}
                  onChange={(event) => setEffectiveFrom(event.target.value)}
                  className={`${UI_INPUT} mt-1`}
                />
              </label>
              <label className="text-[12px] font-medium text-slate-700 dark:text-slate-300">
                Effective to
                <input
                  required
                  type="date"
                  value={effectiveTo}
                  onChange={(event) => setEffectiveTo(event.target.value)}
                  className={`${UI_INPUT} mt-1`}
                />
              </label>
            </div>
          </div>

          {topic !== 'BELL_TIMES' && (
            <fieldset className={`${UI_SURFACE} space-y-2 p-3.5`}>
              <label className="flex items-center gap-2 text-[13px] font-medium text-slate-800 dark:text-slate-200 cursor-pointer">
                <input type="checkbox" checked={notApplicable} onChange={(event) => setNotApplicable(event.target.checked)} />
                This topic is explicitly not applicable
              </label>
              {notApplicable && (
                <label className="block text-[12px] font-medium text-slate-700 dark:text-slate-300">
                  Source-backed reason
                  <textarea
                    value={notApplicableReason}
                    onChange={(event) => setNotApplicableReason(event.target.value)}
                    rows={2}
                    className={`${UI_INPUT} mt-1 h-auto py-2`}
                  />
                </label>
              )}
            </fieldset>
          )}

          {!notApplicable && (
            <>
              {topic === 'COUNSELLING' && (
                <div className={`${UI_SURFACE} grid gap-3 p-4 sm:grid-cols-2`}>
                  <label className="text-[12px] font-medium">
                    Counselling weekday
                    <select aria-label="Counselling weekday" value={counsellingDay} onChange={(event) => setCounsellingDay(event.target.value)} className={`${UI_INPUT} mt-1`}>
                      <option value="">Select a weekday from the approved source</option>
                      {WEEKDAY_ORDER.map((day) => <option key={day} value={day}>{day}</option>)}
                    </select>
                  </label>
                  <label className="text-[12px] font-medium">
                    Counselling period
                    <input aria-label="Counselling period" type="number" min={1} max={MAX_CALENDAR_PERIODS} value={counsellingPeriod} onChange={(event) => setCounsellingPeriod(event.target.value)} className={`${UI_INPUT} mt-1 tabular-nums`} />
                  </label>
                </div>
              )}

              {topic === 'SAT_P8' && (
                <div className="space-y-2.5">
                  <label className={`${UI_SURFACE} flex items-start gap-2.5 p-3.5 text-[13px] cursor-pointer`}>
                    <input type="checkbox" checked={satP8Blocked} onChange={(event) => setSatP8Blocked(event.target.checked)} className="mt-0.5" />
                    <span>
                      <span className="font-medium text-slate-900 dark:text-slate-100">Block Saturday Period 8</span>
                      <span className="block text-[12px] text-slate-600 dark:text-slate-400">
                        Applies across its scope and can represent only Saturday P8.
                      </span>
                    </span>
                  </label>
                  {!loadingCalendars && !satP8CalendarsReady && (
                    <p role="status" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-[12px] text-amber-950 dark:border-amber-500/35 dark:bg-amber-500/10 dark:text-amber-100">
                      {shiftCalendars.length === 0
                        ? 'No active shifts are configured for this academic period. Configure shifts and saved calendars before proposing SAT_P8.'
                        : 'SAT_P8 is unavailable for this calendar set: every active shift must include Saturday Period 8. This topic cannot represent another coordinate or a shift-specific exception.'}
                    </p>
                  )}
                </div>
              )}

              {topic === 'LAB_SPAN' && (
                <div className={`${UI_SURFACE} p-4`}>
                  <label className="block max-w-sm text-[12px] font-medium">
                    Maximum continuous lab periods
                    <input aria-label="Maximum continuous lab periods" type="number" min={1} max={8} value={labSpanLimit} onChange={(event) => setLabSpanLimit(event.target.value)} className={`${UI_INPUT} mt-1 tabular-nums`} />
                  </label>
                </div>
              )}

              {(topic === 'YEAR3_SL' || topic === 'YEAR4_SL') && (
                <fieldset className={`${UI_SURFACE} space-y-3 p-4`}>
                  <legend className="px-1 text-[13px] font-semibold">Approved SL/EL window</legend>
                  {slSlots.map((slot, index) => (
                    <div key={index} className="grid items-end gap-2 sm:grid-cols-[1fr_1fr_auto]">
                      <label className="text-[12px]">Weekday
                        <select aria-label={`SL weekday ${index + 1}`} value={slot.day} onChange={(event) => setSlSlots((rows) => rows.map((row, rowIndex) => (rowIndex === index ? { ...row, day: event.target.value } : row)))} className={`${UI_INPUT} mt-1`}>
                          <option value="">Select day</option>
                          {WEEKDAY_ORDER.map((day) => <option key={day} value={day}>{day}</option>)}
                        </select>
                      </label>
                      <label className="text-[12px]">Period
                        <input aria-label={`SL period ${index + 1}`} type="number" min={1} max={MAX_CALENDAR_PERIODS} value={slot.period} onChange={(event) => setSlSlots((rows) => rows.map((row, rowIndex) => (rowIndex === index ? { ...row, period: event.target.value } : row)))} className={`${UI_INPUT} mt-1 tabular-nums`} />
                      </label>
                      <button type="button" onClick={() => setSlSlots((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className={UI_SECONDARY_BTN}>Remove</button>
                    </div>
                  ))}
                  <button type="button" onClick={() => setSlSlots((rows) => [...rows, { day: '', period: '' }])} className={UI_SECONDARY_BTN}>Add coordinate</button>
                </fieldset>
              )}

              {topic === 'WEEKLY_QUOTAS' && (
                <fieldset className={`${UI_SURFACE} space-y-3 p-4`}>
                  <legend className="px-1 text-[13px] font-semibold">Weekly period quota by section</legend>
                  {quotaDrafts.map((row, index) => (
                    <div key={index} className="grid items-end gap-2 sm:grid-cols-[1fr_1fr_auto]">
                      <label className="text-[12px]">Section ID
                        <input aria-label={`Quota section ID ${index + 1}`} inputMode="numeric" value={row.sectionId} onChange={(event) => setQuotaDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, sectionId: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} />
                      </label>
                      <label className="text-[12px]">Periods per week
                        <input aria-label={`Quota periods ${index + 1}`} type="number" min={0} value={row.periods} onChange={(event) => setQuotaDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, periods: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} />
                      </label>
                      <button type="button" onClick={() => setQuotaDrafts((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className={UI_SECONDARY_BTN}>Remove</button>
                    </div>
                  ))}
                  <button type="button" onClick={() => setQuotaDrafts((rows) => [...rows, { sectionId: '', periods: '' }])} className={UI_SECONDARY_BTN}>Add section quota</button>
                </fieldset>
              )}

              {topic === 'MINORS' && (
                <fieldset className={`${UI_SURFACE} space-y-3 p-4`}>
                  <legend className="px-1 text-[13px] font-semibold">Minors/Honors window</legend>
                  <div className="flex flex-wrap gap-3">
                    {WEEKDAY_ORDER.map((day) => (
                      <label key={day} className="flex items-center gap-1.5 text-[12px] font-medium cursor-pointer">
                        <input type="checkbox" checked={minorDays.includes(day)} onChange={() => setMinorDays((days) => (days.includes(day) ? days.filter((v) => v !== day) : [...days, day]))} />
                        {day}
                      </label>
                    ))}
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="text-[12px]">Allowed periods (comma separated)
                      <input value={minorPeriods} onChange={(event) => setMinorPeriods(event.target.value)} placeholder="e.g. 7, 8" className={`${UI_INPUT} mt-1`} />
                    </label>
                    <label className="text-[12px]">Application scope
                      <select value={minorScopeMode} onChange={(event) => setMinorScopeMode(event.target.value as typeof minorScopeMode)} className={`${UI_INPUT} mt-1`}>
                        <option value="global">Global</option>
                        <option value="section_enrollment">Sections with enrollment</option>
                      </select>
                    </label>
                  </div>
                </fieldset>
              )}

              {topic === 'LIBRARY' && (
                <fieldset className={`${UI_SURFACE} space-y-3 p-4`}>
                  <legend className="px-1 text-[13px] font-semibold">Library periods by section and allowed window</legend>
                  {libraryDrafts.map((row, index) => (
                    <div key={index} className="grid items-end gap-2 sm:grid-cols-[1fr_1fr_auto]">
                      <label className="text-[12px]">Section ID
                        <input aria-label={`Library section ID ${index + 1}`} inputMode="numeric" value={row.sectionId} onChange={(event) => setLibraryDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, sectionId: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} />
                      </label>
                      <label className="text-[12px]">Required periods
                        <input aria-label={`Library required periods ${index + 1}`} type="number" min={0} value={row.periods} onChange={(event) => setLibraryDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, periods: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} />
                      </label>
                      <button type="button" onClick={() => setLibraryDrafts((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className={UI_SECONDARY_BTN}>Remove</button>
                    </div>
                  ))}
                  <button type="button" onClick={() => setLibraryDrafts((rows) => [...rows, { sectionId: '', periods: '' }])} className={UI_SECONDARY_BTN}>Add section count</button>
                  <div className="flex flex-wrap gap-3 pt-1">
                    {WEEKDAY_ORDER.map((day) => (
                      <label key={day} className="flex items-center gap-1.5 text-[12px] font-medium cursor-pointer">
                        <input type="checkbox" checked={libraryDays.includes(day)} onChange={() => setLibraryDays((days) => (days.includes(day) ? days.filter((v) => v !== day) : [...days, day]))} />
                        {day}
                      </label>
                    ))}
                  </div>
                  <label className="block max-w-sm text-[12px]">Allowed periods (comma separated)
                    <input value={libraryPeriods} onChange={(event) => setLibraryPeriods(event.target.value)} placeholder="e.g. 5, 6" className={`${UI_INPUT} mt-1`} />
                  </label>
                </fieldset>
              )}

              {topic === 'CREDITS' && (
                <fieldset className={`${UI_SURFACE} grid gap-3 p-4 sm:grid-cols-2`}>
                  <legend className="px-1 text-[13px] font-semibold">Verified weekly component manifest</legend>
                  <p className="text-[12px] text-slate-600 dark:text-slate-400 sm:col-span-2">
                    Records weekly period counts from the immutable approved demand manifest; does not convert academic credits.
                  </p>
                  <label className="text-[12px]">Component count
                    <input aria-label="Component count" type="number" min={1} value={creditsCount} onChange={(event) => setCreditsCount(event.target.value)} className={`${UI_INPUT} mt-1 tabular-nums`} />
                  </label>
                  <label className="text-[12px]">Manifest SHA-256
                    <input aria-label="Component manifest SHA-256" value={creditsDigest} onChange={(event) => setCreditsDigest(event.target.value)} maxLength={64} className={`${UI_INPUT} mt-1 font-mono text-[12px]`} />
                  </label>
                  <label className="text-[12px] sm:col-span-2">Immutable source reference
                    <input aria-label="Component manifest source reference" value={creditsSourceRef} onChange={(event) => setCreditsSourceRef(event.target.value)} className={`${UI_INPUT} mt-1`} />
                  </label>
                </fieldset>
              )}

              {topic === 'GPU_ROOMS' && (
                <fieldset className={`${UI_SURFACE} space-y-3 p-4`}>
                  <legend className="px-1 text-[13px] font-semibold">GPU-required courses and compatible rooms</legend>
                  {gpuRoomDrafts.map((row, index) => (
                    <div key={index} className="grid items-end gap-2 sm:grid-cols-[1fr_2fr_auto]">
                      <label className="text-[12px]">Exact course code
                        <input aria-label={`GPU course code ${index + 1}`} value={row.subjectCode} onChange={(event) => setGpuRoomDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, subjectCode: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} />
                      </label>
                      <label className="text-[12px]">Compatible room codes
                        <input aria-label={`GPU room codes ${index + 1}`} value={row.roomCodes} onChange={(event) => setGpuRoomDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, roomCodes: event.target.value } : item)))} placeholder="Comma-separated, source-approved codes" className={`${UI_INPUT} mt-1`} />
                      </label>
                      <button type="button" onClick={() => setGpuRoomDrafts((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className={UI_SECONDARY_BTN}>Remove</button>
                    </div>
                  ))}
                  <button type="button" onClick={() => setGpuRoomDrafts((rows) => [...rows, { subjectCode: '', roomCodes: '' }])} className={UI_SECONDARY_BTN}>Add course mapping</button>
                </fieldset>
              )}

              {topic === 'TAS' && (
                <fieldset className={`${UI_SURFACE} space-y-3 p-4`}>
                  <legend className="px-1 text-[13px] font-semibold">Exact shared teaching sessions</legend>
                  <p className="text-[12px] text-slate-600 dark:text-slate-400">
                    Each group requires a verified shared lead, matching section demand, and room capacity for combined enrollment.
                  </p>
                  {tasDrafts.map((row, index) => (
                    <div key={index} className="grid gap-2.5 rounded-lg border border-slate-200 bg-white p-3 sm:grid-cols-2 dark:border-[#2a2e38] dark:bg-[#0e1014]">
                      <label className="text-[12px]">Group ID<input aria-label={`TAS group ID ${index + 1}`} value={row.groupId} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, groupId: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} /></label>
                      <label className="text-[12px]">Section IDs<input aria-label={`TAS section IDs ${index + 1}`} value={row.sectionIds} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, sectionIds: event.target.value } : item)))} placeholder="Two or more database IDs" className={`${UI_INPUT} mt-1`} /></label>
                      <label className="text-[12px]">Exact subject code<input aria-label={`TAS subject code ${index + 1}`} value={row.subjectCode} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, subjectCode: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} /></label>
                      <label className="text-[12px]">Component<select aria-label={`TAS component ${index + 1}`} value={row.componentType} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, componentType: event.target.value as TasDraft['componentType'] } : item)))} className={`${UI_INPUT} mt-1`}><option>L</option><option>T</option><option>P</option></select></label>
                      <label className="text-[12px]">Weekly periods<input aria-label={`TAS periods ${index + 1}`} type="number" min={1} value={row.periods} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, periods: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} /></label>
                      <label className="text-[12px]">Required room code (optional)<input aria-label={`TAS room code ${index + 1}`} value={row.roomCode} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, roomCode: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} /></label>
                      <label className="text-[12px] sm:col-span-2">Evidence reference<input aria-label={`TAS source reference ${index + 1}`} value={row.sourceRef} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, sourceRef: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} /></label>
                      <button type="button" onClick={() => setTasDrafts((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className={`${UI_SECONDARY_BTN} justify-self-start`}>Remove group</button>
                    </div>
                  ))}
                  <button type="button" onClick={() => setTasDrafts((rows) => [...rows, { groupId: '', sectionIds: '', subjectCode: '', componentType: 'L', periods: '', sourceRef: '', roomCode: '' }])} className={UI_SECONDARY_BTN}>Add shared group</button>
                </fieldset>
              )}

              {topic === 'RELIEF' && (
                <fieldset className={`${UI_SURFACE} space-y-3 p-4`}>
                  <legend className="px-1 text-[13px] font-semibold">Verified faculty relief manifest and cadre limits</legend>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="text-[12px]">Eligible faculty count<input aria-label="Eligible faculty count" type="number" min={1} value={reliefFacultyCount} onChange={(event) => setReliefFacultyCount(event.target.value)} className={`${UI_INPUT} mt-1`} /></label>
                    <label className="text-[12px]">Faculty manifest SHA-256<input aria-label="Faculty manifest SHA-256" value={reliefDigest} onChange={(event) => setReliefDigest(event.target.value)} maxLength={64} className={`${UI_INPUT} mt-1 font-mono text-[12px]`} /></label>
                    <label className="text-[12px] sm:col-span-2">Immutable source reference<input aria-label="Faculty manifest source reference" value={reliefSourceRef} onChange={(event) => setReliefSourceRef(event.target.value)} className={`${UI_INPUT} mt-1`} /></label>
                  </div>
                  {cadreLimits.map((row, index) => (
                    <div key={index} className="grid items-end gap-2 sm:grid-cols-[1fr_1fr_auto]">
                      <label className="text-[12px]">Faculty cadre<input aria-label={`Relief cadre ${index + 1}`} value={row.cadre} onChange={(event) => setCadreLimits((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, cadre: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} /></label>
                      <label className="text-[12px]">Weekly limit<input aria-label={`Relief weekly limit ${index + 1}`} type="number" min={0} value={row.weeklyLimit} onChange={(event) => setCadreLimits((rows) => rows.map((item, rowIndex) => (rowIndex === index ? { ...item, weeklyLimit: event.target.value } : item)))} className={`${UI_INPUT} mt-1`} /></label>
                      <button type="button" onClick={() => setCadreLimits((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className={UI_SECONDARY_BTN}>Remove</button>
                    </div>
                  ))}
                  <button type="button" onClick={() => setCadreLimits((rows) => [...rows, { cadre: '', weeklyLimit: '' }])} className={UI_SECONDARY_BTN}>Add cadre limit</button>
                </fieldset>
              )}

              {topic !== 'BELL_TIMES' && topicMetadata[topic] && (
                <div className="rounded-lg border border-[#533afd]/20 bg-[#533afd]/5 p-3 text-[12px] text-slate-800 dark:border-[#7865ff]/30 dark:bg-[#533afd]/10 dark:text-slate-200">
                  <p><strong>Required fields:</strong> {topicMetadata[topic].required_keys.join(', ')}</p>
                  <p className="mt-1"><strong>Solver path:</strong> {topicMetadata[topic].solver_route}</p>
                  <p className="mt-1"><strong>Independent check:</strong> {topicMetadata[topic].independent_route}</p>
                </div>
              )}

              {!POLICY_TOPICS.includes(topic) && (
                <div className="space-y-2">
                  <label htmlFor="policy-parameters" className="block text-[12px] font-medium">Policy parameters (JSON)</label>
                  <textarea id="policy-parameters" value={parametersJson} onChange={(event) => setParametersJson(event.target.value)} rows={8} spellCheck={false} className={`${UI_INPUT} h-auto py-2 font-mono`} />
                </div>
              )}
            </>
          )}

          {topic === 'BELL_TIMES' && (
            <fieldset disabled={saving || loadingCalendars || !academicYearId} className="space-y-2">
              <legend className="text-[12px] font-semibold text-slate-800 dark:text-slate-200">Shifts to include</legend>
              {loadingCalendars ? (
                <p className="text-[12px] text-slate-600 dark:text-slate-400">
                  <Loader2 className="mr-2 inline h-3.5 w-3.5 animate-spin" />
                  Loading saved shifts and periods…
                </p>
              ) : shiftCalendars.length === 0 ? (
                <p role="status" className="text-[12px] text-amber-800 dark:text-amber-300">
                  No active shifts are configured for this academic period.{' '}
                  <Link href="/configure?tab=institution" className="font-semibold underline underline-offset-2">
                    Open time-grid configuration
                  </Link>.
                </p>
              ) : (
                <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                  {shiftCalendars.map(({ shift, calendar, issue }) => (
                    <label
                      key={shift.code}
                      className={`${UI_SURFACE} flex cursor-pointer items-start gap-2.5 p-3 hover:border-slate-300 dark:hover:border-[#343944]`}
                    >
                      <input
                        type="checkbox"
                        checked={selectedShifts.includes(shift.code)}
                        onChange={() =>
                          setSelectedShifts((current) =>
                            current.includes(shift.code) ? current.filter((code) => code !== shift.code) : [...current, shift.code],
                          )
                        }
                        className="mt-0.5"
                      />
                      <span>
                        <span className="block text-[13px] font-medium text-slate-900 dark:text-slate-100">
                          {shift.name || shift.code}{' '}
                          <span className="text-[11px] font-normal text-slate-600 dark:text-slate-400">{shift.code}</span>
                        </span>
                        <span className={`mt-0.5 block text-[11px] ${issue ? 'text-amber-800 dark:text-amber-300' : 'text-emerald-700 dark:text-emerald-300'}`}>
                          {issue || `${calendar?.working_days.join(', ')} · P1–P${calendar?.daily_periods}`}
                        </span>
                        {issue && (
                          <Link
                            href="/configure?tab=institution"
                            className="mt-1.5 inline-block text-[11px] font-semibold text-[#533afd] underline underline-offset-2 dark:text-[#a89aff]"
                          >
                            Open time-grid configuration
                          </Link>
                        )}
                      </span>
                    </label>
                  ))}
                </div>
              )}
            </fieldset>
          )}

          <fieldset disabled={saving || !academicYearId} className="space-y-2.5">
            <legend className="text-[12px] font-semibold text-slate-800 dark:text-slate-200">Policy scope</legend>
            <div className="flex flex-wrap gap-5">
              <label className="flex items-center gap-2 text-[13px] cursor-pointer">
                <input type="radio" name="scope" checked={scopeMode === 'institution'} onChange={() => setScopeMode('institution')} />
                All sections in this institution and academic period
              </label>
              <label className="flex items-center gap-2 text-[13px] cursor-pointer">
                <input type="radio" name="scope" checked={scopeMode === 'selected'} onChange={() => setScopeMode('selected')} />
                Specific programs, cohort years, sections, or components
              </label>
            </div>
            {scopeMode === 'selected' && (
              <div className={`${UI_SURFACE} grid gap-3 p-4 sm:grid-cols-2`}>
                <label className="text-[12px] text-slate-700 dark:text-slate-300">Program codes (comma separated)<input value={programCodes} onChange={(event) => setProgramCodes(event.target.value)} className={`${UI_INPUT} mt-1`} /></label>
                <label className="text-[12px] text-slate-700 dark:text-slate-300">Cohort year levels<input value={cohortYears} onChange={(event) => setCohortYears(event.target.value)} placeholder="1, 2, 3, 4" className={`${UI_INPUT} mt-1`} /></label>
                <label className="text-[12px] text-slate-700 dark:text-slate-300 sm:col-span-2">Section IDs<input value={sectionIds} onChange={(event) => setSectionIds(event.target.value)} placeholder="Database section IDs" className={`${UI_INPUT} mt-1`} /></label>
                <div className="sm:col-span-2">
                  <span className="text-[12px] text-slate-700 dark:text-slate-300">Components</span>
                  <div className="mt-1.5 flex flex-wrap gap-3">
                    {(['L', 'T', 'P', 'ACTIVITY'] as const).map((item) => (
                      <label key={item} className="flex items-center gap-1.5 text-[12px] font-medium cursor-pointer">
                        <input type="checkbox" checked={components.includes(item)} onChange={() => toggleComponent(item)} />
                        {item}
                      </label>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </fieldset>

          <div className="grid gap-3.5 sm:grid-cols-2">
            <label className="text-[12px] font-medium text-slate-700 dark:text-slate-300">
              Source authority
              <input
                required
                value={sourceAuthority}
                onChange={(event) => setSourceAuthority(event.target.value)}
                placeholder="Institutional authority for this policy"
                className={`${UI_INPUT} mt-1`}
              />
            </label>
            <label className="text-[12px] font-medium text-slate-700 dark:text-slate-300">
              Proposal reason
              <textarea
                required
                value={proposalReason}
                onChange={(event) => setProposalReason(event.target.value)}
                rows={2}
                placeholder="Summarize why this revision is proposed…"
                className={`${UI_INPUT} mt-1 h-auto py-2`}
              />
            </label>
          </div>

          {topic === 'BELL_TIMES' &&
            !loadingCalendars &&
            selectedShifts.some((code) => shiftCalendars.some((item) => item.shift.code === code && item.issue)) && (
              <p className="text-[12px] font-medium text-amber-800 dark:text-amber-300" role="status">
                Complete the selected shift calendar before proposing bell times. Use the time-grid configuration link above, then refresh this page.
              </p>
            )}

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-200/80 dark:border-[#24272e]">
            <button
              type="submit"
              disabled={
                saving ||
                (topic === 'BELL_TIMES' && (loadingCalendars || !selectedCalendarsReady)) ||
                (topic === 'SAT_P8' && !notApplicable && !satP8CalendarsReady) ||
                !academicYearId ||
                scopeMode === 'unset'
              }
              className={UI_PRIMARY_BTN}
            >
              {saving ? 'Saving…' : 'Save proposal for review'}
            </button>
          </div>
        </form>
      </motion.section>

      <ConfirmDialog
        open={Boolean(confirmDecision)}
        title={
          confirmDecision
            ? `${confirmDecision.action === 'REJECTED' ? 'Reject' : 'Revoke'} ${confirmDecision.version.topic} r${confirmDecision.version.revision}?`
            : ''
        }
        description={
          confirmDecision?.action === 'REJECTED'
            ? 'This permanently closes the proposal in the hash-chained audit history.'
            : 'Revoking removes this approved record from active snapshot compilation. Provide your reason and source evidence below.'
        }
        confirmLabel={confirmDecision?.action === 'REJECTED' ? 'Reject proposal' : 'Revoke approval'}
        confirmTone="danger"
        busy={saving}
        onCancel={() => setConfirmDecision(null)}
        onConfirm={() => {
          if (!confirmDecision) return;
          const target = confirmDecision;
          setConfirmDecision(null);
          void makeDecision(target.version, target.action);
        }}
      >
        {confirmDecision?.action === 'REVOKED' && (
          <div className="space-y-2.5">
            <label className="block text-[12px] font-medium text-slate-700 dark:text-slate-300">
              Decision reason
              <input
                type="text"
                value={decisionFields[confirmDecision.version.id]?.reason || ''}
                onChange={(e) => {
                  const id = confirmDecision.version.id;
                  const existing = decisionFields[id] || { reason: '', source_evidence: '' };
                  setDecisionFields((curr) => ({ ...curr, [id]: { ...existing, reason: e.target.value } }));
                }}
                placeholder="Why is this approval being revoked?"
                className={`${UI_INPUT} mt-1`}
              />
            </label>
            <label className="block text-[12px] font-medium text-slate-700 dark:text-slate-300">
              Source evidence
              <input
                type="text"
                value={decisionFields[confirmDecision.version.id]?.source_evidence || ''}
                onChange={(e) => {
                  const id = confirmDecision.version.id;
                  const existing = decisionFields[id] || { reason: '', source_evidence: '' };
                  setDecisionFields((curr) => ({ ...curr, [id]: { ...existing, source_evidence: e.target.value } }));
                }}
                placeholder="Committee minute or authority reference"
                className={`${UI_INPUT} mt-1`}
              />
            </label>
          </div>
        )}
      </ConfirmDialog>
    </main>
  );
}
