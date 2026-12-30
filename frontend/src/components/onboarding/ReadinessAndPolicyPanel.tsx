'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { motion } from 'motion/react';
import { Cell, Pie, PieChart } from 'recharts';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  ChevronDown,
  Gauge,
  Loader2,
  LockKeyhole,
  Plus,
  RefreshCw,
  Scale,
  Search,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import type {
  AcademicRegulationItem,
  AcademicRegulationPayload,
  InstitutionConstraintItem,
  InstitutionReadinessReport,
} from '@/lib/institutionsApi';
import { useOnboardingUiStore, type OnboardingRuleFilter } from '@/lib/onboardingUiStore';
import {
  UI_CARD,
  UI_GHOST_BTN,
  UI_INPUT,
  UI_PRIMARY_BTN,
  UI_SECONDARY_BTN,
  UI_SURFACE,
  UI_TAB_BAR,
} from './onboardingPresets';

type ReviewTarget = 'calendar' | 'rooms' | 'faculty' | 'subjects' | 'assignments' | 'policies';
type RuleFilter = OnboardingRuleFilter;

export interface RuleCatalogEntry {
  code: string;
  level: string;
  can_disable: boolean;
  meaning: string;
  historical_alias_note?: string | null;
}

interface ReadinessAndPolicyPanelProps {
  policyOnly?: boolean;
  workspaceActive?: boolean;
  regulations?: AcademicRegulationItem[];
  loadingRegulations?: boolean;
  regulationsError?: string | null;
  onCreateRegulation?: (payload: AcademicRegulationPayload) => Promise<void>;
  onDeleteRegulation?: (regulationId: number) => Promise<void>;
  ruleCatalog?: RuleCatalogEntry[];
  onOpenReview?: () => void;
  onReviewSetup: (section: ReviewTarget) => void;
  readiness: InstitutionReadinessReport | null;
  loadingReadiness: boolean;
  readinessError: string | null;
  constraints: InstitutionConstraintItem[];
  loadingConstraints: boolean;
  constraintsError: string | null;
  savingConstraintCode: string | null;
  onRefreshReadiness: () => void;
  onToggleConstraint: (item: InstitutionConstraintItem) => void;
  onUpdateConstraintPolicy: (item: InstitutionConstraintItem, nextEnforcement: string, nextWeight: number) => void;
  onBackStep: () => void;
  onNextStep: () => void;
}

function humanGateLabel(status: string): string {
  switch (status) {
    case 'READY':
      return 'Ready to generate';
    case 'BLOCKED_UNSAT':
      return 'Schedule conflict detected';
    case 'NEEDS_CONFIGURATION':
      return 'Configuration incomplete';
    default:
      return status.replaceAll('_', ' ');
  }
}

function inferBlockerTarget(message: string): { target: ReviewTarget; label: string } {
  const lower = message.toLowerCase();
  if (lower.includes('calendar') || lower.includes('slot') || lower.includes('shift') || lower.includes('period') || lower.includes('timegrid')) {
    return { target: 'calendar', label: 'Open calendar' };
  }
  if (lower.includes('faculty') || lower.includes('teacher') || lower.includes('instructor') || lower.includes('workload')) {
    return { target: 'faculty', label: 'Open faculty' };
  }
  if (lower.includes('room') || lower.includes('venue') || lower.includes('lab') || lower.includes('equipment') || lower.includes('capacity')) {
    return { target: 'rooms', label: 'Open rooms' };
  }
  if (lower.includes('subject') || lower.includes('course') || lower.includes('basket') || lower.includes('curriculum')) {
    return { target: 'subjects', label: 'Open courses' };
  }
  if (lower.includes('policy') || lower.includes('constraint') || lower.includes('regulation')) {
    return { target: 'policies', label: 'Open policies' };
  }
  return { target: 'assignments', label: 'Open assignments' };
}

export function ReadinessAndPolicyPanel({
  policyOnly = false,
  workspaceActive = false,
  regulations = [],
  loadingRegulations = false,
  regulationsError = null,
  onCreateRegulation,
  onDeleteRegulation,
  ruleCatalog = [],
  onOpenReview,
  onReviewSetup,
  readiness,
  loadingReadiness,
  readinessError,
  constraints,
  loadingConstraints,
  constraintsError,
  savingConstraintCode,
  onRefreshReadiness,
  onToggleConstraint,
  onUpdateConstraintPolicy,
  onBackStep,
  onNextStep,
}: ReadinessAndPolicyPanelProps) {
  const [regCode, setRegCode] = useState('');
  const [regName, setRegName] = useState('');
  const [regMinWeekly, setRegMinWeekly] = useState(20);
  const [regMaxWeekly, setRegMaxWeekly] = useState(48);
  const [regDefaultLab, setRegDefaultLab] = useState(2);
  const [regMaxLab, setRegMaxLab] = useState(4);
  const [regBusy, setRegBusy] = useState(false);

  const ruleSearch = useOnboardingUiStore((s) => s.ruleSearch);
  const ruleFilter = useOnboardingUiStore((s) => s.ruleFilter);
  const setRuleSearch = useOnboardingUiStore((s) => s.setRuleSearch);
  const setRuleFilter = useOnboardingUiStore((s) => s.setRuleFilter);

  const catalogByCode = useMemo(
    () => new Map(ruleCatalog.map((entry) => [entry.code.toUpperCase(), entry])),
    [ruleCatalog],
  );

  const ruleCounts = useMemo(() => {
    let integrity = 0;
    let hard = 0;
    let soft = 0;
    let disabled = 0;
    for (const c of constraints) {
      const entry = catalogByCode.get(c.constraint_code.toUpperCase());
      if (entry && !entry.can_disable) integrity += 1;
      if (c.enforcement === 'HARD') hard += 1;
      else soft += 1;
      if (!c.is_enabled) disabled += 1;
    }
    return { all: constraints.length, integrity, hard, soft, disabled };
  }, [constraints, catalogByCode]);

  const filteredConstraints = useMemo(() => {
    const q = ruleSearch.trim().toLowerCase();
    return constraints.filter((c) => {
      const entry = catalogByCode.get(c.constraint_code.toUpperCase());
      const isIntegrity = entry ? !entry.can_disable : false;
      if (ruleFilter === 'integrity' && !isIntegrity) return false;
      if (ruleFilter === 'HARD' && c.enforcement !== 'HARD') return false;
      if (ruleFilter === 'SOFT' && c.enforcement !== 'SOFT') return false;
      if (ruleFilter === 'disabled' && c.is_enabled) return false;
      if (!q) return true;
      return (
        c.constraint_name.toLowerCase().includes(q) ||
        c.constraint_code.toLowerCase().includes(q) ||
        (c.description || '').toLowerCase().includes(q) ||
        (c.category || '').toLowerCase().includes(q)
      );
    });
  }, [constraints, catalogByCode, ruleFilter, ruleSearch]);

  const submitRegulation = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!onCreateRegulation || !regCode.trim() || !regName.trim() || regBusy) return;
    setRegBusy(true);
    try {
      await onCreateRegulation({
        code: regCode.trim().toUpperCase(),
        name: regName.trim(),
        min_weekly_periods: regMinWeekly,
        max_weekly_periods: regMaxWeekly,
        default_lab_block_size: regDefaultLab,
        max_lab_block_size: regMaxLab,
        is_active: true,
      });
      setRegCode('');
      setRegName('');
    } finally {
      setRegBusy(false);
    }
  };

  if (policyOnly) {
    return (
      <div className="space-y-5">
        {/* Academic Regulations */}
        <section className={`${UI_CARD} overflow-hidden`} aria-labelledby="regulations-heading">
          <div className="px-6 py-5 flex flex-wrap items-start justify-between gap-3 border-b border-slate-200/80 dark:border-[#23262d]">
            <div className="flex items-start gap-3.5 max-w-2xl">
              <div className="w-9 h-9 rounded-lg bg-amber-100 dark:bg-amber-500/20 text-amber-700 dark:text-amber-300 flex items-center justify-center shrink-0 mt-0.5">
                <Scale className="w-4 h-4" aria-hidden="true" />
              </div>
              <div className="space-y-1">
                <div className="flex items-center gap-2.5">
                  <h2 id="regulations-heading" className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                    Academic regulations &amp; practical lab durations
                  </h2>
                  <span className="rounded-full bg-amber-100/80 dark:bg-amber-500/20 px-2.5 py-0.5 text-[11px] font-semibold text-amber-900 dark:text-amber-200 tabular-nums whitespace-nowrap">
                    {regulations.filter((r) => r.is_active).length} active
                  </span>
                </div>
                <p className="text-[13px] text-slate-600 dark:text-slate-400">
                  Defines approved weekly period bounds and consecutive lab block sizes (1–12). Required when lab assignments do not specify an override.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-1">
              <Link href="/academic-policies" className={UI_GHOST_BTN}>
                Policy Approvals <ArrowUpRight className="w-3.5 h-3.5" aria-hidden="true" />
              </Link>
              <Link href="/configure?tab=institution" className={UI_GHOST_BTN}>
                Multi-Campus <ArrowUpRight className="w-3.5 h-3.5" aria-hidden="true" />
              </Link>
              <Link href="/export" className={UI_GHOST_BTN}>
                Export Profiles <ArrowUpRight className="w-3.5 h-3.5" aria-hidden="true" />
              </Link>
            </div>
          </div>

          <div className="p-6 space-y-4">
            {!workspaceActive ? (
              <p className={`${UI_SURFACE} px-4 py-3 text-[13px] text-slate-600 dark:text-slate-400`}>
                Activate this college’s workspace to view or manage academic regulations.
              </p>
            ) : loadingRegulations ? (
              <div role="status" className="py-4 flex items-center gap-2 text-[13px] text-slate-600 dark:text-slate-300">
                <Loader2 className="w-4 h-4 animate-spin text-[#533afd]" aria-hidden="true" /> Loading academic regulations…
              </div>
            ) : regulationsError ? (
              <div role="alert" className="rounded-lg border border-rose-200 dark:border-rose-900/70 bg-rose-50 dark:bg-rose-950/30 px-4 py-3 text-[13px] text-rose-800 dark:text-rose-200">
                {regulationsError}
              </div>
            ) : (
              <>
                {regulations.length === 0 ? (
                  <div className="rounded-lg border border-amber-200 dark:border-amber-800/60 bg-amber-50/70 dark:bg-amber-950/25 px-4 py-3 flex items-start gap-2.5 text-[13px] text-amber-900 dark:text-amber-200">
                    <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" aria-hidden="true" />
                    <span>No active academic regulation configured yet. Add one below so practical lab sessions pass readiness checks cleanly.</span>
                  </div>
                ) : (
                  <div className="divide-y divide-slate-200/80 dark:divide-[#23262d] rounded-lg border border-slate-200/80 dark:border-[#23262d] overflow-hidden">
                    {regulations.map((reg) => (
                      <div key={reg.id} className="px-4 py-3 flex flex-wrap items-center justify-between gap-3 bg-white dark:bg-[#0e1014] text-[13px]">
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 min-w-0">
                          <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-slate-100 dark:bg-[#1a1e26] text-slate-800 dark:text-slate-200">
                            {reg.code}
                          </span>
                          <span className="font-medium text-slate-900 dark:text-slate-100">{reg.name}</span>
                          <span className="text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                            {reg.min_weekly_periods}–{reg.max_weekly_periods} periods/wk · lab default {reg.default_lab_block_size} / max {reg.max_lab_block_size ?? reg.default_lab_block_size}
                          </span>
                        </div>
                        {onDeleteRegulation && (
                          <button
                            type="button"
                            onClick={() => void onDeleteRegulation(reg.id)}
                            aria-label={`Delete regulation ${reg.code}`}
                            className={`${UI_GHOST_BTN} text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30`}
                          >
                            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {onCreateRegulation && (
                  <form
                    onSubmit={(e) => void submitRegulation(e)}
                    className="rounded-lg border border-slate-200/80 dark:border-[#23262d] bg-slate-50/70 dark:bg-[#13161b] p-4 space-y-3"
                  >
                    <div className="grid sm:grid-cols-2 lg:grid-cols-[7rem_minmax(0,1fr)_5.5rem_5.5rem_8.5rem] gap-3 items-end text-xs">
                      <label className="space-y-1">
                        <span className="font-medium text-slate-700 dark:text-slate-300">Code</span>
                        <input
                          required
                          maxLength={30}
                          value={regCode}
                          onChange={(e) => setRegCode(e.target.value.toUpperCase())}
                          placeholder="R26"
                          className={UI_INPUT}
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="font-medium text-slate-700 dark:text-slate-300">Regulation name</span>
                        <input
                          required
                          maxLength={150}
                          value={regName}
                          onChange={(e) => setRegName(e.target.value)}
                          placeholder="e.g. UG Engineering 2026"
                          className={UI_INPUT}
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="font-medium text-slate-700 dark:text-slate-300">Min / wk</span>
                        <input
                          type="number"
                          min={1}
                          max={168}
                          value={regMinWeekly}
                          onChange={(e) => setRegMinWeekly(Number(e.target.value) || 1)}
                          className={`${UI_INPUT} tabular-nums`}
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="font-medium text-slate-700 dark:text-slate-300">Max / wk</span>
                        <input
                          type="number"
                          min={1}
                          max={168}
                          value={regMaxWeekly}
                          onChange={(e) => setRegMaxWeekly(Number(e.target.value) || 1)}
                          className={`${UI_INPUT} tabular-nums`}
                        />
                      </label>
                      <div className="space-y-1">
                        <span className="block font-medium text-slate-700 dark:text-slate-300">Lab default / max</span>
                        <div className="grid grid-cols-2 gap-1.5">
                          <input
                            aria-label="Default lab block size"
                            type="number"
                            min={1}
                            max={12}
                            value={regDefaultLab}
                            onChange={(e) => setRegDefaultLab(Number(e.target.value) || 1)}
                            className={`${UI_INPUT} tabular-nums`}
                          />
                          <input
                            aria-label="Max lab block size"
                            type="number"
                            min={regDefaultLab}
                            max={12}
                            value={regMaxLab}
                            onChange={(e) => setRegMaxLab(Number(e.target.value) || regDefaultLab)}
                            className={`${UI_INPUT} tabular-nums`}
                          />
                        </div>
                      </div>
                    </div>
                    <div className="flex justify-end">
                      <button type="submit" disabled={regBusy} className={UI_PRIMARY_BTN}>
                        <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                        {regBusy ? 'Saving…' : 'Add regulation'}
                      </button>
                    </div>
                  </form>
                )}
              </>
            )}
          </div>
        </section>

        {/* Scheduling Rules & Enforcement — High-Density Filterable Table */}
        <section className={`${UI_CARD} overflow-hidden`}>
          <div className="px-6 py-5 flex flex-wrap items-center justify-between gap-4 border-b border-slate-200/80 dark:border-[#23262d]">
            <div className="flex items-start gap-3.5">
              <div className="w-9 h-9 rounded-lg bg-indigo-100 dark:bg-[#533afd]/20 text-indigo-700 dark:text-indigo-300 flex items-center justify-center shrink-0 mt-0.5">
                <ShieldCheck className="w-4 h-4" aria-hidden="true" />
              </div>
              <div className="space-y-0.5">
                <h2 className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                  Scheduling rules &amp; enforcement
                </h2>
                <p className="text-[13px] text-slate-600 dark:text-slate-400">
                  Set rules as mandatory (Hard) or weighted preferences (Soft). Any change triggers a fresh readiness check.
                </p>
              </div>
            </div>
            <div className="flex items-center gap-3 shrink-0">
              {constraints.length > 0 && (
                <div
                  className="shrink-0"
                  aria-hidden="true"
                  ref={(el) => {
                    if (el) {
                      el.setAttribute('inert', '');
                      el.querySelectorAll('[tabindex]').forEach((n) => n.setAttribute('tabindex', '-1'));
                    }
                  }}
                >
                  <PieChart width={52} height={52} accessibilityLayer={false}>
                    <Pie
                      data={[
                        { name: 'Hard', value: Math.max(0, ruleCounts.hard - ruleCounts.integrity), color: '#533afd' },
                        { name: 'Integrity', value: ruleCounts.integrity, color: '#059669' },
                        { name: 'Soft', value: ruleCounts.soft, color: '#f59e0b' },
                      ].filter((d) => d.value > 0)}
                      dataKey="value"
                      cx={26}
                      cy={26}
                      innerRadius={16}
                      outerRadius={23}
                      stroke="none"
                      isAnimationActive={false}
                    >
                      {[
                        { name: 'Hard', value: Math.max(0, ruleCounts.hard - ruleCounts.integrity), color: '#533afd' },
                        { name: 'Integrity', value: ruleCounts.integrity, color: '#059669' },
                        { name: 'Soft', value: ruleCounts.soft, color: '#f59e0b' },
                      ]
                        .filter((d) => d.value > 0)
                        .map((entry) => (
                          <Cell key={entry.name} fill={entry.color} />
                        ))}
                    </Pie>
                  </PieChart>
                </div>
              )}
              <span className="rounded-full bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800/60 px-3 py-1 text-xs font-semibold text-emerald-800 dark:text-emerald-300 tabular-nums whitespace-nowrap">
                {constraints.filter((c) => c.is_enabled).length} of {constraints.length} enabled
              </span>
            </div>
          </div>

          {!loadingConstraints && !constraintsError && constraints.length > 0 && (
            <div className="px-6 py-3 bg-slate-50/60 dark:bg-[#121419] border-b border-slate-200/80 dark:border-[#23262d] flex flex-wrap items-center justify-between gap-3">
              <div className="relative w-full sm:w-72">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" aria-hidden="true" />
                <input
                  type="search"
                  value={ruleSearch}
                  onChange={(e) => setRuleSearch(e.target.value)}
                  placeholder="Search rules by name or code…"
                  aria-label="Search scheduling rules"
                  className={`${UI_INPUT} pl-8`}
                />
              </div>

              <div role="group" aria-label="Filter scheduling rules" className={UI_TAB_BAR}>
                {([
                  ['all', `All (${ruleCounts.all})`],
                  ['integrity', `Integrity (${ruleCounts.integrity})`],
                  ['HARD', `Hard (${ruleCounts.hard})`],
                  ['SOFT', `Soft (${ruleCounts.soft})`],
                  ['disabled', `Disabled (${ruleCounts.disabled})`],
                ] as Array<[RuleFilter, string]>).map(([key, label]) => {
                  const pressed = ruleFilter === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      aria-pressed={pressed}
                      onClick={() => setRuleFilter(key)}
                      className={`relative px-2.5 h-7 rounded-md text-xs font-semibold transition-colors cursor-pointer whitespace-nowrap tabular-nums ${
                        pressed
                          ? 'text-white'
                          : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                      }`}
                    >
                      {pressed && (
                        <motion.span
                          layoutId="rule-filter-pill"
                          transition={{ type: 'spring', stiffness: 460, damping: 34 }}
                          className="absolute inset-0 rounded-md bg-[#533afd] shadow-sm"
                          aria-hidden="true"
                        />
                      )}
                      <span className="relative z-10">{label}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {loadingConstraints ? (
            <div role="status" className="py-10 flex items-center justify-center gap-2 text-[13px] text-slate-600 dark:text-slate-300">
              <Loader2 className="w-4 h-4 animate-spin text-[#533afd]" aria-hidden="true" /> Loading scheduling rules…
            </div>
          ) : constraintsError ? (
            <div className="p-6">
              <div role="alert" className="rounded-lg border border-rose-200 dark:border-rose-900/70 bg-rose-50 dark:bg-rose-950/30 p-4 text-[13px] text-rose-800 dark:text-rose-200">
                {constraintsError}
              </div>
            </div>
          ) : constraints.length === 0 ? (
            <div className="p-8 text-center text-[13px] text-slate-600 dark:text-slate-400 space-y-1">
              <p className="font-medium text-slate-800 dark:text-slate-200">No custom rules configured yet</p>
              <p>Default tenant rules are created during college provisioning. You can continue to Readiness review to verify feasibility.</p>
            </div>
          ) : filteredConstraints.length === 0 ? (
            <div className="p-8 text-center text-[13px] text-slate-500 dark:text-slate-400 space-y-2">
              <p>No rules match the current search or filter.</p>
              <button
                type="button"
                onClick={() => { setRuleSearch(''); setRuleFilter('all'); }}
                className={UI_SECONDARY_BTN}
              >
                Reset filters
              </button>
            </div>
          ) : (
            <div className="overflow-x-auto max-h-[540px] overflow-y-auto custom-scrollbar">
              <table className="w-full text-left border-collapse">
                <thead className="sticky top-0 z-10 bg-slate-50 dark:bg-[#121419] border-b border-slate-200/80 dark:border-[#23262d] text-[11px] font-semibold uppercase tracking-wider text-slate-600 dark:text-slate-400 shadow-2xs">
                  <tr>
                    <th className="py-2.5 pl-6 pr-4">Rule</th>
                    <th className="py-2.5 px-3 w-36">Enforcement</th>
                    <th className="py-2.5 px-3 w-24">Weight</th>
                    <th className="py-2.5 pl-3 pr-6 w-28 text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200/70 dark:divide-[#20232a]">
                  {filteredConstraints.map((c) => {
                    const catalogEntry = catalogByCode.get(c.constraint_code.toUpperCase());
                    const integrityLocked = catalogEntry ? !catalogEntry.can_disable : false;
                    return (
                      <tr
                        key={c.constraint_code}
                        className="hover:bg-slate-50/70 dark:hover:bg-[#14171c]/80 transition-colors"
                      >
                        <td className="py-3 pl-6 pr-4 align-top">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-[13px] font-medium text-slate-900 dark:text-slate-100">
                              {c.constraint_name}
                            </span>
                            {integrityLocked && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 dark:bg-[#20242d] border border-slate-200/80 dark:border-[#2e3340] px-2 py-0.5 text-[10px] font-semibold text-slate-700 dark:text-slate-200">
                                <LockKeyhole className="w-2.5 h-2.5" aria-hidden="true" /> Integrity
                              </span>
                            )}
                          </div>
                          {(c.description || catalogEntry?.meaning) && (
                            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 max-w-2xl leading-snug">
                              {c.description || catalogEntry?.meaning}
                            </p>
                          )}
                          <div className="mt-1 flex items-center gap-2 text-[11px] font-mono text-slate-600 dark:text-slate-400">
                            <span>{c.constraint_code}</span>
                            {c.category && (
                              <>
                                <span aria-hidden="true">·</span>
                                <span className="font-sans uppercase tracking-wide text-[10px]">{c.category}</span>
                              </>
                            )}
                          </div>
                        </td>
                        <td className="py-3 px-3 align-top">
                          <select
                            value={c.enforcement}
                            onChange={(e) => onUpdateConstraintPolicy(c, e.target.value, c.weight)}
                            aria-label={`Enforcement for ${c.constraint_code}`}
                            className={`${UI_INPUT} h-8 text-xs`}
                          >
                            <option value="HARD">Hard rule</option>
                            <option value="SOFT">Soft preference</option>
                          </select>
                        </td>
                        <td className="py-3 px-3 align-top">
                          <input
                            type="number"
                            min={0}
                            max={10000}
                            value={c.weight}
                            onChange={(e) => onUpdateConstraintPolicy(c, c.enforcement, Number(e.target.value) || 0)}
                            aria-label={`Weight for ${c.constraint_code}`}
                            className={`${UI_INPUT} h-8 text-xs tabular-nums`}
                          />
                        </td>
                        <td className="py-3 pl-3 pr-6 align-top text-right">
                          <button
                            type="button"
                            disabled={savingConstraintCode === c.constraint_code || integrityLocked}
                            aria-pressed={c.is_enabled}
                            title={integrityLocked ? 'Core integrity constraint cannot be disabled' : undefined}
                            onClick={() => onToggleConstraint(c)}
                            className={`inline-flex items-center justify-center h-8 min-w-[78px] px-2.5 rounded-md text-xs font-medium border transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-65 whitespace-nowrap ${
                              c.is_enabled
                                ? 'border-emerald-200 dark:border-emerald-800/70 bg-emerald-50 dark:bg-emerald-950/35 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100/80 dark:hover:bg-emerald-950/60'
                                : 'border-slate-200 dark:border-[#2b2f38] bg-white dark:bg-[#14171c] text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-[#1c2027]'
                            }`}
                          >
                            {savingConstraintCode === c.constraint_code ? 'Saving…' : c.is_enabled ? 'Enabled' : 'Disabled'}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <div className="px-6 py-4 bg-slate-50/60 dark:bg-[#121419] border-t border-slate-200/80 dark:border-[#23262d] flex flex-wrap items-center justify-between gap-3">
            <button type="button" onClick={() => onReviewSetup('subjects')} className={UI_SECONDARY_BTN}>
              <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
              Back to Curriculum
            </button>
            <button
              type="button"
              onClick={() => (onOpenReview ? onOpenReview() : onNextStep())}
              className={UI_PRIMARY_BTN}
            >
              Continue to Readiness review
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>
        </section>
      </div>
    );
  }

  // Stage 7: Readiness review
  return (
    <section className={`${UI_CARD} overflow-hidden`}>
      <div className="px-6 py-5 flex flex-wrap items-start justify-between gap-4 border-b border-slate-200/80 dark:border-[#23262d]">
        <div className="flex items-start gap-3.5 flex-1 min-w-[260px]">
          <div className="w-9 h-9 rounded-lg bg-emerald-100 dark:bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 flex items-center justify-center shrink-0 mt-0.5">
            <Gauge className="w-4 h-4" aria-hidden="true" />
          </div>
          <div className="space-y-1">
            <h2 className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-100">
              Readiness &amp; pre-flight review
            </h2>
          <p className="text-[13px] text-slate-600 dark:text-slate-400">
            Confirm rooms, faculty limits, calendar slots and course assignments before generating a timetable.
          </p>
          {readiness && (
            <p className="text-xs text-slate-600 dark:text-slate-400 tabular-nums">
              Server check · Academic year {readiness.academic_year_id ?? 'default'} ·{' '}
              {readiness.aggregate_active_shifts
                ? `Active shifts: ${(readiness.shift_codes || []).join(', ') || 'none'}`
                : `Shift ${readiness.shift_code ?? 'default'}`}
            </p>
          )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={() => onReviewSetup('policies')} className={UI_SECONDARY_BTN}>
            Adjust policies
          </button>
          <button type="button" onClick={onRefreshReadiness} disabled={loadingReadiness} className={UI_SECONDARY_BTN}>
            <RefreshCw className={`w-3.5 h-3.5 ${loadingReadiness ? 'animate-spin' : ''}`} aria-hidden="true" />
            Re-Evaluate Readiness
          </button>
        </div>
      </div>

      <div className="p-6 space-y-6">
        {loadingReadiness && (
          <div role="status" className="py-10 flex items-center justify-center gap-2.5 text-[13px] text-slate-600 dark:text-slate-300">
            <Loader2 className="w-4 h-4 animate-spin text-[#533afd]" aria-hidden="true" /> Checking rooms, faculty load, calendar capacity and conflicts…
          </div>
        )}

        {readinessError && (
          <div role="alert" className="rounded-lg border border-rose-200 dark:border-rose-900/70 bg-rose-50 dark:bg-rose-950/30 px-4 py-3 text-[13px] text-rose-800 dark:text-rose-200">
            {readinessError} Use Re-Evaluate Readiness to retry. Previous results are not treated as current.
          </div>
        )}

        {readiness && !loadingReadiness && (
          <>
            {/* Executive score header */}
            <div className="flex flex-wrap items-center justify-between gap-6 pb-5 border-b border-slate-200/80 dark:border-[#23262d]">
              <div className="flex items-center gap-4">
                <div
                  className="shrink-0"
                  aria-hidden="true"
                  ref={(el) => {
                    if (el) {
                      el.setAttribute('inert', '');
                      el.querySelectorAll('[tabindex]').forEach((n) => n.setAttribute('tabindex', '-1'));
                    }
                  }}
                >
                  <PieChart width={72} height={72} accessibilityLayer={false}>
                    <Pie
                      data={[
                        {
                          name: 'Score',
                          value: Math.max(0, Math.min(100, readiness.readiness_score)),
                          color:
                            readiness.gate_status === 'READY' && readiness.blockers.length === 0
                              ? '#059669'
                              : readiness.gate_status === 'BLOCKED_UNSAT'
                                ? '#e11d48'
                                : '#d97706',
                        },
                        {
                          name: 'Remaining',
                          value: Math.max(0, 100 - Math.min(100, readiness.readiness_score)),
                          color: '#cbd5e1',
                        },
                      ]}
                      dataKey="value"
                      cx={36}
                      cy={36}
                      startAngle={90}
                      endAngle={-270}
                      innerRadius={24}
                      outerRadius={32}
                      stroke="none"
                      isAnimationActive={false}
                    >
                      <Cell
                        fill={
                          readiness.gate_status === 'READY' && readiness.blockers.length === 0
                            ? '#059669'
                            : readiness.gate_status === 'BLOCKED_UNSAT'
                              ? '#e11d48'
                              : '#d97706'
                        }
                      />
                      <Cell fill="rgba(148,163,184,0.28)" />
                    </Pie>
                  </PieChart>
                </div>
                <div className="space-y-1.5 min-w-[180px]">
                  <div className="text-[32px] leading-none font-bold tracking-tight text-slate-900 dark:text-slate-100 tabular-nums">
                    {readiness.readiness_score} / 100
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      data-gate-status={readiness.gate_status}
                      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-semibold whitespace-nowrap ${
                        readiness.gate_status === 'READY' && readiness.blockers.length === 0
                          ? 'bg-emerald-600 text-white'
                          : readiness.gate_status === 'BLOCKED_UNSAT'
                            ? 'bg-rose-600 text-white'
                            : 'bg-amber-700 text-white'
                      }`}
                    >
                      {humanGateLabel(readiness.gate_status)}
                    </span>
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] tabular-nums">
                <div>
                  <span className="font-semibold text-slate-900 dark:text-slate-100">{readiness.counts?.rooms ?? 0}</span>
                  <span className="text-slate-500 dark:text-slate-400 ml-1">rooms</span>
                </div>
                <div>
                  <span className="font-semibold text-slate-900 dark:text-slate-100">{readiness.counts?.faculty ?? 0}</span>
                  <span className="text-slate-500 dark:text-slate-400 ml-1">faculty</span>
                </div>
                <div>
                  <span className="font-semibold text-slate-900 dark:text-slate-100">{readiness.counts?.sections ?? 0}</span>
                  <span className="text-slate-500 dark:text-slate-400 ml-1">sections</span>
                </div>
                <div>
                  <span className="font-semibold text-slate-900 dark:text-slate-100">
                    {readiness.counts?.constraints_enabled ?? constraints.filter((c) => c.is_enabled).length}
                  </span>
                  <span className="text-slate-500 dark:text-slate-400 ml-1">rules enabled</span>
                </div>
              </div>
            </div>

            {/* Balanced checklist rows — eliminates uneven 3+2 card holes */}
            <div className="divide-y divide-slate-200/80 dark:divide-[#23262d] rounded-xl border border-slate-200/80 dark:border-[#23262d] overflow-hidden">
              {readiness.dimensions.map((dim) => {
                const pct = Math.min(100, Math.round((dim.score / Math.max(1, dim.max_score)) * 100));
                const ok = dim.score === dim.max_score;
                return (
                  <div
                    key={dim.key}
                    className="px-4 py-3 grid sm:grid-cols-[minmax(0,1fr)_10rem_minmax(0,1.15fr)] items-center gap-3 bg-white dark:bg-[#0e1014]"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <span
                        className={`w-2 h-2 rounded-full shrink-0 ${
                          ok ? 'bg-emerald-600' : dim.status === 'BLOCKED' ? 'bg-rose-600' : 'bg-amber-500'
                        }`}
                        aria-hidden="true"
                      />
                      <span className="text-[13px] font-medium text-slate-900 dark:text-slate-100 truncate">
                        {dim.label}
                      </span>
                    </div>
                    <div className="flex items-center gap-2.5">
                      <div className="h-1.5 flex-1 rounded-full bg-slate-200/80 dark:bg-[#1f242d] overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-[width] duration-300 motion-reduce:transition-none ${
                            ok ? 'bg-emerald-600' : dim.status === 'BLOCKED' ? 'bg-rose-600' : 'bg-amber-500'
                          }`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                      <span className="w-11 text-right text-xs font-semibold tabular-nums text-slate-800 dark:text-slate-200">
                        {dim.score}/{dim.max_score}
                      </span>
                    </div>
                    <div className="text-xs text-slate-600 dark:text-slate-400 sm:text-right leading-snug">
                      {dim.detail}
                    </div>
                  </div>
                );
              })}
            </div>

            {readiness.aggregate_active_shifts && (readiness.readiness_by_shift || []).length > 0 && (
              <div className="space-y-2" aria-label="Readiness by active-section shift">
                <h3 className="text-xs font-semibold text-slate-700 dark:text-slate-300">Readiness by shift</h3>
                <div className="divide-y divide-slate-200/80 dark:divide-[#23262d] rounded-lg border border-slate-200/80 dark:border-[#23262d] overflow-hidden">
                  {readiness.readiness_by_shift?.map((shift) => (
                    <div key={shift.shift_code} className="px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs bg-slate-50/50 dark:bg-[#121419]">
                      <div className="flex items-center gap-2.5">
                        <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">{shift.shift_code}</span>
                        <span className={shift.gate_status === 'READY' ? 'text-emerald-700 dark:text-emerald-300 font-medium' : 'text-rose-700 dark:text-rose-300 font-medium'}>
                          {humanGateLabel(shift.gate_status)}
                        </span>
                      </div>
                      <span className="text-slate-600 dark:text-slate-400 tabular-nums">
                        {shift.readiness_score}/100 · {shift.usable_weekly_slots} usable slots · {shift.blockers.length} blocker{shift.blockers.length === 1 ? '' : 's'}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Prioritized Blockers */}
            {readiness.blockers.length > 0 && (
              <div className="rounded-xl border border-rose-200 dark:border-rose-900/70 bg-rose-50/60 dark:bg-rose-950/20 overflow-hidden">
                <div className="px-4 py-3 border-b border-rose-200/80 dark:border-rose-900/60 flex items-center gap-2 text-[13px] font-semibold text-rose-900 dark:text-rose-200">
                  <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0" aria-hidden="true" />
                  Must resolve before generating ({readiness.blockers.length})
                </div>
                <ul className="divide-y divide-rose-200/70 dark:divide-rose-900/50">
                  {readiness.blockers.map((blocker, idx) => {
                    const suggestion = inferBlockerTarget(blocker);
                    return (
                      <li
                        key={idx}
                        className="px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-[13px] text-rose-950 dark:text-rose-100"
                      >
                        <span className="flex-1 min-w-0 leading-snug">{blocker}</span>
                        <button
                          type="button"
                          onClick={() => onReviewSetup(suggestion.target)}
                          className="shrink-0 whitespace-nowrap inline-flex items-center gap-1 h-8 px-3 rounded-lg border border-rose-300 dark:border-rose-800 bg-white dark:bg-[#1a0d12] text-xs font-medium text-rose-800 dark:text-rose-200 hover:bg-rose-100/70 dark:hover:bg-rose-950/60 cursor-pointer"
                        >
                          {suggestion.label}
                        </button>
                      </li>
                    );
                  })}
                </ul>
                <div
                  className="px-4 py-2.5 bg-white/60 dark:bg-[#130a0e]/60 border-t border-rose-200/70 dark:border-rose-900/50 flex flex-wrap items-center gap-x-1 gap-y-1 text-xs"
                  aria-label="Review setup"
                  role="group"
                >
                  <span className="text-slate-600 dark:text-slate-400 mr-1.5">Jump to:</span>
                  {(['calendar', 'rooms', 'faculty', 'subjects', 'assignments'] as const).map((section) => (
                    <button
                      key={section}
                      type="button"
                      className="px-2 py-1 rounded text-xs font-medium text-slate-700 dark:text-slate-300 hover:text-[#533afd] dark:hover:text-[#b6adff] hover:underline capitalize cursor-pointer whitespace-nowrap"
                      onClick={() => onReviewSetup(section)}
                    >
                      Review {section}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {readiness.gate_status === 'READY' && readiness.blockers.length === 0 && (
              <div className="rounded-xl border border-emerald-200 dark:border-emerald-900/70 bg-emerald-50/70 dark:bg-emerald-950/25 px-4 py-3.5 flex items-center gap-2.5 text-[13px] text-emerald-900 dark:text-emerald-200">
                <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
                This academic scope passed pre-flight checks. You can now generate a timetable and verify the result.
              </div>
            )}

            {/* Always-visible Advisories & Technical Diagnostics */}
            <div className="space-y-3">
              {(readiness.warnings || []).length > 0 && (
                <div className="rounded-lg border border-amber-200/90 dark:border-amber-800/60 bg-amber-50/50 dark:bg-amber-950/20 px-4 py-3">
                  <h3 className="text-[13px] font-semibold text-amber-900 dark:text-amber-200">
                    Advisories ({readiness.warnings?.length})
                  </h3>
                  <ul className="mt-2 list-disc pl-5 text-xs text-amber-900 dark:text-amber-200 space-y-1">
                    {readiness.warnings?.map((warn, idx) => (
                      <li key={idx}>{warn}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="rounded-lg border border-slate-200/80 dark:border-[#23262d] bg-slate-50/50 dark:bg-[#121419] px-4 py-3 text-xs">
                <h3 className="font-semibold text-slate-800 dark:text-slate-200">
                  Technical diagnostics &amp; data audit ({readiness.gate_status})
                </h3>
                <div className="mt-3 space-y-3 font-mono text-[11px] text-slate-700 dark:text-slate-300">
                  {(readiness.master_data_issues || []).length > 0 && (
                    <div>
                      <div className="font-sans font-semibold mb-1">Master data issues ({readiness.master_data_issues?.length})</div>
                      <ul className="space-y-1">
                        {readiness.master_data_issues?.slice(0, 12).map((issue, idx) => (
                          <li key={idx} className="break-words">[{issue.severity}] {issue.entity} · {issue.code}: {issue.message}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                    <div>
                      <div className="font-sans font-semibold mb-1">Pre-flight summary</div>
                      <pre tabIndex={0} className="max-h-48 overflow-auto whitespace-pre-wrap break-all rounded-md bg-white dark:bg-[#0a0c0f] p-2.5 border border-slate-200 dark:border-[#23262d] focus:outline-none focus:ring-2 focus:ring-[#533afd]/40">
                        {JSON.stringify(readiness.preflight_diagnostics || {}, null, 2)}
                      </pre>
                    </div>
                    <div>
                      <div className="font-sans font-semibold mb-1">Conflict graph audit</div>
                      <pre tabIndex={0} className="max-h-48 overflow-auto whitespace-pre-wrap break-all rounded-md bg-white dark:bg-[#0a0c0f] p-2.5 border border-slate-200 dark:border-[#23262d] focus:outline-none focus:ring-2 focus:ring-[#533afd]/40">
                        {JSON.stringify(readiness.graph_audit || {}, null, 2)}
                      </pre>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </>
        )}
      </div>

      {/* Footer navigation */}
      <div className="px-6 py-4 bg-slate-50/60 dark:bg-[#121419] border-t border-slate-200/80 dark:border-[#23262d] flex flex-wrap items-center justify-between gap-3">
        <button type="button" onClick={onBackStep} className={UI_SECONDARY_BTN}>
          <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
          Back to Academic policies
        </button>
        <div className="flex flex-wrap items-center gap-3">
          <p id="readiness-continue-help" className="text-xs text-slate-500 dark:text-slate-400">
            {!readiness || loadingReadiness
              ? 'Waiting for readiness check…'
              : readiness.gate_status !== 'READY' || readiness.blockers.length > 0
                ? 'Resolve blockers and re-evaluate to unlock generation.'
                : 'Ready to generate and verify.'}
          </p>
          <button
            type="button"
            onClick={onNextStep}
            disabled={!readiness || loadingReadiness || !!readinessError || readiness.gate_status !== 'READY' || readiness.blockers.length > 0}
            aria-describedby="readiness-continue-help"
            className={UI_PRIMARY_BTN}
          >
            Continue to Generate &amp; Verify
            <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>
    </section>
  );
}
