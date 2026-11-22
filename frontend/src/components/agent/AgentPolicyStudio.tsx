'use client';

import React, { useState, useId } from 'react';
import {
  ShieldCheck,
  Zap,
  BookOpen,
  Users,
  Building2,
  Clock,
  HeartHandshake,
  Server,
  Sliders,
  RotateCcw,
  Play,
  Settings2,
  HelpCircle,
  Sparkles,
} from 'lucide-react';

export type PolicyPreset = 'balanced' | 'research' | 'welfare' | 'efficiency';

export interface AgentPolicyConfig {
  id: string;
  name: string;
  agentName: string;
  category: 'academic' | 'infrastructure' | 'welfare' | 'gatekeeper';
  ruleCodes: string[];
  weight: number;
  strictness: 'HARD_INVARIANT' | 'HIGH' | 'MEDIUM' | 'RELAXABLE';
  hasVeto: boolean;
  description: string;
}

export interface AgentPolicyStudioProps {
  versionId?: number;
  onPolicyChange?: (configs: AgentPolicyConfig[]) => void;
  onRunSimulation?: (preset: PolicyPreset, configs: AgentPolicyConfig[]) => void;
}

const DEFAULT_POLICIES: AgentPolicyConfig[] = [
  {
    id: 'section_curriculum',
    name: 'Section Curriculum & Quota Policy',
    agentName: 'SectionCurriculumAgent',
    category: 'academic',
    ruleCodes: ['HC-12', 'HC-09', 'HC-10', 'HC-14', 'HC-15'],
    weight: 95,
    strictness: 'HARD_INVARIANT',
    hasVeto: true,
    description: 'Policy domain for weekly quotas, Minors/Honors locks, and 4th-year SL/EL; enforcement requires verified rule coverage.',
  },
  {
    id: 'faculty_workload',
    name: 'Faculty Workload & AICTE Caps',
    agentName: 'FacultyWorkloadAgent',
    category: 'academic',
    ruleCodes: ['HC-02', 'SC-01', 'SC-02', 'SC-03'],
    weight: 90,
    strictness: 'HARD_INVARIANT',
    hasVeto: true,
    description: 'Policy domain for faculty workload and fatigue; no audit is performed by editing these weights.',
  },
  {
    id: 'venue_block',
    name: 'Venue Suitability & Block Locality',
    agentName: 'VenueBlockAgent',
    category: 'infrastructure',
    ruleCodes: ['HC-01', 'HC-05', 'HC-06', 'SC-06', 'SC-07'],
    weight: 85,
    strictness: 'HIGH',
    hasVeto: false,
    description: 'Policy domain for room capacity, GPU suitability, and campus locality; execution depends on supported inputs.',
  },
  {
    id: 'temporal_flow',
    name: 'Temporal Flow & Diurnal Rhythm',
    agentName: 'TemporalFlowAgent',
    category: 'academic',
    ruleCodes: ['SC-04', 'SC-08', 'SC-09', 'SC-10'],
    weight: 75,
    strictness: 'MEDIUM',
    hasVeto: false,
    description: 'Policy domain for diurnal preferences, lecture spreading, and lab starts; these settings do not confirm a schedule.',
  },
  {
    id: 'student_welfare',
    name: 'Student Welfare & Fatigue Guard',
    agentName: 'StudentWelfareAgent',
    category: 'welfare',
    ruleCodes: ['HC-07', 'SC-11', 'SC-12'],
    weight: 80,
    strictness: 'HIGH',
    hasVeto: false,
    description: 'Policy domain for lunch spacing, fatigue, and idle gaps; behavior depends on active solver and evaluator support.',
  },
  {
    id: 'lab_tech_infra',
    name: 'Lab Hardware & Thermal Cycles',
    agentName: 'LabTechInfraAgent',
    category: 'infrastructure',
    ruleCodes: ['HC-08', 'SC-08'],
    weight: 85,
    strictness: 'HARD_INVARIANT',
    hasVeto: true,
    description: 'Policy domain for lab duration and maintenance windows; supported duration rules must be validated separately.',
  },
  {
    id: 'validator_gate',
    name: 'Zero-Clash Mathematical Gatekeeper',
    agentName: 'ValidatorAgent',
    category: 'gatekeeper',
    ruleCodes: ['HC-01', 'HC-02', 'HC-03', 'HC-04'],
    weight: 100,
    strictness: 'HARD_INVARIANT',
    hasVeto: true,
    description: 'Intended validation role. Only a returned independent checker result establishes a veto decision.',
  },
];

export function AgentPolicyStudio({
  versionId,
  onPolicyChange,
  onRunSimulation,
}: AgentPolicyStudioProps) {
  const [policies, setPolicies] = useState<AgentPolicyConfig[]>(DEFAULT_POLICIES);
  const [selectedPreset, setSelectedPreset] = useState<PolicyPreset>('balanced');
  const [consensusThreshold, setConsensusThreshold] = useState<number>(7);
  const [isAuditing, setIsAuditing] = useState(false);
  const [auditSuccess, setAuditSuccess] = useState<string | null>(null);

  const policySearchId = useId();

  const agentIcons: Record<string, React.ComponentType<{ className?: string }>> = {
    SectionCurriculumAgent: BookOpen,
    FacultyWorkloadAgent: Users,
    VenueBlockAgent: Building2,
    TemporalFlowAgent: Clock,
    StudentWelfareAgent: HeartHandshake,
    LabTechInfraAgent: Server,
    ValidatorAgent: ShieldCheck,
  };

  const handlePresetSelect = (preset: PolicyPreset) => {
    setSelectedPreset(preset);
    let updated = policies.map((p) => ({ ...p }));

    if (preset === 'balanced') {
      updated = DEFAULT_POLICIES.map((p) => ({ ...p }));
      setConsensusThreshold(7);
    } else if (preset === 'research') {
      updated = updated.map((p) => {
        if (p.id === 'faculty_workload') return { ...p, weight: 100, strictness: 'HARD_INVARIANT' as const };
        if (p.id === 'venue_block') return { ...p, weight: 95 };
        return p;
      });
      setConsensusThreshold(7);
    } else if (preset === 'welfare') {
      updated = updated.map((p) => {
        if (p.id === 'student_welfare') return { ...p, weight: 100, strictness: 'HARD_INVARIANT' as const };
        if (p.id === 'temporal_flow') return { ...p, weight: 90 };
        return p;
      });
      setConsensusThreshold(6);
    } else if (preset === 'efficiency') {
      updated = updated.map((p) => {
        if (p.id === 'venue_block') return { ...p, weight: 100 };
        if (p.id === 'temporal_flow') return { ...p, weight: 85 };
        return p;
      });
      setConsensusThreshold(6);
    }

    setPolicies(updated);
    onPolicyChange?.(updated);
  };

  const handleStrictnessChange = (id: string, strictness: AgentPolicyConfig['strictness']) => {
    const updated = policies.map((p) => (p.id === id ? { ...p, strictness } : p));
    setPolicies(updated);
    onPolicyChange?.(updated);
  };

  const handleWeightChange = (id: string, weight: number) => {
    const updated = policies.map((p) => (p.id === id ? { ...p, weight } : p));
    setPolicies(updated);
    onPolicyChange?.(updated);
  };

  const handleReset = () => {
    setPolicies(DEFAULT_POLICIES);
    setSelectedPreset('balanced');
    setConsensusThreshold(7);
    setAuditSuccess(null);
    onPolicyChange?.(DEFAULT_POLICIES);
  };

  const runConsensusAudit = () => {
    setIsAuditing(true);
    setAuditSuccess(null);
    try {
      if (!onRunSimulation) {
        setAuditSuccess('No simulation integration is connected. No votes or validation results were produced.');
        return;
      }
      onRunSimulation(selectedPreset, policies);
      setAuditSuccess('Configuration submitted. This control does not receive or verify a validation result.');
    } catch {
      setAuditSuccess('The simulation request could not be submitted. No validation result is available.');
    } finally {
      setIsAuditing(false);
    }
  };

  return (
    <div className="space-y-6 w-full max-w-full font-sans text-foreground">
      {/* Studio Header Container */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 p-6 bg-card border border-border rounded-2xl shadow-xs">
        <div className="space-y-1">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-800">
              <Sliders className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-lg font-bold tracking-tight text-foreground">
                Policy &amp; Governance Studio
              </h2>
              <p className="text-xs text-text-muted">
                Configure policy-domain weights and a local approval threshold. This form does not establish solver execution or consensus.
              </p>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2.5 flex-wrap">
          {versionId && (
            <span className="text-xs font-mono font-semibold px-2.5 py-1 rounded-lg bg-surface border border-border text-text-muted">
              Active Version: #{versionId}
            </span>
          )}
          <button
            type="button"
            onClick={handleReset}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-border bg-card text-xs font-semibold text-text-muted hover:text-foreground hover:bg-surface transition-colors cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            Reset Defaults
          </button>
          <button
            type="button"
            onClick={runConsensusAudit}
            disabled={isAuditing}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold shadow-xs transition-colors cursor-pointer disabled:opacity-50"
          >
            <Play className={`w-3.5 h-3.5 ${isAuditing ? 'animate-spin' : ''}`} />
            {isAuditing ? 'Submitting…' : 'Submit Configuration'}
          </button>
        </div>
      </div>

      {/* Success Notification Banner */}
      {auditSuccess && (
        <div
          role="status"
          className="flex items-center p-4 bg-muted/50 border border-border rounded-xl text-xs text-muted-foreground"
        >
          <span className="font-medium">{auditSuccess}</span>
        </div>
      )}

      {/* Policy Presets Section */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-bold tracking-tight text-foreground">
            Academic Policy Archetypes &amp; Optimization Presets
          </h3>
          <span className="text-xs text-text-muted">
            Select a standardized operational balance to preload recommended weights.
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {[
            {
              id: 'balanced' as PolicyPreset,
              title: 'Balanced Academic',
              tag: 'Standard VFSTR',
              desc: 'Sets balanced objective weights; hard-rule support and independent validation are reported separately.',
            },
            {
              id: 'research' as PolicyPreset,
              title: 'Research & Faculty High-Impact',
              tag: 'AICTE Workload',
              desc: 'Prioritizes faculty workload objectives where approved policy and solver support are available.',
            },
            {
              id: 'welfare' as PolicyPreset,
              title: 'Student Welfare Priority',
              tag: 'Pedagogical Flow',
              desc: 'Prioritizes student rhythm and compact schedules where those objectives are measured and supported.',
            },
            {
              id: 'efficiency' as PolicyPreset,
              title: 'Campus Venue Locality',
              tag: 'Resource Density',
              desc: 'Prioritizes venue locality and GPU suitability where inventory and policy inputs are present.',
            },
          ].map((preset) => {
            const isSelected = selectedPreset === preset.id;
            return (
              <button
                key={preset.id}
                type="button"
                onClick={() => handlePresetSelect(preset.id)}
                aria-pressed={isSelected}
                className={`p-4 rounded-2xl border text-left transition-all cursor-pointer flex flex-col justify-between ${
                  isSelected
                    ? 'border-blue-600 dark:border-blue-500 bg-blue-50/60 dark:bg-blue-950/30 ring-1 ring-blue-500/20 shadow-xs'
                    : 'border-border bg-card hover:bg-surface hover:border-slate-300 dark:hover:border-slate-700 shadow-2xs'
                }`}
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-xs text-foreground">
                      {preset.title}
                    </span>
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-surface border border-border text-text-muted font-semibold">
                      {preset.tag}
                    </span>
                  </div>
                  <p className="text-[11px] text-text-muted leading-relaxed">
                    {preset.desc}
                  </p>
                </div>

                <div className="pt-3 mt-3 border-t border-border/60 flex items-center justify-between text-[11px]">
                  <span className={`font-semibold ${isSelected ? 'text-blue-600 dark:text-blue-400' : 'text-text-muted'}`}>
                    {isSelected ? '● Active Archetype' : 'Select archetype'}
                  </span>
                  {isSelected && <Sparkles className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Configured policy-domain cards */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-bold tracking-tight text-foreground">
              Autonomous Agent Constraint Hierarchy
            </h3>
            <p className="text-xs text-text-muted">
              Fine-tune strictness levels and optimization weights per autonomous agent.
            </p>
          </div>
          <div className="flex items-center gap-2 text-xs text-text-muted">
            <span className="font-medium">Consensus Requirement:</span>
            <span className="font-mono font-bold text-foreground bg-surface px-2 py-0.5 rounded border border-border">
              {consensusThreshold} of {policies.length} configured policy domains (not an execution gate)
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
          {policies.map((policy) => {
            const Icon = agentIcons[policy.agentName] || ShieldCheck;
            return (
              <div
                key={policy.id}
                className="bg-card border border-border rounded-2xl p-4.5 shadow-xs flex flex-col justify-between space-y-4 transition-colors hover:border-slate-300 dark:hover:border-slate-700"
              >
                <div className="space-y-2.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <div className="p-2 rounded-xl bg-surface border border-border text-foreground">
                        <Icon className="w-4 h-4" />
                      </div>
                      <div>
                        <h4 className="font-bold text-xs text-foreground line-clamp-1">
                          {policy.name}
                        </h4>
                        <span className="text-[10px] font-mono text-text-muted">
                          {policy.agentName}
                        </span>
                      </div>
                    </div>
                  </div>

                  <p className="text-[11px] text-text-muted leading-relaxed line-clamp-2">
                    {policy.description}
                  </p>

                  <div className="flex items-center gap-1.5 flex-wrap">
                    {policy.hasVeto && (
                      <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-red-50 dark:bg-red-950/60 text-red-600 dark:text-red-400 border border-red-200 dark:border-red-800">
                        Hard Veto Gate
                      </span>
                    )}
                    {policy.ruleCodes.map((code) => (
                      <span
                        key={code}
                        className="text-[10px] font-mono font-semibold px-1.5 py-0.5 rounded bg-surface border border-border text-text-muted"
                      >
                        {code}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="space-y-3 pt-3 border-t border-border">
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-semibold text-text-muted">Strictness:</span>
                      <select
                        value={policy.strictness}
                        onChange={(e) => handleStrictnessChange(policy.id, e.target.value as any)}
                        aria-label={`${policy.name} strictness`}
                        className="text-[11px] bg-surface text-foreground font-semibold border border-border rounded-lg px-2 py-1 focus-visible:outline-2 focus-visible:outline-blue-500 cursor-pointer"
                      >
                        <option value="HARD_INVARIANT">Hard Invariant</option>
                        <option value="HIGH">High Priority</option>
                        <option value="MEDIUM">Medium</option>
                        <option value="RELAXABLE">Relaxable</option>
                      </select>
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-semibold text-text-muted">Objective Weight:</span>
                      <span className="font-mono font-bold text-foreground">
                        {policy.weight} / 100
                      </span>
                    </div>
                    <input
                      type="range"
                      min="10"
                      max="100"
                      step="5"
                      value={policy.weight}
                      onChange={(e) => handleWeightChange(policy.id, Number(e.target.value))}
                      aria-label={`${policy.name} weight`}
                      className="w-full accent-blue-600 cursor-pointer"
                    />
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* No validation proof is fabricated by this configuration form. */}
    </div>
  );
}

export default AgentPolicyStudio;
