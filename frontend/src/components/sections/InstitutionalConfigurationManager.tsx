"use client";

import { confirmMasterDeletion } from '@/lib/master-delete-review';
import { MasterRecordHistory } from "@/components/ui/MasterRecordHistory";
import { useDirtyForm, confirmDiscardMasterChanges } from "@/hooks/useDirtyForm";
import { formatApiError } from "@/lib/api-errors";
import { usePendingMasterMutation } from "@/hooks/useDirtyForm";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Building2, CalendarDays, Clock3, Layers3, Plus, RefreshCw, Save, Search, ShieldCheck, Trash2, X, CheckCircle2 } from "lucide-react";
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
const timeGridPresets = [
  { key: 'INDIAN_AICTE_6X8', label: 'India 6×8 (MON–SAT)', days: 'Monday–Saturday', periods: 8, shift: 'REGULAR' },
  { key: 'INTERNATIONAL_5X7_MWF', label: 'International 5×7 (MON–FRI)', days: 'Monday–Friday', periods: 7, shift: 'REGULAR' },
  { key: 'MIDDLE_EAST_SUN_THU', label: 'Middle East 5×7 (SUN–THU)', days: 'Sunday–Thursday', periods: 7, shift: 'REGULAR' },
  { key: 'DUAL_SHIFT_MORNING_EVENING', label: 'Dual Shift (6×12)', days: 'Monday–Saturday', periods: 12, shift: 'EVENING' },
] as const;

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
  return `${item.day} · ${item.period ? `P${item.period}` : item.slot_label || "Break"} · ${item.start_time}–${item.end_time}`;
}

function recordDescription(item: MasterRecord): string {
  if ("program_type" in item) return `${item.program_type || "Program type not set"} · Head: ${item.head_faculty_id ? `Faculty #${item.head_faculty_id}` : "Unassigned"}`;
  if ("dept_id" in item) return `Department #${item.dept_id}`;
  if ("year" in item) return `${item.start_date || "Start date not set"} – ${item.end_date || "End date not set"}${item.is_current ? " · Current" : ""}`;
  if ("primary_section_name" in item) return `${[item.primary_section_name, ...item.secondary_section_names].join(" + ")} · Room ${item.designated_room_code || "not set"} · ${item.room_capacity_needed} seats${item.is_active ? " · Active" : " · Inactive"}`;
  if ("lock_type" in item) return `${item.target_year_level ? `Year ${item.target_year_level}` : "All years"} · ${item.description || (item.is_active ? "Active" : "Inactive")}`;
  if ("is_blocked" in item) return item.is_blocked ? "Blocked institutional interval" : "Teaching period";
  return "Reference record";
}

export function InstitutionalConfigurationManager({ facultyList, roomList, sectionList, subjectList = [], initialCohortId = null }: InstitutionalConfigurationManagerProps) {
  const [resource, setResource] = useState<ResourceKey>("departments");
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
  const [pendingPreset, setPendingPreset] = useState<(typeof timeGridPresets)[number] | null>(null);
  const [calendarAcademicYearId, setCalendarAcademicYearId] = useState<number | null>(null);
  const [sessionRevision, setSessionRevision] = useState(0);
  const [memberSearch, setMemberSearch] = useState('');
  const [referenceSearch, setReferenceSearch] = useState<Record<string, string>>({});
  const [dayFilter, setDayFilter] = useState('');
  const closeEditor = () => {
    if (isSaving || isDeleting || !confirmDiscardMasterChanges()) return;
    setEditorOpen(false); setPendingPreset(null); resetEditor();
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

  const [search, setSearch] = useState("");
  const [currentPage, setCurrentPage] = useState(1);
  const rows = data[resource];
  const visibleRows = rows.filter((item) => `${item.id} ${recordTitle(item)} ${recordDescription(item)}`.toLowerCase().includes(search.toLowerCase()) && (!dayFilter || "day" in item && item.day === dayFilter));
  const pageCount = Math.max(1, Math.ceil(visibleRows.length / 10));
  const displayedPage = Math.min(currentPage, pageCount);
  const pageRows = visibleRows.slice((displayedPage - 1) * 10, displayedPage * 10);
  const sectionOptions = useMemo(() => [...sectionList].sort((a, b) => a.name.localeCompare(b.name)), [sectionList]);
  const fieldOptions = (key: string): FieldOption[] => {
    if (key === "dept_id") return data.departments.map((item) => ({ value: String(item.id), label: recordTitle(item) }));
    if (key === "head_faculty_id") return facultyList.map((item) => ({ value: String(item.id), label: item.name }));
    if (key === "primary_section_id") return sectionOptions.map((item) => ({ value: String(item.id), label: item.name }));
    if (key === "designated_room_id") return roomList.map((item) => ({ value: String(item.id), label: `${item.code} · ${item.capacity} seats` }));
    return [];
  };

  const resetEditor = (nextResource: ResourceKey = resource) => {
    setEditingId(null);
    resetDraft({ ...initialDrafts[nextResource] });
    setMutationError(null);
    setMemberSearch("");
    setReferenceSearch({});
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
      setPendingPreset(null);
      setEditingId(null);
      setDraft({ ...initialDrafts.departments });
      setMutationError(null);
      setNotice(null);
      setSearch("");
      setDayFilter("");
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
  const renderTextField = (key: string, label: string, type = "text", required = false) => (
    <label key={key} className="it-field">{label}<input type={type} required={required} value={String(draft[key] ?? "")} onChange={(event) => setField(key, type === "number" && event.target.value ? Number(event.target.value) : event.target.value)} /></label>
  );
  const renderSelectField = (key: string, label: string, options: FieldOption[], required = false, optionalLabel?: string) => {
    const query = referenceSearch[key] || "";
    const matches = options.filter((option) => `${option.label} ${option.value}`.toLowerCase().includes(query.toLowerCase()));
    const selected = options.find((option) => option.value === String(draft[key] ?? ""));
    const visibleOptions = selected && !matches.some((option) => option.value === selected.value) ? [selected, ...matches] : matches;
    const selectId = `master-reference-${key}`;
    return <div key={key} className="it-field"><label htmlFor={selectId}>{label}</label>{options.length >= 40 && <input type="search" aria-label={`Search ${label}`} placeholder={`Search ${label.toLowerCase()}…`} value={query} onChange={(event) => setReferenceSearch((current) => ({ ...current, [key]: event.target.value }))} />}<select id={selectId} aria-label={label} required={required} value={String(draft[key] ?? "")} onChange={(event) => setField(key, event.target.value)}>
      <option value="">{required ? `Choose ${label.toLowerCase()}` : optionalLabel || "Not set"}</option>
      {visibleOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
    </select></div>;
  };
  const renderBooleanField = (key: string, label: string) => <label key={key} className="it-checkbox"><input type="checkbox" checked={Boolean(draft[key])} onChange={(event) => setField(key, event.target.checked)} />{label}</label>;
  const fields = () => {
    switch (resource) {
      case "departments": return <>{renderTextField("code", "Department code", "text", true)}{renderTextField("name", "Department name", "text", true)}{renderTextField("program_type", "Program type")}{renderSelectField("head_faculty_id", "Department head", fieldOptions("head_faculty_id"), false, "Unassigned")}</>;
      case "branches": return <>{renderTextField("code", "Branch code", "text", true)}{renderTextField("name", "Branch name", "text", true)}{renderSelectField("dept_id", "Department", fieldOptions("dept_id"), true)}</>;
      case "academicYears": return <>{renderTextField("year", "Starting calendar year", "number", true)}{renderSelectField("semester", "Semester", [{ value: "1", label: "Semester I" }, { value: "2", label: "Semester II" }, { value: "3", label: "Summer / other" }], true)}{renderTextField("label", "Display label")}{renderTextField("start_date", "Start date", "date")}{renderTextField("end_date", "End date", "date")}{renderBooleanField("is_current", "Current academic period")}</>;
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
        {renderSelectField("primary_section_id", "Primary section", fieldOptions("primary_section_id"), true)}
        <div className="it-member-picker"><label className="it-field">Additional sections<input type="search" placeholder="Search section names" value={memberSearch} onChange={(event) => setMemberSearch(event.target.value)} /></label><div className="it-member-list">{sectionOptions.filter((section) => section.id !== Number(draft.primary_section_id) && section.name.toLowerCase().includes(memberSearch.toLowerCase())).map((section) => {
          const selected = String(draft.secondary_section_names ?? "").split(",").map((name) => name.trim()).filter(Boolean);
          return <label className="it-checkbox" key={section.id}><input type="checkbox" checked={selected.includes(section.name)} onChange={(event) => setField("secondary_section_names", (event.target.checked ? [...selected, section.name] : selected.filter((name) => name !== section.name)).join(", "))} />{section.name}<span className="it-nav-count">{section.strength} students</span></label>;
        })}</div><div className="it-member-chips">{String(draft.secondary_section_names ?? '').split(',').map((name) => name.trim()).filter(Boolean).map((name) => <button type="button" key={name} className="it-button it-member-chip" aria-label={`Remove ${name} from additional sections`} onClick={() => setField('secondary_section_names', String(draft.secondary_section_names).split(',').map((value) => value.trim()).filter((value) => value !== name).join(', '))}>{name}<X size={14} aria-hidden="true" /></button>)}</div><p className="it-note">{String(draft.secondary_section_names ?? "").split(",").filter((name) => name.trim()).length} additional sections selected</p></div>
        {unresolved.length > 0 && <p role="alert" className="it-notice">Unresolved stored section names: {unresolved.join(', ')}. Select the correct canonical members above before saving.</p>}
        {renderSelectField("subject_code", "Shared course", subjectList.map((subject) => ({ value: subject.code, label: `${subject.code} · ${subject.full_name}` })), true)}
        {renderSelectField("designated_room_id", "Designated venue", fieldOptions("designated_room_id"), false, "No designated venue")}
        {renderTextField("room_capacity_needed", "Required cohort capacity", "number", true)}
        <p className="it-note">Selected enrollment: {enrollment} students. Required cohort capacity must cover enrollment, and the selected venue must cover the required capacity.</p>
        {enrollmentShortfall && <p role="alert" className="it-notice">Required capacity ({requiredCapacity}) is below selected enrollment ({enrollment}). Increase the required capacity or revise the selected sections.</p>}
        {venueShortfall && <p role="alert" className="it-notice">Venue capacity ({selectedRoom.capacity}) is below the required cohort capacity ({requiredCapacity}). Choose a larger venue or lower the requirement after reviewing enrollment.</p>}
        {selectedRoom && !venueShortfall && <p role="status" className="it-note">{selectedRoom.code} fits the required capacity ({selectedRoom.capacity} seats).</p>}
        {renderBooleanField("is_active", "Active cohort")}
      </>; }
      case "locks": {
        const protectedEdit = editingId !== null && hardSlotLockTypes.has(String(draft.lock_type).toUpperCase());
        return protectedEdit ? <><p role="status" className="it-notice it-form-wide">This is a protected timetable rule. Its type, day, period, scope, and active state cannot be changed here.</p>{renderTextField("description", "Description")}</> : <>{renderSelectField("lock_type", "Lock type", ["MINORS_HONORS", "COUNSELLING", "LIBRARY", "SELF_LEARNING", "SL_EL", "MAINTENANCE", "OTHER"].map((value) => ({ value, label: value.replaceAll("_", " ") })), true)}{renderSelectField("day", "Day", ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"].map((value) => ({ value, label: value })), true)}{renderSelectField("period", "Period", Array.from({ length: 16 }, (_, index) => ({ value: String(index + 1), label: `Period ${index + 1}` })), true)}{renderSelectField("target_year_level", "Year scope", [1, 2, 3, 4].map((year) => ({ value: String(year), label: `Year ${year}` })), false, "All years")}{renderTextField("description", "Description")}{renderBooleanField("is_active", "Lock is active")}</>;
      }
      case "timeSlots": return <>{renderSelectField("day", "Day", ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"].map((value) => ({ value, label: value })), true)}<label className="it-field">Time-slot period<select value={String(draft.period ?? "")} onChange={(event) => { const value = event.target.value; if (value === "0") setDraft((current) => ({ ...current, period: 0, slot_label: "TEA BREAK", is_blocked: true })); else if (value) setDraft((current) => ({ ...current, period: Number(value), slot_label: `P${value}`, is_blocked: false })); else setField("period", ""); }} ><option value="">No period number</option><option value="0">0 · Blocked interval (tea break)</option>{Array.from({ length: 16 }, (_, index) => <option key={index + 1} value={index + 1}>Period {index + 1}</option>)}</select></label>{renderTextField("slot_label", "Slot label")}{renderTextField("start_time", "Starts at", "time", true)}{renderTextField("end_time", "Ends at", "time", true)}{renderBooleanField("is_blocked", "Blocked from scheduling")}</>;
    }
  };

  const chooseResource = (key: ResourceKey) => {
    if (isSaving || isDeleting || !confirmDiscardMasterChanges()) return;
    setResource(key); resetEditor(key); setEditorOpen(false); setSearch(""); setDayFilter(""); setCurrentPage(1); setNotice(null);
  };
  const addRecord = () => { if (confirmDiscardMasterChanges()) { resetEditor(); setEditorOpen(true); } };
  const description = (item: MasterRecord) => {
    if ("program_type" in item) return `${item.program_type || "Program not set"} · Head: ${facultyList.find((faculty) => faculty.id === item.head_faculty_id)?.name || "Unassigned"}`;
    if ("dept_id" in item) return data.departments.find((department) => department.id === item.dept_id && "name" in department) ? recordTitle(data.departments.find((department) => department.id === item.dept_id)!) : "Department not found";
    return recordDescription(item);
  };
  const status = (item: MasterRecord) => {
    if ("lock_type" in item && hardSlotLockTypes.has(item.lock_type.toUpperCase())) return 'Protected';
    if ("is_current" in item) return item.is_current ? 'Current period' : 'Academic period';
    if ("is_blocked" in item) return item.is_blocked ? 'Blocked interval' : 'Teaching period';
    if ("is_active" in item) return item.is_active ? 'Active' : 'Inactive';
    return 'Reference';
  };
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
          {[{ title: 'Academic structure', keys: ['departments', 'branches', 'academicYears', 'cohorts'] as ResourceKey[] }, { title: 'Teaching calendar', keys: ['locks', 'timeSlots'] as ResourceKey[] }].map((group) => <div key={group.title} className="it-nav-group"><span className="it-kicker">{group.title}</span>{group.keys.map((key) => { const Icon = categoryIcons[key]; return <button key={key} type="button" aria-pressed={resource === key} disabled={isSaving || isDeleting} onClick={() => chooseResource(key)} className="it-nav-button"><Icon aria-hidden="true" /><span>{resourceLabels[key]}</span><span className="it-nav-count">{categoryCountLabel(key)}</span></button>; })}</div>)}
        </nav>
        <div className="min-w-0">
          <label className="it-field it-mobile-category">Configuration category<select value={resource} onChange={(event) => chooseResource(event.target.value as ResourceKey)} disabled={isSaving || isDeleting}>{(Object.keys(resourceLabels) as ResourceKey[]).map((key) => <option key={key} value={key}>{resourceLabels[key]} · {categoryCountLabel(key)}</option>)}</select></label>
          {loadError && <div role="alert" className="it-notice it-notice-error"><span className="flex-1">{loadError}</span><button type="button" onClick={() => void loadData()} className="it-button"><RefreshCw />Retry</button></div>}
          {notice && <div role="status" className="it-notice it-notice-success"><CheckCircle2 aria-hidden="true" /><span>{notice}</span><button type="button" aria-label="Dismiss confirmation" className="it-button it-button-quiet ml-auto" onClick={() => setNotice(null)}><X size={16} /></button></div>}
          {mutationError && !editorOpen && <div role="alert" className="it-notice it-notice-error">{mutationError}</div>}
          {resource === 'timeSlots' && <label className="it-field mb-3 max-w-md">Academic period calendar<select value={calendarAcademicYearId ?? ''} onChange={(event) => setCalendarAcademicYearId(event.target.value ? Number(event.target.value) : null)}><option value="">Institution-wide default calendar</option>{(data.academicYears as AcademicYearMaster[]).map((year) => <option key={year.id} value={year.id}>{year.label || `Year ${year.year} · Semester ${year.semester}`}{year.is_current ? ' · Current' : ''}</option>)}</select><span className="it-note">Preset grids and shifts can be saved for this academic period. The record table below still edits legacy institution-wide time slots. Years without a scoped grid use the institution default.</span></label>}
          {resource === 'timeSlots' && <YearShiftCalendarEditor
            key={`calendar-${sessionRevision}`}
            academicYearId={calendarAcademicYearId}
            academicYearLabel={selectedCalendarYearLabel}
            sourceUnavailable={calendarSourcesUnavailable}
            onSaved={async () => { await refreshPeriodConfigs(); await loadData(); }}
          />}
          {resource === 'timeSlots' && <CalendarAuditPanel />}
          {resource === 'timeSlots' && periodConfigsError && <div role="alert" className="it-notice it-notice-error">
            <span className="flex-1">Period configurations could not be loaded: {periodConfigsError}</span>
            <button type="button" className="it-button" disabled={periodConfigsLoading} onClick={() => void refreshPeriodConfigs()}>
              {periodConfigsLoading ? 'Retrying…' : 'Retry period configuration'}
            </button>
          </div>}
          {resource === 'timeSlots' && <ShiftProfileEditor
            key={`profiles-${sessionRevision}`}
            academicYearId={calendarAcademicYearId}
            academicYearLabel={selectedCalendarYearLabel}
            sectionList={sectionList}
            roomList={roomList}
          />}
          {resource === 'timeSlots' && <SectionHierarchyProfileEditor
            key={`hierarchy-profile-${sessionRevision}`}
            academicYearId={calendarAcademicYearId}
            sectionList={sectionList}
          />}
          {(resource === 'locks' || resource === 'timeSlots') && <InstitutionCalendarPreview slots={data.timeSlots.filter((item): item is ConfiguredTimeSlot => 'start_time' in item)} locks={data.locks.filter((item): item is InstitutionalSlotLockMaster => 'lock_type' in item)} periodConfigs={periodConfigs} />}
          {resource === 'timeSlots' && (
            <div role="note" className="it-notice mb-3">
              <span>
                <strong>Legacy fallback table below:</strong> Year- and shift-specific teaching schedules and breaks are managed in the <strong>Year &amp; Shift Calendar Editor</strong> above. Rows in the table below only apply to legacy institution-wide defaults.
              </span>
            </div>
          )}
          <div className="it-panel">
            <div className="it-panel-top it-header mb-0"><div><div className="it-actions"><h3 className="it-heading">{resource === 'timeSlots' ? 'Legacy institution-wide time slots' : resourceLabels[resource]}</h3><span className="it-badge">{unavailableResources.includes(resource) ? 'Count unavailable' : `${rows.length} ${rows.length === 1 ? 'record' : 'records'}`}</span></div><p className="it-description">{resource === 'timeSlots' ? 'These records are shared institution-wide. Use the year and shift calendar editor above for academic-period-specific grids and breaks.' : categoryInfo[resource].description}</p></div><button type="button" disabled={isSaving || isDeleting || isLoading || (resource === 'timeSlots' && unavailableResources.includes('timeSlots'))} onClick={addRecord} className="it-button it-button-primary"><Plus aria-hidden="true" />Add {resource === 'timeSlots' ? 'legacy slot' : categoryInfo[resource].singular}</button></div>
            <div className="it-toolbar"><label className="it-search"><Search aria-hidden="true" /><span className="sr-only">Search records</span><input value={search} onChange={(event) => { setSearch(event.target.value); setCurrentPage(1); }} type="search" placeholder={`Search ${resourceLabels[resource].toLowerCase()}…`} /></label>{(resource === 'locks' || resource === 'timeSlots') && <select aria-label="Filter records by day" className="it-filter" value={dayFilter} onChange={(event) => { setDayFilter(event.target.value); setCurrentPage(1); }}><option value="">All days</option>{['MON','TUE','WED','THU','FRI','SAT','SUN'].map((day) => <option key={day} value={day}>{day}</option>)}</select>}<span className="it-note m-0">{visibleRows.length} {search || dayFilter ? 'matching' : 'total'}</span></div>
            {isLoading ? <p role="status" className="it-empty">Loading institutional records…</p> : unavailableResources.includes(resource) ? <div className="it-empty"><strong>{resourceLabels[resource]} could not be loaded</strong><p>Retry the load above to confirm whether records exist.</p></div> : visibleRows.length === 0 ? <div className="it-empty"><strong>{rows.length ? 'No matching records' : `No ${resourceLabels[resource].toLowerCase()} yet`}</strong><p>{rows.length ? 'Try a different search or day filter.' : `Add the first ${categoryInfo[resource].singular} to get started.`}</p></div> : <table className="it-table"><thead><tr><th scope="col">Record</th><th scope="col">Status</th><th scope="col" className="text-right">Actions</th></tr></thead><tbody>{pageRows.map((item) => { const protectedLock = resource === 'locks' && 'lock_type' in item && hardSlotLockTypes.has(item.lock_type.toUpperCase()); return <tr key={item.id}><td><p className="it-record-title">{recordTitle(item)}</p><p className="it-record-meta">{description(item)}</p></td><td><span className={`it-badge ${protectedLock ? 'it-badge-protected' : ''}`}>{protectedLock && <ShieldCheck aria-hidden="true" />}{status(item)}</span></td><td><div className="it-row-actions"><button type="button" disabled={isSaving || isDeleting} onClick={() => beginEdit(item)} className="it-button it-button-quiet">Edit</button><button type="button" aria-label={`Delete ${recordTitle(item)}`} title={protectedLock ? 'Protected institutional rule' : 'Review dependencies and delete'} disabled={protectedLock || isSaving || isDeleting} onClick={() => void remove(item)} className="it-button it-button-quiet it-button-danger"><Trash2 aria-hidden="true" /></button></div></td></tr>; })}</tbody></table>}
            {visibleRows.length > 10 && <nav aria-label="Record pages" className="it-pagination"><span>{(displayedPage - 1) * 10 + 1}–{Math.min(displayedPage * 10, visibleRows.length)} of {visibleRows.length}</span><div className="it-actions"><button type="button" disabled={displayedPage === 1} onClick={() => setCurrentPage(displayedPage - 1)} className="it-button">Previous</button><span>{displayedPage} / {pageCount}</span><button type="button" disabled={displayedPage === pageCount} onClick={() => setCurrentPage(displayedPage + 1)} className="it-button">Next</button></div></nav>}
          </div>
          <p className="it-note">Changes apply to shared institutional records. Review affected schedules after updating them.</p>
          <MultiCampusHierarchyDrawer
            key={`hierarchy-drawer-${sessionRevision}`}
            departments={data.departments as DepartmentMaster[]}
            academicYears={data.academicYears as AcademicYearMaster[]}
            sectionList={sectionList}
            subjectList={subjectList}
            onMutated={loadData}
          />
        </div>
      </div>
      {editorOpen && <div className="it-overlay" onClick={(event) => { if (event.target === event.currentTarget) closeEditor(); }}><div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="institution-editor-title" aria-describedby="institution-editor-description" tabIndex={-1} className="it-dialog">
        <header className="it-dialog-head"><div><span className="it-kicker">{resourceLabels[resource]}</span><h3 id="institution-editor-title" className="it-heading">{editingId ? 'Edit' : 'Add'} {categoryInfo[resource].singular}</h3><p id="institution-editor-description" className="it-description">{categoryInfo[resource].description}</p></div><button type="button" aria-label="Close editor" disabled={isSaving || isDeleting} onClick={closeEditor} className="it-button it-button-quiet"><X aria-hidden="true" /></button></header>
        <form onSubmit={(event) => void submit(event)} className="contents"><div className="it-dialog-body">{mutationError && <div ref={mutationErrorRef} role="alert" tabIndex={-1} className="it-notice it-notice-error focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2">{mutationError}</div>}<fieldset disabled={isSaving || isDeleting} className="it-form-grid">{fields()}</fieldset>{resource === 'timeSlots' && (
        <>
          <p className="it-note">Teaching periods support P1–P16 across MON–SUN. Period 0 is reserved for blocked intervals (breaks, meals, prayer, or assembly).</p>
          <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3" data-testid="timegrid-preset-bar">
            <span className="it-badge">Quick TimeGrid Preset:</span>
            {timeGridPresets.map((preset) => (
              <button
                key={preset.key}
                type="button"
                className="it-button !min-h-8 !px-2.5 !py-1 text-xs"
                disabled={isSaving || isDeleting || (resource === 'timeSlots' && (unavailableResources.includes('timeSlots') || unavailableResources.includes('academicYears')))}
                onClick={() => { setMutationError(null); setPendingPreset(preset); }}
              >
                {preset.label}
            </button>
            ))}
          </div>
          {pendingPreset && <div className="it-preview mt-3" role="group" aria-labelledby="timegrid-replace-title">
            <div className="it-notice it-notice-warning" role="status" aria-live="polite">
              <ShieldCheck aria-hidden="true" />
              <div><strong id="timegrid-replace-title">Review calendar preset</strong><p>Selected grid: {pendingPreset.days}, {pendingPreset.periods} teaching periods per day, {pendingPreset.shift} shift.</p><p>Existing period rows are updated in place and keep their IDs; new coordinates are added. If this grid omits a saved day or period, the API rejects the save and preserves the current rows. It does not change timetable entries, course assignments, or protected-lock records. Check protected-time locks against the selected grid before saving.</p><p>Legacy time slots are added only when none exist; existing legacy slots are left as-is. Loaded configuration: {periodConfigs.length} period records across shifts and {data.timeSlots.length} legacy time slots.</p></div>
            </div>
            <div className="it-actions"><button type="button" className="it-button" onClick={() => setPendingPreset(null)} disabled={isSaving}>Keep current grid</button><button type="button" className="it-button it-button-primary" disabled={isSaving || isDeleting || typeof timetableApi.generateTimeGridFromPreset !== 'function'} onClick={async () => {
              if (!pendingPreset || typeof timetableApi.generateTimeGridFromPreset !== 'function') return;
              const preset = pendingPreset;
              setIsSaving(true);
              setMutationError(null);
              try {
                const res = await timetableApi.generateTimeGridFromPreset({ academic_year_id: calendarAcademicYearId, preset_key: preset.key, replace_existing_shift: true, sync_legacy_time_slots: calendarAcademicYearId === null });
                setNotice(`Applied preset ${preset.label} (${res.data.created_period_configs} periods).`);
                setPendingPreset(null);
                await loadData();
              } catch (error: unknown) {
                setMutationError(messageFor(error));
              } finally {
                setIsSaving(false);
              }
            }}>{isSaving ? 'Saving preset…' : 'Save preset'}</button></div>
          </div>}
        </>
      )}{editingId !== null && <MasterRecordHistory key={`${resource}-${editingId}`} entityType={historyTables[resource]} entityId={editingId} />}</div><footer className="it-dialog-foot"><button type="button" disabled={isSaving || isDeleting} onClick={closeEditor} className="it-button">Cancel</button><button type="submit" disabled={isSaving || isDeleting || isLoading} className="it-button it-button-primary"><Save aria-hidden="true" />{isSaving ? 'Saving…' : editingId ? 'Save changes' : 'Create record'}</button></footer></form>
      </div></div>}
    </section>
  );
}
