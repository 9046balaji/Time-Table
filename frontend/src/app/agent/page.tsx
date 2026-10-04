'use client';

import { useEffect, useState, useCallback } from 'react';
import Link from 'next/link';
import {
  Activity, AlertTriangle, CheckCircle2, RefreshCw, ShieldCheck, RotateCcw,
  Bot, Zap, UserCheck, Calendar, Radio, Compass,
  Cpu, Database, Users, Workflow, ChevronUp, ChevronDown
} from 'lucide-react';
import { getApiBaseUrl, getWsBaseUrl } from '@/lib/api';
import { getSavedState, saveState, saveActiveVersion, getActiveVersion } from '@/lib/persistence';
import { DecisionTrace } from '@/components/agent/DecisionTrace';
import { MissionSimulator } from '@/components/agent/MissionSimulator';
import { DiffView } from '@/components/agent/DiffView';
import { MultiAgentSynthesisWorkspace } from '@/components/agent/MultiAgentSynthesisWorkspace';
import { SubstituteDispatcherPanel } from '@/components/agent/SubstituteDispatcherPanel';
import { ExamSchedulerPanel } from '@/components/agent/ExamSchedulerPanel';
import { ParetoExplorerPanel } from '@/components/agent/ParetoExplorerPanel';

type AgentEvent = {
  id: number;
  event_type: string;
  source: string;
  severity: string;
  room_code?: string;
  affected_sections?: string[];
  summary?: string;
  created_at?: string;
  payload?: any;
};

type AgentSession = {
  id: number;
  goal: string;
  status: string;
  current_step: string;
  priority: string[];
  summary?: string;
  context?: any;
  events?: AgentEvent[];
};

export default function AgentConsolePage() {
  type AgentWorkspaceTab = 'synthesis' | 'simulation' | 'substitute' | 'exam' | 'pareto';
  const [activeTab, setActiveTabState] = useState<AgentWorkspaceTab>('synthesis');
  const [isClient, setIsClient] = useState(false);

  useEffect(() => {
    setIsClient(true);
    setActiveTabState(getSavedState<AgentWorkspaceTab>('vfstr_agent_tab', 'tab', 'synthesis'));
  }, []);
  const setActiveTab = (tab: AgentWorkspaceTab) => {
    setActiveTabState(tab);
    saveState('vfstr_agent_tab', tab, 'tab');
  };
  const [showAgentTopology, setShowAgentTopology] = useState(false);
  const [session, setSession] = useState<AgentSession | null>(null);
  const [activeVersionId, setActiveVersionId] = useState<number | undefined>(undefined);
  const [appliedDirective, setAppliedDirective] = useState<string>('');
  const [originalEntries, setOriginalEntries] = useState<any[]>([]);
  const [repairedEntries, setRepairedEntries] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const apiBase = getApiBaseUrl();

  const loadSession = useCallback(async (sessionId?: number) => {
    if (sessionId) {
      const res = await fetch(`${apiBase}/api/v1/agent/sessions/${sessionId}`);
      if (!res.ok) {
        throw new Error('Unable to load agent session');
      }
      const data = await res.json();
      setSession(data);
      if (data.context?.candidate_entries) {
        setRepairedEntries(data.context.candidate_entries);
      }
      return data;
    }
    return null;
  }, [apiBase]);

  const createSession = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${apiBase}/api/v1/agent/sessions`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          goal: 'Autonomous adaptive timetable scheduling & minimal disruption repair',
          priority: ['hard_constraints', 'minimal_disruption', 'final_year_priority'],
        }),
      });
      if (!res.ok) {
        throw new Error('Could not create agent session');
      }
      const sessionData = await res.json();
      setSession(sessionData);
      setError(null);

      // Dynamically resolve active version from DB (prefer full institutional schedule with all sections)
      let vId = 0;
      try {
        const vRes = await fetch(`${apiBase}/api/v1/timetable/versions`);
        if (vRes.ok) {
          const vList = await vRes.json();
          if (Array.isArray(vList) && vList.length > 0) {
            // Sort newest first
            const sortedVList = [...vList].sort((a: any, b: any) => {
              if (a.is_active && !b.is_active) return -1;
              if (!a.is_active && b.is_active) return 1;
              return b.id - a.id;
            });
            const savedVer = getActiveVersion();
            const matched = savedVer ? sortedVList.find((v: any) => String(v.id) === String(savedVer)) : null;
            const cur = matched || sortedVList.find((v: any) => v.is_active) || sortedVList[0];
            vId = cur.id;
            setActiveVersionId(cur.id);
            saveActiveVersion(cur.id);
          }
        }
      } catch {}

      // Load initial baseline entries for diff view
      const ttParam = vId ? `version_id=${vId}&` : '';
      const ttRes = await fetch(`${apiBase}/api/v1/timetable?${ttParam}section_name=ALL`);
      if (ttRes.ok) {
        const ttData = await ttRes.json();
        setOriginalEntries(ttData.entries || []);
      }

      return sessionData;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
    } finally {
      setLoading(false);
    }
  }, [apiBase]);

  const triggerScenario = async (scenarioType: string, targetCode?: string, affectedSections?: string[]) => {
    setLoading(true);
    setError(null);
    try {
      let currentSessionId = session?.id;
      if (!currentSessionId) {
        const fresh = await createSession();
        currentSessionId = fresh?.id;
      }
      if (!currentSessionId) {
        throw new Error('Unable to establish an active agent session.');
      }

      const res = await fetch(`${apiBase}/api/v1/agent/simulate/${scenarioType}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: currentSessionId,
          target_code: targetCode,
          affected_sections: affectedSections || [],
        }),
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        const msg = errJson.detail || `Simulation failed for ${scenarioType}`;
        throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
      }
      const result = await res.json();
      if (result.repair_recommendation?.entries) {
        setRepairedEntries(result.repair_recommendation.entries);
      }
      if (result.repair_recommendation?.original_entries && result.repair_recommendation.original_entries.length > 0) {
        setOriginalEntries(result.repair_recommendation.original_entries);
      }
      const reloaded = await loadSession(currentSessionId);
      setSession(reloaded ?? session);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Simulation request failed');
    } finally {
      setLoading(false);
    }
  };

  const observeState = async () => {
    if (!session?.id) return;
    setLoading(true);
    try {
      const res = await fetch(`${apiBase}/api/v1/agent/sessions/${session.id}/observe`, {
        method: 'POST',
      });
      if (!res.ok) throw new Error('Observe state failed');
      const reloaded = await loadSession(session.id);
      setSession(reloaded ?? session);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Observe state failed');
    } finally {
      setLoading(false);
    }
  };

  const decideRepair = async (decision: 'approved' | 'rejected') => {
    if (!session?.id) return;
    setLoading(true);
    try {
      const res = await fetch(`${apiBase}/api/v1/agent/sessions/${session.id}/repair-decision`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          decision,
          rationale: decision === 'approved'
            ? 'Approved from agent console: minimal disruption repair confirmed.'
            : 'Rejected: rollback requested to preserve pre-disruption snapshot.',
        }),
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail || 'Repair decision failed');
      }
      const data = await res.json();
      const applyError = data.payload?.apply_error;
      if (applyError) {
        throw new Error(`Repair refused by validator: ${applyError}`);
      }
      if (decision === 'approved' && repairedEntries.length > 0) {
        setOriginalEntries(repairedEntries);
        setRepairedEntries([]);
      }
      const reloaded = await loadSession(session.id);
      setSession(reloaded ?? session);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Decision failed');
    } finally {
      setLoading(false);
    }
  };

  const validateRepair = async () => {
    if (!session?.id) return;
    setLoading(true);
    try {
      const roomCode = session.context?.last_room || (repairedEntries.length > 0 ? repairedEntries[0]?.room : undefined) || (originalEntries.length > 0 ? originalEntries[0]?.room : undefined);
      if (!roomCode) {
        throw new Error('No target room available in active session to validate.');
      }
      const res = await fetch(`${apiBase}/api/v1/agent/sessions/${session.id}/repair-validation`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          room_code: roomCode,
          affected_sections: session.context?.affected_sections || [],
          check_type: 'full_constraint_validation',
        }),
      });
      if (!res.ok) throw new Error('Validation failed');
      const reloaded = await loadSession(session.id);
      setSession(reloaded ?? session);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Validation failed');
    } finally {
      setLoading(false);
    }
  };

  const executeRollback = async () => {
    if (!session?.id) return;
    setLoading(true);
    try {
      const res = await fetch(`${apiBase}/api/v1/agent/sessions/${session.id}/rollback`, {
        method: 'POST',
      });
      if (!res.ok) throw new Error('Rollback failed');
      setRepairedEntries([]);
      const reloaded = await loadSession(session.id);
      setSession(reloaded ?? session);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Rollback failed');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    createSession();
  }, [createSession]);

  useEffect(() => {
    if (!session?.id) return;
    const wsUrl = `${getWsBaseUrl()}/api/v1/agent/stream/${session.id}`;
    let socket: WebSocket | null = null;
    try {
      socket = new WebSocket(wsUrl);
      socket.onmessage = (evt) => {
        try {
          const data = JSON.parse(evt.data);
          if (data.type === 'AGENT_EVENT' || data.type === 'SESSION_UPDATE') {
            loadSession(session.id);
          }
        } catch {}
      };
    } catch {}

    return () => {
      if (socket) socket.close();
    };
  }, [session?.id, loadSession]);

  const eventList = (session?.events || []) as any[];

  return (
    <div className="space-y-3 w-full max-w-full pb-10 font-sans">

      {/* ── Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-100 dark:border-slate-800">
        <div>
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-indigo-50 dark:bg-indigo-950/40 text-indigo-700 dark:text-indigo-300 text-[11px] font-bold border border-indigo-200 dark:border-indigo-800 mb-1">
            <Activity className="w-3 h-3" /> VFSTR AI Timetable Assistant
          </div>
          <h1 className="text-xl font-black text-slate-900 dark:text-white tracking-tight">Automated Scheduling Studio</h1>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">Clash-free schedules with intelligent multi-agent automation.</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button type="button" onClick={() => setShowAgentTopology((prev) => !prev)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-indigo-200 dark:border-indigo-800 bg-indigo-50/70 dark:bg-indigo-950/40 text-indigo-700 dark:text-indigo-300 font-bold text-xs hover:bg-indigo-100 transition-all"
          >
            <Workflow className="w-3.5 h-3.5" /> Network {showAgentTopology ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
          </button>
          <button type="button" disabled={loading} onClick={() => createSession()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 font-semibold text-xs hover:bg-slate-50 transition-all"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> New Session
          </button>
          <button type="button" disabled={loading} onClick={observeState}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-indigo-200 dark:border-indigo-800 bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 font-semibold text-xs hover:bg-indigo-100 transition-all"
          >
            <Activity className="w-3.5 h-3.5" /> Refresh
          </button>
          <button type="button" disabled={loading} onClick={executeRollback}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/50 text-red-600 dark:text-red-400 font-semibold text-xs hover:bg-red-100 transition-all"
          >
            <RotateCcw className="w-3.5 h-3.5" /> Rollback
          </button>
        </div>
      </div>



      {/* ── Agent Topology (collapsible) ── */}
      {showAgentTopology && (
        <div className="p-3 rounded-xl border border-indigo-200 dark:border-indigo-800 bg-white dark:bg-slate-900 shadow-sm space-y-2">
          <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-2">
            <h2 className="text-xs font-extrabold text-slate-900 dark:text-white flex items-center gap-1.5"><Workflow className="w-3.5 h-3.5 text-indigo-600" /> System Components</h2>
            <button type="button" onClick={() => setShowAgentTopology(false)} className="text-[11px] text-slate-400 hover:text-slate-600 font-bold cursor-pointer">Close ✕</button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2 text-[11px]">
            {[
              { color: 'blue', Icon: Radio, title: '1. Monitoring', items: [{ name: 'Room & Venue Sizing', tag: 'Facilities', desc: 'Monitors capacity & ensures sufficient seats.' }, { name: 'Substitute Finder', tag: 'WhatsApp', desc: 'Checks workloads & sends substitution invites.' }] },
              { color: 'indigo', Icon: Users, title: '2. Academic Rules', items: [{ name: 'Curriculum Requirements', tag: 'Quotas', desc: 'Enforces weekly hours (Yr2:36h, Yr3:45h, Yr4:39h).' }, { name: 'Teacher Workload', tag: 'Caps', desc: 'Prevents fatigue by capping daily classes.' }, { name: 'Lab & Venue Matching', tag: 'Facilities', desc: 'Assigns GPU labs; minimises campus walking.' }] },
              { color: 'purple', Icon: Cpu, title: '3. Conflict Resolution', items: [{ name: 'Conflict Resolver', tag: 'Triage', desc: 'Identifies root causes of room/instructor clashes.' }, { name: 'Fast Decision Engine', tag: '<35ms', desc: 'Evaluates candidates in under 35 milliseconds.' }, { name: 'Safety Verification', tag: 'Consensus', desc: 'Confirms agreement across all constraint agents.' }] },
              { color: 'emerald', Icon: ShieldCheck, title: '4. Verification', items: [{ name: 'Zero-Clash Validator', tag: '0 Clashes', desc: 'Verifies zero room & teacher overlaps.' }, { name: 'Safe Storage Guard', tag: 'Protected', desc: 'Ensures writes never corrupt active data.' }, { name: 'System Integration', tag: 'MCP', desc: 'Standardized interfaces for all engines.' }] },
            ].map(({ color, Icon, title, items }) => (
              <div key={title} className="p-2 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-slate-800/40 space-y-1.5">
                <div className={`font-bold text-${color}-600 dark:text-${color}-400 uppercase tracking-wider text-[10px] flex items-center gap-1`}>
                  <Icon className="w-3 h-3" /> {title}
                </div>
                {items.map(({ name, tag, desc }) => (
                  <div key={name} className="p-1.5 rounded-md bg-white dark:bg-slate-900 border border-slate-100 dark:border-slate-800">
                    <div className={`flex items-center justify-between font-bold text-slate-900 dark:text-white text-[10px]`}>
                      <span>{name}</span><span className={`text-[9px] text-${color}-600 font-mono`}>{tag}</span>
                    </div>
                    <p className="text-[9px] text-slate-500 dark:text-slate-400 mt-0.5 leading-snug">{desc}</p>
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 dark:bg-red-950/40 px-3 py-2 text-xs font-semibold text-red-700 dark:text-red-300">{error}</div>
      )}

      {/* ── Tab Bar ── */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-1 p-1 bg-slate-100/90 dark:bg-slate-800/60 rounded-xl border border-slate-200/80 dark:border-slate-800">
        <div className="flex flex-wrap items-center gap-0.5">
          {([
            { id: 'synthesis',  Icon: Bot,       label: 'Auto Generator' },
            { id: 'simulation', Icon: Zap,        label: 'Emergency Drills' },
            { id: 'substitute', Icon: UserCheck,  label: 'Substitute' },
            { id: 'exam',       Icon: Calendar,   label: 'Exam Timetable' },
            { id: 'pareto',     Icon: Compass,    label: 'Schedule Quality' },
          ] as const).map(({ id, Icon, label }) => (
            <button key={id} type="button" onClick={() => setActiveTab(id)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                activeTab === id ? 'bg-indigo-600 text-white shadow-xs' : 'text-slate-600 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-700/60'
              }`}
            >
              <Icon className="w-3.5 h-3.5" /> {label}
            </button>
          ))}
        </div>
        <div className="hidden sm:flex items-center gap-2 px-2.5 py-1 bg-white/70 dark:bg-slate-900/60 rounded-lg border border-slate-200/60 dark:border-slate-700 text-[10px] font-medium text-slate-500 dark:text-slate-400 shrink-0">
          <span className="flex items-center gap-1 font-bold text-slate-800 dark:text-slate-200"><span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" /> Live DB</span>
          <span className="text-slate-300 dark:text-slate-700">•</span><span>44 Sections · 39 Venues</span>
          <span className="text-slate-300 dark:text-slate-700">•</span>
          <span className="font-mono text-indigo-600 dark:text-indigo-400 font-bold">{originalEntries.length > 0 ? `${originalEntries.length} Slots` : '1,000 Slots/Wk'}</span>
        </div>
      </div>

      {/* Tab Panel 1: 7-Agent Society Workspace */}
      {activeTab === 'synthesis' && (
        <MultiAgentSynthesisWorkspace
          versionId={activeVersionId}
          initialDirective={appliedDirective}
          onSynthesisComplete={(entries) => {
            if (entries && entries.length > 0) {
              setRepairedEntries(entries);
            }
          }}
        />
      )}

      {/* Tab 2: Emergency Drills */}
      {activeTab === 'simulation' && (
        <div className="space-y-2.5">
          <MissionSimulator onTriggerScenario={triggerScenario} loading={loading} />

          {session && (
            <div className="space-y-2.5">
              {repairedEntries.length > 0 ? (
                <DiffView
                  originalEntries={originalEntries}
                  repairedEntries={repairedEntries}
                  stabilityScore={session.context?.repair_metrics?.stability_score || 95}
                  movedCount={session.context?.repair_metrics?.moved_count || repairedEntries.length}
                  displacedSections={session.context?.repair_metrics?.displaced_sections || []}
                  onRollback={executeRollback}
                  loading={loading}
                />
              ) : (
                <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-2.5 shadow-2xs flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2">
                    <Radio className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400 animate-pulse shrink-0" />
                    <div>
                      <span className="font-bold text-slate-800 dark:text-slate-200">Incident Drill Environment Ready</span>
                      <span className="text-[11px] text-slate-400 ml-1.5 hidden sm:inline">— Select a drill above to test autonomous repair.</span>
                    </div>
                  </div>
                  <div className="text-[10px] font-mono text-slate-500 shrink-0 px-2 py-0.5 rounded bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
                    {originalEntries.length > 0 ? `${originalEntries.length} Slots Loaded` : 'Live Schedule Active'}
                  </div>
                </div>
              )}

              {/* Lower Section: Trace & Operations Console */}
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-2.5">
                {/* Left: Decision trace */}
                <div className="lg:col-span-2">
                  <DecisionTrace events={eventList} currentStep={session.current_step} status={session.status} />
                </div>

                {/* Right: Controls & Telemetry */}
                <div className="space-y-2.5">
                  {/* Session Details */}
                  <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 shadow-2xs">
                    <div className="flex items-center justify-between mb-2 pb-1.5 border-b border-slate-100 dark:border-slate-800">
                      <h3 className="text-xs font-bold text-slate-900 dark:text-white flex items-center gap-1">
                        <Cpu className="w-3.5 h-3.5 text-indigo-500" />
                        Session Telemetry
                      </h3>
                      <span className="text-[10px] font-mono font-bold px-1.5 py-0.2 rounded bg-slate-100 dark:bg-slate-800 text-slate-500 border border-slate-200 dark:border-slate-700">
                        #{session.id}
                      </span>
                    </div>
                    <div className="space-y-1.5 text-xs">
                      <div className="flex justify-between items-center p-1.5 rounded-lg bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-750">
                        <span className="text-slate-500 text-[11px]">Solver Step:</span>
                        <span className="font-bold text-indigo-600 dark:text-indigo-400 font-mono text-[11px]">{session.current_step.toUpperCase()}</span>
                      </div>
                      <div className="flex justify-between items-center p-1.5 rounded-lg bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-750">
                        <span className="text-slate-500 text-[11px]">Status:</span>
                        <span className="inline-flex items-center gap-1 font-bold text-emerald-600 dark:text-emerald-400 font-mono text-[11px]">
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                          {session.status.toUpperCase()}
                        </span>
                      </div>
                      <div className="p-1.5 rounded-lg bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-750">
                        <span className="text-slate-500 block mb-0.5 text-[10px]">Objective Summary:</span>
                        <span className="font-medium text-slate-800 dark:text-slate-200 text-[11px] leading-snug">{session.summary || 'Ready for disruption stress testing.'}</span>
                      </div>
                    </div>
                  </div>

                  {/* Review & Apply */}
                  <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 shadow-2xs">
                    <div className="flex items-center gap-1.5 mb-2 pb-1.5 border-b border-slate-100 dark:border-slate-800">
                      <ShieldCheck className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
                      <h3 className="text-xs font-bold text-slate-900 dark:text-white">Review & Commit Matrix</h3>
                    </div>
                    <div className="space-y-1.5">
                      <button
                        type="button"
                        disabled={loading || repairedEntries.length === 0}
                        onClick={() => decideRepair('approved')}
                        className="w-full py-1.5 px-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold transition-all flex items-center justify-center gap-1 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed active:scale-98"
                      >
                        <CheckCircle2 className="w-3 h-3" /> Accept & Commit Solution
                      </button>
                      <button
                        type="button"
                        disabled={loading}
                        onClick={validateRepair}
                        className="w-full py-1.5 px-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold transition-all flex items-center justify-center gap-1 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed active:scale-98"
                      >
                        <ShieldCheck className="w-3 h-3" /> Run Conflict Check
                      </button>
                      <button
                        type="button"
                        disabled={loading || repairedEntries.length === 0}
                        onClick={() => decideRepair('rejected')}
                        className="w-full py-1.5 px-2.5 rounded-lg border border-red-200 dark:border-red-900 bg-red-50/80 dark:bg-red-950/40 text-red-600 dark:text-red-400 text-xs font-bold hover:bg-red-100 transition-all flex items-center justify-center gap-1 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed active:scale-98"
                      >
                        <AlertTriangle className="w-3 h-3" /> Reject & Revert
                      </button>
                      <Link
                        href="/schedule"
                        className="w-full block text-center py-1.5 px-2.5 rounded-lg border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-xs font-semibold hover:bg-slate-50 dark:hover:bg-slate-800 transition-all"
                      >
                        Open Master Timetable →
                      </Link>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Tab Panel 3: Substitute Dispatcher */}
      {activeTab === 'substitute' && (
        <SubstituteDispatcherPanel sessionId={session?.id} versionId={activeVersionId} />
      )}

      {/* Tab Panel 4: Exam Scheduler */}
      {activeTab === 'exam' && (
        <ExamSchedulerPanel versionId={activeVersionId} />
      )}

      {/* Tab Panel 5: Pareto Trade-offs */}
      {activeTab === 'pareto' && (
        <ParetoExplorerPanel
          versionId={activeVersionId}
          onApplyProfile={(profileId, profileName) => {
            setAppliedDirective(`Optimize schedule emphasizing ${profileName} profile (Focus ID: ${profileId})`);
            setActiveTab('synthesis');
          }}
        />
      )}
    </div>
  );
}
