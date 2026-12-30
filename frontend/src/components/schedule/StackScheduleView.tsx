'use client';

import React, { useMemo, useState } from 'react';
import {
  Layers,
  Grid,
  Search,
  ChevronDown,
  ChevronUp,
  Columns2,
  Rows2,
  AlertTriangle,
  FlaskConical,
  ChevronsDownUp,
  ChevronsUpDown,
} from 'lucide-react';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';
import type { ConfiguredTimeSlot, PeriodConfigSlot } from '@/lib/types';
import {
  getScheduleBranchLabel,
  getScheduleBranchValue,
  getScheduleCohortKey,
  getScheduleYearLabel,
  getScheduleYearSortValue,
  getScheduleYearValue,
  type ScheduleFilterOption,
  type ScheduleSectionRecord,
} from '@/lib/scheduleSectionOptions';
import { getSavedState, saveState } from '@/lib/persistence';

export interface StackScheduleViewProps {
  selectedCohort: string;
  setSelectedCohort: (cohort: string) => void;
  stackSections: string[];
  entries: SlotEntry[];
  onCellClick: (slot: SlotEntry) => void;
  availableCohorts?: Array<string | ScheduleFilterOption>;
  sectionRecords?: ScheduleSectionRecord[];
  yearFilterOptions?: ScheduleFilterOption[];
  branchFilterOptions?: ScheduleFilterOption[];
  subjectList?: any[];
  timeSlots?: ConfiguredTimeSlot[];
  periodConfigs?: PeriodConfigSlot[];
  initialSearch?: string;
}

type StackSort = 'NAME_ASC' | 'NAME_DESC' | 'YEAR_ASC' | 'YEAR_DESC' | 'SLOTS_DESC' | 'SLOTS_ASC' | 'CLASHES_DESC';
type StackSlotFilter = 'ALL' | 'LECTURES' | 'LABS' | 'CLASHES';
type StackLayout = '1' | '2';

export const StackScheduleView: React.FC<StackScheduleViewProps> = ({
  selectedCohort,
  setSelectedCohort,
  stackSections,
  entries,
  onCellClick,
  availableCohorts,
  sectionRecords,
  yearFilterOptions,
  branchFilterOptions,
  subjectList,
  timeSlots,
  periodConfigs,
  initialSearch,
}) => {
  const [scopeMode, setScopeModeState] = useState<'FILTERS' | 'COHORT'>(() =>
    getSavedState<'FILTERS' | 'COHORT'>('vfstr_stack_scope_mode', undefined, 'FILTERS')
  );
  const [yearFilter, setYearFilterState] = useState<string>(() =>
    getSavedState<string>('vfstr_stack_year', undefined, 'ALL')
  );
  const [branchFilter, setBranchFilterState] = useState<string>(() =>
    getSavedState<string>('vfstr_stack_branch', undefined, 'ALL')
  );
  const [shiftFilter, setShiftFilterState] = useState<string>(() =>
    getSavedState<string>('vfstr_stack_shift', undefined, 'ALL')
  );
  const [searchQuery, setSearchQueryState] = useState(() => getSavedState<string>('vfstr_stack_search', undefined, ''));
  const [sortBy, setSortByState] = useState<StackSort>(() =>
    getSavedState<StackSort>('vfstr_stack_sort', undefined, 'NAME_ASC')
  );
  const [slotFilter, setSlotFilterState] = useState<StackSlotFilter>(() =>
    getSavedState<StackSlotFilter>('vfstr_stack_slot_filter', undefined, 'ALL')
  );
  const [layout, setLayoutState] = useState<StackLayout>(() =>
    getSavedState<StackLayout>('vfstr_stack_layout', undefined, '1')
  );
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});

  React.useEffect(() => {
    const trimmed = String(initialSearch || '').trim();
    if (!trimmed) return;
    setScopeModeState('FILTERS');
    saveState('vfstr_stack_scope_mode', 'FILTERS');
    setYearFilterState('ALL');
    saveState('vfstr_stack_year', 'ALL');
    setBranchFilterState('ALL');
    saveState('vfstr_stack_branch', 'ALL');
    setShiftFilterState('ALL');
    saveState('vfstr_stack_shift', 'ALL');
    setSearchQueryState(trimmed);
    saveState('vfstr_stack_search', trimmed);
  }, [initialSearch]);

  const setScopeMode = (val: 'FILTERS' | 'COHORT') => {
    setScopeModeState(val);
    saveState('vfstr_stack_scope_mode', val);
  };
  const setYearFilter = (val: string) => {
    setYearFilterState(val);
    saveState('vfstr_stack_year', val);
    setScopeMode('FILTERS');
  };
  const setBranchFilter = (val: string) => {
    setBranchFilterState(val);
    saveState('vfstr_stack_branch', val);
    setScopeMode('FILTERS');
  };
  const setShiftFilter = (val: string) => {
    setShiftFilterState(val);
    saveState('vfstr_stack_shift', val);
    setScopeMode('FILTERS');
  };
  const setSearchQuery = (val: string) => {
    setSearchQueryState(val);
    saveState('vfstr_stack_search', val);
  };
  const setSortBy = (val: StackSort) => {
    setSortByState(val);
    saveState('vfstr_stack_sort', val);
  };
  const setSlotFilter = (val: StackSlotFilter) => {
    setSlotFilterState(val);
    saveState('vfstr_stack_slot_filter', val);
  };
  const setLayout = (val: StackLayout) => {
    setLayoutState(val);
    saveState('vfstr_stack_layout', val);
  };

  const cohortOptions = (availableCohorts || []).map((cohort) =>
    typeof cohort === 'string'
      ? { value: cohort, label: `${cohort.replace(/_/g, ' ')} Cohort` }
      : cohort,
  );

  // Derive Year, Branch, and Shift options directly from DB section records
  const normalizedRecords = useMemo(() => {
    return (sectionRecords || []).map((rec) => {
      const name = String(rec.name ?? rec.section_name ?? '').trim();
      const year = getScheduleYearValue(rec);
      const branch = getScheduleBranchValue(rec);
      const shift = String(rec.shift_code ?? '').trim().toUpperCase();
      return { name, year, yearLabel: getScheduleYearLabel(year), yearOrder: getScheduleYearSortValue(year), branch, branchLabel: getScheduleBranchLabel(rec), shift, cohortKey: getScheduleCohortKey(rec) };
    }).filter((r) => Boolean(r.name));
  }, [sectionRecords]);

  const effectiveYearOptions = useMemo<ScheduleFilterOption[]>(() => {
    if (yearFilterOptions && yearFilterOptions.length > 0) return yearFilterOptions;
    const map = new Map<string, string>();
    for (const r of normalizedRecords) if (!map.has(r.year)) map.set(r.year, r.yearLabel);
    return Array.from(map.entries())
      .map(([value, label]) => ({ value, label }))
      .sort((a, b) => getScheduleYearSortValue(a.value) - getScheduleYearSortValue(b.value));
  }, [yearFilterOptions, normalizedRecords]);

  const effectiveBranchOptions = useMemo<ScheduleFilterOption[]>(() => {
    if (branchFilterOptions && branchFilterOptions.length > 0) return branchFilterOptions;
    const map = new Map<string, string>();
    for (const r of normalizedRecords) if (!map.has(r.branch)) map.set(r.branch, r.branchLabel);
    return Array.from(map.entries())
      .map(([value, label]) => ({ value, label }))
      .sort((a, b) => a.label.localeCompare(b.label));
  }, [branchFilterOptions, normalizedRecords]);

  const shiftOptions = useMemo<string[]>(() => {
    return Array.from(new Set(normalizedRecords.map((r) => r.shift).filter(Boolean))).sort();
  }, [normalizedRecords]);

  const recordByName = useMemo(() => {
    const map = new Map<string, (typeof normalizedRecords)[number]>();
    for (const r of normalizedRecords) map.set(r.name, r);
    return map;
  }, [normalizedRecords]);

  // Decide which sections belong in the stack:
  // - If caller passed sectionRecords and user is in FILTERS mode -> ALL matching Year / Branch / Shift sections!
  // - Otherwise (or when a specific Active Cohort is selected) -> stackSections from cohort selector.
  const baseSections = useMemo(() => {
    if (normalizedRecords.length > 0 && scopeMode === 'FILTERS') {
      const validYear = yearFilter === 'ALL' || effectiveYearOptions.some((o) => o.value === yearFilter) ? yearFilter : 'ALL';
      const validBranch = branchFilter === 'ALL' || effectiveBranchOptions.some((o) => o.value === branchFilter) ? branchFilter : 'ALL';
      const validShift = shiftFilter === 'ALL' || shiftOptions.includes(shiftFilter) ? shiftFilter : 'ALL';
      return Array.from(
        new Set(
          normalizedRecords
            .filter((r) =>
              (validYear === 'ALL' || r.year === validYear) &&
              (validBranch === 'ALL' || r.branch === validBranch) &&
              (validShift === 'ALL' || r.shift === validShift)
            )
            .map((r) => r.name)
        )
      );
    }
    return stackSections;
  }, [normalizedRecords, scopeMode, yearFilter, branchFilter, shiftFilter, effectiveYearOptions, effectiveBranchOptions, shiftOptions, stackSections]);

  // Group entries per section and compute truthful metrics once
  const sectionRows = useMemo(() => {
    const grouped = new Map<string, SlotEntry[]>();
    for (const entry of entries) {
      const key = String((entry as any).section || entry.sectionName || '').trim();
      if (!key) continue;
      const list = grouped.get(key);
      if (list) list.push(entry);
      else grouped.set(key, [entry]);
    }

    const q = searchQuery.trim().toLowerCase();
    return baseSections
      .map((name) => {
        const meta = recordByName.get(name);
        const rawEntries = grouped.get(name) || [];
        const clashes = rawEntries.filter((e) => Boolean(e.hasClash)).length;
        const labs = rawEntries.filter((e) => e.subjectType === 'P').length;
        const lectures = rawEntries.filter((e) => e.subjectType === 'L' || e.subjectType === 'T').length;
        const filteredEntries =
          slotFilter === 'ALL'
            ? rawEntries
            : slotFilter === 'LECTURES'
              ? rawEntries.filter((e) => e.subjectType === 'L' || e.subjectType === 'T')
              : slotFilter === 'LABS'
                ? rawEntries.filter((e) => e.subjectType === 'P')
                : rawEntries.filter((e) => Boolean(e.hasClash));
        return {
          name,
          yearLabel: meta?.yearLabel || '',
          yearOrder: meta?.yearOrder ?? Number.MAX_SAFE_INTEGER,
          branchLabel: meta?.branchLabel || '',
          rawEntries,
          filteredEntries,
          totalSlots: rawEntries.length,
          clashes,
          labs,
          lectures,
        };
      })
      .filter((row) => {
        if (!q) return true;
        if (`${row.name} ${row.yearLabel} ${row.branchLabel}`.toLowerCase().includes(q)) return true;
        return row.rawEntries.some((e) =>
          `${e.subjectCode} ${e.subjectName || ''} ${e.roomCode} ${e.facultyName || ''}`.toLowerCase().includes(q)
        );
      })
      .sort((a, b) => {
        if (sortBy === 'NAME_DESC') return b.name.localeCompare(a.name, undefined, { numeric: true });
        if (sortBy === 'YEAR_ASC') return a.yearOrder - b.yearOrder || a.name.localeCompare(b.name, undefined, { numeric: true });
        if (sortBy === 'YEAR_DESC') return b.yearOrder - a.yearOrder || a.name.localeCompare(b.name, undefined, { numeric: true });
        if (sortBy === 'SLOTS_DESC') return b.totalSlots - a.totalSlots || a.name.localeCompare(b.name, undefined, { numeric: true });
        if (sortBy === 'SLOTS_ASC') return a.totalSlots - b.totalSlots || a.name.localeCompare(b.name, undefined, { numeric: true });
        if (sortBy === 'CLASHES_DESC') return b.clashes - a.clashes || b.totalSlots - a.totalSlots || a.name.localeCompare(b.name, undefined, { numeric: true });
        return a.name.localeCompare(b.name, undefined, { numeric: true });
      });
  }, [entries, baseSections, recordByName, searchQuery, sortBy, slotFilter]);

  const totalClashes = useMemo(() => sectionRows.reduce((sum, r) => sum + r.clashes, 0), [sectionRows]);
  const allCollapsed = sectionRows.length > 0 && sectionRows.every((r) => collapsed[r.name]);

  const toggleAllCollapsed = () => {
    if (allCollapsed) {
      setCollapsed({});
    } else {
      const next: Record<string, boolean> = {};
      for (const r of sectionRows) next[r.name] = true;
      setCollapsed(next);
    }
  };

  const activeCohortValue =
    cohortOptions.length === 0
      ? ''
      : scopeMode === 'FILTERS'
        ? '__ALL__'
        : cohortOptions.some((option) => option.value === selectedCohort)
          ? selectedCohort
          : '__ALL__';

  return (
    <div className="space-y-4">
      {/* Unified Cohort Stack Controls Card */}
      <div className="bg-card p-3.5 rounded-2xl border border-border shadow-xs space-y-2.5">
        {/* Row 1: Year / Branch / Shift / Cohort Selector + Counts + Expand/Collapse + Layout */}
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <div className="p-2 bg-primary/10 rounded-xl text-primary border border-primary/20 shrink-0">
              <Layers className="w-4 h-4" />
            </div>
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <span className="text-[10px] font-black uppercase tracking-wider text-muted-foreground hidden sm:inline">
                Cohort Stack:
              </span>

              {effectiveYearOptions.length > 0 && (
                <select
                  aria-label="Filter by Year"
                  title="Show all sections in selected academic year"
                  value={scopeMode === 'FILTERS' ? yearFilter : 'ALL'}
                  onChange={(e) => setYearFilter(e.target.value)}
                  className="h-9 bg-background border border-border text-foreground px-2.5 rounded-xl text-xs font-bold shadow-2xs cursor-pointer"
                >
                  <option value="ALL">All Years</option>
                  {effectiveYearOptions.map((opt) => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                </select>
              )}

              {effectiveBranchOptions.length > 0 && (
                <select
                  aria-label="Filter by Branch"
                  title="Show all sections in selected branch"
                  value={scopeMode === 'FILTERS' ? branchFilter : 'ALL'}
                  onChange={(e) => setBranchFilter(e.target.value)}
                  className="h-9 bg-background border border-border text-foreground px-2.5 rounded-xl text-xs font-bold shadow-2xs cursor-pointer max-w-[200px]"
                >
                  <option value="ALL">All Branches</option>
                  {effectiveBranchOptions.map((opt) => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                </select>
              )}

              {shiftOptions.length > 1 && (
                <select
                  aria-label="Filter by Shift"
                  title="Filter by shift"
                  value={scopeMode === 'FILTERS' ? shiftFilter : 'ALL'}
                  onChange={(e) => setShiftFilter(e.target.value)}
                  className="h-9 bg-background border border-border text-foreground px-2.5 rounded-xl text-xs font-bold shadow-2xs cursor-pointer"
                >
                  <option value="ALL">All Shifts</option>
                  {shiftOptions.map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
              )}

              <div className="flex flex-wrap items-center gap-1.5">
                <label htmlFor="cohort-select" className="text-xs font-bold text-foreground whitespace-nowrap">
                  Active Cohort:
                </label>
                <select
                  id="cohort-select"
                  value={activeCohortValue}
                  onChange={(e) => {
                    const val = e.target.value;
                    if (val === '__ALL__') {
                      setScopeMode('FILTERS');
                    } else {
                      setScopeMode('COHORT');
                      setSelectedCohort(val);
                    }
                  }}
                  disabled={cohortOptions.length === 0}
                  className="h-9 bg-background border border-border text-foreground px-2.5 !pr-7 rounded-xl text-xs font-bold shadow-2xs focus:outline-none focus:ring-1 focus:ring-primary cursor-pointer disabled:opacity-50 max-w-[260px]"
                >
                  {cohortOptions.length === 0 ? (
                    <option value="">No configured cohorts</option>
                  ) : (
                    <option value="__ALL__">All matching sections</option>
                  )}
                  {cohortOptions.map((opt) => (
                    <option key={opt.value} value={opt.value} className="bg-background text-foreground">
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              {cohortOptions.length === 0 && (
                <p className="text-xs text-muted-foreground" role="status">
                  No configured year, branch, and shift cohorts are available for this institution.
                </p>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs font-mono font-bold text-foreground bg-muted border border-border px-2.5 py-1 rounded-xl whitespace-nowrap">
              {sectionRows.length} / {baseSections.length} sections
            </span>
            {totalClashes > 0 && (
              <span className="inline-flex items-center gap-1 text-xs font-bold px-2.5 py-1 rounded-xl bg-rose-500/10 text-rose-700 dark:text-rose-300 border border-rose-500/30 whitespace-nowrap">
                <AlertTriangle className="w-3.5 h-3.5" />
                {totalClashes} clash{totalClashes === 1 ? '' : 'es'}
              </span>
            )}
            <button
              type="button"
              onClick={toggleAllCollapsed}
              disabled={sectionRows.length === 0}
              className="h-8 px-2.5 rounded-xl border border-border bg-background hover:bg-muted text-xs font-bold text-foreground inline-flex items-center gap-1 cursor-pointer disabled:opacity-50 whitespace-nowrap"
              title={allCollapsed ? 'Expand all sections' : 'Collapse all sections'}
            >
              {allCollapsed ? <ChevronsUpDown className="w-3.5 h-3.5" /> : <ChevronsDownUp className="w-3.5 h-3.5" />}
              <span>{allCollapsed ? 'Expand all' : 'Collapse all'}</span>
            </button>
            <div className="inline-flex p-0.5 rounded-xl bg-muted border border-border" role="group" aria-label="Stack column layout">
              <button
                type="button"
                aria-label="Single column layout"
                aria-pressed={layout === '1'}
                onClick={() => setLayout('1')}
                className={`p-1.5 rounded-lg cursor-pointer ${
                  layout === '1' ? 'bg-primary text-primary-foreground shadow-2xs' : 'text-slate-600 dark:text-slate-300 hover:text-foreground'
                }`}
              >
                <Rows2 className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                aria-label="Two column layout"
                aria-pressed={layout === '2'}
                onClick={() => setLayout('2')}
                className={`p-1.5 rounded-lg cursor-pointer ${
                  layout === '2' ? 'bg-primary text-primary-foreground shadow-2xs' : 'text-slate-600 dark:text-slate-300 hover:text-foreground'
                }`}
              >
                <Columns2 className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>

        {/* Row 2: Search + Slot Filter Pills + Sort */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2.5 border-t border-border">
          <div className="relative flex-1 min-w-[200px] max-w-sm">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
            <input
              type="text"
              aria-label="Search cohort sections, subjects, rooms, or faculty"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search section, subject, room, or faculty…"
              className="w-full h-9 !pl-8 !pr-3 rounded-xl border border-border bg-background text-xs font-medium text-foreground placeholder:text-slate-500"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div role="radiogroup" aria-label="Filter slots by type" className="inline-flex p-0.5 rounded-xl bg-muted border border-border gap-0.5">
              {([
                ['ALL', 'All'],
                ['LECTURES', 'Lectures'],
                ['LABS', 'Labs'],
                ['CLASHES', 'Clashes'],
              ] as const).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  role="radio"
                  aria-checked={slotFilter === key}
                  onClick={() => setSlotFilter(key)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-bold cursor-pointer whitespace-nowrap transition-colors ${
                    slotFilter === key
                      ? 'bg-primary text-primary-foreground shadow-2xs font-extrabold'
                      : 'text-slate-600 dark:text-slate-300 hover:text-foreground'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <select
              aria-label="Sort cohort sections"
              title="Sort cohort sections"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as StackSort)}
              className="h-9 rounded-xl border border-border bg-background px-2.5 text-xs font-bold text-foreground cursor-pointer"
            >
              <option value="NAME_ASC">Sort: Name A–Z</option>
              <option value="NAME_DESC">Sort: Name Z–A</option>
              <option value="YEAR_ASC">Sort: Year (I→IV)</option>
              <option value="YEAR_DESC">Sort: Year (IV→I)</option>
              <option value="SLOTS_DESC">Sort: Most slots</option>
              <option value="SLOTS_ASC">Sort: Fewest slots</option>
              <option value="CLASHES_DESC">Sort: Most clashes</option>
            </select>
          </div>
        </div>
      </div>

      {/* Stacked Sections List */}
      {sectionRows.length === 0 ? (
        <div className="p-8 text-center rounded-2xl border border-dashed border-border bg-card text-xs text-muted-foreground">
          {baseSections.length === 0
            ? 'No sections match the selected year, branch, or cohort.'
            : 'No sections match the current search filter.'}
        </div>
      ) : (
        <div className={layout === '2' ? 'grid grid-cols-1 xl:grid-cols-2 gap-4 items-start' : 'space-y-4'}>
          {sectionRows.map((row) => {
            const isCollapsed = Boolean(collapsed[row.name]);
            return (
              <div
                key={row.name}
                className="space-y-2.5 p-3.5 sm:p-4 bg-card rounded-2xl border border-border shadow-xs min-w-0"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => setCollapsed((prev) => ({ ...prev, [row.name]: !prev[row.name] }))}
                    aria-expanded={!isCollapsed}
                    className="flex items-center gap-2 text-left cursor-pointer group min-w-0"
                  >
                    <Grid className="w-4 h-4 text-primary shrink-0" />
                    <h3 className="text-sm font-black text-foreground group-hover:text-primary transition-colors truncate">
                      {row.name}
                    </h3>
                    {(row.yearLabel || row.branchLabel) && (
                      <span className="text-[10.5px] font-semibold text-slate-600 dark:text-slate-400 hidden sm:inline truncate">
                        {[row.yearLabel, row.branchLabel].filter(Boolean).join(' · ')}
                      </span>
                    )}
                    {isCollapsed ? (
                      <ChevronDown className="w-4 h-4 text-muted-foreground shrink-0" />
                    ) : (
                      <ChevronUp className="w-4 h-4 text-muted-foreground shrink-0" />
                    )}
                  </button>
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-bold">
                    <span className="font-mono px-2 py-0.5 rounded-full bg-primary/10 text-primary">
                      {slotFilter === 'ALL' ? `${row.totalSlots} slots` : `${row.filteredEntries.length} / ${row.totalSlots} shown`}
                    </span>
                    {row.labs > 0 && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-800 dark:text-indigo-300">
                        <FlaskConical className="w-3 h-3" />
                        {row.labs} labs
                      </span>
                    )}
                    {row.clashes > 0 && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-rose-500/10 text-rose-700 dark:text-rose-300">
                        <AlertTriangle className="w-3 h-3" />
                        {row.clashes} clashes
                      </span>
                    )}
                  </div>
                </div>
                {!isCollapsed && (
                  <TimetableGrid
                    sectionName={row.name}
                    entries={row.filteredEntries}
                    onCellClick={onCellClick}
                    hideHeader={true}
                    hideToolbar={true}
                    hideRoster={true}
                    compact={true}
                    subjectList={subjectList}
                    timeSlots={timeSlots}
                    periodConfigs={periodConfigs}
                  />
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
