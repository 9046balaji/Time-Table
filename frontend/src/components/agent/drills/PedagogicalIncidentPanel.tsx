'use client';
import { authenticatedFetch } from '@/lib/auth';

import React, { useState, useMemo } from 'react';
import { getApiBaseUrl } from '@/lib/api';
import { StudioResultsTable, downloadRows } from '../StudioResultsTable';
import {
  Sunrise,
  ShieldCheck,
  Play,
  Clock,
  Sparkles,
  BookOpen,
  Calendar,
  Layers,
  Search,
  Filter,
  Users,
  CheckCircle2,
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
  selectedCohort,
  setSelectedCohort,
  onTriggerScenario,
  loading,
  activeScenarioId,
}: PedagogicalIncidentPanelProps) {
  // Search & Year filter
  const [searchQuery, setSearchQuery] = useState('');
  const [yearFilter, setYearFilter] = useState<'ALL' | 'II' | 'III' | 'IV'>('ALL');
  const [sortBy, setSortBy] = useState<'name' | 'students' | 'quota'>('name');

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

  // Filter & sort all 44 sections
  const filteredSections = useMemo(() => {
    return sections
      .filter((s) => {
        const name = s.name.toUpperCase();
        if (yearFilter === 'II' && !name.startsWith('II ')) return false;
        if (yearFilter === 'III' && !name.startsWith('III ')) return false;
        if (yearFilter === 'IV' && !name.startsWith('IV ')) return false;

        if (searchQuery.trim()) {
          const q = searchQuery.toLowerCase().trim();
          if (!name.toLowerCase().includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) => {
        if (sortBy === 'students') return (b.student_count || 65) - (a.student_count || 65);
        if (sortBy === 'quota') return (b.quota_hours || 40) - (a.quota_hours || 40);
        return a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' });
      });
  }, [sections, yearFilter, searchQuery, sortBy]);

  const isSimulatingThis = (id: string) => activeScenarioId === id && loading;

  return (
    <div className="studio-operations space-y-4 font-sans text-xs w-full max-w-full">
      <div className="studio-workspace-heading"><p className="studio-muted">{filteredSections.length} matching sections</p><button className="studio-button" onClick={()=>downloadRows('VFSTR_section_policy_report',filteredSections,[{key:'name',label:'Section',value:r=>r.name},{key:'year',label:'Year',value:r=>r.year || ''},{key:'students',label:'Students',value:r=>r.student_count || 0},{key:'quota',label:'Weekly quota',value:r=>r.quota_hours || 0}])}>Export section policy report CSV</button></div>
      {/* ── TOP STATUTORY INVARIANT LOCKS & POLICY CONTROLS ── */}
      <div className="p-3.5 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xs flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span className="text-[10.5px] font-extrabold uppercase tracking-wider text-slate-400 flex items-center gap-1 shrink-0">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-500" /> Include in audit:
          </span>
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1.5 text-xs text-slate-700 dark:text-slate-300 font-bold cursor-pointer">
              <input
                type="checkbox"
                checked={lockWednesdayCounselling}
                onChange={(e) => setLockWednesdayCounselling(e.target.checked)}
                className="rounded text-emerald-600 focus:ring-emerald-500 w-4 h-4 cursor-pointer"
              />
              <span>Wed P5 Counselling (HC-15)</span>
            </label>

            <label className="flex items-center gap-1.5 text-xs text-slate-700 dark:text-slate-300 font-bold cursor-pointer">
              <input
                type="checkbox"
                checked={lockMinorsHonors}
                onChange={(e) => setLockMinorsHonors(e.target.checked)}
                className="rounded text-emerald-600 focus:ring-emerald-500 w-4 h-4 cursor-pointer"
              />
              <span>Wed/Thu P7-P8 Minors Lock (HC-09)</span>
            </label>

            <label className="flex items-center gap-1.5 text-xs text-slate-700 dark:text-slate-300 font-bold cursor-pointer">
              <input
                type="checkbox"
                checked={lockFourthYearSL}
                onChange={(e) => setLockFourthYearSL(e.target.checked)}
                className="rounded text-emerald-600 focus:ring-emerald-500 w-4 h-4 cursor-pointer"
              />
              <span>Yr 4 P1-P2 Self-Learning (HC-10)</span>
            </label>
          </div>
        </div>

        <button
          type="button"
          disabled={loading||auditing||!versionId}
          onClick={()=>void checkPolicies()}
          className="px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-900 dark:bg-slate-700 dark:hover:bg-slate-600 text-white font-bold text-xs shadow-xs cursor-pointer transition-all disabled:opacity-50 flex items-center gap-1 self-start lg:self-auto"
        >
          <Play className="w-3 h-3" /> Audit protected periods
        </button>
      </div>

      {auditError&&<p role="alert" className="studio-error">{auditError}</p>}
      {audit&&<StudioResultsTable title="Protected period audit" rows={audit} filename="VFSTR_protected_periods" emptyMessage="No findings for the selected checks." columns={[
        {key:'rule',label:'Rule',value:r=>r.rule},{key:'section',label:'Section',value:r=>r.section},
        {key:'day',label:'Day',value:r=>r.day},{key:'period',label:'Period',value:r=>r.period},{key:'subject',label:'Subject',value:r=>r.subject}
      ]}/>}
      {/* ── FULL-PAGE SECTION CURRICULUM COMMAND TABLE (All 44 Sections) ── */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-2xs overflow-hidden">
        {/* Table Search & Filter Toolbar */}
        <div className="p-3 bg-slate-50/80 dark:bg-slate-800/60 border-b border-slate-200/90 dark:border-slate-800 flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="relative flex-1 max-w-md">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search student cohort (e.g. II CS-A, III AIML-A, IV CS)..."
              className="w-full pl-9 pr-3 py-1.5 bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700 text-xs text-slate-900 dark:text-white placeholder:text-slate-400 outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Apple HIG Segmented Control for Academic Year */}
            <div
              role="radiogroup"
              aria-label="Filter sections by academic cohort year"
              className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold gap-1"
            >
              {(['ALL', 'II', 'III', 'IV'] as const).map((y) => (
                <button
                  key={y}
                  type="button"
                  role="radio"
                  aria-checked={yearFilter === y}
                  onClick={() => setYearFilter(y)}
                  className={`px-3 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-emerald-500 ${
                    yearFilter === y
                      ? 'bg-emerald-600 text-white shadow-xs'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  {y === 'ALL' ? 'All (44)' : `Year ${y}`}
                </button>
              ))}
            </div>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as any)}
              className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-[10.5px] font-bold rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
            >
              <option value="name">Sort: Section Name</option>
              <option value="students">Sort: Student Count</option>
              <option value="quota">Sort: Weekly Quota Hours</option>
            </select>
          </div>
        </div>

        {/* Full-Page Table */}
        <div className="overflow-x-auto max-h-[580px] overflow-y-auto custom-scrollbar">
          <table className="w-full text-left border-collapse">
            <thead className="sticky top-0 z-10 bg-slate-100/90 dark:bg-slate-800/90 backdrop-blur-xs text-[10px] font-black uppercase tracking-wider text-slate-500 border-b border-slate-200 dark:border-slate-700">
              <tr>
                <th className="py-2.5 px-3">Student Section</th>
                <th className="py-2.5 px-3">Academic Cohort</th>
                <th className="py-2.5 px-3">Enrolled Strength</th>
                <th className="py-2.5 px-3">Weekly Quota Fulfillment</th>
                <th className="py-2.5 px-3">Diurnal Rhythm Flow</th>
                <th className="py-2.5 px-3 text-right">Pedagogical Drill Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {filteredSections.length === 0 ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-slate-400">
                    No student sections found matching criteria.
                  </td>
                </tr>
              ) : (
                filteredSections.map((sec) => {
                  const quota = sec.quota_hours || (sec.year === 'II' ? 36 : sec.year === 'III' ? 45 : 39);
                  const dailyCap = sec.year === 'II' ? 6 : sec.year === 'III' ? 8 : 7;

                  return (
                    <tr
                      key={sec.name}
                      className="hover:bg-slate-50/80 dark:hover:bg-slate-800/50 transition-colors"
                    >
                      {/* Name */}
                      <td className="py-2.5 px-3 font-extrabold text-slate-900 dark:text-white font-mono text-xs">
                        {sec.name}
                      </td>

                      {/* Year */}
                      <td className="py-2.5 px-3">
                        <span className="inline-flex items-center gap-1 font-bold text-[10px] px-2 py-0.5 rounded-md bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                          Year {sec.year} Cohort
                        </span>
                      </td>

                      {/* Student Count */}
                      <td className="py-2.5 px-3 font-mono font-bold text-slate-800 dark:text-slate-200">
                        {sec.student_count || 68} Students
                      </td>

                      {/* Quota */}
                      <td className="py-2.5 px-3">
                        <div className="font-mono text-xs font-extrabold text-indigo-600 dark:text-indigo-400">
                          {quota} Slots / Week
                        </div>
                        <span className="text-[10px] text-slate-400">
                          Daily Cap &le; {dailyCap} classes/day
                        </span>
                      </td>

                      {/* Diurnal Rhythm */}
                      <td className="py-2.5 px-3">
                        <span className="inline-flex items-center gap-1 text-[10px] font-bold text-emerald-600 dark:text-emerald-400">
                          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
                          Theory in P3–P5 • Labs in P6–P8
                        </span>
                      </td>

                      {/* Action */}
                      <td className="py-2.5 px-3 text-right">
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
                          className="px-3 py-1.5 rounded-xl bg-gradient-to-r from-emerald-600 to-emerald-700 hover:from-emerald-700 hover:to-emerald-800 text-white font-bold text-[10.5px] shadow-xs cursor-pointer transition-all disabled:opacity-50 flex items-center gap-1 ml-auto"
                        >
                          <Play className="w-3 h-3" /> Optimize Diurnal Shift
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
