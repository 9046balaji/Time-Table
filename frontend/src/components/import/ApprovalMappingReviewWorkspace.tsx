'use client';

import React, { useEffect, useMemo, useState } from 'react';
import { AlertCircle, Check, ChevronLeft, ChevronRight, Loader2, Save } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import type {
  ApprovalMappingReviewDecision,
  ApprovalMappingReviewPage,
  ApprovalMappingReviewRecord,
} from '@/lib/types';

const REVIEWABLE_SHEETS = [
  'Room Assignments',
  'Room Types',
  'Faculty Assignments',
  'Identity Review',
  'Proposed Subject Demand',
  'Proposed Component Demand',
  'Joint Event Proposals',
  'Calendar',
] as const;

const REVIEW_FIELDS: Record<string, Array<{ key: string; label: string; type?: 'number' | 'text' }>> = {
  'Room Assignments': [{ key: 'approved_room', label: 'Approved room' }],
  'Room Types': [
    { key: 'approved_type', label: 'Approved type' },
    { key: 'approved_floor', label: 'Approved floor' },
    { key: 'physical_room_id', label: 'Physical room ID' },
  ],
  'Faculty Assignments': [{ key: 'approved_faculty', label: 'Approved faculty ID' }],
  'Identity Review': [{ key: 'approved_identity_id', label: 'Approved identity ID' }],
  'Proposed Subject Demand': [
    { key: 'approved_sessions', label: 'Approved sessions per week', type: 'number' },
    { key: 'approved_minutes', label: 'Approved minutes per week', type: 'number' },
  ],
  'Proposed Component Demand': [
    { key: 'approved_blocks', label: 'Approved blocks per week', type: 'number' },
    { key: 'approved_minutes', label: 'Approved minutes per week', type: 'number' },
  ],
  'Joint Event Proposals': [
    { key: 'approved_arrangement', label: 'Approved arrangement' },
    { key: 'approved_attendance', label: 'Approved attendance', type: 'number' },
    { key: 'approved_capacity', label: 'Approved capacity', type: 'number' },
  ],
  Calendar: [
    { key: 'approved_start', label: 'Approved start (HH:MM)' },
    { key: 'approved_end', label: 'Approved end (HH:MM)' },
    { key: 'approved_interval_type', label: 'Approved interval type' },
  ],
};

const PAGE_SIZE = 15;
type ReviewActionDecision = Exclude<ApprovalMappingReviewDecision, 'PENDING'>;

function errorMessage(error: unknown): string {
  if (typeof error === 'object' && error !== null && 'response' in error) {
    const detail = (error as { response?: { data?: { detail?: unknown } } }).response?.data?.detail;
    if (typeof detail === 'string') return detail;
  }
  return 'Could not save or load this review decision. Please try again.';
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

export function ApprovalMappingReviewWorkspace({ batchId }: { batchId: number }) {
  const [worksheet, setWorksheet] = useState<string>(REVIEWABLE_SHEETS[0]);
  const [decisionFilter, setDecisionFilter] = useState('PENDING');
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<ApprovalMappingReviewPage | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [decision, setDecision] = useState<ReviewActionDecision>('APPROVED');
  const [approvedValues, setApprovedValues] = useState<Record<string, string>>({});
  const [reason, setReason] = useState('');
  const [revision, setRevision] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const selected = useMemo(
    () => page?.records.find((record) => record.id === selectedId) ?? null,
    [page, selectedId],
  );
  const fields = REVIEW_FIELDS[worksheet] ?? [];

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    void timetableApi.getCSE4ApprovalReviewRecords(batchId, {
      worksheet,
      ...(decisionFilter !== 'ALL' ? { decision_status: decisionFilter } : {}),
      offset,
      limit: PAGE_SIZE,
    }).then((response) => {
      if (!active) return;
      setPage(response.data);
      setSelectedId((current) => response.data.records.some((record) => record.id === current)
        ? current
        : response.data.records[0]?.id ?? null);
    }).catch((loadError: unknown) => {
      if (active) {
        setPage(null);
        setError(errorMessage(loadError));
      }
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [batchId, worksheet, decisionFilter, offset]);

  useEffect(() => {
    setRevision(false);
    if (!selected) {
      setDecision('APPROVED');
      setApprovedValues({});
      setReason('');
      return;
    }
      setDecision(selected.decision && selected.decision !== 'PENDING' ? selected.decision : 'APPROVED');
    setApprovedValues(Object.fromEntries(Object.entries(selected.approved_values ?? {}).map(([key, value]) => [key, value == null ? '' : String(value)])));
    setReason(selected.reason ?? '');
  }, [selected]);

  const saveDecision = async () => {
    if (!selected || busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const values = Object.fromEntries(
        decision === 'APPROVED'
          ? Object.entries(approvedValues)
            .filter(([, value]) => value.trim() !== '')
            .map(([key, value]) => {
              const field = fields.find((item) => item.key === key);
              return [key, field?.type === 'number' ? Number(value) : value];
            })
          : [],
      );
      const response = await timetableApi.saveCSE4ApprovalReviewDecision(batchId, selected.id, {
        decision,
        approved_values: values,
        reason: reason.trim(),
        revision,
      });
      const shouldRemove = decisionFilter !== 'ALL' && decisionFilter !== response.data.decision;
      if (shouldRemove) {
        setPage((current) => current ? {
          ...current,
          records: current.records.filter((record) => record.id !== selected.id),
          total: Math.max(0, current.total - 1),
        } : current);
        setSelectedId(null);
      } else {
        setPage((current) => current ? {
          ...current,
          records: current.records.map((record) => record.id === selected.id ? response.data : record),
        } : current);
      }
      setNotice(`Decision saved for ${selected.worksheet}, source row ${selected.source_row}. Operational timetable data was not changed.`);
    } catch (saveError: unknown) {
      setError(errorMessage(saveError));
    } finally {
      setBusy(false);
    }
  };

  const pageEnd = Math.min(offset + (page?.records.length ?? 0), page?.total ?? 0);

  return (
    <section aria-labelledby="approval-review-heading" className="space-y-4 border-t border-[#e6eaf0] pt-4 dark:border-[#272a30]">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h3 id="approval-review-heading" className="text-sm font-semibold text-[#0d253d] dark:text-[#f7f8f8]">Review source rows</h3>
          <p className="mt-1 max-w-3xl text-[11px] leading-5 text-[#526176] dark:text-[#a5acb8]">
            Decisions are saved with reviewer and timestamp against the source row. They do not create or change active timetable configuration.
          </p>
        </div>
          <div className="text-right text-[10px] tabular-nums text-[#64748d] dark:text-[#9299a6]">
            <p>Batch {batchId} · {page?.total ?? '…'} rows in this view</p>
            {page?.decision_summary && <p className="mt-0.5">Pending {page.decision_summary.pending} · Approved {page.decision_summary.approved} · Rejected {page.decision_summary.rejected} · Needs info {page.decision_summary.needs_info}</p>}
          </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_220px]">
        <label className="text-[11px] font-semibold text-[#526176] dark:text-[#a5acb8]">
          Source sheet
          <select value={worksheet} onChange={(event) => { setWorksheet(event.target.value); setOffset(0); }} className="mt-1 block min-h-9 w-full rounded-md border border-[#d8dee8] bg-white px-2.5 text-xs text-[#20334c] dark:border-[#30333a] dark:bg-[#141516] dark:text-[#e5e7eb]">
            {REVIEWABLE_SHEETS.map((sheet) => <option key={sheet} value={sheet}>{sheet}</option>)}
          </select>
        </label>
        <label className="text-[11px] font-semibold text-[#526176] dark:text-[#a5acb8]">
          Decision state
          <select value={decisionFilter} onChange={(event) => { setDecisionFilter(event.target.value); setOffset(0); }} className="mt-1 block min-h-9 w-full rounded-md border border-[#d8dee8] bg-white px-2.5 text-xs text-[#20334c] dark:border-[#30333a] dark:bg-[#141516] dark:text-[#e5e7eb]">
            <option value="PENDING">Pending</option>
            <option value="APPROVED">Approved</option>
            <option value="REJECTED">Rejected</option>
            <option value="NEEDS_INFO">Needs information</option>
            <option value="ALL">All decisions</option>
          </select>
        </label>
      </div>

      {error && <div role="alert" className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200"><AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />{error}</div>}
      {notice && <div role="status" className="flex items-start gap-2 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-100"><Check className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />{notice}</div>}

      <div className="grid min-h-[300px] gap-3 lg:grid-cols-[minmax(240px,0.8fr)_minmax(0,1.2fr)]">
        <div className="overflow-hidden rounded-md border border-[#e3e8ee] dark:border-[#30333a]">
          <div className="flex min-h-10 items-center justify-between border-b border-[#e3e8ee] bg-[#f7f8fa] px-3 dark:border-[#30333a] dark:bg-[#17191c]">
            <span className="text-[11px] font-semibold text-[#20334c] dark:text-[#e5e7eb]">{worksheet}</span>
            {loading && <Loader2 className="h-3.5 w-3.5 animate-spin text-[#533afd]" aria-label="Loading review rows" />}
          </div>
          <ul className="max-h-[450px] divide-y divide-[#e8ebf0] overflow-y-auto dark:divide-[#25272b]">
            {(page?.records ?? []).map((record: ApprovalMappingReviewRecord) => (
              <li key={record.id}>
                <button type="button" onClick={() => setSelectedId(record.id)} aria-pressed={selectedId === record.id} className={`w-full px-3 py-2.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#533afd] ${selectedId === record.id ? 'bg-[#f1efff] dark:bg-[#211d37]' : 'hover:bg-[#f7f8fa] dark:hover:bg-[#17191c]'}`}>
                  <span className="flex items-center justify-between gap-2"><span className="text-xs font-semibold text-[#20334c] dark:text-[#e5e7eb]">Row {record.source_row}</span><span className="rounded-full bg-[#edf0f5] px-2 py-0.5 text-[10px] font-semibold text-[#526176] dark:bg-[#25272b] dark:text-[#b8bec8]">{record.decision ?? 'PENDING'}</span></span>
                  <span className="mt-1 block truncate text-[10px] text-[#64748d] dark:text-[#9299a6]">{record.record_key || Object.values(record.payload).filter((value) => value != null && String(value).trim()).slice(0, 3).map(displayValue).join(' · ')}</span>
                </button>
              </li>
            ))}
            {!loading && (page?.records.length ?? 0) === 0 && <li className="p-4 text-xs text-[#64748d] dark:text-[#9299a6]">No rows match this sheet and decision filter.</li>}
          </ul>
          <div className="flex items-center justify-between border-t border-[#e3e8ee] px-2 py-1.5 dark:border-[#30333a]">
            <span className="text-[10px] tabular-nums text-[#64748d] dark:text-[#9299a6]">{page && page.total ? `${offset + 1}–${pageEnd} of ${page.total}` : '0 rows'}</span>
            <div className="flex gap-1">
              <button type="button" aria-label="Previous review rows" disabled={offset <= 0 || loading} onClick={() => setOffset((value) => Math.max(0, value - PAGE_SIZE))} className="rounded p-1 text-[#526176] hover:bg-[#edf0f5] disabled:opacity-40 dark:text-[#b8bec8] dark:hover:bg-[#25272b]"><ChevronLeft className="h-4 w-4" /></button>
              <button type="button" aria-label="Next review rows" disabled={!page || offset + page.records.length >= page.total || loading} onClick={() => setOffset((value) => value + PAGE_SIZE)} className="rounded p-1 text-[#526176] hover:bg-[#edf0f5] disabled:opacity-40 dark:text-[#b8bec8] dark:hover:bg-[#25272b]"><ChevronRight className="h-4 w-4" /></button>
            </div>
          </div>
        </div>

        <div className="space-y-3 rounded-md border border-[#e3e8ee] p-3 dark:border-[#30333a]">
          {!selected ? <p className="py-6 text-center text-xs text-[#64748d] dark:text-[#9299a6]">Choose a row to review its source evidence.</p> : <>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div><h4 className="text-xs font-semibold text-[#20334c] dark:text-[#e5e7eb]">{selected.worksheet} · source row {selected.source_row}</h4><p className="mt-1 break-all font-mono text-[10px] text-[#64748d] dark:text-[#9299a6]">{selected.record_key || `Record ${selected.id}`}</p></div>
              {selected.reviewed_at && <span className="text-right text-[10px] text-[#64748d] dark:text-[#9299a6]">Reviewed by {selected.reviewed_by || 'unknown'}<br />{new Date(selected.reviewed_at).toLocaleString()}</span>}
            </div>
            <dl className="grid max-h-44 grid-cols-1 gap-x-3 gap-y-1.5 overflow-y-auto rounded-md bg-[#f7f8fa] p-2.5 text-[10px] dark:bg-[#17191c] sm:grid-cols-2">
              {Object.entries(selected.payload).map(([key, value]) => <div key={key} className="min-w-0"><dt className="truncate font-semibold text-[#64748d] dark:text-[#9299a6]">{key}</dt><dd className="break-words text-[#20334c] dark:text-[#e5e7eb]">{displayValue(value)}</dd></div>)}
            </dl>
            <div className="grid gap-2 sm:grid-cols-2">
              <label className="text-[10px] font-semibold text-[#526176] dark:text-[#a5acb8]">Decision<select value={decision} onChange={(event) => setDecision(event.target.value as ReviewActionDecision)} className="mt-1 block min-h-9 w-full rounded-md border border-[#d8dee8] bg-white px-2 text-xs dark:border-[#30333a] dark:bg-[#141516] dark:text-[#e5e7eb]"><option value="APPROVED">Approve with entered values</option><option value="REJECTED">Reject proposal</option><option value="NEEDS_INFO">Needs more information</option></select></label>
              <label className="text-[10px] font-semibold text-[#526176] dark:text-[#a5acb8]">Reason / approval reference<input value={reason} onChange={(event) => setReason(event.target.value)} maxLength={500} className="mt-1 block min-h-9 w-full rounded-md border border-[#d8dee8] bg-white px-2 text-xs dark:border-[#30333a] dark:bg-[#141516] dark:text-[#e5e7eb]" /></label>
            </div>
            {(selected.history?.length ?? 0) > 0 && <details className="rounded-md border border-[#e3e8ee] px-2.5 py-2 text-[10px] dark:border-[#30333a]"><summary className="cursor-pointer font-semibold text-[#526176] dark:text-[#b8bec8]">Previous review decisions ({selected.history?.length})</summary><ol className="mt-2 space-y-2">{selected.history?.map((entry, index) => <li key={`${entry.reviewed_at ?? 'history'}-${index}`} className="border-t border-[#e8ebf0] pt-2 dark:border-[#25272b]"><p className="font-semibold">{entry.decision} · {entry.reviewed_by || 'unknown reviewer'}</p><p className="mt-0.5">{entry.reviewed_at ? new Date(entry.reviewed_at).toLocaleString() : ''} · {entry.reason || 'No reason recorded'}</p>{entry.approved_values && <p className="mt-0.5 break-words">Values: {JSON.stringify(entry.approved_values)}</p>}</li>)}</ol></details>}
            {decision === 'APPROVED' && fields.length > 0 && <div className="grid gap-2 sm:grid-cols-2">{fields.map((field) => <label key={field.key} className="text-[10px] font-semibold text-[#526176] dark:text-[#a5acb8]">{field.label}<input type={field.type ?? 'text'} step={field.type === 'number' ? 1 : undefined} min={field.type === 'number' ? 0 : undefined} value={approvedValues[field.key] ?? ''} onChange={(event) => setApprovedValues((current) => ({ ...current, [field.key]: event.target.value }))} className="mt-1 block min-h-9 w-full rounded-md border border-[#d8dee8] bg-white px-2 text-xs dark:border-[#30333a] dark:bg-[#141516] dark:text-[#e5e7eb]" /></label>)}</div>}
            {selected.decision && selected.decision !== 'PENDING' && <label className="flex items-center gap-2 text-[10px] text-[#526176] dark:text-[#a5acb8]"><input type="checkbox" checked={revision} onChange={(event) => setRevision(event.target.checked)} />I am revising an existing decision</label>}
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#e8ebf0] pt-3 dark:border-[#25272b]">
              <p className="max-w-lg text-[10px] leading-4 text-[#64748d] dark:text-[#9299a6]">Saved decisions remain review evidence only. A separate validation and activation workflow is required before these values can drive scheduling.</p>
              <button type="button" onClick={saveDecision} disabled={busy || !reason.trim() || (['APPROVED', 'REJECTED'].includes(selected.decision ?? '') && !revision)} className="inline-flex min-h-9 items-center gap-2 rounded-md bg-[#533afd] px-3 py-2 text-xs font-semibold text-white hover:bg-[#442be0] disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2">{busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" /> : <Save className="h-3.5 w-3.5" aria-hidden="true" />}{busy ? 'Saving…' : 'Save review decision'}</button>
            </div>
          </>}
        </div>
      </div>
    </section>
  );
}
