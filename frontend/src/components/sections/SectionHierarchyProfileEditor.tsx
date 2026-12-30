'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { RefreshCw, Save } from 'lucide-react';
import { formatApiError } from '@/lib/api-errors';
import { timetableApi } from '@/lib/api';
import type { AcademicRegulationMaster, CampusMaster, ProgramMaster, Section } from '@/lib/types';

type SectionProfile = { section_id: number; campus_id?: number | null; program_id?: number | null; regulation_id?: number | null; shift_code?: string | null };

interface SectionHierarchyProfileEditorProps {
  academicYearId: number | null;
  sectionList: Section[];
}

export function SectionHierarchyProfileEditor({ academicYearId, sectionList }: SectionHierarchyProfileEditorProps) {
  const [profiles, setProfiles] = useState<SectionProfile[]>([]);
  const [campuses, setCampuses] = useState<CampusMaster[]>([]);
  const [programs, setPrograms] = useState<ProgramMaster[]>([]);
  const [regulations, setRegulations] = useState<AcademicRegulationMaster[]>([]);
  const [sectionId, setSectionId] = useState<number | null>(null);
  const [campusId, setCampusId] = useState('');
  const [programId, setProgramId] = useState('');
  const [regulationId, setRegulationId] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [sectionSearch, setSectionSearch] = useState('');

  const sections = useMemo(() => sectionList
    .filter((section) => section.is_active !== false)
    .filter((section) => academicYearId === null || section.academic_year_id === academicYearId)
    .slice().sort((left, right) => left.name.localeCompare(right.name)), [academicYearId, sectionList]);
  const filteredSections = useMemo(() => {
    const q = sectionSearch.trim().toLowerCase();
    if (!q) return sections;
    const matches = sections.filter((s) => s.name.toLowerCase().includes(q));
    const current = sections.find((s) => s.id === sectionId);
    return current && !matches.some((s) => s.id === current.id) ? [current, ...matches] : matches;
  }, [sections, sectionSearch, sectionId]);
  const selectedProfile = profiles.find((profile) => profile.section_id === sectionId);
  const applicableRegulations = useMemo(() => regulations.filter((regulation) =>
    regulation.is_active && (!regulation.program_id || !programId || String(regulation.program_id) === programId)), [programId, regulations]);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [profileResponse, campusResponse, programResponse, regulationResponse] = await Promise.all([
        timetableApi.getSectionProfiles(),
        timetableApi.getCampuses(),
        timetableApi.getPrograms(),
        timetableApi.getRegulations(),
      ]);
      setProfiles(Array.isArray(profileResponse.data) ? profileResponse.data as SectionProfile[] : []);
      setCampuses(Array.isArray(campusResponse.data) ? campusResponse.data : []);
      setPrograms(Array.isArray(programResponse.data) ? programResponse.data : []);
      setRegulations(Array.isArray(regulationResponse.data) ? regulationResponse.data : []);
    } catch (reason: unknown) {
      setError(formatApiError(reason));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void reload(); }, [reload]);
  useEffect(() => {
    if (!sections.some((section) => section.id === sectionId)) setSectionId(sections[0]?.id ?? null);
  }, [sectionId, sections]);
  useEffect(() => {
    setCampusId(selectedProfile?.campus_id ? String(selectedProfile.campus_id) : '');
    setProgramId(selectedProfile?.program_id ? String(selectedProfile.program_id) : '');
    setRegulationId(selectedProfile?.regulation_id ? String(selectedProfile.regulation_id) : '');
  }, [selectedProfile, sectionId]);

  const save = async () => {
    const selected = sections.find((section) => section.id === sectionId);
    if (!selected || saving) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      let resolvedShiftCode = String(selectedProfile?.shift_code || '').trim().toUpperCase();
      if (!resolvedShiftCode) {
        const shiftRes = await timetableApi.getCalendarShifts(selected.academic_year_id ?? undefined);
        const activeShifts = (Array.isArray(shiftRes.data) ? shiftRes.data : [])
          .filter((s) => s.is_active !== false && String(s.code || '').trim());
        if (activeShifts.length === 1) {
          resolvedShiftCode = String(activeShifts[0].code).trim().toUpperCase();
        } else {
          setError(
            activeShifts.length === 0
              ? 'No active calendar shift is configured for this academic period. Configure a shift calendar first.'
              : 'Assign a shift to this section first before saving its hierarchy profile.'
          );
          return;
        }
      }
      await timetableApi.upsertSectionProfile(selected.id, {
        section_id: selected.id,
        campus_id: campusId ? Number(campusId) : null,
        program_id: programId ? Number(programId) : null,
        regulation_id: regulationId ? Number(regulationId) : null,
        // Hierarchy edits must not silently reset a section's shift assignment.
        shift_code: resolvedShiftCode,
      });
      await reload();
      setNotice(`Saved hierarchy profile for ${selected.name}.`);
    } catch (reason: unknown) {
      setError(formatApiError(reason));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="it-panel mt-4" aria-labelledby="section-hierarchy-profile-title" data-testid="section-hierarchy-profile-editor">
      <div className="it-panel-top it-header mb-0">
        <div>
          <h3 id="section-hierarchy-profile-title" className="it-heading">Section campus, program and regulation</h3>
          <p className="it-description">Bind each section to its campus and academic structure. The saved shift assignment is preserved when this profile is updated.</p>
        </div>
        <button type="button" className="it-button" onClick={() => void reload()} disabled={loading || saving}>
          <RefreshCw size={15} aria-hidden="true" /> Reload profiles
        </button>
      </div>
      {error && <div role="alert" className="it-notice it-notice-error">{error}</div>}
      {notice && <div role="status" className="it-notice it-notice-success">{notice}</div>}
      {loading ? <p role="status" className="it-empty">Loading section hierarchy profiles…</p> : sections.length ? (
        <div className="space-y-3 p-4">
          {sections.length > 8 && (
            <label className="it-field max-w-xs">Search sections
              <input type="search" aria-label="Search section hierarchy" placeholder="Filter section name…" value={sectionSearch} onChange={(e) => setSectionSearch(e.target.value)} />
            </label>
          )}
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <label className="it-field">Section ({filteredSections.length} of {sections.length})
              <select aria-label="Section" value={sectionId ?? ''} onChange={(event) => setSectionId(Number(event.target.value) || null)}>
                {filteredSections.map((section) => <option key={section.id} value={section.id}>{section.name}</option>)}
              </select>
            </label>
          <label className="it-field">Campus
            <select value={campusId} onChange={(event) => setCampusId(event.target.value)}>
              <option value="">No campus assigned</option>
              {campuses.filter((campus) => campus.is_active || campus.id === selectedProfile?.campus_id).map((campus) => <option key={campus.id} value={campus.id}>{campus.code} · {campus.name}{campus.is_active ? '' : ' · inactive'}</option>)}
            </select>
          </label>
          <label className="it-field">Program
            <select value={programId} onChange={(event) => { setProgramId(event.target.value); setRegulationId(''); }}>
              <option value="">No program assigned</option>
              {programs.filter((program) => program.is_active || program.id === selectedProfile?.program_id).map((program) => <option key={program.id} value={program.id}>{program.code} · {program.name}{program.is_active ? '' : ' · inactive'}</option>)}
            </select>
          </label>
          <label className="it-field">Regulation
            <select value={regulationId} onChange={(event) => setRegulationId(event.target.value)}>
              <option value="">No regulation assigned</option>
              {applicableRegulations.filter((regulation) => regulation.is_active || regulation.id === selectedProfile?.regulation_id).map((regulation) => <option key={regulation.id} value={regulation.id}>{regulation.code} · {regulation.name}{regulation.is_active ? '' : ' · inactive'}</option>)}
            </select>
          </label>
          <div className="flex flex-wrap items-center justify-between gap-2 sm:col-span-2 xl:col-span-4">
            <span className="it-note m-0">Saved shift: <strong>{selectedProfile?.shift_code || 'Not assigned'}</strong></span>
            <button type="button" className="it-button it-button-primary" onClick={() => void save()} disabled={!sectionId || saving}>
              <Save size={15} aria-hidden="true" /> Save section profile
            </button>
          </div>
          </div>
        </div>
      ) : <p className="it-empty">No active sections are associated with this academic period.</p>}
    </section>
  );
}
