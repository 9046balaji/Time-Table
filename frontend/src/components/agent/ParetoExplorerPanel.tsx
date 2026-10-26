'use client';

import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { Sliders, CheckCircle2, Award, Zap, Compass, Activity } from 'lucide-react';
import { getApiBaseUrl } from '@/lib/api';

export const ParetoExplorerPanel: React.FC<{ versionId?: number; onApplyProfile?: (profileKey: string, profileName: string) => void }> = ({ versionId, onApplyProfile }) => {
  const [activeVersionId, setActiveVersionId] = useState(versionId || 0);
  const [loading, setLoading] = useState(false);
  const [paretoData, setParetoData] = useState<any | null>(null);
  const [selectedProfile, setSelectedProfile] = useState<string>('BALANCED_CONSENSUS');
  const [error, setError] = useState<string | null>(null);
  const [applying, setApplying] = useState(false);
  const [profileSearch, setProfileSearch] = useState('');
  const [profileSort, setProfileSort] = useState<'SCORE_DESC' | 'SCORE_ASC' | 'NAME_ASC'>('SCORE_DESC');

  const filteredAndSortedProfiles = useMemo(() => {
    if (!paretoData?.profile_scores) return [];
    const entries = Object.entries(paretoData.profile_scores) as [string, any][];
    return entries
      .filter(([key, val]) => {
        if (!profileSearch.trim()) return true;
        const q = profileSearch.toLowerCase();
        return (
          key.toLowerCase().includes(q) ||
          (val?.name || '').toLowerCase().includes(q) ||
          (val?.description || '').toLowerCase().includes(q)
        );
      })
      .sort(([, aVal], [, bVal]) => {
        if (profileSort === 'SCORE_DESC') {
          return (bVal?.composite_score ?? 0) - (aVal?.composite_score ?? 0);
        }
        if (profileSort === 'SCORE_ASC') {
          return (aVal?.composite_score ?? 0) - (bVal?.composite_score ?? 0);
        }
        if (profileSort === 'NAME_ASC') {
          return (aVal?.name || '').localeCompare(bVal?.name || '');
        }
        return 0;
      });
  }, [paretoData, profileSearch, profileSort]);

  const apiBase = getApiBaseUrl();

  useEffect(() => {
    if (versionId && versionId !== activeVersionId) {
      setActiveVersionId(versionId);
    }
  }, [versionId, activeVersionId]);

  useEffect(() => {
    if (!versionId) {
      fetch(`${apiBase}/api/v1/timetable/versions`)
        .then(res => res.json())
        .then(data => {
          const vList = Array.isArray(data) ? data : [];
          if (vList.length > 0) {
            const sorted = [...vList].sort((a: any, b: any) => (b.slots_count || 0) - (a.slots_count || 0));
            const cur = vList.find((v: any) => v.is_active && (v.slots_count || 0) > 1000) || sorted[0];
            setActiveVersionId(cur.id);
          }
        })
        .catch(() => {});
    }
  }, [apiBase, versionId]);

  const handleEvaluate = useCallback(async () => {
    if (!activeVersionId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${apiBase}/api/v1/agent/pareto/evaluate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ version_id: Number(activeVersionId) })
      });
      if (!res.ok) {
        throw new Error('Failed to evaluate Pareto trade-offs');
      }
      const data = await res.json();
      setParetoData(data);
    } catch (err: any) {
      setError(err.message || 'Error evaluating Pareto frontier');
    } finally {
      setLoading(false);
    }
  }, [apiBase, activeVersionId]);

  useEffect(() => {
    handleEvaluate();
  }, [handleEvaluate]);

  return (
    <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-6 shadow-sm">
      <div className="flex items-center gap-3 mb-6">
        <div className="p-2.5 bg-amber-100 dark:bg-amber-950/60 text-amber-700 dark:text-amber-400 rounded-lg">
          <Compass className="w-6 h-6" />
        </div>
        <div>
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">Schedule Quality & Balance</h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Compare key quality factors: Teacher Workload Balance, Student Free Gaps, and Campus Walking Distance.
          </p>
        </div>
      </div>

      {paretoData && (
        <div className="space-y-6">
          {/* Apple HIG Sub-Objective Metric Cards */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-700 shadow-xs">
              <span className="text-xs font-bold text-slate-700 dark:text-slate-300">Teacher Workload Balance</span>
              <div className="flex items-baseline justify-between mt-1.5">
                <span className="text-2xl font-black text-blue-600 dark:text-blue-400">
                  {paretoData.objectives.faculty_fatigue_score}
                </span>
                <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">/ 100</span>
              </div>
              <p className="text-xs text-slate-600 dark:text-slate-400 mt-1">
                {paretoData.objectives.raw_metrics.heavy_faculty_days} days with 5+ classes
              </p>
            </div>

            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-700 shadow-xs">
              <span className="text-xs font-bold text-slate-700 dark:text-slate-300">Continuous Student Schedule</span>
              <div className="flex items-baseline justify-between mt-1.5">
                <span className="text-2xl font-black text-emerald-600 dark:text-emerald-400">
                  {paretoData.objectives.student_gap_score}
                </span>
                <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">/ 100</span>
              </div>
              <p className="text-xs text-slate-600 dark:text-slate-400 mt-1">
                {paretoData.objectives.raw_metrics.isolated_student_gaps} isolated 1-hour empty gaps
              </p>
            </div>

            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-700 shadow-xs">
              <span className="text-xs font-bold text-slate-700 dark:text-slate-300">Campus Walking Distance</span>
              <div className="flex items-baseline justify-between mt-1.5">
                <span className="text-2xl font-black text-purple-600 dark:text-purple-400">
                  {paretoData.objectives.campus_transit_score}
                </span>
                <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">/ 100</span>
              </div>
              <p className="text-xs text-slate-600 dark:text-slate-400 mt-1">
                {paretoData.objectives.raw_metrics.cross_block_sprints} building-to-building transitions
              </p>
            </div>

            <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-700 shadow-xs">
              <span className="text-xs font-bold text-slate-700 dark:text-slate-300">Afternoon Class Distribution</span>
              <div className="flex items-baseline justify-between mt-1.5">
                <span className="text-2xl font-black text-amber-600 dark:text-amber-400">
                  {paretoData.objectives.afternoon_load_score}
                </span>
                <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">/ 100</span>
              </div>
              <p className="text-xs text-slate-600 dark:text-slate-400 mt-1">
                {paretoData.objectives.raw_metrics.late_afternoon_pct}% of classes in late periods
              </p>
            </div>
          </div>

          {/* Pareto Profiles Grid */}
          <div>
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 mb-3">
              <h3 className="text-sm font-bold text-slate-900 dark:text-white">Schedule Optimization Priorities</h3>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  placeholder="Filter profiles..."
                  value={profileSearch}
                  onChange={(e) => setProfileSearch(e.target.value)}
                  className="px-3 py-1.5 text-xs rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-amber-500 w-40"
                />
                <select
                  aria-label="Sort optimization profiles"
                  value={profileSort}
                  onChange={(e) => setProfileSort(e.target.value as any)}
                  className="px-3 py-1.5 text-xs rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-amber-500 cursor-pointer"
                >
                  <option value="SCORE_DESC">Score: High &rarr; Low</option>
                  <option value="SCORE_ASC">Score: Low &rarr; High</option>
                  <option value="NAME_ASC">Name: A &rarr; Z</option>
                </select>
              </div>
            </div>

            <div
              role="radiogroup"
              aria-label="Optimization priority profiles"
              className="grid grid-cols-1 md:grid-cols-2 gap-4"
            >
              {filteredAndSortedProfiles.map(([pKey, pVal]: any) => (
                <div
                  key={pKey}
                  role="radio"
                  aria-checked={selectedProfile === pKey}
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === ' ' || e.key === 'Enter') {
                      e.preventDefault();
                      setSelectedProfile(pKey);
                    }
                  }}
                  onClick={() => setSelectedProfile(pKey)}
                  className={`p-4 rounded-xl border cursor-pointer transition-all focus:outline-none focus:ring-2 focus:ring-amber-500 ${
                    selectedProfile === pKey
                      ? 'border-amber-500 bg-amber-50/50 dark:bg-amber-950/25 shadow-xs ring-1 ring-amber-500'
                      : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-800/40 hover:border-slate-300 dark:hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-center justify-between mb-2">
                    <h4 className="font-bold text-sm text-slate-900 dark:text-white flex items-center gap-2">
                      <Award className="w-4 h-4 text-amber-600 dark:text-amber-400" />
                      {pVal.name}
                    </h4>
                    <span className="text-xs font-black px-2.5 py-0.5 rounded-full bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                      Score: {pVal.composite_score}
                    </span>
                  </div>
                  <p className="text-xs text-slate-600 dark:text-slate-300 mb-3">{pVal.description}</p>
                  <div className="w-full bg-slate-200 dark:bg-slate-700 h-2 rounded-full overflow-hidden">
                    <div
                      className="bg-amber-500 h-full rounded-full transition-all duration-500"
                      style={{ width: `${pVal.composite_score}%` }}
                    />
                  </div>
                </div>
              ))}
              {filteredAndSortedProfiles.length === 0 && (
                <div className="col-span-full py-8 text-center text-xs text-slate-500 dark:text-slate-400">
                  No optimization profiles match &ldquo;{profileSearch}&rdquo;
                </div>
              )}
            </div>

            {onApplyProfile && (
              <div className="mt-5 p-4 rounded-2xl bg-amber-50/70 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800/80 backdrop-blur-sm shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <h4 className="text-xs font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                    <Zap className="w-4 h-4 text-amber-600 dark:text-amber-400" />
                    Selected Priority: {paretoData.profile_scores[selectedProfile]?.name || selectedProfile}
                  </h4>
                  <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
                    {paretoData.profile_scores[selectedProfile]?.description}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    const prof = paretoData.profile_scores[selectedProfile];
                    onApplyProfile(selectedProfile, prof?.name || selectedProfile);
                  }}
                  className="px-4 py-2.5 bg-amber-600 hover:bg-amber-700 text-white font-bold text-xs rounded-xl shadow-xs transition-all flex items-center justify-center gap-1.5 cursor-pointer whitespace-nowrap focus:outline-none focus:ring-2 focus:ring-amber-500"
                >
                  <Zap className="w-3.5 h-3.5" />
                  Apply Priority to Timetable Generator &rarr;
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
