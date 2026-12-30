'use client';

import React, { useState } from 'react';
import {
  ShieldCheck,
  CheckCircle2,
  RotateCcw,
  Zap,
  Users,
  TrendingUp,
  Table,
  Columns,
} from 'lucide-react';
import { DiffView } from '../DiffView';
import { TimetableSlot, DrillRepairMetrics } from './types';
import { RelocatedSlotsTable } from './RelocatedSlotsTable';

interface DrillResolutionHubProps {
  originalEntries: TimetableSlot[];
  repairedEntries: TimetableSlot[];
  repairMetrics?: DrillRepairMetrics;
  onApproveRepair?: () => Promise<void>;
  onRollback?: () => Promise<void>;
  loading: boolean;
  activeScenarioName?: string;
}

export function DrillResolutionHub({
  originalEntries,
  repairedEntries,
  repairMetrics,
  onApproveRepair,
  onRollback,
  loading,
  activeScenarioName: _activeScenarioName,
}: DrillResolutionHubProps) {
  const [activeView, setActiveView] = useState<'table' | 'diff'>('table');
  const [isCommitModalOpen, setIsCommitModalOpen] = useState(false);

  const stability = repairMetrics?.stability_score;
  const movedCount = repairMetrics?.moved_count;
  const displacedSections = repairMetrics?.displaced_sections;
  const agentAudits: [] = [];

  if (!repairedEntries || repairedEntries.length === 0) {
    return (
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 space-y-6 font-sans w-full max-w-full shadow-2xs">
        {/* Full-width Standby Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-100 dark:border-slate-800">
          <div className="flex items-center gap-3">
            <div className="p-3 rounded-2xl bg-indigo-50 dark:bg-indigo-950/60 text-indigo-600 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800 shrink-0">
              <Zap className="w-6 h-6 animate-pulse" />
            </div>
            <div>
              <h3 className="font-black text-base text-slate-900 dark:text-white">
                Incident Drill Resolution Hub &bull; Standby Mode
              </h3>
              <p className="text-xs text-slate-600 dark:text-slate-400">
                No repair result is available. Trigger a drill to request a candidate and review the returned validation evidence.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-50 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 font-mono text-[11px] font-bold border border-emerald-200 dark:border-emerald-800">
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
              Repair status: idle
            </span>
          </div>
        </div>

        {/* Full-Page Status Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          <div className="p-4 rounded-2xl bg-slate-50/70 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-800 space-y-1">
            <div className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Room inventory</div>
            <div className="text-xl font-black text-slate-900 dark:text-white font-mono">Not measured</div>
            <p className="text-[10.5px] text-slate-600">Venue inventory is not attached to this view</p>
          </div>
          <div className="p-4 rounded-2xl bg-slate-50/70 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-800 space-y-1">
            <div className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Section scope</div>
            <div className="text-xl font-black text-slate-700 dark:text-slate-300 font-mono">Not measured</div>
            <p className="text-[10.5px] text-slate-600">Section scope is not attached to this view</p>
          </div>
          <div className="p-4 rounded-2xl bg-slate-50/70 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-800 space-y-1">
            <div className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Faculty workload data</div>
            <div className="text-xl font-black text-slate-700 dark:text-slate-300 font-mono">Not measured</div>
            <p className="text-[10.5px] text-slate-600">Faculty workload evidence is not attached</p>
          </div>
          <div className="p-4 rounded-2xl bg-slate-50/70 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-800 space-y-1">
            <div className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Conflict count</div>
            <div className="text-xl font-black text-slate-700 dark:text-slate-300 font-mono">Not measured</div>
            <p className="text-[10.5px] text-slate-600">Independent conflict validation is not attached</p>
          </div>
        </div>

        {/* Validation status */}
        <div className="space-y-2">
          <div className="text-[11px] font-black uppercase tracking-wider text-slate-400">
            Validation evidence:
          </div>
          <p role="status" className="text-xs text-slate-600 dark:text-slate-400">No agent votes or independent validation records were returned.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4 font-sans text-xs">
      {/* ── 1. Impact KPI Scorecards Bar (Apple HIG Metrics) ── */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 shadow-2xs space-y-1.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-600 dark:text-slate-400 flex items-center gap-1.5">
            <TrendingUp className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
            <span>Stability Score</span>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-black text-emerald-600 dark:text-emerald-400 font-mono">
              {stability == null ? 'Not measured' : `${stability}%`}
            </span>
            <span className="text-xs font-semibold text-slate-600 dark:text-slate-400">reported</span>
          </div>
          <p className="text-[11px] text-slate-600 dark:text-slate-400">Reported repair stability metric</p>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 shadow-2xs space-y-1.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-600 dark:text-slate-400 flex items-center gap-1.5">
            <RotateCcw className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
            <span>Relocated Slots</span>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-black text-indigo-600 dark:text-indigo-400 font-mono">
              {movedCount ?? 'Not measured'}
            </span>
            <span className="text-xs font-semibold text-slate-600 dark:text-slate-400">Slots Replaced</span>
          </div>
          <p className="text-[11px] text-slate-600 dark:text-slate-400">Solver identity not included</p>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 shadow-2xs space-y-1.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-600 dark:text-slate-400 flex items-center gap-1.5">
            <Users className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" />
            <span>Displaced Cohorts</span>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-black text-amber-600 dark:text-amber-400 font-mono">
              {displacedSections == null ? 'Not measured' : displacedSections.length}
            </span>
            <span className="text-xs font-semibold text-slate-600 dark:text-slate-400">Sections</span>
          </div>
          <p className="text-[11px] text-slate-600 dark:text-slate-400">Sections requiring re-routing</p>
        </div>

        <div className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 shadow-2xs space-y-1.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-600 dark:text-slate-400 flex items-center gap-1.5">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
            <span>Physical Clashes</span>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-black text-slate-700 dark:text-slate-300 font-mono">Not measured</span>
          </div>
          <p className="text-[11px] text-slate-600 dark:text-slate-400">Independent checker result not supplied</p>
        </div>
      </div>

      {/* ── 2. Validation evidence ── */}
      <div className="p-4 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 shadow-2xs space-y-3">
        <div className="flex items-center justify-between pb-2.5 border-b border-slate-100 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
            <h4 className="font-bold text-slate-900 dark:text-white text-xs">
              Validation records
            </h4>
            <span className="text-[11px] font-bold font-mono px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
              {agentAudits.length ? `${agentAudits.length} records` : 'Not measured'}
            </span>
          </div>
          <span className="text-xs text-slate-600 dark:text-slate-400">No audit attached</span>
        </div>

        <p role="status" className="text-xs text-slate-600 dark:text-slate-400">No agent votes or independent validation records were returned.</p>
      </div>

      {/* ── 3. Relocation Matrix Toolbar (Apple HIG Segmented View Switcher) ── */}
      <div className="flex items-center justify-between">
        <h4 className="font-bold text-slate-900 dark:text-white text-xs flex items-center gap-1.5">
          <span>Candidate comparison ({repairedEntries.length} rows returned)</span>
        </h4>

        <div
          role="group"
          aria-label="Relocation view format"
          className="flex items-center gap-1 bg-slate-200/60 dark:bg-slate-800/60 p-1 rounded-xl border border-slate-300/40 dark:border-slate-700/50"
        >
          <button
            type="button"
            aria-pressed={activeView === 'table'}
            onClick={() => setActiveView('table')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer transition-all ${
              activeView === 'table'
                ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs font-bold'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            <Table className="w-3.5 h-3.5" />
            <span>Structured Table</span>
          </button>
          <button
            type="button"
            aria-pressed={activeView === 'diff'}
            onClick={() => setActiveView('diff')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer transition-all ${
              activeView === 'diff'
                ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs font-bold'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            <Columns className="w-3.5 h-3.5" />
            <span>Side-by-Side Diff</span>
          </button>
        </div>
      </div>

      {/* View Content */}
      {activeView === 'table' ? (
        <RelocatedSlotsTable
          originalEntries={originalEntries}
          repairedEntries={repairedEntries}
        />
      ) : (
        <DiffView
          originalEntries={originalEntries}
          repairedEntries={repairedEntries}
          stabilityScore={stability}
          movedCount={movedCount}
          displacedSections={displacedSections}
          loading={loading}
          onRollback={onRollback}
        />
      )}

      {/* ── 4. Action Command Execution Bar ── */}
      <div className="p-4 rounded-2xl bg-gradient-to-r from-emerald-500/10 via-slate-50 to-indigo-500/10 dark:from-emerald-950/30 dark:via-slate-900 dark:to-indigo-950/30 border border-emerald-200/80 dark:border-emerald-800/60 flex flex-col sm:flex-row items-center justify-between gap-3 shadow-xs">
        <div>
          <span className="font-bold text-slate-900 dark:text-white text-xs block">
            Ready to submit repair candidate?
          </span>
          <span className="text-[11px] text-slate-600 dark:text-slate-400">
            Applying submits this candidate to the server. The server must validate it and report the persistence outcome.
          </span>
        </div>

        <div className="flex items-center gap-2 shrink-0 w-full sm:w-auto">
          {onRollback && (
            <button
              type="button"
              disabled={loading}
              onClick={onRollback}
              className="flex-1 sm:flex-none py-2 px-3.5 rounded-xl border border-rose-300 dark:border-rose-800 bg-white dark:bg-slate-900 text-rose-600 dark:text-rose-400 font-semibold hover:bg-rose-50 dark:hover:bg-rose-950/30 transition-all flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50 text-xs shadow-2xs"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Discard</span>
            </button>
          )}

          {onApproveRepair && (
            <button
              type="button"
              disabled={loading}
              onClick={() => setIsCommitModalOpen(true)}
              className="flex-1 sm:flex-none py-2 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold shadow-md shadow-emerald-600/20 transition-all flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50 active:scale-[0.98] text-xs"
            >
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>Submit repair candidate</span>
            </button>
          )}
        </div>
      </div>

      {/* Confirmation Modal before Committing to Live DB */}
      {isCommitModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="commit-dialog-title"
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-sm animate-in fade-in duration-200"
        >
          <div className="w-full max-w-md rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 p-6 shadow-2xl space-y-4">
            <div className="flex items-start gap-3">
              <div className="p-3 rounded-2xl bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400 border border-emerald-200 dark:border-emerald-800 shrink-0">
                <CheckCircle2 className="w-6 h-6" />
              </div>
              <div className="space-y-1">
                <h3 id="commit-dialog-title" className="text-base font-bold text-slate-900 dark:text-white">
                  Submit repair candidate?
                </h3>
                <p className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed">
                  This submits {repairedEntries.length} candidate rows for server-side validation and persistence. This panel has no independent validation or audit-history result to display.
                </p>
              </div>
            </div>

            <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-slate-100 dark:border-slate-800">
              <button
                type="button"
                onClick={() => setIsCommitModalOpen(false)}
                className="px-4 py-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 font-semibold text-xs hover:bg-slate-50 dark:hover:bg-slate-700 transition-all cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={loading}
                onClick={async () => {
                  setIsCommitModalOpen(false);
                  if (onApproveRepair) await onApproveRepair();
                }}
                className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs transition-all shadow-xs flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
              >
                <CheckCircle2 className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
                <span>Submit for server validation</span>
              </button>
            </div>
          </div>
        </div>
      )}

    </div>
  );
}
