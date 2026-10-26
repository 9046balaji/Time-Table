'use client';

import React, { useState, useMemo } from 'react';
import {
  Radio,
  Cpu,
  Layers,
  Search,
  Filter,
  CheckCircle2,
  Clock,
  ShieldCheck,
  Pause,
  Play,
  Download,
} from 'lucide-react';
import { DecisionTrace, DecisionTraceEvent } from '../DecisionTrace';

interface DrillTelemetryFeedProps {
  events: DecisionTraceEvent[];
  session?: any;
}

export function DrillTelemetryFeed({
  events = [],
  session,
}: DrillTelemetryFeedProps) {
  const [searchLog, setSearchLog] = useState('');
  const [filterType, setFilterType] = useState<'ALL' | 'DECISION' | 'SOLVER' | 'AUDIT'>('ALL');
  const [isPaused, setIsPaused] = useState(false);

  const filteredEvents = useMemo(() => {
    return events.filter((e) => {
      const type = String(e.event_type || '').toLowerCase();
      const source = String(e.source || '').toLowerCase();
      const summary = String(e.summary || '').toLowerCase();

      if (filterType === 'DECISION' && !type.includes('decide') && !type.includes('laya') && !source.includes('arbiter')) return false;
      if (filterType === 'SOLVER' && !type.includes('solver') && !type.includes('repair') && !source.includes('solver')) return false;
      if (filterType === 'AUDIT' && !type.includes('validate') && !type.includes('conflict') && !source.includes('validator')) return false;

      if (searchLog.trim()) {
        const q = searchLog.toLowerCase().trim();
        if (!type.includes(q) && !source.includes(q) && !summary.includes(q)) return false;
      }
      return true;
    });
  }, [events, filterType, searchLog]);

  return (
    <div className="space-y-3 font-sans text-xs">
      {/* ── Top Latency & Health Bar ── */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
        <div className="p-2.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xs flex items-center justify-between">
          <div>
            <div className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">
              System 1 Engine
            </div>
            <div className="font-extrabold text-indigo-600 dark:text-indigo-400 font-mono text-sm">
              ModernBERT 421M
            </div>
          </div>
          <span className="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded bg-emerald-50 dark:bg-emerald-950 text-emerald-600 dark:text-emerald-400 border border-emerald-200 dark:border-emerald-800">
            ~33 ms Latency
          </span>
        </div>

        <div className="p-2.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xs flex items-center justify-between">
          <div>
            <div className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">
              Bounded CP-SAT LNS
            </div>
            <div className="font-extrabold text-slate-900 dark:text-white font-mono text-sm">
              Local Repair Solver
            </div>
          </div>
          <span className="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded bg-indigo-50 dark:bg-indigo-950 text-indigo-600 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800">
            &lt;1,200 ms
          </span>
        </div>

        <div className="p-2.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xs flex items-center justify-between">
          <div>
            <div className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">
              Database Concurrency
            </div>
            <div className="font-extrabold text-emerald-600 dark:text-emerald-400 font-mono text-sm">
              Lock Immunity (40P01)
            </div>
          </div>
          <span className="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
            OCC Active
          </span>
        </div>
      </div>

      {/* ── Search & Filter Controls ── */}
      <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div className="relative flex-1 max-w-sm">
          <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={searchLog}
            onChange={(e) => setSearchLog(e.target.value)}
            placeholder="Search trace logs by step or message..."
            className="w-full pl-8 pr-3 py-1 bg-white dark:bg-slate-800 rounded-lg border border-slate-200 dark:border-slate-700 text-xs text-slate-900 dark:text-white placeholder:text-slate-400 outline-none focus:ring-2 focus:ring-indigo-500"
          />
        </div>

        <div className="flex items-center gap-1.5">
          {(
            [
              { id: 'ALL', label: 'All Traces' },
              { id: 'DECISION', label: 'Decisions' },
              { id: 'SOLVER', label: 'Solver' },
              { id: 'AUDIT', label: 'Audits' },
            ] as const
          ).map(({ id, label }) => (
            <button
              key={id}
              type="button"
              onClick={() => setFilterType(id)}
              className={`px-2 py-0.5 rounded text-[10px] font-bold cursor-pointer transition-all ${
                filterType === id
                  ? 'bg-indigo-600 text-white'
                  : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-400 border border-slate-200 dark:border-slate-700'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Decision Trace Display */}
      <DecisionTrace
        events={filteredEvents}
        currentStep={session?.current_step || 'idle'}
        status={session?.status || 'ready'}
      />
    </div>
  );
}
