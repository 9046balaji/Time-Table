'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { Building2, ChevronDown, Globe2, GraduationCap, Layers, Pencil, Plus, Save, Trash2 } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
import { SubjectProfileEditor } from './SubjectProfileEditor';
import { confirmDiscardMasterChanges, useUnsavedMasterChanges } from '@/hooks/useDirtyForm';
import {
  AcademicRegulationMaster,
  AcademicYearMaster,
  BuildingMaster,
  CalendarShiftMaster,
  CampusMaster,
  DepartmentMaster,
  ElectiveBasketMaster,
  ProgramMaster,
  Section,
  SectionBatchMaster,
  Subject,
} from '@/lib/types';

type SubTabKey = 'campuses' | 'buildings' | 'programs' | 'regulations' | 'shifts' | 'baskets' | 'batches' | 'subjects';
type EditDraft = {
  id: number;
  timezone?: string | null;
  address?: string | null;
  is_default?: boolean;
  is_active?: boolean;
  degree_level?: string;
  min_weekly_periods?: number;
  max_weekly_periods?: number;
  academic_year_id?: number;
  year_level?: number;
  slots_per_week?: number;
  subject_ids?: number[];
  section_id?: number;
  student_count?: number;
};

interface MultiCampusHierarchyDrawerProps {
  departments: DepartmentMaster[];
  academicYears: AcademicYearMaster[];
  sectionList: Section[];
  subjectList: Subject[];
  onMutated?: () => Promise<void> | void;
}

export function MultiCampusHierarchyDrawer({
  departments,
  academicYears,
  sectionList,
  subjectList,
  onMutated,
}: MultiCampusHierarchyDrawerProps) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<SubTabKey>('campuses');
  const [campuses, setCampuses] = useState<CampusMaster[]>([]);
  const [buildings, setBuildings] = useState<BuildingMaster[]>([]);
  const [programs, setPrograms] = useState<ProgramMaster[]>([]);
  const [regulations, setRegulations] = useState<AcademicRegulationMaster[]>([]);
  const [shifts, setShifts] = useState<CalendarShiftMaster[]>([]);
  const [baskets, setBaskets] = useState<ElectiveBasketMaster[]>([]);
  const [batches, setBatches] = useState<SectionBatchMaster[]>([]);
  const [busy, setBusy] = useState(false);
  const [loadingConfiguration, setLoadingConfiguration] = useState(false);
  const [configurationLoaded, setConfigurationLoaded] = useState(false);
  const [configurationLoadError, setConfigurationLoadError] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Quick-add form states
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [parentId, setParentId] = useState('');
  const [extraNumber, setExtraNumber] = useState('3');
  const [shiftAcademicYearId, setShiftAcademicYearId] = useState<number | null>(academicYears.find((year) => year.is_current)?.id ?? academicYears[0]?.id ?? null);
  const [shiftYearInitialized, setShiftYearInitialized] = useState(academicYears.length > 0);
  const [basketYearLevel, setBasketYearLevel] = useState('');
  const [basketSubjectIds, setBasketSubjectIds] = useState<number[]>([]);
  const [editDraft, setEditDraft] = useState<EditDraft | null>(null);
  const [draftDirty, setDraftDirty] = useState(false);

  useUnsavedMasterChanges(draftDirty);

  const resetQuickDraft = () => {
    setCode('');
    setName('');
    setParentId('');
    setExtraNumber('3');
    setBasketYearLevel('');
    setBasketSubjectIds([]);
    setEditDraft(null);
    setDraftDirty(false);
  };

  const selectTab = (nextTab: SubTabKey) => {
    if (nextTab === tab) return;
    if (!confirmDiscardMasterChanges()) return;
    resetQuickDraft();
    setTab(nextTab);
    setErrorMsg(null);
    setSuccessMsg(null);
  };

  const canQuery = typeof timetableApi?.getCampuses === 'function';

  useEffect(() => {
    if (shiftYearInitialized || !academicYears.length) return;
    setShiftAcademicYearId(academicYears.find((year) => year.is_current)?.id ?? academicYears[0].id);
    setShiftYearInitialized(true);
  }, [academicYears, shiftYearInitialized]);

  const refresh = useCallback(async () => {
    if (!canQuery) return;
    setLoadingConfiguration(true);
    setConfigurationLoadError(null);
    try {
      const results = await Promise.allSettled([
        timetableApi.getCampuses(),
        timetableApi.getBuildings(),
        timetableApi.getPrograms(),
        timetableApi.getRegulations(),
        timetableApi.getCalendarShifts(shiftAcademicYearId ?? undefined),
        timetableApi.getElectiveBaskets(),
        timetableApi.getSectionBatches(),
      ]);
      const failures: string[] = [];
      const applyListResult = <T,>(
        result: (typeof results)[number],
        label: string,
        setter: React.Dispatch<React.SetStateAction<T[]>>,
      ) => {
        if (result.status === 'fulfilled' && Array.isArray(result.value.data)) {
          setter(result.value.data as T[]);
          return;
        }
        failures.push(result.status === 'rejected'
          ? `${label}: ${formatApiError(result.reason)}`
          : `${label}: the server returned an invalid list.`);
      };
      applyListResult(results[0], 'Campuses', setCampuses);
      applyListResult(results[1], 'Buildings', setBuildings);
      applyListResult(results[2], 'Programs', setPrograms);
      applyListResult(results[3], 'Regulations', setRegulations);
      applyListResult(results[4], 'Shifts', setShifts);
      applyListResult(results[5], 'Elective baskets', setBaskets);
      applyListResult(results[6], 'Lab sub-batches', setBatches);
      if (failures.length) {
        setConfigurationLoaded(false);
        setConfigurationLoadError(`Could not load all multi-campus configuration. ${failures.join(' ')}`);
      } else {
        setConfigurationLoaded(true);
      }
    } catch (reason: unknown) {
      setConfigurationLoaded(false);
      setConfigurationLoadError(`Could not load multi-campus configuration. ${formatApiError(reason)}`);
    } finally {
      setLoadingConfiguration(false);
    }
  }, [canQuery, shiftAcademicYearId]);

  useEffect(() => {
    if (open) {
      void refresh();
    }
  }, [open, refresh]);

  const handleQuickCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || !canQuery) return;
    setBusy(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const c = code.trim().toUpperCase();
      const n = name.trim() || c;
      if (tab === 'campuses') {
        const data = { code: c, name: n, timezone: editDraft?.timezone || 'Asia/Kolkata', address: editDraft?.address || null, is_default: editDraft?.is_default ?? campuses.length === 0, is_active: editDraft?.is_active ?? true };
        if (editDraft) await timetableApi.updateCampus(editDraft.id, data);
        else await timetableApi.createCampus(data);
      } else if (tab === 'buildings') {
        const data = { campus_id: Number(parentId || campuses[0]?.id), code: c, name: n, floors_count: Number(extraNumber) || 1, is_active: editDraft?.is_active ?? true };
        if (editDraft) await timetableApi.updateBuilding(editDraft.id, data);
        else await timetableApi.createBuilding(data);
      } else if (tab === 'programs') {
        const data = { dept_id: parentId ? Number(parentId) : null, code: c, name: n, degree_level: editDraft?.degree_level || 'UG', duration_years: Number(extraNumber) || 4, is_active: editDraft?.is_active ?? true };
        if (editDraft) await timetableApi.updateProgram(editDraft.id, data);
        else await timetableApi.createProgram(data);
      } else if (tab === 'regulations') {
        const data = { program_id: parentId ? Number(parentId) : null, code: c, name: n, min_weekly_periods: editDraft?.min_weekly_periods ?? 20, max_weekly_periods: editDraft?.max_weekly_periods ?? 48, default_lab_block_size: Number(extraNumber) || 2, is_active: editDraft?.is_active ?? true };
        if (editDraft) await timetableApi.updateRegulation(editDraft.id, data);
        else await timetableApi.createRegulation(data);
      } else if (tab === 'shifts') {
        await timetableApi.createCalendarShift({ academic_year_id: shiftAcademicYearId, code: c, name: n, start_time: '08:15:00', end_time: '16:00:00', is_default: false, is_active: true });
      } else if (tab === 'baskets') {
        const data = {
          academic_year_id: Number(parentId),
          code: c,
          name: n,
          year_level: Number(basketYearLevel),
          slots_per_week: Number(extraNumber) || 3,
          subject_ids: basketSubjectIds,
          is_active: editDraft?.is_active ?? true,
        };
        if (editDraft) await timetableApi.updateElectiveBasket(editDraft.id, data);
        else await timetableApi.createElectiveBasket(data);
      } else if (tab === 'batches') {
        const data = {
          section_id: Number(parentId),
          batch_name: c || 'B1',
          student_count: Number(extraNumber) || 30,
        };
        if (editDraft) await timetableApi.updateSectionBatch(editDraft.id, data);
        else await timetableApi.createSectionBatch(data);
      }
      setCode('');
      setName('');
      setEditDraft(null);
      setDraftDirty(false);
      if (tab === 'baskets') {
        setBasketYearLevel('');
        setBasketSubjectIds([]);
      }
      setSuccessMsg(`Saved to ${tab}.`);
      await refresh();
      await onMutated?.();
    } catch (err: unknown) {
      setErrorMsg(formatApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const beginEdit = (key: number | string) => {
    if (typeof key !== 'number') return;
    if (draftDirty && !confirmDiscardMasterChanges()) return;
    setDraftDirty(false);
    if (tab === 'campuses') {
      const record = campuses.find((item) => item.id === key);
      if (!record) return;
      setCode(record.code); setName(record.name); setEditDraft({ id: record.id, timezone: record.timezone, address: record.address, is_default: record.is_default, is_active: record.is_active });
    } else if (tab === 'buildings') {
      const record = buildings.find((item) => item.id === key);
      if (!record) return;
      setCode(record.code); setName(record.name); setParentId(String(record.campus_id)); setExtraNumber(String(record.floors_count)); setEditDraft({ id: record.id, is_active: record.is_active });
    } else if (tab === 'programs') {
      const record = programs.find((item) => item.id === key);
      if (!record) return;
      setCode(record.code); setName(record.name); setParentId(record.dept_id ? String(record.dept_id) : ''); setExtraNumber(String(record.duration_years)); setEditDraft({ id: record.id, degree_level: record.degree_level, is_active: record.is_active });
    } else if (tab === 'regulations') {
      const record = regulations.find((item) => item.id === key);
      if (!record) return;
      setCode(record.code); setName(record.name); setParentId(record.program_id ? String(record.program_id) : ''); setExtraNumber(String(record.default_lab_block_size)); setEditDraft({ id: record.id, min_weekly_periods: record.min_weekly_periods, max_weekly_periods: record.max_weekly_periods, is_active: record.is_active });
    } else if (tab === 'baskets') {
      const record = baskets.find((item) => item.id === key);
      if (!record) return;
      setCode(record.code); setName(record.name); setParentId(String(record.academic_year_id)); setExtraNumber(String(record.slots_per_week)); setBasketYearLevel(String(record.year_level)); setBasketSubjectIds([...record.subject_ids]); setEditDraft({ id: record.id, academic_year_id: record.academic_year_id, year_level: record.year_level, slots_per_week: record.slots_per_week, subject_ids: [...record.subject_ids], is_active: record.is_active });
    } else if (tab === 'batches') {
      const record = batches.find((item) => item.id === key);
      if (!record) return;
      setCode(record.batch_name); setName(''); setParentId(String(record.section_id)); setExtraNumber(String(record.student_count)); setEditDraft({ id: record.id, section_id: record.section_id, student_count: record.student_count });
    }
    setErrorMsg(null);
    setSuccessMsg(null);
  };

  const handleDelete = async (id: number | string) => {
    if (busy || !canQuery) return;
    const recordLabel = activeList.find((item) => item.key === id)?.title || `${tab} record ${String(id)}`;
    if (!window.confirm(`Delete ${recordLabel}? This removes the configuration record and may affect related setup.`)) return;
    setBusy(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      if (tab === 'campuses') await timetableApi.deleteCampus(Number(id));
      else if (tab === 'buildings') await timetableApi.deleteBuilding(Number(id));
      else if (tab === 'programs') await timetableApi.deleteProgram(Number(id));
      else if (tab === 'regulations') await timetableApi.deleteRegulation(Number(id));
      else if (tab === 'shifts') {
        const shift = shifts.find((item) => item.code === String(id));
        await timetableApi.deleteCalendarShift(String(id), shift?.academic_year_id ?? undefined);
      }
      else if (tab === 'baskets') await timetableApi.deleteElectiveBasket(Number(id));
      else if (tab === 'batches') await timetableApi.deleteSectionBatch(Number(id));
      setSuccessMsg('Deleted entry.');
      await refresh();
      await onMutated?.();
    } catch (err: unknown) {
      setErrorMsg(formatApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const activeList: Array<{ key: number | string; title: string; subtitle: string; deletable?: boolean }> = (() => {
    switch (tab) {
      case 'campuses':
        return campuses.map((c) => ({ key: c.id, title: `${c.code} · ${c.name}`, subtitle: c.timezone || (c.is_default ? 'Default campus' : 'Campus') }));
      case 'buildings':
        return buildings.map((b) => ({ key: b.id, title: `${b.code} · ${b.name}`, subtitle: `Campus #${b.campus_id} · ${b.floors_count} floors` }));
      case 'programs':
        return programs.map((p) => ({ key: p.id, title: `${p.code} · ${p.name}`, subtitle: `${p.degree_level} · ${p.duration_years} yrs` }));
      case 'regulations':
        return regulations.map((r) => ({ key: r.id, title: `${r.code} · ${r.name}`, subtitle: `${r.min_weekly_periods}–${r.max_weekly_periods} periods/wk · lab block ${r.default_lab_block_size}` }));
      case 'shifts':
        return shifts.map((s) => ({ key: s.code, title: `${s.code} · ${s.name}`, subtitle: `${s.start_time}–${s.end_time} · ${s.academic_year_id ? `Academic period #${s.academic_year_id}` : 'Institution default'}`, deletable: s.code !== 'REGULAR' && !s.is_default }));
      case 'baskets':
        return baskets.map((b) => ({ key: b.id, title: `${b.code} · ${b.name}`, subtitle: `Year ${b.year_level} · ${b.slots_per_week}h/wk · ${b.subject_ids.length} courses` }));
      case 'batches':
        return batches.map((b) => ({ key: b.id, title: `Section #${b.section_id} · ${b.batch_name}`, subtitle: `${b.student_count} students` }));
      case 'subjects':
        return [];
    }
  })();

  if (!canQuery) return null;

  return (
    <details
      className="it-panel it-calendar"
      style={{ marginTop: '1rem' }}
      data-testid="multi-campus-panel"
      onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary>
        <Globe2 size={18} aria-hidden="true" />
        <span>Multi-campus hierarchy, shifts &amp; CBCS baskets</span>
        <span className="it-badge" role="status" aria-live="polite" aria-busy={loadingConfiguration}>
          {loadingConfiguration
            ? 'Loading configuration…'
            : configurationLoadError
              ? 'Configuration unavailable'
              : configurationLoaded
                ? `${campuses.length} campuses · ${shifts.length} shifts`
                : 'Open to load configuration'}
        </span>
        <ChevronDown className="it-chevron" aria-hidden="true" />
      </summary>
      <div className="it-calendar-body space-y-4">
        <div className="flex flex-wrap items-center gap-1.5 border-b border-[var(--color-border)] pb-3">
          {([
            ['campuses', 'Campuses', Globe2],
            ['buildings', 'Buildings', Building2],
            ['programs', 'Programs', GraduationCap],
            ['regulations', 'Regulations', Layers],
            ['shifts', 'Shifts', Layers],
            ['baskets', 'Elective Baskets', Layers],
            ['batches', 'Lab Sub-Batches', Layers],
            ['subjects', 'Subject Profiles', Layers],
          ] as Array<[SubTabKey, string, React.ElementType]>).map(([k, label, Icon]) => (
            <button
              key={k}
              type="button"
              aria-pressed={tab === k}
              className={`it-button !min-h-8 !px-3 !py-1 text-xs ${tab === k ? 'it-button-primary' : 'bg-[var(--color-surface)] text-[var(--color-text-muted)]'}`}
              onClick={() => selectTab(k)}
            >
              <Icon size={14} aria-hidden="true" />
              <span>{label}</span>
            </button>
          ))}
        </div>

        {errorMsg && <div role="alert" className="it-notice it-notice-error">{errorMsg}</div>}
        {successMsg && <div role="status" className="it-notice it-notice-success">{successMsg}</div>}
        {configurationLoadError && <div role="alert" className="it-notice it-notice-error">
          <span>{configurationLoadError}</span>
          <button type="button" className="it-button" onClick={() => void refresh()} disabled={loadingConfiguration}>Retry loading configuration</button>
        </div>}

        {tab === 'subjects' ? <SubjectProfileEditor subjectList={subjectList} /> : <>
        <form onSubmit={handleQuickCreate} className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:flex lg:flex-wrap lg:items-end">
          {tab === 'shifts' && <label className="it-field lg:min-w-[220px]">Shift applies to<select value={shiftAcademicYearId ?? ''} onChange={(event) => setShiftAcademicYearId(event.target.value ? Number(event.target.value) : null)}><option value="">Institution-wide default</option>{academicYears.map((year) => <option key={year.id} value={year.id}>{year.label || `${year.year} · Semester ${year.semester}`}{year.is_current ? ' · Current' : ''}</option>)}</select></label>}
          <label className="it-field lg:min-w-[160px] lg:flex-1">
            {tab === 'batches' ? 'Batch name' : 'Code'}
            <input
              type="text"
              required
              placeholder={tab === 'batches' ? 'B1' : tab === 'shifts' ? 'EVENING' : 'MAIN'}
              value={code}
              onChange={(e) => { setCode(e.target.value); setDraftDirty(true); }}
            />
          </label>
          {tab !== 'batches' && (
            <label className="it-field lg:min-w-[200px] lg:flex-[1.5]">
              Name
              <input
                type="text"
                required
                placeholder="Display name"
                value={name}
              onChange={(e) => { setName(e.target.value); setDraftDirty(true); }}
              />
            </label>
          )}
          {editDraft && tab === 'campuses' && <>
            <label className="it-field">Timezone<input value={editDraft.timezone ?? ''} onChange={(e) => { setEditDraft({ ...editDraft, timezone: e.target.value }); setDraftDirty(true); }} /></label>
            <label className="it-field">Address<input value={editDraft.address ?? ''} onChange={(e) => { setEditDraft({ ...editDraft, address: e.target.value }); setDraftDirty(true); }} /></label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={Boolean(editDraft.is_default)} onChange={(e) => { setEditDraft({ ...editDraft, is_default: e.target.checked }); setDraftDirty(true); }} />Default campus</label>
          </>}
          {(tab === 'buildings' || tab === 'programs' || tab === 'regulations' || tab === 'baskets' || tab === 'batches') && (
            <label className="it-field lg:min-w-[180px] lg:flex-1">
              {tab === 'buildings'
                ? 'Campus'
                : tab === 'programs'
                  ? 'Department'
                  : tab === 'regulations'
                    ? 'Program'
                    : tab === 'baskets'
                      ? 'Academic period'
                      : 'Section'}
              <select required={tab === 'baskets' || tab === 'batches'} value={parentId} onChange={(e) => { setParentId(e.target.value); setDraftDirty(true); }}>
                <option value="">Select parent</option>
                {tab === 'buildings' && campuses.map((c) => <option key={c.id} value={c.id}>{c.code} · {c.name}</option>)}
                {tab === 'programs' && departments.map((d) => <option key={d.id} value={d.id}>{d.code} · {d.name}</option>)}
                {tab === 'regulations' && programs.map((p) => <option key={p.id} value={p.id}>{p.code} · {p.name}</option>)}
                {tab === 'baskets' && academicYears.map((y) => <option key={y.id} value={y.id}>{y.label || `${y.year} S${y.semester}`}</option>)}
                {tab === 'batches' && sectionList.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </label>
          )}
          {tab !== 'campuses' && tab !== 'shifts' && (
            <label className="it-field sm:max-w-[140px]">
              {tab === 'buildings'
                ? 'Floors'
                : tab === 'programs'
                  ? 'Years'
                  : tab === 'regulations'
                    ? 'Lab block size'
                    : tab === 'baskets'
                      ? 'Slots / week'
                      : 'Student count'}
              <input type="number" min={1} value={extraNumber} onChange={(e) => { setExtraNumber(e.target.value); setDraftDirty(true); }} />
            </label>
          )}
          {editDraft && tab === 'programs' && <label className="it-field">Degree level<input value={editDraft.degree_level ?? ''} onChange={(e) => { setEditDraft({ ...editDraft, degree_level: e.target.value }); setDraftDirty(true); }} /></label>}
          {editDraft && tab === 'regulations' && <>
            <label className="it-field">Minimum periods / week<input type="number" min={1} value={editDraft.min_weekly_periods ?? 20} onChange={(e) => { setEditDraft({ ...editDraft, min_weekly_periods: Number(e.target.value) }); setDraftDirty(true); }} /></label>
            <label className="it-field">Maximum periods / week<input type="number" min={1} value={editDraft.max_weekly_periods ?? 48} onChange={(e) => { setEditDraft({ ...editDraft, max_weekly_periods: Number(e.target.value) }); setDraftDirty(true); }} /></label>
          </>}
          {tab === 'baskets' && <>
            <label className="it-field">Year level<input type="number" min={1} max={6} required value={basketYearLevel} onChange={(e) => { setBasketYearLevel(e.target.value); setDraftDirty(true); }} /></label>
            <fieldset className="it-field sm:col-span-2">
              <legend>Basket subjects</legend>
              <div className="grid gap-2 sm:grid-cols-2">
                {subjectList.map((subject) => <label key={subject.id} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={basketSubjectIds.includes(subject.id)} onChange={(e) => { setBasketSubjectIds((current) => e.target.checked ? [...current, subject.id] : current.filter((id) => id !== subject.id)); setDraftDirty(true); }} />{subject.code} · {subject.full_name}</label>)}
              </div>
              {subjectList.length === 0 && <span className="it-note">No subjects are available to assign.</span>}
            </fieldset>
          </>}
          {editDraft && ['campuses', 'buildings', 'programs', 'regulations', 'baskets'].includes(tab) && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={editDraft.is_active ?? true} onChange={(e) => { setEditDraft({ ...editDraft, is_active: e.target.checked }); setDraftDirty(true); }} />Active</label>}
          <div className="flex items-end">
            <button type="submit" disabled={busy || loadingConfiguration || !configurationLoaded} className="it-button it-button-primary !min-h-[40px] whitespace-nowrap">
              {editDraft ? <Save size={14} aria-hidden="true" /> : <Plus size={14} aria-hidden="true" />}
              <span>{editDraft ? 'Save changes' : ({
                campuses: 'Add campus',
                buildings: 'Add building',
                programs: 'Add program',
                regulations: 'Add regulation',
                shifts: 'Add shift',
                baskets: 'Add elective basket',
                batches: 'Add sub-batch',
              } as const)[tab]}</span>
            </button>
            {editDraft && <button type="button" className="it-button !min-h-[40px]" onClick={resetQuickDraft}>Cancel edit</button>}
          </div>
        </form>

        {loadingConfiguration ? (
          <p role="status" className="it-note">Loading multi-campus records…</p>
        ) : configurationLoadError ? null : activeList.length === 0 ? (
          <p className="it-note">No records configured in {tab} yet.</p>
        ) : (
          <table className="it-table">
            <thead>
              <tr>
                <th scope="col">Entry</th>
                <th scope="col" className="text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {activeList.map((item) => (
                <tr key={item.key}>
                  <td>
                    <p className="it-record-title">{item.title}</p>
                    <p className="it-record-meta">{item.subtitle}</p>
                  </td>
                  <td className="text-right">
                    {['campuses', 'buildings', 'programs', 'regulations', 'baskets', 'batches'].includes(tab) && typeof item.key === 'number' && <button type="button" disabled={busy} className="it-button it-button-quiet" onClick={() => beginEdit(item.key)} aria-label={`Edit ${item.title}`}><Pencil size={14} aria-hidden="true" /></button>}
                    <button
                      type="button"
                      disabled={busy || !configurationLoaded || loadingConfiguration || item.deletable === false}
                      className="it-button it-button-quiet it-button-danger"
                      onClick={() => void handleDelete(item.key)}
                      aria-label={`Delete ${item.title}`}
                    >
                      <Trash2 size={14} aria-hidden="true" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        </>}
      </div>
    </details>
  );
}
