'use client';

import React, { useState, useMemo } from 'react';
import { downloadRows } from '../StudioResultsTable';
import { getSavedState, saveState } from '@/lib/persistence';
import {
  Search,
  Play,
  Clock,
  ArrowRight,
  User,
  LayoutGrid,
  List,
} from 'lucide-react';
import {
  DrillScenarioId,
  FacultyEntity,
  DisruptionScope,
  SubstitutionStrategy,
  TimetableSlot,
} from './types';

interface FacultyIncidentPanelProps {
  assignments?: TimetableSlot[];
  facultyList: FacultyEntity[];
  selectedFacultyName: string;
  setSelectedFacultyName: (val: string) => void;
  onTriggerScenario: (
    scenarioType: DrillScenarioId,
    targetCode?: string,
    affectedSections?: string[],
    extra?: Record<string, any>
  ) => Promise<void>;
  loading: boolean;
  activeScenarioId: string | null;
  onNavigateToSubstituteTab?: () => void;
}

export function FacultyIncidentPanel({
  assignments = [],
  facultyList,
  selectedFacultyName: _selectedFacultyName,
  setSelectedFacultyName,
  onTriggerScenario,
  loading,
  activeScenarioId: _activeScenarioId,
  onNavigateToSubstituteTab,
}: FacultyIncidentPanelProps) {
  // Global leave parameters (persisted)
  const [scope, setScopeState] = useState<DisruptionScope>(() => getSavedState<DisruptionScope>('vfstr_disrupt_fac_scope', 'TODAY', 'TODAY'));
  const [strategy, setStrategyState] = useState<SubstitutionStrategy>(() => getSavedState<SubstitutionStrategy>('vfstr_disrupt_fac_strategy', 'AUTO_SUBSTITUTE', 'AUTO_SUBSTITUTE'));
  const [leaveReason] = useState<string>('Emergency Medical Leave');
  const [sendWhatsAppAlert, setSendWhatsAppAlert] = useState<boolean>(true);
  const setScope = (v: DisruptionScope) => { setScopeState(v); saveState('vfstr_disrupt_fac_scope', v, 'TODAY'); };
  const setStrategy = (v: SubstitutionStrategy) => { setStrategyState(v); saveState('vfstr_disrupt_fac_strategy', v, 'AUTO_SUBSTITUTE'); };

  // Table search & filters (persisted)
  const [searchQuery, setSearchQuery] = useState('');
  const [cadreFilter, setCadreFilterState] = useState<'ALL' | 'PROF' | 'ASSOC' | 'ASST'>(() => getSavedState<'ALL' | 'PROF' | 'ASSOC' | 'ASST'>('vfstr_disrupt_fac_cadre', 'ALL', 'ALL'));
  const [deptFilter, setDeptFilterState] = useState<string>(() => getSavedState<string>('vfstr_disrupt_fac_dept', 'ALL', 'ALL'));
  const [loadFilter, setLoadFilterState] = useState<'ALL' | 'TEACHING' | 'HEADROOM'>(() => getSavedState<'ALL' | 'TEACHING' | 'HEADROOM'>('vfstr_disrupt_fac_load', 'ALL', 'ALL'));
  const [sortBy, setSortByState] = useState<'name' | 'headroom_desc' | 'workload_desc' | 'workload_asc' | 'classes_desc'>(() =>
    getSavedState<'name' | 'headroom_desc' | 'workload_desc' | 'workload_asc' | 'classes_desc'>('vfstr_disrupt_fac_sort', 'headroom_desc', 'headroom_desc')
  );
  const [viewMode, setViewModeState] = useState<'table' | 'grid'>(() =>
    getSavedState<'table' | 'grid'>('vfstr_disrupt_fac_view', 'table', 'table')
  );
  const setViewMode = (v: 'table' | 'grid') => { setViewModeState(v); saveState('vfstr_disrupt_fac_view', v, 'table'); };
  const setCadreFilter = (v: 'ALL' | 'PROF' | 'ASSOC' | 'ASST') => { setCadreFilterState(v); saveState('vfstr_disrupt_fac_cadre', v, 'ALL'); };
  const setDeptFilter = (v: string) => { setDeptFilterState(v); saveState('vfstr_disrupt_fac_dept', v, 'ALL'); };
  const setLoadFilter = (v: 'ALL' | 'TEACHING' | 'HEADROOM') => { setLoadFilterState(v); saveState('vfstr_disrupt_fac_load', v, 'ALL'); };
  const setSortBy = (v: 'name' | 'headroom_desc' | 'workload_desc' | 'workload_asc' | 'classes_desc') => { setSortByState(v); saveState('vfstr_disrupt_fac_sort', v, 'headroom_desc'); };

  const activeFiltersCount = Number(Boolean(searchQuery.trim())) + Number(cadreFilter !== 'ALL') + Number(deptFilter !== 'ALL') + Number(loadFilter !== 'ALL');
  const resetFilters = () => {
    setSearchQuery('');
    setCadreFilter('ALL');
    setDeptFilter('ALL');
    setLoadFilter('ALL');
    setSortBy('headroom_desc');
  };

  const deptOptions = useMemo(() =>
    Array.from(new Set(facultyList.map((f) => String(f.department || 'General').trim()).filter(Boolean))).sort((a, b) => a.localeCompare(b)),
    [facultyList]
  );

  const classesByFaculty = useMemo(() => {
    const map = new Map<string, TimetableSlot[]>();
    for (const entry of assignments) {
      const names = Array.isArray(entry.facultyNames)
        ? entry.facultyNames
        : Array.isArray(entry.faculty)
        ? entry.faculty
        : [entry.faculty || entry.facultyName || ''];
      for (const n of names) {
        const key = String(n || '').trim();
        if (!key) continue;
        const list = map.get(key) || [];
        list.push(entry);
        map.set(key, list);
      }
    }
    return map;
  }, [assignments]);

  // Filter & sort faculty list
  const filteredFaculty = useMemo(() => {
    return facultyList
      .filter((f) => {
        const cadre = (f.cadre || '').toLowerCase();
        const isAssoc = cadre.includes('assoc');
        const isAsst = cadre.includes('asst') || cadre.includes('assistant');
        const isFullProf = (cadre.includes('prof') || f.name.toLowerCase().includes('dr.')) && !isAssoc && !isAsst;

        if (cadreFilter === 'PROF' && !isFullProf) return false;
        if (cadreFilter === 'ASSOC' && !isAssoc) return false;
        if (cadreFilter === 'ASST' && !isAsst) return false;
        if (deptFilter !== 'ALL' && String(f.department || 'General').trim() !== deptFilter) return false;
        const classCount = (classesByFaculty.get(f.name) || []).length;
        if (loadFilter === 'TEACHING' && classCount === 0) return false;
        if (loadFilter === 'HEADROOM' && (f.headroom ?? 0) <= 0) return false;

        if (searchQuery.trim()) {
          const q = searchQuery.toLowerCase().trim();
          const matchName = f.name.toLowerCase().includes(q);
          const matchId = String(f.id ?? '').toLowerCase().includes(q);
          const matchDept = (f.department || '').toLowerCase().includes(q);
          const matchCadre = cadre.includes(q);
          if (!matchName && !matchId && !matchDept && !matchCadre) return false;
        }

        return true;
      })
      .sort((a, b) => {
        if (sortBy === 'headroom_desc') return (b.headroom ?? 0) - (a.headroom ?? 0);
        if (sortBy === 'workload_desc') return (b.weekly_hours ?? 0) - (a.weekly_hours ?? 0);
        if (sortBy === 'workload_asc') return (a.weekly_hours ?? 0) - (b.weekly_hours ?? 0);
        if (sortBy === 'classes_desc') return (classesByFaculty.get(b.name) || []).length - (classesByFaculty.get(a.name) || []).length;
        return a.name.localeCompare(b.name, undefined, { sensitivity: 'base' });
      });
  }, [facultyList, cadreFilter, deptFilter, loadFilter, classesByFaculty, searchQuery, sortBy]);

  return (
    <div className="studio-operations font-sans text-xs w-full max-w-full">
      {/* Single unified Faculty card: scope + strategy + search + filters + sort + view toggle */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-2xs overflow-hidden">
        <div className="p-3 bg-slate-50/70 dark:bg-slate-800/40 border-b border-slate-200/90 dark:border-slate-800 space-y-2.5">
          {/* Row 1: Scope & strategy */}
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-600 dark:text-slate-400 flex items-center gap-1 shrink-0">
                <Clock className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" /> Scope:
              </span>
              <div
                role="radiogroup"
                aria-label="Absence scope"
                className="inline-flex p-0.5 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold gap-0.5"
              >
                {(
                  [
                    { id: 'IMMEDIATE', label: '1 period' },
                    { id: 'TODAY', label: 'Full day' },
                    { id: 'REST_OF_WEEK', label: 'Rest of week' },
                    { id: 'FULL_WEEK', label: 'Full week' },
                  ] as const
                ).map(({ id, label }) => (
                  <button
                    key={id}
                    type="button"
                    role="radio"
                    aria-checked={scope === id}
                    onClick={() => setScope(id)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap focus:outline-none focus:ring-2 focus:ring-amber-600 ${
                      scope === id
                        ? 'bg-amber-700 text-white shadow-xs'
                        : 'text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Contingency strategy"
                value={strategy}
                onChange={(e) => setStrategy(e.target.value as any)}
                className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 text-xs font-bold rounded-xl px-2.5 py-1.5 outline-none focus:ring-2 focus:ring-amber-600 cursor-pointer"
              >
                <option value="AUTO_SUBSTITUTE">Strategy: Auto substitute</option>
                <option value="AMALGAMATE" disabled>Merge parallel classes (soon)</option>
                <option value="RESCHEDULE" disabled>Reschedule slot (soon)</option>
              </select>

              <label className="flex items-center gap-1.5 text-xs text-slate-700 dark:text-slate-300 font-semibold cursor-pointer whitespace-nowrap">
                <input
                  type="checkbox"
                  checked={sendWhatsAppAlert}
                  onChange={(e) => setSendWhatsAppAlert(e.target.checked)}
                  className="rounded text-amber-600 focus:ring-amber-600 w-4 h-4 cursor-pointer"
                />
                <span>Preview alert</span>
              </label>

              {onNavigateToSubstituteTab && (
                <button
                  type="button"
                  onClick={onNavigateToSubstituteTab}
                  className="inline-flex items-center gap-1 text-xs font-bold text-amber-700 dark:text-amber-400 hover:underline cursor-pointer whitespace-nowrap"
                >
                  <span>Dispatcher</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              )}

              <button type="button" className="studio-button" onClick={()=>downloadRows('filtered_faculty',filteredFaculty,[{key:'name',label:'Name',value:r=>r.name},{key:'cadre',label:'Cadre',value:r=>r.cadre || ''},{key:'hours',label:'Weekly hours',value:r=>r.weekly_hours || 0},{key:'headroom',label:'Hours available',value:r=>r.headroom || 0}])}>Export CSV</button>
            </div>
          </div>

          {/* Row 2: Search, filters, sort & view toggle */}
          <div className="pt-2 border-t border-slate-200/70 dark:border-slate-700/70 flex flex-col md:flex-row md:items-center justify-between gap-2.5">
            <div className="relative flex-1 max-w-md">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
            <input
              type="text"
              aria-label="Search faculty"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search faculty name, department, or cadre..."
              className="w-full !pl-9 !pr-3 py-1.5 bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700 text-xs text-slate-900 dark:text-white placeholder:text-slate-500 dark:placeholder:text-slate-400 outline-none focus:ring-2 focus:ring-amber-600"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Apple HIG Segmented Control for Cadre */}
            <div
              role="radiogroup"
              aria-label="Filter faculty by cadre"
              className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold gap-1"
            >
              {(['ALL', 'PROF', 'ASSOC', 'ASST'] as const).map((c) => (
                <button
                  key={c}
                  type="button"
                  role="radio"
                  aria-checked={cadreFilter === c}
                  onClick={() => setCadreFilter(c)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap focus:outline-none focus:ring-2 focus:ring-amber-600 ${
                    cadreFilter === c
                      ? 'bg-amber-700 text-white shadow-xs'
                      : 'text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  {c === 'ALL' ? 'All Cadres' : c === 'PROF' ? 'Professors' : c === 'ASSOC' ? 'Associate' : 'Assistant'}
                </button>
              ))}
            </div>

            {deptOptions.length > 1 && (
              <select
                aria-label="Filter faculty by department"
                value={deptFilter}
                onChange={(e) => setDeptFilter(e.target.value)}
                className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-xs font-bold rounded-xl px-2.5 py-1.5 outline-none cursor-pointer max-w-[170px]"
              >
                <option value="ALL">All depts</option>
                {deptOptions.map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
            )}

            <select
              aria-label="Filter faculty availability"
              value={loadFilter}
              onChange={(e) => setLoadFilter(e.target.value as 'ALL' | 'TEACHING' | 'HEADROOM')}
              className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-xs font-bold rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
            >
              <option value="ALL">All ({facultyList.length})</option>
              <option value="TEACHING">With classes</option>
              <option value="HEADROOM">Has headroom</option>
            </select>

            <select
              aria-label="Sort faculty"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as 'name' | 'headroom_desc' | 'workload_desc' | 'workload_asc' | 'classes_desc')}
              className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-xs font-bold rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
            >
              <option value="headroom_desc">Sort: Most available</option>
              <option value="workload_desc">Workload: High → Low</option>
              <option value="workload_asc">Workload: Low → High</option>
              <option value="classes_desc">Classes: Most first</option>
              <option value="name">Name: A–Z</option>
            </select>

            <div className="inline-flex rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 p-0.5" role="group" aria-label="Faculty view mode">
              <button
                type="button"
                aria-label="Grid view"
                aria-pressed={viewMode === 'grid'}
                onClick={() => setViewMode('grid')}
                className={`p-1.5 rounded-lg cursor-pointer ${viewMode === 'grid' ? 'bg-amber-700 text-white' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'}`}
              >
                <LayoutGrid className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                aria-label="Table view"
                aria-pressed={viewMode === 'table'}
                onClick={() => setViewMode('table')}
                className={`p-1.5 rounded-lg cursor-pointer ${viewMode === 'table' ? 'bg-amber-700 text-white' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'}`}
              >
                <List className="w-3.5 h-3.5" />
              </button>
            </div>

            {activeFiltersCount > 0 && (
              <button type="button" onClick={resetFilters} className="text-xs font-bold text-primary hover:underline cursor-pointer px-1.5 whitespace-nowrap">
                Reset ({activeFiltersCount})
              </button>
            )}
          </div>
          </div>
        </div>

        {/* Faculty Grid or Table */}
        {viewMode === 'grid' ? (
          <div className="p-3 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-2.5 max-h-[600px] overflow-y-auto custom-scrollbar">
            {filteredFaculty.length === 0 ? (
              <div className="col-span-full py-12 text-center text-slate-600 dark:text-slate-400">
                No faculty found matching current search/filter.
              </div>
            ) : (
              filteredFaculty.map((fac) => {
                const maxHours = fac.max_hours || 14;
                const assigned = fac.weekly_hours ?? 0;
                const headroom = Math.max(0, maxHours - assigned);
                const facClasses = (classesByFaculty.get(fac.name) || []).length;
                return (
                  <div key={fac.name} className="p-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800/70 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-extrabold text-xs text-slate-900 dark:text-white truncate">{fac.name}</div>
                        <div className="text-[10.5px] text-slate-600 dark:text-slate-400 truncate">{fac.department || 'General'} · #{String(fac.id || 'FAC').padStart(3, '0')}</div>
                      </div>
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded-md bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 whitespace-nowrap shrink-0">
                        {fac.cadre || 'Faculty'}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-[11px] font-mono">
                      <span className="font-bold text-slate-800 dark:text-slate-200">{assigned}/{maxHours}h · {facClasses} slots</span>
                      <span className="font-bold text-emerald-700 dark:text-emerald-400">+{headroom}h</span>
                    </div>
                    <progress aria-label={`${fac.name} workload`} value={assigned} max={maxHours} className="w-full h-1.5" />
                    <button
                      type="button"
                      disabled={loading}
                      onClick={() => {
                        setSelectedFacultyName(fac.name);
                        onTriggerScenario('faculty_absence', fac.name, [], { reason: leaveReason, scope, strategy, whatsapp: sendWhatsAppAlert });
                      }}
                      className="w-full py-1.5 px-2.5 rounded-lg bg-amber-700 hover:bg-amber-800 text-white font-bold text-[10.5px] cursor-pointer disabled:opacity-50 inline-flex items-center justify-center gap-1"
                    >
                      <Play className="w-3 h-3" /> Preview cover
                    </button>
                  </div>
                );
              })
            )}
          </div>
        ) : (
        <div className="overflow-x-auto max-h-[580px] overflow-y-auto custom-scrollbar">
          <table className="w-full text-left border-collapse">
            <thead className="sticky top-0 z-10 bg-slate-100/90 dark:bg-slate-800/90 backdrop-blur-xs text-[10px] font-black uppercase tracking-wider text-slate-600 border-b border-slate-200 dark:border-slate-700">
              <tr>
                <th className="py-2.5 px-3">Faculty Instructor</th>
                <th className="py-2.5 px-3">Academic Cadre</th>
                <th className="py-2.5 px-3">Department</th>
                <th className="py-2.5 px-3">Policy Workload &amp; Headroom</th>
                <th className="py-2.5 px-3">Assigned classes</th>
                <th className="py-2.5 px-3 text-right">Emergency Leave Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {filteredFaculty.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-slate-400">
                    No faculty found matching current search/filter.
                  </td>
                </tr>
              ) : (
                filteredFaculty.map((fac) => {
                  const maxHours = fac.max_hours || 14;
                  const assigned = fac.weekly_hours ?? 0;
                  const headroom = Math.max(0, maxHours - assigned);

                  return (
                    <tr
                      key={fac.name}
                      className="hover:bg-slate-50/80 dark:hover:bg-slate-800/50 transition-colors"
                    >
                      {/* Name */}
                      <td className="py-2.5 px-3">
                        <div className="flex items-center gap-2">
                          <div className="p-1.5 rounded-lg bg-amber-50 dark:bg-amber-950/60 text-amber-600 border border-amber-200 dark:border-amber-800 shrink-0">
                            <User className="w-3.5 h-3.5" />
                          </div>
                          <div>
                            <span className="font-extrabold text-slate-900 dark:text-white text-xs">
                              {fac.name}
                            </span>
                            <span className="block text-[10px] text-slate-600 dark:text-slate-400">
                              ID: #{String(fac.id || 'FAC').padStart(3, '0')}
                            </span>
                          </div>
                        </div>
                      </td>

                      {/* Cadre */}
                      <td className="py-2.5 px-3">
                        <span className="inline-flex items-center gap-1 font-bold text-[10px] px-2 py-0.5 rounded-md bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300">
                          {fac.cadre || 'Faculty'}
                        </span>
                      </td>

                      {/* Department */}
                      <td className="py-2.5 px-3 text-slate-700 dark:text-slate-300 font-medium">
                        {fac.department || 'General'}
                      </td>

                      {/* Workload Progress Bar */}
                      <td className="py-2.5 px-3">
                        <div className="w-48 space-y-1">
                          <div className="flex justify-between text-[10px] font-mono">
                            <span className="font-bold text-slate-800 dark:text-slate-200">
                              {assigned} / {maxHours} hrs
                            </span>
                            <span className="font-bold text-emerald-700 dark:text-emerald-400">
                              +{headroom}h Headroom
                            </span>
                          </div>
                          <div className="w-full h-1.5 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                            <progress aria-label={`${fac.name} workload`} value={assigned} max={maxHours} className="w-full h-1.5" />
                          </div>
                        </div>
                      </td>

                      {/* Schedule Today */}
                      <td className="py-2.5 px-3">
                        <div className="flex flex-wrap gap-1 max-w-xs">
                          {assignments.filter(entry => (Array.isArray(entry.facultyNames) ? entry.facultyNames : Array.isArray(entry.faculty) ? entry.faculty : [entry.faculty || entry.facultyName]).includes(fac.name)).slice(0,3).map((entry,index)=>(
                            <span key={index} className="inline-flex items-center rounded-md bg-slate-100 dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700 dark:text-slate-300 whitespace-nowrap">
                              {entry.day} P{entry.period} · {entry.section}
                            </span>
                          ))}
                        </div>
                      </td>

                      {/* Emergency Leave Trigger */}
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">
                        <button
                          type="button"
                          disabled={loading}
                          onClick={() => {
                            setSelectedFacultyName(fac.name);
                            onTriggerScenario('faculty_absence', fac.name, [], {
                              reason: leaveReason,
                              scope,
                              strategy,
                              whatsapp: sendWhatsAppAlert,
                            });
                          }}
                          className="px-3 py-1.5 rounded-xl bg-amber-700 hover:bg-amber-800 text-white font-bold text-[10.5px] shadow-xs cursor-pointer transition-all disabled:opacity-50 inline-flex items-center gap-1 ml-auto whitespace-nowrap"
                        >
                          <Play className="w-3 h-3 shrink-0" /> Preview cover
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
        )}
      </div>
    </div>
  );
}
