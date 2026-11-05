"use client";

import { useUnsavedMasterChanges } from "@/hooks/useDirtyForm";
import { formatApiError } from "@/lib/api-errors";
import { usePendingMasterMutation } from "@/hooks/useDirtyForm";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, Plus, RefreshCw, Save, Trash2 } from "lucide-react";
import { timetableApi } from "@/lib/api";
import { FacultyTeamPicker } from "@/components/faculty/FacultyTeamPicker";
import { AcademicYearMaster, BranchMaster, Faculty, Section, SectionSubjectAssignment, SectionSubjectMapRequest, Subject } from "@/lib/types";

interface SectionSubjectAssignmentManagerProps {
  sectionList: Section[];
  facultyList: Faculty[];
  subjectList: Subject[];
  initialSectionId?: number | null;
}

function errorMessage(error: unknown): string {
  return formatApiError(error);
}

function assignmentRequest(assignment: SectionSubjectAssignment): SectionSubjectMapRequest {
  return {
    section_id: assignment.section_id,
    expected_updated_at: assignment.updated_at,
    subject_id: assignment.subject_id,
    lecture_faculty_id: assignment.lecture_faculty_id,
    tutorial_faculty_id: assignment.tutorial_faculty_id,
    lab_lead_faculty_id: assignment.lab_lead_faculty_id,
    lab_co_faculty_ids: assignment.lab_co_faculty_ids || [],
    lecture_slots_needed: assignment.lecture_slots_needed,
    tutorial_slots_needed: assignment.tutorial_slots_needed,
    lab_slots_needed: assignment.lab_slots_needed,
    lab_consecutive_override: assignment.lab_consecutive_override ?? null,
  };
}

export function SectionSubjectAssignmentManager({
  sectionList,
  facultyList,
  subjectList,
  initialSectionId = null,
}: SectionSubjectAssignmentManagerProps) {
  const preferredSectionId = initialSectionId !== null && sectionList.some((section) => section.id === initialSectionId)
    ? initialSectionId
    : sectionList[0]?.id ?? null;
  const [selectedSectionId, setSelectedSectionId] = useState<number | null>(preferredSectionId);
  const [assignments, setAssignments] = useState<SectionSubjectAssignment[]>([]);
  const [allAssignments, setAllAssignments] = useState<SectionSubjectAssignment[]>([]);
  const [drafts, setDrafts] = useState<Record<number, SectionSubjectMapRequest>>({});
  const [selectedNewSubjectId, setSelectedNewSubjectId] = useState<number | "">("");
  const [templateSectionId, setTemplateSectionId] = useState<number | "">("");
  const [newDraft, setNewDraft] = useState<Omit<SectionSubjectMapRequest, "section_id" | "subject_id">>({
    lecture_slots_needed: 0,
    tutorial_slots_needed: 0,
    lab_slots_needed: 0,
    lecture_faculty_id: null,
    tutorial_faculty_id: null,
    lab_lead_faculty_id: null,
    lab_co_faculty_ids: [],
  });
  const [isLoading, setIsLoading] = useState(false);
  const [isSavingNew, setIsSavingNew] = useState(false);
  const [isCloning, setIsCloning] = useState(false);
  const [savingAssignmentId, setSavingAssignmentId] = useState<number | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [workloadLoadError, setWorkloadLoadError] = useState<string | null>(null);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const [savedMessage, setSavedMessage] = useState<string | null>(null);
  const requestGeneration = useRef(0);
  usePendingMasterMutation(isSavingNew || isCloning || savingAssignmentId !== null);
  const appliedInitialSection = useRef(initialSectionId);
  const [branches, setBranches] = useState<BranchMaster[]>([]);
  const [periods, setPeriods] = useState<AcademicYearMaster[]>([]);
  const [filterError, setFilterError] = useState(false);
  const [filters, setFilters] = useState({ search: '', year: '', branch: '', period: '' });
  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const [branchResponse, periodResponse] = await Promise.all([timetableApi.getBranches(), timetableApi.getAcademicYears()]);
        if (active) { setBranches(branchResponse.data); setPeriods(periodResponse.data); }
      } catch { if (active) setFilterError(true); }
    })();
    return () => { active = false; };
  }, []);
  const sectionChoices = sectionList.filter((item) => item.id === selectedSectionId || (
    item.name.toLowerCase().includes(filters.search.toLowerCase()) &&
    (!filters.year || String(item.year_level) === filters.year) &&
    (!filters.branch || String(item.branch_id) === filters.branch) &&
    (!filters.period || String(item.academic_year_id) === filters.period)
  ));

  useEffect(() => {
    if (initialSectionId !== appliedInitialSection.current && initialSectionId !== null && sectionList.some((section) => section.id === initialSectionId)) {
      appliedInitialSection.current = initialSectionId;
      setSelectedSectionId(initialSectionId);
    } else if ((selectedSectionId === null || !sectionList.some((section) => section.id === selectedSectionId)) && sectionList.length > 0) {
      setSelectedSectionId(sectionList[0].id);
    }
  }, [initialSectionId, selectedSectionId, sectionList]);

  const loadAssignments = useCallback(async (savedId: number | null = null, preserveDrafts = false) => {
    const generation = ++requestGeneration.current;
    if (selectedSectionId === null) {
      setAssignments([]);
      setDrafts({});
      return;
    }
    setIsLoading(true);
    setLoadError(null);
    try {
      const response = await timetableApi.getSectionSubjectAssignments({ section_id: selectedSectionId });
      if (generation !== requestGeneration.current) return;
      const rows = Array.isArray(response.data) ? response.data : [];
      setAssignments(rows);
      setDrafts((current) => Object.fromEntries(rows.map((row) => [row.id, preserveDrafts && row.id !== savedId && current[row.id] ? current[row.id] : assignmentRequest(row)])));
      try {
        const fullResponse = await timetableApi.getSectionSubjectAssignments();
        if (generation !== requestGeneration.current) return;
        setAllAssignments(Array.isArray(fullResponse.data) ? fullResponse.data : []);
        setWorkloadLoadError(null);
      } catch (error: unknown) {
        if (generation !== requestGeneration.current) return;
        setAllAssignments([]);
        setWorkloadLoadError(errorMessage(error));
      }
    } catch (error: unknown) {
      if (generation !== requestGeneration.current) return;
      setAssignments([]);
      setDrafts({});
      setLoadError(errorMessage(error));
    } finally {
      if (generation === requestGeneration.current) setIsLoading(false);
    }
  }, [selectedSectionId]);

  useEffect(() => {
    void loadAssignments();
    return () => { requestGeneration.current += 1; };
  }, [loadAssignments]);

  const section = sectionList.find((item) => item.id === selectedSectionId);
  const weeklyQuota = section?.year_level === 2 ? 36 : section?.year_level === 3 ? 45 : section?.year_level === 4 ? 39 : 48;
  const assignedSubjectIds = useMemo(() => new Set(assignments.map((item) => item.subject_id)), [assignments]);
  const availableSubjects = useMemo(
    () => subjectList.filter((item) => typeof item.id === "number" && !assignedSubjectIds.has(item.id)),
    [subjectList, assignedSubjectIds],
  );
  const facultyOptions = useMemo(
    () => [...facultyList].sort((a, b) => a.name.localeCompare(b.name)),
    [facultyList],
  );
  const totalSlots = assignments.reduce(
    (total, item) => total + item.lecture_slots_needed + item.tutorial_slots_needed + item.lab_slots_needed,
    0,
  );
  const selectedNewSubject = subjectList.find((item) => item.id === selectedNewSubjectId);
  const proposedSlots = Object.values(drafts).reduce(
    (total, item) => total + item.lecture_slots_needed + item.tutorial_slots_needed + item.lab_slots_needed,
    0,
  ) + (selectedNewSubject ? newDraft.lecture_slots_needed + newDraft.tutorial_slots_needed + newDraft.lab_slots_needed : 0);
  const quotaExceeded = proposedSlots > weeklyQuota;
  useUnsavedMasterChanges(selectedNewSubjectId !== "" || assignments.some((assignment) => JSON.stringify(drafts[assignment.id]) !== JSON.stringify(assignmentRequest(assignment))));
  const templateSections = sectionList.filter((item) => item.id !== selectedSectionId && item.branch_id === section?.branch_id && item.year_level === section?.year_level);
  const projectedFacultyLoads = useMemo(() => {
    const loads = new Map<number, number>();
    const addLoad = (facultyId: number | null | undefined, hours: number) => {
      if (facultyId !== null && facultyId !== undefined) loads.set(facultyId, (loads.get(facultyId) || 0) + hours);
    };
    const persistedOtherSections = allAssignments.filter((item) => item.section_id !== selectedSectionId);
    const currentSectionDrafts = assignments.map((item) => ({ ...item, ...(drafts[item.id] || {}) }));
    for (const item of [...persistedOtherSections, ...currentSectionDrafts]) {
      addLoad(item.lecture_faculty_id, item.lecture_slots_needed);
      addLoad(item.tutorial_faculty_id, item.tutorial_slots_needed);
      const labTeam = new Set([item.lab_lead_faculty_id, ...(item.lab_co_faculty_ids || [])]);
      for (const facultyId of labTeam) addLoad(facultyId, item.lab_slots_needed);
    }
    if (selectedNewSubject) {
      addLoad(newDraft.lecture_faculty_id, newDraft.lecture_slots_needed);
      addLoad(newDraft.tutorial_faculty_id, newDraft.tutorial_slots_needed);
      const newLabTeam = new Set([newDraft.lab_lead_faculty_id, ...(newDraft.lab_co_faculty_ids || [])]);
      for (const facultyId of newLabTeam) addLoad(facultyId, newDraft.lab_slots_needed);
    }
    return facultyOptions.map((faculty) => ({
      faculty,
      slots: loads.get(faculty.id) || 0,
      cap: faculty.max_hours_per_week ?? faculty.max_hours ?? 16,
    })).filter((item) => item.slots > item.cap);
  }, [allAssignments, assignments, drafts, facultyOptions, newDraft, selectedNewSubject, selectedSectionId]);

  const updateDraft = (id: number, changes: Partial<SectionSubjectMapRequest>) => {
    setDrafts((current) => ({ ...current, [id]: { ...current[id], ...changes } }));
    setMutationError(null);
    setSavedMessage(null);
  };

  const saveAssignment = async (assignmentId: number) => {
    const payload = drafts[assignmentId];
    if (!payload || savingAssignmentId !== null || isSavingNew || isCloning || isLoading || loadError) return;
    setSavingAssignmentId(assignmentId);
    setMutationError(null);
    setSavedMessage(null);
    try {
      await timetableApi.batchAssignSectionSubject(payload);
      setSavedMessage("Course assignment saved.");
      await loadAssignments(assignmentId, true);
    } catch (error: unknown) {
      setMutationError(errorMessage(error));
    } finally {
      setSavingAssignmentId(null);
    }
  };

  const addAssignment = async () => {
    if (selectedSectionId === null || selectedNewSubjectId === "" || isSavingNew || savingAssignmentId !== null || isCloning || isLoading || loadError) return;
    setIsSavingNew(true);
    setMutationError(null);
    setSavedMessage(null);
    try {
      await timetableApi.batchAssignSectionSubject({
        section_id: selectedSectionId,
        subject_id: selectedNewSubjectId,
        ...newDraft,
      });
      setSelectedNewSubjectId("");
      setNewDraft({
        lecture_slots_needed: 0,
        tutorial_slots_needed: 0,
        lab_slots_needed: 0,
        lecture_faculty_id: null,
        tutorial_faculty_id: null,
        lab_lead_faculty_id: null,
        lab_co_faculty_ids: [],
      });
      setSavedMessage("Course added to this section.");
      await loadAssignments(null, true);
    } catch (error: unknown) {
      setMutationError(errorMessage(error));
    } finally {
      setIsSavingNew(false);
    }
  };

  const cloneTemplate = async () => {
    if (selectedSectionId === null || templateSectionId === "" || assignments.length > 0 || isCloning || isSavingNew || savingAssignmentId !== null || isLoading || loadError) return;
    setIsCloning(true);
    setMutationError(null);
    setSavedMessage(null);
    try {
      const result = await timetableApi.cloneSectionSubjectAssignments(templateSectionId, selectedSectionId);
      setSavedMessage(`Copied ${result.data.copied_assignments} course assignments (${result.data.total_slots} slots) from the selected template.`);
      setTemplateSectionId("");
      await loadAssignments();
    } catch (error: unknown) {
      setMutationError(errorMessage(error));
    } finally {
      setIsCloning(false);
    }
  };

  const removeAssignment = async (assignment: SectionSubjectAssignment) => {
    if (savingAssignmentId !== null || isSavingNew || isCloning) return;
    const confirmed = window.confirm(`Remove ${assignment.subject_code} from ${section?.name || "this section"}? The server will block removal while any timetable version still references the course.`);
    if (!confirmed) return;
    setMutationError(null);
    setSavedMessage(null);
    setSavingAssignmentId(assignment.id);
    try {
      await timetableApi.deleteSectionSubjectAssignment(assignment.id);
      setSavedMessage(`${assignment.subject_code} removed from the section curriculum.`);
      await loadAssignments(null, true);
    } catch (error: unknown) {
      setMutationError(errorMessage(error));
    } finally {
      setSavingAssignmentId(null);
    }
  };

  const renderFacultySelect = (
    value: number | null | undefined,
    label: string,
    onChange: (value: number | null) => void,
  ) => (
    <select
      aria-label={label}
      value={value ?? ""}
      onChange={(event) => onChange(event.target.value ? Number(event.target.value) : null)}
      className="min-h-10 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2 text-sm text-slate-900 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
    >
      <option value="">Unassigned</option>
      {facultyOptions.map((faculty) => (
        <option key={faculty.id} value={faculty.id}>{faculty.name}</option>
      ))}
    </select>
  );

  const renderSlotInput = (
    value: number,
    label: string,
    onChange: (value: number) => void,
    max = weeklyQuota,
  ) => (
    <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300">
      {label}
      <input
        type="number"
        min={0}
        max={max}
        value={value}
        aria-label={label}
        onChange={(event) => onChange(Math.max(0, Number(event.target.value) || 0))}
        className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2 text-sm text-slate-900 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
      />
    </label>
  );

  if (sectionList.length === 0) {
    return <div role="status" className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 text-sm text-slate-600 dark:text-slate-300">Create a section before assigning courses.</div>;
  }

  return (
    <section className="space-y-4" aria-labelledby="section-curriculum-title">
      <div className="flex flex-col gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 id="section-curriculum-title" className="text-base font-bold text-slate-900 dark:text-white">Curriculum assignments</h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">Set course demand and faculty by section. Changes are saved to the master curriculum.</p>
        </div>
        <label className="block w-full text-sm font-semibold text-slate-700 dark:text-slate-200 sm:max-w-sm">
          Student section
          <select
            value={selectedSectionId ?? ""}
            disabled={isSavingNew || isCloning || savingAssignmentId !== null}
            onChange={(event) => {
              const dirty = selectedNewSubjectId !== "" || assignments.some((assignment) => JSON.stringify(drafts[assignment.id]) !== JSON.stringify(assignmentRequest(assignment)));
              if (dirty && !window.confirm("Discard unsaved curriculum changes before switching sections?")) return;
              requestGeneration.current += 1;
              setAssignments([]); setDrafts({}); setSelectedNewSubjectId(""); setTemplateSectionId("");
              setMutationError(null); setSavedMessage(null);
              setNewDraft({ lecture_slots_needed: 0, tutorial_slots_needed: 0, lab_slots_needed: 0, lecture_faculty_id: null, tutorial_faculty_id: null, lab_lead_faculty_id: null, lab_co_faculty_ids: [] });
              setSelectedSectionId(event.target.value ? Number(event.target.value) : null);
            }}
            className="mt-1 min-h-11 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-sm text-slate-900 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
          >
            {sectionChoices.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>
      </div>

      <fieldset className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 text-sm dark:border-slate-800 dark:bg-slate-900 sm:grid-cols-2 lg:grid-cols-4"><legend className="px-2 font-semibold text-slate-700 dark:text-slate-200">Find a section</legend>
        <label>Section name<input type="search" value={filters.search} onChange={(event) => setFilters({ ...filters, search: event.target.value })} className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900" /></label>
        <label>Year level<select value={filters.year} onChange={(event) => setFilters({ ...filters, year: event.target.value })} className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900"><option value="">All years</option>{[1, 2, 3, 4].map((year) => <option key={year} value={year}>Year {year}</option>)}</select></label>
        <label>Branch<select value={filters.branch} onChange={(event) => setFilters({ ...filters, branch: event.target.value })} className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900"><option value="">All branches</option>{branches.map((branch) => <option key={branch.id} value={branch.id}>{branch.code} · {branch.name}</option>)}</select></label>
        <label>Academic period<select value={filters.period} onChange={(event) => setFilters({ ...filters, period: event.target.value })} className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900"><option value="">All periods</option>{periods.map((period) => <option key={period.id} value={period.id}>{period.label || `${period.year} · Semester ${period.semester}`}</option>)}</select></label>
        <p className="text-xs text-slate-500 dark:text-slate-400 sm:col-span-2 lg:col-span-4">Filters narrow the section selector. Your current section stays selected until you choose another.{filterError ? ' Branch and academic-period filters could not be loaded; use section-name search or reload this page.' : ''}</p>
      </fieldset>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg bg-slate-100 dark:bg-slate-800/70 px-3 py-2 text-sm text-slate-700 dark:text-slate-200">
        <span className="font-semibold">{section?.name || "Selected section"}</span>
        <span>{assignments.length} assigned courses</span>
        <span>{totalSlots} stored slots · proposed demand {proposedSlots}/{weeklyQuota} weekly slots</span>
      </div>
      {workloadLoadError && <p role="status" className="rounded-lg border border-amber-200 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/30 p-3 text-sm text-amber-900 dark:text-amber-100">Overall faculty workload projection is unavailable: {workloadLoadError}</p>}
      {!workloadLoadError && projectedFacultyLoads.length > 0 && <div role="status" className="rounded-lg border border-amber-200 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/30 p-3 text-sm text-amber-900 dark:text-amber-100"><p className="font-semibold">Projected course assignments exceed faculty workload caps.</p><ul className="mt-1 list-inside list-disc">{projectedFacultyLoads.map(({ faculty, slots, cap }) => <li key={faculty.id}>{faculty.name}: {slots} assigned slots against a {cap}-slot weekly cap.</li>)}</ul><p className="mt-1 text-xs">These are soft workload limits; review them before saving or generating a timetable.</p></div>}

      {assignments.length === 0 && (
        <div className="grid gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
          <label className="block text-sm font-semibold text-slate-700 dark:text-slate-200">Copy an existing curriculum template from this branch and year
            <select aria-label="Curriculum template section" value={templateSectionId} onChange={(event) => setTemplateSectionId(event.target.value ? Number(event.target.value) : "")} className="mt-1 min-h-11 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 text-sm text-slate-900 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">
              <option value="">Choose a template section</option>
              {templateSections.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <button type="button" onClick={() => void cloneTemplate()} disabled={templateSectionId === "" || isCloning || isSavingNew || savingAssignmentId !== null || isLoading || Boolean(loadError)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-blue-700 px-3 text-sm font-semibold text-blue-800 dark:text-blue-200 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">{isCloning ? "Copying…" : "Copy curriculum template"}</button>
          {templateSections.length === 0 && <p className="text-xs text-slate-500 dark:text-slate-400 sm:col-span-2">No other section shares this branch and year. You can add courses manually below.</p>}
        </div>
      )}
      {quotaExceeded && <p role="alert" className="rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 p-3 text-sm text-red-800 dark:text-red-200">Curriculum demand exceeds this section&apos;s {weeklyQuota}-slot weekly limit. Existing assignments can be corrected or reduced; added demand above the limit is blocked.</p>}

      {loadError && (
        <div role="alert" className="flex flex-col gap-3 rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 p-3 text-sm text-red-800 dark:text-red-200 sm:flex-row sm:items-center sm:justify-between">
          <span>{loadError}</span>
          <button type="button" onClick={() => void loadAssignments()} className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-red-300 dark:border-red-800 px-3 font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-500">
            <RefreshCw className="h-4 w-4" /> Retry
          </button>
        </div>
      )}
      {mutationError && <p role="alert" className="rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/30 p-3 text-sm text-red-800 dark:text-red-200">{mutationError}</p>}
      {savedMessage && <p role="status" aria-live="polite" className="rounded-xl border border-emerald-200 dark:border-emerald-900 bg-emerald-50 dark:bg-emerald-950/30 p-3 text-sm text-emerald-800 dark:text-emerald-200">{savedMessage}</p>}

      {isLoading ? (
        <div role="status" aria-live="polite" className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 text-sm text-slate-600 dark:text-slate-300">Loading section curriculum…</div>
      ) : !loadError && assignments.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 p-5 text-sm text-slate-600 dark:text-slate-300">No courses are assigned to this section yet. Add one below.</div>
      ) : (
        <div className="space-y-3">
          {assignments.map((assignment) => {
            const draft = drafts[assignment.id] || assignmentRequest(assignment);
            const facultyLabel = `${assignment.subject_code} faculty`;
            return (
              <details key={assignment.id} open={assignments.length === 1} className="rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                <summary className="min-h-12 cursor-pointer rounded-xl px-4 py-3 text-sm font-semibold text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 dark:text-white">{assignment.subject_code} · {assignment.subject_name} · {draft.lecture_slots_needed} L / {draft.tutorial_slots_needed} T / {draft.lab_slots_needed} P · Edit assignment</summary>
              <article className="border-t border-slate-200 p-4 dark:border-slate-800">
                <div className="mb-3 flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between">
                  <div className="flex items-start justify-between gap-3"><h3 className="font-bold text-slate-900 dark:text-white">{assignment.subject_code} teaching components</h3><button type="button" aria-label={`Remove ${assignment.subject_code} assignment`} onClick={() => void removeAssignment(assignment)} disabled={savingAssignmentId !== null || isSavingNew || isCloning} className="inline-flex min-h-10 min-w-10 shrink-0 items-center justify-center rounded-lg border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-500"><Trash2 className="h-4 w-4" /></button></div>
                  <span className="text-xs text-slate-500 dark:text-slate-400">{draft.lecture_slots_needed + draft.tutorial_slots_needed + draft.lab_slots_needed} weekly slots</span>
                </div>
                <div className="grid gap-3 sm:grid-cols-3">
                  {renderSlotInput(draft.lecture_slots_needed, `${assignment.subject_code} lecture slots`, (value) => updateDraft(assignment.id, { lecture_slots_needed: value }))}
                  {renderSlotInput(draft.tutorial_slots_needed, `${assignment.subject_code} tutorial slots`, (value) => updateDraft(assignment.id, { tutorial_slots_needed: value }))}
                  {renderSlotInput(draft.lab_slots_needed, `${assignment.subject_code} lab slots`, (value) => updateDraft(assignment.id, { lab_slots_needed: value }))}
                </div>
                <div className="mt-3 grid gap-3 sm:grid-cols-2">
                  {renderFacultySelect(draft.lecture_faculty_id, `${facultyLabel} for lectures`, (value) => updateDraft(assignment.id, { lecture_faculty_id: value }))}
                  {renderFacultySelect(draft.tutorial_faculty_id, `${facultyLabel} for tutorials`, (value) => updateDraft(assignment.id, { tutorial_faculty_id: value }))}
                  {renderFacultySelect(draft.lab_lead_faculty_id, `${facultyLabel} lab lead`, (value) => updateDraft(assignment.id, { lab_lead_faculty_id: value }))}
                  <FacultyTeamPicker label={`${assignment.subject_code} lab co-instructors`} faculty={facultyOptions} value={draft.lab_co_faculty_ids || []} onChange={(ids) => updateDraft(assignment.id, { lab_co_faculty_ids: ids })} />
                </div>
                <label className="mt-3 block text-sm text-slate-700 dark:text-slate-200">Consecutive lab periods
                  <select aria-label={`${assignment.subject_code} consecutive lab periods`} value={draft.lab_consecutive_override ?? ""} onChange={(event) => updateDraft(assignment.id, { lab_consecutive_override: event.target.value ? Number(event.target.value) : null })} className="ml-3 min-h-10 rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900">
                    <option value="">Course default</option><option value="1">1 period</option><option value="2">2 periods</option><option value="3">3 periods</option>
                  </select>
                </label>
                <div className="mt-3 flex justify-end">
                  <button
                    type="button"
                    onClick={() => void saveAssignment(assignment.id)}
                    disabled={savingAssignmentId !== null || isSavingNew || isCloning || isLoading || Boolean(loadError)}
                    className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-blue-700 px-3 text-sm font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2"
                  >
                    <Save className="h-4 w-4" />
                    {savingAssignmentId === assignment.id ? "Saving…" : "Save assignment"}
                  </button>
                </div>
              </article>
              </details>
            );
          })}
        </div>
      )}

      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4" aria-labelledby="add-course-assignment-title">
        <h3 id="add-course-assignment-title" className="flex items-center gap-2 font-bold text-slate-900 dark:text-white"><Plus className="h-4 w-4" /> Add a course</h3>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="block text-xs font-semibold text-slate-600 dark:text-slate-300">
            Course
            <select
              value={selectedNewSubjectId}
              onChange={(event) => {
                const id = event.target.value ? Number(event.target.value) : "";
                setSelectedNewSubjectId(id);
                const subjectItem = subjectList.find((item) => item.id === id);
                setNewDraft((current) => ({
                  ...current,
                  lecture_slots_needed: subjectItem?.lecture_hours || 0,
                  tutorial_slots_needed: subjectItem?.tutorial_hours || 0,
                  lab_slots_needed: subjectItem?.lab_hours || 0,
                }));
              }}
              className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2 text-sm text-slate-900 dark:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
            >
              <option value="">Choose a course</option>
              {availableSubjects.map((subjectItem) => <option key={subjectItem.id} value={subjectItem.id}>{subjectItem.code} — {subjectItem.full_name}</option>)}
            </select>
          </label>
          {renderSlotInput(newDraft.lecture_slots_needed, "Lecture slots", (value) => setNewDraft((current) => ({ ...current, lecture_slots_needed: value })))}
          {renderSlotInput(newDraft.tutorial_slots_needed, "Tutorial slots", (value) => setNewDraft((current) => ({ ...current, tutorial_slots_needed: value })))}
          {renderSlotInput(newDraft.lab_slots_needed, "Lab slots", (value) => setNewDraft((current) => ({ ...current, lab_slots_needed: value })))}
        </div>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {renderFacultySelect(newDraft.lecture_faculty_id, "Lecture faculty for new course", (value) => setNewDraft((current) => ({ ...current, lecture_faculty_id: value })))}
          {renderFacultySelect(newDraft.tutorial_faculty_id, "Tutorial faculty for new course", (value) => setNewDraft((current) => ({ ...current, tutorial_faculty_id: value })))}
          {renderFacultySelect(newDraft.lab_lead_faculty_id, "Lab lead for new course", (value) => setNewDraft((current) => ({ ...current, lab_lead_faculty_id: value })))}
        </div>
        <label className="mt-3 block text-sm text-slate-700 dark:text-slate-200">Consecutive lab periods for new course
          <select aria-label="Consecutive lab periods for new course" value={newDraft.lab_consecutive_override ?? ""} onChange={(event) => setNewDraft((current) => ({ ...current, lab_consecutive_override: event.target.value ? Number(event.target.value) : null }))} className="ml-3 min-h-10 rounded-lg border border-slate-300 bg-white px-3 dark:border-slate-700 dark:bg-slate-900">
            <option value="">Course default</option><option value="1">1 period</option><option value="2">2 periods</option><option value="3">3 periods</option>
          </select>
        </label>
        <div className="mt-3"><FacultyTeamPicker label="Lab co-instructors for new course" faculty={facultyOptions} value={newDraft.lab_co_faculty_ids || []} onChange={(ids) => setNewDraft((current) => ({ ...current, lab_co_faculty_ids: ids }))} /></div>
        {selectedNewSubject && <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">Weekly demand was initialized from the course catalog and can be adjusted for this section.</p>}
        <div className="mt-3 flex justify-end">
          <button
            type="button"
            onClick={() => void addAssignment()}
            disabled={selectedNewSubjectId === "" || savingAssignmentId !== null || isSavingNew || isCloning || isLoading || Boolean(loadError) || totalSlots + newDraft.lecture_slots_needed + newDraft.tutorial_slots_needed + newDraft.lab_slots_needed > weeklyQuota}
            className="inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-blue-700 px-3 text-sm font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 focus-visible:ring-offset-2"
          >
            <Plus className="h-4 w-4" />
            {isSavingNew ? "Adding…" : "Add course to section"}
          </button>
        </div>
      </section>

      <p className="flex items-start gap-2 text-xs text-slate-500 dark:text-slate-400">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
        The API validates weekly section capacity. Faculty assignments and course demand affect future solver runs; review the generated timetable after changing them.
      </p>
    </section>
  );
}
