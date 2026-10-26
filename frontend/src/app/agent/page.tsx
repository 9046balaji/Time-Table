'use client';

import { useEffect, useState, useCallback } from 'react';
import Link from 'next/link';
import {
  Activity, AlertTriangle, CheckCircle2, RefreshCw, ShieldCheck, RotateCcw,
  Bot, Zap, UserCheck, Calendar, Radio, Compass,
  Cpu, Database, Users, Workflow, ChevronUp, ChevronDown, X, AlertCircle
} from 'lucide-react';
import { getApiBaseUrl, getWsBaseUrl } from '@/lib/api';
import { getSavedState, saveState, saveActiveVersion, getActiveVersion } from '@/lib/persistence';
import { DecisionTrace } from '@/components/agent/DecisionTrace';
import { MissionSimulator } from '@/components/agent/MissionSimulator';
import { EmergencyDrillsContainer } from '@/components/agent/drills/EmergencyDrillsContainer';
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
  const [isRollbackModalOpen, setIsRollbackModalOpen] = useState(false);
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
      } catch { }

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
        } catch { }
      };
    } catch { }

    return () => {
      if (socket) socket.close();
    };
  }, [session?.id, loadSession]);

  const eventList = (session?.events || []) as any[];

  return (
    <div className="space-y-4 w-full max-w-full pb-12 font-sans">
      {/* ── Apple HIG Header & Studio Toolbar ── */}
      <header className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-200/80 dark:border-slate-800">
        <div>
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 text-xs font-semibold border border-indigo-200/80 dark:border-indigo-800/80 mb-1.5">
            <Activity className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>VFSTR AI Operations Hub</span>
          </div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-white tracking-tight">
            Automated Scheduling Studio
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Autonomous multi-agent orchestration, incident drills, and zero-clash timetable synthesis.
          </p>
        </div>

        {/* Global Toolbar Actions */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowAgentTopology((prev) => !prev)}
            aria-expanded={showAgentTopology}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl border border-indigo-200/80 dark:border-indigo-800/80 bg-indigo-50/70 dark:bg-indigo-950/40 text-indigo-700 dark:text-indigo-300 font-semibold text-xs hover:bg-indigo-100/80 transition-all focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-indigo-500 cursor-pointer shadow-2xs"
          >
            <Workflow className="w-3.5 h-3.5" />
            <span>Network</span>
            {showAgentTopology ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>

          <button
            type="button"
            disabled={loading}
            onClick={() => createSession()}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 font-semibold text-xs hover:bg-slate-50 dark:hover:bg-slate-800 transition-all focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-indigo-500 cursor-pointer shadow-2xs disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            <span>New Session</span>
          </button>

          <button
            type="button"
            disabled={loading}
            onClick={observeState}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl border border-indigo-200 dark:border-indigo-800 bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 font-semibold text-xs hover:bg-indigo-100 transition-all focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-indigo-500 cursor-pointer shadow-2xs disabled:opacity-50"
          >
            <Activity className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>

          <button
            type="button"
            disabled={loading}
            onClick={() => setIsRollbackModalOpen(true)}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl border border-red-200 dark:border-red-900/60 bg-red-50/80 dark:bg-red-950/40 text-red-700 dark:text-red-300 font-semibold text-xs hover:bg-red-100/90 transition-all focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-red-500 cursor-pointer shadow-2xs disabled:opacity-50"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Rollback</span>
          </button>
        </div>
      </header>

      {/* ── Apple HIG Collapsible Agent Topology Disclosure ── */}
      {showAgentTopology && (
        <div className="p-4 rounded-2xl border border-indigo-200/80 dark:border-indigo-800/80 bg-white/90 dark:bg-slate-900/90 backdrop-blur-md shadow-sm space-y-3">
          <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-2.5">
            <h2 className="text-xs font-bold text-slate-900 dark:text-white flex items-center gap-2">
              <Workflow className="w-4 h-4 text-indigo-600" />
              <span>Multi-Agent Society Topology &amp; Microservices</span>
            </h2>
            <button
              type="button"
              onClick={() => setShowAgentTopology(false)}
              className="text-xs text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 font-semibold cursor-pointer px-2 py-0.5 rounded-md hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
            >
              Close ✕
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            {[
              {
                color: 'blue',
                Icon: Radio,
                title: '1. Monitoring & Telemetry',
                items: [
                  { name: 'Room & Venue Sizing', tag: 'IoT', desc: 'Monitors capacity & ensures sufficient seats via Kalman sensor filter.' },
                  { name: 'Substitute Dispatcher', tag: 'WhatsApp', desc: 'Detects leave & dispatches replacement invitations.' },
                ],
              },
              {
                color: 'indigo',
                Icon: Users,
                title: '2. Academic Constraints',
                items: [
                  { name: 'Curriculum Quotas', tag: 'HC-12', desc: 'Enforces weekly quotas: Yr2 36h, Yr3 45h, Yr4 39h.' },
                  { name: 'Faculty Workload', tag: 'AICTE', desc: 'Audits weekly rank caps & prevents >5h daily fatigue.' },
                  { name: 'Venue Block Locality', tag: 'Campus', desc: 'Enforces GPU suitability & minimizes New Block transit.' },
                ],
              },
              {
                color: 'purple',
                Icon: Cpu,
                title: '3. Arbitration & Consensus',
                items: [
                  { name: 'Master Arbiter', tag: 'Laya 421M', desc: 'Sub-35ms neuro-symbolic triage for root-cause conflicts.' },
                  { name: 'Consensus Engine', tag: 'Multisig', desc: 'Coordinates Architect, Solver, and Validator votes.' },
                  { name: 'LNS Local Repair', tag: 'CP-SAT', desc: 'Bounded CP-SAT solver for minimal-disruption fixes.' },
                ],
              },
              {
                color: 'emerald',
                Icon: ShieldCheck,
                title: '4. Mathematical Gatekeeper',
                items: [
                  { name: 'Zero-Clash Validator', tag: 'Gate', desc: 'Evaluates 1,000 slots: exactly 0 room and teacher overlaps.' },
                  { name: 'High-Assurance Writer', tag: 'Locks', desc: 'Deadlock-free canonical ascending ID transactional commits.' },
                  { name: 'MCP Tool Gateway', tag: 'JSON-RPC', desc: 'Standardized Model Context Protocol execution interfaces.' },
                ],
              },
            ].map(({ color, Icon, title, items }) => (
              <div
                key={title}
                className="p-3 rounded-xl border border-slate-200/70 dark:border-slate-800/80 bg-slate-50/70 dark:bg-slate-800/40 space-y-2"
              >
                <div className={`font-bold text-xs flex items-center gap-1.5 ${color === 'blue' ? 'text-blue-700 dark:text-blue-300' :
                    color === 'indigo' ? 'text-indigo-700 dark:text-indigo-300' :
                      color === 'purple' ? 'text-purple-700 dark:text-purple-300' :
                        'text-emerald-700 dark:text-emerald-300'
                  }`}>
                  <Icon className="w-3.5 h-3.5 shrink-0" />
                  <span>{title}</span>
                </div>
                {items.map(({ name, tag, desc }) => (
                  <div
                    key={name}
                    className="p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200/60 dark:border-slate-800"
                  >
                    <div className="flex items-center justify-between font-semibold text-slate-900 dark:text-white text-[11px]">
                      <span>{name}</span>
                      <span className="text-[10px] font-mono px-1.5 py-0.2 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 font-bold">
                        {tag}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 leading-relaxed">
                      {desc}
                    </p>
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Apple HIG Dismissible Error Banner ── */}
      {error && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-xl border border-red-200 dark:border-red-900/60 bg-red-50/90 dark:bg-red-950/40 px-3.5 py-2.5 text-xs text-red-800 dark:text-red-200 shadow-2xs"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-red-600 shrink-0" />
            <span className="font-medium">{error}</span>
          </div>
          <button
            type="button"
            onClick={() => setError(null)}
            aria-label="Dismiss error notification"
            className="text-red-500 hover:text-red-700 dark:hover:text-red-300 font-bold cursor-pointer p-1 rounded-md hover:bg-red-100/60"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* ── Apple HIG Segmented Control Navigation ── */}
      <nav
        role="tablist"
        aria-label="Automated Scheduling Studio workspaces"
        className="flex flex-col lg:flex-row lg:items-center justify-between gap-2 p-1.5 bg-slate-200/60 dark:bg-slate-800/60 backdrop-blur-md rounded-2xl border border-slate-300/40 dark:border-slate-700/50 shadow-2xs"
      >
        <div className="flex flex-wrap items-center gap-1">
          {([
            { id: 'synthesis', Icon: Bot, label: 'Auto Generator' },
            { id: 'simulation', Icon: Zap, label: 'Emergency Drills' },
            { id: 'substitute', Icon: UserCheck, label: 'Substitute Dispatch' },
            { id: 'exam', Icon: Calendar, label: 'Exam Timetable' },
            { id: 'pareto', Icon: Compass, label: 'Schedule Quality' },
          ] as const).map(({ id, Icon, label }) => {
            const isSelected = activeTab === id;
            return (
              <button
                key={id}
                id={`tab-${id}`}
                type="button"
                role="tab"
                aria-selected={isSelected}
                aria-controls={`panel-${id}`}
                tabIndex={isSelected ? 0 : -1}
                onClick={() => setActiveTab(id)}
                className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold transition-all cursor-pointer ${isSelected
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs font-bold ring-1 ring-slate-900/5 dark:ring-white/10'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-white/40 dark:hover:bg-slate-700/40'
                  }`}
              >
                <Icon className={`w-3.5 h-3.5 ${isSelected ? 'text-indigo-600 dark:text-indigo-400' : 'text-slate-500'}`} />
                <span>{label}</span>
              </button>
            );
          })}
        </div>

        {/* Live Database Status Indicator */}
        <div className="hidden sm:flex items-center gap-2.5 px-3 py-1.5 bg-white/80 dark:bg-slate-900/80 rounded-xl border border-slate-200/60 dark:border-slate-700/60 text-xs font-medium text-slate-600 dark:text-slate-300 shrink-0 shadow-2xs">
          <span className="flex items-center gap-1.5 font-bold text-slate-800 dark:text-slate-200">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            Live DB
          </span>
          <span className="text-slate-300 dark:text-slate-700">•</span>
          <span>44 Sections · 39 Venues</span>
          <span className="text-slate-300 dark:text-slate-700">•</span>
          <span className="font-mono text-indigo-600 dark:text-indigo-400 font-bold">
            {originalEntries.length > 0 ? `${originalEntries.length} Slots` : '1,000 Slots/Wk'}
          </span>
        </div>
      </nav>

      {/* ── Tab Panels ── */}
      <div id={`panel-${activeTab}`} role="tabpanel" aria-labelledby={`tab-${activeTab}`}>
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

        {/* Tab Panel 2: Emergency Drills Hub */}
        {activeTab === 'simulation' && (
          <EmergencyDrillsContainer
            onTriggerScenario={triggerScenario}
            originalEntries={originalEntries}
            repairedEntries={repairedEntries}
            repairMetrics={session?.context?.repair_metrics}
            onApproveRepair={() => decideRepair('approved')}
            onRollback={executeRollback}
            loading={loading}
            session={session}
            events={eventList}
            onNavigateToSubstituteTab={() => setActiveTab('substitute')}
          />
        )}

        {/* Tab Panel 3: Substitute Dispatcher */}
        {activeTab === 'substitute' && (
          <SubstituteDispatcherPanel sessionId={session?.id} versionId={activeVersionId} />
        )}

        {/* Tab Panel 4: Exam Scheduler */}
        {activeTab === 'exam' && (
          <ExamSchedulerPanel versionId={activeVersionId} />
        )}

        {/* Tab Panel 5: Schedule Quality & Pareto Explorer */}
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

      {/* ── Apple HIG Rollback Confirmation Sheet / Modal ── */}
      {isRollbackModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="rollback-title"
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-sm animate-in fade-in duration-200"
        >
          <div className="w-full max-w-md rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-2xl space-y-4">
            <div className="flex items-start gap-3">
              <div className="p-3 rounded-2xl bg-red-50 dark:bg-red-950/60 text-red-600 dark:text-red-400 border border-red-200 dark:border-red-900/60 shrink-0">
                <AlertTriangle className="w-6 h-6" />
              </div>
              <div className="space-y-1">
                <h3 id="rollback-title" className="text-base font-bold text-slate-900 dark:text-white">
                  Confirm Schedule Rollback?
                </h3>
                <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
                  This will revert the active session back to the pre-disruption snapshot. Any unsaved multi-agent repairs and slot relocations will be discarded.
                </p>
              </div>
            </div>

            <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                type="button"
                onClick={() => setIsRollbackModalOpen(false)}
                className="px-4 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 font-semibold text-xs hover:bg-slate-50 dark:hover:bg-slate-700 transition-all cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={async () => {
                  setIsRollbackModalOpen(false);
                  await executeRollback();
                }}
                className="px-4 py-2 rounded-xl bg-red-600 hover:bg-red-700 text-white font-bold text-xs transition-all shadow-xs flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
              >
                <RotateCcw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
                <span>Confirm Rollback</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

