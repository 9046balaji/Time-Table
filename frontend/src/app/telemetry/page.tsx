'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import {
  Activity,
  Radio,
  Cpu,
  RefreshCw,
  ArrowLeft,
  CheckCircle2,
  AlertTriangle,
  Server,
  Layers,
  Sparkles,
  Bot
} from 'lucide-react';
import { useTelemetryStore } from '@/lib/telemetryStore';
import { LiveSystemStreamChart } from '@/components/telemetry/LiveSystemStreamChart';
import { ContainerFleetGrid } from '@/components/telemetry/ContainerFleetGrid';
import { EnvironmentalGauges } from '@/components/telemetry/EnvironmentalGauges';
import { SolverAgentLivePanel } from '@/components/telemetry/SolverAgentLivePanel';
import { VfstrLogo } from '@/components/ui/VfstrLogo';
import { getSavedState, saveState } from '@/lib/persistence';

export default function TelemetryMissionControlPage() {
  const {
    snapshot,
    connectionStatus,
    latencyRttMs,
    rollingHistory,
    connect,
    disconnect,
    fetchFallbackSnapshot
  } = useTelemetryStore();

  type TelemetrySubTab = 'all' | 'infra' | 'solver' | 'agents';
  const [activeSubTab, setActiveSubTabState] = useState<TelemetrySubTab>('all');
  const [isClient, setIsClient] = useState(false);

  useEffect(() => {
    setIsClient(true);
    setActiveSubTabState(getSavedState<TelemetrySubTab>('vfstr_telemetry_subtab', 'tab', 'all'));
  }, []);
  const setActiveSubTab = (tab: TelemetrySubTab) => {
    setActiveSubTabState(tab);
    saveState('vfstr_telemetry_subtab', tab, 'tab');
  };

  useEffect(() => {
    connect();
    return () => {
      disconnect();
    };
  }, [connect, disconnect]);

  const sys = snapshot?.system;
  const db = snapshot?.database;
  const red = snapshot?.redis;
  const sol = snapshot?.solver;
  const agt = snapshot?.agent_society;

  return (
    <div className="space-y-6 w-full max-w-full pb-12">
      {/* Top Mission Control Header Banner */}
      <div className="bg-gradient-to-r from-slate-950 via-slate-900 to-indigo-950 text-white rounded-2xl p-5 shadow-lg border border-slate-800 relative overflow-hidden">
        <div className="absolute right-0 top-0 translate-x-12 -translate-y-12 w-64 h-64 bg-indigo-500/10 rounded-full blur-3xl pointer-events-none" />
        
        <div className="relative z-10 flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="w-11 h-11 rounded-xl p-1 bg-slate-900 border border-white/20 shadow-md flex items-center justify-center shrink-0">
              <VfstrLogo className="w-8 h-8" />
            </div>
            <div>
              <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 bg-white/10 backdrop-blur border border-white/20 rounded-full text-[11px] font-semibold mb-1 text-blue-200">
                <Radio className="w-3 h-3 text-emerald-400 animate-pulse" />
                <span>NOC / SOC Live Mission Control</span>
                <span>•</span>
                <span>Sub-Second Telemetry Ingest</span>
              </div>
              <h1 className="text-xl md:text-2xl font-black tracking-tight mb-1">
                University Telemetry & Observability Hub
              </h1>
              <p className="text-slate-300 text-xs max-w-2xl font-medium leading-relaxed">
                Full-stack telemetry streaming across host containers, PostgreSQL async pool, OR-Tools CP-SAT convergence, and Laya ModernBERT System 1 cognitive traces.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-2 px-3 py-1.5 bg-slate-800/80 border border-slate-700/80 rounded-xl text-xs font-mono">
              <span className={`w-2 h-2 rounded-full ${connectionStatus === 'connected' ? 'bg-emerald-500 animate-ping' : 'bg-amber-500'}`} />
              <span className="font-bold text-slate-200">
                {connectionStatus === 'connected' ? 'LIVE STREAMING (1s)' : 'FALLBACK POLLING (2s)'}
              </span>
              <span className="text-slate-300 text-[11px] tabular-nums">RTT: {latencyRttMs}ms</span>
            </div>

            <button
              type="button"
              onClick={fetchFallbackSnapshot}
              aria-label="Refresh telemetry snapshot"
              title="Refresh telemetry snapshot"
              className="inline-flex items-center gap-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 font-bold px-3 py-2 rounded-xl text-xs border border-slate-700 transition-colors active:scale-[0.98] cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
            </button>

            <Link
              href="/agent"
              className="inline-flex items-center justify-center gap-1.5 bg-gradient-to-r from-violet-500 to-purple-600 hover:from-violet-600 hover:to-purple-700 text-white font-black px-4 py-2 rounded-xl text-xs shadow-md transition-all cursor-pointer"
            >
              <Bot className="w-3.5 h-3.5" /> Agent Console
            </Link>
          </div>
        </div>
      </div>

      {/* System Resource & Database Pool Gauges */}
      <EnvironmentalGauges
        co2Ppm={null}
        tempC={null}
        noiseDb={null}
        hvacPowerKw={null}
        dbPoolActive={db?.pool_active ?? null}
        dbPoolSize={db?.pool_size ?? null}
        redisP99Ms={red?.p99_latency_ms ?? null}
      />

      {/* Domain Navigation Tabs */}
      <div role="tablist" aria-label="Telemetry domains" className="flex items-center gap-1 bg-muted p-1.5 rounded-2xl w-fit border border-border text-xs font-bold">
        <button
          role="tab"
          aria-selected={activeSubTab === 'all'}
          onClick={() => setActiveSubTab('all')}
          className={`px-4 py-2 rounded-xl transition-colors cursor-pointer ${
            activeSubTab === 'all'
              ? 'bg-card text-primary shadow-sm'
              : 'text-muted-foreground hover:text-foreground'
          }`}
        >
          All Layers
        </button>
        <button
          role="tab"
          aria-selected={activeSubTab === 'infra'}
          onClick={() => setActiveSubTab('infra')}
          className={`px-4 py-2 rounded-xl transition-colors cursor-pointer ${
            activeSubTab === 'infra'
              ? 'bg-card text-primary shadow-sm'
              : 'text-muted-foreground hover:text-foreground'
          }`}
        >
          Infra &amp; Fleet
        </button>
        <button
          role="tab"
          aria-selected={activeSubTab === 'solver'}
          onClick={() => setActiveSubTab('solver')}
          className={`px-4 py-2 rounded-xl transition-colors cursor-pointer ${
            activeSubTab === 'solver'
              ? 'bg-card text-primary shadow-sm'
              : 'text-muted-foreground hover:text-foreground'
          }`}
        >
          CP-SAT Solver
        </button>
        <button
          role="tab"
          aria-selected={activeSubTab === 'agents'}
          onClick={() => setActiveSubTab('agents')}
          className={`px-4 py-2 rounded-xl transition-colors cursor-pointer ${
            activeSubTab === 'agents'
              ? 'bg-card text-primary shadow-sm'
              : 'text-muted-foreground hover:text-foreground'
          }`}
        >
          Agent Society
        </button>
      </div>

      {/* Layer 1: Infrastructure Resource Stream */}
      {(activeSubTab === 'all' || activeSubTab === 'infra') && (
        <div className="space-y-6">
          <LiveSystemStreamChart
            data={rollingHistory}
            currentCpu={sys?.cpu_percent ?? 0}
            currentMem={sys?.memory_rss_mb ?? 0}
          />
          <ContainerFleetGrid containers={sys?.containers ?? []} />
        </div>
      )}

      {/* Layer 2: Solver & Neuro-Symbolic Agent Society */}
      {(activeSubTab === 'all' || activeSubTab === 'solver' || activeSubTab === 'agents') && (
        <SolverAgentLivePanel
          solverData={sol ?? null}
          agentData={agt ?? null}
          mode={activeSubTab === 'solver' ? 'solver' : activeSubTab === 'agents' ? 'agents' : 'all'}
        />
      )}
    </div>
  );
}
