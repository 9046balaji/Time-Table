'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { ChevronDown, ChevronLeft, ChevronRight, Download, LayoutGrid, List, Search, X } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { BranchMaster, MasterReadiness, Section } from '@/lib/types';
import { useFocusTrap } from '@/hooks/useFocusTrap';
import { downloadCsv } from '@/lib/csv-export';
import { getSavedEnum, getSavedPositiveInt, getSavedState, saveState } from '@/lib/persistence';

const PAGE_SIZE = 10;
const issueGroups = ['Curriculum & assignments', 'Curriculum catalog', 'Faculty workload', 'Sections & venues', 'Combined cohorts', 'Protected time'] as const;
type IssueGroup = (typeof issueGroups)[number];
type ReadinessSort = 'ATTENTION_DESC' | 'COUNT_DESC' | 'TITLE_ASC' | 'TITLE_DESC';

function groupForIssue(code: string): IssueGroup {
  if (['DUPLICATE_COURSE_CODE', 'INVALID_SUBJECT_CONSECUTIVE_DEFAULT', 'CATALOG_ASSIGNMENT_DEMAND_MISMATCH'].includes(code)) return 'Curriculum catalog';
  if (code === 'POTENTIAL_FACULTY_CAP_EXCEEDED') return 'Faculty workload';
  if (code.startsWith('COHORT_') || code.startsWith('AMBIGUOUS_COHORT_')) return 'Combined cohorts';
  if (code === 'MISSING_PROTECTION') return 'Protected time';
  if (['ANCHOR_VENUE', 'DUPLICATE_SECTION_NAME', 'DUPLICATE_ROOM_CODE'].includes(code)) return 'Sections & venues';
  return 'Curriculum & assignments';
}

function issueHref(issue: MasterReadiness['issues'][number]): string | null {
  if (issue.code === 'ORPHAN_SECTION_ASSIGNMENT' || issue.code === 'ORPHAN_COURSE_ASSIGNMENT') return null;
  const targetTab = issue.target?.tab || issue.tab;
  const routeTab = targetTab === 'courses' ? 'subjects' : targetTab;
  const params = new URLSearchParams({ tab: routeTab });
  if (targetTab === 'institution' && issue.target?.entity_type === 'combined_cohort' && issue.target.entity_id != null) {
    params.set('entity_type', 'combined_cohort');
    params.set('entity_id', String(issue.target.entity_id));
  }
  const targetSectionId = issue.target?.section_id;
  const targetCourseId = issue.target?.course_id;
  if ((issue.target?.tab || issue.tab) === 'assignments') {
    // New backend payloads keep the assignment row ID separate from its section.
    // Keep the legacy entity_id fallback for older responses and saved links.
    const sectionId = targetSectionId ?? (!issue.target ? issue.entity_id : null);
    if (sectionId != null) params.set('section_id', String(sectionId));
    if (targetCourseId != null) params.set('course_id', String(targetCourseId));
  } else if (issue.target?.entity_id != null && ['sections', 'subjects', 'courses', 'faculty', 'rooms'].includes(targetTab)) {
    params.set('entity_id', String(issue.target.entity_id));
  }
  return `/configure?${params.toString()}`;
}

function assignmentSectionId(issue: MasterReadiness['issues'][number]): number | null {
  if ((issue.target?.tab || issue.tab) !== 'assignments') return null;
  const value = issue.target?.section_id ?? (!issue.target ? issue.entity_id : null);
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function recordTitle(
  issue: MasterReadiness['issues'][number],
  sectionId: number | null,
  sectionById: Map<number, Section>,
  recordIssues?: MasterReadiness['issues'][number][],
): string {
  if (sectionId !== null) {
    const knownSection = sectionById.get(sectionId);
    if (knownSection?.name) return knownSection.name;
    const candidates = recordIssues?.length ? recordIssues : [issue];
    for (const candidate of candidates) {
      const fromMessage = candidate.message.match(/^(.+?)(?=\s+requires\b|\s+exceeds\b|,\s*course\s+#?|\s+has\b)/i)?.[1]
        ?.replace(/^section\s+/i, '').trim();
      if (fromMessage) return fromMessage;
    }
    return `Section ${sectionId}`;
  }
  const target = issue.target;
  if (issue.code === 'POTENTIAL_FACULTY_CAP_EXCEEDED') {
    const facultyName = issue.message.match(/^(.+?)\s+has\s+\d+\s+mapped\b/i)?.[1]?.trim();
    if (facultyName) return facultyName;
  }
  if (issue.code === 'WEEKLY_QUOTA_SOURCE_UNVERIFIED') return 'Weekly quota policy';
  if (target?.entity_type === 'combined_cohort' && target.entity_id != null) return `Combined cohort ${target.entity_id}`;
  const descriptiveTitles: Record<string, string> = {
    AMBIGUOUS_COHORT_SECTION_REFERENCE: 'Cohort section reference',
    AMBIGUOUS_COHORT_COURSE_REFERENCE: 'Cohort course reference',
    AMBIGUOUS_COHORT_ROOM_REFERENCE: 'Cohort venue reference',
    DUPLICATE_SECTION_NAME: 'Duplicate section name',
    DUPLICATE_ROOM_CODE: 'Duplicate venue code',
  };
  if (descriptiveTitles[issue.code]) return `${descriptiveTitles[issue.code]}${issue.entity_id != null ? ` · #${issue.entity_id}` : ''}`;
  if (target?.entity_id != null) {
    const names: Record<string, string> = { subjects: 'Course', courses: 'Course', sections: 'Section', faculty: 'Instructor', rooms: 'Venue' };
    return `${names[target.tab ?? ''] || 'Record'} ${target.entity_id}`;
  }
  return issue.entity_id != null ? `Record ${issue.entity_id}` : 'Readiness finding';
}

function decisionLabel(value: string): string {
  const normalized = value.trim().toUpperCase();
  if (normalized === 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED') return 'Source approval needed';
  if (normalized === 'ACTION_REQUIRED') return 'Action needed';
  return value.replaceAll('_', ' ').toLowerCase();
}

function issuePreview(issue: MasterReadiness['issues'][number]): string {
  if (issue.code === 'OVER_QUOTA') {
    const quota = issue.message.match(/requires\s+(\d+)\s+slots?\s+against\s+a\s+(\d+)-slot\s+weekly limit/i);
    const approvalNeeded = issue.decision_status === 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED';
    if (quota && approvalNeeded) return `Demand ${quota[1]} · configured target ${quota[2]} (source approval needed)`;
    if (quota) return `Weekly demand ${quota[1]} / ${quota[2]} slots (+${Number(quota[1]) - Number(quota[2])})`;
    return approvalNeeded ? 'Demand needs source approval' : 'Weekly demand exceeds limit';
  }
  if (issue.code.includes('FACULTY')) {
    const courseId = issue.target?.course_id ?? issue.message.match(/course\s+#(\d+)/i)?.[1];
    return courseId != null ? `Course #${courseId} · instructor missing` : 'Instructor missing';
  }
  const labels: Record<string, string> = {
    ANCHOR_VENUE: 'Venue capacity needs review',
    COHORT_VENUE: 'Cohort venue capacity needs review',
    MISSING_PROTECTION: 'Protected time needs review',
    DUPLICATE_COURSE_CODE: 'Duplicate course code',
    DUPLICATE_SECTION_NAME: 'Duplicate section name',
    DUPLICATE_ROOM_CODE: 'Duplicate venue code',
  };
  return labels[issue.code] || issue.code.replaceAll('_', ' ').toLowerCase();
}

function hasIssueEvidence(issue: MasterReadiness['issues'][number]): boolean {
  return Boolean(
    hasReadableEvidence(issue.current_values)
    || hasReadableEvidence(issue.expected_values)
    || hasReadableEvidence(issue.reference_ids)
    || hasReadableEvidence(issue.source_evidence)
    || issue.proposed_action?.trim()
    || issue.decision_status,
  );
}

function hasReadableEvidence(value: unknown): boolean {
  if (value === null || value === undefined || value === '') return false;
  if (Array.isArray(value)) return value.some(hasReadableEvidence);
  if (typeof value === 'object') return Object.values(value as Record<string, unknown>).some(hasReadableEvidence);
  return true;
}

function attentionText(count: number): string {
  return `${count} ${count === 1 ? 'needs' : 'need'} attention`;
}

function humanizeFieldName(key: string): string {
  const mapped: Record<string, string> = {
    faculty_id: 'Instructor',
    lecture_faculty_id: 'Lecture instructor',
    tutorial_faculty_id: 'Tutorial instructor',
    lab_lead_faculty_id: 'Lab lead',
    assigned_slots: 'Weekly demand',
    weekly_limit: 'Configured limit',
    component: 'Component',
    demand: 'Weekly slots',
  };
  if (mapped[key]) return mapped[key];
  return key.replaceAll('_', ' ').replace(/^\w/, (ch) => ch.toUpperCase());
}

function humanizeSource(source: string): string {
  const mapped: Record<string, string> = {
    persisted_master_data: 'Master data',
    configured_readiness_rule: 'Readiness rule',
  };
  return mapped[source] || source.replaceAll('_', ' ').replace(/^\w/, (ch) => ch.toUpperCase());
}

function formatScalarValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return 'Unassigned';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) return value.length
    ? value.map((item) => item && typeof item === 'object' ? 'Additional details' : String(item)).join(', ')
    : 'None';
  if (typeof value === 'object') {
    return 'Additional details available';
  }
  return String(value);
}

function EvidenceRecordView({ value }: { value: unknown }) {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length > 0) {
      return (
        <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs sm:grid-cols-3">
          {entries.map(([key, item]) => (
            <div key={key} className="min-w-0">
              <dt className="text-[11px] font-medium text-[#64748b] dark:text-[#8a8f98]">{humanizeFieldName(key)}</dt>
              <dd className="mt-0.5 break-words font-semibold text-[#0d253d] dark:text-[#f7f8f8]">{formatScalarValue(item)}</dd>
            </div>
          ))}
        </dl>
      );
    }
  }
  return <p className="mt-1 text-xs font-mono break-words text-[#0d253d] dark:text-[#f7f8f8]">{formatScalarValue(value)}</p>;
}

function relatedRecordSummary(value: unknown): string | null {
  if (Array.isArray(value)) return value.length ? `${value.length} related ${value.length === 1 ? 'record' : 'records'}` : null;
  if (value && typeof value === 'object') {
    const count = Object.values(value as Record<string, unknown>).reduce<number>(
      (total, item) => total + (Array.isArray(item) ? item.length : 1),
      0,
    );
    return count ? `${count} related ${count === 1 ? 'record' : 'records'}` : null;
  }
  return null;
}

export function MasterDataReadiness({ sectionList = [] }: { sectionList?: Section[] } = {}) {
  const [data, setData] = useState<MasterReadiness | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [query, setQuery] = useState('');
  const [group, setGroup] = useState<IssueGroup | 'all'>('all');
  const [yearFilter, setYearFilter] = useState<'all' | '1' | '2' | '3' | '4'>('all');
  const [branchFilter, setBranchFilter] = useState<string>('all');
  const [branches, setBranches] = useState<BranchMaster[]>([]);
  const [sectionFilter, setSectionFilter] = useState<string>('all');
  const [issueTypeFilter, setIssueTypeFilter] = useState<string>('all');
  const [severity, setSeverity] = useState<'all' | 'error' | 'warning'>('error');
  const [sortBy, setSortBy] = useState<ReadinessSort>('TITLE_ASC');
  const [viewMode, setViewMode] = useState<'list' | 'grid'>('list');
  const [selectedRecordKey, setSelectedRecordKey] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);
  const didLoadOnEntry = useRef(false);
  const [prefsHydrated, setPrefsHydrated] = useState(false);
  const prevReadinessFilterKey = useRef<string | null>(null);
  const dialogRef = useFocusTrap<HTMLDivElement>(Boolean(selectedRecordKey), () => setSelectedRecordKey(null));
  const sectionById = useMemo(() => new Map(sectionList.map((s) => [s.id, s])), [sectionList]);

  useEffect(() => {
    setQuery(getSavedState('vfstr_configure_readiness_query', undefined, ''));
    setGroup(getSavedEnum<IssueGroup | 'all'>('vfstr_configure_readiness_group', ['all', ...issueGroups] as const, 'all'));
    setYearFilter(getSavedEnum('vfstr_configure_readiness_year', ['all', '1', '2', '3', '4'] as const, 'all'));
    setBranchFilter(getSavedState('vfstr_configure_readiness_branch', undefined, 'all'));
    setSectionFilter(getSavedState('vfstr_configure_readiness_section', undefined, 'all'));
    setIssueTypeFilter(getSavedState('vfstr_configure_readiness_issue_type', undefined, 'all'));
    setSeverity(getSavedEnum('vfstr_configure_readiness_severity', ['all', 'error', 'warning'] as const, 'error'));
    setSortBy(getSavedEnum<ReadinessSort>('vfstr_configure_readiness_sort', ['ATTENTION_DESC', 'COUNT_DESC', 'TITLE_ASC', 'TITLE_DESC'] as const, 'TITLE_ASC'));
    setViewMode(getSavedEnum('vfstr_configure_readiness_view', ['list', 'grid'] as const, 'list'));
    const savedPage = getSavedPositiveInt('vfstr_configure_readiness_page');
    if (savedPage) setPage(savedPage);
    setPrefsHydrated(true);
  }, []);

  useEffect(() => {
    if (!prefsHydrated) return;
    saveState('vfstr_configure_readiness_query', query);
    saveState('vfstr_configure_readiness_group', group);
    saveState('vfstr_configure_readiness_year', yearFilter);
    saveState('vfstr_configure_readiness_branch', branchFilter);
    saveState('vfstr_configure_readiness_section', sectionFilter);
    saveState('vfstr_configure_readiness_issue_type', issueTypeFilter);
    saveState('vfstr_configure_readiness_severity', severity);
    saveState('vfstr_configure_readiness_sort', sortBy);
    saveState('vfstr_configure_readiness_view', viewMode);
    saveState('vfstr_configure_readiness_page', page);
  }, [prefsHydrated, query, group, yearFilter, branchFilter, sectionFilter, issueTypeFilter, severity, sortBy, viewMode, page]);

  useEffect(() => {
    if (sectionList.length === 0 || typeof timetableApi.getBranches !== 'function') return;
    let active = true;
    void (async () => {
      try {
        const res = await timetableApi.getBranches();
        if (active && Array.isArray(res?.data)) setBranches(res.data);
      } catch {
        // Keep readiness usable even if branch metadata fails to load.
      }
    })();
    return () => { active = false; };
  }, [sectionList.length]);
  const load = useCallback(async (resetPage = false) => {
    setBusy(true);
    setError(false);
    try {
      setData((await timetableApi.getMasterReadiness()).data);
      setCheckedAt(new Date().toISOString());
      if (resetPage) setPage(1);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }, []);

  const groupedIssues = useMemo(() => (data?.issues || []).map((issue, index) => ({
    ...issue,
    index,
    group: groupForIssue(issue.code),
  })), [data]);
  const sectionFilterOptions = useMemo(() => (
    [...sectionList]
      .filter((s) => (yearFilter === 'all' || String(s.year_level) === yearFilter) && (branchFilter === 'all' || String(s.branch_id) === branchFilter))
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))
  ), [sectionList, yearFilter, branchFilter]);
  const availableIssueTypes = useMemo(() => (
    Array.from(new Set(groupedIssues.map((i) => i.code))).sort((a, b) => a.localeCompare(b))
  ), [groupedIssues]);
  const matchesNonGroupFilters = useCallback((issue: (typeof groupedIssues)[number]) => {
    const matchesSeverity = severity === 'all' || issue.severity === severity;
    const matchesIssueType = issueTypeFilter === 'all' || issue.code === issueTypeFilter;
    const sectionId = assignmentSectionId(issue);
    const secName = sectionId !== null ? sectionById.get(sectionId)?.name || '' : '';
    const matchesYear = yearFilter === 'all' || (sectionId !== null && String(sectionById.get(sectionId)?.year_level ?? '') === yearFilter);
    const matchesBranch = branchFilter === 'all' || (sectionId !== null && String(sectionById.get(sectionId)?.branch_id ?? '') === branchFilter);
    const matchesSection = sectionFilter === 'all' || (sectionId !== null && String(sectionId) === sectionFilter);
    const searchText = [
      secName, issue.code, issue.message, issue.entity_type, issue.entity_id,
      issue.target?.entity_id, issue.target?.section_id, issue.target?.course_id, issue.target?.field,
      issue.source_evidence?.rule_code, issue.source_evidence?.compared_fields?.join(' '),
    ].filter((value) => value !== null && value !== undefined).join(' ').toLowerCase();
    const matchesQuery = searchText.includes(query.trim().toLowerCase());
    return matchesSeverity && matchesIssueType && matchesYear && matchesBranch && matchesSection && matchesQuery;
  }, [severity, issueTypeFilter, yearFilter, branchFilter, sectionFilter, query, sectionById]);
  const filteredWithoutGroup = useMemo(() => groupedIssues.filter(matchesNonGroupFilters), [groupedIssues, matchesNonGroupFilters]);
  const filteredIssues = useMemo(() => (
    group === 'all' ? filteredWithoutGroup : filteredWithoutGroup.filter((issue) => issue.group === group)
  ), [filteredWithoutGroup, group]);
  const reviewRecords = useMemo(() => {
    const records = new Map<string, { key: string; sectionId: number | null; title: string; attentionCount: number; issues: typeof filteredIssues }>();
    for (const issue of filteredIssues) {
      const sectionId = assignmentSectionId(issue);
      const key = sectionId === null ? `issue:${issue.index}` : `assignment-section:${sectionId}`;
      const record = records.get(key) ?? { key, sectionId, title: '', attentionCount: 0, issues: [] };
      record.issues.push(issue);
      if (issue.severity === 'error') record.attentionCount += 1;
      records.set(key, record);
    }
    const list = Array.from(records.values()).map((record) => ({
      ...record,
      title: recordTitle(record.issues[0], record.sectionId, sectionById, record.issues),
    }));
    if (sortBy === 'COUNT_DESC') {
      return list.sort((a, b) => b.issues.length - a.issues.length || a.title.localeCompare(b.title, undefined, { numeric: true }));
    }
    if (sortBy === 'ATTENTION_DESC') {
      return list.sort((a, b) => b.attentionCount - a.attentionCount || b.issues.length - a.issues.length || a.title.localeCompare(b.title, undefined, { numeric: true }));
    }
    if (sortBy === 'TITLE_DESC') {
      return list.sort((a, b) => b.title.localeCompare(a.title, undefined, { numeric: true }));
    }
    return list.sort((a, b) => a.title.localeCompare(b.title, undefined, { numeric: true }));
  }, [filteredIssues, sortBy, sectionById]);
  const selectedRecordIndex = selectedRecordKey ? reviewRecords.findIndex((r) => r.key === selectedRecordKey) : -1;
  const selectedRecord = selectedRecordIndex >= 0 ? reviewRecords[selectedRecordIndex] : null;
  const totalPages = Math.max(1, Math.ceil(reviewRecords.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const visibleRecords = reviewRecords.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);
  useEffect(() => {
    if (data && page > totalPages) setPage(totalPages);
  }, [data, page, totalPages]);

  useEffect(() => {
    if (!prefsHydrated) return;
    const key = `${group}|${yearFilter}|${branchFilter}|${sectionFilter}|${issueTypeFilter}|${severity}|${query}|${sortBy}`;
    if (prevReadinessFilterKey.current !== null && prevReadinessFilterKey.current !== key) {
      setPage(1);
    }
    prevReadinessFilterKey.current = key;
  }, [prefsHydrated, group, yearFilter, branchFilter, sectionFilter, issueTypeFilter, severity, query, sortBy]);

  const exportCsv = () => {
    downloadCsv(
      'master-data-readiness.csv',
      ['Record', 'Severity', 'Category', 'Code', 'Message', 'Decision Status', 'Suggested Next Step'],
      filteredIssues.map((issue) => [
        recordTitle(issue, assignmentSectionId(issue), sectionById),
        issue.severity,
        issue.group,
        issue.code,
        issue.message,
        issue.decision_status ? decisionLabel(issue.decision_status) : '',
        issue.proposed_action || '',
      ]),
    );
  };
  useEffect(() => {
    if (didLoadOnEntry.current) return;
    didLoadOnEntry.current = true;
    void load();
  }, [load]);

  const groupCounts = issueGroups.map((name) => ({
    name,
    count: filteredWithoutGroup.filter((issue) => issue.group === name).length,
  }));
  const hasSectionScopeFilter = yearFilter !== 'all' || branchFilter !== 'all' || sectionFilter !== 'all';
  const filtersActive = query.trim().length > 0 || group !== 'all' || hasSectionScopeFilter || issueTypeFilter !== 'all' || severity !== 'all';
  const clearFilters = () => { setQuery(''); setGroup('all'); setYearFilter('all'); setBranchFilter('all'); setSectionFilter('all'); setIssueTypeFilter('all'); setSeverity('all'); };
  const clearSectionScopeFilters = () => { setYearFilter('all'); setBranchFilter('all'); setSectionFilter('all'); };

  return <section aria-label="Master data readiness" className="it-workspace space-y-3.5">
    <h2 className="sr-only">Shared data readiness</h2>
    <div className="bg-white dark:bg-[#0f1011] p-3.5 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2" aria-label="Filter readiness issues">
        <div className="relative w-full sm:flex-1 sm:min-w-[180px] sm:max-w-xs">
          <Search className="w-3.5 h-3.5 pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#475569] dark:text-[#8a8f98]" aria-hidden="true" />
          <input type="search" aria-label="Search readiness issues" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search section, code or ID…" className="!w-full !h-9 !min-h-0 !pl-8 !pr-3 !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] rounded-lg text-xs font-medium text-[#0d253d] dark:text-[#f7f8f8] placeholder:text-[#475569] dark:placeholder:text-[#8a8f98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]" />
        </div>
        <div className="flex flex-wrap items-center gap-1.5 sm:ml-auto">
          {sectionList.length > 0 && (
            <>
              <select aria-label="Filter by year level" value={yearFilter} onChange={(event) => {
                const nextYear = event.target.value as typeof yearFilter;
                setYearFilter(nextYear);
                if (sectionFilter !== 'all' && nextYear !== 'all') {
                  const sec = sectionById.get(Number(sectionFilter));
                  if (sec && String(sec.year_level) !== nextYear) setSectionFilter('all');
                }
              }} className="!w-auto !h-9 !min-h-0 !px-2.5 !pr-7 rounded-lg !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer">
                <option value="all">All years</option>
                <option value="1">Year 1</option>
                <option value="2">Year 2</option>
                <option value="3">Year 3</option>
                <option value="4">Year 4</option>
              </select>
              {branches.length > 0 && (
                <select aria-label="Filter by branch" value={branchFilter} onChange={(event) => {
                  const nextBranch = event.target.value;
                  setBranchFilter(nextBranch);
                  if (sectionFilter !== 'all' && nextBranch !== 'all') {
                    const sec = sectionById.get(Number(sectionFilter));
                    if (sec && String(sec.branch_id) !== nextBranch) setSectionFilter('all');
                  }
                }} className="!w-auto !max-w-[136px] !h-9 !min-h-0 !px-2.5 !pr-7 rounded-lg !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer">
                  <option value="all">All branches</option>
                  {branches.map((branch) => <option key={branch.id} value={String(branch.id)}>{branch.code} · {branch.name}</option>)}
                </select>
              )}
              <select aria-label="Filter by section" value={sectionFilter} onChange={(event) => setSectionFilter(event.target.value)} className="!w-auto !max-w-[140px] !h-9 !min-h-0 !px-2.5 !pr-7 rounded-lg !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer">
                <option value="all">All sections</option>
                {sectionFilterOptions.map((sec) => <option key={sec.id} value={String(sec.id)}>{sec.name}</option>)}
              </select>
            </>
          )}
          <select aria-label="Sort readiness findings" value={sortBy} onChange={(event) => setSortBy(event.target.value as ReadinessSort)} className="!w-auto !h-9 !min-h-0 !px-2.5 !pr-7 rounded-lg !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer">
            <option value="TITLE_ASC">Sort: Record A–Z</option>
            <option value="TITLE_DESC">Sort: Record Z–A</option>
            <option value="ATTENTION_DESC">Sort: Critical first</option>
            <option value="COUNT_DESC">Sort: Most findings</option>
          </select>
          <button type="button" onClick={exportCsv} disabled={!data || filteredIssues.length === 0} className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] px-2.5 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] hover:border-[#cbd5e1] dark:hover:border-[#34373e] disabled:opacity-50 whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
            <Download className="w-3.5 h-3.5" aria-hidden="true" /> Export CSV
          </button>
          <div className="flex h-9 items-center bg-[#f6f9fc] dark:bg-[#141516] p-0.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] shrink-0">
            <button type="button" title="Card View" aria-label="Show readiness findings as cards" aria-pressed={viewMode === 'grid'} onClick={() => setViewMode('grid')} className={`p-1.5 rounded-md cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${viewMode === 'grid' ? 'bg-white dark:bg-[#0f1011] text-[#533afd] dark:text-indigo-300 shadow-sm' : 'text-[#475569] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]'}`}>
              <LayoutGrid className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
            <button type="button" title="List View" aria-label="Show readiness findings as a list" aria-pressed={viewMode === 'list'} onClick={() => setViewMode('list')} className={`p-1.5 rounded-md cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${viewMode === 'list' ? 'bg-white dark:bg-[#0f1011] text-[#533afd] dark:text-indigo-300 shadow-sm' : 'text-[#475569] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]'}`}>
              <List className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>
          <button type="button" disabled={busy} onClick={() => void load(true)} className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#533afd] hover:bg-[#442be0] disabled:opacity-50 px-3.5 text-xs font-semibold text-white transition-colors motion-reduce:transition-none whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2">
            {busy ? 'Checking…' : 'Refresh checks'}
          </button>
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#e3e8ee] dark:border-[#23252a] pt-2.5">
        <div className="flex flex-wrap items-center gap-1.5" aria-label="Readiness issue counts by category">
          {groupCounts.map(({ name, count }) => {
            const active = group === name;
            return (
              <button
                key={name}
                type="button"
                aria-pressed={active}
                onClick={() => setGroup(active ? 'all' : name)}
                className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                  active
                    ? 'bg-[#533afd] text-white shadow-sm'
                    : 'bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]'
                }`}
              >
                {name} <span className={`ml-1 tabular-nums ${active ? 'text-indigo-100' : count > 0 ? 'text-[#0d253d] dark:text-[#f7f8f8]' : 'text-[#64748b] dark:text-[#8a8f98]'}`}>{count}</span>
              </button>
            );
          })}
        </div>
        <div className="flex flex-wrap items-center gap-1.5 ml-auto">
          <select aria-label="Filter by severity" value={severity} onChange={(event) => setSeverity(event.target.value as typeof severity)} className="!w-auto !h-9 !min-h-0 !py-0 !px-2.5 !pr-7 rounded-lg !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer">
            <option value="all">All severities</option><option value="error">Needs attention</option><option value="warning">Warnings</option>
          </select>
          {availableIssueTypes.length > 1 && (
            <select aria-label="Filter by issue type" value={issueTypeFilter} onChange={(event) => setIssueTypeFilter(event.target.value)} className="!w-auto !max-w-[165px] !h-9 !min-h-0 !py-0 !px-2.5 !pr-7 rounded-lg !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer">
              <option value="all">All issue types</option>
              {availableIssueTypes.map((code) => <option key={code} value={code}>{code.replaceAll('_', ' ').toLowerCase().replace(/^\w/, (c) => c.toUpperCase())}</option>)}
            </select>
          )}
          {filtersActive && <button type="button" onClick={clearFilters} className="h-9 px-2.5 rounded-lg text-xs font-semibold text-[#533afd] dark:text-indigo-300 hover:bg-indigo-50 dark:hover:bg-indigo-950/50 whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">Clear filters</button>}
        </div>
      </div>
    </div>
    <div id="master-data-readiness-content" className="it-panel !p-4 space-y-3">
      {busy && <p role="status" className="it-note">{data ? 'Refreshing readiness checks…' : 'Checking master data…'}</p>}
      {error && <div role="alert" className="it-notice it-notice-error"><span>The checks could not be loaded.</span><button type="button" disabled={busy} onClick={() => void load()} className="it-button">Retry checks</button></div>}
      {data && <>
        <div className="it-header">
          <p role="status" aria-live="polite" className="it-record-meta">{filteredIssues.length} of {data.issues.length} issues shown · {attentionText(filteredIssues.filter((issue) => issue.severity === 'error').length)} in this view</p>
          {checkedAt && <p className="it-record-meta">Last checked <time dateTime={checkedAt}>{new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(checkedAt))}</time></p>}
        </div>
        {data.issues.length === 0 ? <p className="it-empty">No issues found by these checks. Validate the generated timetable separately before publication.</p>
          : filteredIssues.length === 0 ? (
            <div className="it-empty space-y-2">
              <p className="m-0">
                {hasSectionScopeFilter && (group === 'Combined cohorts' || group === 'Faculty workload')
                  ? `${group} findings are institution-wide and are hidden while Year, Branch, or Section filters are active.`
                  : 'No issues match these filters.'}
              </p>
              <div className="flex flex-wrap items-center justify-center gap-2">
                {hasSectionScopeFilter && (group === 'Combined cohorts' || group === 'Faculty workload') && (
                  <button type="button" onClick={clearSectionScopeFilters} className="it-button !h-8 !min-h-0">Clear section filters</button>
                )}
                {filtersActive && (
                  <button type="button" onClick={clearFilters} className="it-button it-button-quiet !h-8 !min-h-0">Clear all filters</button>
                )}
              </div>
            </div>
          )
            : <>
              {viewMode === 'grid' ? (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 pt-1" aria-label="Readiness review records">
                  {visibleRecords.map((record) => {
                    const first = record.issues[0];
                    const href = record.sectionId === null ? issueHref(first) : `/configure?tab=assignments&section_id=${record.sectionId}`;
                    const isAssignmentRecord = (first.target?.tab || first.tab) === 'assignments';
                    const attentionCount = record.attentionCount;
                    const warningCount = record.issues.length - attentionCount;
                    const decisionLabels = Array.from(new Set(record.issues.map((issue) => issue.decision_status ? decisionLabel(issue.decision_status) : null).filter(Boolean)));
                    const previews = Array.from(new Set(record.issues.map(issuePreview)));
                    return (
                      <article
                        key={record.key}
                        className="flex flex-col justify-between gap-2.5 rounded-xl border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc]/60 dark:bg-[#141516] p-3.5 hover:border-[#533afd]/60 hover:shadow-sm transition-[border-color,box-shadow]"
                      >
                        <button
                          type="button"
                          aria-label={`Show findings and evidence for ${record.title}`}
                          onClick={() => setSelectedRecordKey(record.key)}
                          className="text-left space-y-2 cursor-pointer rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <span className="font-bold text-sm text-[#0d253d] dark:text-[#f7f8f8] leading-snug">{record.title}</span>
                            <span className="text-[11px] font-medium text-[#475569] dark:text-[#8a8f98] tabular-nums shrink-0">{record.issues.length} {record.issues.length === 1 ? 'finding' : 'findings'}</span>
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            {attentionCount > 0 && <span className="rounded-full bg-red-50 dark:bg-red-950/60 border border-red-200 dark:border-red-800 px-2 py-0.5 text-[11px] font-semibold text-red-700 dark:text-red-300 whitespace-nowrap">{attentionText(attentionCount)}</span>}
                            {warningCount > 0 && <span className="rounded-full bg-amber-50 dark:bg-amber-950/60 border border-amber-200 dark:border-amber-800 px-2 py-0.5 text-[11px] font-semibold text-amber-800 dark:text-amber-300 whitespace-nowrap">{warningCount} {warningCount === 1 ? 'warning' : 'warnings'}</span>}
                            {decisionLabels.length === 1 && <span className="rounded-full bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] px-2 py-0.5 text-[11px] font-medium text-[#475569] dark:text-[#a1a7b3] whitespace-nowrap">{decisionLabels[0]}</span>}
                          </div>
                          <p className="text-xs leading-snug text-[#475569] dark:text-[#8a8f98] line-clamp-2">{previews.join(' · ')}</p>
                        </button>
                        <div className="pt-2 border-t border-[#e3e8ee] dark:border-[#23252a] flex items-center justify-between gap-2 text-xs">
                          <button type="button" onClick={() => setSelectedRecordKey(record.key)} className="font-semibold text-[#533afd] dark:text-indigo-300 hover:underline cursor-pointer">View details</button>
                          {href ? <Link href={href} className="font-semibold text-[#0d253d] dark:text-[#f7f8f8] hover:text-[#533afd] dark:hover:text-indigo-300 whitespace-nowrap">{isAssignmentRecord ? 'Review assignments' : 'Review record'}</Link> : <span className="text-[11px] text-[#64748b] dark:text-[#8a8f98] truncate">Restore reference first</span>}
                        </div>
                      </article>
                    );
                  })}
                </div>
              ) : (
                <ul className="divide-y divide-[var(--color-border-subtle)]" aria-label="Readiness review records">
                  {visibleRecords.map((record) => {
                    const first = record.issues[0];
                    const href = record.sectionId === null ? issueHref(first) : `/configure?tab=assignments&section_id=${record.sectionId}`;
                    const isAssignmentRecord = (first.target?.tab || first.tab) === 'assignments';
                    const title = record.title;
                    const attentionCount = record.attentionCount;
                    const warningCount = record.issues.length - attentionCount;
                    const decisionLabels = Array.from(new Set(record.issues.map((issue) => issue.decision_status ? decisionLabel(issue.decision_status) : null).filter(Boolean)));
                    const previews = Array.from(new Set(record.issues.map(issuePreview)));
                    return <li key={record.key} className="py-2">
                      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-4 rounded-xl px-2 py-2 hover:bg-[var(--color-surface)] transition-colors motion-reduce:transition-none">
                        <button
                          type="button"
                          aria-label={`Show findings and evidence for ${title}`}
                          onClick={() => setSelectedRecordKey(record.key)}
                          className="min-w-0 flex-1 flex items-center justify-between gap-3 text-left rounded-lg cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                        >
                          <span className="min-w-0 flex-1">
                            <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                              <span className="font-semibold text-sm text-[var(--color-text-primary)]">{title}</span>
                              <span className="text-xs text-[var(--color-text-muted)] tabular-nums">{record.issues.length} {record.issues.length === 1 ? 'finding' : 'findings'}</span>
                              {attentionCount > 0 && <span className="rounded-full bg-red-50 dark:bg-red-950/60 border border-red-200 dark:border-red-800 px-2 py-0.5 text-[11px] font-semibold text-red-700 dark:text-red-300 whitespace-nowrap">{attentionText(attentionCount)}</span>}
                              {warningCount > 0 && <span className="rounded-full bg-amber-50 dark:bg-amber-950/60 border border-amber-200 dark:border-amber-800 px-2 py-0.5 text-[11px] font-semibold text-amber-800 dark:text-amber-300 whitespace-nowrap">{warningCount} {warningCount === 1 ? 'warning' : 'warnings'}</span>}
                              {decisionLabels.length === 1 && <span className="rounded-full bg-slate-100 dark:bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-slate-700 dark:text-slate-300 whitespace-nowrap">{decisionLabels[0]}</span>}
                            </span>
                            <span className="mt-1 block text-xs leading-5 text-[var(--color-text-muted)] truncate">{previews.join(' · ')}</span>
                          </span>
                          <ChevronDown aria-hidden="true" size={16} className="shrink-0 -rotate-90 text-[var(--color-text-muted)]" />
                        </button>
                        {href ? <Link href={href} className="it-button it-button-quiet w-fit self-start sm:self-center shrink-0 whitespace-nowrap">{isAssignmentRecord ? 'Review assignments' : 'Review record'}</Link> : <p className="it-note max-w-xs self-start sm:self-center">Cannot open this finding until its missing section or course reference is restored from an approved source.</p>}
                      </div>
                    </li>;
                  })}
                </ul>
              )}
              <nav aria-label="Readiness issue pages" className="it-pagination">
                <span>Showing review records {(safePage - 1) * PAGE_SIZE + 1}–{Math.min(safePage * PAGE_SIZE, reviewRecords.length)} of {reviewRecords.length}</span>
                <div className="it-actions"><button type="button" disabled={safePage <= 1} onClick={() => setPage((current) => Math.max(1, current - 1))} className="it-button">Previous</button><span>{safePage} / {totalPages}</span><button type="button" disabled={safePage >= totalPages} onClick={() => setPage((current) => Math.min(totalPages, current + 1))} className="it-button">Next</button></div>
              </nav>
            </>}
        <p className="it-record-meta">Records checked: {Object.entries(data.counts).map(([key, value]) => `${value} ${key}`).join(' · ')}</p>
      </>}
    </div>
    {selectedRecord && (() => {
      const first = selectedRecord.issues[0];
      const href = selectedRecord.sectionId === null ? issueHref(first) : `/configure?tab=assignments&section_id=${selectedRecord.sectionId}`;
      const isAssignmentRecord = (first.target?.tab || first.tab) === 'assignments';
      const warningCount = selectedRecord.issues.length - selectedRecord.attentionCount;
      return (
        <div
          onClick={() => setSelectedRecordKey(null)}
          className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/75 backdrop-blur-sm flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-150 motion-reduce:animate-none"
        >
          <div
            ref={dialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="readiness-modal-title"
            tabIndex={-1}
            onClick={(e) => e.stopPropagation()}
            className="relative w-full max-w-2xl bg-white dark:bg-[#0f1011] rounded-2xl shadow-2xl border border-[#e3e8ee] dark:border-[#23252a] p-5 space-y-4 my-auto max-h-[88vh] overflow-y-auto overscroll-contain focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
          >
            <div className="flex items-start justify-between gap-4 pb-3 border-b border-[#e3e8ee] dark:border-[#23252a]">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 mb-1">
                  {selectedRecord.attentionCount > 0 && <span className="rounded-full bg-red-50 dark:bg-red-950/60 border border-red-200 dark:border-red-800 px-2 py-0.5 text-[11px] font-semibold text-red-700 dark:text-red-300">{attentionText(selectedRecord.attentionCount)}</span>}
                  {warningCount > 0 && <span className="rounded-full bg-amber-50 dark:bg-amber-950/60 border border-amber-200 dark:border-amber-800 px-2 py-0.5 text-[11px] font-semibold text-amber-800 dark:text-amber-300">{warningCount} {warningCount === 1 ? 'warning' : 'warnings'}</span>}
                </div>
                <h3 id="readiness-modal-title" className="text-lg font-bold text-[#0d253d] dark:text-[#f7f8f8] leading-snug">{selectedRecord.title}</h3>
                <p className="text-xs text-[#475569] dark:text-[#8a8f98] mt-0.5">{selectedRecord.issues.length} {selectedRecord.issues.length === 1 ? 'finding' : 'findings'} · Read-only check</p>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <div className="flex items-center bg-[#f6f9fc] dark:bg-[#141516] rounded-lg p-0.5 border border-[#e3e8ee] dark:border-[#23252a]">
                  <button type="button" disabled={selectedRecordIndex <= 0} aria-label="Previous finding record" onClick={() => setSelectedRecordKey(reviewRecords[selectedRecordIndex - 1].key)} className="p-1.5 rounded-md hover:bg-white dark:hover:bg-[#18191a] disabled:opacity-30 cursor-pointer"><ChevronLeft className="w-4 h-4" aria-hidden="true" /></button>
                  <span className="px-2 text-[11px] font-bold tabular-nums text-[#475569] dark:text-[#8a8f98]">{selectedRecordIndex + 1}/{reviewRecords.length}</span>
                  <button type="button" disabled={selectedRecordIndex >= reviewRecords.length - 1} aria-label="Next finding record" onClick={() => setSelectedRecordKey(reviewRecords[selectedRecordIndex + 1].key)} className="p-1.5 rounded-md hover:bg-white dark:hover:bg-[#18191a] disabled:opacity-30 cursor-pointer"><ChevronRight className="w-4 h-4" aria-hidden="true" /></button>
                </div>
                <button type="button" aria-label="Close findings dialog" onClick={() => setSelectedRecordKey(null)} className="p-1.5 rounded-lg text-[#475569] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8] hover:bg-[#f6f9fc] dark:hover:bg-[#141516] cursor-pointer"><X className="w-4 h-4" aria-hidden="true" /></button>
              </div>
            </div>
            <ul className="space-y-2.5">
              {selectedRecord.issues.map((issue) => {
                const hasCurrent = hasReadableEvidence(issue.current_values);
                const hasExpected = hasReadableEvidence(issue.expected_values);
                const relatedText = relatedRecordSummary(issue.reference_ids);
                return (
                  <li key={`${issue.code}-${issue.entity_id}-${issue.index}`} className="rounded-xl border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc]/60 dark:bg-[#141516] p-3.5 space-y-2.5">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${issue.severity === 'error' ? 'bg-red-50 text-red-700 border border-red-200 dark:bg-red-950/60 dark:text-red-300 dark:border-red-800' : 'bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800'}`}>
                        {issue.severity === 'error' ? 'Needs attention' : 'Warning'}
                      </span>
                      <span className="text-[11px] font-medium text-[#475569] dark:text-[#8a8f98]">{issue.group}</span>
                      {issue.decision_status && <><span className="text-[#94a3b8] text-xs" aria-hidden="true">·</span><span className="text-[11px] font-semibold text-[#533afd] dark:text-indigo-300">{decisionLabel(issue.decision_status)}</span></>}
                      {relatedText && <><span className="text-[#94a3b8] text-xs" aria-hidden="true">·</span><span className="text-[11px] text-[#475569] dark:text-[#8a8f98]">{relatedText}</span></>}
                    </div>
                    <p className="text-sm font-semibold leading-snug text-[#0d253d] dark:text-[#f7f8f8]">{issue.message}</p>
                    {hasIssueEvidence(issue) && (
                      <div className="space-y-2 pt-2 border-t border-[#e3e8ee] dark:border-[#23252a]">
                        {(hasCurrent || hasExpected) && (
                          <div className={`grid gap-3 ${hasCurrent && hasExpected ? 'sm:grid-cols-2' : ''}`}>
                            {hasCurrent && <div><h4 className="text-[11px] font-semibold uppercase tracking-wide text-[#475569] dark:text-[#8a8f98] mb-1">Current values</h4><EvidenceRecordView value={issue.current_values} /></div>}
                            {hasExpected && <div><h4 className="text-[11px] font-semibold uppercase tracking-wide text-[#475569] dark:text-[#8a8f98] mb-1">{issue.decision_status === 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED' ? 'Configured comparison · source approval needed' : 'Expected values'}</h4><EvidenceRecordView value={issue.expected_values} /></div>}
                          </div>
                        )}
                        {issue.source_evidence && hasReadableEvidence(issue.source_evidence) && (
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-[#475569] dark:text-[#8a8f98]">
                            <span className="font-semibold text-[#0d253d] dark:text-[#f7f8f8]">Source:</span>
                            {issue.source_evidence.source && <span>{humanizeSource(issue.source_evidence.source)}</span>}
                            {issue.source_evidence.rule_code && <code className="rounded bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] px-1.5 py-0.5 font-mono text-[10px]">{issue.source_evidence.rule_code}</code>}
                            {issue.source_evidence.compared_fields?.length ? <span>({issue.source_evidence.compared_fields.map(humanizeFieldName).join(', ')})</span> : null}
                          </div>
                        )}
                      </div>
                    )}
                    {issue.proposed_action && (
                      <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[#e3e8ee] dark:border-[#23252a] text-xs leading-snug text-[#475569] dark:text-[#8a8f98]">
                        <span><span className="font-semibold text-[#0d253d] dark:text-[#f7f8f8]">Next step: </span>{issue.proposed_action}</span>
                        {issue.target?.course_id != null && selectedRecord.sectionId != null && (
                          <Link href={`/configure?tab=assignments&section_id=${selectedRecord.sectionId}&course_id=${issue.target.course_id}`} className="font-semibold text-[#533afd] dark:text-indigo-300 hover:underline whitespace-nowrap shrink-0">
                            Open course #{issue.target.course_id} →
                          </Link>
                        )}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
            <div className="flex items-center justify-end gap-2 pt-3 border-t border-[#e3e8ee] dark:border-[#23252a]">
              <button type="button" onClick={() => setSelectedRecordKey(null)} className="it-button !h-9 !min-h-0">Close</button>
              {href && <Link href={href} className="it-button it-button-primary !h-9 !min-h-0">{isAssignmentRecord ? 'Open assignments' : 'Open record'}</Link>}
            </div>
          </div>
        </div>
      );
    })()}
  </section>;
}
