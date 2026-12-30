'use client';
import { authenticatedFetch } from '@/lib/auth';

import React, { useState, useMemo } from 'react';
import { getApiBaseUrl } from '@/lib/api';
import { StudioResultsTable, downloadRows } from '../StudioResultsTable';
import { getSavedState, saveState } from '@/lib/persistence';
import {
  ShieldCheck,
  Play,
  Search,
  CheckCircle2,
  LayoutGrid,
  List,
} from 'lucide-react';
import { DrillScenarioId, SectionEntity } from './types';

interface PedagogicalIncidentPanelProps {
  sections: SectionEntity[];
  versionId?:number;
  selectedCohort: string;
  setSelectedCohort: (val: string) => void;
  onTriggerScenario: (
    scenarioType: DrillScenarioId,
    targetCode?: string,
    affectedSections?: string[],
    extra?: Record<string, any>
  ) => Promise<void>;
  loading: boolean;
  activeScenarioId: string | null;
}

export function PedagogicalIncidentPanel({
  sections,
  versionId,
  selectedCohort: _selectedCohort,
  setSelectedCohort,
  onTriggerScenario,
  loading,
  activeScenarioId: _activeScenarioId,
}: PedagogicalIncidentPanelProps) {
  // Search & Year filter (persisted)
  const [searchQuery, setSearchQuery] = useState('');
  const [yearFilter, setYearFilterState] = useState<string>(() => getSavedState<string>('vfstr_disrupt_policy_year', 'ALL', 'ALL'));
  const [sortBy, setSortByState] = useState<'name' | 'year' | 'students_desc' | 'students_asc' | 'quota_desc' | 'quota_asc'>(() =>
    getSavedState<'name' | 'year' | 'students_desc' | 'students_asc' | 'quota_desc' | 'quota_asc'>('vfstr_disrupt_policy_sort', 'name', 'name')
  );
  const [viewMode, setViewModeState] = useState<'table' | 'grid'>(() =>
    getSavedState<'table' | 'grid'>('vfstr_disrupt_policy_view', 'table', 'table')
  );
  const setViewMode = (v: 'table' | 'grid') => { setViewModeState(v); saveState('vfstr_disrupt_policy_view', v, 'table'); };
  const setYearFilter = (v: string) => { setYearFilterState(v); saveState('vfstr_disrupt_policy_year', v, 'ALL'); };
  const setSortBy = (v: 'name' | 'year' | 'students_desc' | 'students_asc' | 'quota_desc' | 'quota_asc') => { setSortByState(v); saveState('vfstr_disrupt_policy_sort', v, 'name'); };

  const activeFiltersCount = Number(Boolean(searchQuery.trim())) + Number(yearFilter !== 'ALL');
  const resetFilters = () => {
    setSearchQuery('');
    setYearFilter('ALL');
    setSortBy('name');
  };

  const yearOptions = useMemo(() => {
    const order = ['I', 'II', 'III', 'IV', 'V'];
    return Array.from(new Set(sections.map((s) => String(s.year || '').trim()).filter((y) => y && y !== '—'))).sort(
      (a, b) => {
        const ia = order.indexOf(a);
        const ib = order.indexOf(b);
        if (ia !== -1 && ib !== -1) return ia - ib;
        if (ia !== -1) return -1;
        if (ib !== -1) return 1;
        return a.localeCompare(b, undefined, { numeric: true });
      }
    );
  }, [sections]);

  // Policy toggles
  const [lockWednesdayCounselling, setLockWednesdayCounselling] = useState(true);
  const [lockMinorsHonors, setLockMinorsHonors] = useState(true);
  const [lockFourthYearSL, setLockFourthYearSL] = useState(true);

  const [audit,setAudit]=useState<{rule:string;section:string;day:string;period:number;subject:string}[]|null>(null);
  const [auditError,setAuditError]=useState('');
  const [auditing,setAuditing]=useState(false);
  async function checkPolicies(){
    if(!versionId)return;
    setAuditing(true);setAudit(null);setAuditError('');
    try {
      const query=new URLSearchParams({version_id:String(versionId),counselling:String(lockWednesdayCounselling),minors:String(lockMinorsHonors),self_learning:String(lockFourthYearSL)});
      const response=await authenticatedFetch(getApiBaseUrl()+'/api/v1/agent/reports/policy-audit?'+query);
      if(!response.ok)throw new Error('Could not audit the selected timetable.');
      const data=await response.json();
      setAudit(data.findings);
    }catch(e){setAuditError(e instanceof Error?e.message:'Policy audit failed.');}
    finally{setAuditing(false);}
  }

  // Filter & sort sections
  const filteredSections = useMemo(() => {
    return sections
      .filter((s) => {
        const name = s.name.toUpperCase();
        if (yearFilter !== 'ALL' && String(s.year || '').trim() !== yearFilter) return false;

        if (searchQuery.trim()) {
          const q = searchQuery.toLowerCase().trim();
          if (!name.toLowerCase().includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) => {
        if (sortBy === 'year') return String(a.year || '').localeCompare(String(b.year || '')) || a.name.localeCompare(b.name, undefined, { numeric: true });
        if (sortBy === 'students_desc') return (b.student_count || 0) - (a.student_count || 0);
        if (sortBy === 'students_asc') return (a.student_count || 0) - (b.student_count || 0);
        if (sortBy === 'quota_desc') return (b.quota_hours || 0) - (a.quota_hours || 0);
        if (sortBy === 'quota_asc') return (a.quota_hours || 0) - (b.quota_hours || 0);
        return a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' });
      });
  }, [sections, yearFilter, searchQuery, sortBy]);

  return (
    <div className="studio-operations space-y-3 font-sans text-xs w-full max-w-full">
      {auditError&&<p role="alert" className="studio-error">{auditError}</p>}
      {audit&&<StudioResultsTable title="Protected period audit" rows={audit} filename="protected_periods" emptyMessage="No findings for the selected checks." columns={[
        {key:'rule',label:'Rule',value:r=>r.rule},{key:'section',label:'Section',value:r=>r.section},
        {key:'day',label:'Day',value:r=>r.day},{key:'period',label:'Period',value:r=>r.period},{key:'subject',label:'Subject',value:r=>r.subject}
      ]}/>}

      {/* Single unified Policies card: audit checks + search + filters + sort + view toggle */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-2xs overflow-hidden">
        <div className="p-3 bg-slate-50/70 dark:bg-slate-800/40 border-b border-slate-200/90 dark:border-slate-800 space-y-2.5">
          {/* Row 1: Policy audit checks & run */}
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex flex-wrap items-center gap-3">
              <span className="text-[11px] font-extrabold uppercase tracking-wider text-slate-600 dark:text-slate-400 flex items-center gap-1 shrink-0">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-700 dark:text-emerald-400" /> Audit checks:
              </span>
              <label className="flex items-center gap-1.5 text-xs text-slate-700 dark:text-slate-300 font-semibold cursor-pointer whitespace-nowrap">
                <input
                  type="checkbox"
                  checked={lockWednesdayCounselling}
                  onChange={(e) => setLockWednesdayCounselling(e.target.checked)}
                  className="rounded text-emerald-700 focus:ring-emerald-600 w-4 h-4 cursor-pointer"
                />
                <span>Counselling</span>
              </label>
              <label className="flex items-center gap-1.5 text-xs text-slate-700 dark:text-slate-300 font-semibold cursor-pointer whitespace-nowrap">
                <input
                  type="checkbox"
                  checked={lockMinorsHonors}
                  onChange={(e) => setLockMinorsHonors(e.target.checked)}
                  className="rounded text-emerald-700 focus:ring-emerald-600 w-4 h-4 cursor-pointer"
                />
                <span>Minors &amp; Honors</span>
              </label>
              <label className="flex items-center gap-1.5 text-xs text-slate-700 dark:text-slate-300 font-semibold cursor-pointer whitespace-nowrap">
                <input
                  type="checkbox"
                  checked={lockFourthYearSL}
                  onChange={(e) => setLockFourthYearSL(e.target.checked)}
                  className="rounded text-emerald-700 focus:ring-emerald-600 w-4 h-4 cursor-pointer"
                />
                <span>Self-learning</span>
              </label>
            </div>

            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-slate-600 dark:text-slate-400 whitespace-nowrap">{filteredSections.length} / {sections.length} sections</span>
              <button type="button" className="studio-button" onClick={()=>downloadRows('section_policy_report',filteredSections,[{key:'name',label:'Section',value:r=>r.name},{key:'year',label:'Year',value:r=>r.year || ''},{key:'students',label:'Students',value:r=>r.student_count || 0},{key:'quota',label:'Weekly quota',value:r=>r.quota_hours || 0}])}>Export CSV</button>
              <button
                type="button"
                disabled={loading||auditing||!versionId}
                onClick={()=>void checkPolicies()}
                className="px-3 py-1.5 min-h-9 rounded-xl bg-slate-800 hover:bg-slate-900 dark:bg-slate-700 dark:hover:bg-slate-600 text-white font-bold text-xs shadow-xs cursor-pointer transition-all disabled:opacity-50 inline-flex items-center gap-1 whitespace-nowrap"
              >
                <Play className="w-3 h-3" /> {auditing ? 'Auditing…' : 'Run audit'}
              </button>
            </div>
          </div>

          {/* Row 2: Search, year filters, sort & view toggle */}
          <div className="pt-2 border-t border-slate-200/70 dark:border-slate-700/70 flex flex-col md:flex-row md:items-center justify-between gap-2.5">
            <div className="relative flex-1 max-w-md">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
            <input
              type="text"
              aria-label="Search student sections"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search student cohort..."
              className="w-full !pl-9 !pr-3 py-1.5 bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700 text-xs text-slate-900 dark:text-white placeholder:text-slate-500 dark:placeholder:text-slate-400 outline-none focus:ring-2 focus:ring-emerald-600"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Apple HIG Segmented Control for Academic Year */}
            <div
              role="radiogroup"
              aria-label="Filter sections by academic cohort year"
              className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold gap-1"
            >
              {(['ALL', ...yearOptions]).map((y) => (
                <button
                  key={y}
                  type="button"
                  role="radio"
                  aria-checked={yearFilter === y}
                  onClick={() => setYearFilter(y)}
                  className={`px-3 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap focus:outline-none focus:ring-2 focus:ring-emerald-600 ${
                    yearFilter === y
                      ? 'bg-emerald-700 text-white shadow-xs'
                      : 'text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  {y === 'ALL' ? `All (${sections.length})` : `Year ${y}`}
                </button>
              ))}
            </div>

            <select
              aria-label="Sort sections"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as 'name' | 'year' | 'students_desc' | 'students_asc' | 'quota_desc' | 'quota_asc')}
              className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-xs font-bold rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
            >
              <option value="name">Sort: Section A–Z</option>
              <option value="year">Year: I → V</option>
              <option value="students_desc">Students: High → Low</option>
              <option value="students_asc">Students: Low → High</option>
              <option value="quota_desc">Slots: High → Low</option>
              <option value="quota_asc">Slots: Low → High</option>
            </select>

            <div className="inline-flex rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 p-0.5" role="group" aria-label="Section view mode">
              <button
                type="button"
                aria-label="Grid view"
                aria-pressed={viewMode === 'grid'}
                onClick={() => setViewMode('grid')}
                className={`p-1.5 rounded-lg cursor-pointer ${viewMode === 'grid' ? 'bg-emerald-700 text-white' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'}`}
              >
                <LayoutGrid className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                aria-label="Table view"
                aria-pressed={viewMode === 'table'}
                onClick={() => setViewMode('table')}
                className={`p-1.5 rounded-lg cursor-pointer ${viewMode === 'table' ? 'bg-emerald-700 text-white' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'}`}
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

        {/* Sections Grid or Table */}
        {viewMode === 'grid' ? (
          <div className="p-3 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-2.5 max-h-[600px] overflow-y-auto custom-scrollbar">
            {filteredSections.length === 0 ? (
              <div className="col-span-full py-12 text-center text-slate-600 dark:text-slate-400">
                No student sections found matching criteria.
              </div>
            ) : (
              filteredSections.map((sec) => (
                <div key={sec.name} className="p-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800/70 space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-extrabold font-mono text-xs text-slate-900 dark:text-white">{sec.name}</span>
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-md bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 whitespace-nowrap">
                      {sec.year && sec.year !== '—' ? `Year ${sec.year}` : 'Unspecified'}
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-[11px] font-semibold">
                    <span className="text-slate-700 dark:text-slate-300">{sec.student_count ? `${sec.student_count} students` : '—'}</span>
                    <span className="font-mono text-indigo-700 dark:text-indigo-300">{sec.quota_hours ?? 0} slots/wk</span>
                  </div>
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => {
                      setSelectedCohort(sec.name);
                      onTriggerScenario('priority_reroute', undefined, [sec.name], { counselling_lock: lockWednesdayCounselling, minors_lock: lockMinorsHonors, sl_lock: lockFourthYearSL });
                    }}
                    className="w-full py-1.5 px-2.5 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-[10.5px] cursor-pointer disabled:opacity-50 inline-flex items-center justify-center gap-1"
                  >
                    <Play className="w-3 h-3" /> Preview reroute
                  </button>
                </div>
              ))
            )}
          </div>
        ) : (
        <div className="overflow-x-auto max-h-[580px] overflow-y-auto custom-scrollbar">
          <table className="w-full text-left border-collapse">
            <thead className="sticky top-0 z-10 bg-slate-100/90 dark:bg-slate-800/90 backdrop-blur-xs text-[10px] font-black uppercase tracking-wider text-slate-600 border-b border-slate-200 dark:border-slate-700">
              <tr>
                <th className="py-2.5 px-3">Student Section</th>
                <th className="py-2.5 px-3">Academic Cohort</th>
                <th className="py-2.5 px-3">Enrolled Strength</th>
                <th className="py-2.5 px-3">Scheduled Periods</th>
                <th className="py-2.5 px-3">Policy Audit</th>
                <th className="py-2.5 px-3 text-right">Policy Drill Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {filteredSections.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-slate-600 dark:text-slate-400">
                    No student sections found matching criteria.
                  </td>
                </tr>
              ) : (
                filteredSections.map((sec) => {
                  const quota = sec.quota_hours ?? 0;

                  return (
                    <tr
                      key={sec.name}
                      className="hover:bg-slate-50/80 dark:hover:bg-slate-800/50 transition-colors"
                    >
                      {/* Name */}
                      <td className="py-2.5 px-3 font-extrabold text-slate-900 dark:text-white font-mono text-xs whitespace-nowrap">
                        {sec.name}
                      </td>

                      {/* Year */}
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        <span className="inline-flex items-center gap-1 font-bold text-[10px] px-2 py-0.5 rounded-md bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                          {sec.year && sec.year !== '—' ? `Year ${sec.year}` : 'Unspecified'}
                        </span>
                      </td>

                      {/* Student Count */}
                      <td className="py-2.5 px-3 font-mono font-bold text-slate-800 dark:text-slate-200 whitespace-nowrap">
                        {sec.student_count ? `${sec.student_count} Students` : '—'}
                      </td>

                      {/* Quota */}
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        <div className="font-mono text-xs font-extrabold text-indigo-700 dark:text-indigo-300">
                          {quota} Slots / Week
                        </div>
                        <span className="text-[10px] text-slate-600 dark:text-slate-400">
                          From saved timetable
                        </span>
                      </td>

                      {/* Policy Audit */}
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        <span className="inline-flex items-center gap-1 text-[10.5px] font-bold text-emerald-700 dark:text-emerald-400">
                          <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                          Run audit to verify locks
                        </span>
                      </td>

                      {/* Action */}
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">
                        <button
                          type="button"
                          disabled={loading}
                          onClick={() => {
                            setSelectedCohort(sec.name);
                            onTriggerScenario('priority_reroute', undefined, [sec.name], {
                              counselling_lock: lockWednesdayCounselling,
                              minors_lock: lockMinorsHonors,
                              sl_lock: lockFourthYearSL,
                            });
                          }}
                          className="px-3 py-1.5 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-[10.5px] shadow-xs cursor-pointer transition-all disabled:opacity-50 inline-flex items-center gap-1 ml-auto whitespace-nowrap"
                        >
                          <Play className="w-3 h-3 shrink-0" /> Preview reroute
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
