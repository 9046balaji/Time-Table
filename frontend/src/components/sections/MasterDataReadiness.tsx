'use client';

import React, { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { timetableApi } from '@/lib/api';
import { MasterReadiness } from '@/lib/types';

const PAGE_SIZE = 10;
const issueGroups = ['Curriculum & assignments', 'Sections & venues', 'Combined cohorts', 'Protected time'] as const;
type IssueGroup = (typeof issueGroups)[number];

function groupForIssue(code: string): IssueGroup {
  if (code.startsWith('COHORT_')) return 'Combined cohorts';
  if (code === 'MISSING_PROTECTION') return 'Protected time';
  if (code === 'ANCHOR_VENUE') return 'Sections & venues';
  return 'Curriculum & assignments';
}

function issueHref(issue: MasterReadiness['issues'][number]): string {
  const params = new URLSearchParams({ tab: issue.target?.tab || issue.tab });
  const targetSectionId = issue.target?.section_id;
  const targetCourseId = issue.target?.course_id;
  if ((issue.target?.tab || issue.tab) === 'assignments') {
    // New backend payloads keep the assignment row ID separate from its section.
    // Keep the legacy entity_id fallback for older responses and saved links.
    const sectionId = targetSectionId ?? (!issue.target ? issue.entity_id : null);
    if (sectionId != null) params.set('section_id', String(sectionId));
    if (targetCourseId != null) params.set('course_id', String(targetCourseId));
  } else if (issue.target?.entity_id != null && ['sections', 'subjects', 'faculty', 'rooms'].includes(issue.target.tab || issue.tab)) {
    params.set('entity_id', String(issue.target.entity_id));
  }
  return `/configure?${params.toString()}`;
}

function hasIssueEvidence(issue: MasterReadiness['issues'][number]): boolean {
  return Boolean(issue.current_values || issue.expected_values || issue.reference_ids || issue.source_evidence || issue.proposed_action || issue.decision_status);
}

function humanizeFieldName(key: string): string {
  return key.replaceAll('_', ' ').replace(/^\w/, (ch) => ch.toUpperCase());
}

function formatScalarValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return 'Unassigned';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) return value.length ? value.join(', ') : 'None';
  if (typeof value === 'object') {
    try { return JSON.stringify(value); } catch { return 'Structured record'; }
  }
  return String(value);
}

function EvidenceRecordView({ value }: { value: unknown }) {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length > 0) {
      return (
        <dl className="mt-1.5 space-y-1 text-xs">
          {entries.map(([key, item]) => (
            <div key={key} className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[var(--color-border-subtle)] pb-1 last:border-b-0 last:pb-0">
              <dt className="font-medium text-[var(--color-text-muted)]">{humanizeFieldName(key)}</dt>
              <dd className="font-mono font-semibold text-[var(--color-text-primary)] break-all">{formatScalarValue(item)}</dd>
            </div>
          ))}
        </dl>
      );
    }
  }
  return <p className="mt-1 text-xs font-mono break-words text-[var(--color-text-primary)]">{formatScalarValue(value)}</p>;
}

export function MasterDataReadiness() {
  const [data, setData] = useState<MasterReadiness | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [query, setQuery] = useState('');
  const [group, setGroup] = useState<IssueGroup | 'all'>('all');
  const [severity, setSeverity] = useState<'all' | 'error' | 'warning'>('all');
  const [page, setPage] = useState(1);
  const [checkedAt, setCheckedAt] = useState<string | null>(null);

  const load = async () => {
    setBusy(true);
    setError(false);
    setOpen(true);
    try {
      setData((await timetableApi.getMasterReadiness()).data);
      setCheckedAt(new Date().toISOString());
      setPage(1);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  };

  const groupedIssues = useMemo(() => (data?.issues || []).map((issue, index) => ({
    ...issue,
    index,
    group: groupForIssue(issue.code),
  })), [data]);
  const filteredIssues = useMemo(() => groupedIssues.filter((issue) => {
    const matchesGroup = group === 'all' || issue.group === group;
    const matchesSeverity = severity === 'all' || issue.severity === severity;
    const matchesQuery = `${issue.code} ${issue.message}`.toLowerCase().includes(query.trim().toLowerCase());
    return matchesGroup && matchesSeverity && matchesQuery;
  }), [groupedIssues, group, severity, query]);
  const totalPages = Math.max(1, Math.ceil(filteredIssues.length / PAGE_SIZE));
  const visibleIssues = filteredIssues.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  useEffect(() => { setPage(1); }, [group, severity, query]);

  const groupCounts = issueGroups.map((name) => ({
    name,
    count: groupedIssues.filter((issue) => issue.group === name).length,
  }));

  return <section aria-label="Master data readiness" className="it-workspace it-panel p-4">
    <div className="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 className="it-heading !text-base">Data readiness</h2>
        <p className="it-description">Check saved curriculum coverage, instructor references, cohort venues and required protections.</p>
      </div>
      <button type="button" disabled={busy} onClick={() => void load()} className="it-button it-button-primary shrink-0">
        {busy ? 'Checking…' : data ? 'Refresh checks' : 'Check master data'}
      </button>
    </div>

    {open && <div className="mt-4 space-y-3">
      {busy && <p role="status" className="it-note">{data ? 'Refreshing readiness checks…' : 'Checking master data…'}</p>}
      {error && <div role="alert" className="it-notice it-notice-error"><span>The checks could not be loaded.</span><button type="button" disabled={busy} onClick={() => void load()} className="it-button">Retry checks</button></div>}
      {data && <>
        <div className="it-header">
          <p role="status" aria-live="polite" className="it-record-meta">{filteredIssues.length} of {data.issues.length} issues shown · {data.issues.filter((issue) => issue.severity === 'error').length} need attention</p>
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
          <label className="it-search"><span className="sr-only">Search readiness issues</span><input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search issues or codes…" /></label>
          <label className="it-field">Category<select aria-label="Filter by category" value={group} onChange={(event) => setGroup(event.target.value as IssueGroup | 'all')}>
            <option value="all">All categories</option>{issueGroups.map((name) => <option key={name} value={name}>{name}</option>)}
          </select></label>
          <label className="it-field">Severity<select aria-label="Filter by severity" value={severity} onChange={(event) => setSeverity(event.target.value as typeof severity)}>
            <option value="all">All severities</option><option value="error">Needs attention</option><option value="warning">Warnings</option>
          </select></label>
        </div>
        {data.issues.length === 0 ? <p className="it-empty">No issues found by these checks. Validate the generated timetable separately before publication.</p>
          : filteredIssues.length === 0 ? <p className="it-empty">No issues match these filters. Change the search or filters to see more.</p>
            : <>
              <ul className="max-h-[28rem] divide-y divide-[var(--color-border-subtle)] overflow-y-auto" aria-label="Readiness issues">
                {visibleIssues.map((issue) => <li key={`${issue.code}-${issue.entity_id}-${issue.index}`} className="flex flex-col gap-2 py-3 text-sm sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 flex-1"><p className="it-record-meta">{issue.group} · {issue.severity === 'error' ? 'Needs attention' : 'Warning'}{issue.decision_status ? ` · ${issue.decision_status.replaceAll('_', ' ').toLowerCase()}` : ''}</p><p>{issue.message}</p>
                    {hasIssueEvidence(issue) && <details className="mt-2 text-sm"><summary className="cursor-pointer font-medium text-[var(--color-text-muted)]">Issue details and evidence</summary><div className="mt-2 grid gap-2 rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-surface)] p-3 sm:grid-cols-2">
                      {issue.current_values && <div className="rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-card)] p-2.5"><h4 className="text-xs font-semibold text-[var(--color-text-primary)]">Current values</h4><EvidenceRecordView value={issue.current_values} /></div>}
                      {issue.expected_values && <div className="rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-card)] p-2.5"><h4 className="text-xs font-semibold text-[var(--color-text-primary)]">Expected values</h4><EvidenceRecordView value={issue.expected_values} /></div>}
                      {issue.reference_ids && <div className="rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-card)] p-2.5"><h4 className="text-xs font-semibold text-[var(--color-text-primary)]">Related records</h4><EvidenceRecordView value={issue.reference_ids} /></div>}
                      {issue.source_evidence && <div className="rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-card)] p-2.5"><h4 className="text-xs font-semibold text-[var(--color-text-primary)]">Source evidence</h4><p className="mt-1 text-xs text-[var(--color-text-muted)]">{[issue.source_evidence.source, issue.source_evidence.rule_code, issue.source_evidence.compared_fields?.join(', ')].filter(Boolean).join(' · ') || formatScalarValue(issue.source_evidence)}</p></div>}
                      {issue.proposed_action && <div className="sm:col-span-2 rounded-lg border border-[var(--color-border-subtle)] bg-[var(--color-card)] p-2.5"><h4 className="text-xs font-semibold text-[var(--color-text-primary)]">Suggested next step</h4><p className="mt-1 text-xs text-[var(--color-text-muted)]">{issue.proposed_action}</p></div>}
                    </div></details>}
                  </div>
                  <Link href={issueHref(issue)} className="it-button shrink-0">Review record</Link>
                </li>)}
              </ul>
              <nav aria-label="Readiness issue pages" className="it-pagination">
                <span>Showing {(page - 1) * PAGE_SIZE + 1}–{Math.min(page * PAGE_SIZE, filteredIssues.length)} of {filteredIssues.length}</span>
                <div className="it-actions"><button type="button" disabled={page === 1} onClick={() => setPage((current) => Math.max(1, current - 1))} className="it-button">Previous</button><span>{page} / {totalPages}</span><button type="button" disabled={page === totalPages} onClick={() => setPage((current) => Math.min(totalPages, current + 1))} className="it-button">Next</button></div>
              </nav>
            </>}
        <p className="it-record-meta">Records checked: {Object.entries(data.counts).map(([key, value]) => `${value} ${key}`).join(' · ')}</p>
        <button type="button" onClick={() => setOpen(false)} className="it-button it-button-quiet">Hide checks</button>
      </>}
    </div>}
  </section>;
}
