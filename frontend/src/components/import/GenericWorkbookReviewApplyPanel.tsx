'use client';

import React, { useEffect, useRef, useState } from 'react';
import { CheckCircle2, AlertTriangle, RefreshCw, ShieldCheck, Layers } from 'lucide-react';
import { timetableApi } from '@/lib/api';

type CanonicalEntity =
  | 'departments'
  | 'branches'
  | 'academic_years'
  | 'rooms'
  | 'faculty'
  | 'subjects'
  | 'sections'
  | 'section_subjects';

const ENTITY_REQUIRED_FIELDS: Record<CanonicalEntity, string[]> = {
  departments: ['code', 'name'],
  branches: ['code', 'name', 'department_code'],
  academic_years: ['year', 'semester'],
  rooms: ['code', 'room_type', 'capacity', 'block'],
  faculty: ['name', 'designation', 'relief_hours', 'max_hours_per_week', 'max_daily_classes'],
  subjects: ['code', 'name', 'lecture_hours', 'tutorial_hours', 'lab_hours', 'slot_type'],
  sections: ['name', 'label', 'branch_code', 'year_level', 'strength', 'academic_year_label'],
  section_subjects: ['section_name', 'subject_code', 'lecture_slots_needed', 'tutorial_slots_needed', 'lab_slots_needed'],
};

interface SheetPlanItem {
  worksheet: string;
  target_entity: CanonicalEntity;
  column_mapping: Record<string, string>;
}

interface BatchSnapshot {
  batch_id?: number;
  status?: string;
  review_status?: string;
  source_filename?: string;
  source_fingerprint?: string;
  mapping_revision?: number;
  approval_digest?: string;
  multi_sheet_mapping_revision?: number;
  multi_sheet_approval_digest?: string;
  multi_sheet_review_status?: string;
  excluded_worksheets?: string[];
  canonical_verified?: boolean;
  canonical_field_diff_count?: number;
  canonical_mismatches?: string[];
  counts?: Record<string, unknown>;
}

export function GenericWorkbookReviewApplyPanel() {
  const [mode, setMode] = useState<'single' | 'multi'>('single');
  const [batch, setBatch] = useState<BatchSnapshot | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [entity, setEntity] = useState<CanonicalEntity>('rooms');
  const [worksheet, setWorksheet] = useState('');
  const [fieldMap, setFieldMap] = useState<Record<string, string>>({});
  const [multiPlan, setMultiPlan] = useState<SheetPlanItem[]>([]);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const requestGenRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      requestGenRef.current += 1;
    };
  }, []);

  const loadLatest = async () => {
    const gen = ++requestGenRef.current;
    setLoading(true);
    setError(null);
    setStatusMessage(null);
    setBatch(null);
    setMultiPlan([]);
    setFieldMap({});
    setWorksheet('');
    try {
      const res = await timetableApi.getLatestGenericWorkbookEvidence();
      if (!mountedRef.current || requestGenRef.current !== gen) return;
      setBatch((res?.data ?? null) as BatchSnapshot | null);
    } catch (err) {
      if (!mountedRef.current || requestGenRef.current !== gen) return;
      setError(err instanceof Error ? err.message : 'Unable to load latest pending workbook batch.');
    } finally {
      if (mountedRef.current && requestGenRef.current === gen) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    void loadLatest();
  }, []);

  const requiredFields = ENTITY_REQUIRED_FIELDS[entity];
  const sheetOptions = batch?.counts ? Object.keys(batch.counts) : [];

  const handleReviewApproveSingle = async () => {
    if (!batch?.batch_id) return;
    setLoading(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await timetableApi.reviewGenericWorkbookMapping(batch.batch_id, {
        target_entity: entity,
        target_worksheet: worksheet.trim(),
        column_mapping: fieldMap,
        approved: true,
      });
      const updated = (res?.data ?? null) as BatchSnapshot | null;
      setBatch(updated);
      setStatusMessage(`Single-sheet mapping approved at revision ${updated?.mapping_revision ?? '—'}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Mapping approval failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleApplySingle = async () => {
    if (!batch?.batch_id || !batch.approval_digest || batch.mapping_revision == null) {
      setError('Approve a mapping revision first so the apply request is bound to its exact digest and revision.');
      return;
    }
    setLoading(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await timetableApi.applyGenericWorkbookBatch(batch.batch_id, {
        expected_approval_digest: batch.approval_digest,
        expected_mapping_revision: batch.mapping_revision,
      });
      const updated = (res?.data ?? null) as BatchSnapshot | null;
      setBatch(updated);
      if (updated?.status === 'COMMITTED_UNVERIFIED' || updated?.canonical_verified === false) {
        setError(`Applied but unverified (${updated.canonical_field_diff_count ?? 1} canonical mismatch(es)). Review before proceeding.`);
      } else {
        setStatusMessage(`Applied and canonically verified (status: ${updated?.status ?? 'RECONCILED'}).`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Workbook apply failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleAddSheetToPlan = () => {
    if (!worksheet.trim()) return;
    setMultiPlan((prev) => [
      ...prev.filter((item) => item.worksheet !== worksheet.trim()),
      { worksheet: worksheet.trim(), target_entity: entity, column_mapping: { ...fieldMap } },
    ]);
    setStatusMessage(`Added sheet "${worksheet.trim()}" (${entity}) to multi-sheet plan.`);
  };

  const handleReviewApproveMulti = async () => {
    if (!batch?.batch_id || multiPlan.length === 0) return;
    setLoading(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await timetableApi.reviewGenericWorkbookMultiSheetMapping(batch.batch_id, {
        sheets: multiPlan,
        approved: true,
      });
      const updated = (res?.data ?? null) as BatchSnapshot | null;
      setBatch(updated);
      setStatusMessage(`Multi-sheet plan approved at revision ${updated?.multi_sheet_mapping_revision ?? '—'}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Multi-sheet approval failed.');
    } finally {
      setLoading(false);
    }
  };

  const handleApplyMulti = async () => {
    if (!batch?.batch_id || !batch.multi_sheet_approval_digest || batch.multi_sheet_mapping_revision == null) {
      setError('Approve the multi-sheet plan first so the apply request is bound to its exact digest and revision.');
      return;
    }
    setLoading(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await timetableApi.applyGenericWorkbookMultiSheetBatch(batch.batch_id, {
        sheets: multiPlan,
        expected_approval_digest: batch.multi_sheet_approval_digest,
        expected_mapping_revision: batch.multi_sheet_mapping_revision,
        expected_source_fingerprint: batch.source_fingerprint,
      });
      const updated = (res?.data ?? null) as BatchSnapshot | null;
      setBatch(updated);
      if (updated?.status === 'COMMITTED_UNVERIFIED' || updated?.canonical_verified === false) {
        setError(`Multi-sheet applied but unverified (${updated.canonical_field_diff_count ?? 1} mismatch(es)).`);
      } else {
        const excluded = updated?.excluded_worksheets?.length ? ` (excluded: ${updated.excluded_worksheets.join(', ')})` : '';
        setStatusMessage(`Multi-sheet plan applied and canonically verified${excluded}.`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Multi-sheet apply failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-[#0d253d] dark:text-[#f7f8f8] flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-600" aria-hidden="true" />
            Canonical Master-Data Review &amp; Apply
          </h2>
          <p className="text-xs text-[#475569] dark:text-[#8a8f98]">
            Approve an exact single-sheet or multi-sheet mapping revision across the 8 supported entities before transactional apply with SQL Core readback.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-lg border border-[#e3e8ee] dark:border-[#23252a] p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setMode('single')}
              className={`px-2.5 py-1 rounded-md font-semibold cursor-pointer ${mode === 'single' ? 'bg-[#0d253d] text-white dark:bg-indigo-600' : 'text-[#475569] dark:text-[#cbd5e1]'}`}
            >
              Single Sheet
            </button>
            <button
              type="button"
              onClick={() => setMode('multi')}
              className={`px-2.5 py-1 rounded-md font-semibold cursor-pointer flex items-center gap-1 ${mode === 'multi' ? 'bg-[#0d253d] text-white dark:bg-indigo-600' : 'text-[#475569] dark:text-[#cbd5e1]'}`}
            >
              <Layers className="w-3 h-3" aria-hidden="true" />
              Multi-Sheet Plan
            </button>
          </div>
          <button
            type="button"
            onClick={() => void loadLatest()}
            disabled={loading}
            className="px-3 py-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold flex items-center gap-1.5 hover:bg-[#f6f9fc] dark:hover:bg-[#141516] cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
            Refresh Batch
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-xs text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}
      {statusMessage && (
        <div role="status" className="rounded-lg border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{statusMessage}</span>
        </div>
      )}

      {!batch ? (
        <p className="text-xs text-[#475569] dark:text-[#8a8f98]">
          {loading ? 'Loading latest pending workbook evidence…' : 'No pending workbook evidence batch found for the active institution.'}
        </p>
      ) : (
        <div className="space-y-3 border-t border-[#e3e8ee] dark:border-[#23252a] pt-3">
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 text-xs">
            <div className="p-2 rounded-lg bg-[#f6f9fc] dark:bg-[#141516]">
              <span className="text-[10px] uppercase text-[#475569] dark:text-[#cbd5e1] block">Batch / File</span>
              <span className="font-semibold">#{batch.batch_id} · {batch.source_filename || 'workbook'}</span>
            </div>
            <div className="p-2 rounded-lg bg-[#f6f9fc] dark:bg-[#141516]">
              <span className="text-[10px] uppercase text-[#475569] dark:text-[#cbd5e1] block">Status</span>
              <span className="font-semibold">{batch.status || 'IMPORTED'}</span>
            </div>
            <div className="p-2 rounded-lg bg-[#f6f9fc] dark:bg-[#141516]">
              <span className="text-[10px] uppercase text-[#475569] dark:text-[#cbd5e1] block">Revision</span>
              <span className="font-semibold tabular-nums">
                {mode === 'multi' ? (batch.multi_sheet_mapping_revision ?? 'Unreviewed') : (batch.mapping_revision ?? 'Unreviewed')}
              </span>
            </div>
            <div className="p-2 rounded-lg bg-[#f6f9fc] dark:bg-[#141516]">
              <span className="text-[10px] uppercase text-[#475569] dark:text-[#cbd5e1] block">Approval Digest</span>
              <span className="font-mono text-[10px] truncate block">
                {mode === 'multi' ? (batch.multi_sheet_approval_digest || '—') : (batch.approval_digest || '—')}
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <label className="block font-medium">
              Target Canonical Entity
              <select
                value={entity}
                onChange={(e) => {
                  setEntity(e.target.value as CanonicalEntity);
                  setFieldMap({});
                }}
                className="mt-1 w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-transparent px-3 py-1.5"
              >
                {Object.keys(ENTITY_REQUIRED_FIELDS).map((k) => (
                  <option key={k} value={k}>{k}</option>
                ))}
              </select>
            </label>
            <label className="block font-medium">
              Worksheet Name
              <input
                type="text"
                list="generic-workbook-sheets"
                value={worksheet}
                onChange={(e) => setWorksheet(e.target.value)}
                placeholder="Select or enter worksheet name"
                className="mt-1 w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-transparent px-3 py-1.5"
              />
              <datalist id="generic-workbook-sheets">
                {sheetOptions.map((s) => <option key={s} value={s} />)}
              </datalist>
            </label>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
            {requiredFields.map((field) => (
              <label key={field} className="block">
                <span className="text-[11px] font-medium text-[#0d253d] dark:text-[#f7f8f8]">{field}</span>
                <input
                  type="text"
                  value={fieldMap[field] || ''}
                  onChange={(e) => setFieldMap((prev) => ({ ...prev, [field]: e.target.value }))}
                  placeholder="Header or col (e.g. A)"
                  className="mt-0.5 w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-transparent px-2.5 py-1"
                />
              </label>
            ))}
          </div>

          {mode === 'single' ? (
            <div className="flex flex-wrap gap-2 pt-1">
              <button
                type="button"
                disabled={loading || !worksheet.trim()}
                onClick={() => void handleReviewApproveSingle()}
                className="px-3 py-1.5 rounded-lg bg-[#0d253d] dark:bg-indigo-600 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
              >
                Approve Mapping Revision
              </button>
              <button
                type="button"
                disabled={loading || !batch.approval_digest || batch.mapping_revision == null}
                onClick={() => void handleApplySingle()}
                className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
              >
                Apply Approved Revision
              </button>
            </div>
          ) : (
            <div className="space-y-2 pt-1">
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={loading || !worksheet.trim()}
                  onClick={handleAddSheetToPlan}
                  className="px-3 py-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold cursor-pointer disabled:opacity-50"
                >
                  Add Sheet to Plan
                </button>
                <button
                  type="button"
                  disabled={loading || multiPlan.length === 0}
                  onClick={() => void handleReviewApproveMulti()}
                  className="px-3 py-1.5 rounded-lg bg-[#0d253d] dark:bg-indigo-600 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
                >
                  Approve Multi-Sheet Plan ({multiPlan.length})
                </button>
                <button
                  type="button"
                  disabled={loading || !batch.multi_sheet_approval_digest || batch.multi_sheet_mapping_revision == null}
                  onClick={() => void handleApplyMulti()}
                  className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
                >
                  Apply Multi-Sheet Plan
                </button>
              </div>
              {multiPlan.length > 0 && (
                <ul className="text-[11px] space-y-1 text-[#475569] dark:text-[#8a8f98]">
                  {multiPlan.map((item) => (
                    <li key={item.worksheet} className="flex items-center justify-between gap-2 rounded border border-[#e3e8ee] dark:border-[#23252a] px-2 py-1">
                      <span><strong>{item.worksheet}</strong> → {item.target_entity}</span>
                      <button
                        type="button"
                        onClick={() => setMultiPlan((prev) => prev.filter((p) => p.worksheet !== item.worksheet))}
                        className="text-rose-600 font-semibold cursor-pointer"
                      >
                        Remove
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
