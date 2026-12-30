"use client";

import { useUnsavedMasterChanges } from "@/hooks/useDirtyForm";
import { formatApiError } from "@/lib/api-errors";
import { usePendingMasterMutation } from "@/hooks/useDirtyForm";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { BookOpen, CheckCircle2, ChevronDown, ChevronLeft, ChevronRight, Download, LayoutGrid, List, Plus, RefreshCw, Search, Users, X } from "lucide-react";
import { downloadCsv } from "@/lib/csv-export";
import { AssignmentEditor, AssignmentEditorDraft } from "./AssignmentEditor";
import { confirmDiscardMasterChanges } from "@/hooks/useDirtyForm";
import { timetableApi } from "@/lib/api";
import { institutionsApi } from "@/lib/institutionsApi";
import { getSavedEnum, getSavedJsonState, getSavedPositiveInt, getSavedState, saveJsonState, saveState } from "@/lib/persistence";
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
  const [sectionMaxLab, setSectionMaxLab] = useState<number | null>(null);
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
  const [sortBy, setSortBy] = useState<'CODE_ASC' | 'CODE_DESC' | 'NAME_ASC' | 'DEMAND_DESC' | 'DEMAND_ASC' | 'MISSING_FIRST'>('CODE_ASC');
  const [viewMode, setViewMode] = useState<'table' | 'grid'>('table');
  const [courseFocusId, setCourseFocusId] = useState<number | null>(initialCourseId);
  const [workloadScope, setWorkloadScope] = useState('section');
  const [prefsHydrated, setPrefsHydrated] = useState(false);
  const requestGeneration = useRef(0);
  usePendingMasterMutation(isSavingNew || isCloning || savingAssignmentId !== null);
  const appliedInitialSection = useRef(initialSectionId);
  useEffect(() => { setCourseFocusId(initialCourseId ?? null); }, [initialCourseId]);
  const [branches, setBranches] = useState<BranchMaster[]>([]);
  const [periods, setPeriods] = useState<AcademicYearMaster[]>([]);
  const [filterError, setFilterError] = useState(false);
  const [filters, setFilters] = useState({ search: '', year: '', branch: '', period: '' });

  useEffect(() => {
    if (initialSectionId === null) {
      const savedSectionId = getSavedPositiveInt('vfstr_configure_assignments_section_id');
      if (savedSectionId && sectionList.some((section) => section.id === savedSectionId)) {
        setSelectedSectionId(savedSectionId);
      }
    }
    const savedFilters = getSavedJsonState<{ year?: string; branch?: string; period?: string }>('vfstr_configure_assignments_filters', {});
    setFilters({
      search: '',
      year: typeof savedFilters?.year === 'string' ? savedFilters.year : '',
      branch: typeof savedFilters?.branch === 'string' ? savedFilters.branch : '',
      period: typeof savedFilters?.period === 'string' ? savedFilters.period : '',
    });
    setCourseSearch(getSavedState('vfstr_configure_assignments_course_search', undefined, ''));
    setCourseFilter(getSavedEnum('vfstr_configure_assignments_course_filter', ['all', 'missing', 'lab', 'self'] as const, 'all'));
    setSortBy(getSavedEnum('vfstr_configure_assignments_sort', ['CODE_ASC', 'CODE_DESC', 'NAME_ASC', 'DEMAND_DESC', 'DEMAND_ASC', 'MISSING_FIRST'] as const, 'CODE_ASC'));
    setViewMode(getSavedEnum('vfstr_configure_assignments_view', ['table', 'grid'] as const, 'table'));
    setWorkloadScope(getSavedEnum('vfstr_configure_assignments_workload_scope', ['section', 'all'] as const, 'section'));
    setPrefsHydrated(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!prefsHydrated) return;
    if (selectedSectionId !== null) {
      saveState('vfstr_configure_assignments_section_id', selectedSectionId);
    }
    saveJsonState('vfstr_configure_assignments_filters', filters);
    saveState('vfstr_configure_assignments_course_search', courseSearch);
    saveState('vfstr_configure_assignments_course_filter', courseFilter);
    saveState('vfstr_configure_assignments_sort', sortBy);
    saveState('vfstr_configure_assignments_view', viewMode);
    saveState('vfstr_configure_assignments_workload_scope', workloadScope);
  }, [prefsHydrated, selectedSectionId, filters, courseSearch, courseFilter, sortBy, viewMode, workloadScope]);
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
  const matchesWith = (item: Section, target: typeof filters) => (
    item.name.toLowerCase().includes(target.search.toLowerCase()) &&
    (!target.year || String(item.year_level) === target.year) &&
    (!target.branch || String(item.branch_id) === target.branch) &&
    (!target.period || String(item.academic_year_id) === target.period)
  );
  const matchesSectionFilters = (item: Section) => matchesWith(item, filters);
  const matchingSections = sectionList.filter(matchesSectionFilters);
  const currentSectionMatchesFilters = selectedSectionId === null || matchingSections.some((item) => item.id === selectedSectionId);
  const sectionChoices = sectionList.filter((item) => item.id === selectedSectionId || matchesSectionFilters(item));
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
      setSectionMaxLab(null);
      return;
    }
    const targetSec = sectionList.find((item) => item.id === selectedSectionId) as (Section & { institution_id?: number }) | undefined;
    setSectionMaxLab(null);
    if (targetSec?.institution_id) {
      institutionsApi.getSectionEffectiveConfig(targetSec.institution_id, selectedSectionId)
        .then((res) => {
          if (generation !== requestGeneration.current) return;
          const maxBsz = res.data?.practical_policy?.configured ? res.data.practical_policy.max_block_size : null;
          setSectionMaxLab(typeof maxBsz === 'number' && maxBsz >= 1 ? maxBsz : null);
        })
        .catch(() => {
          if (generation === requestGeneration.current) setSectionMaxLab(null);
        });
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
  const hasUnsavedChanges = (editor === 'add' && (selectedNewSubjectId !== "" || newDraft.lecture_slots_needed > 0 || newDraft.tutorial_slots_needed > 0 || newDraft.lab_slots_needed > 0 || Boolean(newDraft.lecture_faculty_id || newDraft.tutorial_faculty_id || newDraft.lab_lead_faculty_id || newDraft.lab_co_faculty_ids?.length))) || assignments.some((assignment) => JSON.stringify(drafts[assignment.id]) !== JSON.stringify(assignmentRequest(assignment)));
  useUnsavedMasterChanges(hasUnsavedChanges);
  const updateSectionFilters = (next: typeof filters) => {
    setFilters(next);
    const nextMatches = sectionList.filter((item) => matchesWith(item, next));
    if (nextMatches.length > 0 && !nextMatches.some((item) => item.id === selectedSectionId) && !busy && !hasUnsavedChanges) {
      chooseSection(nextMatches[0].id);
    }
  };
  const templateSections = sectionList.filter((item) => item.id !== selectedSectionId && item.branch_id === section?.branch_id && item.year_level === section?.year_level);
  const projectedFacultyLoads = useMemo(() => {
    const loads = new Map<number, number>();
    const addLoad = (facultyId: number | null | undefined, hours: number) => {
      if (facultyId !== null && facultyId !== undefined) loads.set(facultyId, (loads.get(facultyId) || 0) + hours);
    };
    const persistedOtherSections = allAssignments.filter((item) => item.section_id !== selectedSectionId);
    const currentSectionDrafts = assignments.map((item) => ({ ...item, ...drafts[item.id] }));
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
      cap: faculty.max_hours_per_week ?? faculty.max_hours ?? null,
    })).filter((item) => (
      typeof item.cap === 'number'
      && Number.isFinite(item.cap)
      && item.cap > 0
      && item.slots > item.cap
    ));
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
    if (id === selectedSectionId || busy || !confirmDiscardMasterChanges()) return;
    requestGeneration.current += 1;
    setAssignments([]); setDrafts({}); resetNew(); setTemplateSectionId(''); setEditor(null);
    setMutationError(null); setSavedMessage(null); setCourseSearch(''); setCourseFilter('all'); setCourseFocusId(null);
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
  const linkedIds = new Set([
    ...assignments.flatMap((row) => [row.lecture_faculty_id, row.tutorial_faculty_id, row.lab_lead_faculty_id, ...(row.lab_co_faculty_ids || [])]),
    ...(selectedNewSubject ? [newDraft.lecture_faculty_id, newDraft.tutorial_faculty_id, newDraft.lab_lead_faculty_id, ...(newDraft.lab_co_faculty_ids || [])] : []),
  ].filter((id): id is number => id != null));
  const sectionOverloads = projectedFacultyLoads.filter(({ faculty }) => linkedIds.has(faculty.id));
  const reviewedLoads = workloadScope === 'section' ? sectionOverloads : projectedFacultyLoads;
  const labCount = assignments.filter((row) => row.lab_slots_needed > 0).length;
  const selfCount = assignments.filter((row) => selfDirected(row)).length;
  const visibleAssignments = assignments
    .filter((row) => (
      (courseFocusId === null || row.subject_id === courseFocusId)
      && `${row.subject_code} ${row.subject_name} ${personName(row.lecture_faculty_id)} ${personName(row.tutorial_faculty_id)} ${personName(row.lab_lead_faculty_id)}`.toLowerCase().includes(courseSearch.toLowerCase())
      && (courseFilter !== 'missing' || gaps(row) > 0)
      && (courseFilter !== 'lab' || row.lab_slots_needed > 0)
      && (courseFilter !== 'self' || selfDirected(row))
    ))
    .sort((a, b) => {
      const demandA = a.lecture_slots_needed + a.tutorial_slots_needed + a.lab_slots_needed;
      const demandB = b.lecture_slots_needed + b.tutorial_slots_needed + b.lab_slots_needed;
      if (sortBy === 'CODE_DESC') return b.subject_code.localeCompare(a.subject_code, undefined, { numeric: true });
      if (sortBy === 'NAME_ASC') return (a.subject_name || '').localeCompare(b.subject_name || '');
      if (sortBy === 'DEMAND_DESC') return demandB - demandA || a.subject_code.localeCompare(b.subject_code, undefined, { numeric: true });
      if (sortBy === 'DEMAND_ASC') return demandA - demandB || a.subject_code.localeCompare(b.subject_code, undefined, { numeric: true });
      if (sortBy === 'MISSING_FIRST') return gaps(b) - gaps(a) || a.subject_code.localeCompare(b.subject_code, undefined, { numeric: true });
      return a.subject_code.localeCompare(b.subject_code, undefined, { numeric: true });
    });
  const sectionIdx = matchingSections.findIndex((item) => item.id === selectedSectionId);
  const prevSection = sectionIdx > 0 ? matchingSections[sectionIdx - 1] : null;
  const nextSection = sectionIdx >= 0 && sectionIdx < matchingSections.length - 1 ? matchingSections[sectionIdx + 1] : null;
  const exportSectionAssignmentsCsv = () => {
    downloadCsv(
      `${(section?.name || 'section').replace(/[^a-z0-9_-]+/gi, '_')}-assignments.csv`,
      ['Section', 'Course Code', 'Course Title', 'Lecture Slots', 'Tutorial Slots', 'Lab Slots', 'Total Slots', 'Lecture Instructor', 'Tutorial Instructor', 'Lab Lead', 'Lab Co-Instructors', 'Missing Links'],
      visibleAssignments.map((row) => [
        section?.name || '',
        row.subject_code,
        row.subject_name,
        row.lecture_slots_needed,
        row.tutorial_slots_needed,
        row.lab_slots_needed,
        row.lecture_slots_needed + row.tutorial_slots_needed + row.lab_slots_needed,
        row.lecture_faculty_id != null ? personName(row.lecture_faculty_id) : '',
        row.tutorial_faculty_id != null ? personName(row.tutorial_faculty_id) : '',
        row.lab_lead_faculty_id != null ? personName(row.lab_lead_faculty_id) : '',
        (row.lab_co_faculty_ids || []).map((id) => personName(id)).join('; '),
        gaps(row),
      ]),
    );
  };
  const team = (row: SectionSubjectAssignment) => {
    if (selfDirected(row) && !row.lecture_faculty_id && !row.tutorial_faculty_id && !row.lab_lead_faculty_id) return <span className="it-record-meta">Self-directed / shared activity</span>;
    const coCount = row.lab_co_faculty_ids?.length || 0;
    return <div className="ca-team">{row.lecture_slots_needed > 0 && <p><span>L</span>{personName(row.lecture_faculty_id)}</p>}{row.tutorial_slots_needed > 0 && <p><span>T</span>{personName(row.tutorial_faculty_id)}</p>}{row.lab_slots_needed > 0 && <p><span>P</span>{personName(row.lab_lead_faculty_id)}{coCount > 0 && <small> +{coCount} co-instructor{coCount === 1 ? '' : 's'}</small>}</p>}</div>;
  };

  if (sectionList.length === 0) return <div role="status" className="it-panel it-empty"><strong>Create a section first</strong><p>Student sections are needed before courses and teaching teams can be assigned.</p></div>;

  return <section className="it-workspace ca-workspace space-y-3" aria-labelledby="section-curriculum-title">
    <h2 id="section-curriculum-title" className="sr-only">Curriculum assignments</h2>
    <div className="it-panel !px-3 !py-2.5 flex flex-wrap items-center justify-between gap-2" aria-label="Filter student sections">
      <div className="flex flex-wrap items-center gap-1.5">
        <div className="flex items-center gap-1 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] px-2.5 h-8 text-xs whitespace-nowrap">
          <span className="sr-only">Courses</span>
          <strong className="font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{isLoading ? '—' : assignments.length}</strong>
          <span aria-hidden="true" className="text-[#475569] dark:text-[#8a8f98]">courses</span>
        </div>
        <div className="flex items-center gap-1 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] px-2.5 h-8 text-xs whitespace-nowrap">
          <span className="sr-only">Weekly demand</span>
          <strong className="font-bold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{isLoading ? '—' : totalSlots}<small className="ml-0.5 font-normal text-[#475569] dark:text-[#8a8f98]">periods</small></strong>
        </div>
        <div className={`flex items-center gap-1 rounded-lg border px-2.5 h-8 text-xs whitespace-nowrap ${!isLoading && incompleteCourses > 0 ? 'bg-amber-50 dark:bg-amber-950/50 border-amber-200 dark:border-amber-800 text-amber-900 dark:text-amber-200' : 'bg-[#f6f9fc] dark:bg-[#141516] border-[#e3e8ee] dark:border-[#23252a] text-[#475569] dark:text-[#8a8f98]'}`}>
          <span className="sr-only">Courses needing links</span>
          <strong className="font-bold tabular-nums">{isLoading ? '—' : incompleteCourses}</strong>
          {!isLoading && incompleteCourses > 0 && selectedSectionId !== null ? (
            <Link
              href="/configure?tab=readiness"
              onClick={() => saveState('vfstr_configure_readiness_section', String(selectedSectionId))}
              className="hover:underline"
              title="Open readiness findings for this section"
            >
              unlinked
            </Link>
          ) : (
            <span aria-hidden="true">unlinked</span>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-1.5 ml-auto">
        <select aria-label="Year level" value={filters.year} onChange={(event) => updateSectionFilters({ ...filters, year: event.target.value })} className="!w-auto !h-8 !min-h-0 !px-2.5 !pr-7 rounded-lg !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-medium cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
          <option value="">All years</option>{[1,2,3,4].map((year) => <option key={year} value={year}>Year {year}</option>)}
        </select>
        <select aria-label="Branch" value={filters.branch} onChange={(event) => updateSectionFilters({ ...filters, branch: event.target.value })} className="!w-auto !max-w-[155px] !h-8 !min-h-0 !px-2.5 !pr-7 rounded-lg !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-medium cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
          <option value="">All branches</option>{branches.map((branch) => <option key={branch.id} value={branch.id}>{branch.code} · {branch.name}</option>)}
        </select>
        <select aria-label="Academic period" value={filters.period} onChange={(event) => updateSectionFilters({ ...filters, period: event.target.value })} className="!w-auto !max-w-[145px] !h-8 !min-h-0 !px-2.5 !pr-7 rounded-lg !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-medium cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
          <option value="">All periods</option>{periods.map((period) => <option key={period.id} value={period.id}>{period.label || `${period.year} · Semester ${period.semester}`}</option>)}
        </select>
        <div className="flex items-center gap-0.5">
          <button type="button" disabled={busy || !prevSection} aria-label="Previous section" title={prevSection ? `Previous: ${prevSection.name}` : 'No previous section'} onClick={() => prevSection && chooseSection(prevSection.id)} className="h-8 w-7 inline-flex items-center justify-center rounded-l-lg border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8] disabled:opacity-35 cursor-pointer">
            <ChevronLeft size={14} aria-hidden="true" />
          </button>
          <select id="assignment-student-section" aria-label="Student section" value={selectedSectionId ?? ''} disabled={busy} onChange={(event) => chooseSection(Number(event.target.value))} className="!w-auto !min-w-[126px] !max-w-[166px] !h-8 !min-h-0 !px-2 !pr-6 !rounded-none !border-x-0 !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-bold text-[#0d253d] dark:text-[#f7f8f8] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
            {sectionChoices.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}{activeSectionFilterCount > 0 && item.id === selectedSectionId && !currentSectionMatchesFilters ? ' (outside filter)' : ''}
              </option>
            ))}
          </select>
          <button type="button" disabled={busy || !nextSection} aria-label="Next section" title={nextSection ? `Next: ${nextSection.name}` : 'No next section'} onClick={() => nextSection && chooseSection(nextSection.id)} className="h-8 w-7 inline-flex items-center justify-center rounded-r-lg border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8] disabled:opacity-35 cursor-pointer">
            <ChevronRight size={14} aria-hidden="true" />
          </button>
        </div>
        {activeSectionFilterCount > 0 && (
          <>
            <span className="rounded-full bg-indigo-50 dark:bg-indigo-950/60 border border-indigo-200 dark:border-indigo-800 px-1.5 py-0.5 text-[11px] font-semibold text-[#533afd] dark:text-indigo-300 tabular-nums whitespace-nowrap" aria-label={`${activeSectionFilterCount} active section filters`} title={`${matchingSections.length} matching sections`}>{matchingSections.length} match</span>
            {!currentSectionMatchesFilters && matchingSections.length > 0 && (
              <button type="button" disabled={busy} onClick={() => chooseSection(matchingSections[0].id)} className="h-8 px-2 rounded-lg border border-amber-300 dark:border-amber-700 bg-amber-50 dark:bg-amber-950/50 text-xs font-semibold text-amber-900 dark:text-amber-200 hover:bg-amber-100 cursor-pointer whitespace-nowrap">
                Switch to {matchingSections[0].name}
              </button>
            )}
            <button type="button" aria-label="Reset section filters" onClick={resetSectionFilters} className="h-8 px-2 rounded-lg text-xs font-semibold text-[#533afd] dark:text-indigo-300 hover:bg-indigo-50 dark:hover:bg-indigo-950/50 cursor-pointer whitespace-nowrap">Reset</button>
          </>
        )}
        <button type="button" aria-label="Refresh" title="Refresh assignments" onClick={() => void loadAssignments()} disabled={busy || isLoading} className="it-button !h-8 !min-h-0 !px-2 shrink-0"><RefreshCw size={14} aria-hidden="true" /></button>
      </div>
      {filterError && <p className="w-full text-[11px] text-amber-800 dark:text-amber-300 m-0">Branch and period filters are unavailable.</p>}
    </div>
    {loadError && <div role="alert" className="it-notice it-notice-error"><span className="flex-1">{loadError}</span><button type="button" onClick={() => void loadAssignments()} className="it-button">Retry</button></div>}
    {mutationError && editor === null && <div role="alert" className="it-notice it-notice-error">{mutationError}</div>}
    {savedMessage && <div role="status" aria-live="polite" className="it-notice it-notice-success"><CheckCircle2 aria-hidden="true" /><span>{savedMessage}</span><button type="button" onClick={() => setSavedMessage(null)} aria-label="Dismiss confirmation" className="it-button it-button-quiet ml-auto"><X aria-hidden="true" /></button></div>}
    <div className="bg-white dark:bg-[#0f1011] p-3.5 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="relative w-full sm:flex-1 sm:max-w-sm">
          <Search className="w-3.5 h-3.5 pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#475569] dark:text-[#8a8f98]" aria-hidden="true" />
          <input type="search" aria-label="Search assigned courses" placeholder="Search course code, title or instructor…" value={courseSearch} onChange={(event) => setCourseSearch(event.target.value)} className="!w-full !h-9 !pl-8 !pr-3 !min-h-0 !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] rounded-lg text-xs font-medium text-[#0d253d] dark:text-[#f7f8f8] placeholder:text-[#475569] dark:placeholder:text-[#8a8f98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]" />
        </div>
        <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
          <select aria-label="Sort assigned courses" value={sortBy} onChange={(event) => setSortBy(event.target.value as typeof sortBy)} className="!w-auto !h-9 !min-h-0 !px-2.5 !pr-7 rounded-lg !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer">
            <option value="CODE_ASC">Sort: Code A–Z</option>
            <option value="CODE_DESC">Sort: Code Z–A</option>
            <option value="NAME_ASC">Sort: Title A–Z</option>
            <option value="DEMAND_DESC">Sort: Demand ↓</option>
            <option value="DEMAND_ASC">Sort: Demand ↑</option>
            <option value="MISSING_FIRST">Sort: Unassigned first</option>
          </select>
          <button type="button" onClick={exportSectionAssignmentsCsv} disabled={isLoading || visibleAssignments.length === 0} className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] px-2.5 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] hover:border-[#cbd5e1] disabled:opacity-50 whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]">
            <Download size={14} aria-hidden="true" /> Export CSV
          </button>
          <div className="flex h-9 items-center bg-[#f6f9fc] dark:bg-[#141516] p-0.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a]">
            <button type="button" title="Card View" aria-label="Show assignments as cards" aria-pressed={viewMode === 'grid'} onClick={() => setViewMode('grid')} className={`p-1.5 rounded-md cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${viewMode === 'grid' ? 'bg-white dark:bg-[#0f1011] text-[#533afd] dark:text-indigo-300 shadow-sm' : 'text-[#475569] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]'}`}>
              <LayoutGrid className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
            <button type="button" title="Table View" aria-label="Show assignments as a table" aria-pressed={viewMode === 'table'} onClick={() => setViewMode('table')} className={`p-1.5 rounded-md cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${viewMode === 'table' ? 'bg-white dark:bg-[#0f1011] text-[#533afd] dark:text-indigo-300 shadow-sm' : 'text-[#475569] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]'}`}>
              <List className="w-3.5 h-3.5" aria-hidden="true" />
            </button>
          </div>
          <button type="button" onClick={() => openEditor('add')} disabled={busy || isLoading || Boolean(loadError) || availableSubjects.length === 0} className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#533afd] hover:bg-[#442be0] disabled:opacity-50 px-3.5 text-xs font-semibold text-white transition-colors motion-reduce:transition-none whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2"><Plus size={14} aria-hidden="true" />Add course</button>
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#e3e8ee] dark:border-[#23252a] pt-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          {([
            ['all', `All (${assignments.length})`],
            ['missing', `Needs links (${incompleteCourses})`],
            ['lab', `Has lab (${labCount})`],
            ['self', `Self-directed (${selfCount})`],
          ] as const).map(([key, label]) => (
            <button key={key} type="button" aria-pressed={courseFilter === key} onClick={() => setCourseFilter(key)} className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${courseFilter === key ? (key === 'missing' ? 'bg-amber-700 text-white shadow-sm' : key === 'all' ? 'bg-[#0d253d] dark:bg-[#f7f8f8] text-white dark:text-[#0d253d] shadow-sm' : 'bg-[#533afd] text-white shadow-sm') : key === 'missing' && incompleteCourses > 0 ? 'bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800' : 'bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]'}`}>
              {label}
            </button>
          ))}
          {courseFocusId !== null && <button type="button" onClick={() => setCourseFocusId(null)} className="px-2.5 py-1 rounded-lg text-xs font-semibold text-[#533afd] dark:text-indigo-300 hover:bg-indigo-50 dark:hover:bg-indigo-950/50 cursor-pointer">Clear issue focus · show all courses</button>}
        </div>
        <h3 className="text-xs font-medium text-[#475569] dark:text-[#8a8f98] m-0 hidden md:block">Assigned courses · click any row or card to edit</h3>
      </div>
    </div>
    <div className="it-panel !p-3.5">
      {isLoading ? <div role="status" className="it-empty">Loading section curriculum…</div> : loadError ? <div className="it-empty">The curriculum could not be loaded. Retry before editing assignments.</div> : assignments.length === 0 ? <div className="it-empty"><BookOpen size={24} className="mx-auto mb-3" aria-hidden="true" /><strong>No courses are assigned to this section yet.</strong><p>Add a course or copy a matching curriculum template below.</p></div> : visibleAssignments.length === 0 ? <div className="it-empty"><strong>No matching courses</strong><p>Try another search or course filter.</p></div> : viewMode === 'grid' ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 pt-1">
          {visibleAssignments.map((row) => {
            const total = row.lecture_slots_needed + row.tutorial_slots_needed + row.lab_slots_needed;
            const gapCount = gaps(row);
            return (
              <div
                key={row.id}
                role="button"
                tabIndex={0}
                aria-label={`Edit ${row.subject_code} assignment`}
                onClick={() => openEditor(row.id)}
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openEditor(row.id); } }}
                className="group rounded-xl border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc]/60 dark:bg-[#141516] p-3.5 hover:border-[#533afd]/60 hover:shadow-sm transition-[border-color,box-shadow] cursor-pointer flex flex-col justify-between gap-2.5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-[#533afd] dark:text-indigo-300 bg-indigo-50/70 dark:bg-indigo-950/60 px-2 py-0.5 rounded border border-indigo-200/80 dark:border-indigo-800/70">{row.subject_code}</span>
                    <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap ${gapCount ? 'bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800' : 'bg-white dark:bg-[#0f1011] text-[#475569] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a]'}`}>
                      {gapCount ? `${gapCount} unassigned` : selfDirected(row) ? 'Self-directed' : 'Linked'}
                    </span>
                  </div>
                  <p className="font-semibold text-sm text-[#0d253d] dark:text-[#f7f8f8] leading-snug line-clamp-2">{row.subject_name}</p>
                  <div className="flex items-center justify-between text-[11px] font-semibold tabular-nums pt-1">
                    <div className="flex items-center gap-1.5">
                      <span className="px-1.5 py-0.5 rounded bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">L {row.lecture_slots_needed}</span>
                      <span className="px-1.5 py-0.5 rounded bg-emerald-50 dark:bg-emerald-950/60 text-emerald-800 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">T {row.tutorial_slots_needed}</span>
                      <span className="px-1.5 py-0.5 rounded bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800">P {row.lab_slots_needed}</span>
                    </div>
                    <span className="text-[#475569] dark:text-[#8a8f98]">{total} {total === 1 ? 'slot' : 'slots'}/wk</span>
                  </div>
                  <div className="pt-1 text-xs">{team(row)}</div>
                </div>
                <div className="pt-2 border-t border-[#e3e8ee] dark:border-[#23252a] flex items-center justify-between text-xs font-semibold text-[#533afd] dark:text-indigo-300">
                  <span>Edit assignment</span>
                  <span aria-hidden="true">→</span>
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <table className="it-table ca-table"><thead><tr><th scope="col">Course</th><th scope="col">Weekly demand</th><th scope="col">Teaching team</th><th scope="col">Faculty links</th><th scope="col" className="text-right">Action</th></tr></thead><tbody>{visibleAssignments.map((row) => <tr key={row.id} tabIndex={0} onClick={() => openEditor(row.id)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openEditor(row.id); } }} className="hover:bg-[#f6f9fc] dark:hover:bg-[#141516] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#533afd]"><td><span className="inline-flex font-mono text-[11px] font-semibold text-[#533afd] dark:text-indigo-300 bg-indigo-50/70 dark:bg-indigo-950/60 px-2 py-0.5 rounded border border-indigo-200/80 dark:border-indigo-800/70 mb-1">{row.subject_code}</span><p className="it-record-title">{row.subject_name}</p></td><td><div className="ca-demand"><span>L <b>{row.lecture_slots_needed}</b></span><span>T <b>{row.tutorial_slots_needed}</b></span><span>P <b>{row.lab_slots_needed}</b></span></div><p className="it-record-meta">{(() => { const t = row.lecture_slots_needed + row.tutorial_slots_needed + row.lab_slots_needed; return `${t} ${t === 1 ? 'slot' : 'slots'} / week`; })()}</p></td><td>{team(row)}</td><td><span className={`it-badge whitespace-nowrap ${gaps(row) ? 'ca-needs-links' : ''}`}>{gaps(row) ? `${gaps(row)} unassigned` : selfDirected(row) ? 'Self-directed' : 'Linked'}</span></td><td className="text-right"><button type="button" aria-label={`Edit ${row.subject_code} assignment`} onClick={(e) => { e.stopPropagation(); openEditor(row.id); }} disabled={busy} className="it-button it-button-quiet">Edit</button></td></tr>)}</tbody></table>
      )}
    </div>
    {!isLoading && !loadError && assignments.length === 0 && <details className="it-panel ca-template"><summary>Copy a curriculum template<ChevronDown size={16} aria-hidden="true" /></summary><div className="ca-template-body"><label className="it-field">Template section<select aria-label="Curriculum template section" value={templateSectionId} disabled={busy} onChange={(event) => setTemplateSectionId(event.target.value ? Number(event.target.value) : '')}><option value="">Choose a template section</option>{templateSections.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><p className="it-note">{templateSections.length ? 'Templates come from another section in the same branch and year.' : 'No matching template is available. Add courses individually.'}</p><button type="button" onClick={() => void cloneTemplate()} disabled={templateSectionId === '' || busy} className="it-button">{isCloning ? 'Copying…' : 'Copy curriculum template'}</button></div></details>}
    {!isLoading && !loadError && <details className="it-panel ca-workload"><summary><Users size={17} aria-hidden="true" /><span>Faculty workload review</span><span className="it-badge">{workloadLoadError ? 'Unavailable' : `${sectionOverloads.length} linked instructors above cap`}</span><ChevronDown size={16} aria-hidden="true" /></summary><div className="ca-workload-body">{workloadLoadError ? <p className="it-description">Workload projection could not be loaded: {workloadLoadError}</p> : <><div className="it-header"><p className="it-description">Projected totals use course assignments across sections. Workload caps are review warnings.</p><label className="it-field">Review scope<select aria-label="Workload review scope" value={workloadScope} onChange={(event) => setWorkloadScope(event.target.value)}><option value="section">This section’s instructors</option><option value="all">All instructors</option></select></label></div>{reviewedLoads.length === 0 ? <p className="it-note">No instructors above their configured weekly cap in this scope.</p> : <ul className="ca-workload-list">{reviewedLoads.map(({ faculty, slots, cap }) => <li key={faculty.id}><span>{faculty.name}</span><strong>{slots} / {cap}<small> slots</small></strong></li>)}</ul>}</>}</div></details>}
    <p className="it-note">Course demand and faculty links are shared master data. Validate the generated timetable after making changes.</p>
    {editor !== null && <AssignmentEditor assignment={selectedAssignment} selectedCourseId={selectedNewSubjectId} courses={availableSubjects} faculty={facultyOptions} draft={selectedAssignment ? drafts[selectedAssignment.id] || assignmentRequest(selectedAssignment) : newDraft} sectionName={section?.name || 'Selected section'} storedTotal={totalSlots} maxLabConsecutive={sectionMaxLab} busy={busy} error={mutationError} onClose={closeEditor} onCourseChange={chooseCourse} onChange={(changes: Partial<AssignmentEditorDraft>) => { if (selectedAssignment) updateDraft(selectedAssignment.id, changes); else { setNewDraft((current) => ({ ...current, ...changes })); setMutationError(null); } }} onSubmit={() => { if (selectedAssignment) void saveAssignment(selectedAssignment.id); else void addAssignment(); }} onRemove={() => { if (selectedAssignment) void removeAssignment(selectedAssignment); }} />}
  </section>;
}
