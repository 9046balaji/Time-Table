'use client';

import { CheckCircle2, RefreshCw, RotateCcw, ShieldCheck } from 'lucide-react';
import { confirmDiscardMasterChanges } from '@/hooks/useDirtyForm';
import { formatApiError } from "@/lib/api-errors";
import { usePendingMasterMutation } from "@/hooks/useDirtyForm";
import React, { useEffect, useRef, useState } from 'react';
import { useUnsavedMasterChanges } from '@/hooks/useDirtyForm';
import { timetableApi } from '@/lib/api';
import { BulkMasterStateResult, MasterVersionedRecord } from '@/lib/types';

type Resource = 'rooms' | 'sections' | 'combined_cohorts';
type Row = MasterVersionedRecord & { id: number; label: string; active: boolean };

function message(error: unknown): string {
  return formatApiError(error);
}

export function BulkMasterStateEditor({ embedded = false, active = true, onBusyChange }: { embedded?: boolean; active?: boolean; onBusyChange?: (busy: boolean) => void }) {
  const [open, setOpen] = useState(embedded);
  const [resource, setResource] = useState<Resource>('rooms');
  const [rows, setRows] = useState<Row[]>([]);
  const [selected, setSelected] = useState<number[]>([]);
  const [query, setQuery] = useState('');
  const [value, setValue] = useState<boolean | null>(null);
  const [reason, setReason] = useState('');
  const [preview, setPreview] = useState<string[] | null>(null);
  const [undo, setUndo] = useState<BulkMasterStateResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const requestGeneration = useRef(0);
  usePendingMasterMutation(busy);
  useUnsavedMasterChanges(active && open && (selected.length > 0 || Boolean(reason.trim())));
  useEffect(() => { onBusyChange?.(busy); }, [busy, onBusyChange]);
  const load = async (kind: Resource) => {
    const generation = ++requestGeneration.current;
    setBusy(true); setError(null); setSelected([]); setPreview(null);
    try {
      const data = kind === 'rooms' ? (await timetableApi.getRooms()).data : kind === 'sections' ? (await timetableApi.getConfiguredSections()).data : (await timetableApi.getCombinedCohorts()).data;
      if (generation !== requestGeneration.current) return;
      setRows(data.map((row) => ({ id: row.id, updated_at: row.updated_at, label: 'primary_section_name' in row ? `${row.code} · ${row.primary_section_name}` : 'name' in row ? row.name : row.code, active: 'is_available' in row ? row.is_available ?? true : 'is_active' in row ? row.is_active ?? true : true })));
    } catch (failure: unknown) { if (generation === requestGeneration.current) { setError(message(failure)); setRows([]); } }
    finally { if (generation === requestGeneration.current) setBusy(false); }
  };
  useEffect(() => {
    if (open && active) void load(resource);
    if (!active) { setSelected([]); setReason(''); setPreview(null); }
  }, [open, resource, active]);
  const chosen = rows.filter((row) => selected.includes(row.id));
  const visible = rows.filter((row) => row.label.toLowerCase().includes(query.toLowerCase()));
  const review = async () => {
    if (busy || !chosen.length || value === null) return;
    setBusy(true); setError(null);
    try {
      const results = await Promise.all(chosen.map((row) => timetableApi.getMasterImpact(resource, row.id)));
      setPreview([...new Set(results.flatMap((result) => result.data.affected_versions.map((version) => version.label)))]);
    } catch (failure: unknown) { setError(message(failure)); }
    finally { setBusy(false); }
  };
  const commit = async () => {
    if (busy || preview === null || value === null || !chosen.length || !reason.trim() || chosen.some((row) => !row.updated_at)) return;
    setBusy(true); setError(null);
    try {
      const result = await timetableApi.bulkMasterState(resource, chosen.map((row) => ({ id: row.id, value, expected_updated_at: row.updated_at || '' })), reason.trim());
      setUndo(result.data); setReason(''); setNotice(`Saved ${result.data.changed_count} record states. Undo is available in this editor while those records remain unchanged.`);
      await load(resource);
    } catch (failure: unknown) { setError(message(failure)); }
    finally { setBusy(false); }
  };
  const undoLast = async () => {
    if (busy || !undo) return;
    setBusy(true); setError(null);
    try {
      await timetableApi.bulkMasterState(undo.entity_type, undo.undo_changes, 'Undo the last availability batch');
      setUndo(null); setNotice('The last batch was undone.'); await load(resource);
    } catch (failure: unknown) { setError(message(failure)); }
    finally { setBusy(false); }
  };
  return <section className="it-workspace it-panel it-content" aria-label="Bulk availability and activation">
    <div className="it-header"><div><h3 className="it-heading !text-base">Bulk availability and activation</h3><p className="it-description">Update multiple records together. Review the impact before applying changes.</p></div>{!embedded && <button type="button" disabled={busy} onClick={() => { if (confirmDiscardMasterChanges()) setOpen(!open); }} className="it-button">{open ? 'Close bulk editor' : 'Open bulk editor'}</button>}</div>
    {open && <>
      {error && <div role="alert" className="it-notice it-notice-error">{error}</div>}{notice && <div role="status" className="it-notice it-notice-success"><CheckCircle2 aria-hidden="true" />{notice}</div>}
      <fieldset disabled={busy} className="border-0 p-0 m-0 min-w-0"><div className="it-bulk-grid"><div className="space-y-3">
        <span className="it-kicker block">1. Select records</span>
        <label className="it-field">Record type<select value={resource} onChange={(event) => { if (!confirmDiscardMasterChanges()) return; setResource(event.target.value as Resource); setPreview(null); setValue(null); setReason(''); setQuery(''); }}><option value="rooms">Venue availability</option><option value="sections">Student section activation</option><option value="combined_cohorts">Combined cohort activation</option></select></label>
        <label className="it-field">Search records<input type="search" placeholder="Search by name or code…" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1"><span className="it-record-meta m-0 tabular-nums">{selected.length} selected · {visible.length} shown</span><div className="flex items-center gap-1.5"><button type="button" className="it-button !min-h-8 !px-2.5 text-xs" disabled={!visible.length} onClick={() => { setSelected([...new Set([...selected, ...visible.map((row) => row.id)])]); setPreview(null); }}>Select shown</button>{selected.length > 0 && <button type="button" className="it-button it-button-quiet !min-h-8 !px-2.5 text-xs" onClick={() => { setSelected([]); setPreview(null); }}>Clear</button>}</div></div>
        <div className="it-selection divide-y divide-[var(--color-border-subtle)] bg-[var(--color-surface)]">{busy && rows.length === 0 ? <p role="status" className="it-note">Loading records…</p> : error && rows.length === 0 ? <p className="it-note">Records are unavailable until the load succeeds. Retry to continue.</p> : visible.length === 0 ? <p className="it-note">{rows.length === 0 && !query.trim() ? 'No records are available for this record type.' : 'No matching records. Try a different search.'}</p> : visible.map((row) => <label key={row.id} className="it-checkbox cursor-pointer py-1"><input type="checkbox" checked={selected.includes(row.id)} onChange={(event) => { setSelected(event.target.checked ? [...selected, row.id] : selected.filter((id) => id !== row.id)); setPreview(null); }} /><span className="flex-1 break-words">{row.label}</span><span className="it-badge">{row.active ? resource === 'rooms' ? 'Available' : 'Active' : resource === 'rooms' ? 'Unavailable' : 'Inactive'}</span></label>)}</div>
      </div><div className="it-bulk-controls"><span className="it-kicker block">2. Target state &amp; confirmation</span><label className="it-field">New state<select value={value === null ? '' : String(value)} onChange={(event) => { setValue(event.target.value === '' ? null : event.target.value === 'true'); setPreview(null); }}><option value="" disabled>Select a state</option><option value="false">{resource === 'rooms' ? 'Unavailable' : 'Inactive'}</option><option value="true">{resource === 'rooms' ? 'Available' : 'Active'}</option></select></label>
        <label className="it-field">Reason for change<textarea required maxLength={200} rows={3} placeholder="Explain why these records are changing…" value={reason} onChange={(event) => setReason(event.target.value)} /></label>
        <p className="it-note m-0">The reason is saved in change history. Existing timetable entries are retained.</p>
        <button type="button" disabled={!chosen.length || value === null} onClick={() => void review()} className="it-button"><ShieldCheck aria-hidden="true" />{busy ? 'Working…' : `Review ${chosen.length} selected records`}</button>
        {preview !== null && <div className="it-preview !m-0 space-y-1.5"><strong className="text-sm text-[var(--color-text-primary)]">Review this change</strong><p className="it-description m-0">{chosen.length} records will become {value === null ? 'a selected state' : value ? resource === 'rooms' ? 'available' : 'active' : resource === 'rooms' ? 'unavailable' : 'inactive'}.</p><p className="it-note m-0">Potentially affected timetable versions: <strong>{preview.length ? preview.join(', ') : 'none recorded'}</strong>.</p></div>}
        <button type="button" disabled={preview === null || value === null || !reason.trim() || !chosen.length || chosen.some((row) => !row.updated_at)} onClick={() => void commit()} className="it-button it-button-primary"><CheckCircle2 aria-hidden="true" />Apply reviewed batch</button>
        {undo && <button type="button" onClick={() => void undoLast()} className="it-button"><RotateCcw aria-hidden="true" />Undo last batch</button>}
      </div></div></fieldset>
      <p className="it-note">Undo is available for the last batch in this session while those records remain unchanged.</p>
      {!rows.length && !busy && error && <button type="button" onClick={() => void load(resource)} className="it-button mt-3"><RefreshCw aria-hidden="true" />Reload records</button>}
    </>}
  </section>;
}
