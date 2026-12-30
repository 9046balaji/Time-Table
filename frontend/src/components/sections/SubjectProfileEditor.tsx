'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { RefreshCw, Save } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { confirmDiscardMasterChanges, useUnsavedMasterChanges } from '@/hooks/useDirtyForm';
import { Subject } from '@/lib/types';

type DeliveryModality = 'THEORY' | 'LABORATORY' | 'INTEGRATED_THEORY_LAB' | 'PROJECT_CAPSTONE' | 'SEMINAR' | 'SELF_LEARNING';
type SubjectProfile = { subject_id: number; delivery_modality: DeliveryModality; required_equipment_tags: string[]; lab_batch_required: boolean };
const modalities: DeliveryModality[] = ['THEORY', 'LABORATORY', 'INTEGRATED_THEORY_LAB', 'PROJECT_CAPSTONE', 'SEMINAR', 'SELF_LEARNING'];

export function SubjectProfileEditor({ subjectList }: { subjectList: Subject[] }) {
  const [profiles, setProfiles] = useState<SubjectProfile[]>([]);
  const [subjectId, setSubjectId] = useState<number | ''>(subjectList[0]?.id ?? '');
  const [modality, setModality] = useState<DeliveryModality>('THEORY');
  const [equipmentTags, setEquipmentTags] = useState('');
  const [labBatchRequired, setLabBatchRequired] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [profilesReady, setProfilesReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [subjectSearch, setSubjectSearch] = useState('');

  useUnsavedMasterChanges(dirty);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await timetableApi.getSubjectProfiles();
      if (!Array.isArray(response.data)) throw new Error('The server returned an invalid subject profile list.');
      setProfiles(response.data as SubjectProfile[]);
      setProfilesReady(true);
    } catch (err: unknown) {
      setError(formatApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!subjectId) return;
    const profile = profiles.find((entry) => Number(entry.subject_id) === Number(subjectId));
    setModality(profile?.delivery_modality ?? 'THEORY');
    setEquipmentTags(profile?.required_equipment_tags?.join(', ') ?? '');
    setLabBatchRequired(profile?.lab_batch_required ?? false);
  }, [subjectId, profiles]);

  const selectedSubject = useMemo(() => subjectList.find((subject) => subject.id === Number(subjectId)), [subjectId, subjectList]);
  const filteredSubjects = useMemo(() => {
    const q = subjectSearch.trim().toLowerCase();
    if (!q) return subjectList;
    const matches = subjectList.filter((s) => `${s.code} ${s.full_name}`.toLowerCase().includes(q));
    return selectedSubject && !matches.some((s) => s.id === selectedSubject.id) ? [selectedSubject, ...matches] : matches;
  }, [subjectList, subjectSearch, selectedSubject]);

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!subjectId || busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await timetableApi.upsertSubjectProfile(Number(subjectId), {
        subject_id: Number(subjectId),
        delivery_modality: modality,
        required_equipment_tags: equipmentTags.split(',').map((tag) => tag.trim()).filter(Boolean),
        lab_batch_required: labBatchRequired,
      });
      setDirty(false);
      await refresh();
      setNotice('Subject delivery profile saved.');
    } catch (err: unknown) {
      setError(formatApiError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="space-y-3" aria-label="Subject delivery profiles">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="it-note m-0">Set delivery requirements used by timetable generation, including equipment needs and whether a laboratory subject must be split into batches.</p>
        {profilesReady && <span className="it-badge tabular-nums">{profiles.length} configured</span>}
      </div>
      {error && <div role="alert" className="it-notice it-notice-error">{error}</div>}
      {notice && <div role="status" className="it-notice it-notice-success">{notice}</div>}
      {loading && !profilesReady && <p role="status" className="it-empty">Loading subject delivery profiles…</p>}
      {!loading && !profilesReady && error && <button type="button" className="it-button" onClick={() => void refresh()}>Retry loading profiles</button>}
      {subjectList.length === 0 ? <p className="it-note">Add subjects before configuring delivery profiles.</p> : profilesReady && (
        <form onSubmit={save} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {subjectList.length > 8 && (
            <label className="it-field sm:col-span-2 max-w-sm">Search subjects
              <input type="search" aria-label="Search subject profile" placeholder="Filter code or course name…" value={subjectSearch} onChange={(e) => setSubjectSearch(e.target.value)} />
            </label>
          )}
          <label className="it-field">Subject ({filteredSubjects.length} of {subjectList.length})
            <select aria-label="Subject" disabled={busy || loading} value={subjectId} onChange={(event) => {
              if (!confirmDiscardMasterChanges()) return;
              setDirty(false);
              setSubjectId(Number(event.target.value));
            }}>
              {filteredSubjects.map((subject) => <option key={subject.id} value={subject.id}>{subject.code} · {subject.full_name}</option>)}
            </select>
          </label>
          <label className="it-field">Delivery modality
            <select disabled={busy || loading} value={modality} onChange={(event) => { setModality(event.target.value as DeliveryModality); setDirty(true); }}>
              {modalities.map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}
            </select>
          </label>
          <label className="it-field sm:col-span-2">Required room/equipment tags
            <input disabled={busy || loading} value={equipmentTags} onChange={(event) => { setEquipmentTags(event.target.value); setDirty(true); }} placeholder="e.g. FPGA, GPU, CHEMISTRY_LAB" />
            <span className="it-note">Comma-separated tags; room matching must use the same tags.</span>
          </label>
          <label className="flex items-center gap-2 text-sm sm:col-span-2">
            <input type="checkbox" disabled={busy || loading} checked={labBatchRequired} onChange={(event) => { setLabBatchRequired(event.target.checked); setDirty(true); }} />
            Laboratory delivery requires section batches
          </label>
          <div className="flex flex-wrap gap-2 sm:col-span-2">
            <button type="submit" disabled={busy || loading || !selectedSubject} className="it-button it-button-primary"><Save size={14} aria-hidden="true" />Save profile</button>
            <button type="button" disabled={busy} className="it-button" onClick={() => {
              if (!confirmDiscardMasterChanges()) return;
              setDirty(false);
              void refresh();
            }}><RefreshCw size={14} aria-hidden="true" />Reload profiles</button>
          </div>
        </form>
      )}
    </section>
  );
}
