"use client";

import { confirmMasterDeletion } from '@/lib/master-delete-review';
import { MasterRecordHistory } from "@/components/ui/MasterRecordHistory";
import { useDirtyForm, confirmDiscardMasterChanges } from "@/hooks/useDirtyForm";
import { formatApiError } from "@/lib/api-errors";
import { usePendingMasterMutation } from "@/hooks/useDirtyForm";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { AlertCircle, Building2, CalendarDays, Clock3, Layers3, Plus, RefreshCw, Save, Trash2, X } from "lucide-react";
import Link from "next/link";
import { timetableApi } from "@/lib/api";
import {
  AcademicYearMaster,
  BranchMaster,
  CombinedCohortMaster,
  ConfiguredTimeSlot,
  DepartmentMaster,
  Faculty,
  InstitutionalSlotLockMaster,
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
}

const resourceLabels: Record<ResourceKey, string> = {
  departments: "Departments",
  branches: "Branches",
  academicYears: "Academic years",
  cohorts: "Combined cohorts",
  locks: "Protected-time locks",
  timeSlots: "Time slots",
};
const historyTables: Record<ResourceKey, string> = { departments: "departments", branches: "branches", academicYears: "academic_years", cohorts: "combined_cohorts", locks: "institutional_slot_locks", timeSlots: "time_slots" };
const hardSlotLockTypes = new Set(["MINORS_HONORS", "COUNSELLING", "LIBRARY", "SELF_LEARNING", "SL_EL"]);

const initialDrafts: Record<ResourceKey, Draft> = {
  departments: { code: "", name: "", head_faculty_id: "", program_type: "UG" },
  branches: { code: "", name: "", dept_id: "" },
  academicYears: { year: new Date().getFullYear(), semester: 1, label: "", is_current: false, start_date: "", end_date: "" },
  cohorts: { code: "", primary_section_id: "", secondary_section_names: "", subject_code: "", subject_name: "", designated_room_id: "", room_capacity_needed: 72, is_active: true },
  locks: { lock_type: "MINORS_HONORS", day: "WED", period: 7, target_year_level: "", description: "", is_active: true },
  timeSlots: { day: "MON", period: 1, slot_label: "P1", start_time: "08:15", end_time: "09:05", is_blocked: false },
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

export function InstitutionalConfigurationManager({ facultyList, roomList, sectionList, subjectList = [] }: InstitutionalConfigurationManagerProps) {
  const [resource, setResource] = useState<ResourceKey>("departments");
  const [data, setData] = useState<Record<ResourceKey, MasterRecord[]>>({ departments: [], branches: [], academicYears: [], cohorts: [], locks: [], timeSlots: [] });
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const [draft, setDraft, resetDraft] = useDirtyForm<Draft>(initialDrafts.departments);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [calendarYear, setCalendarYear] = useState('');
  usePendingMasterMutation(isSaving || isDeleting);

  const loadData = useCallback(async () => {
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
      results.forEach((result, index) => {
        if (result.status === "fulfilled" && Array.isArray(result.value.data)) {
          next[resourceKeys[index]] = result.value.data as MasterRecord[];
        } else if (result.status === "rejected") {
          errors.push(`${resourceLabels[resourceKeys[index]]}: ${messageFor(result.reason)}`);
        } else {
          errors.push(`${resourceLabels[resourceKeys[index]]}: the server returned an invalid response.`);
        }
      });
      setData(next);
      if (errors.length) setLoadError(errors.join(" "));
    } catch (error: unknown) {
      setLoadError(messageFor(error));
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => { void loadData(); }, [loadData]);

  const [search, setSearch] = useState("");
  const [currentPage, setCurrentPage] = useState(1);
  const rows = data[resource];
  const visibleRows = rows.filter((item) => `${recordTitle(item)} ${recordDescription(item)}`.toLowerCase().includes(search.toLowerCase()));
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
  };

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
      if (editingId === item.id) resetEditor();
      await loadData();
    } catch (error: unknown) {
      setMutationError(messageFor(error));
    } finally {
      setIsDeleting(false);
    }
  };

  const setField = (key: string, value: string | number | boolean) => setDraft((current) => ({ ...current, [key]: value }));
  const renderTextField = (key: string, label: string, type = "text", required = false) => (
    <label key={key} className="block text-sm font-semibold text-slate-700 dark:text-slate-200">
      {label}
      <input type={type} required={required} value={String(draft[key] ?? "")} onChange={(event) => setField(key, type === "number" && event.target.value ? Number(event.target.value) : event.target.value)} className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-sm font-normal text-slate-900 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500" />
    </label>
  );
  const renderSelectField = (key: string, label: string, options: FieldOption[], required = false, optionalLabel?: string) => (
    <label key={key} className="block text-sm font-semibold text-slate-700 dark:text-slate-200">
      {label}
      <select required={required} value={String(draft[key] ?? "")} onChange={(event) => setField(key, event.target.value)} className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-sm font-normal text-slate-900 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">
        {!required && <option value="">{optionalLabel || "Not set"}</option>}
        {required && <option value="">Choose {label.toLowerCase()}</option>}
        {options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
    </label>
  );
  const renderBooleanField = (key: string, label: string) => (
    <label key={key} className="flex min-h-10 items-center gap-2 text-sm font-semibold text-slate-700 dark:text-slate-200">
      <input type="checkbox" checked={Boolean(draft[key])} onChange={(event) => setField(key, event.target.checked)} className="h-4 w-4 rounded border-slate-300 text-blue-700 focus-visible:ring-2 focus-visible:ring-blue-500" />
      {label}
    </label>
  );
  const fields = () => {
    switch (resource) {
      case "departments": return <>{renderTextField("code", "Department code", "text", true)}{renderTextField("name", "Department name", "text", true)}{renderTextField("program_type", "Program type")}{renderSelectField("head_faculty_id", "Department head", fieldOptions("head_faculty_id"), false, "Unassigned")}</>;
      case "branches": return <>{renderTextField("code", "Branch code", "text", true)}{renderTextField("name", "Branch name", "text", true)}{renderSelectField("dept_id", "Department", fieldOptions("dept_id"), true)}</>;
      case "academicYears": return <>{renderTextField("year", "Starting calendar year", "number", true)}{renderSelectField("semester", "Semester", [{ value: "1", label: "Semester I" }, { value: "2", label: "Semester II" }, { value: "3", label: "Summer / other" }], true)}{renderTextField("label", "Display label")}{renderTextField("start_date", "Start date", "date")}{renderTextField("end_date", "End date", "date")}{renderBooleanField("is_current", "Current academic period")}</>;
      case "cohorts": {
        const unresolved = String(draft.secondary_section_names ?? "").split(",").map((name) => name.trim()).filter((name) => name && !sectionOptions.some((section) => section.name === name));
        return <>
        {renderTextField("code", "Cohort code", "text", true)}
        {renderSelectField("primary_section_id", "Primary section", fieldOptions("primary_section_id"), true)}
        <label className="block text-sm font-semibold text-slate-700 dark:text-slate-200">Additional sections
          <select multiple required aria-label="Additional sections" value={String(draft.secondary_section_names ?? "").split(",").map((value) => value.trim()).filter(Boolean)} onChange={(event) => setField("secondary_section_names", Array.from(event.target.selectedOptions, (option) => option.value).join(", "))} className="mt-1 min-h-32 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900">
            {sectionOptions.filter((section) => section.id !== Number(draft.primary_section_id)).map((section) => <option key={section.id} value={section.name}>{section.name} · {section.strength} students</option>)}
          </select>
        </label>
        {unresolved.length > 0 && <p role="alert" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-100">Unresolved stored section names: {unresolved.join(', ')}. Select the correct canonical members above before saving.</p>}
        {renderSelectField("subject_code", "Shared course", subjectList.map((subject) => ({ value: subject.code, label: `${subject.code} · ${subject.full_name}` })), true)}
        {renderSelectField("designated_room_id", "Designated venue", fieldOptions("designated_room_id"), false, "No designated venue")}
        {renderTextField("room_capacity_needed", "Required cohort capacity", "number", true)}
        <p className="text-sm text-slate-600 dark:text-slate-300">Selected enrollment: {sectionOptions.filter((section) => section.id === Number(draft.primary_section_id) || String(draft.secondary_section_names ?? "").split(",").map((name) => name.trim()).includes(section.name)).reduce((total, section) => total + section.strength, 0)} students. Venue capacity must cover this total.</p>
        {renderBooleanField("is_active", "Active cohort")}
      </>; }
      case "locks": {
        const protectedEdit = editingId !== null && hardSlotLockTypes.has(String(draft.lock_type).toUpperCase());
        return protectedEdit ? <><p role="status" className="sm:col-span-2 rounded-lg border border-amber-300 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/30 p-3 text-sm text-amber-900 dark:text-amber-100">This is a protected timetable rule. Its type, day, period, scope, and active state cannot be changed here.</p>{renderTextField("description", "Description")}</> : <>{renderSelectField("lock_type", "Lock type", ["MINORS_HONORS", "COUNSELLING", "LIBRARY", "SELF_LEARNING", "SL_EL", "MAINTENANCE", "OTHER"].map((value) => ({ value, label: value.replaceAll("_", " ") })), true)}{renderSelectField("day", "Day", ["MON", "TUE", "WED", "THU", "FRI", "SAT"].map((value) => ({ value, label: value })), true)}{renderSelectField("period", "Period", Array.from({ length: 8 }, (_, index) => ({ value: String(index + 1), label: `Period ${index + 1}` })), true)}{renderSelectField("target_year_level", "Year scope", [1, 2, 3, 4].map((year) => ({ value: String(year), label: `Year ${year}` })), false, "All years")}{renderTextField("description", "Description")}{renderBooleanField("is_active", "Lock is active")}</>;
      }
      case "timeSlots": return <>{renderSelectField("day", "Day", ["MON", "TUE", "WED", "THU", "FRI", "SAT"].map((value) => ({ value, label: value })), true)}<label className="block text-sm font-semibold text-slate-700 dark:text-slate-200">Time-slot period<select value={String(draft.period ?? "")} onChange={(event) => { const value = event.target.value; if (value === "0") setDraft((current) => ({ ...current, period: 0, slot_label: "TEA BREAK", is_blocked: true })); else if (value) setDraft((current) => ({ ...current, period: Number(value), slot_label: `P${value}`, is_blocked: false })); else setField("period", ""); }} className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-sm font-normal text-slate-900 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"><option value="">No period number</option><option value="0">0 · Blocked interval (tea break)</option>{Array.from({ length: 8 }, (_, index) => <option key={index + 1} value={index + 1}>Period {index + 1}</option>)}</select></label>{renderTextField("slot_label", "Slot label")}{renderTextField("start_time", "Starts at", "time", true)}{renderTextField("end_time", "Ends at", "time", true)}{renderBooleanField("is_blocked", "Blocked from scheduling")}</>;
    }
  };

  return (
    <section className="space-y-4" aria-labelledby="institutional-config-title">
      <header className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div><h2 id="institutional-config-title" className="text-base font-bold text-slate-900 dark:text-white">Institution &amp; time configuration</h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">Maintain the existing reference tables used by sections, solver constraints, combined classes, and the weekly calendar.</p></div>
          <nav aria-label="Related configuration pages" className="flex flex-wrap gap-2 text-sm font-semibold">
            <Link href="/settings" className="inline-flex min-h-10 items-center rounded-lg border border-slate-300 dark:border-slate-700 px-3 text-slate-800 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">System settings</Link>
            <Link href="/constraints" className="inline-flex min-h-10 items-center rounded-lg border border-slate-300 dark:border-slate-700 px-3 text-slate-800 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">Constraint definitions</Link>
          </nav>
        </div>
        <div className="mt-3 flex flex-wrap gap-2" aria-label="Institutional master categories">
          {(["departments", "branches", "academicYears", "cohorts", "locks", "timeSlots"] as ResourceKey[]).map((key) => (
            <button key={key} type="button" aria-pressed={resource === key} disabled={isSaving || isDeleting} onClick={() => { if (!confirmDiscardMasterChanges()) return; setResource(key); resetEditor(key); setSearch(""); setCurrentPage(1); }} className={`min-h-10 rounded-lg border px-3 text-sm font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 ${resource === key ? "border-blue-700 bg-blue-50 dark:bg-blue-950/50 text-blue-900 dark:text-blue-100" : "border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800"}`}>
              {resourceLabels[key]} <span className="ml-1 font-mono text-xs">{data[key].length}</span>
            </button>
          ))}
        </div>
      </header>

      {loadError && <div role="alert" className="flex flex-col gap-3 rounded-xl border border-amber-300 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/30 p-3 text-sm text-amber-900 dark:text-amber-100 sm:flex-row sm:items-center sm:justify-between"><span>{loadError}</span><button type="button" onClick={() => void loadData()} className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-amber-400 px-3 font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500"><RefreshCw className="h-4 w-4" /> Retry</button></div>}
      {mutationError && <p role="alert" className="rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 p-3 text-sm text-red-800 dark:text-red-200">{mutationError}</p>}

      {(resource === "locks" || resource === "timeSlots") && <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
        <label className="mb-3 block text-sm font-semibold text-slate-700 dark:text-slate-200">Preview year scope<select value={calendarYear} onChange={(event) => setCalendarYear(event.target.value)} className="ml-3 min-h-10 rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900"><option value="">All years</option>{[1, 2, 3, 4].map((year) => <option key={year} value={year}>Year {year}</option>)}</select></label>
        <table className="w-full min-w-[48rem] border-collapse text-left text-sm">
          <caption className="mb-3 text-left font-semibold text-slate-900 dark:text-white">Weekly teaching periods and protected time. Lunch: 12:40–13:40; tea break: 09:55–10:10.</caption>
          <thead><tr><th scope="col" className="p-2">Period</th>{["MON", "TUE", "WED", "THU", "FRI", "SAT"].map((day) => <th key={day} scope="col" className="p-2">{day}</th>)}</tr></thead>
          <tbody>{Array.from({ length: 8 }, (_, index) => index + 1).map((period) => <tr key={period} className="border-t border-slate-200 align-top dark:border-slate-800">
            <th scope="row" className="p-2 font-semibold">P{period}</th>
            {["MON", "TUE", "WED", "THU", "FRI", "SAT"].map((day) => {
              const slot = data.timeSlots.find((item): item is ConfiguredTimeSlot => "start_time" in item && item.day === day && item.period === period);
              const locks = data.locks.filter((item): item is InstitutionalSlotLockMaster => "lock_type" in item && item.day === day && item.period === period && item.is_active && (!calendarYear || item.target_year_level === null || String(item.target_year_level) === calendarYear));
              return <td key={day} className="p-2"><p className="text-xs text-slate-500 dark:text-slate-400">{slot ? `${slot.start_time.slice(0, 5)}–${slot.end_time.slice(0, 5)}${slot.is_blocked ? " · Blocked" : ""}` : "Not configured"}</p>{locks.map((lock) => <p key={lock.id} className="mt-1 rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-800 dark:bg-slate-800 dark:text-slate-100">{lock.lock_type.replaceAll("_", " ")} · {lock.target_year_level ? `Year ${lock.target_year_level}` : "All years"}</p>)}</td>;
            })}
          </tr>)}</tbody>
        </table>
      </div>}

      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(20rem,0.8fr)]">
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 dark:border-slate-800 px-4 py-3">
            <label className="text-sm text-slate-600 dark:text-slate-300">Search records<input value={search} onChange={(event) => { setSearch(event.target.value); setCurrentPage(1); }} type="search" className="ml-2 min-h-10 rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900" /></label><div><h3 className="font-bold text-slate-900 dark:text-white">{resourceLabels[resource]}</h3><p className="text-xs text-slate-500 dark:text-slate-400">{rows.length} records</p></div>
            <button type="button" disabled={isSaving || isDeleting} onClick={() => { if (confirmDiscardMasterChanges()) resetEditor(); }} className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-blue-700 px-3 text-sm font-semibold text-white hover:bg-blue-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"><Plus className="h-4 w-4" /> Add record</button>
          </div>
          {isLoading ? <p role="status" className="p-4 text-sm text-slate-600 dark:text-slate-300">Loading institutional records…</p> : visibleRows.length === 0 ? <p className="p-4 text-sm text-slate-600 dark:text-slate-300">No matching {resourceLabels[resource].toLowerCase()} are available.</p> : (
            <ul className="divide-y divide-slate-100 dark:divide-slate-800">
              {pageRows.map((item) => {
                const isProtectedLock = resource === "locks" && "lock_type" in item && hardSlotLockTypes.has(item.lock_type.toUpperCase());
                return (
                <li key={item.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0"><p className="truncate text-sm font-semibold text-slate-900 dark:text-white">{recordTitle(item)}</p><p className="mt-0.5 text-xs text-slate-600 dark:text-slate-300">{recordDescription(item)}</p></div>
                  <div className="flex shrink-0 gap-2"><button type="button" disabled={isSaving || isDeleting} onClick={() => beginEdit(item)} className="min-h-10 rounded-lg border border-slate-300 dark:border-slate-700 px-3 text-sm font-semibold text-slate-700 dark:text-slate-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">Edit</button><button type="button" aria-label={`Delete ${recordTitle(item)}`} title={isProtectedLock ? "Protected hard constraint" : undefined} disabled={isProtectedLock || isSaving || isDeleting} onClick={() => void remove(item)} className="inline-flex min-h-10 min-w-10 items-center justify-center rounded-lg border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 disabled:cursor-not-allowed disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-500"><Trash2 className="h-4 w-4" /></button></div>
                </li>
              );})}
            </ul>
          )}
          {visibleRows.length > 10 && <nav aria-label="Record pages" className="flex items-center justify-between border-t border-slate-200 p-3 text-sm dark:border-slate-800"><button type="button" disabled={displayedPage === 1} onClick={() => setCurrentPage(displayedPage - 1)} className="min-h-10 rounded-lg border border-slate-300 px-3 disabled:opacity-40 dark:border-slate-700">Previous</button><span>Page {displayedPage} of {pageCount}</span><button type="button" disabled={displayedPage === pageCount} onClick={() => setCurrentPage(displayedPage + 1)} className="min-h-10 rounded-lg border border-slate-300 px-3 disabled:opacity-40 dark:border-slate-700">Next</button></nav>}
        </div>

        <form onSubmit={(event) => void submit(event)} className="space-y-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
          <div className="flex items-start justify-between gap-3"><div><h3 className="font-bold text-slate-900 dark:text-white">{editingId ? `Edit ${resourceLabels[resource].toLowerCase().replace(/s$/, "")}` : `Add ${resourceLabels[resource].toLowerCase().replace(/s$/, "")}`}</h3><p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Changes commit to the database before the list refreshes.</p></div>{editingId && <button type="button" aria-label="Cancel edit" disabled={isSaving || isDeleting} onClick={() => { if (confirmDiscardMasterChanges()) resetEditor(); }} className="inline-flex min-h-10 min-w-10 items-center justify-center rounded-lg border border-slate-300 dark:border-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"><X className="h-4 w-4" /></button>}</div>
          <fieldset disabled={isSaving || isDeleting} className="grid gap-3 sm:grid-cols-2">{fields()}</fieldset>
          <div className="flex justify-end"><button type="submit" disabled={isSaving || isDeleting || isLoading} className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-blue-700 px-3 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"><Save className="h-4 w-4" />{isSaving ? "Saving…" : editingId ? "Save changes" : "Create record"}</button></div>
          {resource === "timeSlots" && <p className="flex items-start gap-2 text-xs text-slate-500 dark:text-slate-400"><AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />The snapshot has 48 teaching periods plus one blocked period-0 tea-break row per day (54 rows total). Lunch is the gap between periods 5 and 6, not a time-slot row. Blocked intervals cannot be scheduled.</p>}
          {resource === "cohorts" && <p className="text-xs text-slate-500 dark:text-slate-400">Use section names that exist in the section master. Active cohorts cannot overlap for the same course.</p>}
          {editingId !== null && <MasterRecordHistory key={`${resource}-${editingId}`} entityType={historyTables[resource]} entityId={editingId} />}
        </form>
      </div>
      <p className="flex items-start gap-2 text-xs text-slate-500 dark:text-slate-400"><Layers3 className="mt-0.5 h-4 w-4 shrink-0" />Existing published timetables may become stale after master edits. Regenerate and validate affected schedules before publishing.</p>
    </section>
  );
}
