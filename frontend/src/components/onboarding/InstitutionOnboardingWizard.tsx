'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { motion } from 'motion/react';
import { useOnboardingUiStore } from '@/lib/onboardingUiStore';
import {
  LockKeyhole,
  ArrowLeft,
  ArrowRight,
  Building2,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  Download,
  FileSpreadsheet,
  KeyRound,
  Loader2,
  MoreHorizontal,
  Package,
  Plus,
  PlusCircle,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react';
import {
  type AcademicRegulationItem,
  type AcademicRegulationPayload,
  type BreakWindowIntervalType,
  type BreakWindowPayload,
  type BootstrapApplyResponse,
  type BootstrapPreviewResponse,
  institutionsApi,
  type InstitutionConstraintItem,
  type InstitutionAcademicPeriod,
  type InstitutionPeriodConfigSlot,
  type InstitutionReadinessReport,
  type InstitutionSummary,
  type InstitutionVersionItem,
  type ScheduleCertificateResponse,
  type TimeGridPresetKey,
} from '@/lib/institutionsApi';
import { formatApiError } from '@/lib/api-errors';
import { getActiveVersion } from '@/lib/persistence';
import {
  ACADEMIC_MONTHS,
  ALL_WEEKDAYS,
  COUNTRY_PRESETS,
  type PresetOptionSpec,
  UI_CARD,
  UI_GHOST_BTN,
  UI_INPUT,
  UI_PRIMARY_BTN,
  UI_SECONDARY_BTN,
  UI_SURFACE,
  UI_TAB_BAR,
} from './onboardingPresets';

import { AUTH_STATE_EVENT, getAuthToken } from '@/lib/auth';
import { TimeGridPreviewPanel } from './TimeGridPreviewPanel';
import { BootstrapStructuredEditor } from './BootstrapStructuredEditor';
import { ReadinessAndPolicyPanel } from './ReadinessAndPolicyPanel';
import { ConfigPackageAndDraftCard } from './ConfigPackageAndDraftCard';
import {
  confirmDiscard, downloadCreationDraft, readCreationDraft, useUnsavedChanges, type InstitutionDraft, type SetupSection,
} from './onboardingDraft';

const STEPS = [
  { id: 'college', title: '1. Select or Create College' },
  { id: 'bootstrap', title: '2. Academic structure' },
  { id: 'calendar', title: '3. Calendar and shifts' },
  { id: 'resources', title: '4. Rooms and faculty' },
  { id: 'curriculum', title: '5. Curriculum' },
  { id: 'policies', title: '6. Academic policies' },
  { id: 'readiness', title: '7. Readiness review' },
  { id: 'verify', title: '8. Generate and verify' },
] as const;

const STEP_GUIDANCE = {
  college: 'Choose a workspace',
  calendar: 'Periods and shifts',
  bootstrap: 'Campus and programs',
  resources: 'Teaching resources',
  curriculum: 'Courses and assignments',
  policies: 'Rules and limits',
  readiness: 'Policies and blockers',
  verify: 'Generate and verify',
};

type StepId = (typeof STEPS)[number]['id'];
type SetupReport = Awaited<ReturnType<typeof institutionsApi.getEffectiveConfig>>['data'];
const stageChecks: Partial<Record<StepId, string[]>> = {
  bootstrap: ['academic_hierarchy'], calendar: ['institution_calendar', 'time_slots'],
  resources: ['resources_and_faculty'], curriculum: ['curriculum_and_demand'],
  policies: ['practical_policy_regulation'],
};
function editorStep(section: SetupSection): StepId {
  if (section === 'rooms' || section === 'faculty') return 'resources';
  if (section === 'subjects' || section === 'assignments') return 'curriculum';
  return 'bootstrap';
}

export function InstitutionOnboardingWizard() {
  const [step, setStep] = useState<StepId>('college');
  const [institutions, setInstitutions] = useState<InstitutionSummary[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [presetCatalog, setPresetCatalog] = useState<PresetOptionSpec[]>([]);
  const [presetCatalogLoading, setPresetCatalogLoading] = useState(true);
  const [presetCatalogError, setPresetCatalogError] = useState<string | null>(null);

  // Create form state & separated Stage 1 entry journey
  const [entryJourney, setEntryJourney] = useState<'continue' | 'create' | 'import'>('continue');
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [creating, setCreating] = useState(false);
  const [nameInput, setNameInput] = useState('');
  const [shortInput, setShortInput] = useState('');
  const [domainInput, setDomainInput] = useState('');
  const [countryInput, setCountryInput] = useState('');
  const [timezoneInput, setTimezoneInput] = useState('');
  const [ayStartMonth, setAyStartMonth] = useState<number>(0);
  const [presetKey, setPresetKey] = useState<TimeGridPresetKey>('CUSTOM');
  const [deferTimeGrid, setDeferTimeGrid] = useState(false);
  const [workingDays, setWorkingDays] = useState<string[]>([]);
  const [dailyPeriods, setDailyPeriods] = useState<number>(0);
  const [periodDuration, setPeriodDuration] = useState<number>(0);
  const [morningStart, setMorningStart] = useState<string>('');
  const [eveningStart, setEveningStart] = useState<string>('');
  const [breaks, setBreaks] = useState<BreakWindowPayload[]>([]);
  const [perDayCaps, setPerDayCaps] = useState<Record<string, number>>({});
  const [showAdminAccountFields, setShowAdminAccountFields] = useState(false);
  const [adminEmailInput, setAdminEmailInput] = useState('');
  const [adminPasswordInput, setAdminPasswordInput] = useState('');
  const [adminRoleInput] = useState('ADMIN');

  // Inline tenant metadata editor & admin provisioning for existing institutions
  const [editingMetadata, setEditingMetadata] = useState(false);
  const [metaCountry, setMetaCountry] = useState('');
  const [metaTimezone, setMetaTimezone] = useState('');
  const [metaMonth, setMetaMonth] = useState<number>(0);
  const [metaLogoUrl, setMetaLogoUrl] = useState('');
  const [savingMeta, setSavingMeta] = useState(false);
  const [regulations, setRegulations] = useState<AcademicRegulationItem[]>([]);
  const [loadingRegulations, setLoadingRegulations] = useState(false);
  const [regulationsError, setRegulationsError] = useState<string | null>(null);
  const [ruleCatalog, setRuleCatalog] = useState<Array<{ code: string; level: string; can_disable: boolean; meaning: string; historical_alias_note?: string | null }>>([]);

  const [showExistingAdminModal, setShowExistingAdminModal] = useState(false);
  const [existingAdminEmail, setExistingAdminEmail] = useState('');
  const [existingAdminPassword, setExistingAdminPassword] = useState('');
  const [savingAdminUser, setSavingAdminUser] = useState(false);

  // Step 2 TimeGrid preview
  const [timeGridSlots, setTimeGridSlots] = useState<InstitutionPeriodConfigSlot[]>([]);
  const [loadingTimeGrid, setLoadingTimeGrid] = useState(false);
  const [timeGridError, setTimeGridError] = useState<string | null>(null);
  const [academicPeriods, setAcademicPeriods] = useState<InstitutionAcademicPeriod[]>([]);
  const [selectedCalendarYearId, setSelectedCalendarYearId] = useState<number | null>(null);
  const [selectedShiftCode, setSelectedShiftCode] = useState('ALL');
  const [loadingAcademicPeriods, setLoadingAcademicPeriods] = useState(false);
  const [academicPeriodsError, setAcademicPeriodsError] = useState<string | null>(null);
  const timeGridRequest = useRef(0);
  // Undefined lets the service resolve the current period. Null explicitly requests the institution-wide grid.
  const requestedYear = useRef<number | null | undefined>(undefined);
  const institutionListRequest = useRef(0);
  const periodsRequest = useRef(0);
  const readinessRequest = useRef(0);
  const constraintsRequest = useRef(0);
  const versionsRequest = useRef(0);
  const certificateRequest = useRef(0);
  const institutionSelectionRequest = useRef(0);

  // Step 3 Bootstrap
  const [bootstrapping, setBootstrapping] = useState(false);
  const [bootstrapAction, setBootstrapAction] = useState<'preview' | 'confirm' | null>(null);
  const [bootstrapPreview, setBootstrapPreview] = useState<BootstrapPreviewResponse | null>(null);
  const [bootstrapReadbackWarning, setBootstrapReadbackWarning] = useState<string | null>(null);
  const [bootstrapJson, setBootstrapJson] = useState<string>('{}');
  const [bootstrapResult, setBootstrapResult] = useState<BootstrapApplyResponse | null>(null);
  const bootstrapRequest = useRef(0);

  // Step 4 Readiness & Constraints
  const [readiness, setReadiness] = useState<InstitutionReadinessReport | null>(null);
  const [loadingReadiness, setLoadingReadiness] = useState(false);
  const [readinessError, setReadinessError] = useState<string | null>(null);
  const [constraints, setConstraints] = useState<InstitutionConstraintItem[]>([]);
  const [loadingConstraints, setLoadingConstraints] = useState(false);
  const [constraintsError, setConstraintsError] = useState<string | null>(null);
  const [versionsError, setVersionsError] = useState<string | null>(null);
  const [savingConstraintCode, setSavingConstraintCode] = useState<string | null>(null);

  // Step 5 Versions & Certificate
  const [versions, setVersions] = useState<InstitutionVersionItem[]>([]);
  const [loadingVersions, setLoadingVersions] = useState(false);
  const [versionsLoaded, setVersionsLoaded] = useState(false);
  const [certVersionId, setCertVersionId] = useState<string>('1');
  const [certificate, setCertificate] = useState<ScheduleCertificateResponse | null>(null);
  const [loadingCert, setLoadingCert] = useState(false);
  const [copiedSha, setCopiedSha] = useState(false);
  const [switchingSession, setSwitchingSession] = useState(false);
  const [creationDirty, setCreationDirty] = useState(false);
  const [metadataEdited, setMetadataEdited] = useState(false);
  const [packageJson, setPackageJson] = useState('');
  const [savedDraft, setSavedDraft] = useState<InstitutionDraft | null>(null);
  const [savedDraftAt, setSavedDraftAt] = useState<string | null>(null);
  const [section, setSection] = useState<SetupSection>('org');
  const [progress, setProgress] = useState<SetupReport | null>(null);
  const [progressError, setProgressError] = useState(false);
  const [progressRevision, setProgressRevision] = useState(0);
  const refreshProgress = () => setProgressRevision(previous => previous + 1);
  const checks = progress?.institution_id === selectedId ? progress.onboarding_completeness.checks : undefined;
  useEffect(() => {
    let stale = false;
    setProgress(null);
    setProgressError(false);
    if (!selectedId || !institutionsApi.getEffectiveConfig) return;
    void institutionsApi.getEffectiveConfig(selectedId).then(({ data }) => {
      if (stale) return;
      if (data.institution_id !== selectedId || !data.onboarding_completeness?.checks ||
        Object.values(stageChecks).flat().some(key => typeof data.onboarding_completeness.checks[key]?.ok !== 'boolean')) {
        throw new Error('Incomplete progress response');
      }
      setProgress(data);
    }).catch(() => { if (!stale) setProgressError(true); });
    return () => { stale = true; };
  }, [selectedId, progressRevision]);
  const [directoryQuery, setDirectoryQuery] = useState('');
  const [directoryLoaded, setDirectoryLoaded] = useState(false);
  const [savedStep, setSavedStep] = useState<string | null>(null);
  const [draftLookup, setDraftLookup] = useState<'loading' | 'empty' | 'failed' | 'found'>('loading');
  const draftLookupId = useRef(0);
  const [explicitScope, setExplicitScope] = useState(false);
  const draft: InstitutionDraft = {
    section,
    bootstrapJson, packageJson, adminEmail: existingAdminEmail,
    metadata: metadataEdited ? { country: metaCountry, timezone: metaTimezone, month: metaMonth } : null,
    year: explicitScope ? selectedCalendarYearId : 'current',
    shift: selectedShiftCode,
  };
  const draftDirty = Boolean(existingAdminPassword)
    || draft.year !== (savedDraft ? savedDraft.year : 'current')
    || draft.shift !== (savedDraft?.shift ?? 'ALL')
    || bootstrapJson !== (savedDraft?.bootstrapJson ?? '{}')
    || packageJson !== (savedDraft?.packageJson ?? '')
    || existingAdminEmail !== (savedDraft?.adminEmail ?? '')
    || JSON.stringify(draft.metadata) !== JSON.stringify(savedDraft?.metadata ?? null);
  useUnsavedChanges(draftDirty || creationDirty || Boolean(adminPasswordInput));
  const [workspaceId, setWorkspaceId] = useState<number | null>(null);
  const initialWorkspace = useRef<Promise<number | undefined> | null>(null);
  const [workspaceError, setWorkspaceError] = useState(false);
  const workspaceActive = !!selectedId && selectedId === workspaceId && !switchingSession;

  useEffect(() => {
    let revision = 0;
    function verifySession() {
      const current = ++revision;
      setWorkspaceId(null);
      setWorkspaceError(false);
      if (!getAuthToken()) return;
      const verification = institutionsApi.currentSession().then(({ data }) => {
        if (current === revision) setWorkspaceId(data.institution_id);
        return data.institution_id;
      }).catch(() => {
        if (current === revision) setWorkspaceError(true);
        return undefined;
      });
      initialWorkspace.current = verification;
    }
    verifySession();
    window.addEventListener(AUTH_STATE_EVENT, verifySession);
    return () => {
      revision++;
      window.removeEventListener(AUTH_STATE_EVENT, verifySession);
    };
  }, []);

  const selectedInstitution = useMemo(
    () => institutions.find((item) => item.id === selectedId) ?? null,
    [institutions, selectedId],
  );
  const visibleInstitutions = institutions.filter(item =>
    [item.name, item.short_name, item.domain].some(value => value?.toLowerCase().includes(directoryQuery.trim().toLowerCase())));
  useEffect(() => {
    const request = ++draftLookupId.current;
    setSavedStep(null);
    if (!selectedId || !institutionsApi.getOnboardingDraft) {
      setDraftLookup('empty');
      return;
    }
    setDraftLookup('loading');
    void institutionsApi.getOnboardingDraft(selectedId).then(({ data }) => {
      if (request !== draftLookupId.current) return;
      if (data.institution_id !== selectedId) throw new Error('Draft scope mismatch');
      if (!Object.keys(data.draft).length) {
        setDraftLookup('empty');
        setSavedDraftAt(null);
        return;
      }
      const match = STEPS.find(item => item.id === data.draft.step);
      if (!match) throw new Error('Unknown saved step');
      setSavedStep(match.title);
      setSavedDraftAt(typeof data.draft.saved_at === 'string' ? data.draft.saved_at : null);
      setDraftLookup('found');
    }).catch(() => { if (request === draftLookupId.current) setDraftLookup('failed'); });
    return () => { draftLookupId.current++; };
  }, [selectedId]);
  const availableShiftCodes = useMemo(
    () => Array.from(new Set(timeGridSlots.map((slot) => slot.shift_id.trim().toUpperCase()))),
    [timeGridSlots],
  );
  const effectiveShiftCode = selectedShiftCode === 'ALL' || !availableShiftCodes.includes(selectedShiftCode)
    ? 'ALL'
    : selectedShiftCode;
  const readinessShiftCode = selectedShiftCode === 'ALL' ? null : selectedShiftCode;
  const missingShift = !!readinessShiftCode && !availableShiftCodes.includes(readinessShiftCode);
  const calendarPending = loadingAcademicPeriods || loadingTimeGrid;
  const scopeError = academicPeriodsError || timeGridError ||
    (missingShift ? 'The selected shift is unavailable for this academic period.' : null);

  const loadInstitutions = useCallback(async (preferredId?: number) => {
    const requestId = ++institutionListRequest.current;
    setLoadingList(true);
    setErrorMsg(null);
    try {
      const [res, activeId] = await Promise.all([institutionsApi.list(), initialWorkspace.current]);
      if (requestId !== institutionListRequest.current) return;
      if (!Array.isArray(res.data)) throw new Error('Invalid institution directory response.');
      const rows = res.data;
      setDirectoryLoaded(true);
      setInstitutions(rows);
      if (rows.length > 0) {
        const nextId = rows.find(r => r.id === preferredId)?.id ?? rows.find(r => r.id === activeId)?.id ?? rows[0].id;
        setSelectedId((prev) => (prev && rows.some((r) => r.id === prev) && !preferredId ? prev : nextId));
      } else {
        setSelectedId(null);
        setStep('college');
        setShowCreateForm(true);
        setEntryJourney('create');
      }
    } catch (err) {
      if (requestId !== institutionListRequest.current) return;
      setErrorMsg(formatApiError(err, 'Failed to load institutions. Sign in first or verify backend availability.'));
    } finally {
      if (requestId === institutionListRequest.current) setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    void loadInstitutions();
  }, [loadInstitutions]);

  useEffect(() => {
    if (selectedInstitution && !metadataEdited) {
      setMetaCountry(selectedInstitution.country || '');
      setMetaTimezone(selectedInstitution.timezone ?? '');
      setMetaMonth(selectedInstitution.academic_year_start_month ?? 0);
      setMetaLogoUrl(selectedInstitution.logo_url ?? '');
    }
  }, [selectedInstitution, metadataEdited]);

  useEffect(() => {
    // Invalidate outstanding requests and tenant-specific results whenever the
    // institution changes so old responses and drafts cannot cross tenants.
    useOnboardingUiStore.getState().resetViewFilters();
    institutionSelectionRequest.current += 1;
    setSavedDraft(null);
    setSavedDraftAt(null);
    setSection('org');
    setPackageJson('');
    setMetadataEdited(false);
    setExplicitScope(false);
    setEditingMetadata(false);
    setShowExistingAdminModal(false);
    setExistingAdminEmail('');
    setExistingAdminPassword('');
    setLoadingTimeGrid(false);
    setLoadingAcademicPeriods(false);
    setLoadingConstraints(false);
    timeGridRequest.current += 1;
    periodsRequest.current += 1;
    readinessRequest.current += 1;
    constraintsRequest.current += 1;
    versionsRequest.current += 1;
    certificateRequest.current += 1;
    setTimeGridSlots([]);
    setAcademicPeriods([]);
    requestedYear.current = undefined;
    setSelectedCalendarYearId(null);
    setSelectedShiftCode('ALL');
    setTimeGridError(null);
    setAcademicPeriodsError(null);
    setReadiness(null);
    setLoadingReadiness(false);
    setReadinessError(null);
    setConstraints([]);
    setConstraintsError(null);
    setSavingConstraintCode(null);
    setRegulations([]);
    setLoadingRegulations(false);
    setRegulationsError(null);
    setVersions([]);
    setLoadingVersions(false);
    setVersionsLoaded(false);
    setVersionsError(null);
    setCertVersionId('');
    setCertificate(null);
    setLoadingCert(false);
    setCopiedSha(false);
    bootstrapRequest.current += 1;
    setBootstrapping(false);
    setBootstrapAction(null);
    setBootstrapPreview(null);
    setBootstrapReadbackWarning(null);
    setBootstrapJson('{}');
    setBootstrapResult(null);
  }, [selectedId]);

  const loadTimeGrid = useCallback(async (instId: number, academicYearId: number | null) => {
    if (!institutionsApi.listTimeGrid) return;
    const requestId = ++timeGridRequest.current;
    setTimeGridSlots([]);
    setLoadingTimeGrid(true);
    setTimeGridError(null);
    try {
      const res = await institutionsApi.listTimeGrid(instId, undefined, academicYearId ?? undefined);
      if (requestId !== timeGridRequest.current) return;
      if (!Array.isArray(res.data) || res.data.some(slot => !slot.shift_id?.trim())) {
        throw new Error('Calendar response contains invalid or missing shifts.');
      }
      setTimeGridSlots(res.data);
    } catch (err) {
      if (requestId !== timeGridRequest.current) return;
      setTimeGridError(formatApiError(err, 'Failed to load the selected calendar.'));
    } finally {
      if (requestId === timeGridRequest.current) setLoadingTimeGrid(false);
    }
  }, []);

  const loadAcademicPeriodsAndGrid = useCallback(async (instId: number) => {
    const requestId = ++periodsRequest.current;
    setLoadingAcademicPeriods(true);
    setAcademicPeriodsError(null);
    try {
      const response = await institutionsApi.listAcademicYears(instId);
      if (requestId !== periodsRequest.current) return;
      if (!Array.isArray(response.data)) throw new Error('Invalid academic period response.');
      const periods = response.data;
      setAcademicPeriods(periods);
      const requested = requestedYear.current;
      const current = periods.filter(period => period.is_current);
      const preferred = requested === undefined
        ? (current.length === 1 ? current[0] : periods.length === 1 ? periods[0] : null)
        : periods.find(period => period.id === requested);
      if (requested !== null && !preferred && (periods.length || requested !== undefined)) {
        setTimeGridSlots([]);
        setAcademicPeriodsError('Choose an available academic period. The saved or current period could not be identified.');
        return undefined;
      }
      // Pin the resolved scope for readiness without treating initial loading as an edit.
      requestedYear.current = preferred?.id ?? null;
      setSelectedCalendarYearId(preferred?.id ?? null);
      await loadTimeGrid(instId, preferred?.id ?? null);
      return preferred?.id ?? null;
    } catch (err) {
      if (requestId !== periodsRequest.current) return;
      setAcademicPeriodsError(formatApiError(err, 'Failed to load academic periods for this institution.'));
      return undefined;
    } finally {
      if (requestId === periodsRequest.current) setLoadingAcademicPeriods(false);
    }
  }, [loadTimeGrid]);

  const loadReadiness = useCallback(async (
    instId: number,
    academicYearId: number | null,
    shiftCode: string | null,
  ) => {
    const requestId = ++readinessRequest.current;
    setLoadingReadiness(true);
    setReadiness(null);
    setReadinessError(null);
    try {
      const aggregateActiveShifts = shiftCode === null;
      const res = await institutionsApi.getReadiness(
        instId,
        academicYearId ?? undefined,
        shiftCode ?? undefined,
        aggregateActiveShifts,
        academicYearId === null && requestedYear.current === null,
      );
      if (requestId !== readinessRequest.current) return;
      if (res.data.institution_id !== instId ||
          (requestedYear.current !== undefined && (res.data.academic_year_id ?? null) !== academicYearId) ||
          (shiftCode && res.data.shift_code !== shiftCode)) {
        throw new Error('Readiness does not match the selected institution, academic period or shift.');
      }
      setReadiness(res.data);
    } catch (err) {
      if (requestId !== readinessRequest.current) return;
      setReadinessError(formatApiError(err, 'Failed to evaluate institution readiness.'));
    } finally {
      if (requestId === readinessRequest.current) setLoadingReadiness(false);
    }
  }, []);

  const loadConstraints = useCallback(async (instId: number) => {
    if (!institutionsApi.listConstraints) return;
    const requestId = ++constraintsRequest.current;
    setLoadingConstraints(true);
    setConstraintsError(null);
    try {
      const res = await institutionsApi.listConstraints(instId);
      if (requestId !== constraintsRequest.current) return;
      setConstraints(Array.isArray(res.data) ? res.data : []);
    } catch (err) {
      if (requestId !== constraintsRequest.current) return;
      setConstraintsError(formatApiError(err, 'Failed to load constraint policies.'));
    } finally {
      if (requestId === constraintsRequest.current) setLoadingConstraints(false);
    }
  }, []);

  const loadVersions = useCallback(async (instId: number) => {
    if (!institutionsApi.listVersions) return;
    const requestId = ++versionsRequest.current;
    setLoadingVersions(true);
    setVersionsLoaded(false);
    setVersionsError(null);
    try {
      const res = await institutionsApi.listVersions(instId);
      if (requestId !== versionsRequest.current) return;
      const list = Array.isArray(res.data) ? res.data : [];
      setVersions(list);
      setVersionsLoaded(true);
      if (list.length > 0) {
        const saved = getActiveVersion('');
        const matched = saved ? list.find((v) => String(v.id) === String(saved)) : undefined;
        const current = matched || list.find((v) => v.is_current) || list[0];
        setCertVersionId(String(current.id));
      }
    } catch (err) {
      if (requestId !== versionsRequest.current) return;
      setVersionsError(formatApiError(err, 'Failed to load schedule versions.'));
    } finally {
      if (requestId === versionsRequest.current) setLoadingVersions(false);
    }
  }, []);

  const requestStep = (target: StepId) => {
    if (target === 'bootstrap' && editorStep(section) !== target) setSection('org');
    if (target === 'resources' && editorStep(section) !== target) setSection('rooms');
    if (target === 'curriculum' && editorStep(section) !== target) setSection('subjects');
    const currentIndex = STEPS.findIndex((item) => item.id === step);
    const targetIndex = STEPS.findIndex((item) => item.id === target);
    if (targetIndex <= currentIndex) {
      setStep(target);
      return;
    }
    if (!selectedId) {
      setErrorMsg('Select or create an institution before continuing.');
      return;
    }
    if (target === 'verify' && (!readiness || readiness.gate_status !== 'READY' || readiness.blockers.length > 0)) {
      setErrorMsg('Complete a current READY pre-flight check before opening verification.');
      return;
    }
    if (target === 'readiness' && !bootstrapResult && !readiness) {
      // Existing institutions may skip bootstrap, but must first load readiness
      // from the effect below; empty client state is not proof of persisted setup.
      setStep('readiness');
      return;
    }
    setStep(target);
  };

  const loadRegulations = useCallback(async () => {
    if (!workspaceActive || typeof institutionsApi.listRegulations !== 'function') return;
    setLoadingRegulations(true);
    setRegulationsError(null);
    try {
      const res = await institutionsApi.listRegulations();
      setRegulations(Array.isArray(res.data) ? res.data : []);
    } catch (err) {
      setRegulationsError(formatApiError(err, 'Failed to load academic regulations.'));
    } finally {
      setLoadingRegulations(false);
    }
  }, [workspaceActive]);

  const handleCreateRegulation = async (payload: AcademicRegulationPayload) => {
    if (!institutionsApi.createRegulation) return;
    setRegulationsError(null);
    try {
      await institutionsApi.createRegulation(payload);
      await loadRegulations();
      refreshProgress();
      setStatusMsg(`Saved academic regulation ${payload.code}.`);
    } catch (err) {
      const msg = formatApiError(err, 'Failed to create academic regulation.');
      setRegulationsError(msg);
      throw err;
    }
  };

  const handleDeleteRegulation = async (regulationId: number) => {
    if (!institutionsApi.deleteRegulation) return;
    setRegulationsError(null);
    try {
      await institutionsApi.deleteRegulation(regulationId);
      await loadRegulations();
      refreshProgress();
      setStatusMsg('Removed academic regulation.');
    } catch (err) {
      setRegulationsError(formatApiError(err, 'Failed to delete academic regulation.'));
    }
  };

  useEffect(() => {
    if (!selectedId) return;
    if (step === 'calendar') {
      readinessRequest.current++;
      setReadiness(null);
      void loadAcademicPeriodsAndGrid(selectedId);
    }
    if (step === 'policies') {
      void loadConstraints(selectedId);
      void loadRegulations();
      if (typeof institutionsApi.getRuleCatalog === 'function' && ruleCatalog.length === 0) {
        void institutionsApi.getRuleCatalog().then(({ data }) => {
          setRuleCatalog([...(data.hard_constraints || []), ...(data.soft_constraints || [])]);
        }).catch(() => { /* Catalog badges are supplementary */ });
      }
    }
  }, [selectedId, step, loadAcademicPeriodsAndGrid, loadConstraints, loadRegulations, ruleCatalog.length]);

  useEffect(() => {
    if (!selectedId) return;
    if (step === 'readiness' && !calendarPending && !scopeError) {
      void loadReadiness(selectedId, selectedCalendarYearId, readinessShiftCode);
      void loadConstraints(selectedId);
    }
  }, [selectedId, step, selectedCalendarYearId, readinessShiftCode, loadReadiness, loadConstraints, calendarPending, scopeError]);

  useEffect(() => {
    if (!selectedId) return;
    if (step === 'verify') {
      void loadVersions(selectedId);
    }
  }, [selectedId, step, loadVersions]);

  const applyPresetTemplate = (nextKey: TimeGridPresetKey) => {
    setPresetKey(nextKey);
    const meta = presetCatalog.find((p) => p.key === nextKey);
    if (!meta) return;
    setWorkingDays([...meta.days]);
    setDailyPeriods(meta.periods);
    setPeriodDuration(meta.duration);
    setMorningStart(meta.morningStart);
    setBreaks(meta.breaks.map((b) => ({ ...b })));
    setPerDayCaps({});
  };

  const loadPresetCatalog = useCallback(async () => {
    setPresetCatalogLoading(true);
    setPresetCatalogError(null);
    try {
      if (typeof institutionsApi.getPresets !== 'function') {
        throw new Error('The preset catalog endpoint is unavailable.');
      }
      const res = await institutionsApi.getPresets();
      if (!Array.isArray(res.data) || res.data.length === 0) {
        throw new Error('The server returned an empty calendar preset catalog.');
      }
      const mapped: PresetOptionSpec[] = res.data.map((p) => ({
        key: p.key,
        label: p.label,
        days: p.working_days,
        periods: p.daily_periods,
        duration: p.period_duration_minutes,
        morningStart: p.morning_start ?? '',
        shiftCodes: p.shift_codes,
        breaks: p.breaks,
      }));
      const initialPreset = mapped[0];
      setPresetCatalog(mapped);
      setPresetKey(initialPreset.key);
      setWorkingDays([...initialPreset.days]);
      setDailyPeriods(initialPreset.periods);
      setPeriodDuration(initialPreset.duration);
      setMorningStart(initialPreset.morningStart);
      setBreaks(initialPreset.breaks.map((item) => ({ ...item })));
      setPerDayCaps({});
    } catch (err) {
      setPresetCatalog([]);
      setPresetCatalogError(formatApiError(err, 'Calendar presets could not be loaded. Retry before creating an institution.'));
    } finally {
      setPresetCatalogLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPresetCatalog();
  }, [loadPresetCatalog]);

  const handleCountryChange = (code: string) => {
    setCountryInput(code);
    const hit = COUNTRY_PRESETS.find((c) => c.country === code);
    if (hit) {
      setTimezoneInput(hit.timezone);
      setAyStartMonth(hit.academicStartMonth);
    }
  };

  const toggleDay = (day: string) => {
    setWorkingDays((prev) => {
      if (prev.includes(day)) {
        const next = prev.length > 1 ? prev.filter((d) => d !== day) : prev;
        setPerDayCaps((caps) => {
          const copy = { ...caps };
          delete copy[day];
          return copy;
        });
        return next;
      }
      return ALL_WEEKDAYS.filter((wd) => wd === day || prev.includes(wd));
    });
  };

  const handleSwitchActiveSession = async (targetId: number) => {
    if (!institutionsApi.switchSession || switchingSession) return;
    setSwitchingSession(true);
    setErrorMsg(null);
    try {
      await institutionsApi.switchSession(targetId);
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Could not switch active institution session (SUPER_ADMIN required).'));
    } finally {
      setSwitchingSession(false);
    }
  };

  const restoreCreation = async (file: File) => {
    try {
      const fields = readCreationDraft(JSON.parse(await file.text()));
      if (!fields.deferTimeGrid && !presetCatalog.some((item) => item.key === fields.presetKey)) {
        throw new Error('The saved calendar preset is unavailable. Check the current preset catalog.');
      }
      if (creationDirty && !confirmDiscard()) return;
      setNameInput(fields.nameInput);
      setShortInput(fields.shortInput);
      setDomainInput(fields.domainInput);
      setCountryInput(fields.countryInput);
      setTimezoneInput(fields.timezoneInput);
      setAyStartMonth(fields.ayStartMonth);
      setPresetKey(fields.presetKey);
      setDeferTimeGrid(fields.deferTimeGrid);
      setWorkingDays(fields.workingDays);
      setDailyPeriods(fields.dailyPeriods);
      setPeriodDuration(fields.periodDuration);
      setMorningStart(fields.morningStart);
      setBreaks(fields.breaks);
      setPerDayCaps(fields.perDayCaps);
      setShowAdminAccountFields(fields.showAdminAccountFields);
      setAdminEmailInput(fields.adminEmailInput);
      setAdminPasswordInput('');
      setCreationDirty(false);
      setErrorMsg(null);
      setStatusMsg('Creation draft restored. Review the calendar and re-enter any password before creating the college.');
    } catch (error) {
      setErrorMsg(formatApiError(error));
    }
  };

  const handleCreateInstitution = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nameInput.trim() || !shortInput.trim() || creating) return;
    setErrorMsg(null);
    setStatusMsg(null);
    if (!timezoneInput.trim() || !ACADEMIC_MONTHS.some(month => month.value === ayStartMonth)) {
      setErrorMsg('Enter the college time zone and choose its academic start month.');
      return;
    }

    if (!deferTimeGrid && (presetCatalogLoading || presetCatalogError || !presetCatalog.some((preset) => preset.key === presetKey))) {
      setErrorMsg('Load a valid calendar preset from the server before creating the institution.');
      return;
    }

    if (workingDays.length === 0) {
      setErrorMsg('Select at least one operating day before creating the institution.');
      return;
    }
    if (!morningStart) {
      setErrorMsg('Enter the start time for the teaching day.');
      return;
    }
    if (dailyPeriods < 1 || dailyPeriods > 16) {
      setErrorMsg('Daily periods must be between 1 and 16.');
      return;
    }
    if (periodDuration < 25 || periodDuration > 120) {
      setErrorMsg('Period duration must be between 25 and 120 minutes.');
      return;
    }

    const invalidCaps = Object.entries(perDayCaps).filter(
      ([day, cap]) => !workingDays.includes(day) || cap < 1 || cap > dailyPeriods,
    );
    if (!deferTimeGrid && invalidCaps.length > 0) {
      setErrorMsg(`Correct the per-day period cap for ${invalidCaps.map(([day]) => day).join(', ')}; caps must be between 1 and ${dailyPeriods}.`);
      return;
    }
    const invalidBreak = deferTimeGrid ? undefined : breaks.find((brk) => {
      if (brk.after_period < 1 || brk.after_period > dailyPeriods || brk.duration_minutes < 5 || brk.duration_minutes > 180) return true;
      const applicableDays = brk.days?.length ? brk.days.filter((day) => workingDays.includes(day)) : workingDays;
      return applicableDays.length === 0 || applicableDays.some((day) => brk.after_period > (perDayCaps[day] ?? dailyPeriods));
    });
    if (invalidBreak) {
      setErrorMsg(`Break “${invalidBreak.label || 'BREAK'}” is outside a configured day's teaching periods. Adjust its position or the affected day cap.`);
      return;
    }
    if (draftDirty && !confirmDiscard()) return;
    setCreating(true);

    const configuredBreaks = breaks.map((b) => ({
      ...b,
      label: b.label.trim() || 'BREAK',
    }));

    try {
      const res = await institutionsApi.create({
        name: nameInput.trim(),
        short_name: shortInput.trim().toUpperCase(),
        domain: domainInput.trim() || undefined,
        country: countryInput.trim() || undefined,
        timezone: timezoneInput.trim(),
        academic_year_start_month: ayStartMonth,
        preset_key: presetKey,
        working_days: workingDays,
        daily_periods: dailyPeriods,
        period_duration_minutes: periodDuration,
        morning_start: morningStart,
        evening_start:
          !deferTimeGrid && presetKey === 'DUAL_SHIFT_MORNING_EVENING' && eveningStart.trim()
            ? eveningStart.trim()
            : undefined,
        breaks: deferTimeGrid ? undefined : configuredBreaks,
        per_day_period_caps: !deferTimeGrid && Object.keys(perDayCaps).length > 0 ? perDayCaps : undefined,
        defer_timegrid: deferTimeGrid,
        seed_default_constraints: true,
        admin_email: adminEmailInput.trim() ? adminEmailInput.trim() : undefined,
        admin_password: adminEmailInput.trim() ? adminPasswordInput : undefined,
        admin_role: adminEmailInput.trim() ? adminRoleInput : undefined,
      });
      const createdInst = res.data.institution;
      setInstitutions((prev) =>
        prev.some((item) => item.id === createdInst.id) ? prev : [...prev, createdInst],
      );
      setSelectedId(createdInst.id);
      setCreationDirty(false);
      setBootstrapJson('{}');
      setShowCreateForm(false);
      setNameInput('');
      setShortInput('');
      setDomainInput('');
      setCountryInput('');
      setTimezoneInput('');
      setAyStartMonth(0);
      setShowAdminAccountFields(false);
      setEveningStart('');
      if (presetCatalog.length) applyPresetTemplate(presetCatalog[0].key);
      setDeferTimeGrid(false);
      setAdminEmailInput('');
      setAdminPasswordInput('');
      setStatusMsg(
        deferTimeGrid
          ? `Created ${createdInst.short_name} without a calendar. Complete Academic structure next, then add its academic period, shift, and calendar.`
          : `Created ${createdInst.short_name} and unlocked Stages 2–8. Complete Academic structure next.`,
      );
      await loadInstitutions(createdInst.id);
      await handleSwitchActiveSession(createdInst.id);
      setStep('bootstrap');
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Unable to create institution. SUPER_ADMIN role is required.'));
    } finally {
      setCreating(false);
    }
  };

  const handleSaveMetadata = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !institutionsApi.update || savingMeta) return;
    if (!metaTimezone.trim() || !ACADEMIC_MONTHS.some(month => month.value === metaMonth)) {
      setErrorMsg('Enter the institution time zone and choose its academic start month.');
      return;
    }
    setSavingMeta(true);
    setErrorMsg(null);
    try {
      await institutionsApi.update(selectedId, {
        country: metaCountry,
        timezone: metaTimezone.trim(),
        academic_year_start_month: metaMonth,
        logo_url: metaLogoUrl.trim() || null,
      });
      readinessRequest.current++;
      setReadiness(null);
      setLoadingReadiness(false);
      setReadinessError(null);
      setBootstrapPreview(null);
      setEditingMetadata(false);
      setMetadataEdited(false);
      setSavedDraft((old) => old && { ...old, metadata: null });
      setStatusMsg('Updated institution timezone and academic calendar metadata.');
      await loadInstitutions(selectedId);
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Failed to update institution metadata.'));
    } finally {
      setSavingMeta(false);
    }
  };

  const handleCreateExistingAdmin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !institutionsApi.createAdminUser || savingAdminUser) return;
    setSavingAdminUser(true);
    setErrorMsg(null);
    try {
      const res = await institutionsApi.createAdminUser(selectedId, {
        email: existingAdminEmail.trim(),
        password: existingAdminPassword,
        role: 'ADMIN',
      });
      setStatusMsg(`Provisioned institution admin login: ${res.data.email}`);
      setSavedDraft((old) => old && { ...old, adminEmail: '' });
      setShowExistingAdminModal(false);
      setExistingAdminEmail('');
      setExistingAdminPassword('');
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Failed to create institution admin account.'));
    } finally {
      setSavingAdminUser(false);
    }
  };

  const handleRunBootstrap = async () => {
    if (!selectedId || bootstrapping) return;
    const requestId = ++bootstrapRequest.current;
    const institutionId = selectedId;
    setBootstrapping(true);
    setBootstrapAction('preview');
    setBootstrapPreview(null);
    setBootstrapResult(null);
    setBootstrapReadbackWarning(null);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const parsed = JSON.parse(bootstrapJson);
      const res = await institutionsApi.previewBootstrap(institutionId, parsed);
      if (requestId !== bootstrapRequest.current) return;
      setBootstrapPreview(res.data);
      setStatusMsg('Review the server reconciliation preview. No bootstrap data has been saved yet.');
    } catch (err) {
      setErrorMsg(
        err instanceof SyntaxError
          ? `Invalid JSON payload: ${err.message}`
          : formatApiError(err, 'Failed to preview institution bootstrap.'),
      );
    } finally {
      if (requestId === bootstrapRequest.current) {
        setBootstrapping(false);
        setBootstrapAction(null);
      }
    }
  };

  const handleConfirmBootstrap = async () => {
    if (!selectedId || !bootstrapPreview || bootstrapping) return;
    const requestId = ++bootstrapRequest.current;
    const institutionId = selectedId;
    // A bootstrap write can change the data used by pre-flight. Do not allow
    // the previous READY report to authorize verification while save/read-back
    // is pending or if the server cannot confirm the persisted values.
    readinessRequest.current += 1;
    setReadiness(null);
    setLoadingReadiness(false);
    setReadinessError(null);
    setBootstrapping(true);
    setBootstrapAction('confirm');
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const parsed = JSON.parse(bootstrapJson);
      const res = await institutionsApi.bootstrap(institutionId, parsed, bootstrapPreview.preview_token);
      if (requestId !== bootstrapRequest.current) return;
      setBootstrapResult(res.data);
      setBootstrapPreview(null);
      if (!res.data.readback?.verified) {
        const unresolved = res.data.readback?.unresolved ?? [];
        setBootstrapReadbackWarning(res.data.readback?.message ?? (unresolved.length
          ? `Saved, but ${unresolved.length} item(s) did not match the server read-back. Refresh and review: ${unresolved.map((item) => `${item.entity} ${item.key}`).join(', ')}`
          : 'Saved, but the server did not verify the bootstrap read-back. Refresh before continuing.'));
        setStatusMsg(`Bootstrap saved for institution #${institutionId}; refresh is required before continuing.`);
        return;
      }
      setSavedDraft((old) => ({ ...(old ?? draft), bootstrapJson,
        packageJson: old?.packageJson ?? '', adminEmail: old?.adminEmail ?? '', metadata: old?.metadata ?? null }));
      const academicYearId = await loadAcademicPeriodsAndGrid(institutionId);
      if (academicYearId === undefined) {
        setStatusMsg(`Bootstrap saved for institution #${institutionId}, but academic-period read-back failed. Refresh before continuing.`);
        return;
      }
      setStatusMsg(`Bootstrap saved for institution #${institutionId}. Server data was read back and academic-period data was reloaded.`);
      setStep('readiness');
    } catch (err) {
      setErrorMsg(
        err instanceof SyntaxError
          ? `Invalid JSON payload: ${err.message}`
          : formatApiError(err, 'Bootstrap confirmation failed. Review the error and request a fresh preview.'),
      );
      setBootstrapPreview(null);
    } finally {
      if (requestId === bootstrapRequest.current) {
        setBootstrapping(false);
        setBootstrapAction(null);
      }
    }
  };

  const handleBootstrapJsonChange = (nextJson: string) => {
    setBootstrapJson(nextJson);
    setBootstrapPreview(null);
    setBootstrapReadbackWarning(null);
    setBootstrapResult(null);
    setStatusMsg(null);
  };

  const handleDiscardBootstrapPreview = () => {
    setBootstrapPreview(null);
    setStatusMsg(null);
  };

  const handleToggleConstraint = async (item: InstitutionConstraintItem) => {
    if (!selectedId || !institutionsApi.updateConstraint) return;
    const institutionId = selectedId;
    const selectionRequest = institutionSelectionRequest.current;
    readinessRequest.current += 1;
    setReadiness(null);
    setLoadingReadiness(true);
    setReadinessError(null);
    setSavingConstraintCode(item.constraint_code);
    try {
      const res = await institutionsApi.updateConstraint(institutionId, item.constraint_code, {
        is_enabled: !item.is_enabled,
      });
      if (selectionRequest !== institutionSelectionRequest.current) return;
      setConstraints((prev) => prev.map((c) => (c.constraint_code === item.constraint_code ? res.data : c)));
    } catch (err) {
      if (selectionRequest !== institutionSelectionRequest.current) return;
      setErrorMsg(formatApiError(err, 'Failed to update constraint policy.'));
    } finally {
      if (selectionRequest === institutionSelectionRequest.current) {
        await Promise.all([
          loadReadiness(institutionId, selectedCalendarYearId, readinessShiftCode),
          loadConstraints(institutionId),
        ]);
        setSavingConstraintCode(null);
      }
    }
  };

  const handleUpdateConstraintPolicy = async (item: InstitutionConstraintItem, enforcement: string, weight: number) => {
    if (!selectedId || !institutionsApi.updateConstraint) return;
    const institutionId = selectedId;
    const selectionRequest = institutionSelectionRequest.current;
    readinessRequest.current += 1;
    setReadiness(null);
    setLoadingReadiness(true);
    setReadinessError(null);
    setSavingConstraintCode(item.constraint_code);
    try {
      const res = await institutionsApi.updateConstraint(institutionId, item.constraint_code, {
        enforcement,
        weight,
      });
      if (selectionRequest !== institutionSelectionRequest.current) return;
      setConstraints((prev) => prev.map((c) => (c.constraint_code === item.constraint_code ? res.data : c)));
    } catch (err) {
      if (selectionRequest !== institutionSelectionRequest.current) return;
      setErrorMsg(formatApiError(err, 'Failed to update constraint policy.'));
    } finally {
      if (selectionRequest === institutionSelectionRequest.current) {
        await Promise.all([
          loadReadiness(institutionId, selectedCalendarYearId, readinessShiftCode),
          loadConstraints(institutionId),
        ]);
        setSavingConstraintCode(null);
      }
    }
  };

  const handleVerifyCertificate = async () => {
    if (!selectedId || loadingCert) return;
    const vid = Number(certVersionId);
    if (!Number.isInteger(vid) || vid <= 0) {
      setErrorMsg('Enter a valid positive integer Timetable Version ID.');
      return;
    }
    const requestId = ++certificateRequest.current;
    const institutionId = selectedId;
    setLoadingCert(true);
    setCertificate(null);
    setErrorMsg(null);
    try {
      const res = await institutionsApi.getCertificate(institutionId, vid);
      if (requestId !== certificateRequest.current) return;
      setCertificate(res.data);
    } catch (err) {
      if (requestId !== certificateRequest.current) return;
      setCertificate(null);
      setErrorMsg(formatApiError(err, 'No schedule certificate found for that institution and version.'));
    } finally {
      if (requestId === certificateRequest.current) setLoadingCert(false);
    }
  };

  const handleCopySha = async () => {
    if (!certificate?.certificate_sha256 || typeof navigator === 'undefined') return;
    try {
      await navigator.clipboard.writeText(certificate.certificate_sha256);
      setCopiedSha(true);
      setTimeout(() => setCopiedSha(false), 1800);
    } catch {
      // Clipboard blocked in headless mode
    }
  };

  const requiredChecks = checks ? Object.values(checks).filter((c) => c.mandatory) : [];
  const passedChecks = requiredChecks.filter((c) => c.ok).length;
  const checksPct = requiredChecks.length > 0 ? Math.round((passedChecks / requiredChecks.length) * 100) : 0;

  return (
    <div className="institution-setup max-w-[1400px] mx-auto px-4 sm:px-6 py-4 space-y-5">
      {/* Compact single-row page header */}
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200/80 dark:border-[#23262d] pb-4">
        <div className="space-y-0.5 min-w-0">
          <h1 className="text-[22px] font-semibold tracking-tight text-slate-900 dark:text-slate-100 leading-tight">
            College setup
          </h1>
          <p className="text-[13px] text-slate-600 dark:text-slate-400">
            Configure calendar, resources, curriculum and readiness before generating a timetable.
          </p>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            disabled={loadingList}
            onClick={() => { refreshProgress(); void loadInstitutions(selectedId ?? undefined); }}
            className={UI_SECONDARY_BTN}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loadingList ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh
          </button>
          <button
            type="button"
            aria-expanded={entryJourney === 'create' && showCreateForm && step === 'college'}
            onClick={() => {
              const opening = step !== 'college' || entryJourney !== 'create' || !showCreateForm;
              setShowCreateForm(opening);
              setEntryJourney(opening ? 'create' : 'continue');
              setStep('college');
            }}
            className={step === 'college' && entryJourney === 'create' ? UI_SECONDARY_BTN : UI_PRIMARY_BTN}
          >
            <Plus className="w-3.5 h-3.5" aria-hidden="true" />
            Provision New College
          </button>
        </div>
      </header>

      {/* Main two-column Operate layout */}
      <div className="setup-layout">
        {/* Quiet vertical step rail */}
        <nav aria-label="Onboarding steps" className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-1 gap-1.5 lg:gap-0.5">
          {STEPS.map((item) => {
            const active = step === item.id;
            const metrics = stageChecks[item.id];
            const isSavedHere = savedStep === item.title;
            const evidence = active
              ? (draftDirty ? 'Unsaved changes' : 'Editing')
              : metrics && checks
                ? (metrics.every((key) => checks[key].ok)
                  ? 'Completed'
                  : (item.id === 'policies' && checks.practical_policy_regulation?.conflicting_scopes?.length
                    ? 'Needs correction'
                    : (isSavedHere ? 'Draft saved' : 'Incomplete')))
                : item.id === 'college' && selectedInstitution
                  ? 'Completed'
                  : item.id === 'readiness' && readiness
                    ? (readiness.gate_status === 'READY' && !readiness.blockers.length ? 'Completed' : 'Needs correction')
                    : item.id === 'verify' && certificate?.is_verified_conflict_free
                      ? 'Completed'
                      : isSavedHere
                        ? 'Draft saved'
                        : undefined;
            const blocked = (!selectedId && item.id !== 'college') || (
              item.id === 'verify' && (!readiness || readiness.gate_status !== 'READY' || readiness.blockers.length > 0)
            );
            const blockedReason = !selectedId && item.id !== 'college'
              ? 'Select or create an institution before opening this step.'
              : item.id === 'verify' && blocked
                ? 'Complete a current READY pre-flight check with no blockers before verification.'
                : undefined;
            const badgeLabel = blocked ? 'Locked' : (evidence || 'Not started');
            const isDone = !blocked && badgeLabel === 'Completed';
            const isWarn = !blocked && (badgeLabel === 'Needs correction' || badgeLabel === 'Unsaved changes');
            const statusTone = blocked
              ? 'text-slate-400 dark:text-slate-500'
              : isDone
                ? 'text-emerald-700 dark:text-emerald-400'
                : badgeLabel === 'Needs correction'
                  ? 'text-rose-700 dark:text-rose-400'
                  : badgeLabel === 'Unsaved changes' || badgeLabel === 'Incomplete'
                    ? 'text-amber-700 dark:text-amber-400'
                    : badgeLabel === 'Draft saved'
                      ? 'text-indigo-700 dark:text-indigo-300'
                      : 'text-slate-500 dark:text-slate-400';
            return (
              <button
                key={item.id}
                type="button"
                aria-current={active ? 'step' : undefined}
                aria-disabled={blocked}
                data-state={blocked ? 'locked' : isDone ? 'done' : isWarn ? 'warn' : 'idle'}
                aria-describedby={blockedReason ? `onboarding-step-reason-${item.id}` : undefined}
                title={blockedReason}
                onClick={() => requestStep(item.id)}
                className={`setup-step-btn relative text-left px-3 py-2 rounded-lg text-[13px] font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] motion-reduce:transition-none ${
                  active
                    ? 'text-[#3d27d6] dark:text-[#c7bfff] font-semibold'
                    : 'text-slate-700 dark:text-slate-300 hover:bg-slate-100/80 dark:hover:bg-white/5'
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="onboarding-active-step"
                    transition={{ type: 'spring', stiffness: 460, damping: 36 }}
                    className="absolute inset-0 rounded-lg bg-gradient-to-r from-[#533afd]/12 to-violet-500/8 dark:from-[#533afd]/25 dark:to-violet-500/15 border border-[#533afd]/20 dark:border-[#a598ff]/25"
                    aria-hidden="true"
                  />
                )}
                <span className="setup-step-number relative z-10">
                  {isDone && !active ? (
                    <Check className="w-3 h-3 stroke-[2.5]" aria-hidden="true" />
                  ) : (
                    item.title.split('.')[0]
                  )}
                  <span className="sr-only">{isDone && !active ? `${item.title.split('.')[0]}.` : '.'}</span>
                </span>{' '}
                <span className="min-w-0 relative z-10">
                  <span className="block truncate">{item.title.slice(3)}</span>
                  <small className={`setup-hint ${active ? 'text-[#533afd] dark:text-[#b6adff]' : statusTone}`}>
                    {badgeLabel || STEP_GUIDANCE[item.id]}
                  </small>
                </span>
                {blocked && <LockKeyhole aria-hidden="true" className="hidden size-3 shrink-0 text-slate-400 lg:block" />}
                {blockedReason && <span id={`onboarding-step-reason-${item.id}`} className="sr-only">{blockedReason}</span>}
              </button>
            );
          })}

          {checks && (
            <div className="col-span-full lg:col-span-1 mt-4 pt-4 border-t border-slate-200/80 dark:border-[#23262d] px-2 space-y-2 setup-progress">
              <div className="flex items-center justify-between gap-2 text-xs">
                <label htmlFor="persisted-checks" className="font-medium text-slate-600 dark:text-slate-400 tabular-nums">
                  Setup checks
                </label>
                <span className="font-semibold text-slate-900 dark:text-slate-100 tabular-nums">
                  {passedChecks}/{requiredChecks.length} ({checksPct}%)
                </span>
              </div>
              <progress
                id="persisted-checks"
                className="setup-progress-bar"
                value={passedChecks}
                max={Math.max(1, requiredChecks.length)}
              />
            </div>
          )}
          {progressError && (
            <p role="status" className="col-span-full lg:col-span-1 px-2 pt-2 text-[11px] text-amber-800 dark:text-amber-300">
              Saved checks could not be verified. Refresh to retry.
            </p>
          )}
        </nav>

        {/* Main workspace column */}
        <div className="setup-workspace min-w-0 space-y-4">
          {selectedInstitution && (
            <div aria-live="polite" className="setup-context pb-3 border-b border-slate-200/80 dark:border-[#23262d]">
              <div>
                <span className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 dark:bg-white text-white dark:text-slate-900 px-2 py-0.5 text-[11px] font-semibold tracking-wide">
                  {selectedInstitution.short_name}
                </span>
                <span className="font-medium text-slate-700 dark:text-slate-300">
                  {switchingSession
                    ? 'Switching workspace…'
                    : workspaceError
                      ? 'Session verification failed'
                      : workspaceActive
                        ? 'Active workspace'
                        : 'Session inactive for this college'}
                </span>
              </div>
              <div className="tabular-nums text-xs">
                <span>
                  {draftDirty
                    ? 'Unsaved changes'
                    : draftLookup === 'loading'
                      ? 'Checking draft…'
                      : draftLookup === 'failed'
                        ? 'Draft unavailable'
                        : savedStep
                          ? `Saved at ${savedStep}`
                          : 'No saved draft'}
                </span>
                <span className="text-slate-300 dark:text-slate-700" aria-hidden="true">·</span>
                <span className={readiness?.blockers.length ? 'text-rose-700 dark:text-rose-400 font-medium' : ''}>
                  {loadingReadiness
                    ? 'Checking readiness…'
                    : readinessError
                      ? 'Readiness check failed'
                      : readiness
                        ? (readiness.blockers.length ? `${readiness.blockers.length} blocker${readiness.blockers.length === 1 ? '' : 's'}` : `Pre-flight · ${readiness.gate_status}`)
                        : 'Pre-flight pending'}
                </span>
              </div>
            </div>
          )}

          {/* Feedback banners */}
          {errorMsg && (
            <div role="alert" className="rounded-lg border border-rose-200 dark:border-rose-900/70 bg-rose-50 dark:bg-rose-950/30 px-4 py-3 text-[13px] text-rose-800 dark:text-rose-200">
              {errorMsg}
            </div>
          )}
          {statusMsg && (
            <div role="status" className="rounded-lg border border-emerald-200 dark:border-emerald-900/60 bg-emerald-50 dark:bg-emerald-950/30 px-4 py-3 text-[13px] text-emerald-800 dark:text-emerald-200 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
              <span>{statusMsg}</span>
            </div>
          )}

          <motion.div
            key={step}
            initial={{ opacity: 0.72, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            className="setup-panel"
            role="region"
            aria-label={STEPS.find((item) => item.id === step)?.title}
          >
            {/* STEP 1: Select or Create Institution */}
            {step === 'college' && (
              <div className="space-y-5">
                {/* Clean segmented entry journey switcher */}
                <div role="group" aria-label="Setup entry journey" className={`${UI_TAB_BAR} w-full sm:w-auto`}>
                  {([
                    { id: 'continue', title: 'Continue existing college', icon: Building2 },
                    { id: 'create', title: 'Create a new college', icon: PlusCircle },
                    { id: 'import', title: 'Import existing college', icon: FileSpreadsheet },
                  ] as const).map((journey) => {
                    const selectedJourney = entryJourney === journey.id;
                    const Icon = journey.icon;
                    return (
                      <button
                        key={journey.id}
                        type="button"
                        aria-pressed={selectedJourney}
                        onClick={() => {
                          setEntryJourney(journey.id);
                          setShowCreateForm(journey.id === 'create');
                        }}
                        className={`relative flex-1 sm:flex-none inline-flex items-center justify-center gap-1.5 h-8 px-3.5 rounded-md text-[13px] font-medium whitespace-nowrap transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                          selectedJourney
                            ? 'text-slate-900 dark:text-white'
                            : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                        }`}
                      >
                        {selectedJourney && (
                          <motion.span
                            layoutId="entry-journey-pill"
                            transition={{ type: 'spring', stiffness: 460, damping: 35 }}
                            className="absolute inset-0 rounded-md bg-white dark:bg-[#232732] shadow-sm"
                            aria-hidden="true"
                          />
                        )}
                        <Icon className={`relative z-10 w-3.5 h-3.5 shrink-0 ${selectedJourney ? 'text-[#533afd] dark:text-[#b6adff]' : ''}`} aria-hidden="true" />
                        <span className="relative z-10">{journey.title}</span>
                      </button>
                    );
                  })}
                </div>

                {entryJourney === 'import' && (
                  <section className={`${UI_CARD} overflow-hidden`} aria-labelledby="import-journey-heading">
                    <div className="px-6 py-5 border-b border-slate-200/80 dark:border-[#23262d]">
                      <h2 id="import-journey-heading" className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                        Import an existing college
                      </h2>
                      <p className="mt-1 text-[13px] text-slate-600 dark:text-slate-400">
                        Select the target college workspace below, then choose an import method. Every import validates data before saving.
                      </p>
                    </div>
                    <div className="grid sm:grid-cols-2 divide-y sm:divide-y-0 sm:divide-x divide-slate-200/80 dark:divide-[#23262d]">
                      <div className="p-6 flex flex-col justify-between gap-4">
                        <div className="space-y-2">
                          <div className="w-9 h-9 rounded-lg bg-emerald-100 dark:bg-emerald-500/20 text-emerald-700 dark:text-emerald-300 flex items-center justify-center">
                            <FileSpreadsheet className="w-4 h-4" aria-hidden="true" />
                          </div>
                          <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Excel / CSV workbook import</h3>
                          <p className="text-[13px] text-slate-600 dark:text-slate-400 leading-relaxed">
                            Best for large colleges migrating rooms, faculty, courses and timetables from spreadsheets.
                          </p>
                        </div>
                        <div>
                          {workspaceActive ? (
                            <Link href="/import" className={UI_PRIMARY_BTN}>Open Excel Importer</Link>
                          ) : (
                            <button
                              type="button"
                              disabled={!selectedId || switchingSession}
                              onClick={() => selectedId && void handleSwitchActiveSession(selectedId)}
                              className={UI_SECONDARY_BTN}
                            >
                              Activate selected workspace first
                            </button>
                          )}
                        </div>
                      </div>
                      <div className="p-6 flex flex-col justify-between gap-4">
                        <div className="space-y-2">
                          <div className="w-9 h-9 rounded-lg bg-indigo-100 dark:bg-[#533afd]/20 text-indigo-700 dark:text-indigo-300 flex items-center justify-center">
                            <Package className="w-4 h-4" aria-hidden="true" />
                          </div>
                          <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Portable configuration package</h3>
                          <p className="text-[13px] text-slate-600 dark:text-slate-400 leading-relaxed">
                            Dry-run and import a versioned JSON package (v1.0–v2.2) with natural keys and zero personal data.
                          </p>
                        </div>
                        <div>
                          <button
                            type="button"
                            onClick={() => {
                              const el = document.getElementById('config-pkg-heading');
                              if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
                              const details = el?.closest('section')?.querySelector('details');
                              if (details) details.open = true;
                            }}
                            disabled={!selectedId}
                            className={UI_SECONDARY_BTN}
                          >
                            Open Package Importer below
                          </button>
                        </div>
                      </div>
                    </div>
                  </section>
                )}

                {loadingList && (
                  <p role="status" className="text-[13px] text-slate-500 dark:text-slate-400 py-4 flex items-center gap-2">
                    <Loader2 className="w-4 h-4 animate-spin text-[#533afd]" aria-hidden="true" /> Loading colleges…
                  </p>
                )}
                {!loadingList && directoryLoaded && institutions.length === 0 && (
                  <p className="text-[13px] text-slate-600 dark:text-slate-400">
                    No colleges registered yet. Create your first college below to begin setup.
                  </p>
                )}

                {(showCreateForm || entryJourney === 'create') && (
                  <form
                    onSubmit={handleCreateInstitution}
                    onChangeCapture={(event) => {
                      if (!(event.target instanceof HTMLInputElement && event.target.type === 'file')) setCreationDirty(true);
                    }}
                    onClickCapture={(event) => {
                      if (event.target instanceof Element && event.target.closest('button[data-edit-calendar]')) setCreationDirty(true);
                    }}
                    className={`${UI_CARD} overflow-hidden`}
                  >
                    {/* Form header with custom styled file resume button (no raw native file input) */}
                    <div className="px-6 py-5 border-b border-slate-200/80 dark:border-[#23262d] flex flex-wrap items-start justify-between gap-4">
                      <div className="space-y-1">
                        <h2 className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                          Provision New Institution Tenant
                        </h2>
                        <p className="text-[13px] text-slate-600 dark:text-slate-400">
                          Creates your college record first, then unlocks Stages 2–8 (structure, calendar, rooms, faculty, curriculum, policies, readiness and generation).
                        </p>
                        <p className="text-[11.5px] font-medium text-indigo-700 dark:text-indigo-300">
                          Requires <code>SUPER_ADMIN</code> role to provision a new tenant.
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          className={UI_GHOST_BTN}
                          disabled={creating || presetCatalogLoading}
                          onClick={() => {
                            downloadCreationDraft({
                              nameInput, shortInput, domainInput, countryInput, timezoneInput,
                              ayStartMonth, presetKey, deferTimeGrid, workingDays, dailyPeriods, periodDuration, morningStart,
                              breaks, perDayCaps, showAdminAccountFields, adminEmailInput,
                            });
                            setCreationDirty(false);
                          }}
                        >
                          <Download className="w-3.5 h-3.5" aria-hidden="true" />
                          Download creation draft
                        </button>
                        <label
                          className={`${UI_SECONDARY_BTN} ${creating || presetCatalogLoading ? 'opacity-50 pointer-events-none' : ''}`}
                          title="Passwords are excluded from creation draft files"
                        >
                          <Upload className="w-3.5 h-3.5" aria-hidden="true" />
                          <span>Resume from file</span>
                          <input
                            type="file"
                            className="sr-only"
                            accept=".json,application/json"
                            disabled={creating || presetCatalogLoading}
                            onChange={(event) => {
                              const file = event.target.files?.[0];
                              event.target.value = '';
                              if (file) void restoreCreation(file);
                            }}
                          />
                        </label>
                        {institutions.length > 0 && (
                          <button
                            type="button"
                            onClick={() => { setShowCreateForm(false); setEntryJourney('continue'); }}
                            className={UI_GHOST_BTN}
                          >
                            Cancel
                          </button>
                        )}
                      </div>
                    </div>

                    <div className="px-6">
                      {presetCatalogLoading && !deferTimeGrid && (
                        <p role="status" className="pt-4 text-xs text-slate-500 dark:text-slate-400">
                          Loading calendar presets from the server…
                        </p>
                      )}
                      {presetCatalogError && !deferTimeGrid && (
                        <div role="alert" className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-200">
                          <span>{presetCatalogError}</span>
                          <button type="button" onClick={() => void loadPresetCatalog()} disabled={presetCatalogLoading} className={UI_SECONDARY_BTN}>
                            Retry preset loading
                          </button>
                        </div>
                      )}

                      {/* Section 1: Identity & Location (Stripe 2-col layout) */}
                      <fieldset aria-labelledby="create-identity-heading" className="setup-form-section">
                        <div className="space-y-1">
                          <h3 id="create-identity-heading" className="text-[13px] font-semibold text-slate-900 dark:text-slate-100">
                            1. College identity &amp; location
                          </h3>
                          <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
                            Official name, short code, timezone and academic calendar start month.
                          </p>
                        </div>
                        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
                          <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300 sm:col-span-2 lg:col-span-1">
                            <span>Institution Full Name <span className="text-rose-600" aria-hidden="true">*</span></span>
                            <input
                              required
                              value={nameInput}
                              onChange={(e) => setNameInput(e.target.value)}
                              placeholder="e.g. Bharat Institute of Technology"
                              className={UI_INPUT}
                            />
                          </label>
                          <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300">
                            <span>Short Code <span className="text-rose-600" aria-hidden="true">*</span></span>
                            <input
                              required
                              value={shortInput}
                              onChange={(e) => setShortInput(e.target.value.toUpperCase())}
                              placeholder="e.g. BHARAT-ENG"
                              className={UI_INPUT}
                            />
                          </label>
                          <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300">
                            <span>Institution Domain <span className="font-normal text-slate-600 dark:text-slate-400">(optional)</span></span>
                            <input
                              value={domainInput}
                              onChange={(e) => setDomainInput(e.target.value)}
                              placeholder="bharat.edu"
                              className={UI_INPUT}
                            />
                          </label>
                          <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300">
                            <span>Country <span className="font-normal text-slate-600 dark:text-slate-400">(optional)</span></span>
                            <input
                              list="setup-country-options"
                              maxLength={60}
                              value={countryInput}
                              onChange={(e) => handleCountryChange(e.target.value)}
                              placeholder="IN, US, GB…"
                              className={UI_INPUT}
                            />
                            <datalist id="setup-country-options">
                              {COUNTRY_PRESETS.map((c) => (
                                <option key={c.country} value={c.country}>{c.country} ({c.timezone})</option>
                              ))}
                            </datalist>
                          </label>
                          <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300">
                            <span>Timezone (IANA) <span className="text-rose-600" aria-hidden="true">*</span></span>
                            <input
                              required
                              value={timezoneInput}
                              onChange={(e) => setTimezoneInput(e.target.value)}
                              placeholder="Asia/Kolkata"
                              className={UI_INPUT}
                            />
                          </label>
                          <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300">
                            <span className="whitespace-nowrap">AY Start Month <span className="text-rose-600" aria-hidden="true">*</span></span>
                            <select
                              aria-label="Academic Year Start Month"
                              required
                              value={ayStartMonth || ''}
                              onChange={(e) => setAyStartMonth(Number(e.target.value))}
                              className={UI_INPUT}
                            >
                              <option value="" disabled>Choose a month</option>
                              {ACADEMIC_MONTHS.map((m) => (
                                <option key={m.value} value={m.value}>{m.label}</option>
                              ))}
                            </select>
                          </label>
                        </div>
                      </fieldset>

                      {/* Section 2: Teaching schedule & operating hours */}
                      <fieldset aria-labelledby="create-schedule-heading" className="setup-form-section">
                        <div className="space-y-1">
                          <h3 id="create-schedule-heading" className="text-[13px] font-semibold text-slate-900 dark:text-slate-100">
                            2. Teaching schedule &amp; operating hours
                          </h3>
                          <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
                            Seed an initial weekly TimeGrid or defer calendar setup for multi-shift or year-specific schedules.
                          </p>
                        </div>

                        <div className="space-y-5">
                          <label className="flex items-start gap-2.5 text-[13px] cursor-pointer">
                            <input
                              type="checkbox"
                              checked={deferTimeGrid}
                              onChange={(e) => setDeferTimeGrid(e.target.checked)}
                              className="mt-1 h-4 w-4 rounded border-slate-300 accent-[#533afd]"
                            />
                            <span className="space-y-0.5">
                              <span className="block font-medium text-slate-900 dark:text-slate-100">
                                Configure calendars after creating the tenant
                              </span>
                              <span className="block text-xs text-slate-500 dark:text-slate-400">
                                Recommended for multi-shift or academic-year-specific calendars. No default slots are seeded.
                              </span>
                            </span>
                          </label>

                          {deferTimeGrid && (
                            <p className="text-xs text-slate-600 dark:text-slate-300">
                              Confirm the college’s operating hours below. Teaching slots will be created later.
                            </p>
                          )}

                          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4 items-end">
                            <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300 sm:col-span-2">
                              <span>TimeGrid Calendar Preset</span>
                              <select
                                value={presetKey}
                                onChange={(e) => applyPresetTemplate(e.target.value as TimeGridPresetKey)}
                                disabled={presetCatalogLoading || Boolean(presetCatalogError) || presetCatalog.length === 0}
                                className={UI_INPUT}
                              >
                                {presetCatalog.length === 0 ? (
                                  <option value="CUSTOM">{presetCatalogLoading ? 'Loading presets…' : 'Catalog unavailable'}</option>
                                ) : presetCatalog.map((preset) => (
                                  <option key={preset.key} value={preset.key}>{preset.label}</option>
                                ))}
                              </select>
                            </label>
                            <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300">
                              <span>Daily Periods</span>
                              <input
                                type="number"
                                min={1}
                                max={16}
                                value={dailyPeriods || ''}
                                onChange={(e) => setDailyPeriods(Number(e.target.value))}
                                className={`${UI_INPUT} tabular-nums`}
                              />
                            </label>
                            <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300">
                              <span>Period Duration (min)</span>
                              <input
                                type="number"
                                min={25}
                                max={120}
                                value={periodDuration || ''}
                                onChange={(e) => setPeriodDuration(Number(e.target.value))}
                                className={`${UI_INPUT} tabular-nums`}
                              />
                            </label>
                          </div>

                          <div className="grid sm:grid-cols-4 gap-4 items-end">
                            <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300">
                              <span>Morning Start Time</span>
                              <input
                                type="time"
                                value={morningStart}
                                onChange={(e) => setMorningStart(e.target.value)}
                                className={`${UI_INPUT} tabular-nums`}
                              />
                            </label>
                            {!deferTimeGrid && presetKey === 'DUAL_SHIFT_MORNING_EVENING' && (
                              <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300">
                                <span>Evening Shift Start <span className="font-normal text-slate-500">(optional)</span></span>
                                <input
                                  type="time"
                                  value={eveningStart}
                                  onChange={(e) => setEveningStart(e.target.value)}
                                  aria-label="Evening shift start time"
                                  className={`${UI_INPUT} tabular-nums`}
                                />
                              </label>
                            )}
                            <div className={`space-y-1.5 ${!deferTimeGrid && presetKey === 'DUAL_SHIFT_MORNING_EVENING' ? 'sm:col-span-2' : 'sm:col-span-3'}`}>
                              <div className="text-xs font-medium text-slate-700 dark:text-slate-300">
                                Operating Days ({workingDays.length} selected)
                              </div>
                              <div className="flex flex-wrap gap-1.5">
                                {ALL_WEEKDAYS.map((day) => {
                                  const active = workingDays.includes(day);
                                  return (
                                    <button
                                      key={day}
                                      type="button"
                                      aria-pressed={active}
                                      data-edit-calendar
                                      onClick={() => toggleDay(day)}
                                      className={`h-9 px-3 rounded-lg text-xs font-medium border transition-colors cursor-pointer ${
                                        active
                                          ? 'border-[#533afd] bg-[#533afd] text-white'
                                          : 'border-slate-200 dark:border-[#2b2f38] bg-white dark:bg-[#0a0c0f] text-slate-600 dark:text-slate-400 hover:bg-slate-50 dark:hover:bg-[#171a20]'
                                      }`}
                                    >
                                      {day}
                                    </button>
                                  );
                                })}
                              </div>
                            </div>
                          </div>

                          {!deferTimeGrid && (
                            <div className="pt-3 border-t border-slate-200/70 dark:border-[#23262d] space-y-3">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                                  Break, Meal &amp; Prayer Windows ({breaks.length})
                                </span>
                                <button
                                  type="button"
                                  onClick={() =>
                                    setBreaks((prev) => [
                                      ...prev,
                                      { label: 'SHORT BREAK', interval_type: 'INSTITUTIONAL_BREAK', after_period: Math.max(1, Math.min(2, dailyPeriods - 1)), duration_minutes: 15 },
                                    ])
                                  }
                                  className={UI_SECONDARY_BTN}
                                >
                                  <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Break Window
                                </button>
                              </div>
                              <div className="space-y-2.5">
                                {breaks.map((brk, bidx) => (
                                  <div key={bidx} className="grid sm:grid-cols-[minmax(0,1.4fr)_minmax(0,1.2fr)_5.5rem_5.5rem_auto] gap-2.5 items-end text-xs">
                                    <label className="space-y-1">
                                      <span className="text-slate-500 dark:text-slate-400">Label</span>
                                      <input
                                        value={brk.label}
                                        onChange={(e) =>
                                          setBreaks((prev) => prev.map((x, i) => (i === bidx ? { ...x, label: e.target.value } : x)))
                                        }
                                        className={UI_INPUT}
                                      />
                                    </label>
                                    <label className="space-y-1">
                                      <span className="text-slate-500 dark:text-slate-400">Type</span>
                                      <select
                                        value={brk.interval_type}
                                        onChange={(e) =>
                                          setBreaks((prev) =>
                                            prev.map((x, i) => (i === bidx ? { ...x, interval_type: e.target.value as BreakWindowIntervalType } : x)),
                                          )
                                        }
                                        className={UI_INPUT}
                                      >
                                        <option value="MEAL_INTERVAL">Meal / Lunch</option>
                                        <option value="INSTITUTIONAL_BREAK">Tea / Short Break</option>
                                        <option value="PRAYER_INTERVAL">Prayer Interval</option>
                                        <option value="ASSEMBLY_INTERVAL">Assembly</option>
                                      </select>
                                    </label>
                                    <label className="space-y-1">
                                      <span className="text-slate-500 dark:text-slate-400">After Period</span>
                                      <input
                                        type="number"
                                        min={1}
                                        max={dailyPeriods}
                                        value={brk.after_period}
                                        onChange={(e) =>
                                          setBreaks((prev) =>
                                            prev.map((x, i) => (i === bidx ? { ...x, after_period: Number(e.target.value) || 1 } : x)),
                                          )
                                        }
                                        className={`${UI_INPUT} tabular-nums`}
                                      />
                                    </label>
                                    <label className="space-y-1">
                                      <span className="text-slate-500 dark:text-slate-400">Minutes</span>
                                      <input
                                        type="number"
                                        min={5}
                                        max={180}
                                        value={brk.duration_minutes}
                                        onChange={(e) =>
                                          setBreaks((prev) =>
                                            prev.map((x, i) => (i === bidx ? { ...x, duration_minutes: Number(e.target.value) || 30 } : x)),
                                          )
                                        }
                                        className={`${UI_INPUT} tabular-nums`}
                                      />
                                    </label>
                                    <button
                                      type="button"
                                      onClick={() => setBreaks((prev) => prev.filter((_, i) => i !== bidx))}
                                      className={`${UI_GHOST_BTN} h-9 text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30`}
                                      aria-label={`Remove break ${brk.label || bidx + 1}`}
                                    >
                                      <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                                    </button>
                                  </div>
                                ))}
                              </div>
                            </div>
                          )}

                          {!deferTimeGrid && (
                            <div className="pt-3 border-t border-slate-200/70 dark:border-[#23262d] space-y-2.5">
                              <div className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                                Optional Per-Day Period Caps <span className="font-normal text-slate-500 dark:text-slate-400">(e.g. shorter Friday or Saturday)</span>
                              </div>
                              <div className="flex flex-wrap gap-3">
                                {workingDays.map((day) => (
                                  <label key={day} className="flex items-center gap-1.5 text-xs">
                                    <span className="font-mono text-slate-500 dark:text-slate-400 w-8">{day}:</span>
                                    <input
                                      type="number"
                                      min={1}
                                      max={dailyPeriods}
                                      placeholder={String(dailyPeriods)}
                                      value={perDayCaps[day] ?? ''}
                                      onChange={(e) => {
                                        const val = e.target.value ? Number(e.target.value) : 0;
                                        setPerDayCaps((prev) => {
                                          const next = { ...prev };
                                          if (val > 0) next[day] = val;
                                          else delete next[day];
                                          return next;
                                        });
                                      }}
                                      className={`${UI_INPUT} w-16 h-8 tabular-nums`}
                                    />
                                  </label>
                                ))}
                              </div>
                            </div>
                          )}
                        </div>
                      </fieldset>

                      {/* Section 3: Optional Initial Admin (always visible) */}
                      <div className="setup-form-section">
                        <div className="space-y-1">
                          <h3 className="text-[13px] font-semibold text-slate-900 dark:text-slate-100">
                            3. Initial college admin <span className="font-normal text-slate-600 dark:text-slate-400">(optional)</span>
                          </h3>
                          <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed">
                            Leave blank to invite an administrator later, or enter credentials to create one immediately.
                          </p>
                        </div>
                        <div className="grid sm:grid-cols-2 gap-3 text-xs">
                          <label className="space-y-1.5 font-medium text-slate-700 dark:text-slate-300">
                            <span>Admin Email</span>
                            <input
                              type="email"
                              value={adminEmailInput}
                              onChange={(e) => {
                                setAdminEmailInput(e.target.value);
                                setShowAdminAccountFields(Boolean(e.target.value.trim() || adminPasswordInput));
                              }}
                              placeholder="admin@college.edu"
                              aria-label="Initial admin email"
                              className={UI_INPUT}
                            />
                          </label>
                          <label className="space-y-1.5 font-medium text-slate-700 dark:text-slate-300">
                            <span>Admin Password <span className="font-normal text-slate-500">(min 8 chars)</span></span>
                            <input
                              type="password"
                              minLength={adminEmailInput.trim() ? 8 : undefined}
                              value={adminPasswordInput}
                              onChange={(e) => {
                                setAdminPasswordInput(e.target.value);
                                setShowAdminAccountFields(Boolean(adminEmailInput.trim() || e.target.value));
                              }}
                              placeholder="Password (min 8 chars)"
                              aria-label="Initial admin password"
                              className={UI_INPUT}
                            />
                          </label>
                        </div>
                      </div>
                    </div>

                    {/* Clean form footer */}
                    <div className="px-6 py-4 bg-slate-50/60 dark:bg-[#121419] border-t border-slate-200/80 dark:border-[#23262d] flex flex-wrap items-center justify-between gap-3">
                      <span className="text-xs text-slate-500 dark:text-slate-400">
                        Passwords are never saved to downloaded draft files.
                      </span>
                      <button
                        type="submit"
                        disabled={creating || (!deferTimeGrid && (presetCatalogLoading || Boolean(presetCatalogError) || !presetCatalog.some((preset) => preset.key === presetKey)))}
                        className={UI_PRIMARY_BTN}
                      >
                        {creating ? <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> : <Sparkles className="w-4 h-4" aria-hidden="true" />}
                        {deferTimeGrid ? 'Create College (Calendar Later) & Continue' : 'Create & Continue to Structure'}
                      </button>
                    </div>
                  </form>
                )}

                {/* Existing College Directory — crisp hairline table/list */}
                {entryJourney !== 'create' && institutions.length > 0 && (
                  <section className={`${UI_CARD} overflow-hidden`} aria-label="Existing colleges directory">
                    <div className="px-6 py-4 border-b border-slate-200/80 dark:border-[#23262d] flex flex-wrap items-center justify-between gap-3">
                      <h2 className="text-[15px] font-semibold text-slate-900 dark:text-slate-100">
                        Existing colleges ({institutions.length})
                      </h2>
                      {institutions.length > 1 && (
                        <div className="relative w-full sm:w-64">
                          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" aria-hidden="true" />
                          <input
                            type="search"
                            value={directoryQuery}
                            onChange={(event) => setDirectoryQuery(event.target.value)}
                            placeholder="Name, code or domain"
                            aria-label="Find a college"
                            className={`${UI_INPUT} pl-8`}
                          />
                        </div>
                      )}
                    </div>

                    {!visibleInstitutions.length ? (
                      <p role="status" className="px-6 py-8 text-center text-[13px] text-slate-500 dark:text-slate-400">
                        No matching colleges. Clear the search to see all colleges.
                      </p>
                    ) : (
                      <div className="divide-y divide-slate-200/80 dark:divide-[#23262d]">
                        {visibleInstitutions.map((inst) => {
                          const selected = inst.id === selectedId;
                          return (
                            <div
                              key={inst.id}
                              onClick={() => {
                                if (inst.id !== selectedId && draftDirty && !confirmDiscard()) return;
                                setSelectedId(inst.id);
                              }}
                              className={`px-6 py-4 flex flex-wrap items-center justify-between gap-4 transition-colors cursor-pointer ${
                                selected
                                  ? 'bg-[#533afd]/[0.04] dark:bg-[#533afd]/10'
                                  : 'bg-white dark:bg-[#0e1014] hover:bg-slate-50/70 dark:hover:bg-[#14171c]'
                              }`}
                            >
                              <div className="flex items-start gap-3.5 min-w-0 flex-1">
                                <div className="w-10 h-10 rounded-lg bg-slate-900 dark:bg-[#1f2430] text-white text-xs font-bold flex items-center justify-center shrink-0 tracking-wide">
                                  {inst.short_name.slice(0, 2).toUpperCase()}
                                </div>
                                <div className="min-w-0 space-y-0.5">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <h3 className="text-[14px] font-semibold text-slate-900 dark:text-slate-100">
                                      <button
                                        type="button"
                                        aria-pressed={selected}
                                        className="text-left hover:underline focus-visible:rounded focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#533afd]"
                                      >
                                        {inst.name}
                                      </button>
                                    </h3>
                                    <span className="font-mono text-[11px] font-medium px-1.5 py-0.5 rounded bg-slate-100 dark:bg-[#1d212a] text-slate-600 dark:text-slate-300">
                                      {inst.short_name}
                                    </span>
                                    {selected && (
                                      <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[#533afd] dark:text-[#b6adff]">
                                        <Check className="w-3 h-3" aria-hidden="true" /> Selected
                                      </span>
                                    )}
                                  </div>
                                  <p className="text-xs text-slate-600 dark:text-slate-400">
                                    {[inst.domain || 'No domain', inst.country, inst.timezone || 'Timezone unset'].filter(Boolean).join(' · ')}
                                  </p>
                                  <p className="text-xs text-slate-600 dark:text-slate-400 tabular-nums pt-0.5">
                                    {inst.working_days.length}d/wk ({inst.working_days.join(', ')}) · {inst.daily_periods} × {inst.period_duration_minutes}m{inst.morning_start ? ` · starts ${inst.morning_start}` : ''}
                                  </p>
                                </div>
                              </div>

                              <div className="flex flex-wrap items-center gap-2 shrink-0" onClick={(e) => e.stopPropagation()}>
                                <button
                                  type="button"
                                  onClick={() => {
                                    if (inst.id !== selectedId && draftDirty && !confirmDiscard()) return;
                                    setSelectedId(inst.id);
                                    setStep('calendar');
                                  }}
                                  className={UI_PRIMARY_BTN}
                                >
                                  Configure TimeGrid
                                </button>
                                {typeof institutionsApi.switchSession === 'function' && (
                                  <button
                                    type="button"
                                    disabled={switchingSession}
                                    onClick={() => {
                                      if (inst.id !== selectedId && draftDirty && !confirmDiscard()) return;
                                      setSelectedId(inst.id);
                                      void handleSwitchActiveSession(inst.id);
                                    }}
                                    className={UI_SECONDARY_BTN}
                                  >
                                    Switch Session
                                  </button>
                                )}
                                {selected && (
                                  <>
                                    <button
                                      type="button"
                                      onClick={() => setEditingMetadata((v) => !v)}
                                      className={UI_SECONDARY_BTN}
                                    >
                                      Edit Locale
                                    </button>
                                    {typeof institutionsApi.createAdminUser === 'function' && (
                                      <button
                                        type="button"
                                        onClick={() => setShowExistingAdminModal((v) => !v)}
                                        className={UI_SECONDARY_BTN}
                                      >
                                        <KeyRound className="w-3.5 h-3.5" aria-hidden="true" /> Add Admin
                                      </button>
                                    )}
                                  </>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </section>
                )}

                {/* Inline Locale & Admin forms */}
                {editingMetadata && selectedInstitution && (
                  <form onSubmit={handleSaveMetadata} onChangeCapture={() => setMetadataEdited(true)} className={`${UI_CARD} p-5 space-y-3`}>
                    <div className="text-[13px] font-semibold text-slate-900 dark:text-slate-100">
                      Locale &amp; branding ({selectedInstitution.short_name})
                    </div>
                    <div className="grid sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end text-xs">
                      <label className="space-y-1">
                        <span className="font-medium text-slate-600 dark:text-slate-400">Country</span>
                        <input value={metaCountry} onChange={(e) => setMetaCountry(e.target.value)} className={UI_INPUT} />
                      </label>
                      <label className="space-y-1">
                        <span className="font-medium text-slate-600 dark:text-slate-400">Timezone</span>
                        <input value={metaTimezone} onChange={(e) => setMetaTimezone(e.target.value)} className={UI_INPUT} />
                      </label>
                      <label className="space-y-1">
                        <span className="font-medium text-slate-600 dark:text-slate-400">AY Start Month</span>
                        <select required value={metaMonth || ''} onChange={(e) => setMetaMonth(Number(e.target.value))} className={UI_INPUT}>
                          <option value="" disabled>Choose a month</option>
                          {ACADEMIC_MONTHS.map((m) => (
                            <option key={m.value} value={m.value}>{m.label}</option>
                          ))}
                        </select>
                      </label>
                      <label className="space-y-1">
                        <span className="font-medium text-slate-600 dark:text-slate-400">Logo URL (optional)</span>
                        <input value={metaLogoUrl} onChange={(e) => setMetaLogoUrl(e.target.value)} placeholder="https://… or /logo.png" className={UI_INPUT} />
                      </label>
                      <button type="submit" disabled={savingMeta} className={UI_PRIMARY_BTN}>
                        {savingMeta ? 'Saving…' : 'Save Locale'}
                      </button>
                    </div>
                  </form>
                )}

                {showExistingAdminModal && selectedInstitution && (
                  <form onSubmit={handleCreateExistingAdmin} className={`${UI_CARD} p-5 space-y-3`}>
                    <div className="text-[13px] font-semibold text-slate-900 dark:text-slate-100">
                      Provision admin login ({selectedInstitution.short_name})
                    </div>
                    <div className="grid sm:grid-cols-3 gap-3 items-end text-xs">
                      <label className="space-y-1">
                        <span className="font-medium text-slate-600 dark:text-slate-400">Admin Email</span>
                        <input
                          type="email"
                          required
                          value={existingAdminEmail}
                          onChange={(e) => setExistingAdminEmail(e.target.value)}
                          placeholder="registrar@college.edu"
                          className={UI_INPUT}
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="font-medium text-slate-600 dark:text-slate-400">Password (min 8 chars)</span>
                        <input
                          type="password"
                          required
                          minLength={8}
                          value={existingAdminPassword}
                          onChange={(e) => setExistingAdminPassword(e.target.value)}
                          placeholder="Strong password"
                          className={UI_INPUT}
                        />
                      </label>
                      <button type="submit" disabled={savingAdminUser} className={UI_PRIMARY_BTN}>
                        {savingAdminUser ? 'Provisioning…' : 'Provision Admin Login'}
                      </button>
                    </div>
                  </form>
                )}
              </div>
            )}

            {/* STEP 3: Dynamic Calendar Preview */}
            {step === 'calendar' && selectedInstitution && (
              <TimeGridPreviewPanel
                institution={selectedInstitution}
                academicPeriods={academicPeriods}
                selectedAcademicYearId={selectedCalendarYearId}
                loadingAcademicPeriods={loadingAcademicPeriods}
                academicPeriodsError={academicPeriodsError}
                slots={timeGridSlots}
                selectedShiftCode={effectiveShiftCode}
                loading={loadingTimeGrid}
                error={timeGridError}
                onRefresh={() => void loadTimeGrid(selectedInstitution.id, selectedCalendarYearId)}
                onRefreshAcademicPeriods={() => void loadAcademicPeriodsAndGrid(selectedInstitution.id)}
                onAcademicYearChange={(academicYearId) => {
                  periodsRequest.current++;
                  setLoadingAcademicPeriods(false);
                  setAcademicPeriodsError(null);
                  requestedYear.current = academicYearId;
                  setExplicitScope(true);
                  setSelectedCalendarYearId(academicYearId);
                  setSelectedShiftCode('ALL');
                  void loadTimeGrid(selectedInstitution.id, academicYearId);
                }}
                onShiftChange={(shift) => {
                  requestedYear.current = selectedCalendarYearId;
                  setExplicitScope(true);
                  setSelectedShiftCode(shift);
                }}
                workspaceActive={workspaceActive}
                onSwitchSession={() => handleSwitchActiveSession(selectedInstitution.id)}
                onNextStep={() => requestStep('resources')}
                onBackStep={() => requestStep('bootstrap')}
              />
            )}

            {/* STEPS 2, 4, 5: Guided Academic Structure, Resources & Curriculum */}
            {(['bootstrap', 'resources', 'curriculum'] as StepId[]).includes(step) && selectedInstitution && (
              <div className="space-y-4">
                <BootstrapStructuredEditor
                  stageMode={step === 'bootstrap' ? 'structure' : step === 'resources' ? 'resources' : 'curriculum'}
                  entityCounts={progress?.institution_id === selectedInstitution.id ? progress.entity_counts : null}
                  section={section}
                  onSectionChange={(next) => {
                    setSection(next);
                    if (next !== 'json') setStep(editorStep(next));
                  }}
                  workspaceActive={workspaceActive}
                  institution={selectedInstitution}
                  bootstrapJson={bootstrapJson}
                  onChangeBootstrapJson={handleBootstrapJsonChange}
                  bootstrapping={bootstrapping}
                  bootstrapAction={bootstrapAction}
                  bootstrapPreview={bootstrapPreview}
                  bootstrapReadbackWarning={bootstrapReadbackWarning}
                  bootstrapResult={bootstrapResult}
                  onRunBootstrap={() => void handleRunBootstrap()}
                  onConfirmBootstrap={() => void handleConfirmBootstrap()}
                  onDiscardBootstrapPreview={handleDiscardBootstrapPreview}
                  onSwitchSession={() => handleSwitchActiveSession(selectedInstitution.id)}
                />
                <div className="flex flex-wrap justify-between gap-3 pt-1">
                  <button
                    type="button"
                    className={UI_SECONDARY_BTN}
                    onClick={() => requestStep(step === 'bootstrap' ? 'college' : step === 'resources' ? 'calendar' : 'resources')}
                  >
                    <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
                    {step === 'bootstrap' ? 'Back to College' : step === 'resources' ? 'Back to Calendar' : 'Back to Rooms & faculty'}
                  </button>
                  <button
                    type="button"
                    className={UI_PRIMARY_BTN}
                    onClick={() => requestStep(step === 'bootstrap' ? 'calendar' : step === 'resources' ? 'curriculum' : 'policies')}
                  >
                    {step === 'bootstrap' ? 'Next: Calendar and shifts' : step === 'resources' ? 'Next: Curriculum' : 'Next: Academic policies'}
                    <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                  </button>
                </div>
              </div>
            )}

            {/* STEPS 6 & 7: Academic Policies & Readiness */}
            {step === 'readiness' && calendarPending && (
              <p role="status" className="py-6 text-[13px] text-slate-600 dark:text-slate-400 flex items-center gap-2">
                <Loader2 className="w-4 h-4 animate-spin text-[#533afd]" aria-hidden="true" />
                Checking the calendar and selected shift…
              </p>
            )}
            {step === 'readiness' && !calendarPending && scopeError && (
              <div className={`${UI_CARD} p-6 space-y-3`}>
                <p role="alert" className="text-[13px] text-rose-800 dark:text-rose-200">
                  {scopeError} Resolve the calendar selection before checking readiness.
                </p>
                <button type="button" className={UI_SECONDARY_BTN} onClick={() => setStep('calendar')}>
                  Review calendar and shifts
                </button>
              </div>
            )}
            {(step === 'policies' || (step === 'readiness' && !calendarPending && !scopeError)) && selectedInstitution && (
              <ReadinessAndPolicyPanel
                policyOnly={step === 'policies'}
                workspaceActive={workspaceActive}
                regulations={regulations}
                loadingRegulations={loadingRegulations}
                regulationsError={regulationsError}
                onCreateRegulation={handleCreateRegulation}
                onDeleteRegulation={handleDeleteRegulation}
                ruleCatalog={ruleCatalog}
                onOpenReview={() => requestStep('readiness')}
                onReviewSetup={(target) => {
                  if (target === 'calendar') setStep('calendar');
                  else if (target === 'policies') setStep('policies');
                  else { setSection(target); setStep(editorStep(target)); }
                }}
                readiness={readiness}
                loadingReadiness={loadingReadiness}
                readinessError={readinessError}
                constraints={constraints}
                loadingConstraints={loadingConstraints}
                constraintsError={constraintsError}
                savingConstraintCode={savingConstraintCode}
                onRefreshReadiness={() => {
                  void loadReadiness(selectedInstitution.id, selectedCalendarYearId, readinessShiftCode);
                  void loadConstraints(selectedInstitution.id);
                }}
                onToggleConstraint={(item) => void handleToggleConstraint(item)}
                onUpdateConstraintPolicy={(item, enforcement, weight) =>
                  void handleUpdateConstraintPolicy(item, enforcement, weight)
                }
                onBackStep={() => requestStep('policies')}
                onNextStep={() => requestStep('verify')}
              />
            )}

            {/* STEP 8: Generate & Verify Timetable */}
            {step === 'verify' && selectedInstitution && (
              <div className="space-y-5">
                <section className={`${UI_CARD} overflow-hidden`} aria-labelledby="generate-stage-heading">
                  <div className="px-6 py-5 border-b border-slate-200/80 dark:border-[#23262d] flex flex-wrap items-start justify-between gap-4">
                    <div className="space-y-1">
                      <h2 id="generate-stage-heading" className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                        1. Generate timetable
                      </h2>
                      <p className="text-[13px] text-slate-600 dark:text-slate-400">
                        {workspaceActive
                          ? `Pre-flight checks passed for ${selectedInstitution.short_name}. Launch the solver or inspect an existing version.`
                          : `Activate the workspace for ${selectedInstitution.short_name} before launching the scheduler or workbench.`}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {typeof institutionsApi.switchSession === 'function' && !workspaceActive && (
                        <button
                          type="button"
                          disabled={switchingSession}
                          onClick={() => void handleSwitchActiveSession(selectedInstitution.id)}
                          className={UI_PRIMARY_BTN}
                        >
                          Activate {selectedInstitution.short_name} Session
                        </button>
                      )}
                      {workspaceActive && (
                        <>
                          <Link href="/ai-scheduler" className={UI_PRIMARY_BTN}>
                            <Sparkles className="w-4 h-4" aria-hidden="true" /> Open AI Scheduler
                          </Link>
                          <Link href="/schedule" className={UI_SECONDARY_BTN}>View Schedule Workbench</Link>
                          <Link href="/export" className={UI_GHOST_BTN}>Export Profiles</Link>
                          <Link href="/" className={UI_GHOST_BTN}>Open Dashboard</Link>
                        </>
                      )}
                    </div>
                  </div>
                  <div className="grid grid-cols-3 divide-x divide-slate-200/80 dark:divide-[#23262d] bg-slate-50/50 dark:bg-[#121419] text-xs tabular-nums">
                    <div className="px-6 py-3">
                      <span className="text-slate-500 dark:text-slate-400">Saved versions</span>
                      <div className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5">{loadingVersions ? 'Checking…' : versions.length}</div>
                    </div>
                    <div className="px-6 py-3">
                      <span className="text-slate-500 dark:text-slate-400">Academic year</span>
                      <div className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5">{selectedCalendarYearId ?? 'Default'}</div>
                    </div>
                    <div className="px-6 py-3">
                      <span className="text-slate-500 dark:text-slate-400">Shift scope</span>
                      <div className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5">{effectiveShiftCode === 'ALL' ? 'All active shifts' : effectiveShiftCode}</div>
                    </div>
                  </div>
                </section>

                <section className={`${UI_CARD} p-6 space-y-5`} aria-labelledby="verify-cert-heading">
                  <div className="space-y-1">
                    <h2 id="verify-cert-heading" className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                      2. Verify saved timetable
                    </h2>
                    <p className="text-[13px] text-slate-600 dark:text-slate-400">
                      Independently audit a saved version for room, faculty and section clashes before publishing.
                    </p>
                  </div>

                  <div className="flex flex-wrap items-end gap-3">
                    {versionsError && (
                      <div role="alert" className="w-full rounded-lg border border-rose-200 dark:border-rose-900/70 bg-rose-50 dark:bg-rose-950/30 px-4 py-3 text-[13px] text-rose-800 dark:text-rose-200">
                        {versionsError}{' '}
                        <button type="button" onClick={() => void loadVersions(selectedInstitution.id)} className="underline font-semibold">Retry version load</button>
                      </div>
                    )}
                    {loadingVersions ? (
                      <div className="text-xs text-slate-500">Loading timetable versions…</div>
                    ) : versions.length > 0 ? (
                      <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300 flex-1 min-w-[240px] max-w-md">
                        <span>Select Timetable Version</span>
                        <select value={certVersionId} onChange={(e) => setCertVersionId(e.target.value)} className={UI_INPUT}>
                          {versions.map((v) => (
                            <option key={v.id} value={String(v.id)}>
                              #{v.id} — {v.version_label} ({v.is_current ? 'PUBLISHED' : v.source})
                            </option>
                          ))}
                        </select>
                      </label>
                    ) : versionsLoaded ? (
                      <label className="space-y-1.5 text-xs font-medium text-slate-700 dark:text-slate-300 w-48">
                        <span>Timetable Version ID</span>
                        <input value={certVersionId} onChange={(e) => setCertVersionId(e.target.value)} className={UI_INPUT} />
                      </label>
                    ) : null}
                    <button
                      type="button"
                      onClick={() => void handleVerifyCertificate()}
                      disabled={loadingCert || loadingVersions || !versionsLoaded || !!versionsError}
                      className={UI_PRIMARY_BTN}
                    >
                      {loadingCert ? <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" /> : <ShieldCheck className="w-4 h-4" aria-hidden="true" />}
                      Verify Integrity Certificate
                    </button>
                  </div>

                  {certificate && (
                    <div className="rounded-xl border border-slate-200/80 dark:border-[#23262d] overflow-hidden">
                      <div className="px-5 py-4 flex flex-wrap items-center justify-between gap-3 bg-slate-50/60 dark:bg-[#121419] border-b border-slate-200/80 dark:border-[#23262d]">
                        <div>
                          <div className="text-xs text-slate-500 dark:text-slate-400">
                            {certificate.institution_name} · {certificate.version_label}
                          </div>
                          <div className="text-base font-semibold text-slate-900 dark:text-slate-100">
                            {certificate.is_verified_conflict_free ? 'VERIFIED ZERO-CLASH' : 'CONFLICTS DETECTED'}
                          </div>
                        </div>
                        <span
                          className={`px-3 py-1 rounded-full text-xs font-semibold tabular-nums ${
                            certificate.is_verified_conflict_free ? 'bg-emerald-600 text-white' : 'bg-rose-600 text-white'
                          }`}
                        >
                          Hard Violations: {certificate.hard_violations}
                        </span>
                      </div>

                      <div className="grid grid-cols-2 sm:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-slate-200/80 dark:divide-[#23262d] text-xs tabular-nums">
                        <div className="px-5 py-3.5">
                          <div className="text-slate-500 dark:text-slate-400">Entries</div>
                          <div className="font-semibold text-lg text-slate-900 dark:text-slate-100 mt-0.5">{certificate.entries_count}</div>
                        </div>
                        <div className="px-5 py-3.5">
                          <div className="text-slate-500 dark:text-slate-400">Room Clashes</div>
                          <div className="font-semibold text-lg text-slate-900 dark:text-slate-100 mt-0.5">{certificate.conflict_breakdown.room_clashes ?? 0}</div>
                        </div>
                        <div className="px-5 py-3.5">
                          <div className="text-slate-500 dark:text-slate-400">Faculty Clashes</div>
                          <div className="font-semibold text-lg text-slate-900 dark:text-slate-100 mt-0.5">{certificate.conflict_breakdown.faculty_clashes ?? 0}</div>
                        </div>
                        <div className="px-5 py-3.5">
                          <div className="text-slate-500 dark:text-slate-400">Section Clashes</div>
                          <div className="font-semibold text-lg text-slate-900 dark:text-slate-100 mt-0.5">{certificate.conflict_breakdown.section_clashes ?? 0}</div>
                        </div>
                      </div>

                      <div className="border-t border-slate-200/80 dark:border-[#23262d] px-5 py-3 text-xs space-y-2">
                        <div className="font-semibold text-slate-700 dark:text-slate-300">
                          Technical provenance details (SHA-256)
                        </div>
                        <div className="flex flex-wrap items-center justify-between gap-2 font-mono break-all text-slate-800 dark:text-slate-200">
                          <span>{certificate.certificate_sha256}</span>
                          <button type="button" onClick={() => void handleCopySha()} className={UI_SECONDARY_BTN}>
                            {copiedSha ? <Check className="w-3.5 h-3.5 text-emerald-500" aria-hidden="true" /> : <Copy className="w-3.5 h-3.5" aria-hidden="true" />}
                            {copiedSha ? 'Copied' : 'Copy SHA-256'}
                          </button>
                        </div>
                      </div>
                    </div>
                  )}
                </section>

                {certificate?.is_verified_conflict_free && (
                  <section className="rounded-xl border border-emerald-200 dark:border-emerald-800/70 bg-emerald-50/70 dark:bg-emerald-950/25 p-6 flex flex-wrap items-center justify-between gap-4">
                    <div className="space-y-1">
                      <h2 className="text-base font-semibold text-emerald-950 dark:text-emerald-100 flex items-center gap-2">
                        <CheckCircle2 className="w-5 h-5 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
                        Setup complete &amp; timetable verified
                      </h2>
                      <p className="text-[13px] text-emerald-900 dark:text-emerald-200">
                        {selectedInstitution.name} has a verified zero-clash version ({certificate.version_label}) with {certificate.entries_count} scheduled entries.
                      </p>
                    </div>
                    {workspaceActive && (
                      <div className="flex flex-wrap gap-2">
                        <Link href={`/schedule?version_id=${certificate.version_id}`} className={UI_PRIMARY_BTN}>Open Workbench</Link>
                        <Link href="/export" className={UI_SECONDARY_BTN}>Export Timetable</Link>
                        <Link href="/" className={UI_GHOST_BTN}>Go to Dashboard</Link>
                      </div>
                    )}
                  </section>
                )}
              </div>
            )}
          </motion.div>

          {selectedInstitution && (
            <ConfigPackageAndDraftCard
              key={selectedInstitution.id}
              institutionId={selectedInstitution.id}
              currentStep={step}
              draft={draft}
              savedAt={savedDraftAt}
              dirty={draftDirty}
              locked={creating || savingMeta || savingAdminUser || bootstrapping || switchingSession || loadingAcademicPeriods || loadingTimeGrid}
              onSave={(saved, newSavedAt) => {
                draftLookupId.current++;
                setSavedDraft(saved);
                if (newSavedAt) setSavedDraftAt(newSavedAt);
                setSavedStep(STEPS.find((item) => item.id === step)?.title ?? null);
                setDraftLookup('found');
              }}
              onPackageChange={setPackageJson}
              onImported={() => {
                readinessRequest.current += 1;
                setReadiness(null);
                setBootstrapPreview(null);
                setBootstrapResult(null);
                setStep('calendar');
                if (step === 'calendar') void loadAcademicPeriodsAndGrid(selectedInstitution.id);
                void loadInstitutions(selectedInstitution.id);
              }}
              onResume={(nextStep, fields, loadedSavedAt) => {
                const target = STEPS.find((item) => item.id === nextStep)?.id;
                if (!target) throw new Error('The saved onboarding step is unavailable.');
                if (loadedSavedAt) setSavedDraftAt(loadedSavedAt);
                if (!fields) {
                  requestStep(target === 'verify' ? 'readiness' : target);
                  return;
                }
                readinessRequest.current += 1;
                setReadiness(null);
                setLoadingReadiness(false);
                handleBootstrapJsonChange(fields.bootstrapJson);
                setPackageJson(fields.packageJson);
                setSavedDraft(fields);
                setSection(fields.section ?? 'org');
                setSavedStep(STEPS.find((item) => item.id === target)?.title ?? null);
                setDraftLookup('found');
                setEditingMetadata(Boolean(fields.metadata));
                setMetadataEdited(Boolean(fields.metadata));
                if (fields.metadata) {
                  setMetaCountry(fields.metadata.country);
                  setMetaTimezone(fields.metadata.timezone);
                  setMetaMonth(fields.metadata.month);
                }
                setShowExistingAdminModal(Boolean(fields.adminEmail));
                setExistingAdminEmail(fields.adminEmail);
                setExistingAdminPassword('');
                requestedYear.current = fields.year === 'current' ? undefined : fields.year;
                setExplicitScope(fields.year !== 'current');
                setSelectedCalendarYearId(requestedYear.current ?? null);
                setSelectedShiftCode(fields.shift);
                setTimeGridSlots([]);
                setErrorMsg(null);
                const reviewScope = fields.year !== 'current' || fields.shift !== 'ALL';
                const destination = target === 'verify' ? 'readiness'
                  : target === 'bootstrap' ? editorStep(fields.section ?? 'org') : target;
                if (reviewScope && destination === 'readiness') {
                  setStatusMsg('Review the saved calendar and shift before running a fresh readiness check.');
                  setStep('calendar');
                } else {
                  setStep(destination);
                }
                if (step === 'calendar' || (reviewScope && destination !== 'readiness' && destination !== 'calendar')) {
                  void loadAcademicPeriodsAndGrid(selectedInstitution.id);
                }
                if (!reviewScope && step === 'readiness' && destination === 'readiness') {
                  void loadReadiness(selectedInstitution.id, null, null);
                }
              }}
            />
          )}
        </div>
      </div>
    </div>
  );
}
