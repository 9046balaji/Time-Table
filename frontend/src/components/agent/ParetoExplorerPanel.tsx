'use client';

import { useEffect, useState } from 'react';
import { getApiBaseUrl } from '@/lib/api';
import { AdvancedDiagnostics, WorkspaceHeading, WorkflowSteps } from './StudioUI';
import { StudioResultsTable } from './StudioResultsTable';
import { DiffView } from './DiffView';
import type { TimetableSlot } from './drills/types';

type Scores = { objectives: { faculty_fatigue_score: number; student_gap_score: number; campus_transit_score: number; afternoon_load_score: number }; profile_scores: Record<string, {name: string; description: string; composite_score: number}> };
type Candidate = { entries: TimetableSlot[]; unanimous_consensus: boolean; summary: string; votes: {agent: string; vote: string; violations: number; rationale: string}[] };
const GOALS = [
  {key:'BALANCED_CONSENSUS',label:'Balanced timetable',description:'Balance the needs of students, faculty and rooms.'},
  {key:'FACULTY_CENTRIC',label:'Faculty wellbeing',description:'Reduce heavy teaching days and fatigue.'},
  {key:'STUDENT_CENTRIC',label:'Student experience',description:'Reduce idle gaps and late-day load.'},
  {key:'INFRASTRUCTURE_CENTRIC',label:'Rooms & movement',description:'Reduce travel and improve room suitability.'},
];
const METRICS = [{key:'faculty_fatigue_score',label:'Faculty workload & fatigue'}, {key:'student_gap_score',label:'Student schedule compactness'}, {key:'campus_transit_score',label:'Campus locality'}, {key:'afternoon_load_score',label:'Afternoon balance'}] as const;

export function ParetoExplorerPanel({versionId, onApplyProfile, onReviewCandidate}: {versionId?: number; onApplyProfile?: (key: string, name: string) => void; onReviewCandidate?: (entries: TimetableSlot[]) => void}) {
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
    const response = await fetch(`${api}/api/v1/${path}`, body === undefined ? undefined : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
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
  const coordinates = (entry:TimetableSlot) => `${entry.section}|${entry.day}|${entry.period}|${entry.subject}|${entry.room}|${JSON.stringify(entry.facultyNames || entry.faculty)}`;
  const originalSet = new Set(original.map(coordinates));
  const changes = candidate?.entries.filter(entry => !originalSet.has(coordinates(entry))) || [];
  return <section className="studio-panel studio-stack">
    <WorkspaceHeading title="Improve timetable quality" description="Choose a priority and compare a proposed draft with the current schedule. Mandatory rules remain protected." />
    <WorkflowSteps steps={['Choose a goal', 'Compare improvements', 'Review in Builder']} current={candidate ? 1 : 0} />
    <div className="studio-goals">{GOALS.map(item => <button key={item.key} type="button" disabled={loading} aria-pressed={goal === item.key} onClick={() => {setGoal(item.key);setCandidate(null);setProposed(null);setReviewed(false);}}><strong>{item.label}</strong><span>{item.description}</span></button>)}</div>
    <div className="studio-toolbar"><span className="studio-muted studio-toolbar-spacer">Source version {versionId || 'not selected'} · Scores out of 100; higher is better</span><button className="studio-button studio-button-primary" disabled={loading || !baseline || !versionId} onClick={findImprovements}>{loading ? 'Evaluating schedule…' : 'Find improvements'}</button></div>
    {error && <div role="alert" className="studio-error">{error}</div>}
    {baseline && <StudioResultsTable title="Quality comparison" filename="VFSTR_quality_comparison" rows={METRICS.map(metric=>({measure:metric.label,current:baseline.objectives[metric.key],proposed:proposed?.objectives[metric.key],change:proposed?Number((proposed.objectives[metric.key]-baseline.objectives[metric.key]).toFixed(1)):undefined}))} columns={[
      {key:'measure',label:'Quality measure',value:r=>r.measure},{key:'current',label:'Current',value:r=>r.current},
      {key:'proposed',label:'Proposed',value:r=>r.proposed??'Awaiting preview'},{key:'change',label:'Change',value:r=>r.change??''}
    ]}/>}
    {candidate && <><div className="studio-health" role="status"><strong>Draft improvement</strong><span>{changes.length} changed entries</span><span>{new Set(changes.map(entry => entry.section)).size} affected sections</span><span>{candidate.unanimous_consensus ? 'All agents approved' : 'Validation blocked · Review findings'}</span></div><p>{candidate.summary}</p><DiffView originalEntries={original} repairedEntries={candidate.entries} /><div className="studio-toolbar"><label><input type="checkbox" checked={reviewed} disabled={!candidate.unanimous_consensus || loading} onChange={event => setReviewed(event.target.checked)} /> I reviewed these changes</label><span className="studio-toolbar-spacer" /><button className="studio-button studio-button-primary" disabled={!reviewed || !candidate.unanimous_consensus || loading} onClick={() => {onApplyProfile?.(goal, GOALS.find(item => item.key === goal)?.label || goal);onReviewCandidate?.(candidate.entries);}}>Review draft in Builder</button></div></>}
    <AdvancedDiagnostics title="Optimization explanations"><div className="studio-stack">{Object.entries(baseline?.profile_scores || {}).map(([key,profile])=><div key={key}><strong>{profile.name} · {profile.composite_score}/100</strong><p>{profile.description}</p></div>)}{candidate?.votes.map(vote=><div key={vote.agent}><strong>{vote.agent} · {vote.vote}</strong><p>{vote.rationale}</p></div>)}</div></AdvancedDiagnostics>

  </section>;
}
