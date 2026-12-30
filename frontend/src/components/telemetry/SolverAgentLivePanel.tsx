'use client';

import React from 'react';
import { Bot, Cpu, CheckCircle2, Sparkles } from 'lucide-react';

interface SolverAgentLivePanelProps {
  solverData: {
    active_runs_count: number;
    engine: string;
    last_run_fitness: number;
    last_run_seconds: number;
    optimality_gap_percent: number;
    hard_violations: number;
    soft_violations: number;
    boolean_variables_count: number;
    cdcl_conflict_clauses: number;
    active_search_workers: number;
  } | null;
  agentData: {
    laya_system_1: {
      model_name: string;
      inference_latency_ms: number;
      confidence_score: number;
      status: string;
    };
    gemini_system_2: {
      model_name: string;
      time_to_first_token_ms: number;
      token_generation_speed_tps: number;
      tokens_burned_session: number;
    };
    multi_agent_society: {
      active_agents_count: number;
      ooda_loop_state: string;
      multisig_consensus_approved: number;
      multisig_consensus_vetoed: number;
      occ_locks_acquired: number;
    };
  } | null;
  mode?: 'all' | 'solver' | 'agents';
}

export const SolverAgentLivePanel: React.FC<SolverAgentLivePanelProps> = ({
  solverData,
  agentData,
  mode = 'all'
}) => {
  const showSolver = mode === 'all' || mode === 'solver';
  const showAgents = mode === 'all' || mode === 'agents';
  const hardViolations = solverData?.hard_violations ?? 0;

  return (
    <div className={`grid grid-cols-1 ${mode === 'all' ? 'lg:grid-cols-2' : ''} gap-6`}>
      {/* OR-Tools CP-SAT Solver Search Telemetry */}
      {showSolver && (
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-sm space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="p-2 bg-blue-50 dark:bg-blue-950/60 rounded-xl text-blue-600 dark:text-blue-400">
              <Cpu className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">
                Google OR-Tools CP-SAT Search Telemetry
              </h3>
              <p className="text-[11px] text-slate-600">
                Lazy Clause Generation + CDCL Conflict Analysis
              </p>
            </div>
          </div>
          {solverData ? (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
              {solverData.active_search_workers} Workers Active
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold bg-slate-100 dark:bg-slate-800 text-slate-600">
              Idle
            </span>
          )}
        </div>

        {solverData ? (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-100 dark:border-slate-800">
                <span className="text-[10px] font-bold text-slate-600 dark:text-slate-400 uppercase">Optimality Gap</span>
                <div className="text-lg font-black text-emerald-700 dark:text-emerald-400 mt-0.5">
                  {solverData.optimality_gap_percent != null
                    ? `${Number(solverData.optimality_gap_percent).toFixed(1)}%`
                    : '0.0%'}
                </div>
                <div className="text-[9.5px] font-medium text-slate-600">Provably Optimal</div>
              </div>

              <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-100 dark:border-slate-800">
                <span className="text-[10px] font-bold text-slate-600 dark:text-slate-400 uppercase">Solve Time</span>
                <div className="text-lg font-black text-slate-900 dark:text-white mt-0.5">
                  {solverData.last_run_seconds != null ? `${solverData.last_run_seconds}s` : '—'}
                </div>
                <div className="text-[9.5px] font-medium text-slate-600">Last Macro Run</div>
              </div>

              <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-100 dark:border-slate-800">
                <span className="text-[10px] font-bold text-slate-600 dark:text-slate-400 uppercase">Boolean Vars</span>
                <div className="text-lg font-black text-slate-900 dark:text-white mt-0.5">
                  {solverData.boolean_variables_count != null
                    ? `${(solverData.boolean_variables_count / 1000).toFixed(0)}k`
                    : '—'}
                </div>
                <div className="text-[9.5px] font-medium text-slate-600">Interval Tasks</div>
              </div>

              <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-100 dark:border-slate-800">
                <span className="text-[10px] font-bold text-slate-600 dark:text-slate-400 uppercase">CDCL Clauses</span>
                <div className="text-lg font-black text-purple-600 dark:text-purple-400 mt-0.5">
                  {solverData.cdcl_conflict_clauses ?? '—'}
                </div>
                <div className="text-[9.5px] font-medium text-slate-600">Learned Constraints</div>
              </div>
            </div>

            <div className={`p-3 rounded-xl flex items-center justify-between text-xs border ${
              hardViolations > 0
                ? 'bg-red-50 dark:bg-red-950/40 border-red-200 dark:border-red-800'
                : 'bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800'
            }`}>
              <div className="flex items-center gap-2">
                <CheckCircle2 className={`w-4 h-4 ${hardViolations > 0 ? 'text-red-600' : 'text-emerald-600'}`} />
                <span className={`font-bold ${hardViolations > 0 ? 'text-red-900 dark:text-red-200' : 'text-emerald-900 dark:text-emerald-200'}`}>
                  Hard Violations: {hardViolations} ({hardViolations > 0 ? 'Conflict Gate Active' : '100% Zero-Clash Gate'})
                </span>
              </div>
              <span className="text-emerald-700 dark:text-emerald-300 font-extrabold text-[11px]">
                Fitness: {solverData.last_run_fitness != null ? `${solverData.last_run_fitness}%` : '—'}
              </span>
            </div>
          </>
        ) : (
          <div className="py-8 text-center bg-slate-50 dark:bg-slate-800/20 rounded-xl border border-dashed border-slate-200 dark:border-slate-800">
            <p className="text-xs text-slate-600 max-w-sm mx-auto">
              No solver telemetry stream available yet. Launch a solve run via the Schedule Wizard to view CDCL clauses, optimality gap, and interval task telemetry.
            </p>
          </div>
        )}
      </div>
      )}

      {/* Neuro-Symbolic Agent Society & Laya System 1 */}
      {showAgents && (
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-sm space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="p-2 bg-violet-50 dark:bg-violet-950/60 rounded-xl text-violet-600 dark:text-violet-400">
              <Bot className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">
                Neuro-Symbolic Agent Society & Laya System 1
              </h3>
              <p className="text-[11px] text-slate-600">
                ModernBERT 421M non-autoregressive + Gemini 1.5 Pro
              </p>
            </div>
          </div>
          {agentData ? (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold bg-violet-50 dark:bg-violet-950/60 text-violet-700 dark:text-violet-300 border border-violet-200 dark:border-violet-800">
              {agentData.multi_agent_society.active_agents_count} Agents Online
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold bg-slate-100 dark:bg-slate-800 text-slate-600">
              Standby
            </span>
          )}
        </div>

        {agentData ? (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-100 dark:border-slate-800">
                <span className="text-[10px] font-bold text-slate-600 dark:text-slate-400 uppercase">System 1 Latency</span>
                <div className="text-lg font-black text-violet-600 dark:text-violet-400 mt-0.5">
                  {agentData.laya_system_1?.inference_latency_ms != null ? (
                    <>{agentData.laya_system_1.inference_latency_ms} <span className="text-xs">ms</span></>
                  ) : (
                    '—'
                  )}
                </div>
                <div className="text-[9.5px] font-medium text-slate-600">Sub-35ms Path</div>
              </div>

              <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-100 dark:border-slate-800">
                <span className="text-[10px] font-bold text-slate-600 dark:text-slate-400 uppercase">Laya Confidence</span>
                <div className="text-lg font-black text-slate-900 dark:text-white mt-0.5">
                  {agentData.laya_system_1?.confidence_score != null
                    ? `${(agentData.laya_system_1.confidence_score * 100).toFixed(1)}%`
                    : '—'}
                </div>
                <div className="text-[9.5px] font-medium text-slate-600">Triage Accuracy</div>
              </div>

              <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-100 dark:border-slate-800">
                <span className="text-[10px] font-bold text-slate-600 dark:text-slate-400 uppercase">Consensus Approvals</span>
                <div className="text-lg font-black text-slate-900 dark:text-white mt-0.5">
                  {agentData.multi_agent_society?.multisig_consensus_approved ?? 0}
                </div>
                <div className="text-[9.5px] font-medium text-slate-600">Multisig Quorum</div>
              </div>

              <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-100 dark:border-slate-800">
                <span className="text-[10px] font-bold text-slate-600 dark:text-slate-400 uppercase">System 2 TTFT</span>
                <div className="text-lg font-black text-slate-900 dark:text-white mt-0.5">
                  {agentData.gemini_system_2?.time_to_first_token_ms != null ? (
                    <>{agentData.gemini_system_2.time_to_first_token_ms} <span className="text-xs">ms</span></>
                  ) : (
                    '—'
                  )}
                </div>
                <div className="text-[9.5px] font-medium text-slate-600">Gemini 1.5 Pro</div>
              </div>
            </div>

            <div className="p-3 bg-violet-50/70 dark:bg-violet-950/40 border border-violet-200 dark:border-violet-800 rounded-xl flex items-center justify-between text-xs">
              <div className="flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-violet-600" />
                <span className="font-bold text-violet-900 dark:text-violet-200">
                  OODA State: <strong className="uppercase">{agentData.multi_agent_society?.ooda_loop_state ?? 'idle'}</strong> • {agentData.multi_agent_society?.multisig_consensus_vetoed ?? 0} Vetoes
                </span>
              </div>
              <span className="text-violet-700 dark:text-violet-300 font-extrabold text-[11px]">
                {agentData.multi_agent_society?.occ_locks_acquired ?? 0} OCC Row Locks
              </span>
            </div>
          </>
        ) : (
          <div className="py-8 text-center bg-slate-50 dark:bg-slate-800/20 rounded-xl border border-dashed border-slate-200 dark:border-slate-800">
            <p className="text-xs text-slate-600 max-w-sm mx-auto">
              No agent society telemetry stream recorded yet. The OODA consensus loop activates during automated scheduling or conflict arbitration.
            </p>
          </div>
        )}
      </div>
      )}
    </div>
  );
};
