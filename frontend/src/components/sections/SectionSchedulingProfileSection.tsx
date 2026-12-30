'use client';

import React, { useCallback, useState } from 'react';
import { ChevronDown, Plus, Save, Trash2 } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import type {
  AcademicRegulationMaster,
  CalendarShiftMaster,
  CampusMaster,
  ProgramMaster,
  SectionBatchMaster,
} from '@/lib/types';

type SectionProfile = {
  section_id: number;
  shift_code?: string | null;
  campus_id?: number | null;
  program_id?: number | null;
  regulation_id?: number | null;
};

export function SectionSchedulingProfileSection({
  sectionId,
  academicYearId,
}: {
  sectionId: number;
  academicYearId?: number | null;
}) {
  const [open, setOpen] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [batchBusy, setBatchBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [shifts, setShifts] = useState<CalendarShiftMaster[]>([]);
  const [campuses, setCampuses] = useState<CampusMaster[]>([]);
  const [programs, setPrograms] = useState<ProgramMaster[]>([]);
  const [regulations, setRegulations] = useState<AcademicRegulationMaster[]>([]);
  const [batches, setBatches] = useState<SectionBatchMaster[]>([]);

  const [shiftCode, setShiftCode] = useState('');
  const [campusId, setCampusId] = useState('');
  const [programId, setProgramId] = useState('');
  const [regulationId, setRegulationId] = useState('');
  const [newBatchName, setNewBatchName] = useState('');
  const [newBatchCount, setNewBatchCount] = useState('30');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [profilesRes, shiftsRes, campusesRes, programsRes, regsRes, batchesRes] = await Promise.all([
        timetableApi.getSectionProfiles(),
        timetableApi.getCalendarShifts(academicYearId ?? undefined),
        timetableApi.getCampuses(),
        timetableApi.getPrograms(),
        timetableApi.getRegulations(),
        timetableApi.getSectionBatches(),
      ]);
      const profiles = Array.isArray(profilesRes.data) ? (profilesRes.data as SectionProfile[]) : [];
      const current = profiles.find((p) => Number(p.section_id) === Number(sectionId));
      const allBatches = Array.isArray(batchesRes.data) ? batchesRes.data : [];
      const shiftRows = Array.isArray(shiftsRes.data) ? shiftsRes.data : [];
      const loadedShiftCodes = Array.from(new Set(shiftRows.map((s) => String(s.code || '').trim().toUpperCase()).filter(Boolean))).sort();
      setShifts(shiftRows);
      setCampuses(Array.isArray(campusesRes.data) ? campusesRes.data : []);
      setPrograms(Array.isArray(programsRes.data) ? programsRes.data : []);
      setRegulations(Array.isArray(regsRes.data) ? regsRes.data : []);
      setBatches(allBatches.filter((b) => Number(b.section_id) === Number(sectionId)));
      setShiftCode(current?.shift_code ? String(current.shift_code).toUpperCase() : (loadedShiftCodes.length === 1 ? loadedShiftCodes[0] : ''));
      setCampusId(current?.campus_id ? String(current.campus_id) : '');
      setProgramId(current?.program_id ? String(current.program_id) : '');
      setRegulationId(current?.regulation_id ? String(current.regulation_id) : '');
      setLoaded(true);
    } catch (err: unknown) {
      setError(formatApiError(err));
    } finally {
      setLoading(false);
    }
  }, [academicYearId, sectionId]);

  const shiftCodes = Array.from(new Set(shifts.map((s) => String(s.code || '').trim().toUpperCase()).filter(Boolean))).sort();
  const hasHierarchy = campuses.some((c) => c.is_active) || programs.some((p) => p.is_active) || regulations.some((r) => r.is_active) || Boolean(campusId || programId || regulationId);
  const applicableRegulations = regulations.filter((r) => (r.is_active || String(r.id) === regulationId) && (!r.program_id || !programId || String(r.program_id) === programId));

  const saveProfile = async () => {
    if (!shiftCode.trim()) {
      setError('Select an explicit calendar shift before saving.');
      return;
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      await timetableApi.upsertSectionProfile(sectionId, {
        section_id: sectionId,
        shift_code: shiftCode.trim().toUpperCase(),
        campus_id: campusId ? Number(campusId) : null,
        program_id: programId ? Number(programId) : null,
        regulation_id: regulationId ? Number(regulationId) : null,
      });
      setNotice('Section shift & profile saved.');
    } catch (err: unknown) {
      setError(formatApiError(err));
    } finally {
      setSaving(false);
    }
  };

  const addBatch = async () => {
    const trimmed = newBatchName.trim();
    const count = Number(newBatchCount);
    if (!trimmed || !Number.isFinite(count) || count < 1 || batchBusy) return;
    setBatchBusy(true);
    setError(null);
    setNotice(null);
    try {
      await timetableApi.createSectionBatch({ section_id: sectionId, batch_name: trimmed, student_count: count });
      setNewBatchName('');
      await load();
      setNotice(`Added lab batch ${trimmed}.`);
    } catch (err: unknown) {
      setError(formatApiError(err));
    } finally {
      setBatchBusy(false);
    }
  };

  const removeBatch = async (batch: SectionBatchMaster) => {
    if (batchBusy) return;
    setBatchBusy(true);
    setError(null);
    try {
      await timetableApi.deleteSectionBatch(batch.id);
      await load();
    } catch (err: unknown) {
      setError(formatApiError(err));
    } finally {
      setBatchBusy(false);
    }
  };

  return (
    <details
      className="mt-4 rounded-xl border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516]"
      onToggle={(e) => {
        const nextOpen = (e.currentTarget as HTMLDetailsElement).open;
        setOpen(nextOpen);
        if (nextOpen && !loaded && !loading) void load();
      }}
    >
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-4 py-3 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
        <span>Shift, lab sub-batches &amp; campus profile (optional)</span>
        <ChevronDown className={`h-4 w-4 text-[#475569] dark:text-[#8a8f98] transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
      </summary>
      <div className="space-y-4 border-t border-[#e3e8ee] dark:border-[#23252a] px-4 py-3 text-xs">
        {error && <p role="alert" className="text-red-700 dark:text-red-300 font-medium">{error}</p>}
        {notice && <p role="status" className="text-emerald-700 dark:text-emerald-300 font-medium">{notice}</p>}
        {loading ? (
          <p role="status" className="text-[#475569] dark:text-[#8a8f98]">Loading section scheduling profile…</p>
        ) : loaded ? (
          <>
            {(shiftCodes.length > 0 || hasHierarchy) ? (
              <div className="space-y-2.5">
                <div className="grid gap-2.5 sm:grid-cols-2">
                  {shiftCodes.length > 0 && (
                    <label className="block space-y-1 font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
                      <span>Shift</span>
                      <select
                        value={shiftCode}
                        onChange={(e) => setShiftCode(e.target.value)}
                        className="w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2.5 py-2 text-xs font-normal"
                      >
                        {!shiftCode && <option value="">Select shift…</option>}
                        {shiftCodes.map((code) => <option key={code} value={code}>{code}</option>)}
                      </select>
                    </label>
                  )}
                  {hasHierarchy && (
                    <>
                      <label className="block space-y-1 font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
                        <span>Campus (metadata)</span>
                        <select
                          value={campusId}
                          onChange={(e) => setCampusId(e.target.value)}
                          className="w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2.5 py-2 text-xs font-normal"
                        >
                          <option value="">Default / none</option>
                          {campuses.filter((c) => c.is_active || String(c.id) === campusId).map((c) => (
                            <option key={c.id} value={c.id}>{c.code} · {c.name}</option>
                          ))}
                        </select>
                      </label>
                      <label className="block space-y-1 font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
                        <span>Program (metadata)</span>
                        <select
                          value={programId}
                          onChange={(e) => { setProgramId(e.target.value); setRegulationId(''); }}
                          className="w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2.5 py-2 text-xs font-normal"
                        >
                          <option value="">Default / none</option>
                          {programs.filter((p) => p.is_active || String(p.id) === programId).map((p) => (
                            <option key={p.id} value={p.id}>{p.code} · {p.name}</option>
                          ))}
                        </select>
                      </label>
                      <label className="block space-y-1 font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
                        <span>Regulation</span>
                        <select
                          value={regulationId}
                          onChange={(e) => setRegulationId(e.target.value)}
                          className="w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2.5 py-2 text-xs font-normal"
                        >
                          <option value="">Default / none</option>
                          {applicableRegulations.map((r) => (
                            <option key={r.id} value={r.id}>{r.code} · {r.name}</option>
                          ))}
                        </select>
                      </label>
                    </>
                  )}
                </div>
                <div className="flex justify-end">
                  <button type="button" onClick={() => void saveProfile()} disabled={saving} className="it-button !min-h-8 text-xs">
                    <Save className="h-3.5 w-3.5" aria-hidden="true" />
                    {saving ? 'Saving…' : 'Save section profile'}
                  </button>
                </div>
              </div>
            ) : (
              <p className="text-[11px] text-[#475569] dark:text-[#8a8f98]">
                Single-shift, single-campus setup detected — this section automatically uses the default <strong>{shiftCode}</strong> shift.
              </p>
            )}

            <div className="space-y-2 border-t border-[#e3e8ee] dark:border-[#23252a] pt-3">
              <p className="font-semibold text-[#0d253d] dark:text-[#f7f8f8]">Lab sub-batches ({batches.length})</p>
              {batches.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {batches.map((b) => (
                    <span key={b.id} className="inline-flex items-center gap-1.5 rounded-full border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2.5 py-1 text-[11px] font-medium">
                      <span>{b.batch_name} · {b.student_count}</span>
                      <button
                        type="button"
                        disabled={batchBusy}
                        aria-label={`Delete batch ${b.batch_name}`}
                        onClick={() => void removeBatch(b)}
                        className="text-red-600 dark:text-red-400 hover:opacity-80 cursor-pointer"
                      >
                        <Trash2 className="h-3 w-3" aria-hidden="true" />
                      </button>
                    </span>
                  ))}
                </div>
              )}
              <div className="flex flex-wrap items-end gap-2">
                <label className="space-y-1 font-medium text-[#0d253d] dark:text-[#f7f8f8]">
                  <span>Batch name</span>
                  <input
                    type="text"
                    value={newBatchName}
                    onChange={(e) => setNewBatchName(e.target.value)}
                    placeholder="B1"
                    className="w-24 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2.5 py-1.5 text-xs"
                  />
                </label>
                <label className="space-y-1 font-medium text-[#0d253d] dark:text-[#f7f8f8]">
                  <span>Students</span>
                  <input
                    type="number"
                    min={1}
                    value={newBatchCount}
                    onChange={(e) => setNewBatchCount(e.target.value)}
                    className="w-24 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2.5 py-1.5 text-xs"
                  />
                </label>
                <button
                  type="button"
                  disabled={batchBusy || !newBatchName.trim()}
                  onClick={() => void addBatch()}
                  className="it-button !min-h-8 text-xs"
                >
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  Add batch
                </button>
              </div>
            </div>
          </>
        ) : (
          <button type="button" onClick={() => void load()} className="it-button !min-h-8 text-xs">Retry loading profile</button>
        )}
      </div>
    </details>
  );
}
