'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  CalendarClock,
  Check,
  CheckCircle2,
  Copy,
  Database,
  FileSpreadsheet,
  Loader2,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import {
  institutionsApi,
  InstitutionBootstrapPayload,
  InstitutionReadinessReport,
  InstitutionSummary,
  ScheduleCertificateResponse,
  TimeGridPresetKey,
} from '@/lib/institutionsApi';
import { formatApiError } from '@/lib/api-errors';

const ALL_WEEKDAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'] as const;

const PRESET_OPTIONS: Array<{
  key: TimeGridPresetKey;
  label: string;
  days: string[];
  periods: number;
  duration: number;
  morningStart: string;
  breakAfter: number;
  breakLabel: string;
  breakType: 'MEAL_INTERVAL' | 'PRAYER_INTERVAL' | 'INSTITUTIONAL_BREAK';
}> = [
  {
    key: 'INTERNATIONAL_5X7_MWF',
    label: 'NEP / International (5 Days × 7 Periods)',
    days: ['MON', 'TUE', 'WED', 'THU', 'FRI'],
    periods: 7,
    duration: 50,
    morningStart: '09:00',
    breakAfter: 4,
    breakLabel: 'LUNCH',
    breakType: 'MEAL_INTERVAL',
  },
  {
    key: 'MIDDLE_EAST_SUN_THU',
    label: 'Gulf Sun–Thu (SUN–THU × 7 Periods + Prayer)',
    days: ['SUN', 'MON', 'TUE', 'WED', 'THU'],
    periods: 7,
    duration: 50,
    morningStart: '08:00',
    breakAfter: 4,
    breakLabel: 'PRAYER',
    breakType: 'PRAYER_INTERVAL',
  },
  {
    key: 'INDIAN_AICTE_6X8',
    label: 'Indian University AICTE (MON–SAT × 8 Periods)',
    days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
    periods: 8,
    duration: 50,
    morningStart: '08:15',
    breakAfter: 5,
    breakLabel: 'LUNCH',
    breakType: 'MEAL_INTERVAL',
  },
  {
    key: 'DUAL_SHIFT_MORNING_EVENING',
    label: 'Extended / Dual-Shift (6 Days × 10 Periods)',
    days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
    periods: 10,
    duration: 45,
    morningStart: '07:30',
    breakAfter: 5,
    breakLabel: 'LUNCH',
    breakType: 'MEAL_INTERVAL',
  },
  {
    key: 'CUSTOM',
    label: 'Custom Institution Calendar (Up to 7×16)',
    days: ['MON', 'TUE', 'WED', 'THU', 'FRI'],
    periods: 7,
    duration: 50,
    morningStart: '09:00',
    breakAfter: 4,
    breakLabel: 'LUNCH',
    breakType: 'MEAL_INTERVAL',
  },
];

const STEPS = [
  { id: 'college', title: '1. Select or Create College' },
  { id: 'calendar', title: '2. Dynamic TimeGrid' },
  { id: 'bootstrap', title: '3. Campus, Rooms & CBCS' },
  { id: 'readiness', title: '4. Readiness & Pre-Flight' },
  { id: 'verify', title: '5. Solve & Provenance' },
] as const;

type StepId = (typeof STEPS)[number]['id'];

function buildStarterBootstrap(shortName: string): InstitutionBootstrapPayload {
  const prefix = shortName.replace(/[^A-Z0-9]/gi, '').toUpperCase().slice(0, 6) || 'COLL';
  return {
    department_code: 'CSE',
    department_name: 'Computer Science & Engineering',
    branch_code: 'CSE',
    branch_name: 'B.Tech Computer Science',
    academic_year: 2026,
    semester: 1,
    academic_label: '2026-27 Odd',
    campus_code: `${prefix}-MAIN`,
    campus_name: `${shortName} Main Campus`,
    building_code: 'BLK-A',
    building_name: 'Academic Block A',
    rooms: [
      { code: `${prefix}-101`, room_type: 'classroom', capacity: 70, block: 'BLK-A', equipment_tags: ['PROJECTOR'], allowed_shift_codes: ['REGULAR'] },
      { code: `${prefix}-102`, room_type: 'classroom', capacity: 70, block: 'BLK-A', equipment_tags: ['PROJECTOR'], allowed_shift_codes: ['REGULAR'] },
      { code: `${prefix}-LAB1`, room_type: 'computer_lab', capacity: 35, block: 'BLK-A', equipment_tags: ['FPGA', 'LAB'], allowed_shift_codes: ['REGULAR'] },
    ],
    faculty: [
      { employee_id: `${prefix}-F1`, name: 'Prof. Aarav Nair', max_hours_per_week: 20, max_daily_classes: 5 },
      { employee_id: `${prefix}-F2`, name: 'Prof. Diya Sharma', max_hours_per_week: 20, max_daily_classes: 5 },
      { employee_id: `${prefix}-F3`, name: 'Prof. Kabir Verma', max_hours_per_week: 20, max_daily_classes: 5 },
    ],
    subjects: [
      { code: 'CS201', full_name: 'Algorithms & Data Structures', lecture_hours: 3, slot_type: 'L', delivery_modality: 'THEORY' },
      { code: 'CS301L', full_name: 'FPGA Systems Laboratory', lecture_hours: 0, lab_hours: 2, is_lab: true, slot_type: 'P', delivery_modality: 'LABORATORY', required_equipment_tags: ['FPGA'], lab_batch_required: true },
      { code: 'PE301', full_name: 'Cloud Economics', lecture_hours: 2, slot_type: 'L', delivery_modality: 'THEORY' },
      { code: 'PE302', full_name: 'Edge Robotics', lecture_hours: 2, slot_type: 'L', delivery_modality: 'THEORY' },
    ],
    sections: [
      {
        year_level: 3,
        label: 'A',
        name: `${prefix}-CSE-A`,
        strength: 60,
        shift_code: 'REGULAR',
        batches: [
          { batch_name: 'B1', student_count: 30 },
          { batch_name: 'B2', student_count: 30 },
        ],
      },
      {
        year_level: 3,
        label: 'B',
        name: `${prefix}-CSE-B`,
        strength: 60,
        shift_code: 'REGULAR',
        batches: [
          { batch_name: 'B1', student_count: 30 },
          { batch_name: 'B2', student_count: 30 },
        ],
      },
    ],
    elective_baskets: [
      {
        code: 'CBCS-PE1',
        name: 'Professional Elective I',
        year_level: 3,
        slots_per_week: 2,
        subject_codes: ['PE301', 'PE302'],
      },
    ],
    assignments: [
      { section_name: `${prefix}-CSE-A`, subject_code: 'CS201', lecture_slots: 3, lecture_faculty_emp_id: `${prefix}-F1` },
      { section_name: `${prefix}-CSE-A`, subject_code: 'CS301L', lab_slots: 2, lab_faculty_emp_id: `${prefix}-F3` },
      { section_name: `${prefix}-CSE-A`, subject_code: 'PE301', lecture_slots: 2, lecture_faculty_emp_id: `${prefix}-F2` },
      { section_name: `${prefix}-CSE-B`, subject_code: 'PE302', lecture_slots: 2, lecture_faculty_emp_id: `${prefix}-F1` },
    ],
  };
}

export function InstitutionOnboardingWizard() {
  const [step, setStep] = useState<StepId>('college');
  const [institutions, setInstitutions] = useState<InstitutionSummary[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  // New Institution form
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [creating, setCreating] = useState(false);
  const [nameInput, setNameInput] = useState('');
  const [shortInput, setShortInput] = useState('');
  const [domainInput, setDomainInput] = useState('');
  const [presetKey, setPresetKey] = useState<TimeGridPresetKey>('INTERNATIONAL_5X7_MWF');
  const [workingDays, setWorkingDays] = useState<string[]>(['MON', 'TUE', 'WED', 'THU', 'FRI']);
  const [dailyPeriods, setDailyPeriods] = useState<number>(7);
  const [periodDuration, setPeriodDuration] = useState<number>(50);
  const [morningStart, setMorningStart] = useState<string>('09:00');
  const [breakAfter, setBreakAfter] = useState<number>(4);

  // Bootstrap state
  const [bootstrapping, setBootstrapping] = useState(false);
  const [bootstrapJson, setBootstrapJson] = useState<string>('');
  const [bootstrapResult, setBootstrapResult] = useState<Record<string, number> | null>(null);

  // Readiness state
  const [readiness, setReadiness] = useState<InstitutionReadinessReport | null>(null);
  const [loadingReadiness, setLoadingReadiness] = useState(false);

  // Certificate verifier state
  const [certVersionId, setCertVersionId] = useState<string>('1');
  const [certificate, setCertificate] = useState<ScheduleCertificateResponse | null>(null);
  const [loadingCert, setLoadingCert] = useState(false);
  const [copiedSha, setCopiedSha] = useState(false);

  const selectedInstitution = useMemo(
    () => institutions.find((item) => item.id === selectedId) ?? null,
    [institutions, selectedId],
  );

  const loadInstitutions = useCallback(async (preferredId?: number) => {
    setLoadingList(true);
    setErrorMsg(null);
    try {
      const res = await institutionsApi.list();
      const rows = Array.isArray(res.data) ? res.data : [];
      setInstitutions(rows);
      if (rows.length > 0) {
        const nextId = preferredId && rows.some((r) => r.id === preferredId) ? preferredId : rows[0].id;
        setSelectedId((prev) => (prev && rows.some((r) => r.id === prev) && !preferredId ? prev : nextId));
      }
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Failed to load institutions. Sign in first or verify backend availability.'));
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    void loadInstitutions();
  }, [loadInstitutions]);

  useEffect(() => {
    if (selectedInstitution) {
      setBootstrapJson(JSON.stringify(buildStarterBootstrap(selectedInstitution.short_name), null, 2));
    }
  }, [selectedInstitution]);

  const loadReadiness = useCallback(async (instId: number) => {
    setLoadingReadiness(true);
    setErrorMsg(null);
    try {
      const res = await institutionsApi.getReadiness(instId);
      setReadiness(res.data);
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Failed to evaluate institution readiness.'));
    } finally {
      setLoadingReadiness(false);
    }
  }, []);

  useEffect(() => {
    if (selectedId && step === 'readiness') {
      void loadReadiness(selectedId);
    }
  }, [selectedId, step, loadReadiness]);

  const applyPresetTemplate = (nextKey: TimeGridPresetKey) => {
    setPresetKey(nextKey);
    const meta = PRESET_OPTIONS.find((p) => p.key === nextKey);
    if (!meta) return;
    setWorkingDays([...meta.days]);
    setDailyPeriods(meta.periods);
    setPeriodDuration(meta.duration);
    setMorningStart(meta.morningStart);
    setBreakAfter(meta.breakAfter);
  };

  const toggleDay = (day: string) => {
    setWorkingDays((prev) => {
      if (prev.includes(day)) {
        return prev.length > 1 ? prev.filter((d) => d !== day) : prev;
      }
      return ALL_WEEKDAYS.filter((wd) => wd === day || prev.includes(wd));
    });
  };

  const handleCreateInstitution = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nameInput.trim() || !shortInput.trim() || creating) return;
    setCreating(true);
    setErrorMsg(null);
    setStatusMsg(null);
    const presetMeta = PRESET_OPTIONS.find((p) => p.key === presetKey) ?? PRESET_OPTIONS[0];
    try {
      const res = await institutionsApi.create({
        name: nameInput.trim(),
        short_name: shortInput.trim().toUpperCase(),
        domain: domainInput.trim() || undefined,
        preset_key: presetKey,
        working_days: workingDays,
        daily_periods: dailyPeriods,
        period_duration_minutes: periodDuration,
        morning_start: morningStart,
        breaks: [
          {
            label: presetMeta.breakLabel,
            interval_type: presetMeta.breakType,
            after_period: Math.min(Math.max(1, breakAfter), Math.max(1, dailyPeriods - 1)),
            duration_minutes: 45,
          },
        ],
        seed_default_constraints: true,
      });
      const createdId = res.data.institution.id;
      setStatusMsg(
        `Created ${res.data.institution.short_name} with ${res.data.timegrid?.teaching_slots_created ?? dailyPeriods * workingDays.length} dynamic slots.`,
      );
      setShowCreateForm(false);
      setNameInput('');
      setShortInput('');
      setDomainInput('');
      await loadInstitutions(createdId);
      setSelectedId(createdId);
      setStep('calendar');
    } catch (err) {
      setErrorMsg(formatApiError(err, 'Unable to create institution. SUPER_ADMIN role is required.'));
    } finally {
      setCreating(false);
    }
  };

  const handleRunBootstrap = async () => {
    if (!selectedId || bootstrapping) return;
    setBootstrapping(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const parsed = JSON.parse(bootstrapJson) as InstitutionBootstrapPayload;
      const res = await institutionsApi.bootstrap(selectedId, parsed);
      setBootstrapResult(res.data.counts || {});
      setStatusMsg(`Bootstrapped campus, rooms, faculty, sections, and CBCS baskets for institution #${selectedId}.`);
      await loadReadiness(selectedId);
      setStep('readiness');
    } catch (err) {
      setErrorMsg(
        err instanceof SyntaxError
          ? `Invalid JSON payload: ${err.message}`
          : formatApiError(err, 'Failed to bootstrap institution curriculum and infrastructure.'),
      );
    } finally {
      setBootstrapping(false);
    }
  };

  const handleVerifyCertificate = async () => {
    if (!selectedId || loadingCert) return;
    const vid = Number(certVersionId);
    if (!Number.isInteger(vid) || vid < 1) {
      setErrorMsg('Enter a valid positive integer Version ID.');
      return;
    }
    setLoadingCert(true);
    setErrorMsg(null);
    try {
      const res = await institutionsApi.getCertificate(selectedId, vid);
      setCertificate(res.data);
    } catch (err) {
      setCertificate(null);
      setErrorMsg(formatApiError(err, 'Unable to verify certificate for that version ID.'));
    } finally {
      setLoadingCert(false);
    }
  };

  const handleCopySha = async () => {
    if (!certificate?.certificate_sha256) return;
    try {
      await navigator.clipboard.writeText(certificate.certificate_sha256);
      setCopiedSha(true);
      setTimeout(() => setCopiedSha(false), 2000);
    } catch {
      // Clipboard may be unavailable in headless tests
    }
  };

  return (
    <div className="space-y-6 w-full max-w-6xl mx-auto">
      {/* Header */}
      <header className="bg-card border border-border rounded-2xl p-5 shadow-xs flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-primary/10 text-primary text-[11px] font-bold mb-1.5">
            <Building2 className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Multi-College Self-Service SaaS Console</span>
          </div>
          <h1 className="text-xl font-bold tracking-tight text-foreground">
            Institution Onboarding &amp; Readiness Gate
          </h1>
          <p className="text-xs text-muted-foreground mt-1 max-w-2xl">
            Provision independent colleges with arbitrary 7×16 operating calendars, bootstrap hardware-tagged venues and CBCS elective baskets, and pass the 5-dimension pre-flight gate before solving.
          </p>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => void loadInstitutions(selectedId ?? undefined)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-border bg-background text-xs font-semibold text-foreground hover:bg-muted transition-colors cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loadingList ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => {
              setStep('college');
              setShowCreateForm((prev) => !prev);
            }}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold hover:opacity-95 transition-opacity cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" aria-hidden="true" />
            Provision New College
          </button>
        </div>
      </header>

      {/* Stepper Navigation */}
      <nav aria-label="Onboarding steps" className="bg-card border border-border rounded-2xl p-2 shadow-xs">
        <div role="tablist" className="grid grid-cols-2 sm:grid-cols-5 gap-1.5">
          {STEPS.map((s) => {
            const active = step === s.id;
            return (
              <button
                key={s.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setStep(s.id)}
                className={`px-3 py-2 rounded-xl text-left text-xs font-bold transition-colors cursor-pointer ${
                  active
                    ? 'bg-primary text-primary-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground hover:bg-muted/70'
                }`}
              >
                {s.title}
              </button>
            );
          })}
        </div>
      </nav>

      {/* Alerts */}
      {errorMsg && (
        <div role="alert" className="p-3.5 rounded-xl border border-destructive/40 bg-destructive/10 text-destructive text-xs font-semibold flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{errorMsg}</span>
        </div>
      )}
      {statusMsg && (
        <div role="status" className="p-3.5 rounded-xl border border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 text-xs font-semibold flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" aria-hidden="true" />
          <span>{statusMsg}</span>
        </div>
      )}

      {/* STEP 1: SELECT / CREATE COLLEGE */}
      {step === 'college' && (
        <section className="space-y-4">
          {showCreateForm && (
            <form
              onSubmit={handleCreateInstitution}
              className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4"
            >
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-bold text-foreground">Create New Tenant Institution (SUPER_ADMIN)</h2>
                <button
                  type="button"
                  onClick={() => setShowCreateForm(false)}
                  className="text-xs text-muted-foreground hover:text-foreground cursor-pointer"
                >
                  Cancel
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                <div>
                  <label htmlFor="inst-name" className="block font-semibold text-foreground mb-1">
                    Institution Full Name
                  </label>
                  <input
                    id="inst-name"
                    type="text"
                    required
                    placeholder="Bharat Engineering College"
                    value={nameInput}
                    onChange={(e) => setNameInput(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background text-foreground"
                  />
                </div>
                <div>
                  <label htmlFor="inst-short" className="block font-semibold text-foreground mb-1">
                    Short Code
                  </label>
                  <input
                    id="inst-short"
                    type="text"
                    required
                    placeholder="BHARAT-ENG"
                    value={shortInput}
                    onChange={(e) => setShortInput(e.target.value.toUpperCase())}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background font-mono text-foreground"
                  />
                </div>
                <div>
                  <label htmlFor="inst-domain" className="block font-semibold text-foreground mb-1">
                    Institution Domain (optional)
                  </label>
                  <input
                    id="inst-domain"
                    type="text"
                    placeholder="bharat.edu"
                    value={domainInput}
                    onChange={(e) => setDomainInput(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background text-foreground"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
                <div className="md:col-span-2">
                  <label htmlFor="inst-preset" className="block font-semibold text-foreground mb-1">
                    TimeGrid Calendar Preset
                  </label>
                  <select
                    id="inst-preset"
                    value={presetKey}
                    onChange={(e) => applyPresetTemplate(e.target.value as TimeGridPresetKey)}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background text-foreground"
                  >
                    {PRESET_OPTIONS.map((p) => (
                      <option key={p.key} value={p.key}>
                        {p.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="inst-periods" className="block font-semibold text-foreground mb-1">
                    Daily Periods (4–16)
                  </label>
                  <input
                    id="inst-periods"
                    type="number"
                    min={4}
                    max={16}
                    value={dailyPeriods}
                    onChange={(e) => setDailyPeriods(Number(e.target.value) || 7)}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background text-foreground tabular-nums"
                  />
                </div>
                <div>
                  <label htmlFor="inst-duration" className="block font-semibold text-foreground mb-1">
                    Period Duration (min)
                  </label>
                  <input
                    id="inst-duration"
                    type="number"
                    min={25}
                    max={120}
                    value={periodDuration}
                    onChange={(e) => setPeriodDuration(Number(e.target.value) || 50)}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background text-foreground tabular-nums"
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-xs font-semibold text-muted-foreground mr-1">Operating Days:</span>
                  {ALL_WEEKDAYS.map((day) => {
                    const active = workingDays.includes(day);
                    return (
                      <button
                        key={day}
                        type="button"
                        aria-pressed={active}
                        onClick={() => toggleDay(day)}
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-bold border transition-colors cursor-pointer ${
                          active
                            ? 'bg-primary text-primary-foreground border-primary'
                            : 'bg-background text-muted-foreground border-border hover:text-foreground'
                        }`}
                      >
                        {day}
                      </button>
                    );
                  })}
                </div>

                <button
                  type="submit"
                  disabled={creating}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold hover:opacity-95 disabled:opacity-60 cursor-pointer"
                >
                  {creating && <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />}
                  Create &amp; Seed TimeGrid
                </button>
              </div>
            </form>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {loadingList ? (
              <div className="col-span-full bg-card border border-border rounded-2xl p-6 text-xs text-muted-foreground flex items-center gap-2">
                <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                Loading authorized institutions...
              </div>
            ) : institutions.length === 0 ? (
              <div className="col-span-full bg-card border border-border rounded-2xl p-6 text-xs text-muted-foreground">
                No institutions returned yet. Provision your first college or verify authentication.
              </div>
            ) : (
              institutions.map((inst) => {
                const isSelected = inst.id === selectedId;
                return (
                  <button
                    key={inst.id}
                    type="button"
                    onClick={() => setSelectedId(inst.id)}
                    className={`text-left p-4 rounded-2xl border transition-all cursor-pointer ${
                      isSelected
                        ? 'bg-primary/5 border-primary ring-2 ring-primary/20 shadow-xs'
                        : 'bg-card border-border hover:border-primary/50'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-1.5">
                      <span className="font-mono text-[11px] font-bold px-2 py-0.5 rounded-md bg-muted text-foreground">
                        {inst.short_name} · #{inst.id}
                      </span>
                      <span className="text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                        {inst.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </div>
                    <h3 className="text-sm font-bold text-foreground truncate">{inst.name}</h3>
                    <p className="text-xs text-muted-foreground mt-1 tabular-nums">
                      {inst.working_days.join('–')} · {inst.daily_periods} periods/day · {inst.period_duration_minutes}m from {inst.morning_start}
                    </p>
                  </button>
                );
              })
            )}
          </div>

          {selectedInstitution && (
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setStep('calendar')}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold cursor-pointer"
              >
                Continue to Calendar ({selectedInstitution.short_name})
                <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            </div>
          )}
        </section>
      )}

      {/* STEP 2: DYNAMIC TIMEGRID */}
      {step === 'calendar' && (
        <section className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-foreground flex items-center gap-2">
                <CalendarClock className="w-4 h-4 text-primary" aria-hidden="true" />
                Dynamic Calendar &amp; Period Grid
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Configure active shifts, lunch/prayer intervals, and variable day caps up to 7×16 without code changes.
              </p>
            </div>
            <Link
              href="/configure?tab=institution"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-border bg-background text-xs font-bold text-foreground hover:bg-muted"
            >
              Open Full Visual TimeGrid Editor
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </Link>
          </div>

          {selectedInstitution ? (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
              <div className="p-3.5 rounded-xl bg-muted/40 border border-border">
                <div className="text-muted-foreground font-semibold">Operating Weekdays</div>
                <div className="text-sm font-bold text-foreground mt-1">{selectedInstitution.working_days.join(', ')}</div>
              </div>
              <div className="p-3.5 rounded-xl bg-muted/40 border border-border">
                <div className="text-muted-foreground font-semibold">Weekly Capacity (Raw)</div>
                <div className="text-sm font-bold text-foreground mt-1 tabular-nums">
                  {selectedInstitution.working_days.length} days × {selectedInstitution.daily_periods} periods ={' '}
                  {selectedInstitution.working_days.length * selectedInstitution.daily_periods} slots
                </div>
              </div>
              <div className="p-3.5 rounded-xl bg-muted/40 border border-border">
                <div className="text-muted-foreground font-semibold">Start &amp; Slot Rhythm</div>
                <div className="text-sm font-bold text-foreground mt-1 tabular-nums">
                  {selectedInstitution.morning_start} · {selectedInstitution.period_duration_minutes} min/period
                </div>
              </div>
            </div>
          ) : null}

          <div className="flex justify-between pt-2">
            <button
              type="button"
              onClick={() => setStep('college')}
              className="px-3.5 py-2 rounded-xl border border-border text-xs font-semibold text-foreground cursor-pointer"
            >
              Back
            </button>
            <button
              type="button"
              onClick={() => setStep('bootstrap')}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold cursor-pointer"
            >
              Next: Bootstrap Campus &amp; Curriculum
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>
        </section>
      )}

      {/* STEP 3: BOOTSTRAP INFRASTRUCTURE & CBCS */}
      {step === 'bootstrap' && (
        <section className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-foreground flex items-center gap-2">
                <Database className="w-4 h-4 text-primary" aria-hidden="true" />
                Structured Bootstrap &amp; CBCS Mapping
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Provision campuses, hardware-tagged venues, sub-batched sections (`B1/B2`), and CBCS parallel elective baskets in one atomic call, or use CSV/Excel smart imports.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Link
                href="/configure?tab=imports"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-border text-xs font-semibold text-foreground hover:bg-muted"
              >
                <FileSpreadsheet className="w-3.5 h-3.5" aria-hidden="true" />
                CSV Bulk Tools
              </Link>
              <Link
                href="/constraints"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-border text-xs font-semibold text-foreground hover:bg-muted"
              >
                <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
                Custom Rules (7×16)
              </Link>
            </div>
          </div>

          <div>
            <label htmlFor="bootstrap-json" className="block text-xs font-semibold text-foreground mb-1.5">
              Starter Institution Provisioning Payload (JSON)
            </label>
            <textarea
              id="bootstrap-json"
              rows={12}
              value={bootstrapJson}
              onChange={(e) => setBootstrapJson(e.target.value)}
              className="w-full p-3 rounded-xl border border-border bg-background text-foreground font-mono text-[11px] leading-relaxed"
            />
          </div>

          {bootstrapResult && (
            <div className="p-3 rounded-xl bg-muted/50 border border-border text-xs text-foreground flex flex-wrap gap-3 tabular-nums">
              {Object.entries(bootstrapResult).map(([k, v]) => (
                <span key={k} className="font-semibold">
                  {k}: <strong className="text-primary">{v}</strong>
                </span>
              ))}
            </div>
          )}

          <div className="flex items-center justify-between pt-2">
            <button
              type="button"
              onClick={() => setStep('calendar')}
              className="px-3.5 py-2 rounded-xl border border-border text-xs font-semibold text-foreground cursor-pointer"
            >
              Back
            </button>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={!selectedId || bootstrapping}
                onClick={handleRunBootstrap}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold disabled:opacity-60 cursor-pointer"
              >
                {bootstrapping && <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />}
                Apply Starter Bootstrap &amp; Run Readiness
              </button>
              <button
                type="button"
                onClick={() => setStep('readiness')}
                className="px-3.5 py-2 rounded-xl border border-border text-xs font-semibold text-foreground cursor-pointer"
              >
                Skip to Readiness
              </button>
            </div>
          </div>
        </section>
      )}

      {/* STEP 4: 5-DIMENSION READINESS & PRE-FLIGHT */}
      {step === 'readiness' && (
        <section className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-foreground">
                5-Dimension Readiness Score &amp; Mathematical Pre-Flight Gate
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Validates Pigeonhole capacities, equipment tags, CBCS baskets, and Bron-Kerbosch conflict bounds (`omega(G)`) prior to CP-SAT execution.
              </p>
            </div>
            <button
              type="button"
              disabled={!selectedId || loadingReadiness}
              onClick={() => selectedId && void loadReadiness(selectedId)}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-border bg-background text-xs font-bold text-foreground hover:bg-muted cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loadingReadiness ? 'animate-spin' : ''}`} aria-hidden="true" />
              Re-Evaluate Readiness
            </button>
          </div>

          {readiness ? (
            <div className="space-y-4">
              <div className="p-4 rounded-2xl border border-border bg-muted/30 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div>
                  <div className="text-xs font-semibold text-muted-foreground">
                    {readiness.institution_name} ({readiness.short_name})
                  </div>
                  <div className="text-2xl font-black text-foreground tabular-nums mt-0.5">
                    {readiness.readiness_score} / {readiness.max_score}
                  </div>
                </div>
                <span
                  className={`px-3 py-1 rounded-full text-xs font-black tracking-wide border ${
                    readiness.gate_status === 'READY'
                      ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/40'
                      : readiness.gate_status === 'BLOCKED_UNSAT'
                        ? 'bg-destructive/15 text-destructive border-destructive/40'
                        : 'bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/40'
                  }`}
                >
                  {readiness.gate_status}
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {readiness.dimensions.map((dim) => {
                  const pct = dim.max_score > 0 ? Math.round((dim.score / dim.max_score) * 100) : 0;
                  return (
                    <div key={dim.key} className="p-3.5 rounded-xl border border-border bg-background space-y-1.5">
                      <div className="flex items-center justify-between text-xs font-bold">
                        <span className="text-foreground">{dim.label}</span>
                        <span className="tabular-nums text-foreground">
                          {dim.score}/{dim.max_score}
                        </span>
                      </div>
                      <div className="h-2 rounded-full bg-muted overflow-hidden">
                        <div
                          className={`h-full transition-all ${
                            dim.status === 'PASS' ? 'bg-emerald-500' : dim.status === 'BLOCKED' ? 'bg-destructive' : 'bg-amber-500'
                          }`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                      <div className="text-[11px] text-muted-foreground tabular-nums">{dim.detail}</div>
                    </div>
                  );
                })}
              </div>

              {readiness.blockers.length > 0 && (
                <div className="p-3.5 rounded-xl border border-destructive/30 bg-destructive/10 space-y-1.5">
                  <div className="text-xs font-bold text-destructive">Pre-Flight Blockers Detected</div>
                  <ul className="list-disc list-inside text-xs text-destructive space-y-0.5">
                    {readiness.blockers.map((blocker, idx) => (
                      <li key={idx}>{blocker}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          ) : (
            <div className="text-xs text-muted-foreground">Select an institution and run readiness evaluation.</div>
          )}

          <div className="flex justify-between pt-2">
            <button
              type="button"
              onClick={() => setStep('bootstrap')}
              className="px-3.5 py-2 rounded-xl border border-border text-xs font-semibold text-foreground cursor-pointer"
            >
              Back
            </button>
            <button
              type="button"
              onClick={() => setStep('verify')}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold cursor-pointer"
            >
              Continue to Solve &amp; Certificate
              <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>
        </section>
      )}

      {/* STEP 5: SOLVE, EXPORT & CRYPTOGRAPHIC PROVENANCE */}
      {step === 'verify' && (
        <section className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-foreground flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-primary" aria-hidden="true" />
                Generate Schedule &amp; Inspect Provenance Certificate
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Launch OR-Tools CP-SAT generation, inspect the dynamic timetable matrix, or cryptographically verify a version&apos;s zero-clash SHA-256 certificate.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Link href="/ai-scheduler" className="px-3 py-1.5 rounded-xl bg-primary text-primary-foreground text-xs font-bold">
                Launch Solver
              </Link>
              <Link href="/schedule" className="px-3 py-1.5 rounded-xl border border-border text-xs font-semibold text-foreground hover:bg-muted">
                Schedule Workbench
              </Link>
              <Link href="/export" className="px-3 py-1.5 rounded-xl border border-border text-xs font-semibold text-foreground hover:bg-muted">
                Exports &amp; Feeds
              </Link>
            </div>
          </div>

          <div className="p-4 rounded-2xl border border-border bg-muted/20 space-y-3">
            <div className="flex flex-wrap items-end gap-2">
              <div>
                <label htmlFor="cert-version-id" className="block text-xs font-semibold text-foreground mb-1">
                  Timetable Version ID
                </label>
                <input
                  id="cert-version-id"
                  type="number"
                  min={1}
                  value={certVersionId}
                  onChange={(e) => setCertVersionId(e.target.value)}
                  className="w-32 px-3 py-2 rounded-xl border border-border bg-background text-xs font-mono text-foreground tabular-nums"
                />
              </div>
              <button
                type="button"
                disabled={!selectedId || loadingCert}
                onClick={handleVerifyCertificate}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold disabled:opacity-60 cursor-pointer"
              >
                {loadingCert && <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />}
                Verify Integrity Certificate
              </button>
            </div>

            {certificate && (
              <div className="p-4 rounded-xl border border-border bg-background space-y-2.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-bold text-foreground">
                    {certificate.institution_name} ({certificate.short_name}) · {certificate.version_label}
                  </div>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-[11px] font-black border ${
                      certificate.is_verified_conflict_free
                        ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/40'
                        : 'bg-destructive/15 text-destructive border-destructive/40'
                    }`}
                  >
                    {certificate.is_verified_conflict_free ? 'VERIFIED ZERO-CLASH' : `${certificate.hard_violations} HARD VIOLATIONS`}
                  </span>
                </div>

                <div className="text-muted-foreground tabular-nums">
                  Calendar: <strong className="text-foreground">{certificate.operating_days.join('–')}</strong> ·{' '}
                  {certificate.max_period} periods/day · {certificate.entries_count} scheduled rows · Hard clashes:{' '}
                  <strong className="text-foreground">{certificate.hard_violations}</strong>
                </div>

                <div className="flex items-center justify-between gap-2 p-2.5 rounded-lg bg-muted/50 border border-border">
                  <code className="font-mono text-[11px] text-foreground break-all">{certificate.certificate_sha256}</code>
                  <button
                    type="button"
                    onClick={handleCopySha}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-border bg-card text-[11px] font-semibold text-foreground shrink-0 cursor-pointer"
                  >
                    {copiedSha ? <Check className="w-3 h-3 text-emerald-500" aria-hidden="true" /> : <Copy className="w-3 h-3" aria-hidden="true" />}
                    {copiedSha ? 'Copied' : 'Copy SHA'}
                  </button>
                </div>
              </div>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
