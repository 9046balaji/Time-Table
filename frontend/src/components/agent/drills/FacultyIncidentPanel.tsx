'use client';

import React, { useState, useMemo } from 'react';
import { downloadRows } from '../StudioResultsTable';
import {
  UserX,
  Users,
  Search,
  Filter,
  Play,
  HeartPulse,
  Award,
  ShieldCheck,
  CheckCircle2,
  Clock,
  ArrowRight,
  User,
  SlidersHorizontal,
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
  selectedFacultyName,
  setSelectedFacultyName,
  onTriggerScenario,
  loading,
  activeScenarioId,
  onNavigateToSubstituteTab,
}: FacultyIncidentPanelProps) {
  // Global leave parameters
  const [scope, setScope] = useState<DisruptionScope>('TODAY');
  const [strategy, setStrategy] = useState<SubstitutionStrategy>('AUTO_SUBSTITUTE');
  const [leaveReason, setLeaveReason] = useState<string>('Emergency Medical Leave');
  const [sendWhatsAppAlert, setSendWhatsAppAlert] = useState<boolean>(true);

  // Table search & filters
  const [searchQuery, setSearchQuery] = useState('');
  const [cadreFilter, setCadreFilter] = useState<'ALL' | 'PROF' | 'ASSOC' | 'ASST'>('ALL');
  const [sortBy, setSortBy] = useState<'name' | 'headroom_desc' | 'workload_desc'>('headroom_desc');

  // Filter & sort faculty list (~80 faculty)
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
        return a.name.localeCompare(b.name, undefined, { sensitivity: 'base' });
      });
  }, [facultyList, cadreFilter, searchQuery, sortBy]);

  const isSimulatingThis = (id: string) => activeScenarioId === id && loading;

  return (
    <div className="studio-operations space-y-4 font-sans text-xs w-full max-w-full">
      <div className="studio-workspace-heading"><p className="studio-muted">{filteredFaculty.length} matching faculty</p><button className="studio-button" onClick={()=>downloadRows('VFSTR_filtered_faculty',filteredFaculty,[{key:'name',label:'Name',value:r=>r.name},{key:'cadre',label:'Cadre',value:r=>r.cadre || ''},{key:'hours',label:'Weekly hours',value:r=>r.weekly_hours || 0},{key:'headroom',label:'Hours available',value:r=>r.headroom || 0}])}>Export filtered faculty CSV</button></div>
      {/* ── TOP FULL-WIDTH OPERATIONS & LEAVE DISPATCH TOOLBAR ── */}
      <div className="p-3.5 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xs flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        {/* Left: Absence Scope */}
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5 shrink-0">
            <Clock className="w-3.5 h-3.5 text-amber-500" /> Absence Scope:
          </span>
          {/* Apple HIG Segmented Control for Absence Scope */}
          <div
            role="radiogroup"
            aria-label="Absence scope"
            className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold flex-wrap gap-1"
          >
            {(
              [
                { id: 'IMMEDIATE', label: '1 Period (Next Class)' },
                { id: 'TODAY', label: "Today's Full Day" },
                { id: 'REST_OF_WEEK', label: 'Rest of Week' },
                { id: 'FULL_WEEK', label: 'Full Timetable Cycle' },
              ] as const
            ).map(({ id, label }) => (
              <button
                key={id}
                type="button"
                role="radio"
                aria-checked={scope === id}
                onClick={() => setScope(id)}
                className={`px-3 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-amber-500 ${
                  scope === id
                    ? 'bg-amber-600 text-white shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {/* Right: Strategy, Reason & WhatsApp Dispatch */}
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1.5">
            <span className="text-xs font-bold text-slate-500 dark:text-slate-400 shrink-0">
              Contingency Strategy:
            </span>
            <select
              aria-label="Contingency strategy"
              value={strategy}
              onChange={(e) => setStrategy(e.target.value as any)}
              className="bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 text-xs font-bold rounded-xl px-3 py-1.5 outline-none focus:ring-2 focus:ring-amber-500 cursor-pointer shadow-2xs"
            >
              <option value="AUTO_SUBSTITUTE">Autonomous Substitute (AICTE Workload Fit)</option>
              <option value="AMALGAMATE" disabled>Cohort Amalgamation (Merge Parallel Classes)</option>
              <option value="RESCHEDULE" disabled>Temporal Reschedule (Quiet Hour Placement)</option>
            </select>
          </div>

          <label className="flex items-center gap-1.5 text-xs text-slate-700 dark:text-slate-300 font-bold cursor-pointer">
            <input
              type="checkbox"
              checked={sendWhatsAppAlert}
              onChange={(e) => setSendWhatsAppAlert(e.target.checked)}
              className="rounded text-amber-600 focus:ring-amber-500 w-4 h-4 cursor-pointer"
            />
            <span>Record notification preference (preview only)</span>
          </label>

          {onNavigateToSubstituteTab && (
            <button
              type="button"
              onClick={onNavigateToSubstituteTab}
              className="inline-flex items-center gap-1 text-xs font-bold text-amber-600 dark:text-amber-400 hover:underline cursor-pointer ml-1"
            >
              <span>Dedicated Dispatcher</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* ── FULL-PAGE FACULTY ROSTER & WORKLOAD COMMAND TABLE ── */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-2xs overflow-hidden">
        {/* Table Search & Filter Toolbar */}
        <div className="p-3 bg-slate-50/80 dark:bg-slate-800/60 border-b border-slate-200/90 dark:border-slate-800 flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="relative flex-1 max-w-md">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search faculty name, department, or cadre..."
              className="w-full pl-9 pr-3 py-1.5 bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700 text-xs text-slate-900 dark:text-white placeholder:text-slate-400 outline-none focus:ring-2 focus:ring-amber-500"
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
                  className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-amber-500 ${
                    cadreFilter === c
                      ? 'bg-amber-600 text-white shadow-xs'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  {c === 'ALL' ? 'All Cadres' : c === 'PROF' ? 'Professors' : c === 'ASSOC' ? 'Associate' : 'Assistant'}
                </button>
              ))}
            </div>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as any)}
              className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-[10.5px] font-bold rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
            >
              <option value="headroom_desc">Sort: AICTE Headroom (Most Available)</option>
              <option value="workload_desc">Sort: Assigned Workload (Highest First)</option>
              <option value="name">Sort: Alphabetical (A-Z)</option>
            </select>
          </div>
        </div>

        {/* Full-Page Table */}
        <div className="overflow-x-auto max-h-[580px] overflow-y-auto custom-scrollbar">
          <table className="w-full text-left border-collapse">
            <thead className="sticky top-0 z-10 bg-slate-100/90 dark:bg-slate-800/90 backdrop-blur-xs text-[10px] font-black uppercase tracking-wider text-slate-500 border-b border-slate-200 dark:border-slate-700">
              <tr>
                <th className="py-2.5 px-3">Faculty Instructor</th>
                <th className="py-2.5 px-3">Academic Cadre</th>
                <th className="py-2.5 px-3">Department</th>
                <th className="py-2.5 px-3">AICTE Workload &amp; Headroom</th>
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
                  const pct = Math.min(100, Math.round((assigned / maxHours) * 100));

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
                            <span className="block text-[9.5px] text-slate-400">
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
                        {fac.department || 'ACSE Core'}
                      </td>

                      {/* Workload Progress Bar */}
                      <td className="py-2.5 px-3">
                        <div className="w-48 space-y-1">
                          <div className="flex justify-between text-[10px] font-mono">
                            <span className="font-bold text-slate-800 dark:text-slate-200">
                              {assigned} / {maxHours} hrs
                            </span>
                            <span className="font-bold text-emerald-600 dark:text-emerald-400">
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
                          {assignments.filter(entry => (Array.isArray(entry.facultyNames) ? entry.facultyNames : Array.isArray(entry.faculty) ? entry.faculty : [entry.faculty || entry.facultyName]).includes(fac.name)).slice(0,3).map((entry,index)=><span key={index} className="text-xs">{entry.day} P{entry.period} · {entry.section}</span>)}
                        </div>
                      </td>

                      {/* Emergency Leave Trigger */}
                      <td className="py-2.5 px-3 text-right">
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
                          className="px-3 py-1.5 rounded-xl bg-gradient-to-r from-amber-600 to-amber-700 hover:from-amber-700 hover:to-amber-800 text-white font-bold text-[10.5px] shadow-xs cursor-pointer transition-all disabled:opacity-50 flex items-center gap-1 ml-auto"
                        >
                          <Play className="w-3 h-3" /> Preview qualified cover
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
