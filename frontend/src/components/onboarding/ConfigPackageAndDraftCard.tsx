'use client';

import React, { useEffect, useRef, useState } from 'react';
import { confirmDiscard, readInstitutionDraft, type InstitutionDraft } from './onboardingDraft';
import { ChevronDown, Download, FileCheck2, Loader2, Package, Save, Upload } from 'lucide-react';
import { institutionsApi } from '@/lib/institutionsApi';
import { formatApiError } from '@/lib/api-errors';
import { UI_GHOST_BTN, UI_INPUT, UI_PRIMARY_BTN, UI_SECONDARY_BTN, UI_SURFACE } from './onboardingPresets';

interface ConfigPackageAndDraftCardProps {
  institutionId: number;
  currentStep: string;
  draft: InstitutionDraft;
  savedAt?: string | null;
  dirty: boolean;
  locked: boolean;
  onSave: (draft: InstitutionDraft, savedAt?: string) => void;
  onResume: (step: string, draft: InstitutionDraft | null, savedAt?: string) => void;
  onPackageChange: (value: string) => void;
  onImported: () => void;
}

export function ConfigPackageAndDraftCard({
  institutionId,
  currentStep,
  draft, savedAt, dirty, locked, onSave, onResume, onPackageChange, onImported,
}: ConfigPackageAndDraftCardProps) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [conflictDetected, setConflictDetected] = useState(false);
  const [rawIncompatibleDraft, setRawIncompatibleDraft] = useState<string | null>(null);
  const { packageJson } = draft;
  const mounted = useRef(false);
  const latest = useRef({ dirty, onResume, locked });
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  useEffect(() => { latest.current = { dirty, onResume, locked }; }, [dirty, onResume, locked]);
  const [dryRunResult, setDryRunResult] = useState<{
    schema_version: string;
    would_create: Record<string, number>;
    would_skip: Record<string, number>;
  } | null>(null);
  const [effectiveSummary, setEffectiveSummary] = useState<{
    ready: boolean;
    missing: string[];
    timezone: string;
    days: string[];
    periods: number;
    draftPresent: boolean;
    activitiesCount: number;
  } | null>(null);

  const runAction = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await fn();
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSaveDraft = () =>
    runAction(async () => {
      setConflictDetected(false);
      setRawIncompatibleDraft(null);
      const savedAtIso = new Date().toISOString();
      const payload: Record<string, unknown> = {
        format: 'institution-v1',
        fields: draft,
        step: currentStep,
        saved_at: savedAtIso,
        ...(savedAt ? { expected_saved_at: savedAt } : {}),
      };
      let saved;
      try {
        saved = await institutionsApi.saveOnboardingDraft(institutionId, payload);
      } catch (err: unknown) {
        const status = (err as { response?: { status?: number } })?.response?.status;
        if (status === 409) {
          setConflictDetected(true);
          throw new Error('Another administrator saved a newer draft. Reload the latest saved draft before saving again.');
        }
        throw err;
      }
      if (saved.data.institution_id !== institutionId || !saved.data.saved) throw new Error('Draft save was not confirmed.');
      const { data } = await institutionsApi.getOnboardingDraft(institutionId);
      if (!mounted.current) return;
      if (data.institution_id !== institutionId || data.draft.format !== payload.format
        || data.draft.saved_at !== payload.saved_at || data.draft.step !== currentStep
        || JSON.stringify(readInstitutionDraft(data.draft.fields)) !== JSON.stringify(readInstitutionDraft(draft))) {
        throw new Error('The saved draft changed during verification. Review before saving again.');
      }
      onSave(draft, savedAtIso);
      setMessage(`Draft verified for step "${currentStep}". Passwords are excluded.`);
    });

  const handleResumeDraft = () =>
    runAction(async () => {
      setConflictDetected(false);
      setRawIncompatibleDraft(null);
      const res = await institutionsApi.getOnboardingDraft(institutionId);
      if (!mounted.current) return;
      if (res.data.institution_id !== institutionId) throw new Error('Draft belongs to another institution.');
      const saved = res.data.draft;
      if (!Object.keys(saved).length) {
        setMessage('No saved onboarding draft found for this institution.');
        return;
      }
      if (typeof saved.step !== 'string' || (saved.format !== undefined && saved.format !== 'institution-v1')) {
        setRawIncompatibleDraft(JSON.stringify(saved, null, 2));
        throw new Error('This draft format cannot be restored automatically. You can download it for recovery below.');
      }
      let fields: InstitutionDraft | null;
      try {
        fields = saved.format === undefined ? null : readInstitutionDraft(saved.fields);
      } catch (err) {
        setRawIncompatibleDraft(JSON.stringify(saved, null, 2));
        throw err;
      }
      if (latest.current.locked) throw new Error('Wait for the current operation to finish before restoring.');
      if (fields && latest.current.dirty && !confirmDiscard()) return;
      const loadedSavedAt = typeof saved.saved_at === 'string' ? saved.saved_at : undefined;
      latest.current.onResume(saved.step, fields, loadedSavedAt);
      setDryRunResult(null);
      setMessage(fields ? 'Draft restored. Review changes before applying them.' : 'Older draft restored the step only.');
    });

  const handleDownloadIncompatibleDraft = () => {
    if (!rawIncompatibleDraft) return;
    const blob = new Blob([rawIncompatibleDraft], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `institution-${institutionId}-incompatible-draft.json`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const handleLoadEffective = () =>
    runAction(async () => {
      const res = await institutionsApi.getEffectiveConfig(institutionId);
      const d = res.data;
      setEffectiveSummary({
        ready: d.onboarding_completeness.ready_for_generation,
        missing: d.onboarding_completeness.missing_mandatory,
        timezone: d.calendar.timezone,
        days: d.calendar.working_days,
        periods: d.calendar.daily_periods,
        draftPresent: Boolean(d.onboarding_completeness.onboarding_draft_present),
        activitiesCount: Array.isArray(d.activity_definitions) ? d.activity_definitions.length : 0,
      });
      setMessage(
        d.onboarding_completeness.ready_for_generation
          ? 'Mandatory configuration is complete. Run pre-flight to check generation readiness.'
          : `Missing mandatory configuration: ${d.onboarding_completeness.missing_mandatory.join(', ')}`,
      );
    });

  const handleExport = () =>
    runAction(async () => {
      const res = await institutionsApi.exportConfigPackage(institutionId);
      if (!mounted.current) return;
      onPackageChange(JSON.stringify(res.data, null, 2));
      setDryRunResult(null);
      setMessage(`Exported portable configuration package (schema ${String(res.data.schema_version || 'unspecified')}).`);
    });

  const parsePackage = (): Record<string, unknown> => {
    const parsed = JSON.parse(packageJson);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new Error('Configuration package must be a JSON object.');
    }
    return parsed as Record<string, unknown>;
  };

  const handleDryRun = () =>
    runAction(async () => {
      const pkg = parsePackage();
      const res = await institutionsApi.dryRunConfigPackage(institutionId, pkg);
      setDryRunResult({
        schema_version: res.data.schema_version,
        would_create: res.data.would_create,
        would_skip: res.data.would_skip,
      });
      setMessage('Dry-run completed with zero database changes.');
    });

  const handleImport = () =>
    runAction(async () => {
      const pkg = parsePackage();
      const res = await institutionsApi.importConfigPackage(institutionId, pkg);
      if (!mounted.current) return;
      setDryRunResult(null);
      setEffectiveSummary(null);
      onImported();
      const totalCreated = Object.values(res.data.created || {}).reduce((a, b) => a + b, 0);
      setMessage(`Imported configuration package (schema ${res.data.schema_version}): ${totalCreated} record(s) created; quotas ignored for security.`);
    });

  return (
    <section
      className="border-t border-slate-200/80 dark:border-[#23262d] pt-4 mt-2 space-y-3"
      aria-labelledby="config-pkg-heading"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[13px]">
          <h2 id="config-pkg-heading" className="font-medium text-slate-700 dark:text-slate-200">
            Institution draft
          </h2>
          <span className="text-slate-300 dark:text-slate-700" aria-hidden="true">·</span>
          <span className={`text-xs ${dirty ? 'text-amber-700 dark:text-amber-300 font-medium' : 'text-slate-500 dark:text-slate-400'}`}>
            {dirty ? 'Unsaved changes' : 'One shared draft per institution · passwords excluded'}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button type="button" onClick={() => void handleSaveDraft()} disabled={busy || locked} className={UI_SECONDARY_BTN}>
            <Save className="w-3.5 h-3.5" aria-hidden="true" />
            Save Draft
          </button>
          <button type="button" onClick={() => void handleResumeDraft()} disabled={busy || locked} className={UI_GHOST_BTN}>
            Resume Draft
          </button>
          <button type="button" onClick={() => void handleLoadEffective()} disabled={busy} className={UI_GHOST_BTN}>
            <FileCheck2 className="w-3.5 h-3.5" aria-hidden="true" />
            Effective Config
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-rose-200 dark:border-rose-900/70 bg-rose-50 dark:bg-rose-950/30 px-3.5 py-2.5 text-[13px] text-rose-800 dark:text-rose-200 space-y-2">
          <p>{error}</p>
          {(conflictDetected || rawIncompatibleDraft) && (
            <div className="flex flex-wrap gap-2">
              {conflictDetected && (
                <button type="button" onClick={() => void handleResumeDraft()} className={UI_SECONDARY_BTN}>
                  Reload latest draft
                </button>
              )}
              {rawIncompatibleDraft && (
                <button type="button" onClick={handleDownloadIncompatibleDraft} className={UI_SECONDARY_BTN}>
                  Download raw draft for recovery
                </button>
              )}
            </div>
          )}
        </div>
      )}
      {message && (
        <div role="status" aria-live="polite" className="rounded-lg border border-emerald-200 dark:border-emerald-900/60 bg-emerald-50 dark:bg-emerald-950/30 px-3.5 py-2 text-[13px] text-emerald-800 dark:text-emerald-200">
          {message}
        </div>
      )}

      {effectiveSummary && (
        <div className={`${UI_SURFACE} px-4 py-3 text-xs grid sm:grid-cols-3 gap-4`}>
          <div>
            <div className="text-slate-500 dark:text-slate-400">Mandatory configuration</div>
            <div className={`font-semibold mt-0.5 ${effectiveSummary.ready ? 'text-emerald-700 dark:text-emerald-300' : 'text-amber-700 dark:text-amber-300'}`}>
              {effectiveSummary.ready ? 'Complete' : `Incomplete (${effectiveSummary.missing.length} missing)`}
            </div>
          </div>
          <div>
            <div className="text-slate-500 dark:text-slate-400">Calendar &amp; Timezone</div>
            <div className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5 tabular-nums">
              {effectiveSummary.days.join(', ') || 'Unconfigured'} · {effectiveSummary.periods}p · {effectiveSummary.timezone}
            </div>
          </div>
          <div>
            <div className="text-slate-500 dark:text-slate-400">Custom Activities / Draft</div>
            <div className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5 tabular-nums">
              {effectiveSummary.activitiesCount} custom · draft {effectiveSummary.draftPresent ? 'saved' : 'none'}
            </div>
          </div>
        </div>
      )}

      <div className="rounded-xl border border-slate-200/80 dark:border-[#24272e] bg-slate-50/50 dark:bg-[#121419] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex items-center gap-2 text-[13px] font-semibold text-slate-900 dark:text-slate-100">
            <Package className="w-4 h-4 text-[#533afd]" aria-hidden="true" />
            <span>Import or export a configuration package</span>
          </div>
          <span className="text-[11px] font-medium text-slate-600 dark:text-slate-400">
            v1.0.0–v2.2.0 JSON · no personal data or secrets
          </span>
        </div>
        <div className="space-y-3">
          <div className="space-y-1.5">
            <label htmlFor="config-package-json" className="block text-xs text-slate-600 dark:text-slate-400">
              Paste configuration JSON without personal data or secrets. Preview changes before importing. Quotas are ignored.
            </label>
            <textarea
              id="config-package-json"
              rows={4}
              value={packageJson}
              disabled={busy}
              onChange={(e) => { onPackageChange(e.target.value); setDryRunResult(null); }}
              placeholder='Click "Export Package" or paste a v1.0.0–v2.2.0 configuration package JSON…'
              className={`${UI_INPUT} h-auto font-mono text-xs`}
            />
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={() => { if (!packageJson || confirmDiscard()) void handleExport(); }} disabled={busy} className={UI_SECONDARY_BTN}>
              <Download className="w-3.5 h-3.5" aria-hidden="true" />
              Export Package
            </button>
            <button type="button" onClick={() => void handleDryRun()} disabled={busy || !packageJson.trim()} className={UI_SECONDARY_BTN}>
              {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" /> : <FileCheck2 className="w-3.5 h-3.5" aria-hidden="true" />}
              Dry-Run Preview
            </button>
            <button type="button" onClick={() => void handleImport()} disabled={busy || locked || !dryRunResult || !packageJson.trim()} className={UI_PRIMARY_BTN}>
              <Upload className="w-3.5 h-3.5" aria-hidden="true" />
              Import Package
            </button>
          </div>

          {dryRunResult && (
            <div className={`${UI_SURFACE} p-3.5 text-xs space-y-1`}>
              <div className="font-semibold text-slate-900 dark:text-slate-100">
                Dry-Run Preview (schema {dryRunResult.schema_version})
              </div>
              <div className="text-slate-700 dark:text-slate-300 font-mono break-all">
                would_create: {JSON.stringify(dryRunResult.would_create)}
              </div>
              <div className="text-slate-600 dark:text-slate-400 font-mono break-all">
                would_skip: {JSON.stringify(dryRunResult.would_skip)}
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
