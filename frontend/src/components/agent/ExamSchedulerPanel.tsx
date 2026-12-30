'use client';
import { authenticatedFetch } from '@/lib/auth';

import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Calendar,
  Play,
  RefreshCw,
  SearchCheck,
  AlertTriangle,
  Search,
  LayoutGrid,
  List,
  History,
  Database,
  Upload,
  X,
  CheckCircle2,
  Plus,
  Clock,
  Pencil,
} from 'lucide-react';
import { EntitySelect } from './StudioUI';
import { StudioReportPackage } from './StudioReportPackage';
import { StudioResultsTable, type ResultColumn } from './StudioResultsTable';
import { getApiBaseUrl } from '@/lib/api';
import { formatInstitutionDate } from '@/lib/dateUtils';
import { getSavedState, saveState } from '@/lib/persistence';
import { buildExamCohortOptions, examCohortTargets } from './examCohortOptions';

type Section = { id: number; name: string; year_level: number | null; student_count: number | null; branch_id?: number | null; branch_code?: string | null; branch_name?: string | null };
type Subject = { code: string; full_name: string; is_lab: boolean; lab_hours?: number };
type Hall = { code: string; room_type: string | null; total_capacity: number; exam_capacity_50: number };
type Faculty = { id: number; name: string; designation: string | null };
type BranchOption = { code: string; name: string };
type SessionTimeOverride = {
  scope: 'BRANCH' | 'SECTION';
  target: string;
  morning_start: string;
  morning_end: string;
  afternoon_start: string;
  afternoon_end: string;
};
type Overview = {
  sections: Section[];
  branches?: BranchOption[];
  subjects: Subject[];
  theory_subjects: Subject[];
  practical_subjects: Subject[];
  exam_halls: Hall[];
  invigilator_pool: Faculty[];
  total_students?: number | null;
  sections_missing_strength?: number;
  rooms_missing_capacity?: number;
  rooms_missing_type?: number;
};
type Allocation = {
  room: string;
  students_allocated: number;
  exam_capacity: number;
  invigilator: string;
  room_type: string;
  batch?: number;
  student_seats?: { student_id: string; name: string; seat: string }[];
};
type Exam = {
  date: string;
  session: string;
  time_window: string;
  start_minutes?: number;
  end_minutes?: number;
  timing_source?: 'DEFAULT' | 'BRANCH' | 'SECTION';
  branch_code?: string | null;
  section: string;
  subject: string;
  subject_name: string;
  component: string;
  registered_students: number;
  allocated_rooms: string[];
  invigilators: string[];
  course_teachers: string[];
  examiner?: string;
  room_allocations: Allocation[];
};
type ExamResult = {
  status: string;
  requested_papers: number;
  total_exams_scheduled: number;
  scheduled_exams: Exam[];
  execution_time_ms: number;
  diagnostics: string[];
  audit_report: { is_valid: boolean; hard_violations: number; violations: string[] };
};
type PaperCheck = {
  section: string;
  subject: string;
  component: string;
  registered_students: number;
  suitable_rooms: number;
  available_seats: number;
  seat_shortfall: number;
  approved_examiner_count?: number | null;
};
type Preflight = { papers: PaperCheck[]; available_days: number; shortages: string[]; sections_without_papers: string[] };
type Job = { status: string; job_id?: string; error?: string; result?: ExamResult };
type ExamRun = {
  id: number;
  job_id?: string;
  status: string;
  started_at?: string | null;
  completed_at?: string | null;
  config: Record<string, unknown>;
  error_message?: string | null;
  has_result: boolean;
};
type View = 'Master schedule' | 'By section' | 'Seating plan' | 'Invigilation' | 'Validation' | 'Student tickets';
type SubTab = 'plan' | 'runs' | 'directory';
type DirTab = 'Sections' | 'Courses' | 'Exam halls' | 'Faculty';

const timingSourceLabel = (source?: string) =>
  source === 'SECTION' ? 'Section rule' : source === 'BRANCH' ? 'Branch rule' : 'Default';

const views: View[] = ['Master schedule', 'By section', 'Seating plan', 'Invigilation', 'Validation'];
const examColumns: ResultColumn<Exam>[] = [
  { key: 'date', label: 'Date', value: (e) => e.date },
  { key: 'time', label: 'Time', value: (e) => e.time_window },
  { key: 'timing_source', label: 'Timing', value: (e) => timingSourceLabel(e.timing_source) },
  { key: 'session', label: 'Session', value: (e) => e.session, sortValue: (e) => (e.session === 'MORNING' ? 0 : 1) },
  { key: 'section', label: 'Section', value: (e) => e.section },
  { key: 'subject', label: 'Paper', value: (e) => `${e.subject} — ${e.subject_name || ''}` },
  { key: 'component', label: 'Component', value: (e) => e.component || 'THEORY' },
  { key: 'students', label: 'Students', value: (e) => e.registered_students },
  { key: 'rooms', label: 'Rooms', value: (e) => e.allocated_rooms.join('; ') },
  { key: 'invigilators', label: 'Invigilators', value: (e) => e.invigilators.join('; ') },
  { key: 'teachers', label: 'Course faculty', value: (e) => (e.course_teachers || []).join('; ') },
  { key: 'examiner', label: 'Practical examiner', value: (e) => e.examiner || '' },
];

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await authenticatedFetch(url, init);
  const data = await res.json();
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed. Check your selections and retry.');
  return data as T;
}

const minuteOf = (value: string) => {
  const [hours, minutes] = value.split(':').map(Number);
  return hours * 60 + minutes;
};

const readJsonList = (key: string): string[] => {
  try {
    const raw = getSavedState<string>(key, undefined, '[]');
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
};

const isValidTimeStep = (value: string) => /^\d{2}:\d{2}$/.test(value) && minuteOf(value) % 15 === 0;

const parseOverrides = (raw: unknown): SessionTimeOverride[] => {
  if (!Array.isArray(raw)) return [];
  return raw.filter((item): item is SessionTimeOverride => {
    if (!item || typeof item !== 'object') return false;
    const r = item as Record<string, unknown>;
    return (
      (r.scope === 'BRANCH' || r.scope === 'SECTION') &&
      typeof r.target === 'string' &&
      r.target.trim().length > 0 &&
      typeof r.morning_start === 'string' &&
      typeof r.morning_end === 'string' &&
      typeof r.afternoon_start === 'string' &&
      typeof r.afternoon_end === 'string'
    );
  });
};

const readJsonOverrides = (key: string): SessionTimeOverride[] => {
  try {
    return parseOverrides(JSON.parse(getSavedState<string>(key, undefined, '[]')));
  } catch {
    return [];
  }
};

const validateOverrideWindow = (
  rule: Pick<SessionTimeOverride, 'morning_start' | 'morning_end' | 'afternoon_start' | 'afternoon_end'>,
  mode: string,
  practicalMinutes: number
): string | null => {
  const vals = [rule.morning_start, rule.morning_end, rule.afternoon_start, rule.afternoon_end];
  if (!vals.every(isValidTimeStep)) return 'Use valid times on 15-minute increments.';
  if (!(rule.morning_start < rule.morning_end && rule.morning_end <= rule.afternoon_start && rule.afternoon_start < rule.afternoon_end)) {
    return 'Morning must end before afternoon starts.';
  }
  if (
    mode !== 'THEORY' &&
    (practicalMinutes < 1 ||
      practicalMinutes > 180 ||
      practicalMinutes > minuteOf(rule.morning_end) - minuteOf(rule.morning_start) ||
      practicalMinutes > minuteOf(rule.afternoon_end) - minuteOf(rule.afternoon_start))
  ) {
    return `Practical duration (${practicalMinutes} min) must fit inside both session windows.`;
  }
  return null;
};

export function ExamSchedulerPanel() {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [runs, setRuns] = useState<ExamRun[]>([]);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState('');

  const [subTab, setSubTabState] = useState<SubTab>(() => getSavedState<SubTab>('vfstr_exam_subtab', undefined, 'plan'));
  const setSubTab = (t: SubTab) => { setSubTabState(t); saveState('vfstr_exam_subtab', t); };

  const [examType, setExamTypeState] = useState(() => getSavedState<string>('vfstr_exam_type', undefined, 'MID_TERM_1'));
  const [mode, setModeState] = useState(() => getSavedState<string>('vfstr_exam_mode', undefined, 'THEORY'));
  const [start, setStartState] = useState(() => {
    const saved = getSavedState<string>('vfstr_exam_start', undefined, '');
    return /^\d{4}-\d{2}-\d{2}$/.test(saved) ? saved : formatInstitutionDate(new Date());
  });
  const [days, setDaysState] = useState(() => getSavedState<string>('vfstr_exam_days', undefined, '6'));
  const [papers, setPapersState] = useState(() => getSavedState<string>('vfstr_exam_papers', undefined, '0'));
  const [morningStart, setMorningStartState] = useState(() => getSavedState<string>('vfstr_exam_am_start', undefined, '09:30'));
  const [morningEnd, setMorningEndState] = useState(() => getSavedState<string>('vfstr_exam_am_end', undefined, '12:30'));
  const [afternoonStart, setAfternoonStartState] = useState(() => getSavedState<string>('vfstr_exam_pm_start', undefined, '13:30'));
  const [afternoonEnd, setAfternoonEndState] = useState(() => getSavedState<string>('vfstr_exam_pm_end', undefined, '16:30'));
  const [timeOverrides, setTimeOverridesState] = useState<SessionTimeOverride[]>(() => readJsonOverrides('vfstr_exam_time_overrides'));
  const [ovScope, setOvScope] = useState<'BRANCH' | 'SECTION'>('BRANCH');
  const [ovTarget, setOvTarget] = useState('');
  const [ovAmStart, setOvAmStart] = useState(() => getSavedState<string>('vfstr_exam_am_start', undefined, '09:30'));
  const [ovAmEnd, setOvAmEnd] = useState(() => getSavedState<string>('vfstr_exam_am_end', undefined, '12:30'));
  const [ovPmStart, setOvPmStart] = useState(() => getSavedState<string>('vfstr_exam_pm_start', undefined, '13:30'));
  const [ovPmEnd, setOvPmEnd] = useState(() => getSavedState<string>('vfstr_exam_pm_end', undefined, '16:30'));
  const [ovError, setOvError] = useState('');
  const [cohort, setCohortState] = useState(() => getSavedState<string>('vfstr_exam_cohort', undefined, 'ALL'));
  const [selected, setSelectedState] = useState<string[]>(() => readJsonList('vfstr_exam_selected_sections'));
  const [sectionQuery, setSectionQueryState] = useState(() => getSavedState<string>('vfstr_exam_section_q', undefined, ''));

  const [selectedSubjects, setSelectedSubjectsState] = useState<string[]>(() => readJsonList('vfstr_exam_selected_subjects'));
  const [paperQuery, setPaperQueryState] = useState(() => getSavedState<string>('vfstr_exam_paper_q', undefined, ''));
  const [paperSort, setPaperSortState] = useState<'code' | 'title'>(() => getSavedState<'code' | 'title'>('vfstr_exam_paper_sort', undefined, 'code'));

  const setExamType = (v: string) => { setExamTypeState(v); saveState('vfstr_exam_type', v); };
  const setMode = (v: string) => { setModeState(v); saveState('vfstr_exam_mode', v); };
  const setStart = (v: string) => { setStartState(v); saveState('vfstr_exam_start', v); };
  const setDays = (v: string) => { setDaysState(v); saveState('vfstr_exam_days', v); };
  const setPapers = (v: string) => { setPapersState(v); saveState('vfstr_exam_papers', v); };
  const setMorningStart = (v: string) => { setMorningStartState(v); saveState('vfstr_exam_am_start', v); };
  const setMorningEnd = (v: string) => { setMorningEndState(v); saveState('vfstr_exam_am_end', v); };
  const setAfternoonStart = (v: string) => { setAfternoonStartState(v); saveState('vfstr_exam_pm_start', v); };
  const setAfternoonEnd = (v: string) => { setAfternoonEndState(v); saveState('vfstr_exam_pm_end', v); };
  const setTimeOverrides = (next: SessionTimeOverride[] | ((prev: SessionTimeOverride[]) => SessionTimeOverride[])) => {
    setTimeOverridesState((prev) => {
      const value = typeof next === 'function' ? next(prev) : next;
      saveState('vfstr_exam_time_overrides', JSON.stringify(value));
      return value;
    });
  };
  const setCohort = (v: string) => { setCohortState(v); saveState('vfstr_exam_cohort', v); };
  const setSelected = (next: string[] | ((prev: string[]) => string[])) => {
    setSelectedState((prev) => {
      const value = typeof next === 'function' ? next(prev) : next;
      saveState('vfstr_exam_selected_sections', JSON.stringify(value));
      return value;
    });
  };
  const setSectionQuery = (v: string) => { setSectionQueryState(v); saveState('vfstr_exam_section_q', v); };
  const setSelectedSubjects = (next: string[] | ((prev: string[]) => string[])) => {
    setSelectedSubjectsState((prev) => {
      const value = typeof next === 'function' ? next(prev) : next;
      saveState('vfstr_exam_selected_subjects', JSON.stringify(value));
      return value;
    });
  };
  const setPaperQuery = (v: string) => { setPaperQueryState(v); saveState('vfstr_exam_paper_q', v); };
  const setPaperSort = (v: 'code' | 'title') => { setPaperSortState(v); saveState('vfstr_exam_paper_sort', v); };

  const [examInputs, setExamInputs] = useState<unknown>(null);
  const [inputFilename, setInputFilename] = useState('');
  const [batchSize, setBatchSizeState] = useState(() => getSavedState<string>('vfstr_exam_batch', undefined, '0'));
  const [practicalMinutes, setPracticalMinutesState] = useState(() => getSavedState<string>('vfstr_exam_prac_mins', undefined, '180'));
  const [excludedDates, setExcludedDatesState] = useState(() => getSavedState<string>('vfstr_exam_excluded', undefined, ''));
  const setBatchSize = (v: string) => { setBatchSizeState(v); saveState('vfstr_exam_batch', v); };
  const setPracticalMinutes = (v: string) => { setPracticalMinutesState(v); saveState('vfstr_exam_prac_mins', v); };
  const setExcludedDates = (v: string) => { setExcludedDatesState(v); saveState('vfstr_exam_excluded', v); };
  const [preflight, setPreflight] = useState<Preflight | null>(null);

  const [resultLabel, setResultLabel] = useState('');
  const [result, setResult] = useState<ExamResult | null>(null);
  const [view, setViewState] = useState<View>(() => getSavedState<View>('vfstr_exam_result_view', undefined, 'Master schedule'));
  const setView = (v: View) => { setViewState(v); saveState('vfstr_exam_result_view', v); };
  const [presentation, setPresentationState] = useState<'TABLE' | 'CALENDAR'>(() => getSavedState<'TABLE' | 'CALENDAR'>('vfstr_exam_pres', undefined, 'TABLE'));
  const setPresentation = (v: 'TABLE' | 'CALENDAR') => { setPresentationState(v); saveState('vfstr_exam_pres', v); };
  const [section, setSectionState] = useState(() => getSavedState<string>('vfstr_exam_res_section', undefined, 'ALL'));
  const [session, setSessionState] = useState(() => getSavedState<string>('vfstr_exam_res_session', undefined, 'ALL'));
  const setSection = (v: string) => { setSectionState(v); saveState('vfstr_exam_res_section', v); };
  const setSession = (v: string) => { setSessionState(v); saveState('vfstr_exam_res_session', v); };

  // Saved runs filters/sort/view (persisted)
  const [runsQuery, setRunsQueryState] = useState(() => getSavedState<string>('vfstr_exam_runs_q', undefined, ''));
  const setRunsQuery = (v: string) => { setRunsQueryState(v); saveState('vfstr_exam_runs_q', v); };
  const [runsStatus, setRunsStatusState] = useState<'ALL' | 'COMPLETED' | 'FAILED' | 'OTHER'>(() => getSavedState<'ALL' | 'COMPLETED' | 'FAILED' | 'OTHER'>('vfstr_exam_runs_status', undefined, 'ALL'));
  const [runsSort, setRunsSortState] = useState<'NEWEST' | 'OLDEST' | 'SECTIONS'>(() => getSavedState<'NEWEST' | 'OLDEST' | 'SECTIONS'>('vfstr_exam_runs_sort', undefined, 'NEWEST'));
  const [runsView, setRunsViewState] = useState<'table' | 'grid'>(() => getSavedState<'table' | 'grid'>('vfstr_exam_runs_view', undefined, 'table'));
  const setRunsStatus = (v: 'ALL' | 'COMPLETED' | 'FAILED' | 'OTHER') => { setRunsStatusState(v); saveState('vfstr_exam_runs_status', v); };
  const setRunsSort = (v: 'NEWEST' | 'OLDEST' | 'SECTIONS') => { setRunsSortState(v); saveState('vfstr_exam_runs_sort', v); };
  const setRunsView = (v: 'table' | 'grid') => { setRunsViewState(v); saveState('vfstr_exam_runs_view', v); };

  // Directory filters/view (persisted)
  const [metadata, setMetadataState] = useState<DirTab>(() => getSavedState<DirTab>('vfstr_exam_dir_tab', undefined, 'Sections'));
  const [dirView, setDirViewState] = useState<'table' | 'grid'>(() => getSavedState<'table' | 'grid'>('vfstr_exam_dir_view', undefined, 'table'));
  const [dirQuery, setDirQueryState] = useState(() => getSavedState<string>('vfstr_exam_dir_q', undefined, ''));
  const [dirSort, setDirSortState] = useState<'name' | 'metric'>(() => getSavedState<'name' | 'metric'>('vfstr_exam_dir_sort', undefined, 'name'));
  const setMetadata = (t: DirTab) => { setMetadataState(t); saveState('vfstr_exam_dir_tab', t); };
  const setDirView = (v: 'table' | 'grid') => { setDirViewState(v); saveState('vfstr_exam_dir_view', v); };
  const setDirQuery = (v: string) => { setDirQueryState(v); saveState('vfstr_exam_dir_q', v); };
  const setDirSort = (v: 'name' | 'metric') => { setDirSortState(v); saveState('vfstr_exam_dir_sort', v); };

  const mounted = useRef(true);
  const api = `${getApiBaseUrl()}/api/v1/agent`;

  const load = async () => {
    try {
      const [academic, history] = await Promise.all([
        fetchJson<Overview>(`${api}/exam/overview`),
        fetchJson<{ runs: ExamRun[] }>(`${api}/exam/runs`),
      ]);
      setOverview(academic);
      setRuns(history.runs);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load examination data');
    }
  };

  useEffect(() => {
    mounted.current = true;
    void load();
    return () => {
      mounted.current = false;
    };
  }, [api]); // eslint-disable-line react-hooks/exhaustive-deps

  const preset = mode === 'PRACTICAL' ? 'LAB' : mode === 'BOTH' ? 'COMBINED' : examType;
  const selectPreset = (v: string) => {
    setExamType(v === 'LAB' || v === 'COMBINED' ? 'END_SEM' : v);
    setMode(v === 'LAB' ? 'PRACTICAL' : v === 'COMBINED' ? 'BOTH' : 'THEORY');
    setSelectedSubjects([]);
  };

  const branchOptions = useMemo<BranchOption[]>(() => {
    if (overview?.branches && overview.branches.length > 0) return overview.branches;
    const map = new Map<string, string>();
    for (const s of overview?.sections || []) {
      const code = (s.branch_code || '').trim();
      if (code && !map.has(code)) map.set(code, (s.branch_name || code).trim());
    }
    return Array.from(map.entries())
      .map(([code, name]) => ({ code, name }))
      .sort((a, b) => a.code.localeCompare(b.code));
  }, [overview]);

  const overrideTargetOptions = useMemo(() => {
    if (ovScope === 'BRANCH') return branchOptions.map((b) => ({ value: b.code, label: b.name && b.name !== b.code ? `${b.code} — ${b.name}` : b.code }));
    return [...(overview?.sections || [])]
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))
      .map((s) => ({ value: s.name, label: s.branch_code ? `${s.name} (${s.branch_code})` : s.name }));
  }, [ovScope, branchOptions, overview]);

  const effectiveOvTarget = overrideTargetOptions.some((o) => o.value === ovTarget)
    ? ovTarget
    : overrideTargetOptions[0]?.value || '';

  const invalidOverride = useMemo(() => {
    const mins = Number(practicalMinutes);
    for (const rule of timeOverrides) {
      const err = validateOverrideWindow(rule, mode, mins);
      if (err) return `${rule.scope === 'BRANCH' ? 'Branch' : 'Section'} '${rule.target}': ${err}`;
    }
    return null;
  }, [timeOverrides, mode, practicalMinutes]);

  const saveOverride = () => {
    if (!effectiveOvTarget) {
      setOvError(ovScope === 'BRANCH' ? 'No branch metadata available. Choose Section instead.' : 'Select a section.');
      return;
    }
    const candidate: SessionTimeOverride = {
      scope: ovScope,
      target: effectiveOvTarget,
      morning_start: ovAmStart,
      morning_end: ovAmEnd,
      afternoon_start: ovPmStart,
      afternoon_end: ovPmEnd,
    };
    const err = validateOverrideWindow(candidate, mode, Number(practicalMinutes));
    if (err) {
      setOvError(err);
      return;
    }
    setOvError('');
    setTimeOverrides((prev) => {
      const idx = prev.findIndex((r) => r.scope === candidate.scope && r.target.toUpperCase() === candidate.target.toUpperCase());
      if (idx >= 0) {
        const copy = [...prev];
        copy[idx] = candidate;
        return copy;
      }
      if (prev.length >= 200) {
        setOvError('Up to 200 timing overrides are supported.');
        return prev;
      }
      return [...prev, candidate];
    });
    setPreflight(null);
  };

  const editOverride = (rule: SessionTimeOverride) => {
    setOvScope(rule.scope);
    setOvTarget(rule.target);
    setOvAmStart(rule.morning_start);
    setOvAmEnd(rule.morning_end);
    setOvPmStart(rule.afternoon_start);
    setOvPmEnd(rule.afternoon_end);
    setOvError('');
  };

  const removeOverride = (rule: SessionTimeOverride) => {
    setTimeOverrides((prev) => prev.filter((r) => !(r.scope === rule.scope && r.target.toUpperCase() === rule.target.toUpperCase())));
    setPreflight(null);
  };

  const cohortOptions = useMemo(() => buildExamCohortOptions(overview?.sections || []), [overview]);
  const targets = useMemo(() => examCohortTargets(overview?.sections || [], cohort, selected), [cohort, selected, overview]);
  const timeValues = [morningStart, morningEnd, afternoonStart, afternoonEnd];
  const timeValuesValid = timeValues.every((value) => /^\d{2}:\d{2}$/.test(value) && minuteOf(value) % 15 === 0);
  const timeWindowValid = timeValuesValid && morningStart < morningEnd && morningEnd <= afternoonStart && afternoonStart < afternoonEnd;
  const practicalDurationValid =
    mode === 'THEORY' ||
    (Number(practicalMinutes) >= 1 &&
      Number(practicalMinutes) <= 180 &&
      Number(practicalMinutes) <= minuteOf(morningEnd) - minuteOf(morningStart) &&
      Number(practicalMinutes) <= minuteOf(afternoonEnd) - minuteOf(afternoonStart));

  const availableSubjects = useMemo(
    () => (mode === 'THEORY' ? overview?.theory_subjects || [] : mode === 'PRACTICAL' ? overview?.practical_subjects || [] : overview?.subjects || []),
    [mode, overview]
  );

  const visibleSubjects = useMemo(() => {
    const q = paperQuery.trim().toLowerCase();
    return [...availableSubjects]
      .filter((s) => !q || `${s.code} ${s.full_name}`.toLowerCase().includes(q))
      .sort((a, b) => (paperSort === 'title' ? a.full_name.localeCompare(b.full_name) : a.code.localeCompare(b.code, undefined, { numeric: true })));
  }, [availableSubjects, paperQuery, paperSort]);

  const filteredRuns = useMemo(() => {
    const q = runsQuery.trim().toLowerCase();
    return [...runs]
      .filter((r) => {
        const st = String(r.status || '').toUpperCase();
        if (runsStatus === 'COMPLETED' && st !== 'SUCCESS' && st !== 'COMPLETED') return false;
        if (runsStatus === 'FAILED' && st !== 'FAILURE' && st !== 'FAILED') return false;
        if (runsStatus === 'OTHER' && ['SUCCESS', 'COMPLETED', 'FAILURE', 'FAILED'].includes(st)) return false;
        if (q) {
          const text = `${r.config.exam_type || ''} ${r.config.exam_mode || ''} ${r.status} ${r.error_message || ''} ${r.started_at || ''}`.toLowerCase();
          if (!text.includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) => {
        if (runsSort === 'OLDEST') return (a.started_at || '').localeCompare(b.started_at || '');
        if (runsSort === 'SECTIONS') {
          const sa = Array.isArray(a.config.target_sections) ? a.config.target_sections.length : 0;
          const sb = Array.isArray(b.config.target_sections) ? b.config.target_sections.length : 0;
          return sb - sa;
        }
        return (b.started_at || '').localeCompare(a.started_at || '');
      });
  }, [runs, runsQuery, runsStatus, runsSort]);

  const sectionOptions = [
    { value: 'ALL', label: 'All generated sections' },
    ...Array.from(new Set((result?.scheduled_exams || []).map((e) => e.section))).sort().map((s) => ({ value: s, label: s })),
  ];
  const filtered = (result?.scheduled_exams || []).filter(
    (e) => (session === 'ALL' || e.session === session) && (view !== 'By section' || section === 'ALL' || e.section === section)
  );
  const seating = filtered.flatMap((e) =>
    (e.room_allocations || []).map((r) => ({ ...r, date: e.date, session: e.session, section: e.section, subject: e.subject, component: e.component }))
  );
  const duties = seating.map((r) => ({ ...r, name: r.invigilator }));
  const tickets = seating.flatMap((r) => (r.student_seats || []).map((student) => ({ ...r, ...student })));
  const hasTickets = result?.scheduled_exams.some((e) => e.room_allocations.some((r) => r.student_seats?.length));

  async function importExamInputs(file?: File) {
    setExamInputs(null);
    setInputFilename('');
    setPreflight(null);
    setError('');
    if (!file) return;
    try {
      if (file.size > 5_000_000) throw new Error('Choose a JSON file under 5 MB.');
      const value: unknown = JSON.parse(await file.text());
      if (!value || typeof value !== 'object' || !('enrolments' in value) || !('seats' in value)) {
        throw new Error('Include enrolments and seats arrays.');
      }
      setExamInputs(value);
      setInputFilename(file.name);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not read exam records.');
    }
  }

  const requestOptions = {
    exam_type: examType,
    exam_mode: mode,
    start_date: start,
    num_days: Number(days),
    papers_per_section: Number(papers),
    max_exams_per_day: 1,
    spacing_factor: 0.5,
    target_sections: targets,
    selected_subjects: selectedSubjects.length ? selectedSubjects : undefined,
    excluded_dates: excludedDates.split(/[\s,]+/).filter(Boolean),
    exam_inputs: examInputs || undefined,
    practical_batch_size: Number(batchSize),
    practical_minutes: Number(practicalMinutes),
    morning_start: morningStart,
    morning_end: morningEnd,
    afternoon_start: afternoonStart,
    afternoon_end: afternoonEnd,
    session_time_overrides: timeOverrides.length ? timeOverrides : undefined,
  };

  const inspectPapers = async () => {
    setBusy(true);
    setError('');
    setPreflight(null);
    try {
      setPreflight(await fetchJson<Preflight>(`${api}/exam/preflight`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(requestOptions) }));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not check papers.');
    } finally {
      setBusy(false);
    }
  };

  const loadConfigFromRun = (run: ExamRun) => {
    const cfg = run.config || {};
    if (typeof cfg.exam_type === 'string') setExamType(cfg.exam_type);
    if (typeof cfg.exam_mode === 'string') setMode(cfg.exam_mode);
    if (typeof cfg.start_date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(cfg.start_date)) setStart(cfg.start_date);
    if (cfg.num_days !== undefined && cfg.num_days !== null) setDays(String(cfg.num_days));
    if (cfg.papers_per_section !== undefined && cfg.papers_per_section !== null) setPapers(String(cfg.papers_per_section));
    if (Array.isArray(cfg.target_sections) && cfg.target_sections.length > 0) {
      setCohort('CUSTOM');
      setSelected(cfg.target_sections.map((s) => String(s)));
    }
    if (Array.isArray(cfg.excluded_dates)) setExcludedDates(cfg.excluded_dates.map((d) => String(d)).join(', '));
    if (Array.isArray(cfg.selected_subjects)) setSelectedSubjects(cfg.selected_subjects.map((s) => String(s)));
    if (cfg.practical_batch_size !== undefined) setBatchSize(String(cfg.practical_batch_size));
    if (cfg.practical_minutes !== undefined) setPracticalMinutes(String(cfg.practical_minutes));
    if (typeof cfg.morning_start === 'string' && isValidTimeStep(cfg.morning_start)) setMorningStart(cfg.morning_start);
    if (typeof cfg.morning_end === 'string' && isValidTimeStep(cfg.morning_end)) setMorningEnd(cfg.morning_end);
    if (typeof cfg.afternoon_start === 'string' && isValidTimeStep(cfg.afternoon_start)) setAfternoonStart(cfg.afternoon_start);
    if (typeof cfg.afternoon_end === 'string' && isValidTimeStep(cfg.afternoon_end)) setAfternoonEnd(cfg.afternoon_end);
    setTimeOverrides(parseOverrides(cfg.session_time_overrides));
    setPreflight(null);
    setError('');
    setNotice(`Loaded settings from Run #${run.id} into Plan exam. This legacy run has no saved schedule snapshot; run Generate to create a downloadable plan.`);
    setSubTab('plan');
  };

  const openRun = async (id: number) => {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const saved = await fetchJson<{ result: ExamResult | null; config: Record<string, unknown>; started_at?: string | null }>(`${api}/exam/runs/${id}`);
      if (!saved.result) throw new Error('This legacy run has no saved schedule snapshot. Use "Load settings" to regenerate and download it.');
      setResult(saved.result);
      saveState('vfstr_exam_last_run_id', String(id));
      setSection('ALL');
      setSession('ALL');
      setView('Master schedule');
      setPresentation('TABLE');
      setResultLabel(
        `${String(saved.config.exam_type || 'Examination')} · ${String(saved.config.exam_mode || 'THEORY')} · ${saved.started_at ? new Date(saved.started_at).toLocaleString() : 'saved run'}`
      );
      setSubTab('plan');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not open this examination run.');
    } finally {
      setBusy(false);
    }
  };

  const generate = async () => {
    if (!targets.length) {
      setError('Select at least one section.');
      return;
    }
    setBusy(true);
    setError('');
    setResult(null);
    setResultLabel(`${examType.replaceAll('_', ' ')} · ${mode.toLowerCase()} · starting ${start}`);
    setProgress('Queueing examination planner…');
    try {
      let job = await fetchJson<Job>(`${api}/exam/jobs`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(requestOptions) });
      if (!job.job_id) throw new Error('The planner did not return a job ID.');
      const jobId = job.job_id;
      for (let attempt = 0; attempt < 180; attempt++) {
        if (!mounted.current) return;
        if (job.status === 'SUCCESS' && job.result) {
          setResult(job.result);
          setSection('ALL');
          setSession('ALL');
          setView('Master schedule');
          void fetchJson<{ runs: ExamRun[] }>(`${api}/exam/runs`).then((data) => setRuns(data.runs)).catch(() => {});
          return;
        }
        if (job.status === 'FAILURE') throw new Error(job.error || 'Planner failed.');
        setProgress(job.status === 'PENDING' ? 'Waiting for an available worker…' : 'Allocating papers, suitable rooms and independent invigilators…');
        await new Promise((resolve) => setTimeout(resolve, 1000));
        job = await fetchJson<Job>(`${api}/exam/jobs/${jobId}`);
      }
      throw new Error('The planner is taking longer than expected. Retry after checking worker status.');
    } catch (e) {
      if (mounted.current) {
        setError(e instanceof Error ? e.message : 'Generation failed');
        void fetchJson<{ runs: ExamRun[] }>(`${api}/exam/runs`).then((data) => setRuns(data.runs)).catch(() => {});
      }
    } finally {
      if (mounted.current) {
        setBusy(false);
        setProgress('');
      }
    }
  };

  // Filtered directory cards (for Grid view)
  const dirQ = dirQuery.trim().toLowerCase();
  const gridSections = useMemo(() =>
    (overview?.sections || [])
      .filter((s) => !dirQ || s.name.toLowerCase().includes(dirQ))
      .sort((a, b) => (dirSort === 'metric' ? (b.student_count || 0) - (a.student_count || 0) : a.name.localeCompare(b.name, undefined, { numeric: true }))),
    [overview, dirQ, dirSort]
  );
  const gridSubjects = useMemo(() =>
    (overview?.subjects || [])
      .filter((s) => !dirQ || `${s.code} ${s.full_name}`.toLowerCase().includes(dirQ))
      .sort((a, b) => (dirSort === 'metric' ? Number(b.is_lab) - Number(a.is_lab) || a.code.localeCompare(b.code) : a.code.localeCompare(b.code, undefined, { numeric: true }))),
    [overview, dirQ, dirSort]
  );
  const gridHalls = useMemo(() =>
    (overview?.exam_halls || [])
      .filter((h) => !dirQ || `${h.code} ${h.room_type || ''}`.toLowerCase().includes(dirQ))
      .sort((a, b) => (dirSort === 'metric' ? (b.exam_capacity_50 || 0) - (a.exam_capacity_50 || 0) : a.code.localeCompare(b.code, undefined, { numeric: true }))),
    [overview, dirQ, dirSort]
  );
  const gridFaculty = useMemo(() =>
    (overview?.invigilator_pool || [])
      .filter((f) => !dirQ || `${f.name} ${f.designation || ''}`.toLowerCase().includes(dirQ))
      .sort((a, b) => (dirSort === 'metric' ? String(a.designation || '').localeCompare(String(b.designation || '')) : a.name.localeCompare(b.name))),
    [overview, dirQ, dirSort]
  );

  return (
    <div className="space-y-3 font-sans">
      {/* Flat header (no outer box wrapper) */}
      <div className="flex flex-wrap items-end justify-between gap-2 pb-2 border-b border-border">
        <div>
          <h2 className="text-base sm:text-lg font-black text-foreground tracking-tight">Examination planning</h2>
          <p className="text-xs text-muted-foreground mt-0.5">Configure rules, choose papers, run preflight, and review seating &amp; duties.</p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={busy}
          className="px-3 py-1.5 min-h-9 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground inline-flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50 whitespace-nowrap"
        >
          <RefreshCw className={`w-3.5 h-3.5 text-primary ${busy ? 'animate-spin' : ''}`} />
          <span>Refresh</span>
        </button>
      </div>

      {/* Sub-navigation tabs (replaces all hidden accordions) */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex items-center gap-1 p-1 bg-card rounded-xl border border-border shadow-2xs" role="tablist" aria-label="Examination sections">
          {([
            ['plan', 'Plan exam', Calendar],
            ['runs', `Saved runs (${runs.length})`, History],
            ['directory', 'Academic data', Database],
          ] as const).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={subTab === id}
              onClick={() => setSubTab(id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-bold cursor-pointer inline-flex items-center gap-1.5 whitespace-nowrap transition-colors ${
                subTab === id ? 'bg-primary text-primary-foreground shadow-xs font-extrabold' : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              <span>{label}</span>
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-bold">
          <span className="px-2.5 py-1 rounded-full bg-card border border-border text-foreground">{overview?.sections.length ?? '—'} sections</span>
          <span className="px-2.5 py-1 rounded-full bg-card border border-border text-foreground">{overview?.subjects.length ?? '—'} courses</span>
          <span className="px-2.5 py-1 rounded-full bg-card border border-border text-foreground">{overview?.exam_halls.length ?? '—'} halls</span>
          <span className="px-2.5 py-1 rounded-full bg-card border border-border text-foreground">{overview?.invigilator_pool.length ?? '—'} faculty</span>
        </div>
      </div>

      {notice && (
        <div className="p-3 rounded-xl bg-blue-500/10 border border-blue-500/30 text-xs font-semibold text-blue-900 dark:text-blue-200 flex items-center justify-between gap-2" role="status">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice('')} aria-label="Dismiss notice" className="p-1 rounded hover:bg-blue-500/10 cursor-pointer"><X className="w-3.5 h-3.5" /></button>
        </div>
      )}

      {error && (
        <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs font-semibold text-red-800 dark:text-red-200 flex items-center gap-2" role="alert">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {((overview?.sections_missing_strength || 0) > 0 || (overview?.rooms_missing_capacity || 0) > 0 || (overview?.rooms_missing_type || 0) > 0) && (
        <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-900 dark:text-amber-200" role="status">
          <strong className="font-bold">Data incomplete:</strong>{' '}
          {(overview?.sections_missing_strength || 0) > 0 && `${overview?.sections_missing_strength} section(s) missing strength. `}
          {(overview?.rooms_missing_capacity || 0) > 0 && `${overview?.rooms_missing_capacity} room(s) missing capacity. `}
          {(overview?.rooms_missing_type || 0) > 0 && `${overview?.rooms_missing_type} room(s) missing type.`}
        </div>
      )}

      {/* ═══ SUB-TAB 1: PLAN EXAM (Everything visible, 2-column flat layout) ═══ */}
      {subTab === 'plan' && (
        <div className="space-y-3">
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-start">
            {/* Left column: Visible setup + session times + optional import */}
            <div className="lg:col-span-7 space-y-3">
              <div className="p-3.5 rounded-2xl bg-card border border-border shadow-2xs space-y-3">
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 items-end">
                  <EntitySelect
                    label="Exam preset"
                    compact
                    value={preset}
                    onChange={selectPreset}
                    disabled={busy}
                    options={[
                      { value: 'MID_TERM_1', label: 'Mid-term 1' },
                      { value: 'MID_TERM_2', label: 'Mid-term 2' },
                      { value: 'END_SEM', label: 'Semester theory' },
                      { value: 'LAB', label: 'Practical / lab' },
                      { value: 'COMBINED', label: 'Combined' },
                    ]}
                  />
                  <EntitySelect label="Cohort" compact value={cohort} onChange={setCohort} disabled={busy} options={cohortOptions} />
                  <div className="flex flex-col gap-1 min-w-0">
                    <label htmlFor="exam-start-date" className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground whitespace-nowrap">Start date</label>
                    <input
                      id="exam-start-date"
                      type="date"
                      value={start}
                      disabled={busy}
                      onChange={(e) => setStart(e.target.value)}
                      className="h-9 w-full bg-card border border-border text-foreground rounded-xl px-2.5 text-xs font-bold cursor-pointer disabled:opacity-50"
                    />
                  </div>
                  <EntitySelect
                    label="Window"
                    compact
                    value={days}
                    onChange={setDays}
                    disabled={busy}
                    options={Array.from({ length: 21 }, (_, i) => ({ value: String(i + 1), label: `${i + 1} ${i ? 'days' : 'day'}` }))}
                  />
                  <EntitySelect
                    label="Papers / sec"
                    compact
                    value={papers}
                    onChange={setPapers}
                    disabled={busy}
                    options={[
                      { value: '0', label: 'All eligible' },
                      ...[1, 2, 3].map((n) => ({ value: String(n), label: `${n} ${n === 1 ? 'paper' : 'papers'}` })),
                    ]}
                  />
                </div>

                {/* Session times — always visible */}
                <div className="pt-2.5 border-t border-border space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <h3 className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">Session times (institution timezone · 15-min steps)</h3>
                    <span className="text-[11px] font-semibold text-slate-600 dark:text-slate-400">50% seating policy</span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                    {([
                      ['exam-am-start', 'AM start', morningStart, setMorningStart],
                      ['exam-am-end', 'AM end', morningEnd, setMorningEnd],
                      ['exam-pm-start', 'PM start', afternoonStart, setAfternoonStart],
                      ['exam-pm-end', 'PM end', afternoonEnd, setAfternoonEnd],
                    ] as const).map(([id, label, value, setValue]) => (
                      <label key={id} htmlFor={id} className="flex flex-col gap-1 text-[10.5px] font-bold text-slate-600 dark:text-slate-400">
                        {label}
                        <input
                          id={id}
                          type="time"
                          step={900}
                          value={value}
                          disabled={busy}
                          onChange={(e) => setValue(e.target.value)}
                          aria-invalid={!timeWindowValid}
                          aria-describedby="exam-time-help"
                          className="h-9 bg-background border border-border text-foreground rounded-xl px-2.5 text-xs font-bold disabled:opacity-50"
                        />
                      </label>
                    ))}
                  </div>
                  <p id="exam-time-help" className={`text-[11px] ${timeWindowValid && practicalDurationValid ? 'text-muted-foreground' : 'text-red-700 dark:text-red-400 font-semibold'}`} role={timeWindowValid && practicalDurationValid ? undefined : 'alert'}>
                    {!timeValuesValid
                      ? 'Use valid times on 15-minute increments.'
                      : !timeWindowValid
                      ? 'Morning must end before afternoon starts.'
                      : !practicalDurationValid
                      ? 'Practical duration must fit inside both session windows.'
                      : `AM ${morningStart}–${morningEnd} · PM ${afternoonStart}–${afternoonEnd} · 1 paper/section/day`}
                  </p>
                </div>

                {/* Per-branch & per-section timing overrides — always visible */}
                <div className="pt-2.5 border-t border-border space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <h3 className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                      <Clock className="w-3.5 h-3.5 text-primary" />
                      <span>Branch &amp; section timings</span>
                    </h3>
                    <span className="text-[11px] font-semibold text-slate-600 dark:text-slate-400">
                      {timeOverrides.length ? `${timeOverrides.length} custom · ` : ''}Section &gt; Branch &gt; Default
                    </span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-end">
                    <div className="sm:col-span-3 flex flex-col gap-1">
                      <label htmlFor="exam-ov-scope" className="text-[10.5px] font-bold text-slate-600 dark:text-slate-400">Scope</label>
                      <select
                        id="exam-ov-scope"
                        value={ovScope}
                        disabled={busy}
                        onChange={(e) => { setOvScope(e.target.value as 'BRANCH' | 'SECTION'); setOvTarget(''); setOvError(''); }}
                        className="h-9 rounded-xl border border-border bg-background px-2.5 text-xs font-bold text-foreground"
                      >
                        <option value="BRANCH">Branch</option>
                        <option value="SECTION">Section</option>
                      </select>
                    </div>
                    <div className="sm:col-span-6 flex flex-col gap-1">
                      <label htmlFor="exam-ov-target" className="text-[10.5px] font-bold text-slate-600 dark:text-slate-400">
                        {ovScope === 'BRANCH' ? 'Target branch' : 'Target section'}
                      </label>
                      <select
                        id="exam-ov-target"
                        value={effectiveOvTarget}
                        disabled={busy || overrideTargetOptions.length === 0}
                        onChange={(e) => { setOvTarget(e.target.value); setOvError(''); }}
                        className="h-9 rounded-xl border border-border bg-background px-2.5 text-xs font-bold text-foreground disabled:opacity-50"
                      >
                        {overrideTargetOptions.length === 0 ? (
                          <option value="">{ovScope === 'BRANCH' ? 'No branch data — choose Section' : 'No sections loaded'}</option>
                        ) : (
                          overrideTargetOptions.map((opt) => (
                            <option key={opt.value} value={opt.value}>{opt.label}</option>
                          ))
                        )}
                      </select>
                    </div>
                    <div className="sm:col-span-3">
                      <button
                        type="button"
                        disabled={busy || overrideTargetOptions.length === 0}
                        onClick={saveOverride}
                        className="w-full h-9 px-3 rounded-xl border border-primary/40 bg-primary/10 hover:bg-primary/20 text-primary text-xs font-extrabold inline-flex items-center justify-center gap-1 cursor-pointer disabled:opacity-50 whitespace-nowrap"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        <span>Add / Update</span>
                      </button>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                    {([
                      ['exam-ov-am-start', 'Override AM start', ovAmStart, setOvAmStart],
                      ['exam-ov-am-end', 'Override AM end', ovAmEnd, setOvAmEnd],
                      ['exam-ov-pm-start', 'Override PM start', ovPmStart, setOvPmStart],
                      ['exam-ov-pm-end', 'Override PM end', ovPmEnd, setOvPmEnd],
                    ] as const).map(([id, label, value, setValue]) => (
                      <label key={id} htmlFor={id} className="flex flex-col gap-1 text-[10.5px] font-bold text-slate-600 dark:text-slate-400">
                        {label}
                        <input
                          id={id}
                          type="time"
                          step={900}
                          value={value}
                          disabled={busy}
                          onChange={(e) => { setValue(e.target.value); setOvError(''); }}
                          className="h-9 bg-background border border-border text-foreground rounded-xl px-2.5 text-xs font-bold disabled:opacity-50"
                        />
                      </label>
                    ))}
                  </div>

                  {ovError && (
                    <p className="text-[11px] font-semibold text-red-700 dark:text-red-400" role="alert">{ovError}</p>
                  )}
                  {invalidOverride && (
                    <p className="text-[11px] font-semibold text-red-700 dark:text-red-400" role="alert">{invalidOverride}</p>
                  )}

                  {ovScope === 'BRANCH' && overrideTargetOptions.length === 0 && overview && (
                    <p className="text-[11px] text-amber-800 dark:text-amber-300 font-medium">
                      Branch metadata is not yet available from the running backend. Select <strong>Section</strong> or restart the backend service to load branch codes.
                    </p>
                  )}

                  {timeOverrides.length > 0 && (
                    <div className="rounded-xl border border-border divide-y divide-border/70 bg-background/50">
                      {timeOverrides.map((rule) => (
                        <div key={`${rule.scope}-${rule.target}`} className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-2 text-xs">
                          <div className="flex items-center gap-2 min-w-0">
                            <span className={`text-[10px] font-extrabold px-1.5 py-0.5 rounded uppercase shrink-0 ${
                              rule.scope === 'SECTION'
                                ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                                : 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300'
                            }`}>
                              {rule.scope}
                            </span>
                            <span className="font-bold text-foreground truncate">{rule.target}</span>
                            <span className="font-mono text-[11px] text-slate-600 dark:text-slate-400 whitespace-nowrap">
                              AM {rule.morning_start}–{rule.morning_end} · PM {rule.afternoon_start}–{rule.afternoon_end}
                            </span>
                          </div>
                          <div className="flex items-center gap-1 shrink-0">
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => editOverride(rule)}
                              aria-label={`Edit ${rule.scope.toLowerCase()} timing for ${rule.target}`}
                              className="p-1 rounded-lg hover:bg-muted text-slate-600 dark:text-slate-400 cursor-pointer disabled:opacity-50"
                            >
                              <Pencil className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() => removeOverride(rule)}
                              aria-label={`Remove ${rule.scope.toLowerCase()} timing for ${rule.target}`}
                              className="p-1 rounded-lg hover:bg-rose-500/10 text-rose-700 dark:text-rose-400 cursor-pointer disabled:opacity-50"
                            >
                              <X className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Extra rules — always visible (no hidden accordion!) */}
                <div className="pt-2.5 border-t border-border flex flex-wrap items-end gap-2.5">
                  <div className="flex flex-col gap-1 flex-1 min-w-[200px]">
                    <label htmlFor="exam-excluded-dates" className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                      Excluded dates (comma-separated)
                    </label>
                    <input
                      id="exam-excluded-dates"
                      disabled={busy}
                      value={excludedDates}
                      onChange={(e) => { setExcludedDates(e.target.value); setPreflight(null); }}
                      placeholder="YYYY-MM-DD, YYYY-MM-DD"
                      className="h-9 bg-background border border-border text-foreground rounded-xl px-2.5 text-xs font-semibold"
                    />
                  </div>
                  {mode !== 'THEORY' && (
                    <>
                      <div className="flex flex-col gap-1 w-32">
                        <label htmlFor="exam-batch-size" className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                          Batch cap (0=auto)
                        </label>
                        <input
                          id="exam-batch-size"
                          type="number"
                          min="0"
                          max="500"
                          value={batchSize}
                          disabled={busy}
                          onChange={(e) => { setBatchSize(e.target.value); setPreflight(null); }}
                          className="h-9 bg-background border border-border text-foreground rounded-xl px-2.5 text-xs font-bold"
                        />
                      </div>
                      <div className="flex flex-col gap-1 w-32">
                        <label htmlFor="exam-prac-mins" className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                          Lab mins
                        </label>
                        <input
                          id="exam-prac-mins"
                          type="number"
                          min="1"
                          max="180"
                          value={practicalMinutes}
                          disabled={busy}
                          onChange={(e) => { setPracticalMinutes(e.target.value); setPreflight(null); }}
                          className="h-9 bg-background border border-border text-foreground rounded-xl px-2.5 text-xs font-bold"
                        />
                      </div>
                    </>
                  )}
                </div>

                {/* Optional JSON import — visible inline */}
                <div className="pt-2.5 border-t border-border flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2 min-w-0">
                    <Upload className="w-3.5 h-3.5 text-primary shrink-0" />
                    <label htmlFor="exam-inputs-file" className="font-bold text-foreground cursor-pointer hover:underline whitespace-nowrap">
                      {inputFilename ? `Loaded: ${inputFilename}` : 'Optional: Import student & seat JSON'}
                    </label>
                    <input
                      id="exam-inputs-file"
                      type="file"
                      accept=".json,application/json"
                      disabled={busy}
                      onChange={(e) => void importExamInputs(e.target.files?.[0])}
                      className="sr-only"
                    />
                  </div>
                  {inputFilename ? (
                    <button
                      type="button"
                      onClick={() => { setExamInputs(null); setInputFilename(''); setPreflight(null); }}
                      className="inline-flex items-center gap-1 text-rose-700 dark:text-rose-400 font-bold text-[11px] cursor-pointer"
                    >
                      <X className="w-3 h-3" /> Remove
                    </button>
                  ) : (
                    <span className="text-[11px] text-slate-600 dark:text-slate-400">For seat tickets &amp; individual clash checks</span>
                  )}
                </div>

                {/* Primary action row */}
                <div className="pt-2.5 border-t border-border flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-600 dark:text-slate-400">
                    {targets.length} sections · {selectedSubjects.length ? `${selectedSubjects.length} selected papers` : 'All eligible papers'}
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={busy || !overview || !targets.length || !start || !timeWindowValid || !practicalDurationValid || Boolean(invalidOverride)}
                      onClick={() => void inspectPapers()}
                      className="px-3 py-1.5 min-h-9 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground inline-flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50 whitespace-nowrap"
                    >
                      <SearchCheck className="w-4 h-4 text-primary" />
                      <span>Check capacity</span>
                    </button>
                    <button
                      type="button"
                      disabled={busy || !overview || !targets.length || !start || !timeWindowValid || !practicalDurationValid || Boolean(invalidOverride)}
                      onClick={() => void generate()}
                      className="px-4 py-1.5 min-h-9 rounded-xl bg-gradient-to-r from-primary to-indigo-600 hover:from-primary-hover hover:to-indigo-700 text-white text-xs font-extrabold shadow-sm inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50 whitespace-nowrap"
                    >
                      {busy ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                      <span>{busy ? 'Planning…' : 'Generate exam schedule'}</span>
                    </button>
                  </div>
                </div>

                {busy && progress && (
                  <div className="p-2.5 rounded-xl bg-primary/10 border border-primary/20 text-xs font-semibold text-primary flex items-center gap-2" role="status" aria-live="polite">
                    <RefreshCw className="w-3.5 h-3.5 animate-spin shrink-0" />
                    <span>{progress}</span>
                  </div>
                )}
              </div>

              {cohort === 'CUSTOM' && (
                <div className="p-3.5 rounded-2xl border border-border bg-card shadow-2xs space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <label htmlFor="exam-custom-section-search" className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                      Target sections ({selected.length} selected)
                    </label>
                    <div className="flex items-center gap-2 text-xs">
                      <button
                        type="button"
                        onClick={() => setSelected((overview?.sections || []).filter((s) => s.name.toLowerCase().includes(sectionQuery.toLowerCase())).map((s) => s.name))}
                        className="font-bold text-primary hover:underline cursor-pointer"
                      >
                        Select visible
                      </button>
                      <button type="button" onClick={() => setSelected([])} className="font-bold text-slate-600 dark:text-slate-400 hover:underline cursor-pointer">
                        Clear
                      </button>
                    </div>
                  </div>
                  <input
                    id="exam-custom-section-search"
                    value={sectionQuery}
                    onChange={(e) => setSectionQuery(e.target.value)}
                    placeholder="Search section name…"
                    className="w-full h-9 bg-background border border-border text-foreground rounded-xl px-3 text-xs font-medium"
                  />
                  <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-1.5 max-h-40 overflow-y-auto custom-scrollbar">
                    {(overview?.sections || [])
                      .filter((s) => s.name.toLowerCase().includes(sectionQuery.toLowerCase()))
                      .map((s) => (
                        <label key={s.id} className="flex items-center gap-1.5 text-xs font-medium cursor-pointer px-2 py-1 rounded-lg hover:bg-muted">
                          <input
                            type="checkbox"
                            disabled={busy}
                            checked={selected.includes(s.name)}
                            onChange={(e) => setSelected((prev) => (e.target.checked ? [...prev, s.name] : prev.filter((n) => n !== s.name)))}
                          />
                          <span className="truncate">{s.name}</span>
                        </label>
                      ))}
                  </div>
                </div>
              )}
            </div>

            {/* Right column: ALWAYS-VISIBLE specific papers selector */}
            <div className="lg:col-span-5 p-3.5 rounded-2xl bg-card border border-border shadow-2xs space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-black text-foreground uppercase tracking-wider">
                  Papers ({selectedSubjects.length || `all ${availableSubjects.length}`})
                </h3>
                <div className="flex items-center gap-2 text-[11px]">
                  <button
                    type="button"
                    disabled={busy || !visibleSubjects.length}
                    onClick={() => setSelectedSubjects(Array.from(new Set([...selectedSubjects, ...visibleSubjects.map((s) => s.code)])))}
                    className="font-bold text-primary hover:underline cursor-pointer disabled:opacity-50"
                  >
                    Select visible
                  </button>
                  <button
                    type="button"
                    disabled={busy || !selectedSubjects.length}
                    onClick={() => setSelectedSubjects([])}
                    className="font-bold text-slate-600 dark:text-slate-400 hover:underline cursor-pointer disabled:opacity-50"
                  >
                    Use all
                  </button>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <div className="relative flex-1">
                  <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
                  <input
                    id="exam-paper-search"
                    type="text"
                    aria-label="Search exam papers"
                    value={paperQuery}
                    onChange={(e) => setPaperQuery(e.target.value)}
                    placeholder="Filter code or title…"
                    className="w-full h-9 !pl-8 !pr-3 bg-background border border-border text-foreground rounded-xl text-xs font-medium placeholder:text-slate-500"
                  />
                </div>
                <select
                  aria-label="Sort papers"
                  value={paperSort}
                  onChange={(e) => setPaperSort(e.target.value as 'code' | 'title')}
                  className="h-9 rounded-xl border border-border bg-background px-2.5 text-xs font-bold text-foreground"
                >
                  <option value="code">Code A–Z</option>
                  <option value="title">Title A–Z</option>
                </select>
              </div>

              <div className="max-h-[296px] overflow-y-auto custom-scrollbar divide-y divide-border/60 rounded-xl border border-border bg-background/50">
                {visibleSubjects.length === 0 ? (
                  <p className="p-4 text-center text-xs text-muted-foreground">No matching courses.</p>
                ) : (
                  visibleSubjects.map((s) => (
                    <label key={s.code} className="flex items-center justify-between gap-2 px-2.5 py-2 text-xs hover:bg-muted/60 cursor-pointer">
                      <span className="flex items-center gap-2 min-w-0">
                        <input
                          type="checkbox"
                          disabled={busy}
                          checked={selectedSubjects.includes(s.code)}
                          onChange={(e) => setSelectedSubjects((prev) => (e.target.checked ? [...prev, s.code] : prev.filter((n) => n !== s.code)))}
                        />
                        <span className="font-mono font-bold text-foreground shrink-0">{s.code}</span>
                        <span className="text-slate-600 dark:text-slate-400 truncate">{s.full_name}</span>
                      </span>
                      {s.is_lab && <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300 shrink-0">Lab</span>}
                    </label>
                  ))
                )}
              </div>
            </div>
          </div>

          {preflight && (
            <section className="bg-card border border-border rounded-2xl p-4 shadow-2xs space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-foreground">Capacity &amp; paper preflight</h3>
                <span className="text-xs text-muted-foreground font-semibold">{preflight.available_days} available days</span>
              </div>
              {preflight.shortages.map((message) => (
                <div key={message} className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs font-semibold text-amber-900 dark:text-amber-200 flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>{message}</span>
                </div>
              ))}
              {preflight.sections_without_papers.length > 0 && (
                <p className="text-xs text-muted-foreground">No matching papers: {preflight.sections_without_papers.join(', ')}</p>
              )}
              <StudioResultsTable
                title="Paper & capacity check"
                rows={preflight.papers}
                filename="exam_preflight"
                columns={[
                  { key: 'section', label: 'Section', value: (r) => r.section },
                  { key: 'course', label: 'Paper', value: (r) => r.subject },
                  { key: 'component', label: 'Component', value: (r) => r.component },
                  { key: 'students', label: 'Students', value: (r) => r.registered_students },
                  { key: 'rooms', label: 'Suitable rooms', value: (r) => r.suitable_rooms },
                  { key: 'seats', label: 'Seats / session', value: (r) => r.available_seats },
                  { key: 'shortfall', label: 'Shortfall', value: (r) => r.seat_shortfall },
                  { key: 'examiners', label: 'Examiners', value: (r) => r.approved_examiner_count ?? 'N/A' },
                ]}
              />
            </section>
          )}

          {result && (
            <section className="bg-card border border-border rounded-2xl p-4 shadow-2xs space-y-4" aria-label="Exam results">
              <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-border">
                <div>
                  <h3 className="text-sm font-black text-foreground">Generated examination plan</h3>
                  <p className="text-xs text-muted-foreground">{resultLabel}</p>
                </div>
                {result.status === 'COMPLETED' && (
                  <StudioReportPackage
                    filename="exam_package"
                    reports={[
                      { title: 'Exam schedule', headers: examColumns.map((c) => c.label), rows: result.scheduled_exams.map((e) => examColumns.map((c) => c.value(e))) },
                      {
                        title: 'Room seating',
                        headers: ['Date', 'Session', 'Room', 'Paper', 'Section', 'Students', 'Capacity'],
                        rows: result.scheduled_exams.flatMap((e) => e.room_allocations.map((r) => [e.date, e.session, r.room, e.subject, e.section, r.students_allocated, r.exam_capacity])),
                      },
                      {
                        title: 'Faculty duties',
                        headers: ['Faculty', 'Role', 'Date', 'Session', 'Room', 'Paper'],
                        rows: result.scheduled_exams.flatMap((e) => [
                          ...e.room_allocations.map((r) => [r.invigilator, 'Invigilator', e.date, e.session, r.room, e.subject]),
                          ...(e.examiner ? [[e.examiner, 'Examiner', e.date, e.session, e.allocated_rooms.join('; '), e.subject]] : []),
                        ]),
                      },
                      {
                        title: 'Validation',
                        headers: ['Requested papers', 'Allocated papers', 'Hard violations'],
                        rows: [[result.requested_papers, result.total_exams_scheduled, result.audit_report.hard_violations]],
                      },
                    ]}
                  />
                )}
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                {[
                  { value: result.total_exams_scheduled, label: 'Scheduled' },
                  { value: result.requested_papers, label: 'Requested' },
                  { value: result.audit_report.is_valid ? 'Passed' : 'Needs review', label: 'Validation' },
                  { value: result.status === 'COMPLETED' ? `${(result.execution_time_ms / 1000).toFixed(1)}s` : '—', label: 'Runtime' },
                ].map((stat) => (
                  <div key={stat.label} className="p-3 rounded-xl border border-border bg-muted/30">
                    <strong className="text-base font-black text-foreground block">{stat.value}</strong>
                    <span className="text-[11px] font-bold text-muted-foreground">{stat.label}</span>
                  </div>
                ))}
              </div>

              {result.status !== 'COMPLETED' ? (
                <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs font-semibold text-red-800 dark:text-red-200" role="alert">
                  {result.diagnostics.join(' ')}
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1 p-1 bg-muted rounded-xl border border-border overflow-x-auto">
                      {(hasTickets ? [...views, 'Student tickets' as const] : views).map((v) => (
                        <button
                          key={v}
                          type="button"
                          aria-pressed={view === v}
                          onClick={() => setView(v)}
                          className={`px-3 py-1 rounded-lg text-xs font-bold cursor-pointer whitespace-nowrap ${
                            view === v ? 'bg-primary text-primary-foreground shadow-xs font-extrabold' : 'text-muted-foreground hover:text-foreground'
                          }`}
                        >
                          {v}
                        </button>
                      ))}
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {view === 'By section' && <EntitySelect label="Section" compact value={section} onChange={setSection} options={sectionOptions} />}
                      {view !== 'Validation' && (
                        <EntitySelect
                          label="Session"
                          compact
                          value={session}
                          onChange={setSession}
                          options={[
                            { value: 'ALL', label: 'All sessions' },
                            { value: 'MORNING', label: 'Morning' },
                            { value: 'AFTERNOON', label: 'Afternoon' },
                          ]}
                        />
                      )}
                      {view === 'Master schedule' && (
                        <div className="inline-flex p-0.5 bg-muted rounded-lg border border-border">
                          <button type="button" aria-pressed={presentation === 'TABLE'} onClick={() => setPresentation('TABLE')} className={`px-2.5 py-1 rounded-md text-xs font-bold cursor-pointer ${presentation === 'TABLE' ? 'bg-primary text-primary-foreground shadow-xs' : 'text-muted-foreground hover:text-foreground'}`}>Table</button>
                          <button type="button" aria-pressed={presentation === 'CALENDAR'} onClick={() => setPresentation('CALENDAR')} className={`px-2.5 py-1 rounded-md text-xs font-bold cursor-pointer ${presentation === 'CALENDAR' ? 'bg-primary text-primary-foreground shadow-xs' : 'text-muted-foreground hover:text-foreground'}`}>Calendar</button>
                        </div>
                      )}
                    </div>
                  </div>

                  {view === 'Master schedule' && presentation === 'CALENDAR' && (
                    <div className="space-y-3">
                      {Array.from(new Set(filtered.map((e) => e.date))).map((date) => (
                        <div key={date} className="p-3 rounded-xl border border-border bg-muted/20 space-y-2">
                          <h4 className="text-xs font-black text-foreground">{date}</h4>
                          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                            {filtered
                              .filter((e) => e.date === date)
                              .map((e) => (
                                <article key={`${e.section}-${e.subject}-${e.component}`} className="p-2.5 rounded-lg border border-border bg-card space-y-0.5 text-xs">
                                  <div className="flex items-center justify-between gap-1.5">
                                    <strong className="block text-foreground truncate">{e.section} · {e.subject}</strong>
                                    {e.timing_source && e.timing_source !== 'DEFAULT' && (
                                      <span className={`text-[9.5px] font-extrabold px-1.5 py-0.5 rounded uppercase shrink-0 ${
                                        e.timing_source === 'SECTION'
                                          ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                                          : 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300'
                                      }`}>
                                        {e.timing_source}
                                      </span>
                                    )}
                                  </div>
                                  <p className="text-slate-600 dark:text-slate-400 font-semibold text-[11px]">{e.session} · {e.time_window} · {e.component}</p>
                                  <p className="text-foreground truncate">{e.subject_name}</p>
                                  <p className="text-slate-600 dark:text-slate-400 text-[11px]">{e.allocated_rooms.join(', ')}</p>
                                </article>
                              ))}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {(view === 'By section' || (view === 'Master schedule' && presentation === 'TABLE')) && (
                    <StudioResultsTable key={view} title={view} rows={filtered} columns={examColumns} filename="exam_schedule" />
                  )}

                  {view === 'Seating plan' && (
                    <StudioResultsTable
                      title="Room seating allocations"
                      rows={seating}
                      filename="exam_seating"
                      columns={[
                        { key: 'date', label: 'Date', value: (r) => r.date },
                        { key: 'session', label: 'Session', value: (r) => r.session, sortValue: (r) => (r.session === 'MORNING' ? 0 : 1) },
                        { key: 'room', label: 'Room', value: (r) => r.room },
                        { key: 'section', label: 'Section', value: (r) => r.section },
                        { key: 'subject', label: 'Paper', value: (r) => r.subject },
                        { key: 'component', label: 'Component', value: (r) => r.component },
                        { key: 'type', label: 'Venue type', value: (r) => r.room_type },
                        { key: 'batch', label: 'Batch', value: (r) => r.batch ?? '' },
                        { key: 'students', label: 'Students', value: (r) => r.students_allocated },
                        { key: 'capacity', label: 'Capacity', value: (r) => r.exam_capacity },
                        { key: 'inv', label: 'Invigilator', value: (r) => r.invigilator },
                      ]}
                    />
                  )}

                  {view === 'Invigilation' && (
                    <StudioResultsTable
                      title="Faculty invigilation duties"
                      rows={duties}
                      filename="exam_invigilation"
                      initialSort="name"
                      columns={[
                        { key: 'name', label: 'Faculty', value: (r) => r.name },
                        { key: 'date', label: 'Date', value: (r) => r.date },
                        { key: 'session', label: 'Session', value: (r) => r.session, sortValue: (r) => (r.session === 'MORNING' ? 0 : 1) },
                        { key: 'room', label: 'Room', value: (r) => r.room },
                        { key: 'section', label: 'Section', value: (r) => r.section },
                        { key: 'paper', label: 'Paper', value: (r) => r.subject },
                      ]}
                    />
                  )}

                  {view === 'Student tickets' && (
                    <StudioResultsTable
                      title="Student tickets"
                      rows={tickets}
                      filename="student_tickets"
                      columns={[
                        { key: 'id', label: 'Student ID', value: (r) => r.student_id },
                        { key: 'name', label: 'Student', value: (r) => r.name },
                        { key: 'subject', label: 'Paper', value: (r) => r.subject },
                        { key: 'component', label: 'Component', value: (r) => r.component },
                        { key: 'date', label: 'Date', value: (r) => r.date },
                        { key: 'session', label: 'Session', value: (r) => r.session },
                        { key: 'room', label: 'Room', value: (r) => r.room },
                        { key: 'seat', label: 'Seat', value: (r) => r.seat },
                      ]}
                    />
                  )}

                  {view === 'Validation' && (
                    <StudioResultsTable
                      title="Validation report"
                      rows={[
                        { check: 'Independent audit', outcome: result.audit_report.is_valid ? 'Passed' : 'Failed' },
                        { check: 'Paper completeness', outcome: `${result.total_exams_scheduled} / ${result.requested_papers}` },
                        { check: 'Hard violations', outcome: String(result.audit_report.hard_violations) },
                        ...result.audit_report.violations.map((violation, index) => ({ check: `Violation ${index + 1}`, outcome: violation })),
                      ]}
                      columns={[
                        { key: 'check', label: 'Check', value: (r) => r.check },
                        { key: 'outcome', label: 'Outcome', value: (r) => r.outcome },
                      ]}
                      filename="exam_validation"
                    />
                  )}
                </div>
              )}
            </section>
          )}
        </div>
      )}

      {/* ═══ SUB-TAB 2: SAVED RUNS (visible, searchable, sortable, Grid/Table) ═══ */}
      {subTab === 'runs' && (
        <div className="bg-card border border-border rounded-2xl p-3.5 shadow-2xs space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="relative flex-1 min-w-[200px] max-w-xs">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
              <input
                type="text"
                aria-label="Search saved exam runs"
                value={runsQuery}
                onChange={(e) => setRunsQuery(e.target.value)}
                placeholder="Search type, mode, status…"
                className="w-full h-9 !pl-8 !pr-3 rounded-xl border border-border bg-background text-xs text-foreground placeholder:text-slate-500"
              />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div role="radiogroup" aria-label="Filter run status" className="inline-flex p-0.5 rounded-xl bg-muted border border-border gap-0.5">
                {([
                  ['ALL', `All (${runs.length})`],
                  ['COMPLETED', 'Completed'],
                  ['FAILED', 'Failed'],
                  ['OTHER', 'Other'],
                ] as const).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    role="radio"
                    aria-checked={runsStatus === key}
                    onClick={() => setRunsStatus(key)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-bold cursor-pointer whitespace-nowrap ${
                      runsStatus === key ? 'bg-primary text-primary-foreground shadow-2xs' : 'text-muted-foreground hover:text-foreground'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <select
                aria-label="Sort saved runs"
                value={runsSort}
                onChange={(e) => setRunsSort(e.target.value as 'NEWEST' | 'OLDEST' | 'SECTIONS')}
                className="h-9 rounded-xl border border-border bg-background px-2.5 text-xs font-bold text-foreground"
              >
                <option value="NEWEST">Newest first</option>
                <option value="OLDEST">Oldest first</option>
                <option value="SECTIONS">Most sections</option>
              </select>
              <div className="inline-flex rounded-xl border border-border bg-background p-0.5" role="group" aria-label="Saved runs view mode">
                <button type="button" aria-label="Grid view" aria-pressed={runsView === 'grid'} onClick={() => setRunsView('grid')} className={`p-1.5 rounded-lg cursor-pointer ${runsView === 'grid' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}`}>
                  <LayoutGrid className="w-3.5 h-3.5" />
                </button>
                <button type="button" aria-label="Table view" aria-pressed={runsView === 'table'} onClick={() => setRunsView('table')} className={`p-1.5 rounded-lg cursor-pointer ${runsView === 'table' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}`}>
                  <List className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>

          {filteredRuns.length === 0 ? (
            <div className="p-8 text-center rounded-xl border border-dashed border-border text-xs text-muted-foreground">
              {runs.length === 0 ? 'No saved examination runs yet. Generate a plan to save it here.' : 'No runs match the current filters.'}
            </div>
          ) : runsView === 'grid' ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {filteredRuns.map((run) => {
                const ok = ['SUCCESS', 'COMPLETED'].includes(String(run.status).toUpperCase());
                const secCount = Array.isArray(run.config.target_sections) ? run.config.target_sections.length : 0;
                return (
                  <div key={run.id} className="p-3.5 rounded-xl border border-border bg-background/60 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-bold text-xs text-foreground truncate">{String(run.config.exam_type || 'Examination')} · {String(run.config.exam_mode || 'THEORY')}</div>
                        <div className="text-[11px] text-slate-600 dark:text-slate-400">{run.started_at ? new Date(run.started_at).toLocaleString() : `Run #${run.id}`}</div>
                      </div>
                      <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full whitespace-nowrap ${ok ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300' : 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300'}`}>
                        {run.status.toUpperCase()}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-600 dark:text-slate-400">
                      {secCount} section{secCount === 1 ? '' : 's'}{!run.has_result ? ' · Legacy (no saved snapshot)' : ''}{run.error_message ? ` · ${run.error_message}` : ''}
                    </div>
                    {run.has_result ? (
                      <button
                        type="button"
                        onClick={() => void openRun(run.id)}
                        disabled={busy}
                        className="w-full py-1.5 rounded-lg bg-primary hover:bg-primary-hover text-primary-foreground text-xs font-bold cursor-pointer disabled:opacity-50 inline-flex items-center justify-center gap-1"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" /> Open saved plan
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => loadConfigFromRun(run)}
                        disabled={busy}
                        className="w-full py-1.5 rounded-lg border border-border bg-card hover:bg-muted text-xs font-bold text-foreground cursor-pointer disabled:opacity-50 inline-flex items-center justify-center gap-1"
                      >
                        Load settings
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-border">
              <table className="w-full text-left border-collapse text-xs">
                <thead className="bg-muted/80 text-[10px] font-black uppercase tracking-wider text-slate-600 dark:text-slate-400 border-b border-border">
                  <tr>
                    <th className="py-2.5 px-3">Run</th>
                    <th className="py-2.5 px-3">Status</th>
                    <th className="py-2.5 px-3">Sections</th>
                    <th className="py-2.5 px-3">Started</th>
                    <th className="py-2.5 px-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {filteredRuns.map((run) => {
                    const ok = ['SUCCESS', 'COMPLETED'].includes(String(run.status).toUpperCase());
                    const secCount = Array.isArray(run.config.target_sections) ? run.config.target_sections.length : 0;
                    return (
                      <tr key={run.id} className="hover:bg-muted/40">
                        <td className="py-2.5 px-3 font-bold text-foreground">
                          {String(run.config.exam_type || 'Examination')} · {String(run.config.exam_mode || 'THEORY')}
                          {run.error_message && <div className="text-[10.5px] font-normal text-rose-700 dark:text-rose-400 truncate max-w-md">{run.error_message}</div>}
                        </td>
                        <td className="py-2.5 px-3 whitespace-nowrap">
                          <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${ok ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300' : 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300'}`}>
                            {run.status.toUpperCase()}
                          </span>
                        </td>
                        <td className="py-2.5 px-3 font-mono font-semibold">{secCount}</td>
                        <td className="py-2.5 px-3 text-slate-600 dark:text-slate-400 whitespace-nowrap">{run.started_at ? new Date(run.started_at).toLocaleString() : `Run #${run.id}`}</td>
                        <td className="py-2.5 px-3 text-right whitespace-nowrap">
                          {run.has_result ? (
                            <button type="button" onClick={() => void openRun(run.id)} disabled={busy} className="px-3 py-1 rounded-lg bg-primary hover:bg-primary-hover text-primary-foreground text-xs font-bold cursor-pointer disabled:opacity-50">
                              Open plan
                            </button>
                          ) : (
                            <div className="inline-flex items-center gap-2">
                              <span className="text-[10.5px] font-semibold text-slate-600 dark:text-slate-400">No snapshot</span>
                              <button type="button" onClick={() => loadConfigFromRun(run)} disabled={busy} className="px-2.5 py-1 rounded-lg border border-border bg-card hover:bg-muted text-xs font-bold text-foreground cursor-pointer disabled:opacity-50">
                                Load settings
                              </button>
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* ═══ SUB-TAB 3: ACADEMIC DATA (visible, Grid/Table toggle, searchable & sortable) ═══ */}
      {subTab === 'directory' && (
        <div className="bg-card border border-border rounded-2xl p-3.5 shadow-2xs space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1 p-1 bg-muted rounded-xl border border-border">
              {(['Sections', 'Courses', 'Exam halls', 'Faculty'] as const).map((v) => (
                <button
                  key={v}
                  type="button"
                  aria-pressed={metadata === v}
                  onClick={() => setMetadata(v)}
                  className={`px-3 py-1 rounded-lg text-xs font-bold cursor-pointer whitespace-nowrap ${
                    metadata === v ? 'bg-primary text-primary-foreground shadow-xs font-extrabold' : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {v}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              {dirView === 'grid' && (
                <>
                  <div className="relative w-52">
                    <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
                    <input
                      type="text"
                      aria-label={`Search ${metadata}`}
                      value={dirQuery}
                      onChange={(e) => setDirQuery(e.target.value)}
                      placeholder={`Search ${metadata.toLowerCase()}…`}
                      className="w-full h-9 !pl-8 !pr-3 rounded-xl border border-border bg-background text-xs text-foreground placeholder:text-slate-500"
                    />
                  </div>
                  <select
                    aria-label="Sort directory"
                    value={dirSort}
                    onChange={(e) => setDirSort(e.target.value as 'name' | 'metric')}
                    className="h-9 rounded-xl border border-border bg-background px-2.5 text-xs font-bold text-foreground"
                  >
                    <option value="name">Sort: A–Z</option>
                    <option value="metric">Sort: Key metric</option>
                  </select>
                </>
              )}
              <div className="inline-flex rounded-xl border border-border bg-background p-0.5" role="group" aria-label="Directory view mode">
                <button type="button" aria-label="Grid view" aria-pressed={dirView === 'grid'} onClick={() => setDirView('grid')} className={`p-1.5 rounded-lg cursor-pointer ${dirView === 'grid' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}`}>
                  <LayoutGrid className="w-3.5 h-3.5" />
                </button>
                <button type="button" aria-label="Table view" aria-pressed={dirView === 'table'} onClick={() => setDirView('table')} className={`p-1.5 rounded-lg cursor-pointer ${dirView === 'table' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}`}>
                  <List className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </div>

          {dirView === 'grid' ? (
            <div tabIndex={0} aria-label={`${metadata} directory grid`} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-2.5 max-h-[540px] overflow-y-auto custom-scrollbar focus:outline-none focus:ring-2 focus:ring-primary/30 rounded-xl">
              {metadata === 'Sections' && gridSections.map((s) => (
                <div key={s.id} className="p-3 rounded-xl border border-border bg-background/60 flex items-center justify-between gap-2 text-xs">
                  <div>
                    <div className="font-bold font-mono text-foreground">{s.name}</div>
                    <div className="text-[11px] text-slate-600 dark:text-slate-400">
                      Year {s.year_level ?? '—'}{s.branch_code ? ` · ${s.branch_code}` : ''}
                    </div>
                  </div>
                  <span className="font-bold text-foreground whitespace-nowrap">{s.student_count ?? '—'} students</span>
                </div>
              ))}
              {metadata === 'Courses' && gridSubjects.map((s) => (
                <div key={s.code} className="p-3 rounded-xl border border-border bg-background/60 space-y-1 text-xs">
                  <div className="flex items-center justify-between gap-2"><span className="font-mono font-bold text-foreground">{s.code}</span>{s.is_lab && <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300">Lab</span>}</div>
                  <div className="text-[11px] text-slate-600 dark:text-slate-400 truncate">{s.full_name}</div>
                </div>
              ))}
              {metadata === 'Exam halls' && gridHalls.map((h) => (
                <div key={h.code} className="p-3 rounded-xl border border-border bg-background/60 flex items-center justify-between gap-2 text-xs">
                  <div><div className="font-bold font-mono text-foreground">Room {h.code}</div><div className="text-[11px] text-slate-600 dark:text-slate-400">{h.room_type ?? '—'}</div></div>
                  <div className="text-right font-mono"><div className="font-bold text-foreground">{h.exam_capacity_50} exam</div><div className="text-[10.5px] text-slate-600 dark:text-slate-400">{h.total_capacity} total</div></div>
                </div>
              ))}
              {metadata === 'Faculty' && gridFaculty.map((f) => (
                <div key={f.id} className="p-3 rounded-xl border border-border bg-background/60 space-y-0.5 text-xs">
                  <div className="font-bold text-foreground truncate">{f.name}</div>
                  <div className="text-[11px] text-slate-600 dark:text-slate-400 truncate">{f.designation ?? 'Faculty'}</div>
                </div>
              ))}
            </div>
          ) : (
            <>
              {metadata === 'Sections' && (
                <StudioResultsTable title="Academic sections" rows={overview?.sections || []} columns={[{ key: 'name', label: 'Section', value: (r) => r.name }, { key: 'branch', label: 'Branch', value: (r) => r.branch_code ?? '—' }, { key: 'year', label: 'Year', value: (r) => r.year_level ?? '—' }, { key: 'strength', label: 'Students', value: (r) => r.student_count ?? '—' }]} filename="sections" />
              )}
              {metadata === 'Courses' && (
                <StudioResultsTable title="Curriculum courses" rows={overview?.subjects || []} columns={[{ key: 'code', label: 'Code', value: (r) => r.code }, { key: 'title', label: 'Title', value: (r) => r.full_name }, { key: 'lab', label: 'Practical', value: (r) => (r.is_lab ? 'Yes' : 'No') }]} filename="courses" />
              )}
              {metadata === 'Exam halls' && (
                <StudioResultsTable title="Physical exam halls" rows={overview?.exam_halls || []} columns={[{ key: 'code', label: 'Room', value: (r) => r.code }, { key: 'type', label: 'Type', value: (r) => r.room_type ?? '—' }, { key: 'capacity', label: 'Physical seats', value: (r) => r.total_capacity }, { key: 'exam', label: 'Seats at 50%', value: (r) => r.exam_capacity_50 }]} filename="exam_halls" />
              )}
              {metadata === 'Faculty' && (
                <StudioResultsTable title="Faculty directory" rows={overview?.invigilator_pool || []} columns={[{ key: 'name', label: 'Name', value: (r) => r.name }, { key: 'role', label: 'Designation', value: (r) => r.designation ?? '—' }]} filename="faculty" />
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
