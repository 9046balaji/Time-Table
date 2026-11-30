"use client";

import { useUnsavedMasterChanges } from "@/hooks/useDirtyForm";
import { formatApiError } from "@/lib/api-errors";
import { usePendingMasterMutation } from "@/hooks/useDirtyForm";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BookOpen, CheckCircle2, ChevronDown, Filter, Plus, RefreshCw, Search, ShieldCheck, Users, X } from "lucide-react";
import { AssignmentEditor, AssignmentEditorDraft } from "./AssignmentEditor";
import { confirmDiscardMasterChanges } from "@/hooks/useDirtyForm";
import { timetableApi } from "@/lib/api";
import { AcademicYearMaster, BranchMaster, Faculty, Section, SectionSubjectAssignment, SectionSubjectMapRequest, Subject } from "@/lib/types";

interface SectionSubjectAssignmentManagerProps {
  sectionList: Section[];
  facultyList: Faculty[];
  subjectList: Subject[];
  initialSectionId?: number | null;
  initialCourseId?: number | null;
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
  initialCourseId = null,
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
  const [isLoading, setIsLoading] = useState(true);
  const [isSavingNew, setIsSavingNew] = useState(false);
  const [isCloning, setIsCloning] = useState(false);
  const [savingAssignmentId, setSavingAssignmentId] = useState<number | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [workloadLoadError, setWorkloadLoadError] = useState<string | null>(null);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const [savedMessage, setSavedMessage] = useState<string | null>(null);
  const [editor, setEditor] = useState<'add' | number | null>(null);
  const [courseSearch, setCourseSearch] = useState('');
  const [courseFilter, setCourseFilter] = useState('all');
  const [courseFocusId, setCourseFocusId] = useState<number | null>(initialCourseId);
  const [workloadScope, setWorkloadScope] = useState('section');
  const requestGeneration = useRef(0);
  usePendingMasterMutation(isSavingNew || isCloning || savingAssignmentId !== null);
  const appliedInitialSection = useRef(initialSectionId);
  useEffect(() => { setCourseFocusId(initialCourseId ?? null); }, [initialCourseId]);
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
  const activeSectionFilterCount = Object.values(filters).filter((value) => value.trim().length > 0).length;
  const resetSectionFilters = () => setFilters({ search: '', year: '', branch: '', period: '' });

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
  const sectionYear = Number(section?.year_level ?? section?.year);
  const weeklyQuota = sectionYear === 2 ? 36 : sectionYear === 3 ? 45 : sectionYear === 4 ? 39 : 48;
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
  const quotaExceeded = totalSlots > weeklyQuota;
  useUnsavedMasterChanges((editor === 'add' && (selectedNewSubjectId !== "" || newDraft.lecture_slots_needed > 0 || newDraft.tutorial_slots_needed > 0 || newDraft.lab_slots_needed > 0 || Boolean(newDraft.lecture_faculty_id || newDraft.tutorial_faculty_id || newDraft.lab_lead_faculty_id || newDraft.lab_co_faculty_ids?.length))) || assignments.some((assignment) => JSON.stringify(drafts[assignment.id]) !== JSON.stringify(assignmentRequest(assignment))));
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
      setEditor(null);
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
      setEditor(null);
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
      setEditor(null);
      setSavedMessage(`${assignment.subject_code} removed from the section curriculum.`);
      await loadAssignments(null, true);
    } catch (error: unknown) {
      setMutationError(errorMessage(error));
    } finally {
      setSavingAssignmentId(null);
    }
  };

  const busy = isSavingNew || isCloning || savingAssignmentId !== null;
  const selectedAssignment = typeof editor === 'number' ? assignments.find((row) => row.id === editor) || null : null;
  const resetNew = () => {
    setSelectedNewSubjectId('');
    setNewDraft({ lecture_slots_needed: 0, tutorial_slots_needed: 0, lab_slots_needed: 0, lecture_faculty_id: null, tutorial_faculty_id: null, lab_lead_faculty_id: null, lab_co_faculty_ids: [] });
  };
  const closeEditor = () => {
    if (busy || !confirmDiscardMasterChanges()) return;
    if (selectedAssignment) setDrafts((current) => ({ ...current, [selectedAssignment.id]: assignmentRequest(selectedAssignment) }));
    resetNew(); setEditor(null); setMutationError(null);
  };
  const openEditor = (value: 'add' | number) => {
    if (busy || isLoading || loadError || !confirmDiscardMasterChanges()) return;
    setMutationError(null); setSavedMessage(null); setEditor(value);
    if (value === 'add') resetNew();
  };
  const chooseSection = (id: number) => {
    if (busy || !confirmDiscardMasterChanges()) return;
    requestGeneration.current += 1;
    setAssignments([]); setDrafts({}); resetNew(); setTemplateSectionId(''); setEditor(null);
    setMutationError(null); setSavedMessage(null); setCourseSearch(''); setCourseFilter('all');
    setSelectedSectionId(id);
  };
  const chooseCourse = (id: number | '') => {
    const course = subjectList.find((item) => item.id === id);
    resetNew(); setSelectedNewSubjectId(id);
    setNewDraft({ lecture_slots_needed: course?.lecture_hours || 0, tutorial_slots_needed: course?.tutorial_hours || 0, lab_slots_needed: course?.lab_hours || 0, lecture_faculty_id: null, tutorial_faculty_id: null, lab_lead_faculty_id: null, lab_co_faculty_ids: [] });
    setMutationError(null);
  };
  const personName = (id: number | null | undefined) => id == null ? 'Unassigned' : facultyOptions.find((person) => person.id === id)?.name || `Instructor #${id} not found`;
  const selfDirected = (row: SectionSubjectAssignment) => {
    const course = subjectList.find((item) => item.id === row.subject_id);
    const type = (course?.slot_type || '').toUpperCase();
    const code = row.subject_code.toUpperCase();
    return ['SL_EL', 'LIBRARY', 'LIB', 'SL', 'MINORS', 'HONORS', 'M_H', 'OE', 'IIC'].includes(type) || ['22SL', '22LB', '22MH', '22OE'].some((prefix) => code.startsWith(prefix));
  };
  const gaps = (row: SectionSubjectAssignment) => selfDirected(row) ? 0 : [
    [row.lecture_slots_needed, row.lecture_faculty_id], [row.tutorial_slots_needed, row.tutorial_faculty_id], [row.lab_slots_needed, row.lab_lead_faculty_id],
  ].filter(([demand, id]) => Number(demand) > 0 && !facultyOptions.some((person) => person.id === id)).length;
  const incompleteCourses = assignments.filter((row) => gaps(row) > 0).length;
  const linkedIds = new Set(assignments.flatMap((row) => [row.lecture_faculty_id, row.tutorial_faculty_id, row.lab_lead_faculty_id, ...(row.lab_co_faculty_ids || [])]).filter((id): id is number => id != null));
  const sectionOverloads = projectedFacultyLoads.filter(({ faculty }) => linkedIds.has(faculty.id));
  const reviewedLoads = workloadScope === 'section' ? sectionOverloads : projectedFacultyLoads;
  const visibleAssignments = assignments.filter((row) => (courseFocusId === null || row.subject_id === courseFocusId) && `${row.subject_code} ${row.subject_name} ${personName(row.lecture_faculty_id)} ${personName(row.tutorial_faculty_id)} ${personName(row.lab_lead_faculty_id)}`.toLowerCase().includes(courseSearch.toLowerCase()) && (courseFilter !== 'missing' || gaps(row) > 0) && (courseFilter !== 'lab' || row.lab_slots_needed > 0));
  const team = (row: SectionSubjectAssignment) => {
    if (selfDirected(row) && !row.lecture_faculty_id && !row.tutorial_faculty_id && !row.lab_lead_faculty_id) return <span className="it-record-meta">Self-directed / shared activity</span>;
    return <div className="ca-team">{row.lecture_slots_needed > 0 && <p><span>L</span>{personName(row.lecture_faculty_id)}</p>}{row.tutorial_slots_needed > 0 && <p><span>T</span>{personName(row.tutorial_faculty_id)}</p>}{row.lab_slots_needed > 0 && <p><span>P</span>{personName(row.lab_lead_faculty_id)}{Boolean(row.lab_co_faculty_ids?.length) && <small> +{row.lab_co_faculty_ids?.length} co-instructors</small>}</p>}</div>;
  };

  if (sectionList.length === 0) return <div role="status" className="it-panel it-empty"><strong>Create a section first</strong><p>Student sections are needed before courses and teaching teams can be assigned.</p></div>;

  return <section className="it-workspace ca-workspace" aria-labelledby="section-curriculum-title">
    <h2 id="section-curriculum-title" className="sr-only">Curriculum assignments</h2>
    <div className="it-panel ca-section-bar">
      <label className="it-field">Student section<select aria-label="Student section" value={selectedSectionId ?? ''} disabled={busy} onChange={(event) => chooseSection(Number(event.target.value))}>{sectionChoices.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <div className="ca-summary">
        <div><span className="it-record-meta">Courses</span><strong className="tabular-nums">{isLoading ? '—' : assignments.length}</strong></div>
        <div><span className="it-record-meta">Weekly demand</span><strong className="tabular-nums">{isLoading ? '—' : `${totalSlots} / ${weeklyQuota}`}<small>slots</small></strong></div>
        <div><span className="it-record-meta">Need faculty links</span><strong className="tabular-nums">{isLoading ? '—' : incompleteCourses}</strong></div>
      </div>
      <button type="button" onClick={() => void loadAssignments()} disabled={busy || isLoading} className="it-button justify-self-start lg:justify-self-end"><RefreshCw aria-hidden="true" />Refresh</button>
    </div>
    <details className="ca-section-filters"><summary><Filter size={15} aria-hidden="true" /><span>Find another section</span>{activeSectionFilterCount > 0 && <span className="it-badge" aria-label={`${activeSectionFilterCount} active section filters`}>{activeSectionFilterCount} active</span>}<ChevronDown size={15} aria-hidden="true" /></summary><div className="ca-filters"><label className="it-field">Section name<input type="search" value={filters.search} onChange={(event) => setFilters({ ...filters, search: event.target.value })} /></label><label className="it-field">Year level<select value={filters.year} onChange={(event) => setFilters({ ...filters, year: event.target.value })}><option value="">All years</option>{[1,2,3,4].map((year) => <option key={year} value={year}>Year {year}</option>)}</select></label><label className="it-field">Branch<select value={filters.branch} onChange={(event) => setFilters({ ...filters, branch: event.target.value })}><option value="">All branches</option>{branches.map((branch) => <option key={branch.id} value={branch.id}>{branch.code} · {branch.name}</option>)}</select></label><label className="it-field">Academic period<select value={filters.period} onChange={(event) => setFilters({ ...filters, period: event.target.value })}><option value="">All periods</option>{periods.map((period) => <option key={period.id} value={period.id}>{period.label || `${period.year} · Semester ${period.semester}`}</option>)}</select></label><p className="it-note ca-form-wide">{sectionChoices.length} sections shown in the selector. Your current section stays selected.{filterError ? ' Branch and academic-period filters are unavailable; section-name search still works.' : ''}</p>{activeSectionFilterCount > 0 && <button type="button" onClick={resetSectionFilters} className="it-button it-button-quiet ca-form-wide">Reset section filters</button>}</div></details>
    {quotaExceeded && !isLoading && <div role="alert" className="it-notice ca-quota-notice"><ShieldCheck aria-hidden="true" /><div><strong>{totalSlots - weeklyQuota} slots above this section’s weekly limit</strong><p>Existing assignments can be corrected or reduced. Added demand above {weeklyQuota} slots is blocked.</p></div></div>}
    {loadError && <div role="alert" className="it-notice it-notice-error"><span className="flex-1">{loadError}</span><button type="button" onClick={() => void loadAssignments()} className="it-button">Retry</button></div>}
    {mutationError && editor === null && <div role="alert" className="it-notice it-notice-error">{mutationError}</div>}
    {savedMessage && <div role="status" aria-live="polite" className="it-notice it-notice-success"><CheckCircle2 aria-hidden="true" /><span>{savedMessage}</span><button type="button" onClick={() => setSavedMessage(null)} aria-label="Dismiss confirmation" className="it-button it-button-quiet ml-auto"><X aria-hidden="true" /></button></div>}
    <div className="it-panel"><div className="it-panel-top it-header mb-0"><div><h3 className="it-heading">Assigned courses</h3><p className="it-description">L = lecture · T = tutorial · P = practical</p></div><button type="button" onClick={() => openEditor('add')} disabled={busy || isLoading || Boolean(loadError) || availableSubjects.length === 0} className="it-button it-button-primary"><Plus aria-hidden="true" />Add course</button></div><div className="it-toolbar"><label className="it-search"><Search aria-hidden="true" /><span className="sr-only">Search assigned courses</span><input type="search" placeholder="Course code, title or instructor…" value={courseSearch} onChange={(event) => setCourseSearch(event.target.value)} /></label><select className="ca-course-filter" aria-label="Filter assigned courses" value={courseFilter} onChange={(event) => setCourseFilter(event.target.value)}><option value="all">All courses</option><option value="missing">Needs faculty links</option><option value="lab">Has practical demand</option></select>{courseFocusId !== null && <button type="button" onClick={() => setCourseFocusId(null)} className="it-button it-button-quiet">Clear issue focus · show all courses</button>}</div>
      {isLoading ? <div role="status" className="it-empty">Loading section curriculum…</div> : loadError ? <div className="it-empty">The curriculum could not be loaded. Retry before editing assignments.</div> : assignments.length === 0 ? <div className="it-empty"><BookOpen size={24} className="mx-auto mb-3" aria-hidden="true" /><strong>No courses are assigned to this section yet.</strong><p>Add a course or copy a matching curriculum template below.</p></div> : visibleAssignments.length === 0 ? <div className="it-empty"><strong>No matching courses</strong><p>Try another search or course filter.</p></div> : <table className="it-table ca-table"><thead><tr><th scope="col">Course</th><th scope="col">Weekly demand</th><th scope="col">Teaching team</th><th scope="col">Faculty links</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead><tbody>{visibleAssignments.map((row) => <tr key={row.id}><td><p className="ca-course-code">{row.subject_code}</p><p className="it-record-title">{row.subject_name}</p></td><td><div className="ca-demand"><span>L <b>{row.lecture_slots_needed}</b></span><span>T <b>{row.tutorial_slots_needed}</b></span><span>P <b>{row.lab_slots_needed}</b></span></div><p className="it-record-meta">{row.lecture_slots_needed + row.tutorial_slots_needed + row.lab_slots_needed} slots / week</p></td><td>{team(row)}</td><td><span className={`it-badge ${gaps(row) ? 'ca-needs-links' : ''}`}>{gaps(row) ? `${gaps(row)} unassigned` : selfDirected(row) ? 'Self-directed' : 'Linked'}</span></td><td><button type="button" aria-label={`Edit ${row.subject_code} assignment`} onClick={() => openEditor(row.id)} disabled={busy} className="it-button it-button-quiet">Edit</button></td></tr>)}</tbody></table>}
    </div>
    {!isLoading && !loadError && assignments.length === 0 && <details className="it-panel ca-template"><summary>Copy a curriculum template<ChevronDown size={16} aria-hidden="true" /></summary><div className="ca-template-body"><label className="it-field">Template section<select aria-label="Curriculum template section" value={templateSectionId} disabled={busy} onChange={(event) => setTemplateSectionId(event.target.value ? Number(event.target.value) : '')}><option value="">Choose a template section</option>{templateSections.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><p className="it-note">{templateSections.length ? 'Templates come from another section in the same branch and year.' : 'No matching template is available. Add courses individually.'}</p><button type="button" onClick={() => void cloneTemplate()} disabled={templateSectionId === '' || busy} className="it-button">{isCloning ? 'Copying…' : 'Copy curriculum template'}</button></div></details>}
    {!isLoading && !loadError && <details className="it-panel ca-workload"><summary><Users size={17} aria-hidden="true" /><span>Faculty workload review</span><span className="it-badge">{workloadLoadError ? 'Unavailable' : `${sectionOverloads.length} linked instructors above cap`}</span><ChevronDown size={16} aria-hidden="true" /></summary><div className="ca-workload-body">{workloadLoadError ? <p className="it-description">Workload projection could not be loaded: {workloadLoadError}</p> : <><div className="it-header"><p className="it-description">Projected totals use course assignments across sections. Workload caps are review warnings.</p><label className="it-field">Review scope<select value={workloadScope} onChange={(event) => setWorkloadScope(event.target.value)}><option value="section">This section’s instructors</option><option value="all">All instructors</option></select></label></div>{reviewedLoads.length === 0 ? <p className="it-note">No instructors above their configured weekly cap in this scope.</p> : <ul className="ca-workload-list">{reviewedLoads.map(({ faculty, slots, cap }) => <li key={faculty.id}><span>{faculty.name}</span><strong>{slots} / {cap}<small> slots</small></strong></li>)}</ul>}</>}</div></details>}
    <p className="it-note">Course demand and faculty links are shared master data. Validate the generated timetable after making changes.</p>
    {editor !== null && <AssignmentEditor assignment={selectedAssignment} selectedCourseId={selectedNewSubjectId} courses={availableSubjects} faculty={facultyOptions} draft={selectedAssignment ? drafts[selectedAssignment.id] || assignmentRequest(selectedAssignment) : newDraft} sectionName={section?.name || 'Selected section'} storedTotal={totalSlots} weeklyQuota={weeklyQuota} busy={busy} error={mutationError} onClose={closeEditor} onCourseChange={chooseCourse} onChange={(changes: Partial<AssignmentEditorDraft>) => { if (selectedAssignment) updateDraft(selectedAssignment.id, changes); else { setNewDraft((current) => ({ ...current, ...changes })); setMutationError(null); } }} onSubmit={() => { if (selectedAssignment) void saveAssignment(selectedAssignment.id); else void addAssignment(); }} onRemove={() => { if (selectedAssignment) void removeAssignment(selectedAssignment); }} />}
  </section>;
}
