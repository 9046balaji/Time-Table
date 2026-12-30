"use client";

import { confirmMasterDeletion } from '@/lib/master-delete-review';
import { MasterRecordHistory } from "@/components/ui/MasterRecordHistory";
import { useDirtyForm, confirmDiscardMasterChanges } from "@/hooks/useDirtyForm";
import { formatApiError } from "@/lib/api-errors";
import { usePendingMasterMutation } from "@/hooks/useDirtyForm";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Building2, CalendarDays, Clock3, Download, Globe2, LayoutGrid, Layers3, List, Plus, RefreshCw, Save, Search, ShieldCheck, Trash2, X, CheckCircle2 } from "lucide-react";
import { useFocusTrap } from "@/hooks/useFocusTrap";
import { InstitutionCalendarPreview } from "./InstitutionCalendarPreview";
import { MultiCampusHierarchyDrawer } from "./MultiCampusHierarchyDrawer";
import { YearShiftCalendarEditor } from "./YearShiftCalendarEditor";
import { CalendarAuditPanel } from "./CalendarAuditPanel";
import { ShiftProfileEditor } from "./ShiftProfileEditor";
import { SectionHierarchyProfileEditor } from "./SectionHierarchyProfileEditor";
import Link from "next/link";
import { timetableApi } from "@/lib/api";
import { AUTH_STATE_EVENT } from "@/lib/auth";
import { downloadCsv } from "@/lib/csv-export";
import { getSavedEnum, getSavedPositiveInt, getSavedState, saveState } from "@/lib/persistence";
import { MAX_CALENDAR_PERIODS } from "@/lib/calendarLimits";
import {
  AcademicYearMaster,
  BranchMaster,
  CombinedCohortMaster,
  ConfiguredTimeSlot,
  DepartmentMaster,
  Faculty,
  InstitutionalSlotLockMaster,
  PeriodConfigSlot,
  Room,
  Section,
  Subject,
} from "@/lib/types";

type ResourceKey = "departments" | "branches" | "academicYears" | "cohorts" | "locks" | "timeSlots";
type SidebarKey = ResourceKey | "advanced";
type TimeSlotTabKey = "builder" | "audit" | "profiles" | "preview" | "legacy";
type InstSortKey = "DEFAULT" | "TITLE_ASC" | "TITLE_DESC" | "SCHEDULE" | "STATUS";
type InstViewMode = "table" | "cards";
const DAY_ORDER = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];
const shortTime = (raw: string | null | undefined) => (raw ? raw.slice(0, 5) : "");
type MasterRecord = DepartmentMaster | BranchMaster | AcademicYearMaster | CombinedCohortMaster | InstitutionalSlotLockMaster | ConfiguredTimeSlot;
type Draft = Record<string, string | number | boolean>;
type FieldOption = { value: string; label: string };

interface InstitutionalConfigurationManagerProps {
  facultyList: Faculty[];
  roomList: Room[];
  sectionList: Section[];
  subjectList?: Subject[];
  initialCohortId?: number | null;
}

const resourceLabels: Record<ResourceKey, string> = {
  departments: "Departments",
  branches: "Branches",
  academicYears: "Academic periods",
  cohorts: "Combined cohorts",
  locks: "Protected-time locks",
  timeSlots: "Time slots",
};
const historyTables: Record<ResourceKey, string> = { departments: "departments", branches: "branches", academicYears: "academic_years", cohorts: "combined_cohorts", locks: "institutional_slot_locks", timeSlots: "time_slots" };
const hardSlotLockTypes = new Set(["MINORS_HONORS", "COUNSELLING", "LIBRARY", "SELF_LEARNING", "SL_EL"]);


const categoryInfo: Record<ResourceKey, { singular: string; description: string }> = {
  departments: { singular: 'department', description: 'Organize academic ownership, program types and department leadership.' },
  branches: { singular: 'branch', description: 'Maintain the branches that student sections belong to.' },
  academicYears: { singular: 'academic period', description: 'Set semester dates and choose the current academic period.' },
  cohorts: { singular: 'combined cohort', description: 'Manage shared classes, participating sections and venue requirements.' },
  locks: { singular: 'protected-time lock', description: 'Review institutional protections and manage additional scheduling rules.' },
  timeSlots: { singular: 'time slot', description: 'Define teaching periods and blocked intervals across the six-day week.' },
};
const categoryIcons = { departments: Building2, branches: Layers3, academicYears: CalendarDays, cohorts: Layers3, locks: ShieldCheck, timeSlots: Clock3 };

const initialDrafts: Record<ResourceKey, Draft> = {
  departments: { code: "", name: "", head_faculty_id: "", program_type: "UG" },
  branches: { code: "", name: "", dept_id: "" },
  academicYears: { year: "", semester: "", label: "", is_current: false, start_date: "", end_date: "" },
  cohorts: { code: "", primary_section_id: "", secondary_section_names: "", subject_code: "", subject_name: "", designated_room_id: "", room_capacity_needed: 72, is_active: true },
  locks: { lock_type: "", day: "", period: "", target_year_level: "", description: "", is_active: true },
  timeSlots: { day: "", period: "", slot_label: "", start_time: "", end_time: "", is_blocked: false },
};

function messageFor(error: unknown): string {
  return formatApiError(error);
}

function recordTitle(item: MasterRecord): string {
  if ("code" in item && "name" in item) return `${item.code} · ${item.name}`;
  if ("year" in item) return item.label || `${item.year}-${String(item.year + 1).slice(-2)} · Semester ${item.semester}`;
  if ("primary_section_name" in item) return `${item.code} · ${item.subject_code} · ${item.primary_section_name}`;
  if ("lock_type" in item) return `${item.lock_type} · ${item.day} P${item.period}`;
  return `${item.day} · ${item.period ? `P${item.period}` : item.slot_label || "Break"} · ${shortTime(item.start_time)}–${shortTime(item.end_time)}`;
}

function recordDescription(item: MasterRecord): string {
  if ("program_type" in item) return `${item.program_type || "Program type not set"} · Head: ${item.head_faculty_id ? `Faculty #${item.head_faculty_id}` : "Unassigned"}`;
  if ("dept_id" in item) return `Department #${item.dept_id}`;
  if ("year" in item) return `${item.start_date || "Start date not set"} – ${item.end_date || "End date not set"}`;
  if ("primary_section_name" in item) return `${[item.primary_section_name, ...item.secondary_section_names].join(" + ")} · Room ${item.designated_room_code || "not set"} · ${item.room_capacity_needed} seats`;
  if ("lock_type" in item) return `${item.target_year_level ? `Year ${item.target_year_level}` : "All years"} · ${item.description || (item.is_active ? "Active rule" : "Inactive rule")}`;
  if ("is_blocked" in item) {
    if (item.slot_label && item.slot_label !== `P${item.period}`) return `Label: ${item.slot_label}`;
    const [sh, sm] = shortTime(item.start_time).split(":").map(Number);
    const [eh, em] = shortTime(item.end_time).split(":").map(Number);
    const mins = Number.isFinite(sh) && Number.isFinite(eh) ? (eh * 60 + em) - (sh * 60 + sm) : 0;
    return mins > 0 ? `${mins} min interval` : `${shortTime(item.start_time)}–${shortTime(item.end_time)}`;
  }
  return "Reference record";
}

export function InstitutionalConfigurationManager({ facultyList, roomList, sectionList, subjectList = [], initialCohortId = null }: InstitutionalConfigurationManagerProps) {
  const [resource, setResource] = useState<ResourceKey>("departments");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [data, setData] = useState<Record<ResourceKey, MasterRecord[]>>({ departments: [], branches: [], academicYears: [], cohorts: [], locks: [], timeSlots: [] });
  const [unavailableResources, setUnavailableResources] = useState<ResourceKey[]>([]);
  const dataLoadGeneration = useRef(0);
  const [periodConfigs, setPeriodConfigs] = useState<PeriodConfigSlot[]>([]);
  const periodConfigLoadGeneration = useRef(0);
  const [periodConfigsLoading, setPeriodConfigsLoading] = useState(false);
  const [periodConfigsError, setPeriodConfigsError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const mutationErrorRef = useRef<HTMLDivElement>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [draft, setDraft, resetDraft] = useDirtyForm<Draft>(initialDrafts.departments, editorOpen);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [calendarAcademicYearId, setCalendarAcademicYearId] = useState<number | null>(null);
  const [sessionRevision, setSessionRevision] = useState(0);
  const [memberSearch, setMemberSearch] = useState('');
  const [referenceSearch, setReferenceSearch] = useState<Record<string, string>>({});
  const [dayFilter, setDayFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [sortBy, setSortBy] = useState<InstSortKey>('TITLE_ASC');
  const [viewMode, setViewMode] = useState<InstViewMode>('table');
  const [pageSize, setPageSize] = useState<number>(10);
  const [timeSlotTab, setTimeSlotTab] = useState<TimeSlotTabKey>('builder');
  const [search, setSearch] = useState("");
  const [currentPage, setCurrentPage] = useState(1);
  const [prefsHydrated, setPrefsHydrated] = useState(false);

  useEffect(() => {
    if (initialCohortId === null) {
      setResource(getSavedEnum<ResourceKey>('vfstr_configure_inst_resource', ['departments', 'branches', 'academicYears', 'cohorts', 'locks', 'timeSlots'] as const, 'departments'));
      setSearch(getSavedState('vfstr_configure_inst_search', undefined, ''));
      setDayFilter(getSavedState('vfstr_configure_inst_day_filter', undefined, ''));
      setStatusFilter(getSavedState('vfstr_configure_inst_status_filter', undefined, ''));
      setSortBy(getSavedEnum<InstSortKey>('vfstr_configure_inst_sort', ['DEFAULT', 'TITLE_ASC', 'TITLE_DESC', 'SCHEDULE', 'STATUS'] as const, 'TITLE_ASC'));
      setViewMode(getSavedEnum<InstViewMode>('vfstr_configure_inst_view', ['table', 'cards'] as const, 'table'));
      setTimeSlotTab(getSavedEnum<TimeSlotTabKey>('vfstr_configure_inst_timeslot_tab', ['builder', 'audit', 'profiles', 'preview', 'legacy'] as const, 'builder'));
      const savedSize = getSavedPositiveInt('vfstr_configure_inst_page_size');
      if (savedSize && [10, 25, 50].includes(savedSize)) setPageSize(savedSize);
      const savedPage = getSavedPositiveInt('vfstr_configure_inst_page');
      if (savedPage) setCurrentPage(savedPage);
    }
    const savedYearId = getSavedPositiveInt('vfstr_configure_inst_calendar_year_id');
    if (savedYearId) setCalendarAcademicYearId(savedYearId);
    setPrefsHydrated(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!prefsHydrated) return;
    saveState('vfstr_configure_inst_resource', resource);
    saveState('vfstr_configure_inst_search', search);
    saveState('vfstr_configure_inst_day_filter', dayFilter);
    saveState('vfstr_configure_inst_status_filter', statusFilter);
    saveState('vfstr_configure_inst_sort', sortBy);
    saveState('vfstr_configure_inst_view', viewMode);
    saveState('vfstr_configure_inst_page_size', pageSize);
    saveState('vfstr_configure_inst_timeslot_tab', timeSlotTab);
    saveState('vfstr_configure_inst_page', currentPage);
    if (calendarAcademicYearId !== null) {
      saveState('vfstr_configure_inst_calendar_year_id', calendarAcademicYearId);
    }
  }, [prefsHydrated, resource, search, dayFilter, statusFilter, sortBy, viewMode, pageSize, timeSlotTab, currentPage, calendarAcademicYearId]);
  const resetEditor = (nextResource: ResourceKey = resource) => {
    setEditingId(null);
    resetDraft({ ...initialDrafts[nextResource] });
    setMutationError(null);
    setMemberSearch("");
    setReferenceSearch({});
  };
  const closeEditor = () => {
    if (isSaving || isDeleting || !confirmDiscardMasterChanges()) return;
    setEditorOpen(false); resetEditor();
  };
  const dialogRef = useFocusTrap<HTMLDivElement>(editorOpen, closeEditor);
  usePendingMasterMutation(isSaving || isDeleting);

  useEffect(() => {
    if (editorOpen && mutationError) mutationErrorRef.current?.focus();
  }, [editorOpen, mutationError]);

  const loadData = useCallback(async () => {
    const requestGeneration = ++dataLoadGeneration.current;
    setIsLoading(true);
    setLoadError(null);
    try {
      const results = await Promise.allSettled([
        timetableApi.getDepartments(), timetableApi.getBranches(), timetableApi.getAcademicYears(),
        timetableApi.getCombinedCohorts(), timetableApi.getSlotLocks(), timetableApi.getConfiguredTimeSlots(),
      ]);
      const resourceKeys: ResourceKey[] = ["departments", "branches", "academicYears", "cohorts", "locks", "timeSlots"];
      const next: Record<ResourceKey, MasterRecord[]> = { departments: [], branches: [], academicYears: [], cohorts: [], locks: [], timeSlots: [] };
      const errors: string[] = [];
      const failedResources: ResourceKey[] = [];
      results.forEach((result, index) => {
        if (result.status === "fulfilled" && Array.isArray(result.value.data)) {
          next[resourceKeys[index]] = result.value.data as MasterRecord[];
        } else if (result.status === "rejected") {
          failedResources.push(resourceKeys[index]);
          errors.push(`${resourceLabels[resourceKeys[index]]}: ${messageFor(result.reason)}`);
        } else {
          failedResources.push(resourceKeys[index]);
          errors.push(`${resourceLabels[resourceKeys[index]]}: the server returned an invalid response.`);
        }
      });
      if (requestGeneration !== dataLoadGeneration.current) return;
      setData(next);
      setUnavailableResources(failedResources);
      if (errors.length) setLoadError(errors.join(" "));
    } catch (error: unknown) {
      if (requestGeneration !== dataLoadGeneration.current) return;
      setUnavailableResources(["departments", "branches", "academicYears", "cohorts", "locks", "timeSlots"]);
      setLoadError(messageFor(error));
    } finally {
      if (requestGeneration === dataLoadGeneration.current) setIsLoading(false);
    }
  }, []);

  useEffect(() => { void loadData(); }, [loadData]);
  const focusedCohortApplied = useRef(false);
  useEffect(() => {
    if (focusedCohortApplied.current || initialCohortId == null || isLoading || !data.cohorts.some((record) => record.id === initialCohortId)) return;
    focusedCohortApplied.current = true;
    setResource('cohorts');
    setSearch(String(initialCohortId));
    setCurrentPage(1);
  }, [initialCohortId, isLoading, data.cohorts]);
  useEffect(() => {
    const years = data.academicYears as AcademicYearMaster[];
    if (!years.length) return;
    if (calendarAcademicYearId === null || !years.some((year) => year.id === calendarAcademicYearId)) {
      setCalendarAcademicYearId(years.find((year) => year.is_current)?.id ?? years[0].id);
    }
  }, [data.academicYears, calendarAcademicYearId]);
  const refreshPeriodConfigs = useCallback(async () => {
    if (typeof timetableApi.getPeriodConfigs !== "function") {
      setPeriodConfigsError("Period configuration is unavailable in this client.");
      setPeriodConfigs([]);
      return;
    }
    const requestGeneration = ++periodConfigLoadGeneration.current;
    setPeriodConfigsLoading(true);
    setPeriodConfigsError(null);
    try {
      const response = await timetableApi.getPeriodConfigs(undefined, calendarAcademicYearId ?? undefined);
      if (requestGeneration !== periodConfigLoadGeneration.current) return;
      if (!Array.isArray(response.data)) {
        setPeriodConfigs([]);
        setPeriodConfigsError("The server returned an invalid period configuration response.");
        return;
      }
      setPeriodConfigs(response.data);
    } catch (error: unknown) {
      if (requestGeneration === periodConfigLoadGeneration.current) {
        setPeriodConfigs([]);
        setPeriodConfigsError(messageFor(error));
      }
    } finally {
      if (requestGeneration === periodConfigLoadGeneration.current) setPeriodConfigsLoading(false);
    }
  }, [calendarAcademicYearId]);
  useEffect(() => { void refreshPeriodConfigs(); }, [refreshPeriodConfigs]);

  const status = (item: MasterRecord) => {
    if ("lock_type" in item && hardSlotLockTypes.has(item.lock_type.toUpperCase())) return 'Protected';
    if ("is_current" in item) return item.is_current ? 'Current period' : 'Academic period';
    if ("is_blocked" in item) return item.is_blocked ? 'Blocked interval' : 'Teaching period';
    if ("is_active" in item) return item.is_active ? 'Active' : 'Inactive';
    return 'Reference';
  };
  const description = (item: MasterRecord) => {
    if ("program_type" in item) return `${item.program_type || "Program not set"} · Head: ${facultyList.find((faculty) => faculty.id === item.head_faculty_id)?.name || "Unassigned"}`;
    if ("dept_id" in item) return data.departments.find((department) => department.id === item.dept_id && "name" in department) ? recordTitle(data.departments.find((department) => department.id === item.dept_id)!) : "Department not found";
    return recordDescription(item);
  };
  const rows = data[resource];
  const baseRows = rows.filter((item) =>
    `${item.id} ${recordTitle(item)} ${description(item)}`.toLowerCase().includes(search.toLowerCase()) &&
    (!dayFilter || ("day" in item && item.day === dayFilter)),
  );
  const statusOptions: string[] = Array.from(new Set<string>(rows.map((item) => status(item))));
  const effectiveStatusFilter = statusFilter && statusOptions.includes(statusFilter) ? statusFilter : '';
  const visibleRows = baseRows
    .filter((item) => !effectiveStatusFilter || status(item) === effectiveStatusFilter)
    .slice()
    .sort((a, b) => {
      if (sortBy === 'SCHEDULE' && 'day' in a && 'day' in b) {
        const dayDiff = DAY_ORDER.indexOf(a.day.toUpperCase()) - DAY_ORDER.indexOf(b.day.toUpperCase());
        if (dayDiff !== 0) return dayDiff;
        const pA = 'period' in a ? (a.period ?? 99) : 99;
        const pB = 'period' in b ? (b.period ?? 99) : 99;
        if (pA !== pB) return pA - pB;
      }
      if (sortBy === 'STATUS') {
        const stDiff = status(a).localeCompare(status(b));
        if (stDiff !== 0) return stDiff;
      }
      if (sortBy === 'TITLE_DESC') {
        return recordTitle(b).localeCompare(recordTitle(a), undefined, { numeric: true });
      }
      if (sortBy === 'TITLE_ASC') {
        return recordTitle(a).localeCompare(recordTitle(b), undefined, { numeric: true });
      }
      return 0;
    });
  const pageCount = Math.max(1, Math.ceil(visibleRows.length / pageSize));
  const displayedPage = Math.min(currentPage, pageCount);
  const pageRows = visibleRows.slice((displayedPage - 1) * pageSize, displayedPage * pageSize);
  const hasActiveFilters = Boolean(search || dayFilter || effectiveStatusFilter);
  const clearFilters = () => { setSearch(''); setDayFilter(''); setStatusFilter(''); setCurrentPage(1); };
  const sectionOptions = useMemo(() => [...sectionList].sort((a, b) => a.name.localeCompare(b.name)), [sectionList]);
  const fieldOptions = (key: string): FieldOption[] => {
    if (key === "dept_id") return data.departments.map((item) => ({ value: String(item.id), label: recordTitle(item) }));
    if (key === "head_faculty_id") return facultyList.map((item) => ({ value: String(item.id), label: item.name }));
    if (key === "primary_section_id") return sectionOptions.map((item) => ({ value: String(item.id), label: item.name }));
    if (key === "designated_room_id") return roomList.map((item) => ({ value: String(item.id), label: `${item.code} · ${item.capacity} seats` }));
    return [];
  };

  useEffect(() => {
    const refreshForSessionChange = () => {
      // Discard institution-scoped view/edit state immediately. The API cache
      // is invalidated by the same auth event before this component reloads.
      periodConfigLoadGeneration.current += 1;
      setPeriodConfigsLoading(false);
      setPeriodConfigsError(null);
      setData({ departments: [], branches: [], academicYears: [], cohorts: [], locks: [], timeSlots: [] });
      setPeriodConfigs([]);
      setCalendarAcademicYearId(null);
      setResource("departments");
      setEditorOpen(false);
      setEditingId(null);
      setDraft({ ...initialDrafts.departments });
      setMutationError(null);
      setNotice(null);
      setSearch("");
      setDayFilter("");
      setStatusFilter("");
      setCurrentPage(1);
      setSessionRevision((current) => current + 1);
      void loadData();
    };
    window.addEventListener(AUTH_STATE_EVENT, refreshForSessionChange);
    return () => window.removeEventListener(AUTH_STATE_EVENT, refreshForSessionChange);
  }, [loadData, setDraft]);

  const beginEdit = (item: MasterRecord) => {
    if (!confirmDiscardMasterChanges()) return;
    const values: Draft = { ...item } as unknown as Draft;
    if (resource === "cohorts" && "secondary_section_names" in item) values.secondary_section_names = item.secondary_section_names.join(", ");
    if (resource === "timeSlots" && "period" in item) values.period = item.period ?? "";
    for (const key of ["head_faculty_id", "target_year_level", "primary_section_id", "designated_room_id"]) {
      if (values[key] === null || values[key] === undefined) values[key] = "";
    }
    resetDraft(values);
    setEditingId(item.id);
    setEditorOpen(true);
    setMemberSearch("");
    setMutationError(null);
  };

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSaving || isDeleting) return;
    setIsSaving(true);
    setMutationError(null);
    const text = (key: string) => String(draft[key] ?? "").trim();
    const optionalNumber = (key: string) => text(key) ? Number(text(key)) : null;
    try {
      switch (resource) {
        case "departments": {
          const body = { expected_updated_at: text("updated_at") || undefined, code: text("code"), name: text("name"), head_faculty_id: optionalNumber("head_faculty_id"), program_type: text("program_type") || null };
          if (editingId) await timetableApi.updateDepartment(editingId, body); else await timetableApi.createDepartment(body);
          break;
        }
        case "branches": {
          const body = { expected_updated_at: text("updated_at") || undefined, code: text("code"), name: text("name"), dept_id: Number(draft.dept_id) };
          if (editingId) await timetableApi.updateBranch(editingId, body); else await timetableApi.createBranch(body);
          break;
        }
        case "academicYears": {
          const body = { expected_updated_at: text("updated_at") || undefined, year: Number(draft.year), semester: Number(draft.semester), label: text("label") || null, is_current: Boolean(draft.is_current), start_date: text("start_date") || null, end_date: text("end_date") || null };
          if (editingId) await timetableApi.updateAcademicYear(editingId, body); else await timetableApi.createAcademicYear(body);
          break;
        }
        case "cohorts": {
          const primaryId = optionalNumber("primary_section_id");
          const primaryName = sectionOptions.find((item) => item.id === primaryId)?.name || text("primary_section_name");
          const body = { expected_updated_at: text("updated_at") || undefined, code: text("code"), primary_section_id: primaryId, primary_section_name: primaryName, secondary_section_names: text("secondary_section_names").split(",").map((item) => item.trim()).filter(Boolean), subject_code: text("subject_code"), subject_name: text("subject_name") || null, designated_room_id: optionalNumber("designated_room_id"), designated_room_code: roomList.find((item) => item.id === optionalNumber("designated_room_id"))?.code || null, room_capacity_needed: Number(draft.room_capacity_needed), is_active: Boolean(draft.is_active) };
          if (editingId) await timetableApi.updateCombinedCohort(editingId, body); else await timetableApi.createCombinedCohort(body);
          break;
        }
        case "locks": {
          const body = { expected_updated_at: text("updated_at") || undefined, lock_type: text("lock_type"), day: text("day"), period: Number(draft.period), target_year_level: optionalNumber("target_year_level"), description: text("description") || null, is_active: Boolean(draft.is_active) };
          if (editingId) await timetableApi.updateSlotLock(editingId, body); else await timetableApi.createSlotLock(body);
          break;
        }
        case "timeSlots": {
          const body = { expected_updated_at: text("updated_at") || undefined, day: text("day"), period: optionalNumber("period"), slot_label: text("slot_label") || null, start_time: text("start_time"), end_time: text("end_time"), is_blocked: Boolean(draft.is_blocked) };
          if (editingId) await timetableApi.updateConfiguredTimeSlot(editingId, body); else await timetableApi.createConfiguredTimeSlot(body);
          break;
        }
      }
      setNotice(`${resourceLabels[resource]} ${editingId ? "updated" : "created"} successfully.`);
      setEditorOpen(false);
      resetEditor();
      await loadData();
    } catch (error: unknown) {
      setMutationError(messageFor(error));
    } finally {
      setIsSaving(false);
    }
  };

  const remove = async (item: MasterRecord) => {
    if (isSaving || isDeleting) return;
    setMutationError(null);
    setIsDeleting(true);
    try {
      if (!await confirmMasterDeletion(historyTables[resource], item.id, recordTitle(item))) return;
      switch (resource) {
        case "departments": await timetableApi.deleteDepartment(item.id); break;
        case "branches": await timetableApi.deleteBranch(item.id); break;
        case "academicYears": await timetableApi.deleteAcademicYear(item.id); break;
        case "cohorts": await timetableApi.deleteCombinedCohort(item.id); break;
        case "locks": await timetableApi.deleteSlotLock(item.id); break;
        case "timeSlots": await timetableApi.deleteConfiguredTimeSlot(item.id); break;
      }
      if (editingId === item.id) { setEditorOpen(false); resetEditor(); }
      setNotice("Record deleted successfully.");
      await loadData();
    } catch (error: unknown) {
      setMutationError(messageFor(error));
    } finally {
      setIsDeleting(false);
    }
  };

  const setField = (key: string, value: string | number | boolean) => setDraft((current) => {
    const next = { ...current, [key]: value };
    if (key === 'primary_section_id') {
      const primaryName = sectionOptions.find((section) => section.id === Number(value))?.name;
      next.secondary_section_names = String(current.secondary_section_names ?? '').split(',').map((name) => name.trim()).filter((name) => name && name !== primaryName).join(', ');
    }
    return next;
  });
  const renderTextField = (key: string, label: string, type = "text", required = false, wide = false) => (
    <label key={key} className={`it-field${wide ? " it-form-wide" : ""}`}>{label}<input type={type} required={required} value={String(draft[key] ?? "")} onChange={(event) => setField(key, type === "number" && event.target.value ? Number(event.target.value) : event.target.value)} /></label>
  );
  const renderSelectField = (key: string, label: string, options: FieldOption[], required = false, optionalLabel?: string, wide = false) => {
    if (key === "target_year_level") {
      return <label key={key} className="it-field">Year scope (blank for all)<input type="number" min={1} step={1} value={String(draft[key] ?? "")} onChange={(event) => setField(key, event.target.value ? Number(event.target.value) : "")} /></label>;
    }
    const query = referenceSearch[key] || "";
    const matches = options.filter((option) => `${option.label} ${option.value}`.toLowerCase().includes(query.toLowerCase()));
    const selected = options.find((option) => option.value === String(draft[key] ?? ""));
    const visibleOptions = selected && !matches.some((option) => option.value === selected.value) ? [selected, ...matches] : matches;
    const selectId = `master-reference-${key}`;
    return <div key={key} className={`it-field${wide ? " it-form-wide" : ""}`}><label htmlFor={selectId}>{label}</label>{options.length >= 40 ? (
      <div className="grid gap-1.5 sm:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
        <input type="search" aria-label={`Search ${label}`} placeholder={`Search ${label.toLowerCase()}…`} value={query} onChange={(event) => setReferenceSearch((current) => ({ ...current, [key]: event.target.value }))} />
        <select id={selectId} aria-label={label} required={required} value={String(draft[key] ?? "")} onChange={(event) => setField(key, event.target.value)}>
          <option value="">{required ? `Choose ${label.toLowerCase()}` : optionalLabel || "Not set"}</option>
          {visibleOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select>
      </div>
    ) : (
      <select id={selectId} aria-label={label} required={required} value={String(draft[key] ?? "")} onChange={(event) => setField(key, event.target.value)}>
        <option value="">{required ? `Choose ${label.toLowerCase()}` : optionalLabel || "Not set"}</option>
        {visibleOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
    )}</div>;
  };
  const renderBooleanField = (key: string, label: string, wide = false) => <label key={key} className={`it-checkbox${wide ? " it-form-wide" : ""}`}><input type="checkbox" checked={Boolean(draft[key])} onChange={(event) => setField(key, event.target.checked)} />{label}</label>;
  const fields = () => {
    switch (resource) {
      case "departments": return <>{renderTextField("code", "Department code", "text", true)}{renderTextField("program_type", "Program type")}{renderTextField("name", "Department name", "text", true, true)}{renderSelectField("head_faculty_id", "Department head", fieldOptions("head_faculty_id"), false, "Unassigned", true)}</>;
      case "branches": return <>{renderTextField("code", "Branch code", "text", true)}{renderTextField("name", "Branch name", "text", true)}{renderSelectField("dept_id", "Department", fieldOptions("dept_id"), true, undefined, true)}</>;
      case "academicYears": return <>{renderTextField("year", "Starting calendar year", "number", true)}{renderSelectField("semester", "Semester", [{ value: "1", label: "Semester I" }, { value: "2", label: "Semester II" }, { value: "3", label: "Summer / other" }], true)}{renderTextField("label", "Display label", "text", false, true)}{renderTextField("start_date", "Start date", "date")}{renderTextField("end_date", "End date", "date")}{renderBooleanField("is_current", "Current academic period", true)}</>;
      case "cohorts": {
        const selectedSecondaryNames = String(draft.secondary_section_names ?? "").split(",").map((name) => name.trim()).filter(Boolean);
        const unresolved = selectedSecondaryNames.filter((name) => !sectionOptions.some((section) => section.name === name));
        const cohortMembers = sectionOptions.filter((section) => section.id === Number(draft.primary_section_id) || selectedSecondaryNames.includes(section.name));
        const enrollment = cohortMembers.reduce((total, section) => total + Number(section.strength || 0), 0);
        const requiredCapacity = Number(draft.room_capacity_needed || 0);
        const selectedRoom = roomList.find((room) => room.id === Number(draft.designated_room_id));
        const enrollmentShortfall = requiredCapacity > 0 && requiredCapacity < enrollment;
        const venueShortfall = selectedRoom && requiredCapacity > selectedRoom.capacity;
        return <>
        {renderTextField("code", "Cohort code", "text", true)}
        {renderTextField("room_capacity_needed", "Required cohort capacity", "number", true)}
        {renderSelectField("primary_section_id", "Primary section", fieldOptions("primary_section_id"), true, undefined, true)}
        <div className="it-member-picker"><div className="flex flex-wrap items-center justify-between gap-2"><label className="text-xs font-semibold text-[var(--color-text-primary)]" htmlFor="cohort-member-search">Additional sections</label><span className="it-note !m-0 text-xs tabular-nums">{selectedSecondaryNames.length} selected · {enrollment} total students</span></div><input id="cohort-member-search" className="mt-1.5 !h-9 !min-h-0 !py-0 text-xs" type="search" placeholder="Search section names…" value={memberSearch} onChange={(event) => setMemberSearch(event.target.value)} /><div className="it-member-list">{sectionOptions.filter((section) => section.id !== Number(draft.primary_section_id) && section.name.toLowerCase().includes(memberSearch.toLowerCase())).map((section) => {
          const selected = String(draft.secondary_section_names ?? "").split(",").map((name) => name.trim()).filter(Boolean);
          return <label className="it-checkbox" key={section.id}><input type="checkbox" checked={selected.includes(section.name)} onChange={(event) => setField("secondary_section_names", (event.target.checked ? [...selected, section.name] : selected.filter((name) => name !== section.name)).join(", "))} /><span className="truncate">{section.name}</span><span className="it-nav-count">{section.strength}</span></label>;
        })}</div>{selectedSecondaryNames.length > 0 && <div className="it-member-chips">{selectedSecondaryNames.map((name) => <button type="button" key={name} className="it-button it-member-chip" aria-label={`Remove ${name} from additional sections`} onClick={() => setField('secondary_section_names', selectedSecondaryNames.filter((value) => value !== name).join(', '))}>{name}<X size={12} aria-hidden="true" /></button>)}</div>}</div>
        {unresolved.length > 0 && <p role="alert" className="it-notice it-form-wide !mb-0 text-xs">Unresolved stored section names: {unresolved.join(', ')}. Select the correct canonical members above before saving.</p>}
        {renderSelectField("subject_code", "Shared course", subjectList.map((subject) => ({ value: subject.code, label: `${subject.code} · ${subject.full_name}` })), true, undefined, true)}
        {renderSelectField("designated_room_id", "Designated venue", fieldOptions("designated_room_id"), false, "No designated venue", true)}
        <div className="it-form-wide space-y-1.5">
          {enrollmentShortfall && <p role="alert" className="it-notice !mb-0 text-xs">Required capacity ({requiredCapacity}) is below selected enrollment ({enrollment}). Increase the required capacity or revise the selected sections.</p>}
          {venueShortfall && <p role="alert" className="it-notice !mb-0 text-xs">Venue capacity ({selectedRoom.capacity}) is below the required cohort capacity ({requiredCapacity}). Choose a larger venue or lower the requirement after reviewing enrollment.</p>}
          {selectedRoom && !venueShortfall && <p role="status" className="it-note !mt-0 text-xs text-emerald-700 dark:text-emerald-300">{selectedRoom.code} fits the required capacity ({selectedRoom.capacity} seats).</p>}
        </div>
        {renderBooleanField("is_active", "Active cohort", true)}
      </>; }
      case "locks": {
        const protectedEdit = editingId !== null && hardSlotLockTypes.has(String(draft.lock_type).toUpperCase());
        return protectedEdit ? <><p role="status" className="it-notice it-form-wide !mb-0">This is a protected timetable rule. Its type, day, period, scope, and active state cannot be changed here.</p>{renderTextField("description", "Description", "text", false, true)}</> : <>{renderSelectField("lock_type", "Lock type", ["MINORS_HONORS", "COUNSELLING", "LIBRARY", "SELF_LEARNING", "SL_EL", "MAINTENANCE", "OTHER"].map((value) => ({ value, label: value.replaceAll("_", " ") })), true)}{renderSelectField("day", "Day", ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"].map((value) => ({ value, label: value })), true)}{renderSelectField("period", "Period", Array.from({ length: MAX_CALENDAR_PERIODS }, (_, index) => ({ value: String(index + 1), label: `Period ${index + 1}` })), true)}{renderSelectField("target_year_level", "Year scope", [], false, "All years")}{renderTextField("description", "Description", "text", false, true)}{renderBooleanField("is_active", "Lock is active", true)}</>;
      }
      case "timeSlots": return <>{renderSelectField("day", "Day", ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"].map((value) => ({ value, label: value })), true)}<label className="it-field">Time-slot period<select value={String(draft.period ?? "")} onChange={(event) => { const value = event.target.value; if (value === "0") setDraft((current) => ({ ...current, period: 0, slot_label: "TEA BREAK", is_blocked: true })); else if (value) setDraft((current) => ({ ...current, period: Number(value), slot_label: `P${value}`, is_blocked: false })); else setField("period", ""); }} ><option value="">No period number</option><option value="0">0 · Blocked interval (tea break)</option>{Array.from({ length: MAX_CALENDAR_PERIODS }, (_, index) => <option key={index + 1} value={index + 1}>Period {index + 1}</option>)}</select></label>{renderTextField("slot_label", "Slot label")}<div className="flex items-end pb-0.5">{renderBooleanField("is_blocked", "Blocked from scheduling")}</div>{renderTextField("start_time", "Starts at", "time", true)}{renderTextField("end_time", "Ends at", "time", true)}</>;
    }
  };

  const chooseResource = (key: SidebarKey) => {
    if (isSaving || isDeleting || !confirmDiscardMasterChanges()) return;
    if (key === 'advanced') {
      setShowAdvanced(true);
      setEditorOpen(false);
      setNotice(null);
      return;
    }
    setShowAdvanced(false);
    setResource(key); resetEditor(key); setEditorOpen(false); setSearch(""); setDayFilter(""); setStatusFilter(""); setCurrentPage(1); setNotice(null);
  };
  const addRecord = () => { if (confirmDiscardMasterChanges()) { resetEditor(); setEditorOpen(true); } };
  const selectedCalendarYear = (data.academicYears as AcademicYearMaster[]).find((year) => year.id === calendarAcademicYearId);
  const selectedCalendarYearLabel = selectedCalendarYear
    ? selectedCalendarYear.label || `Year ${selectedCalendarYear.year} · Semester ${selectedCalendarYear.semester}`
    : 'institution-wide default';
  const calendarSourcesUnavailable = unavailableResources.includes('timeSlots') || unavailableResources.includes('academicYears') || periodConfigsLoading || Boolean(periodConfigsError);
  const categoryCountLabel = (key: ResourceKey) => isLoading
    ? '…'
    : unavailableResources.includes(key)
      ? '—'
      : data[key].length;
  return (
    <section className="it-workspace" aria-labelledby="institutional-config-title">
      <header className="it-header"><div><h2 id="institutional-config-title" className="it-heading">Institution &amp; time configuration</h2><p className="it-description">Academic structure, shared classes and the teaching week.</p></div><nav aria-label="Related configuration pages" className="it-actions"><Link href="/settings" className="it-button">System settings</Link><Link href="/constraints" className="it-button">Constraint definitions</Link></nav></header>
      <div className="it-layout">
        <nav className="it-sidebar" aria-label="Institutional master categories">
          {[{ title: 'Academic structure', keys: ['departments', 'branches', 'academicYears', 'cohorts'] as ResourceKey[] }, { title: 'Teaching calendar', keys: ['locks', 'timeSlots'] as ResourceKey[] }].map((group) => <div key={group.title} className="it-nav-group"><span className="it-kicker">{group.title}</span>{group.keys.map((key) => { const Icon = categoryIcons[key]; return <button key={key} type="button" aria-pressed={!showAdvanced && resource === key} disabled={isSaving || isDeleting} onClick={() => chooseResource(key)} className="it-nav-button"><Icon aria-hidden="true" /><span>{resourceLabels[key]}</span><span className="it-nav-count">{categoryCountLabel(key)}</span></button>; })}</div>)}
          <div className="it-nav-group border-t border-[var(--color-border)] pt-3">
            <span className="it-kicker">Optional</span>
            <button
              type="button"
              aria-pressed={showAdvanced}
              disabled={isSaving || isDeleting}
              onClick={() => chooseResource('advanced')}
              className="it-nav-button"
            >
              <Globe2 aria-hidden="true" />
              <span>Advanced setup</span>
            </button>
          </div>
        </nav>
        <div className="min-w-0">
          <label className="it-field it-mobile-category">Configuration category<select value={showAdvanced ? 'advanced' : resource} onChange={(event) => chooseResource(event.target.value as SidebarKey)} disabled={isSaving || isDeleting}>{(Object.keys(resourceLabels) as ResourceKey[]).map((key) => <option key={key} value={key}>{resourceLabels[key]} · {categoryCountLabel(key)}</option>)}<option value="advanced">Advanced setup (optional)</option></select></label>
          {loadError && <div role="alert" className="it-notice it-notice-error"><span className="flex-1">{loadError}</span><button type="button" onClick={() => void loadData()} className="it-button"><RefreshCw />Retry</button></div>}
          {notice && <div role="status" className="it-notice it-notice-success"><CheckCircle2 aria-hidden="true" /><span>{notice}</span><button type="button" aria-label="Dismiss confirmation" className="it-button it-button-quiet ml-auto" onClick={() => setNotice(null)}><X size={16} /></button></div>}
          {mutationError && !editorOpen && <div role="alert" className="it-notice it-notice-error">{mutationError}</div>}
          {showAdvanced ? (
            <MultiCampusHierarchyDrawer
              key={`hierarchy-drawer-${sessionRevision}`}
              embedded
              hideMovedTabs
              departments={data.departments as DepartmentMaster[]}
              academicYears={data.academicYears as AcademicYearMaster[]}
              sectionList={sectionList}
              subjectList={subjectList}
              onMutated={loadData}
            />
          ) : <>
          {resource === 'timeSlots' && (
            <div className="mb-4 space-y-3">
              <div className="flex flex-wrap items-end justify-between gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] p-3">
                <label className="it-field min-w-[240px] max-w-md flex-1">
                  Academic period calendar
                  <select value={calendarAcademicYearId ?? ''} onChange={(event) => setCalendarAcademicYearId(event.target.value ? Number(event.target.value) : null)}>
                    <option value="">Institution-wide default calendar</option>
                    {(data.academicYears as AcademicYearMaster[]).map((year) => (
                      <option key={year.id} value={year.id}>
                        {year.label || `Year ${year.year} · Semester ${year.semester}`}{year.is_current ? ' · Current' : ''}
                      </option>
                    ))}
                  </select>
                </label>
                <nav className="it-section-tabs !border-t-0 !pt-0 flex-nowrap overflow-x-auto" aria-label="Time slot tools">
                  {([
                    ['builder', 'Calendar builder'],
                    ['preview', 'Weekly preview'],
                    ['audit', 'Audit'],
                    ['profiles', 'Overrides (optional)'],
                    ['legacy', `Legacy slots (${unavailableResources.includes('timeSlots') ? '—' : data.timeSlots.length})`],
                  ] as Array<[TimeSlotTabKey, string]>).map(([key, label]) => (
                    <button
                      key={key}
                      type="button"
                      aria-pressed={timeSlotTab === key}
                      onClick={() => setTimeSlotTab(key)}
                      className="whitespace-nowrap !px-3 !py-2 text-xs shrink-0"
                    >
                      {label}
                    </button>
                  ))}
                </nav>
              </div>
              <p className="it-note !mt-0">
                Active scope: <strong>{selectedCalendarYearLabel}</strong>. Years without a scoped grid use the institution default.
              </p>
            </div>
          )}
          {resource === 'timeSlots' && timeSlotTab === 'builder' && <YearShiftCalendarEditor
            key={`calendar-${sessionRevision}`}
            academicYearId={calendarAcademicYearId}
            academicYearLabel={selectedCalendarYearLabel}
            sourceUnavailable={calendarSourcesUnavailable}
            onSaved={async () => { await refreshPeriodConfigs(); await loadData(); }}
          />}
          {resource === 'timeSlots' && timeSlotTab === 'audit' && <CalendarAuditPanel academicYears={data.academicYears as AcademicYearMaster[]} />}
          {resource === 'timeSlots' && periodConfigsError && <div role="alert" className="it-notice it-notice-error mt-3">
            <span className="flex-1">Period configurations could not be loaded: {periodConfigsError}</span>
            <button type="button" className="it-button" disabled={periodConfigsLoading} onClick={() => void refreshPeriodConfigs()}>
              {periodConfigsLoading ? 'Retrying…' : 'Retry period configuration'}
            </button>
          </div>}
          {resource === 'timeSlots' && timeSlotTab === 'profiles' && (
            <div className="space-y-4">
              <div role="note" className="it-notice text-xs">
                <span>
                  <strong>Moved into parent tabs:</strong> You can now edit room equipment/shifts inside <strong>People &amp; Places → Venues</strong> and section shift/batches/regulation inside <strong>Academic Setup → Sections</strong>. Use this panel only for quick bulk lookups.
                </span>
              </div>
              <ShiftProfileEditor
                key={`profiles-${sessionRevision}`}
                academicYearId={calendarAcademicYearId}
                academicYearLabel={selectedCalendarYearLabel}
                sectionList={sectionList}
                roomList={roomList}
              />
              <details className="it-panel">
                <summary className="cursor-pointer list-none px-4 py-3 text-sm font-semibold text-[var(--color-text-primary)]">
                  Optional metadata: Section campus, program &amp; regulation
                </summary>
                <div className="border-t border-[var(--color-border)]">
                  <SectionHierarchyProfileEditor
                    key={`hierarchy-profile-${sessionRevision}`}
                    academicYearId={calendarAcademicYearId}
                    sectionList={sectionList}
                  />
                </div>
              </details>
            </div>
          )}
          {(resource === 'locks' || (resource === 'timeSlots' && timeSlotTab === 'preview')) && (
            <InstitutionCalendarPreview
              defaultOpen={resource === 'timeSlots' && timeSlotTab === 'preview'}
              slots={data.timeSlots.filter((item): item is ConfiguredTimeSlot => 'start_time' in item)}
              locks={data.locks.filter((item): item is InstitutionalSlotLockMaster => 'lock_type' in item)}
              periodConfigs={periodConfigs}
            />
          )}
          {resource === 'timeSlots' && timeSlotTab === 'legacy' && (
            <div role="note" className="it-notice mb-3">
              <span>
                <strong>Legacy fallback table below:</strong> Year- and shift-specific teaching schedules and breaks are managed under <strong>Calendar builder</strong>. Rows below only apply to legacy institution-wide defaults.
              </span>
            </div>
          )}
          {(resource !== 'timeSlots' || timeSlotTab === 'legacy') && (
          <div className="it-panel">
            <div className="it-panel-top it-header mb-0">
              <div>
                <div className="it-actions">
                  <h3 className="it-heading">{resource === 'timeSlots' ? 'Legacy institution-wide time slots' : resourceLabels[resource]}</h3>
                  <span className="it-badge">{unavailableResources.includes(resource) ? 'Count unavailable' : `${rows.length} ${rows.length === 1 ? 'record' : 'records'}`}</span>
                </div>
                <p className="it-description">{resource === 'timeSlots' ? 'Shared institution-wide fallback records. Use Calendar builder for academic-period-specific grids and breaks.' : categoryInfo[resource].description}</p>
              </div>
              <button type="button" disabled={isSaving || isDeleting || isLoading || (resource === 'timeSlots' && unavailableResources.includes('timeSlots'))} onClick={addRecord} className="it-button it-button-primary">
                <Plus aria-hidden="true" />Add {resource === 'timeSlots' ? 'legacy slot' : categoryInfo[resource].singular}
              </button>
            </div>
            {(rows.length > 5 || hasActiveFilters) && (
            <div className="border-b border-[var(--color-border)] bg-[var(--color-card)] px-5 py-3 space-y-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <label className="it-search">
                  <Search aria-hidden="true" />
                  <span className="sr-only">Search records</span>
                  <input value={search} onChange={(event) => { setSearch(event.target.value); setCurrentPage(1); }} type="search" placeholder={`Search ${resourceLabels[resource].toLowerCase()}…`} />
                  {search && (
                    <button type="button" aria-label="Clear search" onClick={() => { setSearch(''); setCurrentPage(1); }} className="text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)]">
                      <X size={14} aria-hidden="true" />
                    </button>
                  )}
                </label>
                {(resource === 'locks' || resource === 'timeSlots') && (
                  <select aria-label="Filter records by day" className="!w-auto !h-9 !min-h-0 !py-0 text-xs" value={dayFilter} onChange={(event) => { setDayFilter(event.target.value); setCurrentPage(1); }}>
                    <option value="">All days</option>
                    {DAY_ORDER.map((day) => <option key={day} value={day}>{day}</option>)}
                  </select>
                )}
                <select aria-label="Sort records" className="!w-auto !h-9 !min-h-0 !py-0 text-xs" value={sortBy} onChange={(event) => { setSortBy(event.target.value as InstSortKey); setCurrentPage(1); }}>
                  <option value="TITLE_ASC">Sort: Name A–Z</option>
                  <option value="TITLE_DESC">Sort: Name Z–A</option>
                  {(resource === 'locks' || resource === 'timeSlots') && <option value="SCHEDULE">Sort: Day &amp; period</option>}
                  <option value="STATUS">Sort: Status</option>
                  <option value="DEFAULT">Sort: Original order</option>
                </select>
                <button
                  type="button"
                  disabled={visibleRows.length === 0}
                  onClick={() => downloadCsv(
                    `institution-${resource}.csv`,
                    ['ID', 'Record', 'Details', 'Status'],
                    visibleRows.map((item) => [item.id, recordTitle(item), description(item), status(item)]),
                  )}
                  className="it-button !min-h-9 !px-2.5 text-xs"
                >
                  <Download size={14} aria-hidden="true" />
                  <span>Export CSV</span>
                </button>
                <div className="inline-flex rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-0.5" role="group" aria-label="View mode">
                  <button
                    type="button"
                    aria-label="Card view"
                    aria-pressed={viewMode === 'cards'}
                    onClick={() => setViewMode('cards')}
                    className={`rounded-md p-1.5 transition-colors ${viewMode === 'cards' ? 'bg-[var(--color-card)] text-[var(--color-primary)] dark:text-indigo-300 shadow-xs' : 'text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)]'}`}
                  >
                    <LayoutGrid size={14} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    aria-label="Table view"
                    aria-pressed={viewMode === 'table'}
                    onClick={() => setViewMode('table')}
                    className={`rounded-md p-1.5 transition-colors ${viewMode === 'table' ? 'bg-[var(--color-card)] text-[var(--color-primary)] dark:text-indigo-300 shadow-xs' : 'text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)]'}`}
                  >
                    <List size={14} aria-hidden="true" />
                  </button>
                </div>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by status">
                  {statusOptions.length > 1 && (
                    <>
                      <button
                        type="button"
                        aria-pressed={!effectiveStatusFilter}
                        onClick={() => { setStatusFilter(''); setCurrentPage(1); }}
                        className={`it-button !min-h-7 !px-2.5 !py-0 !rounded-full text-xs ${!effectiveStatusFilter ? 'it-button-primary' : ''}`}
                      >
                        All ({baseRows.length})
                      </button>
                      {statusOptions.map((opt) => {
                        const optCount = baseRows.filter((item) => status(item) === opt).length;
                        return (
                          <button
                            key={opt}
                            type="button"
                            aria-pressed={effectiveStatusFilter === opt}
                            onClick={() => { setStatusFilter(opt); setCurrentPage(1); }}
                            className={`it-button !min-h-7 !px-2.5 !py-0 !rounded-full text-xs ${effectiveStatusFilter === opt ? 'it-button-primary' : ''}`}
                          >
                            {opt} ({optCount})
                          </button>
                        );
                      })}
                    </>
                  )}
                  <span className="text-xs tabular-nums text-[var(--color-text-muted)] ml-1">
                    {visibleRows.length} {hasActiveFilters ? `of ${rows.length} matching` : 'total'}
                  </span>
                </div>
                {hasActiveFilters && (
                  <button type="button" onClick={clearFilters} className="text-xs font-semibold text-[var(--color-primary)] dark:text-indigo-300 hover:underline cursor-pointer">
                    Clear filters
                  </button>
                )}
              </div>
            </div>
            )}
            {isLoading ? <p role="status" className="it-empty">Loading institutional records…</p> : unavailableResources.includes(resource) ? <div className="it-empty"><strong>{resourceLabels[resource]} could not be loaded</strong><p>Retry the load above to confirm whether records exist.</p></div> : visibleRows.length === 0 ? <div className="it-empty"><strong>{rows.length ? 'No matching records' : `No ${resourceLabels[resource].toLowerCase()} yet`}</strong><p>{rows.length ? 'Try a different search or filter.' : `Add the first ${categoryInfo[resource].singular} to get started.`}</p>{rows.length > 0 && hasActiveFilters && <button type="button" className="it-button mt-3" onClick={clearFilters}>Clear filters</button>}</div> : viewMode === 'cards' ? (
              <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-3">
                {pageRows.map((item) => {
                  const protectedLock = resource === 'locks' && 'lock_type' in item && hardSlotLockTypes.has(item.lock_type.toUpperCase());
                  return (
                    <article key={item.id} className="flex flex-col justify-between gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5">
                      <div className="space-y-1">
                        <div className="flex items-start justify-between gap-2">
                          <p className="it-record-title text-sm">{recordTitle(item)}</p>
                          <span className={`it-badge shrink-0 ${protectedLock ? 'it-badge-protected' : ''}`}>{protectedLock && <ShieldCheck aria-hidden="true" />}{status(item)}</span>
                        </div>
                        <p className="it-record-meta text-xs">{description(item)}</p>
                      </div>
                      <div className="flex items-center justify-end gap-1 border-t border-[var(--color-border-subtle)] pt-2">
                        <button type="button" disabled={isSaving || isDeleting} onClick={() => beginEdit(item)} className="it-button it-button-quiet !min-h-8 text-xs">Edit</button>
                        <button type="button" aria-label={`Delete ${recordTitle(item)}`} title={protectedLock ? 'Protected institutional rule' : 'Review dependencies and delete'} disabled={protectedLock || isSaving || isDeleting} onClick={() => void remove(item)} className="it-button it-button-quiet it-button-danger !min-h-8"><Trash2 aria-hidden="true" /></button>
                      </div>
                    </article>
                  );
                })}
              </div>
            ) : <table className="it-table"><thead><tr><th scope="col">Record</th><th scope="col">Status</th><th scope="col" className="text-right">Actions</th></tr></thead><tbody>{pageRows.map((item) => { const protectedLock = resource === 'locks' && 'lock_type' in item && hardSlotLockTypes.has(item.lock_type.toUpperCase()); return <tr key={item.id}><td><p className="it-record-title">{recordTitle(item)}</p><p className="it-record-meta">{description(item)}</p></td><td><span className={`it-badge ${protectedLock ? 'it-badge-protected' : ''}`}>{protectedLock && <ShieldCheck aria-hidden="true" />}{status(item)}</span></td><td><div className="it-row-actions"><button type="button" disabled={isSaving || isDeleting} onClick={() => beginEdit(item)} className="it-button it-button-quiet">Edit</button><button type="button" aria-label={`Delete ${recordTitle(item)}`} title={protectedLock ? 'Protected institutional rule' : 'Review dependencies and delete'} disabled={protectedLock || isSaving || isDeleting} onClick={() => void remove(item)} className="it-button it-button-quiet it-button-danger"><Trash2 aria-hidden="true" /></button></div></td></tr>; })}</tbody></table>}
            {visibleRows.length > pageSize && (
              <nav aria-label="Record pages" className="it-pagination flex-wrap">
                <div className="flex items-center gap-2">
                  <span className="tabular-nums">{(displayedPage - 1) * pageSize + 1}–{Math.min(displayedPage * pageSize, visibleRows.length)} of {visibleRows.length}</span>
                  <select aria-label="Rows per page" className="!w-auto !h-8 !min-h-0 !py-0 text-xs" value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setCurrentPage(1); }}>
                    {[10, 25, 50].map((n) => <option key={n} value={n}>{n} / page</option>)}
                  </select>
                </div>
                {pageCount > 1 && (
                  <div className="it-actions">
                    <button type="button" disabled={displayedPage === 1} onClick={() => setCurrentPage(displayedPage - 1)} className="it-button !min-h-8">Previous</button>
                    <span className="tabular-nums">{displayedPage} / {pageCount}</span>
                    <button type="button" disabled={displayedPage === pageCount} onClick={() => setCurrentPage(displayedPage + 1)} className="it-button !min-h-8">Next</button>
                  </div>
                )}
              </nav>
            )}
          </div>
          )}
          <p className="it-note">Changes apply to shared institutional records. Review affected schedules after updating them.</p>
          </>}
        </div>
      </div>
      {editorOpen && <div className="it-overlay" onClick={(event) => { if (event.target === event.currentTarget) closeEditor(); }}><div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="institution-editor-title" aria-describedby="institution-editor-description" tabIndex={-1} className="it-dialog">
        <header className="it-dialog-head"><div><span className="it-kicker">{resourceLabels[resource]}</span><h3 id="institution-editor-title" className="it-heading">{editingId ? 'Edit' : 'Add'} {categoryInfo[resource].singular}</h3><p id="institution-editor-description" className="it-description">{categoryInfo[resource].description}</p></div><button type="button" aria-label="Close editor" disabled={isSaving || isDeleting} onClick={closeEditor} className="it-button it-button-quiet"><X aria-hidden="true" /></button></header>
        <form onSubmit={(event) => void submit(event)} className="contents"><div className="it-dialog-body">{mutationError && <div ref={mutationErrorRef} role="alert" tabIndex={-1} className="it-notice it-notice-error focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2">{mutationError}</div>}<fieldset disabled={isSaving || isDeleting} className="it-form-grid">{fields()}</fieldset>{resource === 'timeSlots' && (
          <p className="it-note">
            Teaching periods support P1–P{MAX_CALENDAR_PERIODS} across MON–SUN. Period 0 is reserved for blocked intervals. To apply a full preset grid, use <strong>Calendar builder</strong> instead of adding legacy rows individually.
          </p>
        )}{editingId !== null && <MasterRecordHistory key={`${resource}-${editingId}`} entityType={historyTables[resource]} entityId={editingId} />}</div><footer className="it-dialog-foot"><button type="button" disabled={isSaving || isDeleting} onClick={closeEditor} className="it-button">Cancel</button><button type="submit" disabled={isSaving || isDeleting || isLoading} className="it-button it-button-primary"><Save aria-hidden="true" />{isSaving ? 'Saving…' : editingId ? 'Save changes' : 'Create record'}</button></footer></form>
      </div></div>}
    </section>
  );
}
