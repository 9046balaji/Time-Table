'use client';

import { FormEvent, useCallback, useEffect, useRef, useState } from 'react';
import { AlertCircle, CheckCircle2, ClipboardCheck, Loader2, RefreshCw } from 'lucide-react';
import Link from 'next/link';
import {
  academicPolicyApi,
  AcademicPolicyDecisionPayload,
  AcademicPolicyProposalPayload,
  AcademicPolicyScope,
  AcademicPolicyTopicMetadata,
  AcademicPolicyVersion,
  ApprovedBellCalendar,
  timetableApi,
} from '@/lib/api';
import { AUTH_STATE_EVENT, authenticatedFetch } from '@/lib/auth';
import { getApiBaseUrl } from '@/lib/api';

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
const POLICY_TOPICS = ['COUNSELLING', 'YEAR3_SL', 'YEAR4_SL', 'CREDITS', 'LIBRARY', 'SAT_P8', 'LAB_SPAN', 'WEEKLY_QUOTAS', 'MINORS', 'GPU_ROOMS', 'TAS', 'RELIEF', 'BELL_TIMES'] as const;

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

export default function AcademicPoliciesPage() {
  const [identity, setIdentity] = useState<Identity | null>(null);
  const [years, setYears] = useState<AcademicYear[]>([]);
  const [academicYearId, setAcademicYearId] = useState<number | null>(null);
  const [versions, setVersions] = useState<AcademicPolicyVersion[]>([]);
  const [topicMetadata, setTopicMetadata] = useState<AcademicPolicyTopicMetadata['parameter_schemas']>({});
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
  const topicMetadataLoadRef = useRef(false);

  const canEdit = EDITOR_ROLES.has(String(identity?.role || '').toUpperCase());
  const currentPolicyStatuses = new Set(['PROPOSED', 'REVIEWED', 'APPROVED']);
  const matchingVersions = [...versions]
    .filter((version) => topicFilter === 'ALL' || version.topic === topicFilter)
    .filter((version) => showHistory || currentPolicyStatuses.has(version.status))
    .filter((version) => statusFilter === 'ALL'
      || (statusFilter === 'NEEDS_ACTION' && ['PROPOSED', 'REVIEWED'].includes(version.status))
      || (statusFilter === 'APPROVED' && version.status === 'APPROVED'))
    .filter((version) => {
      const query = searchText.trim().toLowerCase();
      return !query || [version.topic, version.rule_version, version.proposer_email, version.source_authority,
        version.proposal_reason, version.status].some((value) => String(value || '').toLowerCase().includes(query));
    })
    .sort((left, right) => right.id - left.id);
  const pageSize = 20;
  const pageCount = Math.max(1, Math.ceil(matchingVersions.length / pageSize));
  const visibleVersions = matchingVersions.slice((page - 1) * pageSize, page * pageSize);
  const historicalCount = historyLoaded ? versions.filter((version) =>
    !currentPolicyStatuses.has(version.status) && (topicFilter === 'ALL' || version.topic === topicFilter),
  ).length : 0;
  const selectedCalendarsReady = selectedShifts.length > 0 && selectedShifts.every((code) =>
    shiftCalendars.some((value) => value.shift.code === code && value.calendar),
  );
  const needsActionCount = versions.filter((version) => ['PROPOSED', 'REVIEWED'].includes(version.status)).length;
  const approvedCount = versions.filter((version) => version.status === 'APPROVED').length;
  const loadPolicies = useCallback(async (yearId: number, includeClosed = false) => {
    const requestId = ++policyRequestRef.current;
    // Event details are verified server-side but serialized only on the
    // per-record audit request after a user opens it.
    const result = await academicPolicyApi.list(yearId, false, !includeClosed);
    if (requestId !== policyRequestRef.current || selectedYearRef.current !== yearId) return;
    setVersions(result.data);
    setHistoryLoaded(includeClosed);
  }, []);

  const loadCalendars = useCallback(async (yearId: number) => {
    const requestId = ++calendarRequestRef.current;
    setLoadingCalendars(true);
    try {
      const shiftResult = await timetableApi.getCalendarShifts(yearId);
      const shifts: Shift[] = (shiftResult.data || [])
        .filter((shift) => shift.is_active !== false)
        .map((shift) => ({ code: shift.code, name: shift.name, is_active: shift.is_active }));
      const effectiveShifts = shifts.length ? shifts : [{ code: 'REGULAR', name: 'Regular' }];
      const values = await Promise.all(effectiveShifts.map(async (shift) => {
        const result = await timetableApi.getPeriodConfigs(shift.code, yearId);
        const rows = (result.data || []).map((row) => ({
          day: row.day,
          period: Number.isInteger(row.period) && row.period > 0 ? row.period : null,
          is_blocked: row.is_blocked,
        }));
        const built = calendarFromRows(rows);
        return { shift, rows, calendar: built.calendar, issue: built.issue };
      }));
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
        authenticatedFetch(`${getApiBaseUrl()}/api/v1/auth/me`),
        timetableApi.getAcademicYears(),
      ]);
      if (requestId !== pageRequestRef.current) return;
      if (!identityResponse.ok) throw new Error('Sign in with an institutional account to manage academic policies.');
      const user = await identityResponse.json() as Identity;
      const yearList = yearResponse.data || [];
      setIdentity(user);
      setYears(yearList);
      const selectedYear = yearList.find((year) => year.is_current)?.id ?? yearList[0]?.id ?? null;
      selectedYearRef.current = selectedYear;
      setAcademicYearId(selectedYear);
      if (selectedYear && EDITOR_ROLES.has(String(user.role || '').toUpperCase())) {
        // The inbox is the primary workflow. Do not hold it behind the
        // secondary calendar lookups needed only to propose Bell Times.
        await loadPolicies(selectedYear);
        void loadCalendars(selectedYear);
      }
    } catch (loadError) {
      if (requestId === pageRequestRef.current) setError(loadError instanceof Error ? loadError.message : 'Could not load academic policy configuration.');
    } finally {
      if (requestId === pageRequestRef.current) setLoading(false);
    }
  }, [loadCalendars, loadPolicies]);

  useEffect(() => {
    if (!initialLoadRef.current) {
      initialLoadRef.current = true;
      void loadPage();
    }
    if (!topicMetadataLoadRef.current) {
      topicMetadataLoadRef.current = true;
      void academicPolicyApi.topics()
        .then((response) => setTopicMetadata(response.data.parameter_schemas))
        .catch(() => setTopicMetadata({}));
    }
    const refresh = () => { void loadPage(); };
    window.addEventListener(AUTH_STATE_EVENT, refresh);
    return () => window.removeEventListener(AUTH_STATE_EVENT, refresh);
  }, [loadPage]);

  const changeYear = async (yearId: number) => {
    selectedYearRef.current = yearId;
    setAcademicYearId(yearId);
    setVersions([]);
    setHistoryLoaded(false);
    setShowHistory(false);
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
    return selectedScope.program_codes.length || selectedScope.cohort_years.length
      || selectedScope.section_ids.length || selectedScope.components.length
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
      if (!counsellingDay || !Number.isInteger(period) || period < 1 || period > 8) {
        setError('Choose a weekday and a period from 1 through 8 for counselling.');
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
      if (!allowed_slots.length || allowed_slots.some((slot) => !slot.day || !Number.isInteger(slot.period) || slot.period < 1 || slot.period > 8)) {
        setError('Add at least one valid weekday and period coordinate for the SL window.');
        return;
      }
      parameters = { applicable: true, allowed_slots };
    } else if (topic === 'WEEKLY_QUOTAS') {
      const periods_by_section = Object.fromEntries(quotaDrafts.map((row) => [row.sectionId.trim(), Number(row.periods)]));
      if (!quotaDrafts.length || quotaDrafts.some((row) => !/^\d+$/.test(row.sectionId.trim()) || !/^\d+$/.test(row.periods))
        || new Set(quotaDrafts.map((row) => row.sectionId.trim())).size !== quotaDrafts.length) {
        setError('Enter unique section IDs and non-negative weekly period counts for the quota map.');
        return;
      }
      parameters = { periods_by_section };
    } else if (topic === 'MINORS') {
      const periods = minorPeriods.split(',').map((value) => Number(value.trim()));
      if (!minorDays.length || !minorPeriods.trim() || periods.some((period) => !Number.isInteger(period) || period < 1 || period > 8)) {
        setError('Select at least one weekday and enter unique period numbers from 1 through 8.');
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
      if (!libraryDrafts.length || libraryDrafts.some((row) => !/^\d+$/.test(row.sectionId.trim()) || !/^\d+$/.test(row.periods))
        || new Set(libraryDrafts.map((row) => row.sectionId.trim())).size !== libraryDrafts.length
        || !libraryDays.length || !libraryPeriods.trim()
        || allowed_periods.some((period) => !Number.isInteger(period) || period < 1 || period > 8)
        || new Set(allowed_periods).size !== allowed_periods.length) {
        setError('Enter unique section counts, at least one allowed day, and unique allowed periods from 1 through 8.');
        return;
      }
      parameters = { required_periods_by_section, allowed_days: libraryDays, allowed_periods };
    } else if (topic === 'CREDITS') {
      if (!/^\d+$/.test(creditsCount) || Number(creditsCount) < 1
        || !/^[0-9a-fA-F]{64}$/.test(creditsDigest) || !creditsSourceRef.trim()) {
        setError('Enter the positive component count, the verified 64-character manifest SHA-256, and its immutable source reference.');
        return;
      }
      parameters = { unit: 'weekly_periods', coverage_scope: 'all_selected_components', component_count: Number(creditsCount), component_manifest_sha256: creditsDigest.trim().toUpperCase(), source_ref: creditsSourceRef.trim() };
    } else if (topic === 'GPU_ROOMS') {
      const entries = gpuRoomDrafts.map((row) => ({ course: row.subjectCode.trim().toUpperCase(), rooms: row.roomCodes.split(',').map((code) => code.trim().toUpperCase()).filter(Boolean) }));
      if (!entries.length || entries.some((item) => !item.course || !item.rooms.length || new Set(item.rooms).size !== item.rooms.length)
        || new Set(entries.map((item) => item.course)).size !== entries.length) {
        setError('Enter each exact GPU-required course once, with one or more unique compatible room codes.');
        return;
      }
      parameters = { applicable: true, course_room_codes: Object.fromEntries(entries.map((item) => [item.course, item.rooms])) };
    } else if (topic === 'TAS') {
      const required_joint_sessions = tasDrafts.map((row) => {
        const parsedSectionIds = parsePositiveIds(row.sectionIds);
        return { row, parsedSectionIds };
      });
      if (!required_joint_sessions.length || required_joint_sessions.some(({ row, parsedSectionIds }) =>
        !row.groupId.trim() || !parsedSectionIds || parsedSectionIds.length < 2 || !row.subjectCode.trim()
        || new Set(row.sectionIds.split(',').map((value) => value.trim())).size !== parsedSectionIds.length
        || !/^\d+$/.test(row.periods) || Number(row.periods) < 1 || !row.sourceRef.trim())
        || new Set(required_joint_sessions.map(({ row }) => row.groupId.trim()).values()).size !== required_joint_sessions.length) {
        setError('Enter each joint-session group with at least two section IDs, exact course/component, weekly periods, and evidence reference.');
        return;
      }
      parameters = {
        required_joint_sessions: required_joint_sessions.map(({ row, parsedSectionIds }) => ({
          group_id: row.groupId.trim(), section_ids: parsedSectionIds!, subject_code: row.subjectCode.trim().toUpperCase(),
          component_type: row.componentType, periods: Number(row.periods), source_ref: row.sourceRef.trim(),
          faculty_mode: 'SHARED_LEAD', ...(row.roomCode.trim() ? { room_code: row.roomCode.trim().toUpperCase() } : {}),
        })),
        not_applicable_reason: '',
      };
    } else if (topic === 'RELIEF') {
      const limits_by_cadre = Object.fromEntries(cadreLimits.map((row) => [row.cadre.trim().toUpperCase(), { weekly_limit: Number(row.weeklyLimit) }]));
      if (!/^\d+$/.test(reliefFacultyCount) || Number(reliefFacultyCount) < 1
        || !/^[0-9a-fA-F]{64}$/.test(reliefDigest) || !reliefSourceRef.trim()
        || !cadreLimits.length || cadreLimits.some((row) => !row.cadre.trim() || !/^\d+$/.test(row.weeklyLimit))
        || new Set(cadreLimits.map((row) => row.cadre.trim().toUpperCase())).size !== cadreLimits.length) {
        setError('Enter the verified faculty count and manifest SHA-256, source reference, and one weekly limit per unique cadre.');
        return;
      }
      parameters = { unit: 'weekly_contact_periods', coverage_scope: 'all_solver_eligible_faculty', faculty_count: Number(reliefFacultyCount), faculty_manifest_sha256: reliefDigest.trim().toUpperCase(), limits_by_cadre, source_ref: reliefSourceRef.trim() };
    } else {
      try {
        const parsed: unknown = JSON.parse(parametersJson);
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('Policy parameters must be a JSON object.');
        parameters = parsed as Record<string, unknown>;
      } catch (parseError) {
        setError(parseError instanceof Error ? parseError.message : 'Enter valid policy parameter JSON.');
        return;
      }
    }
    const currentApproved = versions.find((version) => version.topic === topic && version.status === 'APPROVED' && sameScope(version.scope, policyScope));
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
      if (academicYearId) await loadPolicies(academicYearId);
      setNotice(`${action} recorded in the policy event history.`);
      setDecisionFields((current) => ({ ...current, [version.id]: { reason: '', source_evidence: '' } }));
    } catch (decisionError) {
      setError(decisionError instanceof Error ? decisionError.message : 'Policy decision was not recorded. Reload and review its event sequence.');
    } finally {
      setSaving(false);
    }
  };

  const toggleAuditTrail = async (version: AcademicPolicyVersion) => {
    if (expandedHistory.has(version.id)) {
      setExpandedHistory((current) => { const next = new Set(current); next.delete(version.id); return next; });
      return;
    }
    if (!version.history.length) {
      setLoadingHistory((current) => new Set(current).add(version.id));
      try {
        const response = await academicPolicyApi.detail(version.id);
        setVersions((current) => current.map((item) => item.id === version.id ? response.data : item));
      } catch (historyError) {
        setError(historyError instanceof Error ? historyError.message : 'Could not load the policy audit trail.');
        setLoadingHistory((current) => { const next = new Set(current); next.delete(version.id); return next; });
        return;
      }
      setLoadingHistory((current) => { const next = new Set(current); next.delete(version.id); return next; });
    }
    setExpandedHistory((current) => new Set(current).add(version.id));
  };

  const toggleComponent = (component: AcademicPolicyScope['components'][number]) => {
    setComponents((current) => current.includes(component)
      ? current.filter((value) => value !== component)
      : [...current, component]);
  };

  if (loading) {
    return <main className="p-6 text-slate-700 dark:text-slate-300" role="status"><Loader2 className="mr-2 inline h-4 w-4 animate-spin" />Loading approved policy workflow…</main>;
  }

  if (!canEdit) {
    return (
    <main className="mx-auto max-w-4xl p-6 text-slate-900 dark:text-slate-100">
        <header className="mb-6 flex items-center gap-3"><ClipboardCheck className="h-6 w-6 text-indigo-600 dark:text-indigo-400" /><h1 className="text-2xl font-bold text-slate-950 dark:text-white">Academic Policy Approvals</h1></header>
        <div className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-950 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-100" role="status">
          This workflow requires an active institution member with policy editor permissions. The API enforces the same role and tenant checks.
        </div>
      </main>
    );
  }

  return (
    <main className="mx-auto flex max-w-6xl flex-col gap-6 p-6 text-slate-900 dark:text-slate-100">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <ClipboardCheck className="h-7 w-7 text-indigo-400" />
          <div>
            <h1 className="text-2xl font-bold text-slate-950 dark:text-white">Academic Policy Approvals</h1>
            <p className="text-sm text-slate-600 dark:text-slate-400">Versioned policy proposals, independent review, approval evidence, and audit history.</p>
          </div>
        </div>
        <button type="button" onClick={() => academicYearId && void Promise.all([loadPolicies(academicYearId, showHistory || historyLoaded), loadCalendars(academicYearId)])}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-sm hover:bg-slate-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-indigo-600 dark:border-slate-700 dark:hover:bg-slate-800 dark:focus-visible:outline-indigo-400">
          <RefreshCw className="h-4 w-4" />Refresh
        </button>
      </header>

      {error && <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-300 bg-rose-50 p-3 text-sm text-rose-950 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-100"><AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />{error}</div>}
      {notice && <div role="status" className="flex items-start gap-2 rounded-lg border border-emerald-300 bg-emerald-50 p-3 text-sm text-emerald-950 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-100"><CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />{notice}</div>}

      <aside className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-100">
        <p className="font-semibold">Approval alone does not activate a policy for generation.</p>
        <p className="mt-1">Verified approvals are compiled into a typed policy snapshot. Generation remains blocked whenever a selected policy topic is not fully connected to both solver enforcement and independent validation.</p>
        <Link className="mt-2 inline-flex font-medium text-indigo-800 underline underline-offset-2 dark:text-indigo-200" href="/constraints">Open Rules &amp; Constraints Engine</Link>
      </aside>

      <section className="order-1 rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900/70">
        <label htmlFor="policy-year" className="mb-2 block text-sm font-semibold text-slate-800 dark:text-slate-100">Academic period</label>
        <select id="policy-year" value={academicYearId ?? ''} onChange={(event) => void changeYear(Number(event.target.value))}
          className="w-full max-w-md rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100">
          <option value="" disabled>Select an academic period</option>
          {years.map((year) => <option key={year.id} value={year.id}>{year.label || `${year.year} · Semester ${year.semester}`}{year.is_current ? ' (current)' : ''}</option>)}
        </select>
      </section>

      <section className="order-3 rounded-xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900/70">
        <h2 className="mb-1 text-lg font-semibold">Propose an academic policy</h2>
        <p className="mb-5 text-sm text-slate-600 dark:text-slate-400">{topic === 'BELL_TIMES' ? 'The proposal copies weekdays and period coordinates from the selected year’s saved calendars. Break rows remain governed by those calendars and are not fabricated here.' : 'Use the structured fields to record the exact approved policy values. The compiler checks the supported schema and generation stays blocked if execution coverage is missing.'}</p>
        <form onSubmit={submitProposal} className="space-y-5">
          <label htmlFor="policy-topic" className="block text-sm font-semibold">Policy topic</label>
          <select id="policy-topic" value={topic} onChange={(event) => { setTopic(event.target.value as (typeof POLICY_TOPICS)[number]); setParametersJson('{\n  \n}'); setCounsellingDay(''); setCounsellingPeriod(''); setLabSpanLimit(''); setSatP8Blocked(true); setSlSlots([{ day: '', period: '' }]); setQuotaDrafts([{ sectionId: '', periods: '' }]); setMinorDays([]); setMinorPeriods(''); setMinorScopeMode('global'); setLibraryDrafts([{ sectionId: '', periods: '' }]); setLibraryDays([]); setLibraryPeriods(''); setCreditsCount(''); setCreditsDigest(''); setCreditsSourceRef(''); setGpuRoomDrafts([{ subjectCode: '', roomCodes: '' }]); setTasDrafts([{ groupId: '', sectionIds: '', subjectCode: '', componentType: 'L', periods: '', sourceRef: '', roomCode: '' }]); setReliefFacultyCount(''); setReliefDigest(''); setReliefSourceRef(''); setCadreLimits([{ cadre: '', weeklyLimit: '' }]); setNotApplicable(false); setNotApplicableReason(''); }} className="w-full max-w-md rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100">
            {POLICY_TOPICS.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
          {topic !== 'BELL_TIMES' && <fieldset className="space-y-2 rounded-lg border border-slate-200 p-3 dark:border-slate-800">
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={notApplicable} onChange={(event) => setNotApplicable(event.target.checked)} />This topic is explicitly not applicable</label>
            {notApplicable && <label className="block text-sm">Source-backed reason<textarea value={notApplicableReason} onChange={(event) => setNotApplicableReason(event.target.value)} rows={2} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>}
          </fieldset>}
          {!notApplicable && <>
          {topic === 'COUNSELLING' && <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-sm font-medium">Counselling weekday<select aria-label="Counselling weekday" value={counsellingDay} onChange={(event) => setCounsellingDay(event.target.value)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"><option value="">Select a weekday from the approved source</option>{WEEKDAY_ORDER.slice(0, 6).map((day) => <option key={day} value={day}>{day}</option>)}</select></label>
            <label className="text-sm font-medium">Counselling period<input aria-label="Counselling period" type="number" min={1} max={8} value={counsellingPeriod} onChange={(event) => setCounsellingPeriod(event.target.value)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
          </div>}
          {topic === 'SAT_P8' && <label className="flex items-start gap-2 rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800"><input type="checkbox" checked={satP8Blocked} onChange={(event) => setSatP8Blocked(event.target.checked)} /><span>Block Saturday Period 8 <span className="block text-xs text-slate-600 dark:text-slate-400">This policy topic only supports the canonical Saturday P8 coordinate.</span></span></label>}
          {topic === 'LAB_SPAN' && <label className="block max-w-sm text-sm font-medium">Maximum continuous lab periods<input aria-label="Maximum continuous lab periods" type="number" min={1} max={8} value={labSpanLimit} onChange={(event) => setLabSpanLimit(event.target.value)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>}
          {(topic === 'YEAR3_SL' || topic === 'YEAR4_SL') && <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3 dark:border-slate-800"><legend className="px-1 text-sm font-semibold">Approved SL/EL window</legend>
            {slSlots.map((slot, index) => <div key={index} className="grid items-end gap-2 sm:grid-cols-[1fr_1fr_auto]"><label className="text-xs">Weekday<select aria-label={`SL weekday ${index + 1}`} value={slot.day} onChange={(event) => setSlSlots((rows) => rows.map((row, rowIndex) => rowIndex === index ? { ...row, day: event.target.value } : row))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"><option value="">Select day</option>{WEEKDAY_ORDER.slice(0, 6).map((day) => <option key={day} value={day}>{day}</option>)}</select></label><label className="text-xs">Period<input aria-label={`SL period ${index + 1}`} type="number" min={1} max={8} value={slot.period} onChange={(event) => setSlSlots((rows) => rows.map((row, rowIndex) => rowIndex === index ? { ...row, period: event.target.value } : row))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label><button type="button" onClick={() => setSlSlots((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className="rounded border border-slate-300 px-3 py-2 text-sm dark:border-slate-700">Remove</button></div>)}
            <button type="button" onClick={() => setSlSlots((rows) => [...rows, { day: '', period: '' }])} className="rounded border border-indigo-300 px-3 py-2 text-sm text-indigo-800 dark:border-indigo-800 dark:text-indigo-200">Add coordinate</button>
          </fieldset>}
          {topic === 'WEEKLY_QUOTAS' && <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3 dark:border-slate-800"><legend className="px-1 text-sm font-semibold">Weekly period quota by section</legend>
            {quotaDrafts.map((row, index) => <div key={index} className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]"><label className="text-xs">Section ID<input aria-label={`Quota section ID ${index + 1}`} inputMode="numeric" value={row.sectionId} onChange={(event) => setQuotaDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, sectionId: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label><label className="text-xs">Periods per week<input aria-label={`Quota periods ${index + 1}`} type="number" min={0} value={row.periods} onChange={(event) => setQuotaDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, periods: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label><button type="button" onClick={() => setQuotaDrafts((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className="self-end rounded border border-slate-300 px-3 py-2 text-sm dark:border-slate-700">Remove</button></div>)}
            <button type="button" onClick={() => setQuotaDrafts((rows) => [...rows, { sectionId: '', periods: '' }])} className="rounded border border-indigo-300 px-3 py-2 text-sm text-indigo-800 dark:border-indigo-800 dark:text-indigo-200">Add section quota</button>
          </fieldset>}
          {topic === 'MINORS' && <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3 dark:border-slate-800"><legend className="px-1 text-sm font-semibold">Minors/Honors window</legend>
            <div className="flex flex-wrap gap-3">{WEEKDAY_ORDER.slice(0, 6).map((day) => <label key={day} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={minorDays.includes(day)} onChange={() => setMinorDays((days) => days.includes(day) ? days.filter((value) => value !== day) : [...days, day])} />{day}</label>)}</div>
            <label className="block max-w-sm text-sm">Allowed periods (comma separated)<input value={minorPeriods} onChange={(event) => setMinorPeriods(event.target.value)} placeholder="Enter periods from the cited policy" className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
            <label className="block max-w-sm text-sm">Application scope<select value={minorScopeMode} onChange={(event) => setMinorScopeMode(event.target.value as typeof minorScopeMode)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"><option value="global">Global</option><option value="section_enrollment">Sections with enrollment</option></select></label>
          </fieldset>}
          {topic === 'LIBRARY' && <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3 dark:border-slate-800"><legend className="px-1 text-sm font-semibold">Library periods by section and allowed window</legend>
            {libraryDrafts.map((row, index) => <div key={index} className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]"><label className="text-xs">Section ID<input aria-label={`Library section ID ${index + 1}`} inputMode="numeric" value={row.sectionId} onChange={(event) => setLibraryDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, sectionId: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label><label className="text-xs">Required periods<input aria-label={`Library required periods ${index + 1}`} type="number" min={0} value={row.periods} onChange={(event) => setLibraryDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, periods: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label><button type="button" onClick={() => setLibraryDrafts((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className="self-end rounded border border-slate-300 px-3 py-2 text-sm dark:border-slate-700">Remove</button></div>)}
            <button type="button" onClick={() => setLibraryDrafts((rows) => [...rows, { sectionId: '', periods: '' }])} className="rounded border border-indigo-300 px-3 py-2 text-sm text-indigo-800 dark:border-indigo-800 dark:text-indigo-200">Add section count</button>
            <div className="flex flex-wrap gap-3">{WEEKDAY_ORDER.slice(0, 6).map((day) => <label key={day} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={libraryDays.includes(day)} onChange={() => setLibraryDays((days) => days.includes(day) ? days.filter((value) => value !== day) : [...days, day])} />{day}</label>)}</div>
            <label className="block max-w-sm text-sm">Allowed periods (comma separated)<input value={libraryPeriods} onChange={(event) => setLibraryPeriods(event.target.value)} placeholder="Periods allowed by the cited policy" className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
          </fieldset>}
          {topic === 'CREDITS' && <fieldset className="grid gap-3 rounded-lg border border-slate-200 p-3 sm:grid-cols-2 dark:border-slate-800"><legend className="px-1 text-sm font-semibold">Verified weekly component manifest</legend>
            <p className="text-xs text-slate-600 dark:text-slate-400 sm:col-span-2">This approval records weekly period counts; it does not convert academic credits. Copy the count, digest, and source reference from the immutable approved demand manifest.</p>
            <label className="text-sm">Component count<input aria-label="Component count" type="number" min={1} value={creditsCount} onChange={(event) => setCreditsCount(event.target.value)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label>
            <label className="text-sm">Manifest SHA-256<input aria-label="Component manifest SHA-256" value={creditsDigest} onChange={(event) => setCreditsDigest(event.target.value)} maxLength={64} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 font-mono text-xs dark:border-slate-700 dark:bg-slate-950" /></label>
            <label className="text-sm sm:col-span-2">Immutable source reference<input aria-label="Component manifest source reference" value={creditsSourceRef} onChange={(event) => setCreditsSourceRef(event.target.value)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label>
          </fieldset>}
          {topic === 'GPU_ROOMS' && <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3 dark:border-slate-800"><legend className="px-1 text-sm font-semibold">GPU-required courses and compatible rooms</legend>
            {gpuRoomDrafts.map((row, index) => <div key={index} className="grid items-end gap-2 sm:grid-cols-[1fr_2fr_auto]"><label className="text-sm">Exact course code<input aria-label={`GPU course code ${index + 1}`} value={row.subjectCode} onChange={(event) => setGpuRoomDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, subjectCode: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label><label className="text-sm">Compatible room codes<input aria-label={`GPU room codes ${index + 1}`} value={row.roomCodes} onChange={(event) => setGpuRoomDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, roomCodes: event.target.value } : item))} placeholder="Comma-separated, source-approved codes" className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label><button type="button" onClick={() => setGpuRoomDrafts((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className="rounded border border-slate-300 px-3 py-2 text-sm dark:border-slate-700">Remove</button></div>)}
            <button type="button" onClick={() => setGpuRoomDrafts((rows) => [...rows, { subjectCode: '', roomCodes: '' }])} className="rounded border border-indigo-300 px-3 py-2 text-sm text-indigo-800 dark:border-indigo-800 dark:text-indigo-200">Add course mapping</button>
          </fieldset>}
          {topic === 'TAS' && <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3 dark:border-slate-800"><legend className="px-1 text-sm font-semibold">Exact shared teaching sessions</legend>
            <p className="text-xs text-slate-600 dark:text-slate-400">Each group requires a verified shared lead, matching section demand, and room capacity for combined enrollment. Co-teaching is not supported by this route.</p>
            {tasDrafts.map((row, index) => <div key={index} className="grid gap-2 rounded-lg border border-slate-200 p-3 sm:grid-cols-2 dark:border-slate-800"><label className="text-sm">Group ID<input aria-label={`TAS group ID ${index + 1}`} value={row.groupId} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, groupId: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label><label className="text-sm">Section IDs<input aria-label={`TAS section IDs ${index + 1}`} value={row.sectionIds} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, sectionIds: event.target.value } : item))} placeholder="Two or more database IDs" className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label><label className="text-sm">Exact subject code<input aria-label={`TAS subject code ${index + 1}`} value={row.subjectCode} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, subjectCode: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label><label className="text-sm">Component<select aria-label={`TAS component ${index + 1}`} value={row.componentType} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, componentType: event.target.value as TasDraft['componentType'] } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950"><option>L</option><option>T</option><option>P</option></select></label><label className="text-sm">Weekly periods<input aria-label={`TAS periods ${index + 1}`} type="number" min={1} value={row.periods} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, periods: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label><label className="text-sm">Required room code (optional)<input aria-label={`TAS room code ${index + 1}`} value={row.roomCode} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, roomCode: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label><label className="text-sm sm:col-span-2">Evidence reference<input aria-label={`TAS source reference ${index + 1}`} value={row.sourceRef} onChange={(event) => setTasDrafts((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, sourceRef: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label><button type="button" onClick={() => setTasDrafts((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className="justify-self-start rounded border border-slate-300 px-3 py-2 text-sm dark:border-slate-700">Remove group</button></div>)}
            <button type="button" onClick={() => setTasDrafts((rows) => [...rows, { groupId: '', sectionIds: '', subjectCode: '', componentType: 'L', periods: '', sourceRef: '', roomCode: '' }])} className="rounded border border-indigo-300 px-3 py-2 text-sm text-indigo-800 dark:border-indigo-800 dark:text-indigo-200">Add shared group</button>
          </fieldset>}
          {topic === 'RELIEF' && <fieldset className="space-y-3 rounded-lg border border-slate-200 p-3 dark:border-slate-800"><legend className="px-1 text-sm font-semibold">Verified faculty relief manifest and cadre limits</legend>
            <p className="text-xs text-slate-600 dark:text-slate-400">The manifest count and digest must match the solver-eligible faculty source. Limits are weekly contact periods before relief adjustment.</p>
            <div className="grid gap-3 sm:grid-cols-2"><label className="text-sm">Eligible faculty count<input aria-label="Eligible faculty count" type="number" min={1} value={reliefFacultyCount} onChange={(event) => setReliefFacultyCount(event.target.value)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label><label className="text-sm">Faculty manifest SHA-256<input aria-label="Faculty manifest SHA-256" value={reliefDigest} onChange={(event) => setReliefDigest(event.target.value)} maxLength={64} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 font-mono text-xs dark:border-slate-700 dark:bg-slate-950" /></label><label className="text-sm sm:col-span-2">Immutable source reference<input aria-label="Faculty manifest source reference" value={reliefSourceRef} onChange={(event) => setReliefSourceRef(event.target.value)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label></div>
            {cadreLimits.map((row, index) => <div key={index} className="grid items-end gap-2 sm:grid-cols-[1fr_1fr_auto]"><label className="text-sm">Faculty cadre<input aria-label={`Relief cadre ${index + 1}`} value={row.cadre} onChange={(event) => setCadreLimits((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, cadre: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label><label className="text-sm">Weekly limit<input aria-label={`Relief weekly limit ${index + 1}`} type="number" min={0} value={row.weeklyLimit} onChange={(event) => setCadreLimits((rows) => rows.map((item, rowIndex) => rowIndex === index ? { ...item, weeklyLimit: event.target.value } : item))} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 dark:border-slate-700 dark:bg-slate-950" /></label><button type="button" onClick={() => setCadreLimits((rows) => rows.filter((_, rowIndex) => rowIndex !== index))} className="rounded border border-slate-300 px-3 py-2 text-sm dark:border-slate-700">Remove</button></div>)}
            <button type="button" onClick={() => setCadreLimits((rows) => [...rows, { cadre: '', weeklyLimit: '' }])} className="rounded border border-indigo-300 px-3 py-2 text-sm text-indigo-800 dark:border-indigo-800 dark:text-indigo-200">Add cadre limit</button>
          </fieldset>}
          {topic !== 'BELL_TIMES' && topicMetadata[topic] && <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-3 text-xs text-indigo-950 dark:border-indigo-900 dark:bg-indigo-950/40 dark:text-indigo-100">
              <p><strong>Required fields:</strong> {topicMetadata[topic].required_keys.join(', ')}</p>
              <p className="mt-1"><strong>Solver path:</strong> {topicMetadata[topic].solver_route}</p>
              <p className="mt-1"><strong>Independent check:</strong> {topicMetadata[topic].independent_route}</p>
              <p className="mt-1">Values must come from the cited institutional source. Use <code>{'{"applicable":false,"not_applicable_reason":"…"}'}</code> only when the source explicitly says this topic does not apply.</p>
            </div>}
          {!['BELL_TIMES', 'COUNSELLING', 'SAT_P8', 'LAB_SPAN', 'YEAR3_SL', 'YEAR4_SL', 'WEEKLY_QUOTAS', 'MINORS', 'LIBRARY', 'CREDITS', 'GPU_ROOMS', 'TAS', 'RELIEF'].includes(topic) && <div className="space-y-2"><label htmlFor="policy-parameters" className="block text-sm font-semibold">Policy parameters (JSON)</label>
            <textarea id="policy-parameters" value={parametersJson} onChange={(event) => setParametersJson(event.target.value)} rows={8} spellCheck={false} aria-describedby="policy-parameter-help" className="block w-full rounded border border-slate-300 bg-white p-3 font-mono text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" />
            <p id="policy-parameter-help" className="text-xs text-slate-600 dark:text-slate-400">Use exact topic fields and institutionally sourced values. The server validates the payload; approval does not by itself make a policy effective.</p>
          </div>}
          </>}
          {topic === 'BELL_TIMES' && <fieldset disabled={saving || loadingCalendars || !academicYearId}>
            <legend className="mb-2 text-sm font-semibold">Shifts to include</legend>
            {loadingCalendars ? <p className="text-sm text-slate-400"><Loader2 className="mr-2 inline h-4 w-4 animate-spin" />Loading saved shifts and periods…</p> : (
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {shiftCalendars.map(({ shift, calendar, issue }) => (
                  <label key={shift.code} className="flex cursor-pointer items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-950/70">
                    <input type="checkbox" checked={selectedShifts.includes(shift.code)} onChange={() => setSelectedShifts((current) => current.includes(shift.code) ? current.filter((code) => code !== shift.code) : [...current, shift.code])} />
                    <span><span className="block font-medium">{shift.name || shift.code} <span className="text-xs text-slate-600 dark:text-slate-400">{shift.code}</span></span>
                      <span className={`mt-1 block text-xs ${issue ? 'text-amber-800 dark:text-amber-300' : 'text-emerald-800 dark:text-emerald-300'}`}>{issue || `${calendar?.working_days.join(', ')} · P1–P${calendar?.daily_periods}`}</span>
                      {issue && <Link href="/configure?tab=institution" className="mt-2 inline-block text-xs font-semibold text-indigo-700 underline underline-offset-2 hover:text-indigo-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-indigo-600 dark:text-indigo-300 dark:hover:text-indigo-200 dark:focus-visible:outline-indigo-400">Open time-grid configuration</Link>}
                    </span>
                  </label>
                ))}
              </div>
            )}
          </fieldset>}

          <fieldset disabled={saving || !academicYearId} className="space-y-3">
            <legend className="text-sm font-semibold">Policy scope</legend>
            <label className="flex items-center gap-2 text-sm"><input type="radio" name="scope" checked={scopeMode === 'institution'} onChange={() => setScopeMode('institution')} />All sections in this institution and academic period</label>
            <label className="flex items-center gap-2 text-sm"><input type="radio" name="scope" checked={scopeMode === 'selected'} onChange={() => setScopeMode('selected')} />Specific programs, cohort years, sections, or components</label>
            {scopeMode === 'selected' && <div className="grid gap-3 rounded-lg border border-slate-200 p-3 sm:grid-cols-2 dark:border-slate-800">
              <label className="text-xs text-slate-600 dark:text-slate-400">Program codes (comma separated)<input value={programCodes} onChange={(event) => setProgramCodes(event.target.value)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
              <label className="text-xs text-slate-600 dark:text-slate-400">Cohort year levels<input value={cohortYears} onChange={(event) => setCohortYears(event.target.value)} placeholder="1, 2, 3, 4" className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
              <label className="text-xs text-slate-600 dark:text-slate-400 sm:col-span-2">Section IDs<input value={sectionIds} onChange={(event) => setSectionIds(event.target.value)} placeholder="Database section IDs" className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
              <div className="sm:col-span-2"><span className="text-xs text-slate-600 dark:text-slate-400">Components</span><div className="mt-2 flex flex-wrap gap-3">{(['L', 'T', 'P', 'ACTIVITY'] as const).map((item) => <label key={item} className="flex items-center gap-1 text-sm"><input type="checkbox" checked={components.includes(item)} onChange={() => toggleComponent(item)} />{item}</label>)}</div></div>
              <p className="text-xs text-slate-600 dark:text-slate-400 sm:col-span-2">Leave an individual dimension empty to avoid narrowing by that dimension. At least one specific scope value is required.</p>
            </div>}
          </fieldset>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <label className="text-xs text-slate-600 dark:text-slate-400">Rule version<input required value={ruleVersion} onChange={(event) => setRuleVersion(event.target.value)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
            <label className="text-xs text-slate-600 dark:text-slate-400">Effective from<input required type="date" value={effectiveFrom} onChange={(event) => setEffectiveFrom(event.target.value)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
            <label className="text-xs text-slate-600 dark:text-slate-400">Effective to<input required type="date" value={effectiveTo} onChange={(event) => setEffectiveTo(event.target.value)} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
            <label className="text-xs text-slate-600 dark:text-slate-400 sm:col-span-2 lg:col-span-3">Source authority<input required value={sourceAuthority} onChange={(event) => setSourceAuthority(event.target.value)} placeholder="Institutional authority for this policy" className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
            <label className="text-xs text-slate-600 dark:text-slate-400 sm:col-span-2 lg:col-span-3">Proposal reason<textarea required value={proposalReason} onChange={(event) => setProposalReason(event.target.value)} rows={2} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
          </div>
          {topic === 'BELL_TIMES' && !loadingCalendars && selectedShifts.some((code) => shiftCalendars.some((item) => item.shift.code === code && item.issue)) && <p className="text-sm text-amber-800 dark:text-amber-300" role="status">Complete the selected shift calendar before proposing bell times. Use the time-grid configuration link above, then refresh this page.</p>}
          <button type="submit" disabled={saving || (topic === 'BELL_TIMES' && (loadingCalendars || !selectedCalendarsReady)) || !academicYearId || scopeMode === 'unset'} className="rounded-lg bg-indigo-700 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-indigo-600 dark:hover:bg-indigo-500 dark:focus-visible:outline-indigo-400">
            {saving ? 'Saving…' : 'Save proposal for review'}
          </button>
        </form>
      </section>

      <section className="order-2 space-y-3">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" aria-label="Policy approval summary">
          <button type="button" onClick={() => { setStatusFilter('ALL'); setShowHistory(false); }} className="rounded-xl border border-slate-200 bg-white p-4 text-left shadow-sm hover:border-indigo-300 dark:border-slate-800 dark:bg-slate-900/70"><span className="block text-sm text-slate-600 dark:text-slate-400">Current proposals</span><strong className="mt-1 block text-2xl text-slate-950 dark:text-white">{versions.filter((version) => currentPolicyStatuses.has(version.status)).length}</strong></button>
          <button type="button" onClick={() => { setStatusFilter('NEEDS_ACTION'); setShowHistory(false); }} className="rounded-xl border border-sky-200 bg-sky-50 p-4 text-left hover:border-sky-400 dark:border-sky-900 dark:bg-sky-950/40"><span className="block text-sm text-sky-900 dark:text-sky-200">Needs review or decision</span><strong className="mt-1 block text-2xl text-sky-950 dark:text-white">{needsActionCount}</strong></button>
          <button type="button" onClick={() => { setStatusFilter('APPROVED'); setShowHistory(false); }} className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-left hover:border-emerald-400 dark:border-emerald-900 dark:bg-emerald-950/40"><span className="block text-sm text-emerald-900 dark:text-emerald-200">Approved records</span><strong className="mt-1 block text-2xl text-emerald-950 dark:text-white">{approvedCount}</strong></button>
        </div>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div><h2 className="text-lg font-semibold">{statusFilter === 'NEEDS_ACTION' ? 'Approval inbox' : statusFilter === 'APPROVED' ? 'Approved policies' : 'Policy proposals'}</h2><p className="text-sm text-slate-600 dark:text-slate-400">Showing {visibleVersions.length} {showHistory ? 'records, including history' : 'current records'}{historicalCount ? ` · ${historicalCount} older or closed revisions` : ''}. Audit events load only when opened.</p></div>
          <div className="flex flex-wrap items-center gap-3">
            <label className="text-sm text-slate-700 dark:text-slate-300">Search <input type="search" value={searchText} onChange={(event) => { setSearchText(event.target.value); setPage(1); }} placeholder="Topic, authority, reason…" className="ml-2 rounded border border-slate-300 bg-white px-2 py-1.5 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
            <label className="text-sm text-slate-700 dark:text-slate-300">Topic <select value={topicFilter} onChange={(event) => { setTopicFilter(event.target.value); setPage(1); }} className="ml-2 rounded border border-slate-300 bg-white px-2 py-1.5 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"><option value="ALL">All topics</option>{POLICY_TOPICS.map((item) => <option key={item}>{item}</option>)}</select></label>
            <label className="text-sm text-slate-700 dark:text-slate-300">Status <select value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value as typeof statusFilter); setPage(1); }} className="ml-2 rounded border border-slate-300 bg-white px-2 py-1.5 text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100"><option value="ALL">All current</option><option value="NEEDS_ACTION">Needs action</option><option value="APPROVED">Approved</option></select></label>
            <label className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300"><input type="checkbox" checked={showHistory} disabled={historyLoading} onChange={(event) => void toggleHistory(event.target.checked)} />{historyLoading ? 'Loading older revisions…' : `Show older and closed revisions${historyLoaded ? ` (${historicalCount})` : ''}`}</label>
          </div>
        </div>
        {versions.length === 0 ? <div className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600 dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-400">No policy proposals are recorded for this academic period.</div> : visibleVersions.length === 0 ? <div className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600 dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-400">{statusFilter === 'NEEDS_ACTION' ? 'Nothing is waiting for review or a decision.' : 'No current records match these filters. Enable historical revisions to inspect closed proposals.'}</div> : visibleVersions.map((version) => {
          const isProposer = String(identity?.username || '').trim().toLowerCase() === String(version.proposer_email || '').trim().toLowerCase();
          const fields = decisionFields[version.id] || { reason: '', source_evidence: '' };
          const canReview = canEdit && !isProposer && version.status === 'PROPOSED';
          const canApprove = APPROVER_ROLES.has(String(identity?.role || '').toUpperCase()) && !isProposer && version.status === 'REVIEWED';
          const canReject = APPROVER_ROLES.has(String(identity?.role || '').toUpperCase()) && ['PROPOSED', 'REVIEWED'].includes(version.status);
          const canRevoke = APPROVER_ROLES.has(String(identity?.role || '').toUpperCase()) && version.status === 'APPROVED';
          const hasDecision = canReview || canApprove || canReject || canRevoke;
          const calendarCount = Object.keys(version.parameters?.shift_calendars || {}).length;
          return <article key={version.id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900/70">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div><div className="flex flex-wrap items-center gap-2"><h3 className="font-semibold text-slate-950 dark:text-white">{version.topic} · revision {version.revision}</h3><span className="rounded-full border border-slate-300 px-2 py-0.5 text-xs text-slate-700 dark:border-slate-700 dark:text-slate-200">{version.status}</span></div>
                <p className="mt-1 text-xs text-slate-700 dark:text-slate-300">{version.rule_version} · {version.effective_from} through {version.effective_to} · proposer {version.proposer_email}</p>
                <p className="mt-1 text-xs text-slate-700 dark:text-slate-300">{version.topic === 'BELL_TIMES' ? (calendarCount ? `${calendarCount} shift calendars: ${Object.keys(version.parameters.shift_calendars || {}).join(', ')}` : 'Legacy single-calendar proposal') : 'Topic parameters recorded'} · scope: {version.scope.section_ids.length ? `${version.scope.section_ids.length} section(s)` : version.scope.cohort_years.length ? `year ${version.scope.cohort_years.join(', ')}` : version.scope.program_codes.length ? version.scope.program_codes.join(', ') : 'institution-wide'}</p>
                <p className="mt-1 text-xs text-slate-700 dark:text-slate-300">{version.proposal_reason}</p>
                <p className="mt-1 text-xs text-slate-600 dark:text-slate-400">Source: {version.source_authority} · digest {version.content_hash.slice(0, 16)}… · {version.approval_provenance_status || 'provenance pending'}</p>
                {version.approval_provenance_status === 'AUTOMATED_SEED_PLACEHOLDERS_REQUIRE_OWNER_VERIFICATION' && <p role="status" className="mt-2 rounded-md border border-amber-300 bg-amber-50 p-2 text-xs font-medium text-amber-950 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-100">Seed evidence is a placeholder. This record cannot become solver authority; create a successor with verifiable owner evidence. The recorded history is retained.</p>}
                {version.approval_provenance_status === 'RECORDED_EVENT_CHAIN_EXTERNAL_EVIDENCE_NOT_VERIFIED' && <p role="status" className="mt-2 rounded-md border border-amber-300 bg-amber-50 p-2 text-xs text-amber-950 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-100">The workflow history is intact, but cited external source evidence has not been independently verified.</p>}
              </div>
              <span className="text-xs text-slate-600 dark:text-slate-400">{version.solver_effective ? 'Marked solver-effective' : 'Policy API reports solver_effective=false'}</span>
            </div>
            <details className="mt-3"><summary className="cursor-pointer text-xs font-medium text-indigo-700 underline underline-offset-2 dark:text-indigo-300">Inspect policy parameters</summary><pre className="mt-2 overflow-auto rounded bg-slate-100 p-3 text-xs text-slate-800 dark:bg-slate-950/70 dark:text-slate-300">{JSON.stringify(version.parameters, null, 2)}</pre></details>
            <button type="button" onClick={() => void toggleAuditTrail(version)} disabled={loadingHistory.has(version.id)} className="mt-3 text-xs font-medium text-indigo-700 underline underline-offset-2 disabled:opacity-60 dark:text-indigo-300">{loadingHistory.has(version.id) ? 'Loading audit trail…' : expandedHistory.has(version.id) ? 'Hide audit trail' : `View audit trail${version.history.length ? ` (${version.history.length} events)` : ''}`}</button>
            {expandedHistory.has(version.id) && <ol className="mt-2 space-y-2" aria-label={`Audit trail for ${version.topic} revision ${version.revision}`}>{version.history.map((entry) => <li key={entry.sequence} className="rounded bg-slate-100 p-2 text-xs text-slate-800 dark:bg-slate-950/70 dark:text-slate-200"><strong>{entry.action}</strong> · {entry.actor_email} ({entry.actor_role})<p>{entry.reason}</p><p className="text-slate-700 dark:text-slate-300">Evidence: {entry.source_evidence}</p></li>)}</ol>}
            {hasDecision && <div className="mt-4 space-y-3 border-t border-slate-200 pt-3 dark:border-slate-800">
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="text-xs text-slate-600 dark:text-slate-400">Decision reason<textarea value={fields.reason} onChange={(event) => setDecisionFields((current) => ({ ...current, [version.id]: { ...fields, reason: event.target.value } }))} rows={2} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
                <label className="text-xs text-slate-600 dark:text-slate-400">Source evidence<textarea value={fields.source_evidence} onChange={(event) => setDecisionFields((current) => ({ ...current, [version.id]: { ...fields, source_evidence: event.target.value } }))} rows={2} className="mt-1 block w-full rounded border border-slate-300 bg-white p-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-100" /></label>
              </div>
              <div className="flex flex-wrap gap-2">
                {canReview && <button type="button" disabled={saving} onClick={() => void makeDecision(version, 'REVIEWED')} className="rounded-lg border border-sky-700 px-3 py-2 text-sm text-sky-800 hover:bg-sky-50 disabled:opacity-50 dark:border-sky-500/50 dark:text-sky-200 dark:hover:bg-sky-500/10">Record review</button>}
                {canApprove && <button type="button" disabled={saving} onClick={() => void makeDecision(version, 'APPROVED')} className="rounded-lg bg-emerald-600 px-3 py-2 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50">Approve</button>}
                {canReject && <button type="button" disabled={saving} onClick={() => void makeDecision(version, 'REJECTED')} className="rounded-lg border border-rose-700 px-3 py-2 text-sm text-rose-800 hover:bg-rose-50 disabled:opacity-50 dark:border-rose-500/50 dark:text-rose-200 dark:hover:bg-rose-500/10">Reject</button>}
                {canRevoke && <button type="button" disabled={saving} onClick={() => void makeDecision(version, 'REVOKED')} className="rounded-lg border border-amber-700 px-3 py-2 text-sm text-amber-900 hover:bg-amber-50 disabled:opacity-50 dark:border-amber-500/50 dark:text-amber-200 dark:hover:bg-amber-500/10">Revoke</button>}
              </div>
            </div>}
          </article>;
        })}
        {matchingVersions.length > pageSize && <nav className="flex items-center justify-between border-t border-slate-200 pt-3 text-sm dark:border-slate-800" aria-label="Policy list pagination">
          <span className="text-slate-600 dark:text-slate-400">Page {page} of {pageCount} · {matchingVersions.length} records</span>
          <div className="flex gap-2"><button type="button" disabled={page <= 1} onClick={() => setPage((current) => Math.max(1, current - 1))} className="rounded border border-slate-300 px-3 py-1.5 disabled:opacity-50 dark:border-slate-700">Previous</button><button type="button" disabled={page >= pageCount} onClick={() => setPage((current) => Math.min(pageCount, current + 1))} className="rounded border border-slate-300 px-3 py-1.5 disabled:opacity-50 dark:border-slate-700">Next</button></div>
        </nav>}
      </section>
    </main>
  );
}
