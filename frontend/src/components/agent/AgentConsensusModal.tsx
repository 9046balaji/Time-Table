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
import { useFocusTrap } from '@/hooks/useFocusTrap';
import type { AgentVoteRecord } from './drills/types';

export interface AgentConsensusModalProps {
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
  const modalRef = useFocusTrap<HTMLDivElement>({ isOpen, onClose });

  if (!isOpen) return null;

  const approvedCount = votes.filter((vote) => vote.vote === 'APPROVE').length;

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
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/60 backdrop-blur-xs animate-in fade-in-50"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={modalRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="agent-consensus-title"
        className="w-full max-w-2xl bg-card rounded-2xl border border-border shadow-2xl overflow-hidden flex flex-col max-h-[85vh] font-sans text-xs text-foreground"
      >
        {/* Header */}
        <div className="p-4 bg-surface border-b border-border flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-800">
              <Zap className="w-4 h-4" />
            </div>
            <div>
              <h3 id="agent-consensus-title" className="font-bold text-sm text-foreground">
                Validation vote records
              </h3>
              <p className="text-[11px] text-text-muted">
                Displays the votes supplied by the caller. This panel does not generate or independently verify them.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="p-1.5 rounded-xl hover:bg-surface text-text-muted hover:text-foreground transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-blue-500"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Score Summary */}
        <div className="px-4 py-3 bg-surface/50 border-b border-border flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="text-[10px] font-bold uppercase tracking-wider text-text-muted">
              Approved votes:
            </span>
            <span className="font-mono text-emerald-600 dark:text-emerald-400 font-bold">
              {approvedCount} / {votes.length}
            </span>
          </div>
          <div className="text-[10px] font-mono font-bold text-blue-600 dark:text-blue-400">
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
            const isApproved = vote.vote === 'APPROVE';
            return (
              <div
                key={vote.agent}
                className="p-3.5 rounded-xl border border-border bg-card shadow-xs space-y-1.5 transition-colors hover:border-slate-300 dark:hover:border-slate-700"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <div className="p-1.5 rounded-lg bg-surface text-foreground border border-border">
                      <Icon className="w-3.5 h-3.5" />
                    </div>
                    <div>
                      <span className="font-bold text-foreground">
                        {vote.label}
                      </span>
                      <span className="text-[10px] font-mono text-text-muted ml-1.5">
                        ({vote.agent})
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5">
                    {vote.ruleCode && (
                      <span className="text-[10px] font-mono font-bold px-1.5 py-0.5 rounded bg-surface text-text-muted border border-border">
                        {vote.ruleCode}
                      </span>
                    )}
                    <span
                      className={`inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full border ${
                        isApproved
                          ? 'text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-950/60 border-emerald-200 dark:border-emerald-800'
                          : 'text-red-600 dark:text-red-400 bg-red-50 dark:bg-red-950/60 border-red-200 dark:border-red-800'
                      }`}
                    >
                      {isApproved ? (
                        <CheckCircle2 className="w-3 h-3" />
                      ) : (
                        <AlertTriangle className="w-3 h-3" />
                      )}
                      {vote.vote}
                    </span>
                  </div>
                </div>

                <div className="text-[11px] text-text-muted pl-7 leading-relaxed">
                  {vote.rationale}
                </div>
              </div>
            );
          })}
        </div>

        {/* Footer */}
        <div className="p-3 bg-surface border-t border-border flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs shadow-xs cursor-pointer transition-colors focus-visible:outline-2 focus-visible:outline-blue-500"
          >
            Close Proof Inspector
          </button>
        </div>
      </div>
    </div>
  );
}

export default AgentConsensusModal;
