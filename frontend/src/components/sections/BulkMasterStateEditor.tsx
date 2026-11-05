'use client';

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

export function BulkMasterStateEditor() {
  const [open, setOpen] = useState(false);
  const [resource, setResource] = useState<Resource>('rooms');
  const [rows, setRows] = useState<Row[]>([]);
  const [selected, setSelected] = useState<number[]>([]);
  const [query, setQuery] = useState('');
  const [value, setValue] = useState(false);
  const [reason, setReason] = useState('');
  const [preview, setPreview] = useState<string[] | null>(null);
  const [undo, setUndo] = useState<BulkMasterStateResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const requestGeneration = useRef(0);
  usePendingMasterMutation(busy);
  useUnsavedMasterChanges(selected.length > 0 || Boolean(reason.trim()));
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
  useEffect(() => { if (open) void load(resource); }, [open, resource]);
  const chosen = rows.filter((row) => selected.includes(row.id));
  const visible = rows.filter((row) => row.label.toLowerCase().includes(query.toLowerCase()));
  const review = async () => {
    if (busy || !chosen.length) return;
    setBusy(true); setError(null);
    try {
      const results = await Promise.all(chosen.map((row) => timetableApi.getMasterImpact(resource, row.id)));
      setPreview([...new Set(results.flatMap((result) => result.data.affected_versions.map((version) => version.label)))]);
    } catch (failure: unknown) { setError(message(failure)); }
    finally { setBusy(false); }
  };
  const commit = async () => {
    if (busy || preview === null || !chosen.length || !reason.trim() || chosen.some((row) => !row.updated_at)) return;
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
  return <section className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
    <div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="font-semibold text-slate-900 dark:text-white">Bulk availability and activation</h3><p className="mt-1 text-sm text-slate-600 dark:text-slate-300">Review dependencies, apply one atomic batch, and undo the last batch if its records have not changed.</p></div><button type="button" disabled={busy} onClick={() => setOpen(!open)} className="min-h-10 rounded-lg border border-slate-300 px-3 text-sm font-semibold dark:border-slate-700">{open ? 'Close bulk editor' : 'Open bulk editor'}</button></div>
    {open && <div className="mt-4 space-y-3">
      {error && <p role="alert" className="text-sm text-red-700 dark:text-red-300">{error}</p>}{notice && <p role="status" className="text-sm text-slate-700 dark:text-slate-200">{notice}</p>}
      <fieldset disabled={busy} className="space-y-3"><div className="grid gap-3 sm:grid-cols-2"><label className="text-sm">Record type<select value={resource} onChange={(event) => { setResource(event.target.value as Resource); setPreview(null); }} className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900"><option value="rooms">Venue availability</option><option value="sections">Student section activation</option><option value="combined_cohorts">Combined cohort activation</option></select></label><label className="text-sm">Search records<input type="search" value={query} onChange={(event) => setQuery(event.target.value)} className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900" /></label></div>
      <div className="max-h-64 overflow-y-auto rounded-lg border border-slate-200 p-2 dark:border-slate-700">{visible.map((row) => <label key={row.id} className="flex min-h-10 items-center gap-3 px-2 text-sm"><input type="checkbox" checked={selected.includes(row.id)} onChange={(event) => { setSelected(event.target.checked ? [...selected, row.id] : selected.filter((id) => id !== row.id)); setPreview(null); }} />{row.label} · {row.active ? 'Active / available' : 'Inactive / unavailable'}</label>)}</div>
      <label className="block text-sm">New state<select value={String(value)} onChange={(event) => { setValue(event.target.value === 'true'); setPreview(null); }} className="ml-3 min-h-10 rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900"><option value="false">Inactive / unavailable</option><option value="true">Active / available</option></select></label>
      <label className="block text-sm">Reason for change<textarea required maxLength={200} value={reason} onChange={(event) => setReason(event.target.value)} className="mt-1 min-h-20 w-full rounded-lg border border-slate-300 bg-white p-3 dark:border-slate-700 dark:bg-slate-900" /></label>
      <div className="flex flex-wrap gap-2"><button type="button" disabled={!chosen.length} onClick={() => void review()} className="min-h-10 rounded-lg border border-slate-300 px-3 text-sm font-semibold disabled:opacity-40 dark:border-slate-700">Review {chosen.length} selected records</button><button type="button" disabled={preview === null || !reason.trim() || !chosen.length || chosen.some((row) => !row.updated_at)} onClick={() => void commit()} className="min-h-10 rounded-lg bg-blue-700 px-3 text-sm font-semibold text-white disabled:opacity-40">Apply reviewed batch</button>{undo && <button type="button" onClick={() => void undoLast()} className="min-h-10 rounded-lg border border-slate-300 px-3 text-sm font-semibold dark:border-slate-700">Undo last batch</button>}</div>
      </fieldset>
      {preview !== null && <p className="rounded-lg bg-slate-50 p-3 text-sm text-slate-700 dark:bg-slate-800 dark:text-slate-200">{chosen.length} records will become {value ? 'active / available' : 'inactive / unavailable'}. Potentially affected timetable versions: {preview.length ? preview.join(', ') : 'none recorded'}. Existing timetable entries are retained.</p>}
    </div>}
  </section>;
}
