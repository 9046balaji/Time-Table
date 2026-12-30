'use client';

import { CheckCircle2, RefreshCw, RotateCcw, Search, ShieldCheck, X } from 'lucide-react';
import { confirmDiscardMasterChanges, usePendingMasterMutation, useUnsavedMasterChanges } from '@/hooks/useDirtyForm';
import { formatApiError } from '@/lib/api-errors';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { timetableApi } from '@/lib/api';
import { BulkMasterStateResult, MasterVersionedRecord } from '@/lib/types';
import { getSavedEnum, getSavedState, saveState } from '@/lib/persistence';

type Resource = 'rooms' | 'sections' | 'combined_cohorts';
type BulkSortKey = 'NAME_ASC' | 'NAME_DESC' | 'ACTIVE_FIRST' | 'INACTIVE_FIRST';
type BulkStatusFilter = 'ALL' | 'ACTIVE' | 'INACTIVE' | 'SELECTED';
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
  const [sortBy, setSortBy] = useState<BulkSortKey>('NAME_ASC');
  const [statusFilter, setStatusFilter] = useState<BulkStatusFilter>('ALL');
  const [showAllVersions, setShowAllVersions] = useState(false);
  const [prefsHydrated, setPrefsHydrated] = useState(false);

  useEffect(() => {
    setResource(getSavedEnum<Resource>('vfstr_configure_bulk_resource', ['rooms', 'sections', 'combined_cohorts'] as const, 'rooms'));
    setQuery(getSavedState('vfstr_configure_bulk_query', undefined, ''));
    setSortBy(getSavedEnum<BulkSortKey>('vfstr_configure_bulk_sort', ['NAME_ASC', 'NAME_DESC', 'ACTIVE_FIRST', 'INACTIVE_FIRST'] as const, 'NAME_ASC'));
    setStatusFilter(getSavedEnum<BulkStatusFilter>('vfstr_configure_bulk_status_filter', ['ALL', 'ACTIVE', 'INACTIVE', 'SELECTED'] as const, 'ALL'));
    setPrefsHydrated(true);
  }, []);

  useEffect(() => {
    if (!prefsHydrated) return;
    saveState('vfstr_configure_bulk_resource', resource);
    saveState('vfstr_configure_bulk_query', query);
    saveState('vfstr_configure_bulk_sort', sortBy);
    saveState('vfstr_configure_bulk_status_filter', statusFilter);
  }, [prefsHydrated, resource, query, sortBy, statusFilter]);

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
    setBusy(true); setError(null); setSelected([]); setPreview(null); setShowAllVersions(false);
    try {
      const data = kind === 'rooms'
        ? (await timetableApi.getRooms()).data
        : kind === 'sections'
          ? (await timetableApi.getConfiguredSections()).data
          : (await timetableApi.getCombinedCohorts()).data;
      if (generation !== requestGeneration.current) return;
      setRows(data.map((row) => ({
        id: row.id,
        updated_at: row.updated_at,
        label: 'primary_section_name' in row ? `${row.code} · ${row.primary_section_name}` : 'name' in row ? row.name : row.code,
        active: 'is_available' in row ? row.is_available ?? true : 'is_active' in row ? row.is_active ?? true : true,
      })));
    } catch (failure: unknown) {
      if (generation === requestGeneration.current) { setError(message(failure)); setRows([]); }
    } finally {
      if (generation === requestGeneration.current) setBusy(false);
    }
  };

  useEffect(() => {
    if (open && active) void load(resource);
    if (!active) { setSelected([]); setReason(''); setPreview(null); setShowAllVersions(false); }
  }, [open, resource, active]);

  const activeLabel = resource === 'rooms' ? 'Available' : 'Active';
  const inactiveLabel = resource === 'rooms' ? 'Unavailable' : 'Inactive';

  const chosen = useMemo(() => rows.filter((row) => selected.includes(row.id)), [rows, selected]);
  const counts = useMemo(() => ({
    all: rows.length,
    active: rows.filter((r) => r.active).length,
    inactive: rows.filter((r) => !r.active).length,
    selected: selected.length,
  }), [rows, selected]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return rows
      .filter((row) => !q || row.label.toLowerCase().includes(q))
      .filter((row) => {
        if (statusFilter === 'ACTIVE') return row.active;
        if (statusFilter === 'INACTIVE') return !row.active;
        if (statusFilter === 'SELECTED') return selected.includes(row.id);
        return true;
      })
      .slice()
      .sort((a, b) => {
        if (sortBy === 'NAME_DESC') return b.label.localeCompare(a.label, undefined, { numeric: true });
        if (sortBy === 'ACTIVE_FIRST') {
          if (a.active !== b.active) return a.active ? -1 : 1;
        }
        if (sortBy === 'INACTIVE_FIRST') {
          if (a.active !== b.active) return a.active ? 1 : -1;
        }
        return a.label.localeCompare(b.label, undefined, { numeric: true });
      });
  }, [rows, query, statusFilter, selected, sortBy]);

  const changingCount = value === null ? 0 : chosen.filter((row) => row.active !== value).length;
  const unchangedCount = value === null ? 0 : chosen.length - changingCount;

  const review = async () => {
    if (busy || !chosen.length || value === null) return;
    setBusy(true); setError(null); setShowAllVersions(false);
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
      const result = await timetableApi.bulkMasterState(
        resource,
        chosen.map((row) => ({ id: row.id, value, expected_updated_at: row.updated_at || '' })),
        reason.trim(),
      );
      setUndo(result.data);
      setReason('');
      setNotice(`Saved ${result.data.changed_count} record states. Undo is available in this editor while those records remain unchanged.`);
      await load(resource);
    } catch (failure: unknown) { setError(message(failure)); }
    finally { setBusy(false); }
  };

  const undoLast = async () => {
    if (busy || !undo) return;
    setBusy(true); setError(null);
    try {
      await timetableApi.bulkMasterState(undo.entity_type, undo.undo_changes, 'Undo the last availability batch');
      setUndo(null);
      setNotice('The last batch was undone.');
      await load(resource);
    } catch (failure: unknown) { setError(message(failure)); }
    finally { setBusy(false); }
  };

  const displayedVersions = preview ? (showAllVersions ? preview : preview.slice(0, 10)) : [];

  return (
    <section className="it-workspace it-panel it-content" aria-label="Bulk availability and activation">
      <div className="it-header">
        <div>
          <h3 className="it-heading !text-base">Bulk availability and activation</h3>
          <p className="it-description">Update multiple records together. Review the impact before applying changes.</p>
        </div>
        {!embedded && (
          <button type="button" disabled={busy} onClick={() => { if (confirmDiscardMasterChanges()) setOpen(!open); }} className="it-button">
            {open ? 'Close bulk editor' : 'Open bulk editor'}
          </button>
        )}
      </div>

      {open && (
        <>
          {error && <div role="alert" className="it-notice it-notice-error">{error}</div>}
          {notice && <div role="status" className="it-notice it-notice-success"><CheckCircle2 aria-hidden="true" /><span>{notice}</span></div>}
          <fieldset disabled={busy} className="border-0 p-0 m-0 min-w-0">
            <div className="it-bulk-grid">
              <div className="space-y-3">
                <span className="it-kicker block">1. Select records</span>
                <label className="it-field">
                  Record type
                  <select
                    value={resource}
                    onChange={(event) => {
                      if (!confirmDiscardMasterChanges()) return;
                      setResource(event.target.value as Resource);
                      setPreview(null);
                      setValue(null);
                      setReason('');
                      setQuery('');
                      setStatusFilter('ALL');
                    }}
                  >
                    <option value="rooms">Venue availability</option>
                    <option value="sections">Student section activation</option>
                    <option value="combined_cohorts">Combined cohort activation</option>
                  </select>
                </label>

                <div className="flex flex-wrap items-center gap-2">
                  <div className="relative flex-1 min-w-[180px]">
                    <Search size={13} aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--color-text-muted)]" />
                    <input
                      type="search"
                      aria-label="Search records"
                      placeholder="Search by name or code…"
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                      className="!h-9 !min-h-0 !py-0 !pl-8 !pr-7 text-xs"
                    />
                    {query && (
                      <button
                        type="button"
                        aria-label="Clear record search"
                        onClick={() => setQuery('')}
                        className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)]"
                      >
                        <X size={13} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                  <select
                    aria-label="Sort bulk records"
                    value={sortBy}
                    onChange={(e) => setSortBy(e.target.value as BulkSortKey)}
                    className="!w-auto !h-9 !min-h-0 !py-0 text-xs"
                  >
                    <option value="NAME_ASC">Sort: A–Z</option>
                    <option value="NAME_DESC">Sort: Z–A</option>
                    <option value="ACTIVE_FIRST">{activeLabel} first</option>
                    <option value="INACTIVE_FIRST">{inactiveLabel} first</option>
                  </select>
                </div>

                <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter bulk records by state">
                  {(
                    [
                      ['ALL', `All (${counts.all})`],
                      ['ACTIVE', `${activeLabel} (${counts.active})`],
                      ['INACTIVE', `${inactiveLabel} (${counts.inactive})`],
                      ['SELECTED', `Selected (${counts.selected})`],
                    ] as Array<[BulkStatusFilter, string]>
                  ).map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      aria-pressed={statusFilter === key}
                      onClick={() => setStatusFilter(key)}
                      className={`it-button !min-h-7 !px-2.5 !py-0 !rounded-full text-xs ${statusFilter === key ? 'it-button-primary' : ''}`}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                  <span className="it-record-meta m-0 tabular-nums">{selected.length} selected · {visible.length} shown</span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      className="it-button !min-h-8 !px-2.5 text-xs"
                      disabled={!visible.length}
                      onClick={() => { setSelected([...new Set([...selected, ...visible.map((row) => row.id)])]); setPreview(null); }}
                    >
                      Select shown
                    </button>
                    {(selected.length > 0 || query || statusFilter !== 'ALL') && (
                      <button
                        type="button"
                        className="it-button it-button-quiet !min-h-8 !px-2.5 text-xs"
                        onClick={() => { setSelected([]); setPreview(null); }}
                      >
                        Clear
                      </button>
                    )}
                  </div>
                </div>

                <div className="it-selection divide-y divide-[var(--color-border-subtle)] bg-[var(--color-surface)]">
                  {busy && rows.length === 0 ? (
                    <p role="status" className="it-note">Loading records…</p>
                  ) : error && rows.length === 0 ? (
                    <p className="it-note">Records are unavailable until the load succeeds. Retry to continue.</p>
                  ) : visible.length === 0 ? (
                    <p className="it-note">
                      {rows.length === 0 && !query.trim() && statusFilter === 'ALL'
                        ? 'No records are available for this record type.'
                        : 'No matching records. Try a different search.'}
                    </p>
                  ) : (
                    visible.map((row) => (
                      <label key={row.id} className="it-checkbox cursor-pointer py-1">
                        <input
                          type="checkbox"
                          checked={selected.includes(row.id)}
                          onChange={(event) => {
                            setSelected(event.target.checked ? [...selected, row.id] : selected.filter((id) => id !== row.id));
                            setPreview(null);
                          }}
                        />
                        <span className="flex-1 break-words">{row.label}</span>
                        <span className="it-badge">{row.active ? activeLabel : inactiveLabel}</span>
                      </label>
                    ))
                  )}
                </div>
              </div>

              <div className="it-bulk-controls">
                <span className="it-kicker block">2. Target state &amp; confirmation</span>
                <label className="it-field">
                  New state
                  <select
                    value={value === null ? '' : String(value)}
                    onChange={(event) => { setValue(event.target.value === '' ? null : event.target.value === 'true'); setPreview(null); }}
                  >
                    <option value="" disabled>Select a state</option>
                    <option value="false">{inactiveLabel}</option>
                    <option value="true">{activeLabel}</option>
                  </select>
                </label>
                <label className="it-field">
                  Reason for change
                  <textarea
                    required
                    maxLength={200}
                    rows={3}
                    placeholder="Explain why these records are changing…"
                    value={reason}
                    onChange={(event) => setReason(event.target.value)}
                  />
                </label>
                <p className="it-note m-0">The reason is saved in change history. Existing timetable entries are retained.</p>

                <button type="button" disabled={!chosen.length || value === null} onClick={() => void review()} className="it-button">
                  <ShieldCheck aria-hidden="true" />
                  {busy ? 'Working…' : `Review ${chosen.length} selected records`}
                </button>

                {preview !== null && (
                  <div className="it-preview !m-0 space-y-2.5" aria-live="polite">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <strong className="text-sm text-[var(--color-text-primary)]">Review this change</strong>
                      <span className="it-badge tabular-nums">
                        {chosen.length} → {value === null ? '—' : value ? activeLabel : inactiveLabel}
                      </span>
                    </div>
                    <p className="it-description m-0 text-xs tabular-nums">
                      <strong>{changingCount}</strong> changing · <strong>{unchangedCount}</strong> already {value ? activeLabel.toLowerCase() : inactiveLabel.toLowerCase()}
                    </p>
                    {chosen.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {chosen.slice(0, 8).map((item) => (
                          <span key={item.id} className="rounded-md border border-[var(--color-border)] bg-[var(--color-card)] px-2 py-0.5 text-[11px] font-medium text-[var(--color-text-primary)]">
                            {item.label}
                          </span>
                        ))}
                        {chosen.length > 8 && (
                          <span className="rounded-md border border-[var(--color-border)] bg-[var(--color-card)] px-2 py-0.5 text-[11px] text-[var(--color-text-muted)]">
                            +{chosen.length - 8} more
                          </span>
                        )}
                      </div>
                    )}
                    <div className="space-y-1.5 border-t border-[var(--color-border-subtle)] pt-2">
                      <p className="text-xs font-medium text-[var(--color-text-muted)] m-0">
                        Potentially affected timetable versions ({preview.length}):
                      </p>
                      {preview.length === 0 ? (
                        <p className="text-xs text-[var(--color-text-muted)] m-0">None recorded</p>
                      ) : (
                        <div className="flex flex-wrap items-center gap-1">
                          {displayedVersions.map((ver) => (
                            <span key={ver} className="rounded-full border border-[var(--color-border)] bg-[var(--color-card)] px-2 py-0.5 text-[11px] font-medium tabular-nums text-[var(--color-text-primary)]">
                              {ver}
                            </span>
                          ))}
                          {preview.length > 10 && (
                            <button
                              type="button"
                              onClick={() => setShowAllVersions((v) => !v)}
                              className="ml-1 text-[11px] font-semibold text-[var(--color-primary)] dark:text-indigo-300 hover:underline cursor-pointer"
                            >
                              {showAllVersions ? 'Show fewer' : `+${preview.length - 10} more`}
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                <button
                  type="button"
                  disabled={preview === null || value === null || !reason.trim() || !chosen.length || chosen.some((row) => !row.updated_at)}
                  onClick={() => void commit()}
                  className="it-button it-button-primary"
                >
                  <CheckCircle2 aria-hidden="true" />
                  Apply reviewed batch
                </button>
                {undo && (
                  <button type="button" onClick={() => void undoLast()} className="it-button">
                    <RotateCcw aria-hidden="true" />
                    Undo last batch
                  </button>
                )}
              </div>
            </div>
          </fieldset>
          <p className="it-note">Undo is available for the last batch in this session while those records remain unchanged.</p>
          {!rows.length && !busy && error && (
            <button type="button" onClick={() => void load(resource)} className="it-button mt-3">
              <RefreshCw aria-hidden="true" />
              Reload records
            </button>
          )}
        </>
      )}
    </section>
  );
}
