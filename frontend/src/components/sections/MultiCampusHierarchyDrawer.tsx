'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { Building2, ChevronDown, Globe2, GraduationCap, Layers, Plus, Trash2 } from 'lucide-react';
import { timetableApi } from '@/lib/api';
import { formatApiError } from '@/lib/api-errors';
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

type SubTabKey = 'campuses' | 'buildings' | 'programs' | 'regulations' | 'shifts' | 'baskets' | 'batches';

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
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Quick-add form states
  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [parentId, setParentId] = useState('');
  const [extraNumber, setExtraNumber] = useState('3');

  const canQuery = typeof timetableApi?.getCampuses === 'function';

  const refresh = useCallback(async () => {
    if (!canQuery) return;
    setErrorMsg(null);
    const results = await Promise.allSettled([
      timetableApi.getCampuses(),
      timetableApi.getBuildings(),
      timetableApi.getPrograms(),
      timetableApi.getRegulations(),
      timetableApi.getCalendarShifts(),
      timetableApi.getElectiveBaskets(),
      timetableApi.getSectionBatches(),
    ]);
    if (results[0].status === 'fulfilled' && Array.isArray(results[0].value.data)) setCampuses(results[0].value.data);
    if (results[1].status === 'fulfilled' && Array.isArray(results[1].value.data)) setBuildings(results[1].value.data);
    if (results[2].status === 'fulfilled' && Array.isArray(results[2].value.data)) setPrograms(results[2].value.data);
    if (results[3].status === 'fulfilled' && Array.isArray(results[3].value.data)) setRegulations(results[3].value.data);
    if (results[4].status === 'fulfilled' && Array.isArray(results[4].value.data)) setShifts(results[4].value.data);
    if (results[5].status === 'fulfilled' && Array.isArray(results[5].value.data)) setBaskets(results[5].value.data);
    if (results[6].status === 'fulfilled' && Array.isArray(results[6].value.data)) setBatches(results[6].value.data);
  }, [canQuery]);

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
        await timetableApi.createCampus({ code: c, name: n, timezone: 'Asia/Kolkata', is_default: campuses.length === 0, is_active: true });
      } else if (tab === 'buildings') {
        await timetableApi.createBuilding({ campus_id: Number(parentId || campuses[0]?.id), code: c, name: n, floors_count: Number(extraNumber) || 1, is_active: true });
      } else if (tab === 'programs') {
        await timetableApi.createProgram({ dept_id: parentId ? Number(parentId) : null, code: c, name: n, degree_level: 'UG', duration_years: Number(extraNumber) || 4, is_active: true });
      } else if (tab === 'regulations') {
        await timetableApi.createRegulation({ program_id: parentId ? Number(parentId) : null, code: c, name: n, min_weekly_periods: 20, max_weekly_periods: 48, default_lab_block_size: Number(extraNumber) || 2, is_active: true });
      } else if (tab === 'shifts') {
        await timetableApi.createCalendarShift({ code: c, name: n, start_time: '08:15:00', end_time: '16:00:00', is_default: false, is_active: true });
      } else if (tab === 'baskets') {
        await timetableApi.createElectiveBasket({
          academic_year_id: Number(parentId || academicYears[0]?.id),
          code: c,
          name: n,
          year_level: 3,
          slots_per_week: Number(extraNumber) || 3,
          subject_ids: subjectList.slice(0, 2).map((s) => s.id),
          is_active: true,
        });
      } else if (tab === 'batches') {
        await timetableApi.createSectionBatch({
          section_id: Number(parentId || sectionList[0]?.id),
          batch_name: c || 'B1',
          student_count: Number(extraNumber) || 30,
        });
      }
      setCode('');
      setName('');
      setSuccessMsg(`Saved to ${tab}.`);
      await refresh();
      await onMutated?.();
    } catch (err: unknown) {
      setErrorMsg(formatApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (id: number | string) => {
    if (busy || !canQuery) return;
    setBusy(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      if (tab === 'campuses') await timetableApi.deleteCampus(Number(id));
      else if (tab === 'buildings') await timetableApi.deleteBuilding(Number(id));
      else if (tab === 'programs') await timetableApi.deleteProgram(Number(id));
      else if (tab === 'regulations') await timetableApi.deleteRegulation(Number(id));
      else if (tab === 'shifts') await timetableApi.deleteCalendarShift(String(id));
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
        return shifts.map((s) => ({ key: s.code, title: `${s.code} · ${s.name}`, subtitle: `${s.start_time}–${s.end_time}`, deletable: s.code !== 'REGULAR' && !s.is_default }));
      case 'baskets':
        return baskets.map((b) => ({ key: b.id, title: `${b.code} · ${b.name}`, subtitle: `Year ${b.year_level} · ${b.slots_per_week}h/wk · ${b.subject_ids.length} courses` }));
      case 'batches':
        return batches.map((b) => ({ key: b.id, title: `Section #${b.section_id} · ${b.batch_name}`, subtitle: `${b.student_count} students` }));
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
        <span className="it-badge">{campuses.length} campuses · {shifts.length} shifts</span>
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
          ] as Array<[SubTabKey, string, React.ElementType]>).map(([k, label, Icon]) => (
            <button
              key={k}
              type="button"
              aria-pressed={tab === k}
              className={`it-button !min-h-8 !px-3 !py-1 text-xs ${tab === k ? 'it-button-primary' : 'bg-[var(--color-surface)] text-[var(--color-text-muted)]'}`}
              onClick={() => {
                setTab(k);
                setErrorMsg(null);
                setSuccessMsg(null);
                setParentId('');
              }}
            >
              <Icon size={14} aria-hidden="true" />
              <span>{label}</span>
            </button>
          ))}
        </div>

        {errorMsg && <div role="alert" className="it-notice it-notice-error">{errorMsg}</div>}
        {successMsg && <div role="status" className="it-notice it-notice-success">{successMsg}</div>}

        <form onSubmit={handleQuickCreate} className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:flex lg:flex-wrap lg:items-end">
          <label className="it-field lg:min-w-[160px] lg:flex-1">
            {tab === 'batches' ? 'Batch name' : 'Code'}
            <input
              type="text"
              required
              placeholder={tab === 'batches' ? 'B1' : tab === 'shifts' ? 'EVENING' : 'MAIN'}
              value={code}
              onChange={(e) => setCode(e.target.value)}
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
                onChange={(e) => setName(e.target.value)}
              />
            </label>
          )}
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
              <select value={parentId} onChange={(e) => setParentId(e.target.value)}>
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
              <input type="number" min={1} value={extraNumber} onChange={(e) => setExtraNumber(e.target.value)} />
            </label>
          )}
          <div className="flex items-end">
            <button type="submit" disabled={busy} className="it-button it-button-primary !min-h-[40px] whitespace-nowrap">
              <Plus size={14} aria-hidden="true" />
              <span>{({
                campuses: 'Add campus',
                buildings: 'Add building',
                programs: 'Add program',
                regulations: 'Add regulation',
                shifts: 'Add shift',
                baskets: 'Add elective basket',
                batches: 'Add sub-batch',
              } as const)[tab]}</span>
            </button>
          </div>
        </form>

        {activeList.length === 0 ? (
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
                    <button
                      type="button"
                      disabled={busy || item.deletable === false}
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
    </details>
  );
}
