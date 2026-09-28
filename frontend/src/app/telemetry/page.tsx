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
import { IoTRoomGrid } from '@/components/telemetry/IoTRoomGrid';
import { EnvironmentalGauges } from '@/components/telemetry/EnvironmentalGauges';
import { SolverAgentLivePanel } from '@/components/telemetry/SolverAgentLivePanel';
import { VfstrLogo } from '@/components/ui/VfstrLogo';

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

  const [activeSubTab, setActiveSubTab] = useState<'all' | 'infra' | 'iot' | 'solver' | 'agents'>('all');

  useEffect(() => {
    connect();
    return () => {
      disconnect();
    };
  }, [connect, disconnect]);

  const sys = snapshot?.system;
  const db = snapshot?.database;
  const red = snapshot?.redis;
  const iot = snapshot?.iot_smartclass;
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
              <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 bg-white/10 backdrop-blur border border-white/20 rounded-full text-[10px] font-semibold mb-1 text-blue-200">
                <Radio className="w-3 h-3 text-emerald-400 animate-pulse" />
                <span>NOC / SOC Live Mission Control</span>
                <span>•</span>
                <span>Sub-Second Telemetry Ingest</span>
              </div>
              <h1 className="text-xl md:text-2xl font-black tracking-tight mb-1">
                University Telemetry & Observability Hub
              </h1>
              <p className="text-slate-400 text-xs max-w-2xl font-medium leading-relaxed">
                Full-stack telemetry streaming across host containers, PostgreSQL async pool, SmartClass IoT optical sensors, OR-Tools CP-SAT convergence, and Laya ModernBERT System 1 cognitive traces.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-2 px-3 py-1.5 bg-slate-800/80 border border-slate-700/80 rounded-xl text-xs font-mono">
              <span className={`w-2 h-2 rounded-full ${connectionStatus === 'connected' ? 'bg-emerald-500 animate-ping' : 'bg-amber-500'}`} />
              <span className="font-bold text-slate-200">
                {connectionStatus === 'connected' ? 'LIVE STREAMING (1s)' : 'FALLBACK POLLING (2s)'}
              </span>
              <span className="text-slate-400 text-[10px]">RTT: {latencyRttMs}ms</span>
            </div>

            <button
              onClick={fetchFallbackSnapshot}
              className="inline-flex items-center gap-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 font-bold px-3 py-2 rounded-xl text-xs border border-slate-700 transition-all cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" />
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

      {/* Environmental & Database Pool Gauges */}
      <EnvironmentalGauges
        co2Ppm={iot?.avg_room_co2_ppm ?? 612}
        tempC={iot?.avg_room_temp_c ?? 23.1}
        noiseDb={iot?.avg_noise_db ?? 51.8}
        hvacPowerKw={iot?.active_hvac_power_kw ?? 28.4}
        dbPoolActive={db?.pool_active ?? 2}
        dbPoolSize={db?.pool_size ?? 10}
        redisP99Ms={red?.p99_latency_ms ?? 0.45}
      />

      {/* Domain Navigation Tabs */}
      <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800/60 p-1.5 rounded-2xl w-fit border border-slate-200 dark:border-slate-800 text-xs font-bold">
        <button
          onClick={() => setActiveSubTab('all')}
          className={`px-4 py-2 rounded-xl transition-all ${
            activeSubTab === 'all'
              ? 'bg-white dark:bg-slate-900 text-blue-600 dark:text-blue-400 shadow-sm'
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
          }`}
        >
          All Layers
        </button>
        <button
          onClick={() => setActiveSubTab('infra')}
          className={`px-4 py-2 rounded-xl transition-all ${
            activeSubTab === 'infra'
              ? 'bg-white dark:bg-slate-900 text-purple-600 dark:text-purple-400 shadow-sm'
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
          }`}
        >
          Infra & Fleet
        </button>
        <button
          onClick={() => setActiveSubTab('iot')}
          className={`px-4 py-2 rounded-xl transition-all ${
            activeSubTab === 'iot'
              ? 'bg-white dark:bg-slate-900 text-emerald-600 dark:text-emerald-400 shadow-sm'
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
          }`}
        >
          IoT Rooms & IAQ
        </button>
        <button
          onClick={() => setActiveSubTab('solver')}
          className={`px-4 py-2 rounded-xl transition-all ${
            activeSubTab === 'solver'
              ? 'bg-white dark:bg-slate-900 text-blue-600 dark:text-blue-400 shadow-sm'
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
          }`}
        >
          CP-SAT Solver
        </button>
        <button
          onClick={() => setActiveSubTab('agents')}
          className={`px-4 py-2 rounded-xl transition-all ${
            activeSubTab === 'agents'
              ? 'bg-white dark:bg-slate-900 text-violet-600 dark:text-violet-400 shadow-sm'
              : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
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

      {/* Layer 2: Smart Campus IoT Venue Headcounts */}
      {(activeSubTab === 'all' || activeSubTab === 'iot') && (
        <IoTRoomGrid
          rooms={iot?.rooms_live ?? []}
          ghostAlerts={iot?.ghost_alerts ?? []}
          monitoredCount={iot?.monitored_rooms_count ?? 58}
          activeCount={iot?.active_occupied_rooms ?? 44}
        />
      )}

      {/* Layer 3 & 4: Solver & Neuro-Symbolic Agent Society */}
      {(activeSubTab === 'all' || activeSubTab === 'solver' || activeSubTab === 'agents') && (
        <SolverAgentLivePanel
          solverData={sol ?? {
            active_runs_count: 0,
            engine: "Google OR-Tools CP-SAT (v9.10+)",
            last_run_fitness: 99.85,
            last_run_seconds: 4.12,
            optimality_gap_percent: 0.0,
            hard_violations: 0,
            soft_violations: 3,
            boolean_variables_count: 142850,
            cdcl_conflict_clauses: 4210,
            active_search_workers: 8
          }}
          agentData={agt ?? {
            laya_system_1: {
              model_name: "Laya System 1 (ModernBERT-large 421M)",
              inference_latency_ms: 32.8,
              confidence_score: 0.942,
              status: "ACTIVE_ONLINE"
            },
            gemini_system_2: {
              model_name: "Gemini 1.5 Pro / Flash",
              time_to_first_token_ms: 540,
              token_generation_speed_tps: 78.4,
              tokens_burned_session: 14200
            },
            multi_agent_society: {
              active_agents_count: 15,
              ooda_loop_state: "idle",
              multisig_consensus_approved: 52,
              multisig_consensus_vetoed: 0,
              occ_locks_acquired: 48
            }
          }}
        />
      )}
    </div>
  );
}
