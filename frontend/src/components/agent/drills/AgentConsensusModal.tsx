'use client';

import React from 'react';
import {
  X,
  ShieldCheck,
  CheckCircle2,
  AlertTriangle,
  BookOpen,
  Users,
  Building2,
  Clock,
  HeartHandshake,
  Server,
  Zap,
} from 'lucide-react';
import { AgentVoteRecord } from './types';

interface AgentConsensusModalProps {
  isOpen: boolean;
  onClose: () => void;
  votes: AgentVoteRecord[];
  stabilityScore?: number;
}

export function AgentConsensusModal({
  isOpen,
  onClose,
  votes,
  stabilityScore,
}: AgentConsensusModalProps) {
  if (!isOpen) return null;

  const agentIcons: Record<string, React.ComponentType<{ className?: string }>> = {
    SectionCurriculumAgent: BookOpen,
    FacultyWorkloadAgent: Users,
    VenueBlockAgent: Building2,
    TemporalFlowAgent: Clock,
    StudentWelfareAgent: HeartHandshake,
    LabTechInfraAgent: Server,
    ValidatorAgent: ShieldCheck,
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/60 backdrop-blur-xs animate-in fade-in-50">
      <div className="w-full max-w-2xl bg-white dark:bg-slate-900 rounded-3xl border border-slate-200 dark:border-slate-800 shadow-2xl overflow-hidden flex flex-col max-h-[85vh] font-sans text-xs">
        {/* Header */}
        <div className="p-4 bg-slate-50 dark:bg-slate-800/60 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-2xl bg-indigo-50 dark:bg-indigo-950 text-indigo-600 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800">
              <Zap className="w-4 h-4" />
            </div>
            <div>
              <h3 className="font-black text-sm text-slate-900 dark:text-white">
                Validation vote records
              </h3>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Displays the votes returned by the audit endpoint; each vote only covers the checks implemented by that endpoint.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-xl hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Score Summary */}
        <div className="px-4 py-3 bg-indigo-50/50 dark:bg-indigo-950/20 border-b border-indigo-100 dark:border-indigo-900/40 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-500">
              Approved votes:
            </span>
            <span className="font-mono text-emerald-600 dark:text-emerald-400 font-extrabold">
              {votes.filter((vote) => vote.vote === 'APPROVE').length} / {votes.length}
            </span>
          </div>
          <div className="text-[10px] font-mono font-bold text-indigo-600 dark:text-indigo-400">
            Stability: {stabilityScore == null ? 'Not measured' : `${stabilityScore}% reported`}
          </div>
        </div>

        {/* Agent Cards List */}
        <div className="p-4 overflow-y-auto space-y-2.5 custom-scrollbar">
          {votes.length === 0 && (
            <p role="status" className="py-6 text-center text-xs text-text-muted">No validation votes are available.</p>
          )}
          {votes.map((vote) => {
            const Icon = agentIcons[vote.agent] || ShieldCheck;
            return (
              <div
                key={vote.agent}
                className="p-3 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 shadow-2xs space-y-1.5"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <div className="p-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                      <Icon className="w-3.5 h-3.5" />
                    </div>
                    <div>
                      <span className="font-extrabold text-slate-900 dark:text-white">
                        {vote.label}
                      </span>
                      <span className="text-[10px] font-mono text-slate-400 ml-1.5">
                        ({vote.agent})
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5">
                    {vote.ruleCode && (
                      <span className="text-[9px] font-mono font-bold px-1.5 py-0.2 rounded bg-slate-100 dark:bg-slate-800 text-slate-500 border border-slate-200 dark:border-slate-700">
                        {vote.ruleCode}
                      </span>
                    )}
                    <span className="inline-flex items-center gap-1 text-[10px] font-bold text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-950/60 px-2 py-0.5 rounded-full border border-emerald-200 dark:border-emerald-800">
                      <CheckCircle2 className="w-3 h-3" /> {vote.vote}
                    </span>
                  </div>
                </div>

                <div className="text-[11px] text-slate-600 dark:text-slate-400 pl-7 leading-relaxed">
                  {vote.rationale}
                </div>
              </div>
            );
          })}
        </div>

        {/* Footer */}
        <div className="p-3 bg-slate-50 dark:bg-slate-800/60 border-t border-slate-200 dark:border-slate-800 flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white font-bold text-xs shadow-xs cursor-pointer transition-all"
          >
            Close Proof Inspector
          </button>
        </div>
      </div>
    </div>
  );
}
