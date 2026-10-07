'use client';

import React from 'react';
import { Radio, Cpu, Activity, Clock, ShieldCheck, Terminal } from 'lucide-react';
import { DecisionTrace, DecisionTraceEvent } from '../DecisionTrace';

interface DrillTelemetryFeedProps {
  events: DecisionTraceEvent[];
  currentStep: string;
  status: string;
  sessionId?: number;
  lastExecutionTimeMs?: number;
}

export function DrillTelemetryFeed({
  events,
  currentStep,
  status,
  sessionId,
  lastExecutionTimeMs,
}: DrillTelemetryFeedProps) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
      {/* Left: Decision Trace Feed (2 columns) */}
      <div className="lg:col-span-2">
        <DecisionTrace events={events} currentStep={currentStep} status={status} />
      </div>

      {/* Right: Telemetry & Engine State (1 column) */}
      <div className="space-y-3">
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 shadow-sm space-y-3">
          <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-2">
            <h3 className="text-xs font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
              <Cpu className="w-4 h-4 text-indigo-500" />
              <span>Solver Engine Telemetry</span>
            </h3>
            {sessionId && (
              <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-500 border border-slate-200 dark:border-slate-700">
                Session #{sessionId}
              </span>
            )}
          </div>

          <div className="space-y-2 text-xs">
            <div className="flex justify-between items-center p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-750">
              <span className="text-slate-500 text-[11px]">OODA Loop Step:</span>
              <span className="font-bold text-indigo-600 dark:text-indigo-400 font-mono text-[11px] uppercase">
                {currentStep || 'IDLE'}
              </span>
            </div>

            <div className="flex justify-between items-center p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-750">
              <span className="text-slate-500 text-[11px]">Solver Latency:</span>
              <span className="font-bold text-emerald-600 dark:text-emerald-400 font-mono text-[11px]">
                {lastExecutionTimeMs ? `${lastExecutionTimeMs} ms` : '< 400 ms'}
              </span>
            </div>

            <div className="flex justify-between items-center p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-750">
              <span className="text-slate-500 text-[11px]">Neighborhood Bound:</span>
              <span className="font-bold text-slate-700 dark:text-slate-300 font-mono text-[11px]">
                Max 6 Unfrozen Slots
              </span>
            </div>

            <div className="flex justify-between items-center p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-100 dark:border-slate-750">
              <span className="text-slate-500 text-[11px]">Verification Standard:</span>
              <span className="font-bold text-emerald-600 dark:text-emerald-400 text-[11px]">
                100% Zero-Clash Gate
              </span>
            </div>
          </div>
        </div>

        <div className="p-3 rounded-2xl bg-gradient-to-br from-indigo-50/80 to-slate-50/80 dark:from-indigo-950/20 dark:to-slate-900 border border-indigo-200/60 dark:border-indigo-800/60 space-y-1.5 text-xs">
          <div className="flex items-center gap-1.5 font-bold text-indigo-900 dark:text-indigo-200">
            <Radio className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400 animate-pulse" />
            <span>Active WebSocket Stream</span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-snug">
            Real-time peer dialogue events stream over JSON-RPC 2.0 WebSockets directly from the Celery &amp; CP-SAT worker nodes.
          </p>
        </div>
      </div>
    </div>
  );
}
