'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { ChevronDown } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { MasterReadiness } from '@/lib/types';

const PAGE_SIZE = 10;
const issueGroups = ['Curriculum & assignments', 'Curriculum catalog', 'Sections & venues', 'Combined cohorts', 'Protected time'] as const;
type IssueGroup = (typeof issueGroups)[number];

function groupForIssue(code: string): IssueGroup {
  if (['DUPLICATE_COURSE_CODE', 'INVALID_SUBJECT_CONSECUTIVE_DEFAULT'].includes(code)) return 'Curriculum catalog';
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

function recordTitle(issue: MasterReadiness['issues'][number], sectionId: number | null): string {
  if (sectionId !== null) {
    const fromMessage = issue.message.match(/^(.+?)(?=\s+requires\b|\s+exceeds\b|,\s*course\s*#|\s+has\b)/i)?.[1]
      ?.replace(/^section\s+/i, '').trim();
    return fromMessage || `Section ${sectionId}`;
  }
  const target = issue.target;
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

function humanizeFieldName(key: string): string {
  return key.replaceAll('_', ' ').replace(/^\w/, (ch) => ch.toUpperCase());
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
        <dl className="grid gap-x-4 gap-y-2 text-xs sm:grid-cols-2">
          {entries.map(([key, item]) => (
            <div key={key} className="min-w-0">
              <dt className="font-medium text-[var(--color-text-muted)]">{humanizeFieldName(key)}</dt>
              <dd className="mt-0.5 break-words font-medium text-[var(--color-text-primary)]">{formatScalarValue(item)}</dd>
            </div>
          ))}
        </dl>
      );
    }
  }
  return <p className="mt-1 text-xs font-mono break-words text-[var(--color-text-primary)]">{formatScalarValue(value)}</p>;
}

function relatedRecordSummary(value: unknown): string | null {
  if (Array.isArray(value)) return value.length ? `${value.length} related records` : null;
  if (value && typeof value === 'object') {
    const count = Object.values(value as Record<string, unknown>).reduce<number>(
      (total, item) => total + (Array.isArray(item) ? item.length : 1),
      0,
    );
    return count ? `${count} related records` : null;
  }
  return null;
}

export function MasterDataReadiness() {
  const [data, setData] = useState<MasterReadiness | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [query, setQuery] = useState('');
  const [group, setGroup] = useState<IssueGroup | 'all'>('all');
  const [severity, setSeverity] = useState<'all' | 'error' | 'warning'>('error');
  const [page, setPage] = useState(1);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);
  const didLoadOnEntry = useRef(false);
  const load = useCallback(async () => {
    setBusy(true);
    setError(false);
    try {
      setData((await timetableApi.getMasterReadiness()).data);
      setCheckedAt(new Date().toISOString());
      setPage(1);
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
  const filteredIssues = useMemo(() => groupedIssues.filter((issue) => {
    const matchesGroup = group === 'all' || issue.group === group;
    const matchesSeverity = severity === 'all' || issue.severity === severity;
    const searchText = [
      issue.code, issue.message, issue.entity_type, issue.entity_id,
      issue.target?.entity_id, issue.target?.section_id, issue.target?.course_id, issue.target?.field,
      issue.source_evidence?.rule_code, issue.source_evidence?.compared_fields?.join(' '),
    ].filter((value) => value !== null && value !== undefined).join(' ').toLowerCase();
    const matchesQuery = searchText.includes(query.trim().toLowerCase());
    return matchesGroup && matchesSeverity && matchesQuery;
  }), [groupedIssues, group, severity, query]);
  const reviewRecords = useMemo(() => {
    const records = new Map<string, { sectionId: number | null; issues: typeof filteredIssues }>();
    for (const issue of filteredIssues) {
      const sectionId = assignmentSectionId(issue);
      const key = sectionId === null ? `issue:${issue.index}` : `assignment-section:${sectionId}`;
      const record = records.get(key) ?? { sectionId, issues: [] };
      record.issues.push(issue);
      records.set(key, record);
    }
    return Array.from(records.values());
  }, [filteredIssues]);
  const totalPages = Math.max(1, Math.ceil(reviewRecords.length / PAGE_SIZE));
  const visibleRecords = reviewRecords.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  useEffect(() => { setPage(1); }, [group, severity, query]);
  useEffect(() => {
    if (didLoadOnEntry.current) return;
    didLoadOnEntry.current = true;
    void load();
  }, [load]);

  const groupCounts = issueGroups.map((name) => ({
    name,
    count: groupedIssues.filter((issue) => issue.group === name).length,
  }));
  const filtersActive = query.trim().length > 0 || group !== 'all' || severity !== 'all';
  const clearFilters = () => { setQuery(''); setGroup('all'); setSeverity('all'); };

  return <section aria-label="Master data readiness" className="it-workspace it-panel p-4">
    <div className="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 className="it-heading !text-base">Shared data readiness</h2>
      <p className="it-description">Read-only checks across curriculum, instructors, cohorts, venues and protected time. Review issues here; changes are never applied by the scan.</p>
      </div>
      <button type="button" disabled={busy} onClick={() => void load()} className="it-button it-button-primary shrink-0">
        {busy ? 'Checking…' : 'Refresh checks'}
      </button>
    </div>
    <div id="master-data-readiness-content" className="mt-4 space-y-3">
      {busy && <p role="status" className="it-note">{data ? 'Refreshing readiness checks…' : 'Checking master data…'}</p>}
      {error && <div role="alert" className="it-notice it-notice-error"><span>The checks could not be loaded.</span><button type="button" disabled={busy} onClick={() => void load()} className="it-button">Retry checks</button></div>}
      {data && <>
        <div className="it-header">
          <p role="status" aria-live="polite" className="it-record-meta">{filteredIssues.length} of {data.issues.length} issues shown · {filteredIssues.filter((issue) => issue.severity === 'error').length} need attention in this view</p>
          {checkedAt && <p className="it-record-meta">Last checked <time dateTime={checkedAt}>{new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(checkedAt))}</time></p>}
        </div>
        <div className="grid grid-cols-2 gap-2 lg:grid-cols-4" aria-label="Readiness issue counts by category">
          {groupCounts.map(({ name, count }) => (
            <div key={name} className="flex items-center justify-between gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-xs">
              <span className="font-medium text-[var(--color-text-muted)] truncate">{name}</span>
              <strong className="font-bold tabular-nums text-[var(--color-text-primary)]">{count}</strong>
            </div>
          ))}
        </div>
        <div className="it-toolbar" aria-label="Filter readiness issues">
          <label className="it-search"><span className="sr-only">Search readiness issues</span><input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search issue, code or record ID…" /></label>
          <label className="it-field">Category<select aria-label="Filter by category" value={group} onChange={(event) => setGroup(event.target.value as IssueGroup | 'all')}>
            <option value="all">All categories</option>{issueGroups.map((name) => <option key={name} value={name}>{name}</option>)}
          </select></label>
          {filtersActive && <button type="button" onClick={clearFilters} className="it-button it-button-quiet">Clear filters</button>}
          <label className="it-field">Severity<select aria-label="Filter by severity" value={severity} onChange={(event) => setSeverity(event.target.value as typeof severity)}>
            <option value="all">All severities</option><option value="error">Needs attention</option><option value="warning">Warnings</option>
          </select></label>
        </div>
        {data.issues.length === 0 ? <p className="it-empty">No issues found by these checks. Validate the generated timetable separately before publication.</p>
          : filteredIssues.length === 0 ? <p className="it-empty">No issues match these filters. Use Clear filters above to see the full list.</p>
            : <>
              <ul className="divide-y divide-[var(--color-border-subtle)]" aria-label="Readiness review records">
                {visibleRecords.map((record) => {
                  const first = record.issues[0];
                  const href = record.sectionId === null ? issueHref(first) : `/configure?tab=assignments&section_id=${record.sectionId}`;
                  const isAssignmentRecord = (first.target?.tab || first.tab) === 'assignments';
                  const title = recordTitle(first, record.sectionId);
                  const attentionCount = record.issues.filter((issue) => issue.severity === 'error').length;
                  const warningCount = record.issues.length - attentionCount;
                  const decisionLabels = Array.from(new Set(record.issues.map((issue) => issue.decision_status ? decisionLabel(issue.decision_status) : null).filter(Boolean)));
                  const previews = Array.from(new Set(record.issues.map(issuePreview)));
                  return <li key={record.sectionId === null ? `issue-${first.index}` : `assignment-section-${record.sectionId}`} className="py-2.5">
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:gap-4">
                      <details className="group min-w-0 flex-1 rounded-lg focus-within:outline-none focus-within:ring-2 focus-within:ring-[#533afd]">
                        <summary aria-label={`Show findings and evidence for ${title}`} className="flex cursor-pointer list-none items-start justify-between gap-3 rounded-lg px-2 py-2 hover:bg-[var(--color-surface)] [&::-webkit-details-marker]:hidden">
                          <span className="min-w-0 flex-1">
                            <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                              <span className="font-semibold text-[var(--color-text-primary)]">{title}</span>
                              <span className="text-xs text-[var(--color-text-muted)]">{record.issues.length} {record.issues.length === 1 ? 'finding' : 'findings'}</span>
                              {attentionCount > 0 && <span className="rounded-full bg-[var(--slot-clash)] px-2 py-0.5 text-xs font-medium text-[var(--color-danger-text)]">{attentionCount} need attention</span>}
                              {warningCount > 0 && <span className="rounded-full bg-[var(--slot-library)] px-2 py-0.5 text-xs font-medium text-[var(--color-text-primary)]">{warningCount} {warningCount === 1 ? 'warning' : 'warnings'}</span>}
                              {decisionLabels.length === 1 && <span className="text-xs text-[var(--color-text-muted)]">{decisionLabels[0]}</span>}
                            </span>
                            <span className="mt-1 block text-xs leading-5 text-[var(--color-text-muted)]">{previews.join(' · ')}</span>
                          </span>
                          <ChevronDown aria-hidden="true" size={16} className="mt-1 shrink-0 text-[var(--color-text-muted)] transition-transform duration-150 group-open:rotate-180 motion-reduce:transition-none" />
                        </summary>
                        <ul className="mt-1 divide-y divide-[var(--color-border-subtle)] px-2">
                          {record.issues.map((issue) => <li key={`${issue.code}-${issue.entity_id}-${issue.index}`} className="py-3">
                            <p className="sr-only">{issue.severity === 'error' ? 'Needs attention' : 'Warning'}</p>
                            <p className="mt-1 text-sm leading-6 text-[var(--color-text-primary)]">{issue.message}</p>
                            {hasIssueEvidence(issue) && <div className="mt-2 space-y-2 rounded-md bg-[var(--color-surface)] px-3 py-2.5">
                              <div className="grid gap-3 sm:grid-cols-2">
                                {hasReadableEvidence(issue.current_values) && <div><h4 className="text-xs font-semibold text-[var(--color-text-primary)]">Current values</h4><EvidenceRecordView value={issue.current_values} /></div>}
                                {hasReadableEvidence(issue.expected_values) && <div><h4 className="text-xs font-semibold text-[var(--color-text-primary)]">{issue.decision_status === 'UNRESOLVED_SOURCE_APPROVAL_REQUIRED' ? 'Configured comparison · source approval needed' : 'Expected values'}</h4><EvidenceRecordView value={issue.expected_values} /></div>}
                                {relatedRecordSummary(issue.reference_ids) && <div><h4 className="text-xs font-semibold text-[var(--color-text-primary)]">Related records</h4><p className="mt-0.5 text-xs text-[var(--color-text-primary)]">{relatedRecordSummary(issue.reference_ids)}</p></div>}
                                {issue.source_evidence && hasReadableEvidence(issue.source_evidence) && <div><h4 className="text-xs font-semibold text-[var(--color-text-primary)]">Source evidence</h4><p className="mt-0.5 text-xs leading-5 text-[var(--color-text-muted)]">{[issue.source_evidence.source, issue.source_evidence.rule_code, issue.source_evidence.compared_fields?.join(', ')].filter(Boolean).join(' · ') || formatScalarValue(issue.source_evidence)}</p></div>}
                              </div>
                              {issue.proposed_action && <div><h4 className="text-xs font-semibold text-[var(--color-text-primary)]">Suggested next step</h4><p className="mt-0.5 text-xs leading-5 text-[var(--color-text-muted)]">{issue.proposed_action}</p></div>}
                            </div>}
                          </li>)}
                        </ul>
                      </details>
                      {href ? <Link href={href} className="it-button it-button-quiet w-fit self-start shrink-0 sm:mt-1">{isAssignmentRecord ? 'Review assignments' : 'Review record'}</Link> : <p className="it-note max-w-sm self-start sm:mt-1">Cannot open this finding until its missing section or course reference is restored from an approved source.</p>}
                    </div>
                  </li>;
                })}
              </ul>
              <nav aria-label="Readiness issue pages" className="it-pagination">
                <span>Showing review records {(page - 1) * PAGE_SIZE + 1}–{Math.min(page * PAGE_SIZE, reviewRecords.length)} of {reviewRecords.length}</span>
                <div className="it-actions"><button type="button" disabled={page === 1} onClick={() => setPage((current) => Math.max(1, current - 1))} className="it-button">Previous</button><span>{page} / {totalPages}</span><button type="button" disabled={page === totalPages} onClick={() => setPage((current) => Math.min(totalPages, current + 1))} className="it-button">Next</button></div>
              </nav>
            </>}
        <p className="it-record-meta">Records checked: {Object.entries(data.counts).map(([key, value]) => `${value} ${key}`).join(' · ')}</p>
      </>}
    </div>
  </section>;
}
