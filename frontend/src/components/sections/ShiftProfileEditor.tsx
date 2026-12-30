"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, Save } from "lucide-react";
import { formatApiError } from "@/lib/api-errors";
import { timetableApi } from "@/lib/api";
import type { BuildingMaster, CalendarShiftMaster, CampusMaster, Room, Section } from "@/lib/types";

type SectionProfile = {
  section_id: number;
  shift_code?: string | null;
  campus_id?: number | null;
  program_id?: number | null;
  regulation_id?: number | null;
};

type RoomProfile = {
  room_id: number;
  allowed_shift_codes?: string[] | null;
  campus_id?: number | null;
  building_id?: number | null;
  equipment_tags?: string[] | null;
  is_ada_accessible?: boolean;
};

interface ShiftProfileEditorProps {
  academicYearId: number | null;
  academicYearLabel: string;
  sectionList: Section[];
  roomList: Room[];
}

const normalizedCodes = (items: CalendarShiftMaster[]) =>
  Array.from(new Set(items.map((item) => String(item.code || "").trim().toUpperCase()).filter(Boolean))).sort();

export function ShiftProfileEditor({ academicYearId, academicYearLabel, sectionList, roomList }: ShiftProfileEditorProps) {
  const [sectionProfiles, setSectionProfiles] = useState<SectionProfile[]>([]);
  const [roomProfiles, setRoomProfiles] = useState<RoomProfile[]>([]);
  const [yearShifts, setYearShifts] = useState<CalendarShiftMaster[]>([]);
  const [allShifts, setAllShifts] = useState<CalendarShiftMaster[]>([]);
  const [campuses, setCampuses] = useState<CampusMaster[]>([]);
  const [buildings, setBuildings] = useState<BuildingMaster[]>([]);
  const [selectedSectionId, setSelectedSectionId] = useState<number | null>(null);
  const [selectedRoomId, setSelectedRoomId] = useState<number | null>(null);
  const [sectionShiftCode, setSectionShiftCode] = useState("");
  const [roomAllowsAllShifts, setRoomAllowsAllShifts] = useState(true);
  const [roomShiftCodes, setRoomShiftCodes] = useState<string[]>([]);
  const [roomCampusId, setRoomCampusId] = useState("");
  const [roomBuildingId, setRoomBuildingId] = useState("");
  const [roomEquipmentTags, setRoomEquipmentTags] = useState("");
  const [roomAdaAccessible, setRoomAdaAccessible] = useState(true);
  const [showOptionalRoomMeta, setShowOptionalRoomMeta] = useState(false);
  const [bulkSectionIds, setBulkSectionIds] = useState<number[]>([]);
  const [bulkShiftCode, setBulkShiftCode] = useState("");
  const [bulkUnassignedOnly, setBulkUnassignedOnly] = useState(false);
  const [savingBulk, setSavingBulk] = useState(false);
  const [loading, setLoading] = useState(true);
  const [savingSection, setSavingSection] = useState(false);
  const [savingRoom, setSavingRoom] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [sectionSearch, setSectionSearch] = useState("");
  const [roomSearch, setRoomSearch] = useState("");

  const scopedSections = useMemo(() => sectionList
    .filter((section) => section.is_active !== false)
    .filter((section) => academicYearId === null || section.academic_year_id === academicYearId)
    .slice()
    .sort((left, right) => left.name.localeCompare(right.name)), [academicYearId, sectionList]);
  const filteredSections = useMemo(() => {
    const q = sectionSearch.trim().toLowerCase();
    if (!q) return scopedSections;
    const matches = scopedSections.filter((s) => s.name.toLowerCase().includes(q));
    const current = scopedSections.find((s) => s.id === selectedSectionId);
    return current && !matches.some((s) => s.id === current.id) ? [current, ...matches] : matches;
  }, [scopedSections, sectionSearch, selectedSectionId]);
  const sortedRooms = useMemo(() => roomList
    .filter((room) => room.is_available !== false)
    .slice()
    .sort((left, right) => left.code.localeCompare(right.code)), [roomList]);
  const filteredRooms = useMemo(() => {
    const q = roomSearch.trim().toLowerCase();
    if (!q) return sortedRooms;
    const matches = sortedRooms.filter((r) => `${r.code} ${r.block ?? ""}`.toLowerCase().includes(q));
    const current = sortedRooms.find((r) => r.id === selectedRoomId);
    return current && !matches.some((r) => r.id === current.id) ? [current, ...matches] : matches;
  }, [sortedRooms, roomSearch, selectedRoomId]);
  const sectionShiftCodes = useMemo(() => normalizedCodes(yearShifts), [yearShifts]);
  // RoomProfile is shared across academic periods, so it must offer every
  // registered tenant shift rather than only the currently selected year.
  const roomShiftChoices = useMemo(() => {
    const current = roomProfiles.find((profile) => profile.room_id === selectedRoomId)?.allowed_shift_codes || [];
    return Array.from(new Set([...normalizedCodes(allShifts), ...current.map((code) => String(code).trim().toUpperCase()).filter(Boolean)])).sort();
  }, [allShifts, roomProfiles, selectedRoomId]);
  const selectedSection = scopedSections.find((item) => item.id === selectedSectionId) || null;
  const selectedRoom = sortedRooms.find((item) => item.id === selectedRoomId) || null;
  const selectedSectionProfile = sectionProfiles.find((profile) => profile.section_id === selectedSectionId);
  const selectedRoomProfile = roomProfiles.find((profile) => profile.room_id === selectedRoomId);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sectionsResponse, roomsResponse, yearShiftResponse, allShiftResponse, campusesResponse, buildingsResponse] = await Promise.all([
        timetableApi.getSectionProfiles(),
        timetableApi.getRoomProfiles(),
        timetableApi.getCalendarShifts(academicYearId ?? undefined),
        timetableApi.getCalendarShifts(),
        timetableApi.getCampuses(),
        timetableApi.getBuildings(),
      ]);
      setSectionProfiles(Array.isArray(sectionsResponse.data) ? sectionsResponse.data as SectionProfile[] : []);
      setRoomProfiles(Array.isArray(roomsResponse.data) ? roomsResponse.data as RoomProfile[] : []);
      setYearShifts(Array.isArray(yearShiftResponse.data) ? yearShiftResponse.data : []);
      setAllShifts(Array.isArray(allShiftResponse.data) ? allShiftResponse.data : []);
      setCampuses(Array.isArray(campusesResponse.data) ? campusesResponse.data : []);
      setBuildings(Array.isArray(buildingsResponse.data) ? buildingsResponse.data : []);
    } catch (reason: unknown) {
      setError(formatApiError(reason));
    } finally {
      setLoading(false);
    }
  }, [academicYearId]);

  useEffect(() => { void reload(); }, [reload]);

  useEffect(() => {
    if (!scopedSections.some((section) => section.id === selectedSectionId)) {
      setSelectedSectionId(scopedSections[0]?.id ?? null);
    }
  }, [scopedSections, selectedSectionId]);

  useEffect(() => {
    if (!sortedRooms.some((room) => room.id === selectedRoomId)) {
      setSelectedRoomId(sortedRooms[0]?.id ?? null);
    }
  }, [sortedRooms, selectedRoomId]);

  useEffect(() => {
    const current = String(selectedSectionProfile?.shift_code || "").trim().toUpperCase();
    setSectionShiftCode(current || (sectionShiftCodes.length === 1 ? sectionShiftCodes[0] : ""));
  }, [selectedSectionProfile, sectionShiftCodes, selectedSectionId]);

  useEffect(() => {
    setBulkShiftCode((prev) => (prev && sectionShiftCodes.includes(prev) ? prev : (sectionShiftCodes.length === 1 ? sectionShiftCodes[0] : "")));
  }, [sectionShiftCodes]);

  const unassignedSectionIds = useMemo(() => {
    const assigned = new Set(
      sectionProfiles
        .filter((p) => Boolean(String(p.shift_code || "").trim()))
        .map((p) => p.section_id),
    );
    return scopedSections.filter((s) => !assigned.has(s.id)).map((s) => s.id);
  }, [scopedSections, sectionProfiles]);

  const saveBulkSections = async () => {
    const validIds = bulkSectionIds.filter((id) => scopedSections.some((s) => s.id === id));
    if (!validIds.length) {
      setError("Select at least one section to assign in bulk.");
      return;
    }
    if (!sectionShiftCodes.includes(bulkShiftCode)) {
      setError("Choose a registered shift before applying bulk assignment.");
      return;
    }
    setSavingBulk(true);
    setError(null);
    setNotice(null);
    try {
      await timetableApi.bulkUpsertSectionShifts({ section_ids: validIds, shift_code: bulkShiftCode });
      setBulkSectionIds([]);
      await reload();
      setNotice(`Assigned ${validIds.length} section${validIds.length === 1 ? "" : "s"} to the ${bulkShiftCode} shift.`);
    } catch (reason: unknown) {
      setError(formatApiError(reason));
    } finally {
      setSavingBulk(false);
    }
  };

  useEffect(() => {
    const current = selectedRoomProfile?.allowed_shift_codes;
    if (!current?.length) {
      setRoomAllowsAllShifts(true);
      setRoomShiftCodes([]);
    } else {
      setRoomAllowsAllShifts(false);
      setRoomShiftCodes(current.map((code) => String(code).trim().toUpperCase()).filter(Boolean));
    }
  }, [selectedRoomProfile, selectedRoomId]);

  useEffect(() => {
    setRoomCampusId(selectedRoomProfile?.campus_id ? String(selectedRoomProfile.campus_id) : "");
    setRoomBuildingId(selectedRoomProfile?.building_id ? String(selectedRoomProfile.building_id) : "");
    setRoomEquipmentTags((selectedRoomProfile?.equipment_tags || []).join(", "));
    setRoomAdaAccessible(selectedRoomProfile?.is_ada_accessible ?? true);
  }, [selectedRoomProfile, selectedRoomId]);

  const saveSection = async () => {
    if (!selectedSection) return;
    if (!sectionShiftCodes.includes(sectionShiftCode)) {
      setError("Choose a shift registered for the selected academic period before saving.");
      return;
    }
    setSavingSection(true);
    setError(null);
    setNotice(null);
    try {
      await timetableApi.upsertSectionProfile(selectedSection.id, {
        section_id: selectedSection.id,
        campus_id: selectedSectionProfile?.campus_id ?? null,
        program_id: selectedSectionProfile?.program_id ?? null,
        regulation_id: selectedSectionProfile?.regulation_id ?? null,
        shift_code: sectionShiftCode,
      });
      await reload();
      setNotice(`Saved ${selectedSection.name} on the ${sectionShiftCode} shift.`);
    } catch (reason: unknown) {
      setError(formatApiError(reason));
    } finally {
      setSavingSection(false);
    }
  };

  const saveRoom = async () => {
    if (!selectedRoom) return;
    if (!roomAllowsAllShifts && roomShiftCodes.length === 0) {
      setError("Choose at least one shift, or allow this room on all shifts.");
      return;
    }
    setSavingRoom(true);
    setError(null);
    setNotice(null);
    try {
      await timetableApi.upsertRoomProfile(selectedRoom.id, {
        room_id: selectedRoom.id,
        campus_id: roomCampusId ? Number(roomCampusId) : null,
        building_id: roomBuildingId ? Number(roomBuildingId) : null,
        equipment_tags: roomEquipmentTags.split(",").map((tag) => tag.trim()).filter(Boolean),
        is_ada_accessible: roomAdaAccessible,
        allowed_shift_codes: roomAllowsAllShifts ? null : roomShiftCodes,
      });
      await reload();
      setNotice(`Saved shift access for room ${selectedRoom.code}.`);
    } catch (reason: unknown) {
      setError(formatApiError(reason));
    } finally {
      setSavingRoom(false);
    }
  };

  const toggleRoomShift = (code: string) => {
    setRoomAllowsAllShifts(false);
    setRoomShiftCodes((current) => current.includes(code)
      ? current.filter((item) => item !== code)
      : [...current, code].sort());
  };

  return (
    <section className="it-panel mt-4" aria-labelledby="shift-profile-title" data-testid="shift-profile-editor">
      <div className="it-panel-top it-header mb-0">
        <div>
          <h3 id="shift-profile-title" className="it-heading">Section and room shift profiles</h3>
          <p className="it-description">Assign sections to a registered shift and limit room access. Section shifts follow {academicYearLabel}; room access applies across all academic periods.</p>
        </div>
        <button type="button" className="it-button" onClick={() => void reload()} disabled={loading || savingSection || savingRoom}>
          <RefreshCw size={15} aria-hidden="true" /> Reload profiles
        </button>
      </div>

      {error && <div role="alert" className="it-notice it-notice-error">{error}</div>}
      {notice && <div role="status" className="it-notice it-notice-success">{notice}</div>}
      {loading ? <p role="status" className="it-empty">Loading section and room profiles…</p> : (
        <div className="grid items-start gap-4 p-4 xl:grid-cols-2">
          <div className="rounded-xl border border-[var(--color-border)] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="it-heading text-base">Section shift</h4>
              {selectedSection && (
                <span className="it-badge text-[11px]">
                  {selectedSectionProfile?.shift_code ? `Saved: ${selectedSectionProfile.shift_code}` : "Not assigned"}
                </span>
              )}
            </div>
            {scopedSections.length ? <>
              {scopedSections.length > 8 && (
                <label className="it-field mt-3">Search sections
                  <input type="search" aria-label="Search section profile" placeholder="Filter section name…" value={sectionSearch} onChange={(e) => setSectionSearch(e.target.value)} />
                </label>
              )}
              <label className="it-field mt-3">Section ({filteredSections.length} of {scopedSections.length})
                <select aria-label="Section profile" value={selectedSectionId ?? ""} onChange={(event) => setSelectedSectionId(Number(event.target.value) || null)}>
                  {filteredSections.map((section) => <option key={section.id} value={section.id}>{section.name}</option>)}
                </select>
              </label>
              <label className="it-field mt-3">Registered shift
                <select aria-label="Section shift" value={sectionShiftCode} onChange={(event) => setSectionShiftCode(event.target.value)} disabled={!sectionShiftCodes.length}>
                  {!sectionShiftCode && sectionShiftCodes.length > 0 && <option value="">Select shift…</option>}
                  {selectedSectionProfile?.shift_code && !sectionShiftCodes.includes(selectedSectionProfile.shift_code.toUpperCase()) && <option value={selectedSectionProfile.shift_code} disabled>{selectedSectionProfile.shift_code} · not registered for this academic period</option>}
                  {sectionShiftCodes.map((code) => <option key={code} value={code}>{code}</option>)}
                </select>
              </label>
              {!sectionShiftCodes.length && <p className="it-note mt-2">No shifts are registered for this academic period. Add a shift calendar before assigning sections.</p>}
              <div className="mt-4 flex justify-end"><button type="button" className="it-button it-button-primary" onClick={() => void saveSection()} disabled={!selectedSection || !sectionShiftCodes.length || savingSection || savingRoom || savingBulk}><Save size={15} aria-hidden="true" />Save section shift</button></div>
              {scopedSections.length > 1 && sectionShiftCodes.length > 0 && (
                <div className="mt-4 border-t border-[var(--color-border)] pt-4 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h5 className="text-xs font-semibold text-[var(--color-text-primary)]">Bulk assign shift ({bulkSectionIds.length} selected)</h5>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button type="button" className="it-button text-xs py-1 px-2" onClick={() => setBulkSectionIds(scopedSections.map((s) => s.id))}>All ({scopedSections.length})</button>
                      {unassignedSectionIds.length > 0 && (
                        <button type="button" className="it-button text-xs py-1 px-2" onClick={() => setBulkSectionIds(unassignedSectionIds)}>Unassigned ({unassignedSectionIds.length})</button>
                      )}
                      {bulkSectionIds.length > 0 && (
                        <button type="button" className="it-button text-xs py-1 px-2" onClick={() => setBulkSectionIds([])}>Clear</button>
                      )}
                    </div>
                  </div>
                  <label className="flex items-center gap-1.5 text-xs cursor-pointer">
                    <input
                      type="checkbox"
                      checked={bulkUnassignedOnly}
                      onChange={(e) => setBulkUnassignedOnly(e.target.checked)}
                    />
                    Show unassigned only ({unassignedSectionIds.length})
                  </label>
                  <div className="max-h-36 overflow-y-auto rounded-lg border border-[var(--color-border)] p-2 grid grid-cols-2 gap-1.5">
                    {filteredSections
                      .filter((section) => !bulkUnassignedOnly || unassignedSectionIds.includes(section.id))
                      .map((section) => {
                      const savedShift = sectionProfiles.find((p) => p.section_id === section.id)?.shift_code;
                      const checked = bulkSectionIds.includes(section.id);
                      return (
                        <label key={section.id} className="flex items-center gap-1.5 text-xs cursor-pointer">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => setBulkSectionIds((prev) => checked ? prev.filter((id) => id !== section.id) : [...prev, section.id])}
                          />
                          <span className="truncate">{section.name}</span>
                          <span className="text-[10px] text-[var(--color-text-muted)] ml-auto">{savedShift || "—"}</span>
                        </label>
                      );
                    })}
                    {bulkUnassignedOnly && filteredSections.filter((section) => unassignedSectionIds.includes(section.id)).length === 0 && (
                      <p className="it-note col-span-2 m-0">All visible sections already have a saved shift.</p>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <select aria-label="Bulk target shift" value={bulkShiftCode} onChange={(e) => setBulkShiftCode(e.target.value)} className="it-field flex-1 min-w-[140px]">
                      {!bulkShiftCode && <option value="">Select shift…</option>}
                      {sectionShiftCodes.map((code) => <option key={code} value={code}>{code}</option>)}
                    </select>
                    <button type="button" className="it-button it-button-primary" onClick={() => void saveBulkSections()} disabled={!bulkSectionIds.length || !bulkShiftCode || savingBulk || savingSection}>
                      <Save size={15} aria-hidden="true" /> Apply to {bulkSectionIds.length || 0}
                    </button>
                  </div>
                </div>
              )}
            </> : <p className="it-empty">No active sections are associated with this academic period.</p>}
          </div>

          <div className="rounded-xl border border-[var(--color-border)] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="it-heading text-base">Room shift access</h4>
              {selectedRoom && (
                <span className="it-badge text-[11px]">
                  {selectedRoomProfile?.allowed_shift_codes?.length ? `${selectedRoomProfile.allowed_shift_codes.length} shift${selectedRoomProfile.allowed_shift_codes.length === 1 ? "" : "s"}` : "All shifts"}
                </span>
              )}
            </div>
            {sortedRooms.length ? <>
              {sortedRooms.length > 8 && (
                <label className="it-field mt-3">Search rooms
                  <input type="search" aria-label="Search room profile" placeholder="Filter room code or block…" value={roomSearch} onChange={(e) => setRoomSearch(e.target.value)} />
                </label>
              )}
              <label className="it-field mt-3">Room ({filteredRooms.length} of {sortedRooms.length})
                <select aria-label="Room profile" value={selectedRoomId ?? ""} onChange={(event) => setSelectedRoomId(Number(event.target.value) || null)}>
                  {filteredRooms.map((room) => <option key={room.id} value={room.id}>{room.code}</option>)}
                </select>
              </label>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                {(campuses.some((c) => c.is_active) || roomCampusId || showOptionalRoomMeta) && (
                  <>
                    <label className="it-field">Campus (metadata)
                      <select aria-label="Campus" value={roomCampusId} onChange={(event) => { setRoomCampusId(event.target.value); setRoomBuildingId(""); }}>
                        <option value="">No campus assigned</option>
                        {campuses.filter((campus) => campus.is_active).map((campus) => <option key={campus.id} value={campus.id}>{campus.code} · {campus.name}</option>)}
                      </select>
                    </label>
                    <label className="it-field">Building (metadata)
                      <select aria-label="Building" value={roomBuildingId} onChange={(event) => setRoomBuildingId(event.target.value)} disabled={!roomCampusId}>
                        <option value="">No building assigned</option>
                        {buildings.filter((building) => building.is_active && String(building.campus_id) === roomCampusId).map((building) => <option key={building.id} value={building.id}>{building.code} · {building.name}</option>)}
                      </select>
                    </label>
                  </>
                )}
                <label className="it-field sm:col-span-2">Equipment tags
                  <input value={roomEquipmentTags} onChange={(event) => setRoomEquipmentTags(event.target.value)} placeholder="e.g. FPGA, GPU, PROJECTOR" />
                  <span className="it-note">Comma-separated tags used to match room requirements.</span>
                </label>
              </div>
              {showOptionalRoomMeta || roomAdaAccessible === false || campuses.some((c) => c.is_active) || Boolean(roomCampusId) ? (
                <label className="mt-3 flex items-center gap-2 text-sm">
                  <input type="checkbox" aria-label="ADA accessible" checked={roomAdaAccessible} onChange={(event) => setRoomAdaAccessible(event.target.checked)} />
                  ADA accessible (metadata only)
                </label>
              ) : (
                <button type="button" onClick={() => setShowOptionalRoomMeta(true)} className="mt-2 text-xs font-semibold text-[var(--color-primary)] dark:text-indigo-300 hover:underline cursor-pointer">
                  + Show optional accessibility metadata
                </button>
              )}
              <label className="mt-3 flex items-center gap-2 text-sm">
                <input type="checkbox" checked={roomAllowsAllShifts} onChange={(event) => { setRoomAllowsAllShifts(event.target.checked); if (event.target.checked) setRoomShiftCodes([]); }} />
                Available on all registered shifts
              </label>
              <fieldset className="mt-3 grid grid-cols-2 gap-2" disabled={roomAllowsAllShifts || savingRoom} aria-label="Room allowed shifts">
                {roomShiftChoices.map((code) => <label key={code} className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={!roomAllowsAllShifts && roomShiftCodes.includes(code)} onChange={() => toggleRoomShift(code)} />{code}
                </label>)}
                {!roomShiftChoices.length && <p className="it-note col-span-2">No shift codes are registered. All-shift access remains unrestricted.</p>}
              </fieldset>
              <div className="mt-4 flex justify-end"><button type="button" className="it-button it-button-primary" onClick={() => void saveRoom()} disabled={!selectedRoom || savingRoom || savingSection}><Save size={15} aria-hidden="true" />Save room access</button></div>
            </> : <p className="it-empty">No active rooms are available to configure.</p>}
          </div>
        </div>
      )}
    </section>
  );
}
