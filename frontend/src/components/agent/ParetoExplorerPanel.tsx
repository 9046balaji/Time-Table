'use client';
import { authenticatedFetch } from '@/lib/auth';

import { useEffect, useState } from 'react';
import { getApiBaseUrl } from '@/lib/api';
import { AdvancedDiagnostics, WorkspaceHeading, WorkflowSteps } from './StudioUI';
import { StudioResultsTable } from './StudioResultsTable';
import { DiffView } from './DiffView';
import type { TimetableSlot } from './drills/types';
import {
  SlidersHorizontal,
  HeartPulse,
  Sparkles,
  Building2,
  Wand2,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
} from 'lucide-react';

type Scores = { objectives: { faculty_fatigue_score: number; student_gap_score: number; campus_transit_score: number; afternoon_load_score: number }; profile_scores: Record<string, {name: string; description: string; composite_score: number}> };
type Candidate = { entries: TimetableSlot[]; unanimous_consensus: boolean; summary: string; votes: {agent: string; vote: string; violations: number; rationale: string}[] };
const GOALS = [
  {key:'BALANCED_CONSENSUS',label:'Balanced timetable',description:'Balance the needs of students, faculty and rooms.'},
  {key:'FACULTY_CENTRIC',label:'Faculty wellbeing',description:'Reduce heavy teaching days and fatigue.'},
  {key:'STUDENT_CENTRIC',label:'Student experience',description:'Reduce idle gaps and late-day load.'},
  {key:'INFRASTRUCTURE_CENTRIC',label:'Rooms & movement',description:'Reduce travel and improve room suitability.'},
];
const METRICS = [{key:'faculty_fatigue_score',label:'Faculty workload & fatigue'}, {key:'student_gap_score',label:'Student schedule compactness'}, {key:'campus_transit_score',label:'Campus locality'}, {key:'afternoon_load_score',label:'Afternoon balance'}] as const;

export function ParetoExplorerPanel({versionId, versionLabel, onApplyProfile, onReviewCandidate}: {versionId?: number; versionLabel?: string; onApplyProfile?: (key: string, name: string) => void; onReviewCandidate?: (entries: TimetableSlot[]) => void}) {
  const [goal, setGoal] = useState(GOALS[0].key);
  const [baseline, setBaseline] = useState<Scores | null>(null);
  const [proposed, setProposed] = useState<Scores | null>(null);
  const [candidate, setCandidate] = useState<Candidate | null>(null);
  const [original, setOriginal] = useState<TimetableSlot[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [reviewed, setReviewed] = useState(false);
  const api = getApiBaseUrl();
  async function request<T>(path: string, body?: unknown): Promise<T> {
    const response = await authenticatedFetch(`${api}/api/v1/${path}`, body === undefined ? undefined : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'The request failed. Please retry.');
    return data as T;
  }
  useEffect(() => {
    let cancelled = false;
    setCandidate(null); setProposed(null); setBaseline(null);  setReviewed(false);
    if (!versionId) return;
    setLoading(true); setError('');
    Promise.all([request<Scores>('agent/pareto/evaluate',{version_id:versionId}), request<{entries:TimetableSlot[]}>(`timetable?version_id=${versionId}&section_name=ALL`)]).then(([scores, timetable]) => {if (!cancelled) {setBaseline(scores);setOriginal(timetable.entries);}}).catch(err => {if (!cancelled) setError(err instanceof Error ? err.message : 'Could not load quality scores.');}).finally(() => {if (!cancelled) setLoading(false);});
    return () => {cancelled = true;};
  // The source version determines both the baseline scores and timetable.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [versionId]);
  async function findImprovements() {
    setLoading(true); setError(''); setCandidate(null); setProposed(null); setReviewed(false); 
    try {
      const result = await request<Candidate>('agent/multi-agent/synthesize',{version_id:versionId,scope:'ALL',max_rounds:3,user_directive:`Optimize schedule emphasizing ${GOALS.find(item => item.key === goal)?.label}. Profile: ${goal}. Preserve all mandatory constraints.`});
      if (!result.entries?.length) throw new Error('No candidate was generated. The saved timetable is unchanged.');
      const scores = await request<Scores>('agent/pareto/evaluate',{version_id:versionId,entries:result.entries});
      setCandidate(result); setProposed(scores);
    } catch (err) {setError(err instanceof Error ? err.message : 'Could not generate improvements.');} finally {setLoading(false);}
  }
  const coordinates = (entry: TimetableSlot) => {
    const fac = Array.isArray(entry.facultyNames)
      ? [...entry.facultyNames].map((f) => String(f).trim()).sort().join(',')
      : Array.isArray(entry.faculty)
      ? [...entry.faculty].map((f) => String(f).trim()).sort().join(',')
      : String(entry.faculty || '').trim();
    const subj = String(entry.subject || '').trim().toUpperCase();
    const rm = String(entry.room || '').replace(/[\s-]/g, '').toUpperCase();
    const sec = String(entry.section || '').replace(/[\s-]/g, '').toUpperCase();
    return `${sec}|${String(entry.day).toUpperCase()}|${entry.period}|${subj}|${rm}|${fac}`;
  };
  const originalSet = new Set(original.map(coordinates));
  const changes = candidate?.entries.filter(entry => !originalSet.has(coordinates(entry))) || [];
  return (
    <section className="bg-card border border-border rounded-2xl p-4 sm:p-6 shadow-sm space-y-6 font-sans">
      <WorkspaceHeading
        title="Improve timetable quality"
        description="Choose a priority and compare a proposed draft with the current schedule. Mandatory rules remain protected."
      />

      <WorkflowSteps
        steps={['Choose a goal', 'Compare improvements', 'Review in Builder']}
        current={candidate ? 1 : 0}
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {GOALS.map((item) => {
          const isSelected = goal === item.key;
          const Icon =
            item.key === 'BALANCED_CONSENSUS'
              ? SlidersHorizontal
              : item.key === 'FACULTY_CENTRIC'
              ? HeartPulse
              : item.key === 'STUDENT_CENTRIC'
              ? Sparkles
              : Building2;
          return (
            <button
              key={item.key}
              type="button"
              disabled={loading}
              aria-pressed={isSelected}
              onClick={() => {
                setGoal(item.key);
                setCandidate(null);
                setProposed(null);
                setReviewed(false);
              }}
              className={`p-4 rounded-2xl border text-left transition-all cursor-pointer flex flex-col gap-2 relative ${
                isSelected
                  ? 'border-primary bg-primary/5 dark:bg-primary/10 shadow-sm ring-2 ring-primary/30'
                  : 'border-border bg-card hover:bg-muted/50'
              }`}
            >
              <div className="flex items-center justify-between">
                <div
                  className={`p-2 rounded-xl ${
                    isSelected ? 'bg-primary text-primary-foreground' : 'bg-muted text-muted-foreground'
                  }`}
                >
                  <Icon className="w-4 h-4" />
                </div>
                {isSelected && <span className="w-2 h-2 rounded-full bg-primary animate-pulse"></span>}
              </div>
              <div>
                <strong className="text-xs font-black text-foreground block">{item.label}</strong>
                <p className="text-[11px] text-muted-foreground mt-0.5 leading-relaxed">{item.description}</p>
              </div>
            </button>
          );
        })}
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3.5 bg-muted/30 rounded-2xl border border-border">
        <span className="text-xs font-semibold text-muted-foreground">
          Source version {versionLabel || versionId || 'not selected'} · Scores evaluated on a 0–100 scale (higher is better)
        </span>
        <button
          type="button"
          disabled={loading || !baseline || !versionId}
          onClick={findImprovements}
          className="px-4 py-2 rounded-xl bg-gradient-to-r from-primary to-indigo-600 hover:from-primary-hover hover:to-indigo-700 text-white text-xs font-extrabold shadow-md shadow-primary/20 transition-all flex items-center gap-1.5 cursor-pointer disabled:opacity-50 shrink-0"
        >
          {loading ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Wand2 className="w-4 h-4" />}
          <span>{loading ? 'Evaluating schedule…' : 'Find improvements'}</span>
        </button>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-xs font-semibold text-red-700 dark:text-red-300 flex items-center gap-2" role="alert">
          <AlertTriangle className="w-4 h-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}

      {baseline && (
        <StudioResultsTable
          title="Quality comparison"
          filename="quality_comparison"
          rows={METRICS.map((metric) => ({
            measure: metric.label,
            current: baseline.objectives[metric.key],
            proposed: proposed?.objectives[metric.key],
            change: proposed
              ? Number((proposed.objectives[metric.key] - baseline.objectives[metric.key]).toFixed(1))
              : undefined,
          }))}
          columns={[
            { key: 'measure', label: 'Quality measure', value: (r) => r.measure },
            { key: 'current', label: 'Current', value: (r) => r.current },
            { key: 'proposed', label: 'Proposed', value: (r) => r.proposed ?? 'Awaiting preview' },
            { key: 'change', label: 'Change', value: (r) => r.change ?? '' },
          ]}
        />
      )}

      {candidate && (
        <div className="space-y-4 pt-2">
          <div className="p-4 rounded-2xl border border-border bg-muted/40 flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-primary" />
              <strong className="text-xs font-bold text-foreground">Draft Improvement Candidate</strong>
            </div>
            <div className="flex items-center gap-3 text-xs flex-wrap">
              <span className="px-2.5 py-1 rounded-full bg-primary/10 text-primary font-bold border border-primary/20">
                {changes.length} changed entries
              </span>
              <span className="px-2.5 py-1 rounded-full bg-muted font-bold text-muted-foreground border border-border">
                {new Set(changes.map((entry) => entry.section)).size} affected sections
              </span>
              <span
                className={`px-2.5 py-1 rounded-full font-bold border ${
                  candidate.unanimous_consensus
                    ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
                    : 'bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/30'
                }`}
              >
                {candidate.unanimous_consensus ? 'All agents approved' : 'Validation blocked · Review findings'}
              </span>
            </div>
          </div>

          <p className="text-xs text-muted-foreground leading-relaxed">{candidate.summary}</p>

          <DiffView originalEntries={original} repairedEntries={candidate.entries} />

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-3 border-t border-border">
            <label className="flex items-center gap-2 text-xs font-bold text-foreground cursor-pointer select-none">
              <input
                type="checkbox"
                checked={reviewed}
                disabled={!candidate.unanimous_consensus || loading}
                onChange={(event) => setReviewed(event.target.checked)}
                className="rounded border-border text-primary focus:ring-primary w-4 h-4"
              />
              <span>I reviewed and confirmed these candidate optimizations</span>
            </label>
            <button
              type="button"
              disabled={!reviewed || !candidate.unanimous_consensus || loading}
              onClick={() => {
                onApplyProfile?.(goal, GOALS.find((item) => item.key === goal)?.label || goal);
                onReviewCandidate?.(candidate.entries);
              }}
              className="px-4 py-2 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white text-xs font-extrabold shadow-md shadow-emerald-600/20 transition-all flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <CheckCircle2 className="w-4 h-4" />
              <span>Review draft in Builder</span>
            </button>
          </div>
        </div>
      )}

      <AdvancedDiagnostics title="Optimization explanations">
        <div className="space-y-3">
          {Object.entries(baseline?.profile_scores || {}).map(([key, profile]) => (
            <div key={key} className="p-3 rounded-xl border border-border bg-muted/20">
              <strong className="text-xs font-bold text-foreground">
                {profile.name} · {profile.composite_score}/100
              </strong>
              <p className="text-xs text-muted-foreground mt-0.5">{profile.description}</p>
            </div>
          ))}
          {candidate?.votes.map((vote) => (
            <div key={vote.agent} className="p-3 rounded-xl border border-border bg-muted/20">
              <strong className="text-xs font-bold text-foreground">
                {vote.agent} · {vote.vote}
              </strong>
              <p className="text-xs text-muted-foreground mt-0.5">{vote.rationale}</p>
            </div>
          ))}
        </div>
      </AdvancedDiagnostics>
    </section>
  );
}
