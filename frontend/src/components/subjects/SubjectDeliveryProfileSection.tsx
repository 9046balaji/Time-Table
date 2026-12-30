'use client';

import React, { useCallback, useState } from 'react';
import { ChevronDown, Save } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';

type DeliveryModality = 'THEORY' | 'LABORATORY' | 'INTEGRATED_THEORY_LAB' | 'PROJECT_CAPSTONE' | 'SEMINAR' | 'SELF_LEARNING';
type SubjectProfile = {
  subject_id: number;
  delivery_modality: DeliveryModality;
  required_equipment_tags: string[];
  lab_batch_required: boolean;
};

const MODALITIES: DeliveryModality[] = ['THEORY', 'LABORATORY', 'INTEGRATED_THEORY_LAB', 'PROJECT_CAPSTONE', 'SEMINAR', 'SELF_LEARNING'];

export function SubjectDeliveryProfileSection({ subjectId }: { subjectId: number }) {
  const [open, setOpen] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [equipmentTags, setEquipmentTags] = useState('');
  const [labBatchRequired, setLabBatchRequired] = useState(false);
  const [modality, setModality] = useState<DeliveryModality>('THEORY');

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await timetableApi.getSubjectProfiles();
      const list = Array.isArray(response.data) ? (response.data as SubjectProfile[]) : [];
      const current = list.find((p) => Number(p.subject_id) === Number(subjectId));
      setEquipmentTags(current?.required_equipment_tags?.join(', ') || '');
      setLabBatchRequired(current?.lab_batch_required ?? false);
      setModality(current?.delivery_modality ?? 'THEORY');
      setLoaded(true);
    } catch (err: unknown) {
      setError(formatApiError(err));
    } finally {
      setLoading(false);
    }
  }, [subjectId]);

  const save = async () => {
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      await timetableApi.upsertSubjectProfile(subjectId, {
        subject_id: subjectId,
        delivery_modality: modality,
        required_equipment_tags: equipmentTags.split(',').map((t) => t.trim()).filter(Boolean),
        lab_batch_required: labBatchRequired,
      });
      setNotice('Course equipment & batch requirements saved.');
    } catch (err: unknown) {
      setError(formatApiError(err));
    } finally {
      setSaving(false);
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
        <span>Equipment tags &amp; lab batch rules (optional)</span>
        <ChevronDown className={`h-4 w-4 text-[#475569] dark:text-[#8a8f98] transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
      </summary>
      <div className="space-y-3 border-t border-[#e3e8ee] dark:border-[#23252a] px-4 py-3 text-xs">
        {error && <p role="alert" className="text-red-700 dark:text-red-300 font-medium">{error}</p>}
        {notice && <p role="status" className="text-emerald-700 dark:text-emerald-300 font-medium">{notice}</p>}
        {loading ? (
          <p role="status" className="text-[#475569] dark:text-[#8a8f98]">Loading delivery requirements…</p>
        ) : loaded ? (
          <>
            <label className="block space-y-1 font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
              <span>Required room equipment tags</span>
              <input
                type="text"
                value={equipmentTags}
                onChange={(e) => setEquipmentTags(e.target.value)}
                placeholder="e.g. FPGA, GPU, CHEMISTRY_LAB"
                className="w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-3 py-2 text-xs font-normal"
              />
            </label>
            <label className="flex items-center gap-2 font-medium text-[#0d253d] dark:text-[#f7f8f8]">
              <input type="checkbox" checked={labBatchRequired} onChange={(e) => setLabBatchRequired(e.target.checked)} />
              Laboratory sessions must split sections into sub-batches
            </label>
            <label className="block space-y-1 font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
              <span>Delivery modality (metadata only)</span>
              <select
                value={modality}
                onChange={(e) => setModality(e.target.value as DeliveryModality)}
                className="w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2.5 py-2 text-xs font-normal"
              >
                {MODALITIES.map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}
              </select>
            </label>
            <div className="flex justify-end pt-1">
              <button type="button" onClick={() => void save()} disabled={saving} className="it-button !min-h-8 text-xs">
                <Save className="h-3.5 w-3.5" aria-hidden="true" />
                {saving ? 'Saving…' : 'Save requirements'}
              </button>
            </div>
          </>
        ) : (
          <button type="button" onClick={() => void load()} className="it-button !min-h-8 text-xs">Retry loading requirements</button>
        )}
      </div>
    </details>
  );
}
