import { useEffect } from 'react';
import type { BreakWindowPayload, TimeGridPresetKey } from '@/lib/institutionsApi';

export const setupSections = ['org', 'rooms', 'faculty', 'subjects', 'assignments', 'json'] as const;
export type SetupSection = typeof setupSections[number];

export interface InstitutionDraft {
  section?: SetupSection;
  bootstrapJson: string;
  packageJson: string;
  metadata: { country: string; timezone: string; month: number } | null;
  adminEmail: string;
  year: number | null | 'current';
  shift: string;
}

export interface CreationDraft {
  nameInput: string;
  shortInput: string;
  domainInput: string;
  countryInput: string;
  timezoneInput: string;
  ayStartMonth: number;
  presetKey: TimeGridPresetKey;
  deferTimeGrid: boolean;
  workingDays: string[];
  dailyPeriods: number;
  periodDuration: number;
  morningStart: string;
  breaks: BreakWindowPayload[];
  perDayCaps: Record<string, number>;
  showAdminAccountFields: boolean;
  adminEmailInput: string;
}

function record(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

function strings(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === 'string');
}

export function readCreationDraft(value: unknown): CreationDraft {
  if (!record(value) || value.format !== 'college-creation-v1'
    || !strings([value.nameInput, value.shortInput, value.domainInput, value.countryInput,
      value.timezoneInput, value.presetKey, value.morningStart, value.adminEmailInput])
    || ![value.ayStartMonth, value.dailyPeriods, value.periodDuration].every(Number.isInteger)
    || typeof value.deferTimeGrid !== 'boolean' || typeof value.showAdminAccountFields !== 'boolean'
    || !strings(value.workingDays) || !record(value.perDayCaps)
    || !Object.values(value.perDayCaps).every(Number.isInteger)
    || !Array.isArray(value.breaks) || !value.breaks.every((item: unknown) =>
      record(item) && strings([item.label, item.interval_type]) && Number.isInteger(item.after_period)
      && Number.isInteger(item.duration_minutes) && (item.days === undefined || strings(item.days)))) {
    throw new Error('Choose a valid college creation draft. No form values were changed.');
  }
  return value as unknown as CreationDraft;
}

export function downloadCreationDraft(fields: CreationDraft) {
  const file = new Blob([JSON.stringify({ format: 'college-creation-v1', ...fields })], { type: 'application/json' });
  const url = URL.createObjectURL(file);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'college-creation-draft.json';
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function readInstitutionDraft(value: unknown): InstitutionDraft {
  if (!record(value) || !strings([value.bootstrapJson, value.packageJson, value.adminEmail, value.shift])
    || (value.section !== undefined && !setupSections.some(key => key === value.section))
    || !String(value.shift).trim()
    || (value.year !== null && value.year !== 'current' && (!Number.isSafeInteger(value.year) || Number(value.year) <= 0))
    || (value.metadata !== null && (!record(value.metadata)
      || !strings([value.metadata.country, value.metadata.timezone]) || !Number.isInteger(value.metadata.month)))) {
    throw new Error('The saved form is incompatible. No values were changed.');
  }
  const { bootstrapJson, packageJson, adminEmail, shift, year, metadata } = value;
  return { bootstrapJson, packageJson, adminEmail, shift, year, section: value.section,
    metadata: metadata && { country: metadata.country, timezone: metadata.timezone, month: metadata.month },
  } as InstitutionDraft;
}

export function confirmDiscard() {
  return window.confirm('Discard unsaved onboarding changes? Save a draft first to keep them.');
}

export function useUnsavedChanges(dirty: boolean) {
  useEffect(() => {
    if (!dirty) return;
    const unload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    const navigate = (event: MouseEvent) => {
      const link = event.target instanceof Element ? event.target.closest('a') : null;
      if (!link || link.target === '_blank' || link.hasAttribute('download') || event.defaultPrevented
        || event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0
        || link.origin !== location.origin || link.pathname === location.pathname && link.search === location.search) return;
      if (!confirmDiscard()) {
        event.preventDefault();
        event.stopPropagation();
      }
    };
    window.addEventListener('beforeunload', unload);
    document.addEventListener('click', navigate, true);
    return () => {
      window.removeEventListener('beforeunload', unload);
      document.removeEventListener('click', navigate, true);
    };
  }, [dirty]);
}
