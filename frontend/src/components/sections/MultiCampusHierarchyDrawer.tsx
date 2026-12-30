'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { Building2, ChevronDown, Download, Globe2, GraduationCap, Layers, Pencil, Plus, Save, Search, Trash2, X } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { getInstitutionTimezone } from '@/lib/dateUtils';
import { formatApiError } from '@/lib/api-errors';
import { downloadCsv } from '@/lib/csv-export';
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
  max_lab_block_size?: number | null;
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
  embedded?: boolean;
  hideMovedTabs?: boolean;
}

export function MultiCampusHierarchyDrawer({
  departments,
  academicYears,
  sectionList,
  subjectList,
  onMutated,
  embedded = false,
  hideMovedTabs = false,
}: MultiCampusHierarchyDrawerProps) {
  const [open, setOpen] = useState(embedded);
  const [tab, setTab] = useState<SubTabKey>(hideMovedTabs ? 'baskets' : 'campuses');
  const [listSearch, setListSearch] = useState('');
  const [listSort, setListSort] = useState<'ASC' | 'DESC'>('ASC');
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
  const [regMaxLabBlock, setRegMaxLabBlock] = useState('');
  const [shiftAcademicYearId, setShiftAcademicYearId] = useState<number | null>(academicYears.find((year) => year.is_current)?.id ?? academicYears[0]?.id ?? null);
  const [shiftStartTime, setShiftStartTime] = useState('');
  const [shiftEndTime, setShiftEndTime] = useState('');
  const [shiftYearInitialized, setShiftYearInitialized] = useState(academicYears.length > 0);
  const [basketYearLevel, setBasketYearLevel] = useState('');
  const [basketSubjectIds, setBasketSubjectIds] = useState<number[]>([]);
  const [basketSubjectSearch, setBasketSubjectSearch] = useState('');
  const [editDraft, setEditDraft] = useState<EditDraft | null>(null);
  const [draftDirty, setDraftDirty] = useState(false);

  useUnsavedMasterChanges(draftDirty);

  const resetQuickDraft = () => {
    setCode('');
    setName('');
    setParentId('');
    setExtraNumber('3');
    setShiftStartTime('');
    setShiftEndTime('');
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
        const data = { code: c, name: n, timezone: editDraft?.timezone || getInstitutionTimezone(), address: editDraft?.address || null, is_default: editDraft?.is_default ?? campuses.length === 0, is_active: editDraft?.is_active ?? true };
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
        const defLab = Math.max(1, Math.min(12, Number(extraNumber) || 2));
        const parsedMaxLab = regMaxLabBlock.trim() ? Number(regMaxLabBlock) : null;
        if (parsedMaxLab !== null && (parsedMaxLab < defLab || parsedMaxLab > 12)) {
          setErrorMsg(`Max lab block size must be between ${defLab} and 12 (technical ceiling).`);
          setBusy(false);
          return;
        }
        const data = {
          program_id: parentId ? Number(parentId) : null,
          code: c,
          name: n,
          min_weekly_periods: editDraft?.min_weekly_periods ?? 20,
          max_weekly_periods: editDraft?.max_weekly_periods ?? 48,
          default_lab_block_size: defLab,
          max_lab_block_size: parsedMaxLab,
          is_active: editDraft?.is_active ?? true,
        };
        if (editDraft) await timetableApi.updateRegulation(editDraft.id, data);
        else await timetableApi.createRegulation(data);
        setRegMaxLabBlock('');
      } else if (tab === 'shifts') {
        if (!shiftStartTime || !shiftEndTime) {
          setErrorMsg('Please enter both shift start time and end time.');
          setBusy(false);
          return;
        }
        if (shiftEndTime <= shiftStartTime) {
          setErrorMsg('Shift end time must be later than start time.');
          setBusy(false);
          return;
        }
        const normStart = shiftStartTime.length === 5 ? `${shiftStartTime}:00` : shiftStartTime;
        const normEnd = shiftEndTime.length === 5 ? `${shiftEndTime}:00` : shiftEndTime;
        await timetableApi.createCalendarShift({ academic_year_id: shiftAcademicYearId, code: c, name: n, start_time: normStart, end_time: normEnd, is_default: false, is_active: true });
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
      setCode(record.code); setName(record.name); setParentId(record.program_id ? String(record.program_id) : ''); setExtraNumber(String(record.default_lab_block_size)); setRegMaxLabBlock(record.max_lab_block_size ? String(record.max_lab_block_size) : ''); setEditDraft({ id: record.id, min_weekly_periods: record.min_weekly_periods, max_weekly_periods: record.max_weekly_periods, max_lab_block_size: record.max_lab_block_size ?? null, is_active: record.is_active });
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
        return buildings.map((b) => {
          const campus = campuses.find((c) => c.id === b.campus_id);
          return { key: b.id, title: `${b.code} · ${b.name}`, subtitle: `${campus ? `${campus.code} · ${campus.name}` : `Campus #${b.campus_id}`} · ${b.floors_count} floor${b.floors_count === 1 ? '' : 's'}` };
        });
      case 'programs':
        return programs.map((p) => ({ key: p.id, title: `${p.code} · ${p.name}`, subtitle: `${p.degree_level} · ${p.duration_years} yr${p.duration_years === 1 ? '' : 's'}` }));
      case 'regulations':
        return regulations.map((r) => ({ key: r.id, title: `${r.code} · ${r.name}`, subtitle: `${r.min_weekly_periods}–${r.max_weekly_periods} periods/wk · lab default ${r.default_lab_block_size} / max ${r.max_lab_block_size ?? r.default_lab_block_size}` }));
      case 'shifts':
        return shifts.map((s) => {
          const yr = academicYears.find((y) => y.id === s.academic_year_id);
          const scopeLabel = s.academic_year_id ? (yr?.label || `Academic period #${s.academic_year_id}`) : 'Institution default';
          return { key: s.code, title: `${s.code} · ${s.name}`, subtitle: `${s.start_time.slice(0, 5)}–${s.end_time.slice(0, 5)} · ${scopeLabel}`, deletable: !s.is_default };
        });
      case 'baskets':
        return baskets.map((b) => ({ key: b.id, title: `${b.code} · ${b.name}`, subtitle: `Year ${b.year_level} · ${b.slots_per_week}h/wk · ${b.subject_ids.length} course${b.subject_ids.length === 1 ? '' : 's'}` }));
      case 'batches':
        return batches.map((b) => {
          const sec = sectionList.find((s) => s.id === b.section_id);
          return { key: b.id, title: `${sec?.name || `Section #${b.section_id}`} · ${b.batch_name}`, subtitle: `${b.student_count} students` };
        });
      case 'subjects':
        return [];
    }
  })();

  const visibleList = activeList
    .filter((item) => !listSearch.trim() || `${item.title} ${item.subtitle}`.toLowerCase().includes(listSearch.trim().toLowerCase()))
    .slice()
    .sort((a, b) => listSort === 'ASC'
      ? a.title.localeCompare(b.title, undefined, { numeric: true })
      : b.title.localeCompare(a.title, undefined, { numeric: true }));

  if (!canQuery) return null;

  const TAB_META: Record<SubTabKey, { label: string; icon: React.ElementType; hint: string; badge: string }> = {
    baskets: { label: 'Elective Baskets', icon: Layers, badge: 'Solver-enforced', hint: 'Groups parallel elective courses that share the same timetable slots.' },
    regulations: { label: 'Regulations', icon: Layers, badge: 'Defaults only', hint: 'Supplies default weekly period bounds and lab block sizes for sections.' },
    campuses: { label: 'Campuses', icon: Globe2, badge: 'Metadata only', hint: 'Optional multi-campus label. Not yet enforced as a hard solver travel constraint.' },
    buildings: { label: 'Buildings', icon: Building2, badge: 'Metadata only', hint: 'Optional building metadata linked to a campus. Not yet enforced by the solver.' },
    programs: { label: 'Programs', icon: GraduationCap, badge: 'Metadata only', hint: 'Optional degree program grouping linked to regulations. Not yet enforced by the solver.' },
    shifts: { label: 'Shifts', icon: Layers, badge: 'Moved', hint: 'Manage shifts and their period grids directly in Time slots → Calendar builder.' },
    batches: { label: 'Lab Sub-Batches', icon: Layers, badge: 'Moved', hint: 'Manage lab sub-batches directly inside Academic Setup → Sections → Edit.' },
    subjects: { label: 'Subject Profiles', icon: Layers, badge: 'Moved', hint: 'Manage equipment tags & lab batch splits directly inside Academic Setup → Courses → Edit.' },
  };
  const visibleTabKeys: SubTabKey[] = hideMovedTabs
    ? ['baskets', 'regulations', 'campuses', 'buildings', 'programs']
    : ['campuses', 'buildings', 'programs', 'regulations', 'shifts', 'baskets', 'batches', 'subjects'];
  const activeTabMeta = TAB_META[tab];

  const innerBody = (
      <div className={embedded ? 'p-4 sm:p-5 space-y-4' : 'it-calendar-body space-y-4'}>
        {hideMovedTabs ? (
          <p className="it-note !mt-0 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-xs">
            <strong>Simplified view:</strong> 3 duplicated tabs were moved to where they belong — <strong>Shifts</strong> → Time slots (Calendar builder), <strong>Lab Sub-Batches</strong> → Academic Setup (Sections → Edit), <strong>Subject Profiles</strong> → Academic Setup (Courses → Edit).
          </p>
        ) : (
          <p className="it-note !mt-0 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-xs">
            <strong>Tip:</strong> For everyday edits, configure room equipment/shifts inside <strong>Venues</strong>, course equipment/lab splits inside <strong>Courses</strong>, and section shifts/sub-batches inside <strong>Sections</strong>.
          </p>
        )}
        <div className="it-section-tabs !border-t-0 !border-b border-[var(--color-border)] !pb-0 overflow-x-auto flex-nowrap">
          {visibleTabKeys.map((k) => {
            const meta = TAB_META[k];
            const Icon = meta.icon;
            return (
              <button
                key={k}
                type="button"
                aria-pressed={tab === k}
                className="whitespace-nowrap !px-2 !py-2 !gap-1.5 text-xs shrink-0"
                onClick={() => { selectTab(k); setListSearch(''); }}
              >
                <Icon size={13} aria-hidden="true" className="!w-3.5 !h-3.5" />
                <span>{meta.label}</span>
              </button>
            );
          })}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <p className="m-0 text-[var(--color-text-muted)]">{activeTabMeta.hint}</p>
          <span className={`it-badge ${activeTabMeta.badge === 'Solver-enforced' ? 'border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-700/60 dark:bg-emerald-950/40 dark:text-emerald-200' : ''}`}>
            {activeTabMeta.badge}
          </span>
        </div>

        {errorMsg && <div role="alert" className="it-notice it-notice-error">{errorMsg}</div>}
        {successMsg && <div role="status" className="it-notice it-notice-success">{successMsg}</div>}
        {configurationLoadError && <div role="alert" className="it-notice it-notice-error">
          <span>{configurationLoadError}</span>
          <button type="button" className="it-button" onClick={() => void refresh()} disabled={loadingConfiguration}>Retry loading configuration</button>
        </div>}

        {tab === 'subjects' ? <SubjectProfileEditor subjectList={subjectList} /> : <>
        <form onSubmit={handleQuickCreate} className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-12 lg:items-end">
          {tab === 'shifts' && <>
            <label className="it-field lg:col-span-4">Shift applies to<select value={shiftAcademicYearId ?? ''} onChange={(event) => setShiftAcademicYearId(event.target.value ? Number(event.target.value) : null)}><option value="">Institution-wide default</option>{academicYears.map((year) => <option key={year.id} value={year.id}>{year.label || `${year.year} · Semester ${year.semester}`}{year.is_current ? ' · Current' : ''}</option>)}</select></label>
            <label className="it-field lg:col-span-2">Start time<input type="time" required value={shiftStartTime} onChange={(e) => { setShiftStartTime(e.target.value); setDraftDirty(true); }} /></label>
            <label className="it-field lg:col-span-2">End time<input type="time" required value={shiftEndTime} onChange={(e) => { setShiftEndTime(e.target.value); setDraftDirty(true); }} /></label>
          </>}
          <label className={`it-field ${tab === 'campuses' ? 'lg:col-span-3' : 'lg:col-span-2'}`}>
            {tab === 'batches' ? 'Batch name' : 'Code'}
            <input
              type="text"
              required
              placeholder={tab === 'batches' ? 'B1' : tab === 'shifts' ? 'EVENING' : tab === 'regulations' ? 'R24' : tab === 'programs' ? 'BTECH' : tab === 'buildings' ? 'NB' : tab === 'baskets' ? 'PE-1' : 'MAIN'}
              value={code}
              onChange={(e) => { setCode(e.target.value); setDraftDirty(true); }}
            />
          </label>
          {tab !== 'batches' && (
            <label className={`it-field ${tab === 'campuses' ? 'lg:col-span-6' : tab === 'regulations' ? 'lg:col-span-4' : 'lg:col-span-4'}`}>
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
            <label className="it-field lg:col-span-3">Timezone<input value={editDraft.timezone ?? ''} onChange={(e) => { setEditDraft({ ...editDraft, timezone: e.target.value }); setDraftDirty(true); }} /></label>
            <label className="it-field lg:col-span-6">Address<input value={editDraft.address ?? ''} onChange={(e) => { setEditDraft({ ...editDraft, address: e.target.value }); setDraftDirty(true); }} /></label>
            <label className="flex items-center gap-2 text-sm lg:col-span-3"><input type="checkbox" checked={Boolean(editDraft.is_default)} onChange={(e) => { setEditDraft({ ...editDraft, is_default: e.target.checked }); setDraftDirty(true); }} />Default campus</label>
          </>}
          {(tab === 'buildings' || tab === 'programs' || tab === 'regulations' || tab === 'baskets' || tab === 'batches') && (
            <label className={`it-field ${tab === 'regulations' ? 'lg:col-span-2' : 'lg:col-span-3'}`}>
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
            <label className={`it-field ${tab === 'regulations' ? 'lg:col-span-2' : 'lg:col-span-1'}`}>
              {tab === 'buildings'
                ? 'Floors'
                : tab === 'programs'
                  ? 'Years'
                  : tab === 'regulations'
                    ? 'Default lab'
                    : tab === 'baskets'
                      ? 'Slots/wk'
                      : 'Students'}
              <input
                type="number"
                aria-label={
                  tab === 'buildings'
                    ? 'Floors'
                    : tab === 'programs'
                      ? 'Years'
                      : tab === 'regulations'
                        ? 'Default lab block'
                        : tab === 'baskets'
                          ? 'Slots / week'
                          : 'Student count'
                }
                min={1}
                max={tab === 'regulations' ? 12 : undefined}
                value={extraNumber}
                onChange={(e) => { setExtraNumber(e.target.value); setDraftDirty(true); }}
              />
            </label>
          )}
          {tab === 'regulations' && (
            <label className="it-field lg:col-span-2">
              Max lab block
              <input
                type="number"
                min={1}
                max={12}
                placeholder={extraNumber || 'Default'}
                value={regMaxLabBlock}
                onChange={(e) => { setRegMaxLabBlock(e.target.value); setDraftDirty(true); }}
              />
            </label>
          )}
          {editDraft && tab === 'programs' && <label className="it-field lg:col-span-3">Degree level<input value={editDraft.degree_level ?? ''} onChange={(e) => { setEditDraft({ ...editDraft, degree_level: e.target.value }); setDraftDirty(true); }} /></label>}
          {editDraft && tab === 'regulations' && <>
            <label className="it-field lg:col-span-3">Minimum periods / week<input type="number" min={1} value={editDraft.min_weekly_periods ?? 20} onChange={(e) => { setEditDraft({ ...editDraft, min_weekly_periods: Number(e.target.value) }); setDraftDirty(true); }} /></label>
            <label className="it-field lg:col-span-3">Maximum periods / week<input type="number" min={1} value={editDraft.max_weekly_periods ?? 48} onChange={(e) => { setEditDraft({ ...editDraft, max_weekly_periods: Number(e.target.value) }); setDraftDirty(true); }} /></label>
          </>}
          {tab === 'baskets' && <>
            <label className="it-field lg:col-span-2">Year level<input type="number" min={1} max={6} required value={basketYearLevel} onChange={(e) => { setBasketYearLevel(e.target.value); setDraftDirty(true); }} /></label>
            <fieldset className="it-field sm:col-span-2 lg:col-span-12 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <legend className="text-xs font-semibold text-[var(--color-text-primary)] p-0">Basket subjects ({basketSubjectIds.length} selected)</legend>
                <div className="relative w-full sm:w-64">
                  <Search size={13} aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--color-text-muted)]" />
                  <input
                    type="search"
                    aria-label="Search basket subjects"
                    placeholder="Filter course code or name…"
                    value={basketSubjectSearch}
                    onChange={(e) => setBasketSubjectSearch(e.target.value)}
                    className="!h-8 !min-h-0 !py-0 !pl-8 !pr-7 text-xs"
                  />
                  {basketSubjectSearch && (
                    <button type="button" aria-label="Clear basket subject search" onClick={() => setBasketSubjectSearch('')} className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--color-text-muted)]">
                      <X size={12} aria-hidden="true" />
                    </button>
                  )}
                </div>
              </div>
              <div className="max-h-56 overflow-y-auto grid gap-1 sm:grid-cols-2 pr-1">
                {subjectList
                  .filter((subject) => !basketSubjectSearch.trim() || `${subject.code} ${subject.full_name}`.toLowerCase().includes(basketSubjectSearch.trim().toLowerCase()))
                  .map((subject) => (
                    <label key={subject.id} className="flex items-center gap-2 rounded-md px-2 py-1 text-xs hover:bg-[var(--color-card)] cursor-pointer">
                      <input type="checkbox" checked={basketSubjectIds.includes(subject.id)} onChange={(e) => { setBasketSubjectIds((current) => e.target.checked ? [...current, subject.id] : current.filter((id) => id !== subject.id)); setDraftDirty(true); }} />
                      <span className="truncate">{subject.code} · {subject.full_name}</span>
                    </label>
                  ))}
              </div>
              {subjectList.length === 0 && <span className="it-note">No subjects are available to assign.</span>}
            </fieldset>
          </>}
          {editDraft && ['campuses', 'buildings', 'programs', 'regulations', 'baskets'].includes(tab) && <label className="flex items-center gap-2 text-sm lg:col-span-2"><input type="checkbox" checked={editDraft.is_active ?? true} onChange={(e) => { setEditDraft({ ...editDraft, is_active: e.target.checked }); setDraftDirty(true); }} />Active</label>}
          <div className={`flex items-end gap-2 ${tab === 'campuses' ? 'lg:col-span-3 justify-end' : tab === 'baskets' || tab === 'regulations' ? 'lg:col-span-12 justify-end' : 'lg:col-span-2 justify-end'}`}>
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
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="relative flex-1 min-w-[180px] max-w-xs">
                <Search size={13} aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--color-text-muted)]" />
                <input
                  type="search"
                  aria-label={`Search ${tab}`}
                  placeholder={`Search ${tab}…`}
                  value={listSearch}
                  onChange={(e) => setListSearch(e.target.value)}
                  className="!h-9 !min-h-0 !py-0 !pl-8 !pr-7 text-xs"
                />
                {listSearch && (
                  <button
                    type="button"
                    aria-label={`Clear ${tab} search`}
                    onClick={() => setListSearch('')}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)]"
                  >
                    <X size={13} />
                  </button>
                )}
              </div>
              <div className="flex items-center gap-2">
                <select
                  aria-label={`Sort ${tab}`}
                  value={listSort}
                  onChange={(e) => setListSort(e.target.value as 'ASC' | 'DESC')}
                  className="!w-auto !h-9 !min-h-0 !py-0 text-xs"
                >
                  <option value="ASC">Sort: A–Z</option>
                  <option value="DESC">Sort: Z–A</option>
                </select>
                <button
                  type="button"
                  className="it-button !min-h-9 !px-2.5 text-xs"
                  onClick={() => downloadCsv(
                    `hierarchy-${tab}.csv`,
                    ['Title', 'Details'],
                    visibleList.map((item) => [item.title, item.subtitle]),
                  )}
                >
                  <Download size={13} aria-hidden="true" />
                  <span>Export CSV</span>
                </button>
                <span className="text-xs tabular-nums text-[var(--color-text-muted)]">{visibleList.length} of {activeList.length}</span>
              </div>
            </div>
            {visibleList.length === 0 ? (
              <p className="it-note">No matching records in {tab}.</p>
            ) : (
          <table className="it-table">
            <thead>
              <tr>
                <th scope="col">Entry</th>
                <th scope="col" className="text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {visibleList.map((item) => (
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
          </div>
        )}
        </>}
      </div>
  );

  if (embedded) {
    return (
      <section className="it-panel" data-testid="multi-campus-panel" aria-labelledby="advanced-setup-heading">
        <header className="it-panel-top it-header mb-0">
          <div>
            <div className="it-actions">
              <h3 id="advanced-setup-heading" className="it-heading">Optional advanced setup</h3>
              <span className="it-badge" role="status" aria-live="polite" aria-busy={loadingConfiguration}>
                {loadingConfiguration
                  ? 'Loading…'
                  : configurationLoadError
                    ? 'Unavailable'
                    : configurationLoaded
                      ? `${baskets.length} baskets · ${regulations.length} regulations · ${campuses.length} campuses`
                      : 'Optional'}
              </span>
            </div>
            <p className="it-description">
              Elective baskets, regulation defaults, and optional multi-campus metadata. Single-campus, single-shift colleges rarely need to touch this.
            </p>
          </div>
        </header>
        {innerBody}
      </section>
    );
  }

  return (
    <details
      className="it-panel it-calendar"
      style={{ marginTop: '1rem' }}
      data-testid="multi-campus-panel"
      onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary>
        <Globe2 size={18} aria-hidden="true" />
        <span>Advanced: Multi-campus hierarchy, shifts &amp; baskets</span>
        <span className="it-badge" role="status" aria-live="polite" aria-busy={loadingConfiguration}>
          {loadingConfiguration
            ? 'Loading configuration…'
            : configurationLoadError
              ? 'Configuration unavailable'
              : configurationLoaded
                ? `${campuses.length} campuses · ${shifts.length} shifts`
                : 'Optional · open to edit'}
        </span>
        <ChevronDown className="it-chevron" aria-hidden="true" />
      </summary>
      {innerBody}
    </details>
  );
}
