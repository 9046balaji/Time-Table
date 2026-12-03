'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import {
  Building2,
  Check,
  CheckCircle2,
  Copy,
  KeyRound,
  Loader2,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
} from 'lucide-react';
import {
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
  type IntervalType,
  type ScheduleCertificateResponse,
  type TimeGridPresetKey,
} from '@/lib/institutionsApi';
import { formatApiError } from '@/lib/api-errors';
import { getActiveVersion } from '@/lib/persistence';
import {
  ACADEMIC_MONTHS,
  ALL_WEEKDAYS,
  broadcastActiveInstitution,
  COUNTRY_PRESETS,
  type PresetOptionSpec,
  UI_CARD,
  UI_INPUT,
  UI_PRIMARY_BTN,
  UI_SECONDARY_BTN,
  UI_SURFACE,
} from './onboardingPresets';

function syncActiveInstitution(inst: InstitutionSummary | null) {
  broadcastActiveInstitution(inst);
}
import { TimeGridPreviewPanel } from './TimeGridPreviewPanel';
import { BootstrapStructuredEditor } from './BootstrapStructuredEditor';
import { ReadinessAndPolicyPanel } from './ReadinessAndPolicyPanel';

const STEPS = [
  { id: 'college', title: '1. Select or Create College' },
  { id: 'calendar', title: '2. Dynamic TimeGrid' },
  { id: 'bootstrap', title: '3. Campus, Rooms & CBCS' },
  { id: 'readiness', title: '4. Readiness & Pre-Flight' },
  { id: 'verify', title: '5. Solve & Provenance' },
] as const;

type StepId = (typeof STEPS)[number]['id'];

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

  // Create form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [creating, setCreating] = useState(false);
  const [nameInput, setNameInput] = useState('');
  const [shortInput, setShortInput] = useState('');
  const [domainInput, setDomainInput] = useState('');
  const [countryInput, setCountryInput] = useState('IN');
  const [timezoneInput, setTimezoneInput] = useState('Asia/Kolkata');
  const [ayStartMonth, setAyStartMonth] = useState<number>(7);
  const [presetKey, setPresetKey] = useState<TimeGridPresetKey>('CUSTOM');
  const [deferTimeGrid, setDeferTimeGrid] = useState(false);
  const [workingDays, setWorkingDays] = useState<string[]>(['MON', 'TUE', 'WED', 'THU', 'FRI']);
  const [dailyPeriods, setDailyPeriods] = useState<number>(7);
  const [periodDuration, setPeriodDuration] = useState<number>(55);
  const [morningStart, setMorningStart] = useState<string>('09:00');
  const [breaks, setBreaks] = useState<BreakWindowPayload[]>([
    { label: 'LUNCH BREAK', interval_type: 'MEAL_INTERVAL', after_period: 4, duration_minutes: 50 },
  ]);
  const [perDayCaps, setPerDayCaps] = useState<Record<string, number>>({});
  const [showAdminAccountFields, setShowAdminAccountFields] = useState(false);
  const [adminEmailInput, setAdminEmailInput] = useState('');
  const [adminPasswordInput, setAdminPasswordInput] = useState('');
  const [adminRoleInput, setAdminRoleInput] = useState('ADMIN');

  // Inline tenant metadata editor & admin provisioning for existing institutions
  const [editingMetadata, setEditingMetadata] = useState(false);
  const [metaCountry, setMetaCountry] = useState('IN');
  const [metaTimezone, setMetaTimezone] = useState('Asia/Kolkata');
  const [metaMonth, setMetaMonth] = useState<number>(7);
  const [savingMeta, setSavingMeta] = useState(false);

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

  const selectedInstitution = useMemo(
    () => institutions.find((item) => item.id === selectedId) ?? null,
    [institutions, selectedId],
  );
  const availableShiftCodes = useMemo(
    () => Array.from(new Set(timeGridSlots.map((slot) => (slot.shift_id || 'REGULAR').trim().toUpperCase()))),
    [timeGridSlots],
  );
  const effectiveShiftCode = selectedShiftCode === 'ALL' || !availableShiftCodes.includes(selectedShiftCode)
    ? 'ALL'
    : selectedShiftCode;
  const readinessShiftCode = effectiveShiftCode === 'ALL' ? null : effectiveShiftCode;

  const loadInstitutions = useCallback(async (preferredId?: number) => {
    const requestId = ++institutionListRequest.current;
    setLoadingList(true);
    setErrorMsg(null);
    try {
      const res = await institutionsApi.list();
      if (requestId !== institutionListRequest.current) return;
      const rows = Array.isArray(res.data) ? res.data : [];
      setInstitutions(rows);
      if (rows.length > 0) {
        const nextId = preferredId && rows.some((r) => r.id === preferredId) ? preferredId : rows[0].id;
        setSelectedId((prev) => (prev && rows.some((r) => r.id === prev) && !preferredId ? prev : nextId));
      } else {
        setShowCreateForm(true);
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
    if (selectedInstitution) {
      setMetaCountry(selectedInstitution.country || 'IN');
      setMetaTimezone(selectedInstitution.timezone || 'Asia/Kolkata');
      setMetaMonth(selectedInstitution.academic_year_start_month || 7);
    }
  }, [selectedInstitution]);

  useEffect(() => {
    // Invalidate outstanding requests and tenant-specific results whenever the
    // institution changes so old responses and drafts cannot cross tenants.
    institutionSelectionRequest.current += 1;
    timeGridRequest.current += 1;
    periodsRequest.current += 1;
    readinessRequest.current += 1;
    constraintsRequest.current += 1;
    versionsRequest.current += 1;
    certificateRequest.current += 1;
    setTimeGridSlots([]);
    setAcademicPeriods([]);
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
    setLoadingTimeGrid(true);
    setTimeGridError(null);
    try {
      const res = await institutionsApi.listTimeGrid(instId, undefined, academicYearId ?? undefined);
      if (requestId !== timeGridRequest.current) return;
      setTimeGridSlots(Array.isArray(res.data) ? res.data : []);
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
      const periods = Array.isArray(response.data) ? response.data : [];
      const preferred = periods.find((period) => period.is_current) ?? periods[0] ?? null;
      setAcademicPeriods(periods);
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
        academicYearId === null,
      );
      if (requestId !== readinessRequest.current) return;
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

  useEffect(() => {
    if (!selectedId) return;
    if (step === 'calendar') void loadAcademicPeriodsAndGrid(selectedId);
  }, [selectedId, step, loadAcademicPeriodsAndGrid]);

  useEffect(() => {
    if (!selectedId) return;
    if (step === 'readiness') {
      void loadReadiness(selectedId, selectedCalendarYearId, readinessShiftCode);
      void loadConstraints(selectedId);
    }
  }, [selectedId, step, selectedCalendarYearId, readinessShiftCode, loadReadiness, loadConstraints]);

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
        morningStart: p.morning_start,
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
      const res = await institutionsApi.switchSession(targetId);
      setStatusMsg(`Active workspace switched to ${res.data.institution.short_name}. Downstream modules now operate on institution #${targetId}.`);
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Could not switch active institution session (SUPER_ADMIN required).'));
    } finally {
      setSwitchingSession(false);
    }
  };

  const handleCreateInstitution = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nameInput.trim() || !shortInput.trim() || creating) return;
    setErrorMsg(null);
    setStatusMsg(null);

    if (!deferTimeGrid && (presetCatalogLoading || presetCatalogError || !presetCatalog.some((preset) => preset.key === presetKey))) {
      setErrorMsg('Load a valid calendar preset from the server before creating the institution.');
      return;
    }

    if (workingDays.length === 0) {
      setErrorMsg('Select at least one operating day before creating the institution.');
      return;
    }
    if (dailyPeriods < 4 || dailyPeriods > 16) {
      setErrorMsg('Daily periods must be between 4 and 16.');
      return;
    }
    if (periodDuration < 25 || periodDuration > 120) {
      setErrorMsg('Period duration must be between 25 and 120 minutes.');
      return;
    }

    const invalidCaps = Object.entries(perDayCaps).filter(
      ([day, cap]) => !workingDays.includes(day) || cap < 1 || cap > dailyPeriods,
    );
    if (invalidCaps.length > 0) {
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
        country: countryInput.trim() || 'IN',
        timezone: timezoneInput.trim() || 'UTC',
        academic_year_start_month: ayStartMonth,
        preset_key: presetKey,
        working_days: workingDays,
        daily_periods: dailyPeriods,
        period_duration_minutes: periodDuration,
        morning_start: morningStart,
        breaks: configuredBreaks,
        per_day_period_caps: Object.keys(perDayCaps).length > 0 ? perDayCaps : undefined,
        defer_timegrid: deferTimeGrid,
        seed_default_constraints: true,
        admin_email: showAdminAccountFields && adminEmailInput.trim() ? adminEmailInput.trim() : undefined,
        admin_password: showAdminAccountFields && adminEmailInput.trim() ? adminPasswordInput : undefined,
        admin_role: showAdminAccountFields && adminEmailInput.trim() ? adminRoleInput : undefined,
      });
      const createdInst = res.data.institution;
      syncActiveInstitution(createdInst);
      setInstitutions((prev) =>
        prev.some((item) => item.id === createdInst.id) ? prev : [...prev, createdInst],
      );
      setSelectedId(createdInst.id);
      setBootstrapJson('{}');
      setShowCreateForm(false);
      setNameInput('');
      setShortInput('');
      setDomainInput('');
      setDeferTimeGrid(false);
      setAdminEmailInput('');
      setAdminPasswordInput('');
      setStatusMsg(
        deferTimeGrid
          ? `Created ${createdInst.short_name} without a calendar. Add its academic period and shift, then configure the year-specific calendar before timetable generation.`
          : `Created ${createdInst.short_name} with ${res.data.timegrid?.teaching_slots_created ?? dailyPeriods * workingDays.length} dynamic slots.`,
      );
      setStep('calendar');
      if (institutionsApi.switchSession) {
        try {
          await institutionsApi.switchSession(createdInst.id);
        } catch {
          // Non-blocking fallback if called without switch support
        }
      }
      await loadInstitutions(createdInst.id);
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Unable to create institution. SUPER_ADMIN role is required.'));
    } finally {
      setCreating(false);
    }
  };

  const handleSaveMetadata = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !institutionsApi.update || savingMeta) return;
    setSavingMeta(true);
    setErrorMsg(null);
    try {
      await institutionsApi.update(selectedId, {
        country: metaCountry,
        timezone: metaTimezone,
        academic_year_start_month: metaMonth,
      });
      setEditingMetadata(false);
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

  return (
    <div className="max-w-7xl mx-auto p-6 space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-[#e3e8ee] dark:border-[#23252a] pb-5">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#533afd] dark:text-[#8b7aff]">
            <Building2 className="w-4 h-4" />
            Multi-Tenant SaaS Onboarding
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
            Institution Onboarding &amp; Readiness Gate
          </h1>
          <p className="text-sm text-slate-600 dark:text-slate-400">
            Provision new universities, calibrate dynamic TimeGrids &amp; shifts, map CBCS baskets, tune policies, and verify zero-clash SHA-256 certificates.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button type="button" onClick={() => void loadInstitutions(selectedId ?? undefined)} className={UI_SECONDARY_BTN}>
            <RefreshCw className={`w-3.5 h-3.5 ${loadingList ? 'animate-spin' : ''}`} />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => setShowCreateForm((v) => !v)}
            className={UI_PRIMARY_BTN}
          >
            <Plus className="w-4 h-4" />
            Provision New College
          </button>
        </div>
      </div>

      {/* Stepper */}
      <nav aria-label="Onboarding steps" className="grid grid-cols-2 sm:grid-cols-5 gap-2">
        {STEPS.map((item) => {
          const active = step === item.id;
          const blocked = (!selectedId && item.id !== 'college') || (
            item.id === 'verify' && (!readiness || readiness.gate_status !== 'READY' || readiness.blockers.length > 0)
          );
          const blockedReason = !selectedId && item.id !== 'college'
            ? 'Select or create an institution before opening this step.'
            : item.id === 'verify' && blocked
              ? 'Complete a current READY pre-flight check with no blockers before verification.'
              : undefined;
          return (
            <button
              key={item.id}
              type="button"
              aria-current={active ? 'step' : undefined}
              aria-disabled={blocked}
              aria-describedby={blockedReason ? `onboarding-step-reason-${item.id}` : undefined}
              title={blockedReason}
              onClick={() => requestStep(item.id)}
              className={`text-left px-3.5 py-2.5 rounded-lg border text-xs font-semibold transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] motion-reduce:transition-none ${
                active
                  ? 'border-[#533afd] bg-[#533afd] text-white shadow-sm'
                  : 'border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] text-slate-700 dark:text-slate-300 hover:bg-[#f6f9fc] dark:hover:bg-[#17191c]'
              }`}
            >
              {item.title}
              {blockedReason && <span id={`onboarding-step-reason-${item.id}`} className="sr-only">{blockedReason}</span>}
            </button>
          );
        })}
      </nav>

      {/* Banners */}
      {errorMsg && (
        <div role="alert" className="rounded-lg border border-rose-300 dark:border-rose-800/60 bg-rose-50 dark:bg-rose-950/30 px-4 py-3 text-sm text-rose-800 dark:text-rose-200">
          {errorMsg}
        </div>
      )}
      {statusMsg && (
        <div className="rounded-lg border border-emerald-300 dark:border-emerald-800/60 bg-emerald-50 dark:bg-emerald-950/30 px-4 py-3 text-sm text-emerald-800 dark:text-emerald-200 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{statusMsg}</span>
        </div>
      )}

      {/* STEP 1: Select or Create Institution */}
      {step === 'college' && (
        <div className="space-y-6">
          {showCreateForm && (
            <form onSubmit={handleCreateInstitution} className={`${UI_CARD} p-6 space-y-5`}>
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                    Provision New Institution Tenant
                  </h2>
                  <p className="text-xs text-slate-600 dark:text-slate-400">
                    Seeds tenant hierarchy, dynamic TimeGrid shifts/breaks, core constraints, and optional admin login.
                  </p>
                </div>
                {institutions.length > 0 && (
                  <button type="button" onClick={() => setShowCreateForm(false)} className="text-xs text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 cursor-pointer">
                    Cancel
                  </button>
                )}
              </div>

              {presetCatalogLoading && !deferTimeGrid && (
                <p role="status" className="text-xs text-slate-600 dark:text-slate-400">
                  Loading calendar presets from the server…
                </p>
              )}
              {presetCatalogError && !deferTimeGrid && (
                <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-300 bg-rose-50 p-3 text-xs text-rose-800 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-200">
                  <span>{presetCatalogError}</span>
                  <button type="button" onClick={() => void loadPresetCatalog()} disabled={presetCatalogLoading} className={UI_SECONDARY_BTN}>
                    Retry preset loading
                  </button>
                </div>
              )}

              <div className="grid sm:grid-cols-3 gap-4">
                <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300">
                  Institution Full Name
                  <input
                    required
                    value={nameInput}
                    onChange={(e) => setNameInput(e.target.value)}
                    placeholder="e.g. Bharat Institute of Technology"
                    className={UI_INPUT}
                  />
                </label>
                <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300">
                  Short Code
                  <input
                    required
                    value={shortInput}
                    onChange={(e) => setShortInput(e.target.value.toUpperCase())}
                    placeholder="e.g. BHARAT-ENG"
                    className={UI_INPUT}
                  />
                </label>
                <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300">
                  Institution Domain (optional)
                  <input
                    value={domainInput}
                    onChange={(e) => setDomainInput(e.target.value)}
                    placeholder="bharat.edu"
                    className={UI_INPUT}
                  />
                </label>
              </div>

              <div className="grid sm:grid-cols-3 gap-4">
                <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300">
                  Country
                  <select
                    value={countryInput}
                    onChange={(e) => handleCountryChange(e.target.value)}
                    className={UI_INPUT}
                  >
                    {COUNTRY_PRESETS.map((c) => (
                      <option key={c.country} value={c.country}>{c.country} ({c.timezone})</option>
                    ))}
                    <option value="OTHER">Other / International</option>
                  </select>
                </label>
                <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300">
                  Timezone (IANA)
                  <input
                    value={timezoneInput}
                    onChange={(e) => setTimezoneInput(e.target.value)}
                    placeholder="Asia/Kolkata"
                    className={UI_INPUT}
                  />
                </label>
                <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300">
                  Academic Year Start Month
                  <select
                    value={ayStartMonth}
                    onChange={(e) => setAyStartMonth(Number(e.target.value))}
                    className={UI_INPUT}
                  >
                    {ACADEMIC_MONTHS.map((m) => (
                      <option key={m.value} value={m.value}>{m.label}</option>
                    ))}
                  </select>
                </label>
              </div>

              <label className={`${UI_SURFACE} flex items-start gap-3 p-4 text-xs`}>
                <input
                  type="checkbox"
                  checked={deferTimeGrid}
                  onChange={(e) => setDeferTimeGrid(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-[#533afd]"
                />
                <span className="space-y-1">
                  <span className="block font-semibold text-slate-800 dark:text-slate-200">Configure calendars after creating the tenant</span>
                  <span className="block font-normal leading-5 text-slate-600 dark:text-slate-400">
                    Use this for academic-year and shift-specific schedules. No default calendar or legacy time slots will be created; configure the academic period and shifts before generating timetables.
                  </span>
                </span>
              </label>

              {!deferTimeGrid && <>
              <div className="grid sm:grid-cols-4 gap-4">
                <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300 sm:col-span-2">
                  TimeGrid Calendar Preset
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
                <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300">
                  Daily Periods
                  <input
                    type="number"
                    min={4}
                    max={16}
                    value={dailyPeriods}
                    onChange={(e) => setDailyPeriods(Number(e.target.value) || 7)}
                    className={UI_INPUT}
                  />
                </label>
                <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300">
                  Period Duration (min)
                  <input
                    type="number"
                    min={25}
                    max={120}
                    value={periodDuration}
                    onChange={(e) => setPeriodDuration(Number(e.target.value) || 50)}
                    className={UI_INPUT}
                  />
                </label>
              </div>

              <div className="grid sm:grid-cols-4 gap-4 items-start">
                <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300">
                  Morning Start Time
                  <input
                    type="time"
                    value={morningStart}
                    onChange={(e) => setMorningStart(e.target.value)}
                    className={UI_INPUT}
                  />
                </label>
                <div className="space-y-1.5 sm:col-span-3">
                  <div className="text-xs font-medium text-slate-700 dark:text-slate-300">
                    Operating Days ({workingDays.length} selected)
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {ALL_WEEKDAYS.map((day) => {
                      const active = workingDays.includes(day);
                      return (
                        <button
                          key={day}
                          type="button"
                          onClick={() => toggleDay(day)}
                          className={`px-3 py-1.5 rounded-md text-xs font-semibold border transition-colors cursor-pointer ${
                            active
                              ? 'border-[#533afd] bg-[#533afd] text-white'
                              : 'border-[#d0d7e2] dark:border-[#2a2e35] bg-white dark:bg-[#0b0c0e] text-slate-600 dark:text-slate-400'
                          }`}
                        >
                          {day}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {/* Multi-Break Builder */}
              <div className={`${UI_SURFACE} p-4 space-y-3`}>
                <div className="flex items-center justify-between">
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
                    <Plus className="w-3.5 h-3.5" /> Add Break Window
                  </button>
                </div>
                <div className="space-y-2">
                  {breaks.map((brk, bidx) => (
                    <div key={bidx} className="grid sm:grid-cols-5 gap-2 items-end text-xs">
                      <label className="space-y-1">
                        <span className="text-slate-500">Label</span>
                        <input
                          value={brk.label}
                          onChange={(e) =>
                            setBreaks((prev) => prev.map((x, i) => (i === bidx ? { ...x, label: e.target.value } : x)))
                          }
                          className={UI_INPUT}
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-slate-500">Type</span>
                        <select
                          value={brk.interval_type}
                          onChange={(e) =>
                            setBreaks((prev) =>
                              prev.map((x, i) => (i === bidx ? { ...x, interval_type: e.target.value as IntervalType } : x)),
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
                        <span className="text-slate-500">After Period</span>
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
                          className={UI_INPUT}
                        />
                      </label>
                      <label className="space-y-1">
                        <span className="text-slate-500">Minutes</span>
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
                          className={UI_INPUT}
                        />
                      </label>
                      <button
                        type="button"
                        onClick={() => setBreaks((prev) => prev.filter((_, i) => i !== bidx))}
                        className={`${UI_SECONDARY_BTN} text-rose-600 dark:text-rose-400`}
                      >
                        <Trash2 className="w-3.5 h-3.5" /> Remove
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              {/* Optional Per-Day Caps & Initial Admin Account */}
              <div className="grid sm:grid-cols-2 gap-4">
                <div className={`${UI_SURFACE} p-4 space-y-2`}>
                  <div className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                    Optional Per-Day Period Caps (e.g. shorter SAT/FRI)
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {workingDays.map((day) => (
                      <label key={day} className="flex items-center gap-1.5 text-xs">
                        <span className="font-mono text-slate-600 dark:text-slate-400">{day}:</span>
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
                          className="w-14 px-2 py-1 rounded border border-[#d0d7e2] dark:border-[#2a2e35] bg-white dark:bg-[#0b0c0e] text-xs tabular-nums"
                        />
                      </label>
                    ))}
                  </div>
                </div>

                <div className={`${UI_SURFACE} p-4 space-y-2`}>
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                      Initial College Admin Login (Optional)
                    </span>
                    <button
                      type="button"
                      onClick={() => setShowAdminAccountFields((v) => !v)}
                      className="text-xs text-[#533afd] font-semibold hover:underline cursor-pointer"
                    >
                      {showAdminAccountFields ? 'Hide Credentials' : 'Seed Admin Account'}
                    </button>
                  </div>
                  {showAdminAccountFields ? (
                    <div className="grid sm:grid-cols-2 gap-2 text-xs">
                      <input
                        type="email"
                        value={adminEmailInput}
                        onChange={(e) => setAdminEmailInput(e.target.value)}
                        placeholder="admin@college.edu"
                        className={UI_INPUT}
                      />
                      <input
                        type="password"
                        minLength={8}
                        value={adminPasswordInput}
                        onChange={(e) => setAdminPasswordInput(e.target.value)}
                        placeholder="Password (min 8 chars)"
                        className={UI_INPUT}
                      />
                    </div>
                  ) : (
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      Create a dedicated login (`INSTITUTION_ADMIN` / `ADMIN`) immediately or provision it later per college card.
                    </p>
                  )}
                </div>
              </div>

              </>}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={creating || (!deferTimeGrid && (presetCatalogLoading || Boolean(presetCatalogError) || !presetCatalog.some((preset) => preset.key === presetKey)))}
                  className={UI_PRIMARY_BTN}
                >
                  {creating ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                  {deferTimeGrid ? 'Create Tenant (Calendar Later)' : 'Create & Seed TimeGrid'}
                </button>
              </div>
            </form>
          )}

          {/* Directory */}
          <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
            {institutions.map((inst) => {
              const selected = inst.id === selectedId;
              return (
                <div
                  key={inst.id}
                  onClick={() => {
                    setSelectedId(inst.id);
                    syncActiveInstitution(inst);
                  }}
                  className={`rounded-xl border p-5 space-y-3 transition-colors cursor-pointer ${
                    selected
                      ? 'border-[#533afd] bg-[#533afd]/[0.04] dark:bg-[#533afd]/10 ring-1 ring-[#533afd]'
                      : 'border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] hover:border-slate-300 dark:hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-bold uppercase tracking-wider bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                        {inst.short_name}
                      </span>
                      <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100 mt-1.5">{inst.name}</h3>
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        {inst.domain || 'No domain'} • {inst.country || 'IN'} • {inst.timezone || 'UTC'}
                      </p>
                    </div>
                    {selected && (
                      <span className="text-[11px] font-semibold text-[#533afd] dark:text-[#8b7aff] flex items-center gap-1">
                        <Check className="w-3.5 h-3.5" /> Selected
                      </span>
                    )}
                  </div>

                  <div className="flex flex-wrap gap-1.5 text-[11px] text-slate-700 dark:text-slate-300 tabular-nums">
                    <span className="px-2 py-0.5 rounded bg-[#f6f9fc] dark:bg-[#17191c] border border-[#e3e8ee] dark:border-[#23252a]">
                      {inst.working_days.length}d/wk ({inst.working_days.join(', ')})
                    </span>
                    <span className="px-2 py-0.5 rounded bg-[#f6f9fc] dark:bg-[#17191c] border border-[#e3e8ee] dark:border-[#23252a]">
                      {inst.daily_periods} × {inst.period_duration_minutes}m • {inst.morning_start}
                    </span>
                  </div>

                  <div className="flex flex-wrap gap-2 pt-1" onClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedId(inst.id);
                        setStep('calendar');
                      }}
                      className={UI_SECONDARY_BTN}
                    >
                      Configure TimeGrid
                    </button>
                    {typeof institutionsApi.switchSession === 'function' && (
                      <button
                        type="button"
                        disabled={switchingSession}
                        onClick={() => void handleSwitchActiveSession(inst.id)}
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
                            <KeyRound className="w-3 h-3" /> Add Admin
                          </button>
                        )}
                      </>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Inline Locale Edit & Admin Account Forms for selected card */}
          {editingMetadata && selectedInstitution && (
            <form onSubmit={handleSaveMetadata} className={`${UI_CARD} p-5 grid sm:grid-cols-4 gap-3 items-end text-xs`}>
              <label className="space-y-1">
                <span className="font-medium">Country ({selectedInstitution.short_name})</span>
                <input value={metaCountry} onChange={(e) => setMetaCountry(e.target.value)} className={UI_INPUT} />
              </label>
              <label className="space-y-1">
                <span className="font-medium">Timezone</span>
                <input value={metaTimezone} onChange={(e) => setMetaTimezone(e.target.value)} className={UI_INPUT} />
              </label>
              <label className="space-y-1">
                <span className="font-medium">AY Start Month</span>
                <select value={metaMonth} onChange={(e) => setMetaMonth(Number(e.target.value))} className={UI_INPUT}>
                  {ACADEMIC_MONTHS.map((m) => (
                    <option key={m.value} value={m.value}>{m.label}</option>
                  ))}
                </select>
              </label>
              <button type="submit" disabled={savingMeta} className={UI_PRIMARY_BTN}>
                {savingMeta ? 'Saving…' : 'Save Locale'}
              </button>
            </form>
          )}

          {showExistingAdminModal && selectedInstitution && (
            <form onSubmit={handleCreateExistingAdmin} className={`${UI_CARD} p-5 grid sm:grid-cols-3 gap-3 items-end text-xs`}>
              <label className="space-y-1">
                <span className="font-medium">New Admin Email ({selectedInstitution.short_name})</span>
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
                <span className="font-medium">Password (min 8 chars)</span>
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
            </form>
          )}
        </div>
      )}

      {/* STEP 2: Dynamic Calendar Preview */}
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
            setSelectedCalendarYearId(academicYearId);
            setSelectedShiftCode('ALL');
            void loadTimeGrid(selectedInstitution.id, academicYearId);
          }}
          onShiftChange={setSelectedShiftCode}
          onSwitchSession={() => handleSwitchActiveSession(selectedInstitution.id)}
          onNextStep={() => setStep('bootstrap')}
          onBackStep={() => setStep('college')}
        />
      )}

      {/* STEP 3: Guided Bootstrap Form & JSON */}
      {step === 'bootstrap' && selectedInstitution && (
        <BootstrapStructuredEditor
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
      )}

      {/* STEP 4: Readiness & Policy Governance */}
      {step === 'readiness' && selectedInstitution && (
        <ReadinessAndPolicyPanel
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
          onBackStep={() => setStep('bootstrap')}
          onNextStep={() => setStep('verify')}
        />
      )}

      {/* STEP 5: Solve & Provenance */}
      {step === 'verify' && selectedInstitution && (
        <section className={`${UI_CARD} p-6 space-y-5`}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Launch Solver &amp; Cryptographic Schedule Provenance
              </h2>
              <p className="text-sm text-slate-600 dark:text-slate-400">
                Switch active tenant session before solving in AI Draft Generator, then verify zero-clash SHA-256 provenance here.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {typeof institutionsApi.switchSession === 'function' && (
                <button
                  type="button"
                  disabled={switchingSession}
                  onClick={() => void handleSwitchActiveSession(selectedInstitution.id)}
                  className={UI_SECONDARY_BTN}
                >
                  Activate {selectedInstitution.short_name} Session
                </button>
              )}
              <Link href="/ai-scheduler" className={UI_PRIMARY_BTN}>
                <Sparkles className="w-4 h-4" /> Open AI Scheduler
              </Link>
              <Link href="/schedule" className={UI_SECONDARY_BTN}>
                View Schedule Workbench
              </Link>
            </div>
          </div>

          <div className="grid sm:grid-cols-3 gap-3 items-end">
            {versionsError && (
              <div role="alert" className="sm:col-span-3 rounded-lg border border-rose-300 dark:border-rose-800/60 bg-rose-50 dark:bg-rose-950/30 px-4 py-3 text-sm text-rose-800 dark:text-rose-200">
                {versionsError}{' '}
                <button type="button" onClick={() => void loadVersions(selectedInstitution.id)} className="underline font-semibold">Retry version load</button>
              </div>
            )}
            {loadingVersions ? (
              <div className="text-xs text-slate-500">Loading timetable versions…</div>
            ) : versions.length > 0 ? (
              <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300">
                Select Timetable Version
                <select
                  value={certVersionId}
                  onChange={(e) => setCertVersionId(e.target.value)}
                  className={UI_INPUT}
                >
                  {versions.map((v) => (
                    <option key={v.id} value={String(v.id)}>
                      #{v.id} — {v.version_label} ({v.is_current ? 'PUBLISHED' : v.source})
                    </option>
                  ))}
                </select>
              </label>
            ) : versionsLoaded ? (
              <label className="space-y-1 text-xs font-medium text-slate-700 dark:text-slate-300">
                Timetable Version ID
                <input
                  value={certVersionId}
                  onChange={(e) => setCertVersionId(e.target.value)}
                  className={UI_INPUT}
                />
              </label>
            ) : null}
            <button type="button" onClick={() => void handleVerifyCertificate()} disabled={loadingCert || loadingVersions || !versionsLoaded || !!versionsError} className={UI_PRIMARY_BTN}>
              {loadingCert ? <Loader2 className="w-4 h-4 animate-spin" /> : <ShieldCheck className="w-4 h-4" />}
              Verify Integrity Certificate
            </button>
          </div>

          {certificate && (
            <div className={`${UI_SURFACE} p-5 space-y-4`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="text-xs uppercase tracking-wider text-slate-500 dark:text-slate-400">
                    {certificate.institution_name} • {certificate.version_label}
                  </span>
                  <div className="text-lg font-bold text-slate-900 dark:text-slate-100 tabular-nums">
                    {certificate.is_verified_conflict_free ? 'VERIFIED ZERO-CLASH' : 'CONFLICTS DETECTED'}
                  </div>
                </div>
                <span
                  className={`px-3 py-1 rounded-full text-xs font-bold ${
                    certificate.is_verified_conflict_free ? 'bg-emerald-600 text-white' : 'bg-rose-600 text-white'
                  }`}
                >
                  Hard Violations: {certificate.hard_violations}
                </span>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs tabular-nums">
                <div className={`${UI_CARD} p-3`}>
                  <div className="text-slate-500 dark:text-slate-400">Entries</div>
                  <div className="font-semibold text-base text-slate-900 dark:text-slate-100">{certificate.entries_count}</div>
                </div>
                <div className={`${UI_CARD} p-3`}>
                  <div className="text-slate-500 dark:text-slate-400">Room Clashes</div>
                  <div className="font-semibold text-base text-slate-900 dark:text-slate-100">{certificate.conflict_breakdown.room_clashes ?? 0}</div>
                </div>
                <div className={`${UI_CARD} p-3`}>
                  <div className="text-slate-500 dark:text-slate-400">Faculty Clashes</div>
                  <div className="font-semibold text-base text-slate-900 dark:text-slate-100">{certificate.conflict_breakdown.faculty_clashes ?? 0}</div>
                </div>
                <div className={`${UI_CARD} p-3`}>
                  <div className="text-slate-500 dark:text-slate-400">Section Clashes</div>
                  <div className="font-semibold text-base text-slate-900 dark:text-slate-100">{certificate.conflict_breakdown.section_clashes ?? 0}</div>
                </div>
              </div>

              <div className={`${UI_CARD} p-3 flex flex-wrap items-center justify-between gap-2 text-xs font-mono break-all text-slate-800 dark:text-slate-200`}>
                <span>{certificate.certificate_sha256}</span>
                <button type="button" onClick={() => void handleCopySha()} className={UI_SECONDARY_BTN}>
                  {copiedSha ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                  {copiedSha ? 'Copied' : 'Copy SHA-256'}
                </button>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
