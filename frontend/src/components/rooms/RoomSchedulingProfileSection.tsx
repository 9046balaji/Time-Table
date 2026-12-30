'use client';

import React, { useCallback, useState } from 'react';
import { ChevronDown, Save } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import type { BuildingMaster, CalendarShiftMaster, CampusMaster } from '@/lib/types';

type RoomProfile = {
  room_id: number;
  allowed_shift_codes?: string[] | null;
  campus_id?: number | null;
  building_id?: number | null;
  equipment_tags?: string[] | null;
  is_ada_accessible?: boolean;
};

export function RoomSchedulingProfileSection({ roomId }: { roomId: number }) {
  const [open, setOpen] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [showMeta, setShowMeta] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [shifts, setShifts] = useState<CalendarShiftMaster[]>([]);
  const [campuses, setCampuses] = useState<CampusMaster[]>([]);
  const [buildings, setBuildings] = useState<BuildingMaster[]>([]);
  const [equipmentTags, setEquipmentTags] = useState('');
  const [allowsAllShifts, setAllowsAllShifts] = useState(true);
  const [shiftCodes, setShiftCodes] = useState<string[]>([]);
  const [campusId, setCampusId] = useState('');
  const [buildingId, setBuildingId] = useState('');
  const [adaAccessible, setAdaAccessible] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [profilesRes, shiftsRes, campusesRes, buildingsRes] = await Promise.all([
        timetableApi.getRoomProfiles(),
        timetableApi.getCalendarShifts(),
        timetableApi.getCampuses(),
        timetableApi.getBuildings(),
      ]);
      const profiles = Array.isArray(profilesRes.data) ? (profilesRes.data as RoomProfile[]) : [];
      const current = profiles.find((p) => Number(p.room_id) === Number(roomId));
      setShifts(Array.isArray(shiftsRes.data) ? shiftsRes.data : []);
      setCampuses(Array.isArray(campusesRes.data) ? campusesRes.data : []);
      setBuildings(Array.isArray(buildingsRes.data) ? buildingsRes.data : []);
      setEquipmentTags((current?.equipment_tags || []).join(', '));
      const allowed = current?.allowed_shift_codes;
      if (allowed?.length) {
        setAllowsAllShifts(false);
        setShiftCodes(allowed.map((c) => String(c).trim().toUpperCase()).filter(Boolean));
      } else {
        setAllowsAllShifts(true);
        setShiftCodes([]);
      }
      setCampusId(current?.campus_id ? String(current.campus_id) : '');
      setBuildingId(current?.building_id ? String(current.building_id) : '');
      setAdaAccessible(current?.is_ada_accessible ?? true);
      if (current?.campus_id || current?.building_id || current?.is_ada_accessible === false) setShowMeta(true);
      setLoaded(true);
    } catch (err: unknown) {
      setError(formatApiError(err));
    } finally {
      setLoading(false);
    }
  }, [roomId]);

  const shiftChoices = Array.from(
    new Set([
      ...shifts.map((s) => String(s.code || '').trim().toUpperCase()).filter(Boolean),
      ...shiftCodes,
    ]),
  ).sort();
  const hasMultipleShifts = shiftChoices.length > 1;
  const hasCampuses = campuses.some((c) => c.is_active) || Boolean(campusId);

  const save = async () => {
    if (!allowsAllShifts && shiftCodes.length === 0) {
      setError('Select at least one shift, or allow this venue on all shifts.');
      return;
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      await timetableApi.upsertRoomProfile(roomId, {
        room_id: roomId,
        campus_id: campusId ? Number(campusId) : null,
        building_id: buildingId ? Number(buildingId) : null,
        equipment_tags: equipmentTags.split(',').map((t) => t.trim()).filter(Boolean),
        is_ada_accessible: adaAccessible,
        allowed_shift_codes: allowsAllShifts ? null : shiftCodes,
      });
      setNotice('Room scheduling rules saved.');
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
        <span>Equipment tags &amp; shift access (optional)</span>
        <ChevronDown className={`h-4 w-4 text-[#475569] dark:text-[#8a8f98] transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
      </summary>
      <div className="space-y-3 border-t border-[#e3e8ee] dark:border-[#23252a] px-4 py-3 text-xs">
        {error && <p role="alert" className="text-red-700 dark:text-red-300 font-medium">{error}</p>}
        {notice && <p role="status" className="text-emerald-700 dark:text-emerald-300 font-medium">{notice}</p>}
        {loading ? (
          <p role="status" className="text-[#475569] dark:text-[#8a8f98]">Loading room scheduling rules…</p>
        ) : loaded ? (
          <>
            <label className="block space-y-1 font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
              <span>Equipment tags</span>
              <input
                type="text"
                value={equipmentTags}
                onChange={(e) => setEquipmentTags(e.target.value)}
                placeholder="e.g. FPGA, GPU, PROJECTOR"
                className="w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-3 py-2 text-xs font-normal"
              />
              <span className="block text-[11px] font-normal text-[#475569] dark:text-[#8a8f98]">
                Comma-separated tags matched against course requirements by the solver.
              </span>
            </label>

            {hasMultipleShifts ? (
              <div className="space-y-2">
                <label className="flex items-center gap-2 font-medium text-[#0d253d] dark:text-[#f7f8f8]">
                  <input
                    type="checkbox"
                    checked={allowsAllShifts}
                    onChange={(e) => { setAllowsAllShifts(e.target.checked); if (e.target.checked) setShiftCodes([]); }}
                  />
                  Available on all registered shifts
                </label>
                {!allowsAllShifts && (
                  <div className="flex flex-wrap gap-3 pl-5">
                    {shiftChoices.map((code) => (
                      <label key={code} className="flex items-center gap-1.5 text-[#0d253d] dark:text-[#f7f8f8]">
                        <input
                          type="checkbox"
                          checked={shiftCodes.includes(code)}
                          onChange={() => setShiftCodes((prev) => prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code].sort())}
                        />
                        {code}
                      </label>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <p className="text-[11px] text-[#475569] dark:text-[#8a8f98]">
                This institution has one shift — this venue is automatically available across it.
              </p>
            )}

            {(hasCampuses || showMeta) ? (
              <div className="grid gap-2.5 sm:grid-cols-2 border-t border-[#e3e8ee] dark:border-[#23252a] pt-2.5">
                {hasCampuses && (
                  <>
                    <label className="block space-y-1 font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
                      <span>Campus (metadata)</span>
                      <select
                        value={campusId}
                        onChange={(e) => { setCampusId(e.target.value); setBuildingId(''); }}
                        className="w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2.5 py-2 text-xs font-normal"
                      >
                        <option value="">No campus assigned</option>
                        {campuses.filter((c) => c.is_active || String(c.id) === campusId).map((c) => (
                          <option key={c.id} value={c.id}>{c.code} · {c.name}</option>
                        ))}
                      </select>
                    </label>
                    <label className="block space-y-1 font-semibold text-[#0d253d] dark:text-[#f7f8f8]">
                      <span>Building (metadata)</span>
                      <select
                        value={buildingId}
                        disabled={!campusId}
                        onChange={(e) => setBuildingId(e.target.value)}
                        className="w-full rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] px-2.5 py-2 text-xs font-normal disabled:opacity-50"
                      >
                        <option value="">No building assigned</option>
                        {buildings.filter((b) => (b.is_active || String(b.id) === buildingId) && String(b.campus_id) === campusId).map((b) => (
                          <option key={b.id} value={b.id}>{b.code} · {b.name}</option>
                        ))}
                      </select>
                    </label>
                  </>
                )}
                <label className="flex items-center gap-2 font-medium text-[#0d253d] dark:text-[#f7f8f8] sm:col-span-2">
                  <input type="checkbox" checked={adaAccessible} onChange={(e) => setAdaAccessible(e.target.checked)} />
                  ADA accessible (metadata only — not yet enforced by solver)
                </label>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setShowMeta(true)}
                className="text-[11px] font-semibold text-[#533afd] dark:text-indigo-300 hover:underline cursor-pointer"
              >
                + Show optional accessibility metadata
              </button>
            )}

            <div className="flex justify-end pt-1">
              <button type="button" onClick={() => void save()} disabled={saving} className="it-button !min-h-8 text-xs">
                <Save className="h-3.5 w-3.5" aria-hidden="true" />
                {saving ? 'Saving…' : 'Save room rules'}
              </button>
            </div>
          </>
        ) : (
          <button type="button" onClick={() => void load()} className="it-button !min-h-8 text-xs">Retry loading rules</button>
        )}
      </div>
    </details>
  );
}
