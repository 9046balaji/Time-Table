'use client';
import { authenticatedFetch, getAuthToken } from '@/lib/auth';

import { useEffect, useState, useCallback } from 'react';
import { useSearchParams } from 'next/navigation';
import Link from 'next/link';
import '@/components/agent/studio.css';
import {
  Activity, AlertTriangle, CheckCircle2, ShieldCheck, RotateCcw,
  Bot, Zap, UserCheck, Calendar, Radio, Compass,
  Cpu, Database, Users, Workflow, ChevronUp, X, AlertCircle
} from 'lucide-react';
import { getApiBaseUrl, getWsBaseUrl } from '@/lib/api';
import { getSavedState, saveState, saveActiveVersion, getActiveVersion } from '@/lib/persistence';
import { sortVersionsByOrder, pickDefaultVersion } from '@/lib/versionSort';
import { useFocusTrap } from '@/hooks/useFocusTrap';
import { DecisionTrace } from '@/components/agent/DecisionTrace';
import { MissionSimulator } from '@/components/agent/MissionSimulator';
import { EmergencyDrillsContainer } from '@/components/agent/drills/EmergencyDrillsContainer';
import { DiffView } from '@/components/agent/DiffView';
import { MultiAgentSynthesisWorkspace } from '@/components/agent/MultiAgentSynthesisWorkspace';
import { SubstituteDispatcherPanel } from '@/components/agent/SubstituteDispatcherPanel';
import { ExamSchedulerPanel } from '@/components/agent/ExamSchedulerPanel';
import { StudioOperations } from '@/components/agent/StudioOperations';
import { ParetoExplorerPanel } from '@/components/agent/ParetoExplorerPanel';
import type { TimetableSlot } from '@/components/agent/drills/types';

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
  const searchParams = useSearchParams();

  useEffect(() => {
    setIsClient(true);
    // URL param takes priority over localStorage — allows deep-linking from notifications
    const tabParam = searchParams.get('tab') as AgentWorkspaceTab | null;
    const validTabs: AgentWorkspaceTab[] = ['synthesis', 'simulation', 'substitute', 'exam', 'pareto'];
    if (tabParam && validTabs.includes(tabParam)) {
      setActiveTabState(tabParam);
    } else {
      setActiveTabState(getSavedState<AgentWorkspaceTab>('vfstr_agent_tab', 'tab', 'synthesis'));
    }
  }, [searchParams]);
  const setActiveTab = (tab: AgentWorkspaceTab) => {
    setActiveTabState(tab);
    saveState('vfstr_agent_tab', tab, 'tab');
  };
  const [showAgentTopology, setShowAgentTopology] = useState(false);
  const [isRollbackModalOpen, setIsRollbackModalOpen] = useState(false);
  const [session, setSession] = useState<AgentSession | null>(null);
  const [activeVersionId, setActiveVersionId] = useState<number | undefined>(undefined);
  const [qualityDraft, setQualityDraft] = useState<{ versionId: number; entries: TimetableSlot[] } | null>(null);
  const [appliedDirective, setAppliedDirective] = useState<string>('');
  const [originalEntries, setOriginalEntries] = useState<any[]>([]);
  const [repairedEntries, setRepairedEntries] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const topologyModalRef = useFocusTrap<HTMLDivElement>({
    isOpen: showAgentTopology,
    onClose: () => setShowAgentTopology(false),
  });
  const rollbackModalRef = useFocusTrap<HTMLDivElement>({
    isOpen: isRollbackModalOpen,
    onClose: () => setIsRollbackModalOpen(false),
  });

  const apiBase = getApiBaseUrl();

  const loadSession = useCallback(async (sessionId?: number) => {
    if (sessionId) {
      const res = await authenticatedFetch(`${apiBase}/api/v1/agent/sessions/${sessionId}`);
      if (!res.ok) {
        throw new Error('Unable to load agent session');
      }
      const data = await res.json();
      setSession(data);
      setRepairedEntries(data.context?.candidate_entries || []);
      return data;
    }
    return null;
  }, [apiBase]);

  const createSession = useCallback(async () => {
    setLoading(true);
    // The version list is independent of session creation. Start it alongside
    // the session request so Agent Studio startup does not pay both latencies
    // in sequence.
    const versionsPromise = authenticatedFetch(`${apiBase}/api/v1/timetable/versions`)
      .then(async (response) => response.ok ? await response.json() : null)
      .catch(() => null);
    try {
      const res = await authenticatedFetch(`${apiBase}/api/v1/agent/sessions`, {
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
      setRepairedEntries([]);
      setError(null);

      // Dynamically resolve active version from DB (prefer full institutional schedule with all sections)
      try {
        const vList = await versionsPromise;
        if (Array.isArray(vList) && vList.length > 0) {
          const sortedVList = sortVersionsByOrder(vList);
          const savedVer = getActiveVersion();
          const matched = savedVer ? sortedVList.find((v: any) => String(v.id) === String(savedVer)) : null;
          const cur = matched || pickDefaultVersion(sortedVList) || sortedVList[0];
          setActiveVersionId(cur.id);
          saveActiveVersion(cur.id, 'version_id', cur.version_label || `V#${cur.id}`, cur.created_at_ist || undefined);
        }
      } catch { }

      return sessionData;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
    } finally {
      setLoading(false);
    }
  }, [apiBase]);

  const triggerScenario = async (scenarioType: string, targetCode?: string, affectedSections?: string[], extra?: Record<string, unknown>) => {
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

      setRepairedEntries([]);
      const res = await authenticatedFetch(`${apiBase}/api/v1/agent/simulate/${scenarioType}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: currentSessionId,
          target_code: targetCode,
          affected_sections: affectedSections || [],
          extra: { ...extra, version_id: activeVersionId },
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

  const decideRepair = async (decision: 'approved' | 'rejected') => {
    if (!session?.id) return;
    setLoading(true);
    try {
      const res = await authenticatedFetch(`${apiBase}/api/v1/agent/sessions/${session.id}/repair-decision`, {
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
      const applyResult = data.payload?.apply_result;
      if (applyResult?.status === 'held_for_dean_approval') {
        setError('Repair is held for additional operator approval. The live timetable has not changed.');
      } else if (applyResult?.status === 'applied') {
        setOriginalEntries(repairedEntries);
        setRepairedEntries([]);
        setError(null);
      } else if (decision === 'rejected') {
        setRepairedEntries([]);
        setError(null);
      }
      const reloaded = await loadSession(session.id);
      setSession(reloaded ?? session);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Decision failed');
    } finally {
      setLoading(false);
    }
  };

  const executeRollback = async () => {
    if (!session?.id) return;
    setLoading(true);
    try {
      const res = await authenticatedFetch(`${apiBase}/api/v1/agent/sessions/${session.id}/rollback`, {
        method: 'POST',
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail || 'Rollback failed');
      }
      const rollback = await res.json();
      if (Array.isArray(rollback.entries)) setOriginalEntries(rollback.entries);
      if (typeof rollback.version_id === 'number') setActiveVersionId(rollback.version_id);
      setRepairedEntries([]);
      const reloaded = await loadSession(session.id);
      setSession(reloaded ?? session);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Rollback failed');
    } finally {
      setLoading(false);
    }
  };

  const discardRepairPreview = async () => {
    if (!session?.id) return;
    setLoading(true);
    try {
      const res = await authenticatedFetch(`${apiBase}/api/v1/agent/sessions/${session.id}/discard-repair`, {
        method: 'POST',
      });
      if (!res.ok) {
        const errJson = await res.json().catch(() => ({}));
        throw new Error(errJson.detail || 'Could not discard the repair preview');
      }
      const reloaded = await loadSession(session.id);
      setSession(reloaded ?? session);
      setRepairedEntries([]);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not discard the repair preview');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    createSession();
  }, [createSession]);

  useEffect(() => {
    if (!activeVersionId) return;
    const controller = new AbortController();
    authenticatedFetch(`${apiBase}/api/v1/timetable?version_id=${activeVersionId}&section_name=ALL`, { signal: controller.signal })
      .then(response => { if (!response.ok) throw new Error('Could not load the selected timetable.'); return response.json(); })
      .then(data => { if (!controller.signal.aborted) setOriginalEntries(data.entries || []); })
      .catch(error => { if (!controller.signal.aborted) setError(error instanceof Error ? error.message : 'Could not load timetable.'); });
    return () => controller.abort();
  }, [activeVersionId, apiBase]);

  useEffect(() => {
    if (!session?.id) return;
    const wsUrl = `${getWsBaseUrl()}/api/v1/agent/stream/${session.id}`;
    const token = getAuthToken();
    if (!token) return;
    let socket: WebSocket | null = null;
    try {
      socket = new WebSocket(wsUrl, ['vfstr-auth', token]);
      socket.onmessage = (evt) => {
        try {
          const data = JSON.parse(evt.data);
          if (data.type === 'AGENT_EVENT' || data.type === 'SESSION_UPDATE') {
            loadSession(session.id).catch(() => { });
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
    <div className="studio space-y-4 w-full max-w-full pb-12 font-sans">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg sm:text-xl font-bold tracking-tight text-foreground">
            Autonomous Agent Studio
          </h1>
          <p className="text-xs text-muted-foreground">
            Multi-agent timetable synthesis, disruption repair, substitute dispatch, exams, and quality optimization
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowAgentTopology(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-colors cursor-pointer shadow-2xs"
          >
            <Workflow className="w-3.5 h-3.5 text-primary" />
            <span>Agent Topology</span>
          </button>
          {session?.id && (
            <button
              type="button"
              onClick={() => setIsRollbackModalOpen(true)}
              disabled={loading}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-rose-200 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/40 hover:bg-rose-100 dark:hover:bg-rose-900/50 text-xs font-bold text-rose-700 dark:text-rose-300 transition-colors cursor-pointer disabled:opacity-50"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Rollback Session</span>
            </button>
          )}
        </div>
      </div>

      {/* ── Apple HIG Collapsible Agent Topology Modal Sheet ── */}
      {showAgentTopology && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="topology-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/50 backdrop-blur-sm animate-in fade-in duration-200"
        >
          <div ref={topologyModalRef} className="w-full max-w-5xl rounded-3xl border border-indigo-200/80 dark:border-indigo-800/80 bg-white/95 dark:bg-slate-900/95 backdrop-blur-xl shadow-2xl p-6 space-y-4 max-h-[90vh] overflow-y-auto custom-scrollbar">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
              <div className="flex items-center gap-2.5">
                <div className="p-2 rounded-xl bg-indigo-50 dark:bg-indigo-950/80 border border-indigo-200 dark:border-indigo-800 text-indigo-600 dark:text-indigo-400">
                  <Workflow className="w-5 h-5" />
                </div>
                <div>
                  <h2 id="topology-modal-title" className="text-sm font-bold text-slate-900 dark:text-white">
                    Multi-Agent Society Topology &amp; Microservices
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    High-assurance neuro-symbolic arbitration network operating under Model Context Protocol.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowAgentTopology(false)}
                className="text-xs text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-white font-bold cursor-pointer p-2 rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
              >
                ✕ Close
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
        className="flex items-center gap-1.5 p-1.5 bg-muted/60 border border-border rounded-2xl overflow-x-auto shadow-2xs"
        role="tablist"
        aria-label="Scheduling modules"
        onKeyDown={(event) => {
          const keys: AgentWorkspaceTab[] = ['synthesis', 'simulation', 'substitute', 'exam', 'pareto'];
          let next = keys.indexOf(activeTab);
          if (event.key === 'ArrowRight') next = (next + 1) % keys.length;
          else if (event.key === 'ArrowLeft') next = (next + keys.length - 1) % keys.length;
          else if (event.key === 'Home') next = 0;
          else if (event.key === 'End') next = keys.length - 1;
          else return;
          event.preventDefault();
          setActiveTab(keys[next]);
          document.getElementById(`tab-${keys[next]}`)?.focus();
        }}
      >
        {([
          { id: 'synthesis', label: 'Timetable Builder', Icon: Calendar },
          { id: 'simulation', label: 'Disruptions', Icon: Zap },
          { id: 'substitute', label: 'Substitutes', Icon: UserCheck },
          { id: 'exam', label: 'Exams', Icon: Calendar },
          { id: 'pareto', label: 'Quality', Icon: Compass },
        ] as const).map(({ id, label, Icon }) => {
          const isSelected = activeTab === id;
          return (
            <button
              key={id}
              id={`tab-${id}`}
              role="tab"
              aria-controls={`panel-${id}`}
              aria-selected={isSelected}
              tabIndex={isSelected ? 0 : -1}
              onClick={() => setActiveTab(id)}
              className={`px-3.5 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-2 whitespace-nowrap cursor-pointer shrink-0 ${isSelected
                  ? 'bg-card text-foreground shadow-xs border border-border font-extrabold'
                  : 'text-muted-foreground hover:text-foreground hover:bg-card/50 border border-transparent'
                }`}
            >
              <Icon size={15} className={isSelected ? 'text-primary' : 'text-muted-foreground'} aria-hidden="true" />
              <span>{label}</span>
            </button>
          );
        })}
      </nav>

      {/* ── Tab Panels ── */}
      <div id={`panel-${activeTab}`} role="tabpanel" aria-labelledby={`tab-${activeTab}`}>
        {/* Tab Panel 1: 7-Agent Society Workspace */}
        {activeTab === 'synthesis' && (
          <MultiAgentSynthesisWorkspace
            versionId={activeVersionId}
            sessionId={session?.id}
            initialDirective={appliedDirective}
            initialEntries={qualityDraft?.versionId === activeVersionId ? qualityDraft?.entries : undefined}
            onVersionChange={id => { setActiveVersionId(id); saveActiveVersion(id); }}
          />
        )}

        {/* Tab Panel 2: Emergency Drills Hub */}
        {activeTab === 'simulation' && (
          <EmergencyDrillsContainer
            versionId={activeVersionId}
            onTriggerScenario={triggerScenario}
            originalEntries={originalEntries}
            repairedEntries={repairedEntries}
            repairMetrics={session?.context?.repair_metrics}
            onApproveRepair={() => decideRepair('approved')}
            onRollback={discardRepairPreview}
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
          <ExamSchedulerPanel />
        )}

        {/* Tab Panel 5: Schedule Quality & Pareto Explorer */}
        {activeTab === 'pareto' && (
          <div className="studio-stack"><ParetoExplorerPanel
            versionId={activeVersionId}
            onReviewCandidate={entries => { if (activeVersionId) setQualityDraft({ versionId: activeVersionId, entries }); setActiveTab('synthesis'); }}
            onApplyProfile={(profileId, profileName) => {
              setAppliedDirective(`Optimize schedule emphasizing ${profileName} profile (Focus ID: ${profileId})`);
              setActiveTab('synthesis');
            }}
          /><StudioOperations versionId={activeVersionId} /></div>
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
          <div ref={rollbackModalRef} className="w-full max-w-md rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-2xl space-y-4">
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

