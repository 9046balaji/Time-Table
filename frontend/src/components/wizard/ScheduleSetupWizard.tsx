"use client";

import React, { useState, useEffect, useMemo, useRef, useCallback } from "react";
import axios from "axios";
import {
  Loader2, CheckCircle2, Zap, ShieldCheck,
  RefreshCw, ChevronDown, ChevronUp, X, AlertCircle,
  ArrowRight, ArrowLeftRight, Lock, Layers, Database, Check, SlidersHorizontal,
  Search, Clock, CheckSquare, Square
} from "lucide-react";
import { timetableApi } from "@/lib/api";
import {
  CourseAssignmentInput,
  TimetableGenerationRequest,
  WizardGenerationResponse,
  WorkingVersionSummary,
  TimetableVersionInfo,
  Section,
  isSolveJobSnapshot
} from "@/lib/types";
import { TimetableGrid } from "@/components/timetable/TimetableGrid";
import { getActiveVersion, getSavedState, resolvePreferredVersion, saveActiveVersion, saveState } from "@/lib/persistence";
import { sortVersionsByOrder, pickDefaultVersion } from "@/lib/versionSort";
import { toast } from "@/hooks/useToast";
import { formatIndian12Hour, getInstitutionTimezone } from "@/lib/dateUtils";
import Link from "next/link";
import { useSolveJob, createSolveIdempotencyKey } from "@/hooks/useSolveJob";
import { SolveJobStatusPanel } from "@/components/solver/SolveJobStatusPanel";
import type { SlotEntry } from "@/components/timetable/TimetableGrid";
import { classifyWizardOutcome } from "@/components/wizard/wizardOutcome";
import { curriculumTimingError, parseWizardDefaults } from "@/components/wizard/wizardDefaults";
import {
  filterWizardSections,
  getWizardAcademicPeriodFilterOptions,
  getWizardBranchFilterOptions,
  getWizardSectionYear,
  getWizardYearFilterOptions,
  isWizardSectionSolverSupported,
  requireWizardSectionRecords,
  wizardSectionDisplayLabels,
} from "@/components/wizard/wizardSections";
import { formatApiError } from "@/lib/api-errors";

interface ScheduleSetupWizardProps {
  onSuccess?: (response: WizardGenerationResponse) => void;
}

type PreviewEntry = SlotEntry;

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function textValue(...values: unknown[]): string {
  const value = values.find((candidate) => typeof candidate === "string" && candidate.length > 0);
  return typeof value === "string" ? value : "";
}

function numberValue(value: unknown, fallback: number): number {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

function asWizardGenerationResponse(value: unknown): WizardGenerationResponse | null {
  const response = asRecord(value);
  if (!response || typeof response.status !== "string") return null;
  const entries = Array.isArray(response.entries) ? response.entries : [];
  const message = typeof response.message === "string" ? response.message : "Timetable draft saved.";
  const runtime_seconds = typeof response.runtime_seconds === "number" ? response.runtime_seconds : 0;
  const entries_count = typeof response.entries_count === "number"
    ? response.entries_count
    : typeof response.persisted_entry_count === "number"
      ? response.persisted_entry_count
      : 0;

  return {
    ...response,
    message,
    runtime_seconds,
    entries_count,
    entries,
  } as unknown as WizardGenerationResponse;
}

function mapPreviewEntry(value: unknown, idx: number, sectionName: string): PreviewEntry | null {
  const entry = asRecord(value);
  if (!entry || typeof entry.day !== "string" || typeof entry.period !== "number") return null;
  const rawType = textValue(entry.subjectType, entry.subject_type, entry.type, entry.entry_type, "L").toUpperCase();
  const subjectType: SlotEntry["subjectType"] = ["L", "P", "T", "LIBRARY", "IDP", "MINORS_HONORS", "SL_EL", "OE", "CRT", "QALR", "BREAK", "LUNCH", "COUNSELLING"].includes(rawType)
    ? rawType as SlotEntry["subjectType"]
    : "L";
  const facultyValue = entry.facultyNames ?? entry.faculty_name ?? entry.facultyName ?? entry.faculty;
  const facultyNames = Array.isArray(facultyValue)
    ? facultyValue.filter((name): name is string => typeof name === "string")
    : typeof facultyValue === "string" ? [facultyValue] : [];
  return {
    id: String(entry.id ?? `${sectionName}_${idx}`),
    day: entry.day.toUpperCase() as SlotEntry["day"],
    period: entry.period,
    subjectCode: textValue(entry.subjectCode, entry.subject_code, entry.raw_subject_text, entry.subject, "—"),
    subjectName: textValue(entry.subjectName, entry.subject_name, entry.name, entry.subject, "—"),
    roomCode: textValue(entry.roomCode, entry.room_code, entry.room),
    facultyName: facultyNames.join(", "),
    facultyNames,
    subjectType,
    spanPeriods: numberValue(entry.spanPeriods ?? entry.span_periods, 1),
    sectionName,
  };
}

const NON_CORE_CODES_SET = new Set([
  'SL', 'LIB', 'LIBRARY', 'COUNSELLING', 'COUNSELING', 'MINORS/HONORS',
  'MINORS', 'HONORS', 'CRT', 'CRT-FSD', 'OE', 'IDP', 'IIC', 'SL/EL',
  'SL/EL/IL', 'SL/EL/AL/IL'
]);

export const ScheduleSetupWizard: React.FC<ScheduleSetupWizardProps> = ({ onSuccess }) => {
  // Data state
  const [availableSections, setAvailableSections] = useState<Section[]>([]);
  const [selectedSectionIds, setSelectedSectionIds] = useState<number[]>([]);
  const sectionById = useMemo(() => new Map<number, Section>(availableSections.map((section) => [section.id, section] as const)), [availableSections]);
  const selectedSectionRecords = useMemo(
    () => selectedSectionIds.map((id) => sectionById.get(id)).filter((section): section is Section => Boolean(section)),
    [selectedSectionIds, sectionById],
  );
  const selectedSections = useMemo(() => selectedSectionRecords.map((section) => section.name), [selectedSectionRecords]);
  const sectionDisplayLabels = useMemo(() => wizardSectionDisplayLabels(availableSections), [availableSections]);
  const [referenceDataCounts, setReferenceDataCounts] = useState({ faculty: 0, rooms: 0 });
  const [sectionCurriculaMap, setSectionCurriculaMap] = useState<Record<string, CourseAssignmentInput[]>>({});
  const [sectionCoreCounts, setSectionCoreCounts] = useState<Record<string, number>>({});
  const [sectionCurriculaById, setSectionCurriculaById] = useState<Record<string, CourseAssignmentInput[]>>({});
  const [sectionCoreCountsById, setSectionCoreCountsById] = useState<Record<string, number>>({});
  const [loadingDefaults, setLoadingDefaults] = useState(true);
  const [defaultsLoaded, setDefaultsLoaded] = useState(false);
  const [defaultsLoadError, setDefaultsLoadError] = useState<string | null>(null);
  const defaultsRequestGeneration = useRef(0);

  // Working Timetable & Incremental state
  const [workingVersion, setWorkingVersion] = useState<WorkingVersionSummary | null>(null);
  const [loadingWorkingVersion, setLoadingWorkingVersion] = useState(false);
  const [versionsList, setVersionsList] = useState<TimetableVersionInfo[]>([]);
  const [selectedVersionId, setSelectedVersionIdState] = useState<number | null>(() => {
    const saved = getSavedState<string>("", "vid", "") || getActiveVersion("");
    const parsed = saved ? Number(saved) : NaN;
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  });
  const setSelectedVersionId = (vid: number | null) => {
    setSelectedVersionIdState(vid);
    saveState("vfstr_wizard_base_version", vid !== null ? String(vid) : "", "vid");
  };
  const [showScheduledList, setShowScheduledList] = useState(false);
  const [generationMode, setGenerationModeState] = useState<"incremental" | "fresh">(() =>
    getSavedState<"incremental" | "fresh">("vfstr_wizard_gen_mode", "mode", "incremental")
  );
  const [provisionalClassCoverage, setProvisionalClassCoverage] = useState(false);
  const setGenerationMode = (mode: "incremental" | "fresh") => {
    if (mode === "incremental") setProvisionalClassCoverage(false);
    setGenerationModeState(mode);
    saveState("vfstr_wizard_gen_mode", mode, "mode");
  };
  const [branchNewVersion, setBranchNewVersion] = useState(false);
  const [solverTimeoutSeconds, setSolverTimeoutSeconds] = useState<string>("auto");
  const [errorRemediationTarget, setErrorRemediationTarget] = useState<string | null>(null);
  const [splitRatio, setSplitRatio] = useState(2);
  const splitContainerRef = useRef<HTMLDivElement>(null);

  const updateSplitFromPointer = (clientX: number) => {
    const bounds = splitContainerRef.current?.getBoundingClientRect();
    if (!bounds) return;

    const dividerWidth = 24;
    const leftWidth = clientX - bounds.left - dividerWidth / 2;
    const rightWidth = bounds.width - dividerWidth - leftWidth;
    if (leftWidth <= 0 || rightWidth <= 0) return;

    setSplitRatio(Math.min(3.5, Math.max(1, leftWidth / rightWidth)));
  };

  const adjustSplitFromKeyboard = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      setSplitRatio((ratio) => Math.max(1, ratio - 0.2));
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      setSplitRatio((ratio) => Math.min(3.5, ratio + 0.2));
    } else if (event.key === "Home") {
      event.preventDefault();
      setSplitRatio(1);
    } else if (event.key === "End") {
      event.preventDefault();
      setSplitRatio(3.5);
    }
  };

  // Selection & filter state
  const [lastGeneratedSections, setLastGeneratedSections] = useState<string[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [academicPeriodFilter, setAcademicPeriodFilterState] = useState<string>(() =>
    getSavedState("vfstr_wizard_academic_period_filter", "academic_year", "CURRENT")
  );
  const setAcademicPeriodFilter = (value: string) => {
    setAcademicPeriodFilterState(value);
    saveState("vfstr_wizard_academic_period_filter", value, "academic_year");
  };
  const [yearFilter, setYearFilterState] = useState<string>(() =>
    getSavedState("vfstr_wizard_year_filter", "year", "All")
  );
  const setYearFilter = (yr: string) => {
    setYearFilterState(yr);
    saveState("vfstr_wizard_year_filter", yr, "year");
  };
  const [branchFilter, setBranchFilterState] = useState<string>(() =>
    getSavedState("vfstr_wizard_branch_filter", "branch", "All")
  );
  const setBranchFilter = (br: string) => {
    setBranchFilterState(br);
    saveState("vfstr_wizard_branch_filter", br, "branch");
  };

  // Automated engine telemetry state

  // Solve state
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<WizardGenerationResponse | null>(null);
  const resultOutcome = result ? classifyWizardOutcome(result) : null;
  const [downloadStatus, setDownloadStatus] = useState<'idle' | 'downloading' | 'done' | 'error'>('idle');
  const solveJob = useSolveJob("vfstr_wizard_solve_job_id");

  const [previewSection, setPreviewSection] = useState<string | null>(null);
  const [previewEntries, setPreviewEntries] = useState<SlotEntry[]>([]);
  const [loadingPreview, setLoadingPreview] = useState(false);

  const isRecovering = solveJob.isActive;
  const handledTerminalJobIdRef = useRef<string | null>(null);

  // Load working version summary for specific or default version
  const fetchWorkingVersion = async (targetId?: number | null) => {
    setLoadingWorkingVersion(true);
    try {
      const vid = targetId !== undefined ? targetId : selectedVersionId;
      const res = await timetableApi.getWorkingVersionSummary(vid || undefined);
      setWorkingVersion(res.data);
      if (res.data?.version_id && selectedVersionId === null && targetId === undefined) {
        setSelectedVersionId(res.data.version_id);
      }
    } catch (e) {
      console.error("Failed to load working version summary", e);
    } finally {
      setLoadingWorkingVersion(false);
    }
  };

  const handleVersionChange = (newVid: number) => {
    setSelectedVersionId(newVid);
    const picked = versionsList.find((v) => v.id === newVid);
    saveActiveVersion(newVid, "version_id", picked?.version_label || `V#${newVid}`, picked?.created_at_ist || undefined);
    fetchWorkingVersion(newVid);
    setResult(null);
    setError(null);
  };

  const loadWizardDefaults = useCallback(async () => {
    const requestGeneration = ++defaultsRequestGeneration.current;
    setLoadingDefaults(true);
    setDefaultsLoaded(false);
    setDefaultsLoadError(null);
    try {
      const response = await timetableApi.getWizardDefaults();
      if (requestGeneration !== defaultsRequestGeneration.current) return;
      const defaults = parseWizardDefaults(response.data);
      setReferenceDataCounts({ faculty: defaults.faculty.length, rooms: defaults.rooms.length });
      const sectionRecords = requireWizardSectionRecords(defaults.sections);
      setAvailableSections(sectionRecords);
      const availableIds = new Set(sectionRecords.filter(isWizardSectionSolverSupported).map((section) => section.id));
      setSelectedSectionIds((previous) => previous.filter((id) => availableIds.has(id)));
      setSectionCurriculaMap(defaults.section_curricula || {});
      setSectionCoreCounts(defaults.section_core_counts || {});
      setSectionCurriculaById(defaults.section_curricula_by_id || {});
      setSectionCoreCountsById(defaults.section_core_counts_by_id || {});
      setDefaultsLoaded(true);
    } catch (cause: unknown) {
      if (requestGeneration !== defaultsRequestGeneration.current) return;
      setReferenceDataCounts({ faculty: 0, rooms: 0 });
      setAvailableSections([]);
      setSelectedSectionIds([]);
      setSectionCurriculaMap({});
      setSectionCoreCounts({});
      setSectionCurriculaById({});
      setSectionCoreCountsById({});
      setDefaultsLoadError(formatApiError(cause, "Could not load timetable setup data for the active institution. Retry, or check your connection and access."));
    } finally {
      if (requestGeneration === defaultsRequestGeneration.current) setLoadingDefaults(false);
    }
  }, []);

  // Load defaults on mount and again only when the user requests a retry.
  useEffect(() => {
    void loadWizardDefaults();

    timetableApi.getVersions()
      .then((res) => {
        const list = Array.isArray(res.data) ? res.data : (Array.isArray(res) ? res : []);
        const sorted = sortVersionsByOrder(list);
        setVersionsList(sorted);
        if (sorted.length > 0) {
          const explicitVid = getSavedState<string>("", "vid", "");
          const preferred = resolvePreferredVersion(sorted, explicitVid || undefined, pickDefaultVersion);
          if (preferred) {
            setSelectedVersionId(preferred.id);
            saveActiveVersion(preferred.id, "version_id", preferred.version_label || `V#${preferred.id}`, preferred.created_at_ist || undefined);
            fetchWorkingVersion(preferred.id);
          }
        } else {
          fetchWorkingVersion();
        }
      })
      .catch((err) => {
        console.error(err);
        fetchWorkingVersion();
      });
  }, [loadWizardDefaults]);

  // Filtered section list based on year + branch + search query
  const academicPeriodFilterOptions = useMemo(() => getWizardAcademicPeriodFilterOptions(availableSections), [availableSections]);
  const yearFilterOptions = useMemo(() => getWizardYearFilterOptions(availableSections), [availableSections]);
  const branchFilterOptions = useMemo(() => getWizardBranchFilterOptions(availableSections), [availableSections]);
  const visibleSections = useMemo(
    () => filterWizardSections(availableSections, academicPeriodFilter, yearFilter, branchFilter, searchQuery),
    [academicPeriodFilter, availableSections, yearFilter, branchFilter, searchQuery]
  );
  useEffect(() => {
    if (!academicPeriodFilterOptions.some((option) => option.value === academicPeriodFilter)) {
      if (academicPeriodFilter === "CURRENT" && !defaultsLoaded && !defaultsLoadError) return;
      const currentIds = [...new Set(availableSections
        .filter((section) => section.academic_year_is_current)
        .map((section) => Number(section.academic_year_id))
        .filter((id) => Number.isInteger(id) && id > 0))];
      const next = currentIds.length === 1 ? `PERIOD:${currentIds[0]}` : "All";
      setAcademicPeriodFilterState(next);
      saveState("vfstr_wizard_academic_period_filter", next, "academic_year");
    }
    if (!yearFilterOptions.some((option) => option.value === yearFilter)) {
      setYearFilterState("All");
      saveState("vfstr_wizard_year_filter", "All", "year");
    }
    if (!branchFilterOptions.some((option) => option.value === branchFilter)) {
      setBranchFilterState("All");
      saveState("vfstr_wizard_branch_filter", "All", "branch");
    }
  }, [academicPeriodFilter, academicPeriodFilterOptions, availableSections, branchFilter, branchFilterOptions, defaultsLoadError, defaultsLoaded, yearFilter, yearFilterOptions]);
  const requiredWizardResourcesReady = defaultsLoaded
    && availableSections.length > 0
    && referenceDataCounts.faculty > 0
    && referenceDataCounts.rooms > 0;

  const toggleSection = (sectionId: number) => {
    const section = sectionById.get(sectionId);
    if (!section || !isWizardSectionSolverSupported(section)) return;
    setSelectedSectionIds((prev) =>
      prev.includes(sectionId) ? prev.filter((id) => id !== sectionId) : [...prev, sectionId]
    );
    setResult(null);
    setError(null);
  };

  const selectVisible = () => {
    setSelectedSectionIds((prev) => {
      const selectableIds = visibleSections.filter(isWizardSectionSolverSupported).map((section) => section.id);
      const combined = new Set([...prev, ...selectableIds]);
      return Array.from(combined);
    });
  };

  const clearVisible = () => {
    const visibleIds = new Set(visibleSections.map((section) => section.id));
    setSelectedSectionIds((prev) => prev.filter((id) => !visibleIds.has(id)));
  };

  // Map of scheduled sections to slot counts from active working timetable
  const scheduledMap = useMemo(() => {
    const map = new Map<string, number>();
    if (generationMode === "fresh" || !workingVersion?.scheduled_sections) return map;
    for (const item of workingVersion.scheduled_sections) {
      const norm = item.name.toUpperCase().replace(/[\s-]/g, "");
      const count = item.slots_count ?? item.slots ?? 0;
      map.set(norm, count);
    }
    return map;
  }, [workingVersion, generationMode]);

  const scheduledCount = workingVersion?.scheduled_sections?.length || 0;
  const totalSectionsCount = workingVersion?.available_sections?.length || availableSections.length || 0;
  const progressPercent = totalSectionsCount > 0 ? Math.round((scheduledCount / totalSectionsCount) * 100) : 0;
  const selectedAcademicYearIds = useMemo(() => new Set(selectedSectionRecords
    .map((section) => Number(section.academic_year_id))
    .filter((id) => Number.isInteger(id) && id > 0)), [selectedSectionRecords]);
  const selectedSectionsShareAcademicYear = selectedAcademicYearIds.size === 1;

  // Derive scope summary from selected sections + curricula
  const scopeSummary = useMemo(() => {
    const subjectSet = new Set<string>();
    const coreSubjectSet = new Set<string>();
    const facultySet = new Set<string>();
    let totalSlots = 0;
    const labSpans = new Set<number>();
    let timingError = "";

    selectedSectionRecords.forEach((section) => {
      const curriculum = sectionCurriculaById[String(section.id)]
        || (sectionDisplayLabels.get(section.id) === section.name ? sectionCurriculaMap[section.name] : undefined)
        || [];

      curriculum.forEach((c) => {
        const issue = curriculumTimingError(c);
        if (issue) {
          timingError ||= [sectionDisplayLabels.get(section.id) || section.name, c?.subject_code, issue].filter(Boolean).join(" \u00b7 ");
          return;
        }
        if (c.subject_type === "P" && c.continuous_slots != null) labSpans.add(c.continuous_slots);
        const rawCode = (c.subject_code || "").trim();
        const baseCode = rawCode.replace(/\(P\)|\(T\)$/i, '').trim().toUpperCase();
        subjectSet.add(rawCode);
        if (!NON_CORE_CODES_SET.has(baseCode)) {
          coreSubjectSet.add(baseCode);
        }
        if (c.faculty_name) facultySet.add(c.faculty_name);
        totalSlots += c.weekly_hours;
      });
    });

    const subjectCount = coreSubjectSet.size || subjectSet.size;
    const facultyCount = facultySet.size;
    const slots = totalSlots;

    return {
      sections: selectedSectionRecords.length,
      subjects: subjectCount,
      faculty: facultyCount,
      slots,
      timingError,
      labSpans: Array.from(labSpans).sort((a, b) => a - b),
      subjectList: Array.from(coreSubjectSet.size > 0 ? coreSubjectSet : subjectSet).slice(0, 12),
    };
  }, [selectedSectionRecords, sectionCurriculaById, sectionCurriculaMap, sectionDisplayLabels]);

  const triggerExcelDownload = async (versionId?: number) => {
    if (!versionId) return;
    setDownloadStatus('downloading');
    try {
      const res = await timetableApi.exportExcel(versionId);
      const blob = new Blob([res.data], {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
      });
      const now = new Date();
      const ts = `${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, '0')}${String(now.getDate()).padStart(2, '0')}_${String(now.getHours()).padStart(2, '0')}${String(now.getMinutes()).padStart(2, '0')}${String(now.getSeconds()).padStart(2, '0')}`;
      const filename = `Timetable_V${versionId}_${ts}.xlsx`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      setTimeout(() => { URL.revokeObjectURL(url); document.body.removeChild(a); }, 1000);
      setDownloadStatus('done');
      setTimeout(() => setDownloadStatus('idle'), 4000);
    } catch {
      setDownloadStatus('error');
      toast.error("Excel Export Failed", "Could not download the generated timetable workbook.");
      setTimeout(() => setDownloadStatus('idle'), 4000);
    }
  };

  const loadPreview = async (sectionName: string, versionId?: number, solverResultOverride?: WizardGenerationResponse | null) => {
    setPreviewSection(sectionName);
    setLoadingPreview(true);
    setPreviewEntries([]);

    const sourceResult = solverResultOverride || result;
    if (sourceResult && Array.isArray(sourceResult.entries) && sourceResult.entries.length > 0) {
      const targetNorm = sectionName.toUpperCase().replace(/[\s-]/g, "");
      const matched = sourceResult.entries.filter((e) => {
        const secStr = String(e.section || e.section_id || "").toUpperCase().replace(/[\s-]/g, "");
        return secStr === targetNorm;
      });
      if (matched.length > 0) {
        const mapped = matched.map((entry, idx) => mapPreviewEntry(entry, idx, sectionName)).filter((entry): entry is PreviewEntry => entry !== null);
        setPreviewEntries(mapped);
        setLoadingPreview(false);
        return;
      }
    }

    if (versionId == null) {
      setPreviewEntries([]);
      setLoadingPreview(false);
      return;
    }
    try {
      const res = await timetableApi.getTimetable(versionId, sectionName);
      const raw = res.data?.entries || res.data?.slots || res.data || [];
      const entries = (Array.isArray(raw) ? raw : []).map((entry, idx) => mapPreviewEntry(entry, idx, sectionName))
        .filter((entry): entry is PreviewEntry => entry !== null);
      setPreviewEntries(entries);
    } catch {
      setPreviewEntries([]);
    } finally {
      setLoadingPreview(false);
    }
  };

  function applyWizardResult(response: WizardGenerationResponse, fallbackSections: string[] = []) {
    if (response.status === "INFEASIBLE") {
      setResult(response);
      setError("The solver reported an infeasible request. Review the selected sections and constraints before trying again.");
      return;
    }
    setResult(response);
    const outcome = classifyWizardOutcome(response);
    if (outcome === "not_saved") {
      setLastGeneratedSections([]);
      setError(response.persistence_error || response.message || "The timetable candidate was not validated and saved.");
      return;
    }
    setError(null);
    if (response.version_id) {
      saveActiveVersion(
        response.version_id,
        "version_id",
        response.version_label,
        response.created_at_ist || response.version_created_at_ist,
      );
      setSelectedVersionId(response.version_id);
    }
    onSuccess?.(response);
    fetchWorkingVersion(response.version_id || selectedVersionId);
    timetableApi.getVersions().then((versionsResponse) => {
      const list = Array.isArray(versionsResponse.data) ? versionsResponse.data : [];
      setVersionsList(list);
    }).catch(console.error);
    if (response.version_id && response.room_assignment_status === "ASSIGNED") {
      triggerExcelDownload(response.version_id);
    }
    const scheduledSections = response.newly_scheduled_sections?.length
      ? response.newly_scheduled_sections
      : fallbackSections;
    setLastGeneratedSections(scheduledSections);
    if (scheduledSections.length > 0) {
      loadPreview(scheduledSections[0], response.version_id, response);
    }
    setSelectedSectionIds([]);
  }

  useEffect(() => {
    const job = solveJob.job;
    if (!job || !["draft", "published", "failed", "cancelled"].includes(job.status)) return;
    if (handledTerminalJobIdRef.current === job.run_id) return;
    handledTerminalJobIdRef.current = job.run_id;
    if (job.status === "failed") {
      setError(job.error_message || `Solve run failed${job.error_code ? ` (${job.error_code})` : ""}.`);
      return;
    }
    if (job.status === "cancelled") {
      setError("The solve run was cancelled before a timetable version was confirmed.");
      return;
    }
    const jobOutcome = asWizardGenerationResponse(job.outcome);
    if (job.status === "draft" && (jobOutcome?.room_assignment_status === "PENDING" || jobOutcome?.room_assignment_status === "OUT_OF_SCOPE")) {
      const scheduledSecs = (Array.isArray(jobOutcome.newly_scheduled_sections) && jobOutcome.newly_scheduled_sections.length > 0)
        ? jobOutcome.newly_scheduled_sections
        : selectedSections.length > 0
          ? selectedSections
          : Array.isArray((jobOutcome as unknown as Record<string, unknown>)?.demand_report && ((jobOutcome as unknown as Record<string, unknown>).demand_report as Record<string, unknown>)?.section_details)
            ? (((jobOutcome as unknown as Record<string, unknown>).demand_report as Record<string, unknown>).section_details as Array<Record<string, unknown>>).map((s) => String(s.section_name || '')).filter(Boolean)
            : [];
      applyWizardResult(jobOutcome, scheduledSecs);
      return;
    }
    // P06's terminal outcome is a persistence receipt (version ID and write status),
    // not the legacy WizardGenerationResponse/entry list. Refresh that exact version;
    // never cast the receipt into entries or fabricate a preview from it.
    setError(null);
    setResult(null);
    if (job.committed_version_id != null) {
      setSelectedVersionId(job.committed_version_id);
      saveActiveVersion(job.committed_version_id, "version_id");
      fetchWorkingVersion(job.committed_version_id);
      timetableApi.getVersions().then((versionsResponse) => {
        const list = Array.isArray(versionsResponse.data) ? versionsResponse.data : [];
        setVersionsList(sortVersionsByOrder(list));
      }).catch(console.error);
    }
  }, [solveJob.job]);

  const autoTimeoutSeconds = Math.max(90, Math.min(420, selectedSectionIds.length * 10 + 60));
  const effectiveTimeoutSeconds = solverTimeoutSeconds === "auto" ? autoTimeoutSeconds : Number(solverTimeoutSeconds);
  const estimatedStrategy = useMemo(() => {
    const sectionsCount = selectedSectionRecords.length;
    if (sectionsCount <= 1) return { strategy: "FLAT", stages: 1, estimatedVars: 0 };
    const assignmentsCount = selectedSectionRecords.reduce((acc, sec) => {
      const list = sectionCurriculaById[String(sec.id)] || (sectionDisplayLabels.get(sec.id) === sec.name ? sectionCurriculaMap[sec.name] : undefined) || [];
      return acc + list.length;
    }, 0);
    const roomsCount = Math.max(1, referenceDataCounts.rooms || 1);
    const estimatedVars = assignmentsCount * roomsCount * 40;
    const isHierarchical = estimatedVars > 250_000;
    const stages = isHierarchical ? (sectionsCount > 20 ? sectionsCount : Math.ceil(sectionsCount / 2)) : 1;
    return { strategy: isHierarchical ? "HIERARCHICAL" : "FLAT", stages, estimatedVars };
  }, [selectedSectionRecords, sectionCurriculaById, sectionCurriculaMap, sectionDisplayLabels, referenceDataCounts.rooms]);

  const handleGenerate = async () => {
    if (!requiredWizardResourcesReady || loadingDefaults || defaultsLoadError || selectedSections.length === 0) return;
    if (scopeSummary.timingError) {
      setError(scopeSummary.timingError);
      return;
    }
    if (!selectedSectionsShareAcademicYear) {
      setError("Select sections from one academic period at a time. Use the academic period filter to choose a single period.");
      return;
    }
    setLoading(true);
    setError(null);
    setErrorRemediationTarget(null);
    setResult(null);
    setPreviewSection(null);
    setPreviewEntries([]);

    const selectedYears = new Set(selectedSectionRecords
      .map(getWizardSectionYear)
      .filter((year): year is number => year !== undefined));
    const yearLevel = selectedYears.size === 1 ? `YEAR_${[...selectedYears][0]}`
      : selectedYears.size > 1 ? "MULTIPLE_YEARS" : "SELECTED_SECTIONS";

    const payload: TimetableGenerationRequest = {
      branch: "ALL",
      year_level: yearLevel,
      sections: [],
      section_ids: [...selectedSectionIds],
      use_hierarchical: false,
      solver_timeout_seconds: solverTimeoutSeconds === "auto" ? null : Number(solverTimeoutSeconds),
      max_daily_teaching_hours: 6,
      max_classes_per_teacher_per_day: 6,
      enforce_ltp_bundling: true,
      p1_lab_priority: false,
      gpu_lab_routing: true,
      // Demand is always taken directly from the verified live section-subject
      // rows in the database as the single source of truth.
      assignments: [],
      generation_mode: generationMode,
      is_incremental: generationMode === "incremental",
      target_version_id: generationMode === "incremental"
        ? selectedVersionId ?? workingVersion?.version_id
        : null,
      branch_new_version: branchNewVersion,
      publish_if_complete: false,
      defer_room_assignment: generationMode === "fresh" && provisionalClassCoverage,
      provisional_class_coverage: generationMode === "fresh" && provisionalClassCoverage,
    };

    const targetSectionsSnapshot = [...selectedSections];
    const idempotencyKey = createSolveIdempotencyKey();

    try {
      let response;
      try {
        response = await timetableApi.generateFromWizard(payload, idempotencyKey);
      } catch (submitError: unknown) {
        const isTransportFailure = axios.isAxiosError(submitError)
          && (!submitError.response || submitError.code === "ECONNABORTED"
            || submitError.response.status === 502 || submitError.response.status === 504);
        if (!isTransportFailure) throw submitError;
        // A same-key retry returns the original durable job if the server
        // accepted the first request before the connection dropped.
        response = await timetableApi.generateFromWizard(payload, idempotencyKey);
      }
      if (isSolveJobSnapshot(response.data)) {
        solveJob.track(response.data);
        setError(null);
        return;
      }
      applyWizardResult(response.data, targetSectionsSnapshot);
    } catch (generationError: unknown) {
      let message = "Generation failed. Please check the backend connection and try again.";
      let remediationTarget: string | null = null;
      if (axios.isAxiosError(generationError)) {
        const detail: unknown = generationError.response?.data && typeof generationError.response.data === "object"
          ? (generationError.response.data as Record<string, unknown>).detail
          : undefined;
        if (typeof detail === "string") message = detail;
        else if (detail && typeof detail === "object" && !Array.isArray(detail)) {
          const detailObj = detail as Record<string, unknown>;
          const rawTarget = typeof detailObj.remediation_target === "string" ? detailObj.remediation_target.trim() : "";
          if (rawTarget === "/configure" || rawTarget.startsWith("/configure?")) remediationTarget = rawTarget;
          else if (rawTarget === "/sections" || rawTarget.startsWith("/sections?")) remediationTarget = "/configure?tab=sections";
          else if (rawTarget === "/schedule" || rawTarget === "/settings" || rawTarget === "/constraints") remediationTarget = rawTarget;
          else if (rawTarget.includes("readiness")) remediationTarget = "/configure";
          const parts: string[] = [];
          if (typeof detailObj.message === "string" && detailObj.message.trim()) {
            parts.push(detailObj.message.trim());
          }
          const missingSections = Array.isArray(detailObj.sections_requiring_shift_profiles)
            ? detailObj.sections_requiring_shift_profiles
                .map((item) => (item && typeof item === "object" ? String((item as Record<string, unknown>).section_name ?? (item as Record<string, unknown>).section_id ?? "") : String(item)))
                .filter(Boolean)
            : [];
          if (missingSections.length) {
            const shown = missingSections.slice(0, 8).join(", ");
            const extra = missingSections.length > 8 ? ` (+${missingSections.length - 8} more)` : "";
            parts.push(`Missing shift profile: ${shown}${extra}.`);
          }
          const invalidProfiles = Array.isArray(detailObj.invalid_profiles)
            ? detailObj.invalid_profiles
                .map((item) => (item && typeof item === "object" ? String((item as Record<string, unknown>).section_name ?? (item as Record<string, unknown>).section_id ?? "") : String(item)))
                .filter(Boolean)
            : [];
          if (invalidProfiles.length) {
            const shown = invalidProfiles.slice(0, 8).join(", ");
            const extra = invalidProfiles.length > 8 ? ` (+${invalidProfiles.length - 8} more)` : "";
            parts.push(`Blank shift profile: ${shown}${extra}.`);
          }
          const configuredShifts = Array.isArray(detailObj.configured_shift_codes)
            ? detailObj.configured_shift_codes.map((c) => String(c || "").trim()).filter(Boolean)
            : [];
          if (configuredShifts.length) {
            parts.push(`Available shifts: ${configuredShifts.join(", ")}.`);
          }
          const blockers = Array.isArray(detailObj.blockers)
            ? detailObj.blockers.map((b) => String(b || "").trim()).filter(Boolean)
            : [];
          if (blockers.length) {
            const shown = blockers.slice(0, 5).join(" | ");
            const extra = blockers.length > 5 ? ` (+${blockers.length - 5} more)` : "";
            parts.push(`Blockers: ${shown}${extra}`);
          }
          message = parts.length ? parts.join(" ") : (generationError.message || message);
        } else if (Array.isArray(detail)) {
          message = detail.map((item) => {
            if (typeof item === "string") return item;
            if (item && typeof item === "object") {
              const itemMessage = (item as Record<string, unknown>).msg;
              if (typeof itemMessage === "string") return itemMessage;
            }
            return JSON.stringify(item);
          }).join("; ");
        } else if (generationError.message) message = generationError.message;
      }
      setError(message);
      setErrorRemediationTarget(remediationTarget);
    } finally {
      setLoading(false);
    }
  };

  const checkWorkingVersionManually = async () => {
    setLoadingWorkingVersion(true);
    try {
      const res = await timetableApi.getWorkingVersionSummary(selectedVersionId || undefined);
      setWorkingVersion(res.data);
      if (res.data?.version_id && res.data.total_entries > 0) {
        setError(null);
        saveActiveVersion(
          res.data.version_id,
          "version_id",
          res.data.version_label,
          res.data.created_at_ist
        );
        const scheduledSecs = res.data.scheduled_sections?.map((s) => s.name) || [];
        setLastGeneratedSections(scheduledSecs);
        if (scheduledSecs.length > 0) {
          loadPreview(scheduledSecs[0], res.data.version_id);
        }
        triggerExcelDownload(res.data.version_id);
      }
    } catch (e) {
      console.error("Manual status check failed", e);
    } finally {
      setLoadingWorkingVersion(false);
    }
  };

  if (loadingDefaults) {
    return (
      <div className="flex flex-col items-center justify-center p-16 gap-3 rounded-2xl border border-border bg-card shadow-sm">
        <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
        <span className="text-xs font-bold text-slate-600 dark:text-slate-400">
          Loading department data — faculty, rooms & curricula...
        </span>
      </div>
    );
  }

  if (defaultsLoadError) {
    return (
      <div className="mx-auto flex w-full max-w-2xl flex-col items-center gap-4 rounded-2xl border border-red-200 bg-card p-8 text-center shadow-sm dark:border-red-900/70 sm:p-12" role="alert">
        <AlertCircle className="h-9 w-9 text-red-600 dark:text-red-400" aria-hidden="true" />
        <div className="space-y-1">
          <h2 className="text-base font-bold text-slate-900 dark:text-white">Timetable setup data could not be loaded</h2>
          <p className="whitespace-pre-line text-sm text-slate-600 dark:text-slate-300">{defaultsLoadError}</p>
        </div>
        <button
          type="button"
          onClick={() => void loadWizardDefaults()}
          disabled={loadingDefaults}
          className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-blue-600 px-4 py-2 text-sm font-bold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Retry loading setup data
        </button>
        <Link href="/configure?tab=sections" className="text-sm font-semibold text-blue-700 underline underline-offset-2 dark:text-blue-300">
          Open Data Manager
        </Link>
      </div>
    );
  }

  return (
    <div
      ref={splitContainerRef}
      style={{ "--wizard-left-track": `${splitRatio}fr` } as React.CSSProperties}
      className="grid grid-cols-1 gap-y-5 lg:grid-cols-[minmax(0,var(--wizard-left-track))_1.5rem_minmax(18rem,1fr)] lg:gap-x-0 lg:items-start w-full"
    >
      {/* ─────────────────────────────────────────────────────────────
          LEFT COLUMN (Main Canvas, 8 Cols):
          1. Interactive Cohort Section Selector with Quick Filters & Search
          2. Generated Timetable Preview & Multi-Model HUD (when generated)
         ───────────────────────────────────────────────────────────── */}
      <div id="wizard-sections-pane" className="min-w-0 space-y-5">
        {/* Section Picker Card */}
        <div className="bg-card border border-border rounded-2xl shadow-sm overflow-hidden">
          {/* Header */}
          <div className="px-5 py-3.5 border-b border-slate-100 dark:border-slate-800 flex items-center justify-between flex-wrap gap-2">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                  Student Cohorts & Sections
                </h2>
                <span className="px-2 py-0.5 rounded-full text-[11px] font-extrabold bg-blue-100 dark:bg-blue-950 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                  {selectedSections.length} of {availableSections.length} Selected
                </span>
              </div>
              <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-0.5">
                Pick sections to schedule together; the result must pass independent validation before it is saved.
              </p>
            </div>

            {/* Quick Actions */}
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={selectVisible}
                className="inline-flex items-center gap-1 px-2.5 py-1 text-[11px] font-bold text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-950/60 rounded-lg border border-blue-200 dark:border-blue-900 transition-colors cursor-pointer"
              >
                <CheckSquare className="w-3 h-3" />
                Select Visible ({visibleSections.filter(isWizardSectionSolverSupported).length})
              </button>
      {selectedSections.length > 0 && (
                <button
                  type="button"
                  onClick={clearVisible}
                  className="inline-flex items-center gap-1 px-2.5 py-1 text-[11px] font-bold text-slate-600 hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/40 rounded-lg border border-slate-200 dark:border-slate-800 transition-colors cursor-pointer"
                >
                  <Square className="w-3 h-3" />
                  Clear
                </button>
              )}
            </div>
          </div>

          {/* Base Timetable Version Selector Bar */}
          <div className="px-5 py-2.5 bg-gradient-to-r from-slate-50 via-blue-50/40 to-indigo-50/20 dark:from-slate-800/60 dark:via-blue-950/30 dark:to-indigo-950/10 border-b border-slate-100 dark:border-slate-800 flex items-center justify-between flex-wrap gap-2.5">
            <div className="flex items-center gap-2">
              <div className="p-1.5 rounded-lg bg-blue-600 text-white shrink-0 shadow-xs">
                <Layers className="w-3.5 h-3.5" />
              </div>
              <div>
                <div className="flex items-center gap-1.5 flex-wrap">
                  <span className="text-xs font-black text-slate-900 dark:text-white">
                    Base Timetable Version:
                  </span>
                  <span className="text-[11px] text-slate-600 dark:text-slate-400">
                    (Lock and generate incremental versions upon)
                  </span>
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2 flex-wrap">
              <select
                id="wizard-base-version-select"
                aria-label="Base Timetable Version"
                value={selectedVersionId ?? workingVersion?.version_id ?? ""}
                onChange={(e) => handleVersionChange(Number(e.target.value))}
                className="text-xs font-bold px-3 py-1.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-100 shadow-xs focus:ring-2 focus:ring-blue-500 focus:outline-hidden cursor-pointer"
              >
                {versionsList.map((ver) => (
                  <option key={ver.id} value={ver.id}>
                    {ver.version_label || `Version #${ver.id}`}
                    {ver.is_current ? " ★ (Current Active)" : ""}
                    {ver.slots_count ? ` · ${ver.slots_count} slots` : ""}
                  </option>
                ))}
              </select>
              {loadingWorkingVersion && (
                <Loader2 className="w-3.5 h-3.5 animate-spin text-blue-600 shrink-0" />
              )}
            </div>
          </div>

          <div className="p-4 sm:p-5 space-y-3.5">
            {(referenceDataCounts.faculty === 0 || referenceDataCounts.rooms === 0) && (
              <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 text-xs text-amber-900 dark:border-amber-900/70 dark:bg-amber-950/30 dark:text-amber-200" role="status">
                This generator is set up for staffed, roomed timetables. It loaded {referenceDataCounts.faculty} active faculty and {referenceDataCounts.rooms} available venues, so generation stays disabled until those master-data records are configured. <Link href="/configure?tab=faculty" className="font-bold underline">Open Data Manager</Link>.
              </div>
            )}
            {selectedSections.length > 0 && !selectedSectionsShareAcademicYear && (
              <div role="alert" className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
                Selected sections span multiple academic periods. Generate one period at a time using the academic period filter.
              </div>
            )}
            {/* Filter Toolbar: Search + Year + Branch */}
            <div className="flex flex-col sm:flex-row sm:items-center gap-2.5">
              <select
                id="wizard-academic-period-filter"
                aria-label="Academic period"
                value={academicPeriodFilter}
                onChange={(event) => setAcademicPeriodFilter(event.target.value)}
                className="text-xs font-bold px-3 py-1.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-100 shadow-xs focus:ring-2 focus:ring-blue-500 focus:outline-hidden cursor-pointer"
              >
                {academicPeriodFilterOptions.map(({ value, label }) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
              {/* Search Bar */}
              <div className="relative flex-1 min-w-[200px]">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-slate-600 dark:text-slate-400" />
                <input
                  type="text"
                  placeholder="Filter sections..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full pl-8 pr-7 py-1.5 text-xs rounded-xl bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-100 placeholder:text-slate-600 dark:placeholder:text-slate-400 focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500"
                />
                {searchQuery && (
                  <button
                    type="button"
                    aria-label="Clear section filter"
                    onClick={() => setSearchQuery("")}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-600 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>

              {/* Year Filter Pills */}
              <div className="flex items-center gap-1 overflow-x-auto pb-1 sm:pb-0 shrink-0">
                {yearFilterOptions.map(({ value, label }) => (
                  <button
                    key={value}
                    onClick={() => setYearFilter(value)}
                    className={`px-2.5 py-1 rounded-lg text-[11px] font-bold transition-all cursor-pointer shrink-0 ${
                      yearFilter === value
                        ? "bg-blue-600 text-white shadow-xs"
                        : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-200 dark:hover:bg-slate-700"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {/* Branch Filter Pills */}
            <div className="flex items-center gap-1 overflow-x-auto pb-1 shrink-0">
              <span className="text-[11px] font-black uppercase text-slate-600 dark:text-slate-400 tracking-wider mr-1">
                Branch:
              </span>
              {branchFilterOptions.map(({ value, label }) => (
                <button
                  key={value}
                  onClick={() => setBranchFilter(value)}
                  className={`px-2 py-0.5 rounded-md text-[11px] font-bold transition-all cursor-pointer shrink-0 ${
                    branchFilter === value
                      ? "bg-indigo-600 text-white shadow-xs"
                      : "bg-slate-100 dark:bg-slate-800/70 text-slate-600 dark:text-slate-400 hover:bg-slate-200 dark:hover:bg-slate-700"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {/* Visual Legend: Completed in green vs Selected (no green) */}
            <div className="flex items-center justify-between text-[11px] font-semibold text-slate-600 dark:text-slate-400 px-2.5 py-1.5 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/60 dark:border-slate-800/60 flex-wrap gap-2">
              <div className="flex items-center gap-3 flex-wrap">
                <div className="flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 shadow-xs" />
                  <span className="text-emerald-800 dark:text-emerald-300 font-bold">
                    Completed in V#{selectedVersionId ?? workingVersion?.version_id ?? ''} ({scheduledCount})
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-full bg-blue-600 shadow-xs" />
                  <span className="text-blue-700 dark:text-blue-300 font-bold">
                    Selected for Generation ({selectedSections.length})
                  </span>
                  <span className="text-[11px] text-slate-600 dark:text-slate-400 font-normal">(no green)</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-full bg-slate-300 dark:bg-slate-600 shadow-xs" />
                  <span>Pending ({Math.max(0, availableSections.length - scheduledCount)})</span>
                </div>
              </div>
            </div>

            {/* Section Grid */}
            {availableSections.length === 0 ? (
              <div className="rounded-xl border border-dashed border-amber-300 bg-amber-50/70 py-10 text-center text-sm font-medium text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200" role="status">
                No active sections are configured for this institution. Add sections in the Data Manager before generating a timetable.
              </div>
            ) : visibleSections.length === 0 ? (
              <div className="py-12 text-center text-xs text-slate-600 dark:text-slate-400 font-medium bg-slate-50/50 dark:bg-slate-900/40 rounded-xl border border-dashed border-slate-200 dark:border-slate-800">
                No sections match &quot;{searchQuery || `${yearFilter} · ${branchFilter}`}&quot;
              </div>
            ) : (
              <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-4 gap-2 max-h-[380px] overflow-y-auto pr-1">
                {visibleSections.map((sec) => {
                  const displayName = sectionDisplayLabels.get(sec.id) || sec.name;
                  const isSelected = selectedSectionIds.includes(sec.id);
                  const canGenerateSection = isWizardSectionSolverSupported(sec);
                  const secNorm = sec.name.toUpperCase().replace(/[\s-]/g, "");
                  const isScheduled = generationMode === "incremental" && scheduledMap.has(secNorm);
                  const slotsCount = scheduledMap.get(secNorm) || 0;
                  const coreCount = sectionCoreCountsById[String(sec.id)] ?? (() => {
                    const cur = sectionDisplayLabels.get(sec.id) === sec.name ? sectionCurriculaMap[sec.name] : undefined;
                    if (cur && cur.length > 0) {
                      const cores = new Set(
                        cur
                          .map((c) => c.subject_code.replace(/\(P\)|\(T\)$/i, '').trim().toUpperCase())
                          .filter((c) => !NON_CORE_CODES_SET.has(c))
                      );
                      return cores.size;
                    }
                    return sectionDisplayLabels.get(sec.id) === sec.name ? (sectionCoreCounts[sec.name] || 0) : 0;
                  })();

                  return (
                    <button
                      key={sec.id}
                      type="button"
                      role="checkbox"
                      aria-checked={isSelected}
                      disabled={!canGenerateSection}
                      onClick={() => toggleSection(sec.id)}
                      title={
                        !canGenerateSection
                          ? `${displayName} is missing a valid configured academic year level.`
                          : isSelected
                          ? `${displayName} is selected for generation`
                          : isScheduled
                          ? `${displayName} is completed in V#${selectedVersionId ?? workingVersion?.version_id ?? ''} (${slotsCount} slots). Click to select for re-generation`
                          : `${displayName} is pending (${coreCount} core subjects). Click to select`
                      }
                      className={`relative flex flex-col items-start justify-between p-2.5 rounded-xl border text-left text-xs font-bold transition-all group ${!canGenerateSection ? "cursor-not-allowed opacity-55" : "cursor-pointer"} ${
                        isSelected
                          ? "border-blue-500 bg-blue-50/90 dark:bg-blue-950/70 text-blue-900 dark:text-blue-100 shadow-xs ring-2 ring-blue-500/20"
                          : isScheduled
                          ? "border-emerald-300 dark:border-emerald-700/80 bg-emerald-50/80 dark:bg-emerald-950/30 text-emerald-950 dark:text-emerald-100 hover:border-emerald-500 shadow-xs"
                          : "border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:border-blue-300 dark:hover:border-blue-700 hover:bg-blue-50/30 dark:hover:bg-blue-950/20"
                      }`}
                    >
                      <div className="flex items-center justify-between w-full gap-1">
                        <span className="truncate text-xs font-black">{displayName}</span>
                        {isSelected ? (
                          <span className="w-2.5 h-2.5 rounded-full bg-blue-600 dark:bg-blue-400 shadow-xs shrink-0" />
                        ) : isScheduled ? (
                          <Check className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0 font-bold" />
                        ) : null}
                      </div>

                      <div className="mt-1.5 flex items-center justify-between w-full text-[11px] font-semibold gap-1">
                        {isSelected ? (
                          <span className="text-blue-700 dark:text-blue-300 bg-blue-100 dark:bg-blue-900/60 px-1.5 py-0.5 rounded-md shrink-0 font-bold">
                            {isScheduled ? `${slotsCount}s (Selected)` : "Selected"}
                          </span>
                        ) : isScheduled ? (
                          <span className="inline-flex items-center gap-0.5 text-emerald-800 dark:text-emerald-300 bg-emerald-100/90 dark:bg-emerald-900/60 border border-emerald-200 dark:border-emerald-800 px-1.5 py-0.5 rounded-md shrink-0 font-bold">
                            {slotsCount} slots · Completed
                          </span>
                        ) : (
                          <span className="text-slate-600 dark:text-slate-400 bg-slate-100 dark:bg-slate-700/50 px-1.5 py-0.5 rounded-md shrink-0">
                            Pending
                          </span>
                        )}

                        {coreCount > 0 && (
                          <span className={`truncate text-right ${
                            isSelected
                              ? "text-blue-600 dark:text-blue-400 font-bold"
                              : isScheduled
                              ? "text-emerald-700 dark:text-emerald-400 font-bold"
                              : "text-slate-600 dark:text-slate-400"
                          }`}>
                            {coreCount} subj
                          </span>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}

            {/* Selected Tags Strip */}
            {selectedSections.length > 0 && (
              <div className="pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between flex-wrap gap-2">
                <div className="flex items-center gap-1.5 flex-wrap max-h-20 overflow-y-auto pr-1">
                  <span className="text-[11px] font-black text-slate-600 dark:text-slate-400 uppercase tracking-wider shrink-0">
                    Selected:
                  </span>
                  {selectedSectionRecords.map((section) => (
                    <span
                      key={section.id}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-bold bg-blue-100 dark:bg-blue-950/80 text-blue-800 dark:text-blue-300 border border-blue-200 dark:border-blue-800"
                    >
                      <span>{sectionDisplayLabels.get(section.id) || section.name}</span>
                      <button
                        type="button"
                        aria-label={`Remove ${sectionDisplayLabels.get(section.id) || section.name}`}
                        onClick={() => toggleSection(section.id)}
                        className="hover:text-red-500 cursor-pointer"
                      >
                        <X className="w-2.5 h-2.5" />
                      </button>
                    </span>
                  ))}
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedSectionIds([])}
                  className="text-[11px] font-bold text-red-500 hover:text-red-600 hover:underline cursor-pointer shrink-0"
                >
                  Clear All ({selectedSections.length})
                </button>
              </div>
            )}
          </div>
        </div>

        {/* ── GENERATED TIMETABLE INLINE PREVIEW ──────────────────── */}
        {result && (
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-sm overflow-hidden space-y-4 p-5">
            {/* Class-complete drafts remain distinct from room-validated or published schedules. */}
            <div role="status" aria-live="polite" className={`${resultOutcome === "complete" ? "bg-emerald-50 dark:bg-emerald-950/40 border-emerald-200 dark:border-emerald-800" : "tt-outcome-unverified"} border rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3`}>
              <div className="flex items-start sm:items-center gap-3">
                <div className={`p-2 rounded-lg shrink-0 shadow-xs ${resultOutcome === "complete" ? "bg-emerald-600 text-white" : "tt-outcome-icon"}`}>
                  {resultOutcome === "complete" ? <CheckCircle2 className="w-5 h-5" /> : <AlertCircle className="w-5 h-5" />}
                </div>
                <div>
                  <div className={`text-sm font-black flex items-center gap-2 flex-wrap ${resultOutcome === "complete" ? "text-emerald-900 dark:text-emerald-200" : ""}`}>
                    <span>{resultOutcome === "complete"
                      ? "Complete validated timetable saved"
                      : resultOutcome === "class_complete_room_pending"
                        ? "Required classes complete; rooms pending"
                        : resultOutcome === "class_coverage_only"
                          ? "Required class periods complete"
                        : resultOutcome === "saved"
                          ? "Timetable saved; completeness not confirmed"
                          : "Timetable candidate not saved"}</span>
                    <span className={`px-2 py-0.5 rounded-full border text-[11px] font-extrabold uppercase tracking-wider ${resultOutcome === "complete" ? "bg-emerald-200 dark:bg-emerald-800 border-emerald-300 dark:border-emerald-700 text-emerald-900 dark:text-emerald-100" : "tt-outcome-unverified"}`}>
                      {resultOutcome === "class_complete_room_pending"
                        ? "Room assignment pending · draft only"
                        : resultOutcome === "class_coverage_only"
                          ? "Class coverage verified · policy and staffing remain unverified · draft only"
                        : result.hard_violations == null ? "Hard-rule metrics not measured" : `${result.hard_violations} hard violations`}
                    </span>
                    {resultOutcome !== "not_saved" && result.generation_mode === "incremental" && (
                      <span className="px-2 py-0.5 rounded-full bg-blue-200 dark:bg-blue-800 text-blue-900 dark:text-blue-100 text-[11px] font-extrabold uppercase tracking-wider">
                        Appended to Locked V#{result.version_id}
                      </span>
                    )}
                  </div>
                  <div className={`text-xs mt-1 space-y-0.5 ${resultOutcome === "complete" ? "text-emerald-700 dark:text-emerald-400" : ""}`}>
                    <div>
                      {resultOutcome === "not_saved"
                        ? `${result.candidate_entries_count ?? result.entries_count ?? 0} candidate slots · not persisted`
                        : `${result.persisted_entry_count ?? result.entries_count ?? 0} persisted slots across ${(lastGeneratedSections.length || result.newly_scheduled_sections?.length || selectedSections.length || 1)} section${(lastGeneratedSections.length || result.newly_scheduled_sections?.length || selectedSections.length || 1) !== 1 ? "s" : ""}`}
                      {resultOutcome !== "not_saved" && result.locked_sections_count ? ` · ${result.locked_sections_count} locked section(s) preserved` : ""}
                      {result.runtime_seconds ? ` · Solved in ${result.runtime_seconds}s` : ""}
                      {result.version_id ? ` · ${resultOutcome === "class_complete_room_pending" || resultOutcome === "class_coverage_only" ? "Draft" : "Live Version"} #${result.version_id}` : ""}
                    </div>
                    {resultOutcome === "class_complete_room_pending" && (
                      <div className="text-xs font-semibold" role="status">
                        All required class periods are saved. Room fields are blank; this version is not current and is not published.
                      </div>
                    )}
                    {resultOutcome === "class_coverage_only" && (
                      <div className="text-xs font-semibold" role="status">
                        Exact selected-source class periods are saved. Room checks were not part of this run; policy and faculty readiness are unverified.
                      </div>
                    )}
                    {(result.created_at_ist || result.version_created_at_ist) && (
                      <div className={`flex items-center gap-2 text-[11px] font-bold pt-0.5 ${resultOutcome === "complete" ? "text-emerald-900 dark:text-emerald-200" : ""}`}>
                        <Clock className={`w-3.5 h-3.5 shrink-0 ${resultOutcome === "complete" ? "text-emerald-600 dark:text-emerald-400" : "text-[var(--color-text-muted)]"}`} aria-hidden="true" />
                        <span>{resultOutcome === "not_saved" ? "Run: " : "Version created: "}{formatIndian12Hour(result.created_at_ist || result.version_created_at_ist, true, getInstitutionTimezone())} ({getInstitutionTimezone()})</span>
                        {resultOutcome !== "not_saved" && result.locked_sections_count ? (
                          <span className="text-[11px] font-semibold text-emerald-700 dark:text-emerald-400 opacity-90">
                            (Preserved {result.locked_sections_count} sections under same locked version)
                          </span>
                        ) : null}
                      </div>
                    )}
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                {resultOutcome !== "not_saved" && resultOutcome !== "class_complete_room_pending" && resultOutcome !== "class_coverage_only" && result.version_id != null && (
                  <button
                    type="button"
                    onClick={() => triggerExcelDownload(result.version_id!)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg text-xs font-black shadow-xs transition-all cursor-pointer"
                  >
                    <Zap className="w-3.5 h-3.5 text-amber-300" />
                    {downloadStatus === 'downloading' ? 'Downloading...' : 'Export Excel (.xlsx)'}
                  </button>
                )}
                {resultOutcome !== "not_saved" && result.version_id != null && (
                  <Link
                    href={`/schedule?version_id=${result.version_id}&section=${encodeURIComponent(previewSection || lastGeneratedSections[0] || (result.newly_scheduled_sections && result.newly_scheduled_sections[0]) || '')}`}
                    className="inline-flex items-center gap-1 px-3 py-1.5 bg-white dark:bg-slate-800 border border-emerald-300 dark:border-emerald-700 text-emerald-700 dark:text-emerald-300 rounded-lg text-xs font-bold hover:bg-emerald-50 dark:hover:bg-emerald-950/60 transition-colors"
                  >
                    Grid <ArrowRight className="w-3 h-3" />
                  </Link>
                )}
              </div>
            </div>

            {/* Multi-Model Multi-Agent Verification HUD */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <div className="p-3 rounded-xl border border-blue-200 dark:border-blue-900/60 bg-blue-50/60 dark:bg-blue-950/30 flex items-start gap-2">
                <span className="p-1 rounded-md bg-blue-600 text-white shrink-0" aria-hidden="true"><Zap className="w-3.5 h-3.5" /></span>
                <div>
                  <div className="text-[11px] font-black text-blue-900 dark:text-blue-200">
                    CP-SAT Warm Start
                  </div>
                  <p className="text-[11px] text-blue-700 dark:text-blue-300 mt-0.5">
                    {result.warm_start_hints_count == null
                      ? "Warm-start evidence not reported"
                      : `${result.warm_start_hints_count} hints · ${result.warm_start_hints_source || "source not reported"}`}
                  </p>
                </div>
              </div>

              <div className="p-3 rounded-xl border border-indigo-200 dark:border-indigo-900/60 bg-indigo-50/60 dark:bg-indigo-950/30 flex items-start gap-2">
                <span className="p-1 rounded-md bg-indigo-600 text-white shrink-0" aria-hidden="true"><ShieldCheck className="w-3.5 h-3.5" /></span>
                <div>
                  <div className="text-[11px] font-black text-indigo-900 dark:text-indigo-200">
                    Agent Audit
                  </div>
                  <p className="text-[11px] text-indigo-700 dark:text-indigo-300 mt-0.5">
                    {result.agent_audit
                      ? `${result.agent_audit.status || "Status not reported"} · ${result.agent_audit.agents_passed == null || result.agent_audit.total_agents == null ? "Counts not measured" : `${result.agent_audit.agents_passed}/${result.agent_audit.total_agents} passed`} · ${result.agent_audit.hard_vetoes == null ? "Veto count not measured" : `${result.agent_audit.hard_vetoes} vetoes`}`
                      : 'Agent audit not evaluated'}
                  </p>
                </div>
              </div>

              <div className={`p-3 rounded-xl border flex items-start gap-2 ${resultOutcome === "complete" ? "border-emerald-200 dark:border-emerald-900/60 bg-emerald-50/60 dark:bg-emerald-950/30" : "tt-outcome-unverified"}`}>
                <span className={`p-1 rounded-md shrink-0 ${resultOutcome === "complete" ? "bg-emerald-600 text-white" : "tt-outcome-icon"}`} aria-hidden="true"><ShieldCheck className="w-3.5 h-3.5" /></span>
                <div>
                  <div className={`text-[11px] font-black ${resultOutcome === "complete" ? "text-emerald-900 dark:text-emerald-200" : ""}`}>
                    {resultOutcome === "not_saved" ? "Candidate Demand Coverage" : resultOutcome === "class_complete_room_pending" || resultOutcome === "class_coverage_only" ? "Required Class Coverage" : "Curriculum Completion"}
                  </div>
                  <p className={`text-[11px] mt-0.5 ${resultOutcome === "complete" ? "text-emerald-700 dark:text-emerald-300" : ""}`}>
                    {result.completion_rate == null
                      ? "Demand coverage not measured"
                      : `${result.completion_rate}% ${resultOutcome === "not_saved" ? "candidate coverage · not persisted" : "of recorded demand"}${result.unscheduled_demand == null ? "" : ` · ${result.unscheduled_demand} periods unscheduled`}`}
                  </p>
                </div>
              </div>
            </div>

            {/* Section tabs & Inline Grid */}
            {resultOutcome !== "not_saved" ? (
            <div className="space-y-3 pt-2 border-t border-slate-100 dark:border-slate-800">
              <div className="flex items-center gap-2 overflow-x-auto pb-1">
                <span className="text-[11px] font-bold text-slate-600 dark:text-slate-400 uppercase tracking-wide shrink-0">
                  Preview:
                </span>
                {(lastGeneratedSections.length > 0 ? lastGeneratedSections : (result.newly_scheduled_sections?.length ? result.newly_scheduled_sections : selectedSections)).map((sec) => (
                  <button
                    key={sec}
                    onClick={() => loadPreview(sec, result.version_id, result)}
                    className={`px-3 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer shrink-0 ${
                      previewSection === sec
                        ? "bg-blue-600 text-white shadow-xs"
                        : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-200 dark:hover:bg-slate-700"
                    }`}
                  >
                    {sec}
                  </button>
                ))}
              </div>

              {loadingPreview ? (
                <div className="flex items-center justify-center py-10 gap-2 text-xs font-bold text-slate-600">
                  <Loader2 className="w-4 h-4 animate-spin text-blue-600" />
                  Loading timetable for {previewSection}...
                </div>
              ) : previewSection ? (
                <div className="rounded-xl border border-slate-200 dark:border-slate-700 overflow-hidden">
                  <div className="px-3.5 py-2 bg-slate-50 dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-700 dark:text-slate-300">
                      Generated Timetable — {previewSection}
                    </span>
                    <span className="text-[11px] text-slate-600 dark:text-slate-400 font-medium">
                      {previewEntries.length} scheduled slots
                    </span>
                  </div>
                  <div className="overflow-x-auto p-1">
                    {previewEntries.length > 0 ? (
                      <TimetableGrid
                        sectionName={previewSection}
                        entries={previewEntries}
                      />
                    ) : (
                      <div className="py-8 text-center text-xs text-slate-600 dark:text-slate-400 font-medium">
                        No timetable entries found for {previewSection}.
                      </div>
                    )}
                  </div>
                </div>
              ) : null}
            </div>
            ) : (
              <div className="tt-outcome-unverified rounded-xl border p-4 text-xs" role="status">
                No saved timetable preview is available because this candidate did not pass validation and persistence.
              </div>
            )}
          </div>
        )}
      </div>

      {/* ─────────────────────────────────────────────────────────────
          RIGHT COLUMN (Sticky Control Rail, 4 Cols):
          1. Working Timetable Context & Pipeline Progress
          2. Generation Mode Selector (Segmented Cards)
          3. Generation Scope KPI Summary + Generate Button
          4. Autonomous Engine Specs & Hard Constraints
         ───────────────────────────────────────────────────────────── */}
      <div
        role="separator"
        aria-label="Resize section picker and pipeline panes"
        aria-orientation="vertical"
        aria-valuemin={50}
        aria-valuemax={78}
        aria-valuenow={Math.round((splitRatio / (splitRatio + 1)) * 100)}
        aria-valuetext={`${Math.round((splitRatio / (splitRatio + 1)) * 100)}% sections, ${Math.round((1 / (splitRatio + 1)) * 100)}% pipeline`}
        aria-controls="wizard-sections-pane wizard-pipeline-pane"
        tabIndex={0}
        onPointerDown={(event) => {
          event.preventDefault();
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerMove={(event) => {
          if (event.currentTarget.hasPointerCapture(event.pointerId)) {
            updateSplitFromPointer(event.clientX);
          }
        }}
        onPointerUp={(event) => {
          if (event.currentTarget.hasPointerCapture(event.pointerId)) {
            event.currentTarget.releasePointerCapture(event.pointerId);
          }
        }}
        onKeyDown={adjustSplitFromKeyboard}
        onDoubleClick={() => setSplitRatio(2)}
        title="Drag to resize. Use left and right arrow keys to adjust; double-click to reset."
        className="group relative hidden h-full min-h-[24rem] w-6 self-stretch touch-none select-none items-center justify-center justify-self-center cursor-col-resize lg:flex"
      >
        <span className="absolute inset-y-3 left-1/2 w-px -translate-x-1/2 bg-slate-200 transition-colors group-hover:bg-blue-400 dark:bg-slate-700 dark:group-hover:bg-blue-500" />
        <span className="relative z-10 flex h-10 w-6 items-center justify-center rounded-full border border-slate-200 bg-white text-slate-600 shadow-sm transition-all group-hover:border-blue-400 group-hover:text-blue-600 group-focus-visible:outline-none group-focus-visible:ring-2 group-focus-visible:ring-blue-500 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-400 dark:group-hover:text-blue-400">
          <ArrowLeftRight className="h-3.5 w-3.5" aria-hidden="true" />
        </span>
      </div>

      <div id="wizard-pipeline-pane" className="min-w-0 space-y-4 lg:sticky lg:top-14">
        {/* Card 1: Working Timetable Pipeline Context */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-sm p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <span className="p-1 rounded-md bg-blue-100 dark:bg-blue-950 text-blue-700 dark:text-blue-300">
                <Database className="w-3.5 h-3.5" />
              </span>
              <span className="text-xs font-black text-slate-900 dark:text-white uppercase tracking-wider">
                Pipeline Context
              </span>
            </div>
            <div className="flex flex-col items-end gap-1">
              <select
                id="wizard-rail-base-version-select"
                aria-label="Pipeline Context Base Version"
                value={selectedVersionId ?? workingVersion?.version_id ?? ""}
                onChange={(e) => handleVersionChange(Number(e.target.value))}
                className="text-[11px] font-bold px-2 py-1 rounded-lg bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-800 dark:text-slate-100 shadow-xs focus:ring-1 focus:ring-blue-500 cursor-pointer max-w-[170px] truncate"
              >
                {versionsList.map((ver) => (
                  <option key={ver.id} value={ver.id}>
                    {ver.version_label || `V#${ver.id}`} {ver.is_current ? "★ (Active)" : ""}
                  </option>
                ))}
              </select>
              {workingVersion?.created_at_ist && (
                <span className="text-[11px] font-mono text-slate-600 dark:text-slate-400 flex items-center gap-1">
                  <Clock className="w-2.5 h-2.5 text-blue-500 shrink-0" />
                  {formatIndian12Hour(workingVersion.created_at_ist, false, getInstitutionTimezone())}
                </span>
              )}
            </div>
          </div>

          {/* Progress bar */}
          <div className="space-y-1">
            <div className="flex items-center justify-between text-[11px] font-bold text-slate-600 dark:text-slate-400">
              <span>{scheduledCount} of {totalSectionsCount} Sections ({progressPercent}%)</span>
              <span className="text-slate-900 dark:text-white">{workingVersion?.total_entries || 0} Slots</span>
            </div>
            <div className="w-full h-2 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-blue-600 to-emerald-500 rounded-full transition-all duration-500"
                style={{ width: `${Math.max(progressPercent, 2)}%` }}
              />
            </div>
          </div>

          {/* Scheduled sections preview toggle */}
          {scheduledCount > 0 && (
            <div className="pt-2 border-t border-slate-100 dark:border-slate-800/80">
              <button
                type="button"
                onClick={() => setShowScheduledList((v) => !v)}
                className="w-full flex items-center justify-between text-[11px] font-bold text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white transition-colors cursor-pointer"
              >
                <span className="flex items-center gap-1">
                  <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
                  Preserved Sections ({scheduledCount})
                </span>
                {showScheduledList ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
              </button>

              {showScheduledList && (
                <div className="mt-2 space-y-1 max-h-48 overflow-y-auto pr-1">
                  {workingVersion?.scheduled_sections?.map((item) => {
                    const secTs = item.created_at_ist || workingVersion?.section_timestamps?.[item.name] || workingVersion?.created_at_ist;
                    return (
                      <div
                        key={item.name}
                        className="flex items-center justify-between p-1.5 rounded-lg text-[11px] font-semibold bg-emerald-50/80 dark:bg-emerald-950/40 text-emerald-900 dark:text-emerald-200 border border-emerald-200/80 dark:border-emerald-800/80"
                      >
                        <div className="flex items-center gap-1.5">
                          <CheckCircle2 className="w-3 h-3 text-emerald-600 shrink-0" />
                          <span className="font-bold">{item.name}</span>
                          <span className="text-[11px] text-emerald-600 dark:text-emerald-400 opacity-80">({item.slots_count ?? item.slots ?? 0}s)</span>
                        </div>
                        {secTs && (
                          <span className="flex items-center gap-1 text-[11px] font-mono text-emerald-700 dark:text-emerald-300 bg-white/80 dark:bg-slate-900/80 px-1.5 py-0.5 rounded border border-emerald-300/40 dark:border-emerald-700/40">
                            <Clock className="w-2.5 h-2.5 text-emerald-600 shrink-0" />
                            {formatIndian12Hour(secTs, false, getInstitutionTimezone())}
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* Footer actions */}
          <div className="flex items-center justify-between pt-1 text-[11px]">
            <button
              type="button"
              onClick={() => fetchWorkingVersion()}
              disabled={loadingWorkingVersion}
              className="inline-flex items-center gap-1 text-slate-600 hover:text-blue-600 dark:hover:text-blue-400 font-semibold cursor-pointer"
            >
              <RefreshCw className={`w-3 h-3 ${loadingWorkingVersion ? "animate-spin text-blue-600" : ""}`} />
              Sync Status
            </button>
            {workingVersion?.version_id && (
              <Link
                href={`/schedule?version_id=${workingVersion.version_id}`}
                className="inline-flex items-center gap-1 font-bold text-blue-600 dark:text-blue-400 hover:underline"
              >
                View Full Grid <ArrowRight className="w-3 h-3" />
              </Link>
            )}
          </div>
        </div>

        {/* Card 2: Generation Mode Selector */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-sm p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-black text-slate-900 dark:text-white uppercase tracking-wider flex items-center gap-1.5">
              <SlidersHorizontal className="w-3.5 h-3.5 text-blue-600" />
              Generation Mode
            </span>
          </div>

          <div className="space-y-2" role="radiogroup" aria-label="Generation Mode">
            {/* Incremental Mode */}
            <div
              role="radio"
              aria-checked={generationMode === "incremental"}
              tabIndex={0}
              onClick={() => setGenerationMode("incremental")}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  setGenerationMode("incremental");
                }
              }}
              className={`p-3 rounded-xl border-2 transition-all cursor-pointer ${
                generationMode === "incremental"
                  ? "border-blue-600 bg-blue-50/50 dark:bg-blue-950/30 text-blue-900 dark:text-blue-100 shadow-xs"
                  : "border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600 bg-white dark:bg-slate-800/40 text-slate-600 dark:text-slate-400"
              }`}
            >
              <div className="flex items-center justify-between gap-1 mb-1">
                <div className="flex items-center gap-1.5 font-black text-xs text-slate-900 dark:text-white">
                  <Lock className="w-3.5 h-3.5 text-blue-600" />
                  <span>Incremental Mode (Lock &amp; Append)</span>
                </div>
                <span className="px-1.5 py-0.5 rounded text-[11px] font-extrabold uppercase bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
                  Hard-rule gated
                </span>
              </div>
              <p className="text-[11px] text-slate-600 dark:text-slate-400 leading-normal">
                Locks {scheduledCount} previously scheduled section(s){workingVersion?.version_id == null ? "" : ` in V#${workingVersion.version_id}`} at their current slots, rooms, and faculty. New sections are checked against those locked entries; the candidate is saved only after independent hard-rule and demand validation. Section timestamps are preserved when a version is committed.
              </p>
            </div>

            {/* Fresh Timetable Mode */}
            <div
              role="radio"
              aria-checked={generationMode === "fresh"}
              tabIndex={0}
              onClick={() => setGenerationMode("fresh")}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  setGenerationMode("fresh");
                }
              }}
              className={`p-3 rounded-xl border-2 transition-all cursor-pointer ${
                generationMode === "fresh"
                  ? "border-indigo-600 bg-indigo-50/50 dark:bg-indigo-950/30 text-indigo-900 dark:text-indigo-100 shadow-xs"
                  : "border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600 bg-white dark:bg-slate-800/40 text-slate-600 dark:text-slate-400"
              }`}
            >
              <div className="flex items-center justify-between gap-1 mb-1">
                <div className="flex items-center gap-1.5 font-black text-xs text-slate-900 dark:text-white">
                  <Layers className="w-3.5 h-3.5 text-indigo-600" />
                  <span>Fresh Timetable (New Version)</span>
                </div>
                <span className="px-1.5 py-0.5 rounded text-[11px] font-extrabold uppercase bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400">
                  Clean Slate
                </span>
              </div>
              <p className="text-[11px] text-slate-600 dark:text-slate-400 leading-normal">
                Generates a completely independent new timetable version from scratch with a new version number. Existing versions remain untouched.
              </p>
            </div>
          </div>
          {generationMode === "incremental" && (
            <div className="rounded-xl border border-blue-200/80 bg-blue-50/50 p-3 dark:border-blue-900/70 dark:bg-blue-950/20">
              <label className="flex items-center gap-2 text-xs font-bold text-blue-900 dark:text-blue-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={branchNewVersion}
                  onChange={(e) => setBranchNewVersion(e.target.checked)}
                  className="rounded text-blue-600 focus:ring-blue-500 h-3.5 w-3.5"
                />
                <span>Branch to new snapshot{workingVersion?.version_id == null ? "" : ` (preserves V${workingVersion.version_id})`}</span>
              </label>
            </div>
          )}
          {generationMode === "fresh" && (
            <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3 dark:border-amber-900 dark:bg-amber-950/20">
              <label className="flex items-start gap-2 text-xs font-bold text-amber-950 dark:text-amber-100">
                <input
                  type="checkbox"
                  checked={provisionalClassCoverage}
                  onChange={(event) => setProvisionalClassCoverage(event.target.checked)}
                  className="mt-0.5 rounded border-amber-400 text-amber-600 focus:ring-amber-500"
                />
                <span>Class coverage only (provisional)</span>
              </label>
              <p className="mt-1.5 pl-6 text-[11px] leading-relaxed text-amber-900 dark:text-amber-200">
                Checks class-period coverage only. Room assignment, staffing, and academic-policy readiness remain unverified. The result is a nonpublishable draft.
              </p>
            </div>
          )}
        </div>

        {/* Card 3: Live Scope KPI Summary + Generate Action */}
        <div className="bg-card border border-border rounded-2xl shadow-sm p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="text-xs font-black text-foreground uppercase tracking-wider">
              Solver Launchpad
            </span>
            <span className="text-[11px] font-bold text-muted-foreground">
              OR-Tools CP-SAT
            </span>
          </div>

          {/* Scope Metrics Grid */}
          <div className="grid grid-cols-4 gap-2 tabular-nums">
            <div className="bg-blue-50 dark:bg-blue-950/40 rounded-xl p-2 text-center border border-blue-100 dark:border-blue-900/60">
              <div className="text-base font-black text-blue-700 dark:text-blue-300">{scopeSummary.sections}</div>
              <div className="text-[11px] font-bold text-blue-700 dark:text-blue-300">Sections</div>
            </div>
            <div className="bg-purple-50 dark:bg-purple-950/40 rounded-xl p-2 text-center border border-purple-100 dark:border-purple-900/60">
              <div className="text-base font-black text-purple-700 dark:text-purple-300">{scopeSummary.subjects}</div>
              <div className="text-[11px] font-bold text-purple-700 dark:text-purple-300">Subjects</div>
            </div>
            <div className="bg-indigo-50 dark:bg-indigo-950/40 rounded-xl p-2 text-center border border-indigo-100 dark:border-indigo-900/60">
              <div className="text-base font-black text-indigo-700 dark:text-indigo-300">{scopeSummary.faculty}</div>
              <div className="text-[11px] font-bold text-indigo-700 dark:text-indigo-300">Faculty</div>
            </div>
            <div className="bg-emerald-50 dark:bg-emerald-950/40 rounded-xl p-2 text-center border border-emerald-100 dark:border-emerald-900/60">
              <div className="text-base font-black text-emerald-700 dark:text-emerald-300">{scopeSummary.timingError ? "\u2014" : scopeSummary.slots}</div>
              <div className="text-[11px] font-bold text-emerald-700 dark:text-emerald-300">Slots</div>
            </div>
          </div>

          {scopeSummary.timingError ? (
            <p role="alert" className="text-sm text-red-700 dark:text-red-300">{scopeSummary.timingError}</p>
          ) : scopeSummary.labSpans.length > 0 && (
            <p className="text-xs text-muted-foreground">Consecutive lab periods: {scopeSummary.labSpans.join(", ")}</p>
          )}

          {selectedSections.length > 0 && (
            <div className="rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/70 dark:bg-slate-900/40 p-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <div className="text-slate-700 dark:text-slate-300">
                <span className="font-bold">Est. strategy:</span>{" "}
                <span className="font-semibold text-foreground">{estimatedStrategy.strategy}</span>
                {estimatedStrategy.strategy === "HIERARCHICAL" && (
                  <span className="text-muted-foreground"> ({estimatedStrategy.stages} stages · ~{(effectiveTimeoutSeconds / estimatedStrategy.stages).toFixed(1)}s/stage)</span>
                )}
              </div>
              <label className="flex items-center gap-1.5 font-semibold text-slate-700 dark:text-slate-300">
                <span>Timeout</span>
                <select
                  aria-label="Solver timeout"
                  value={solverTimeoutSeconds}
                  onChange={(e) => setSolverTimeoutSeconds(e.target.value)}
                  className="rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 px-2 py-1 text-[11px] font-semibold text-foreground"
                >
                  <option value="auto">Auto ({autoTimeoutSeconds}s)</option>
                  <option value="600">600s (10 min)</option>
                  <option value="900">900s (15 min)</option>
                  <option value="1200">1200s (20 min)</option>
                  <option value="1800">1800s (30 min)</option>
                </select>
              </label>
            </div>
          )}

          {solveJob.job && (
            <SolveJobStatusPanel
              job={solveJob.job}
              events={solveJob.events}
              dispatchWarning={solveJob.dispatchWarning}
              connectionError={solveJob.connectionError}
              actionPending={solveJob.actionPending}
              canRetry={solveJob.canRetry}
              onCancel={solveJob.cancel}
              onRetry={() => { setError(null); solveJob.retry(); }}
              onReconnect={solveJob.refresh}
              onDismiss={() => { solveJob.clear(); setError(null); }}
            />
          )}
          {solveJob.runId && !solveJob.job && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-card)] p-4 text-sm text-[var(--color-text-primary)]" role="status" aria-live="polite" aria-atomic="true">
              <span>Reconnecting to saved solve run {solveJob.runId}…</span>
              <div className="flex items-center gap-2">
                <button type="button" onClick={solveJob.refresh} disabled={solveJob.actionPending}
                  className="min-h-11 rounded-lg border border-[var(--color-border)] px-3 font-semibold disabled:opacity-60 cursor-pointer">
                  Reconnect now
                </button>
                <button type="button" onClick={() => { solveJob.clear(); setError(null); }}
                  className="min-h-11 rounded-lg border border-[var(--color-border)] px-3 font-semibold text-xs text-muted-foreground hover:text-foreground cursor-pointer">
                  Dismiss
                </button>
              </div>
            </div>
          )}

          {/* Error Message if any */}
          {error && !isRecovering && (
            <div className="rounded-xl border border-red-200 dark:border-red-800 bg-red-50 dark:bg-red-950/40 p-3 text-xs text-red-700 dark:text-red-300 space-y-2">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-2 flex-1">
                  <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-red-600" />
                  <span className="flex-1 leading-relaxed">{error}</span>
                </div>
                <button
                  type="button"
                  onClick={() => { setError(null); setErrorRemediationTarget(null); }}
                  className="p-1 text-red-500 hover:text-red-800 transition-colors cursor-pointer rounded-sm"
                  aria-label="Dismiss error"
                  title="Dismiss error message"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
              {errorRemediationTarget && (
                <div className="pt-1 border-t border-red-200/60 dark:border-red-800/60">
                  <Link
                    href={errorRemediationTarget}
                    className="text-[11px] font-bold text-red-700 dark:text-red-300 hover:underline inline-flex items-center gap-1"
                  >
                    <span>Open {errorRemediationTarget.startsWith("/configure") ? "Configure & Readiness" : errorRemediationTarget}</span>
                    <ArrowRight className="w-3 h-3" />
                  </Link>
                </div>
              )}
              {(error.includes("timed out") || error.includes("gateway") || error.includes("computing")) && (
                <div className="flex items-center gap-2 pt-1 border-t border-red-200/60 dark:border-red-800/60">
                  <button
                    type="button"
                    onClick={checkWorkingVersionManually}
                    disabled={loadingWorkingVersion}
                    className="px-2.5 py-1 bg-red-600 hover:bg-red-700 text-white rounded-lg text-[11px] font-bold shadow-xs cursor-pointer flex items-center gap-1.5 transition-colors"
                  >
                    <RefreshCw className={`w-3 h-3 ${loadingWorkingVersion ? "animate-spin" : ""}`} />
                    <span>Check Timetable Status Now</span>
                  </button>
                  <Link
                    href="/schedule"
                    className="text-[11px] font-bold text-red-700 dark:text-red-300 hover:underline inline-flex items-center gap-0.5"
                  >
                    <span>Go to Versions</span>
                    <ArrowRight className="w-3 h-3" />
                  </Link>
                </div>
              )}
            </div>
          )}

          {/* Primary Generate Button */}
          <button
            type="button"
            onClick={result ? () => { setResult(null); setError(null); handleGenerate(); } : handleGenerate}
            disabled={!requiredWizardResourcesReady || loadingDefaults || Boolean(defaultsLoadError) || loading || isRecovering || selectedSections.length === 0 || !selectedSectionsShareAcademicYear || Boolean(scopeSummary.timingError)}
            className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-primary hover:bg-primary-hover px-4 py-3 text-xs font-black text-primary-foreground shadow-md disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer transition-colors active:scale-[0.99] uppercase tracking-wider"
          >
            {isRecovering ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>Finalizing in Background...</span>
              </>
            ) : loading ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>Running CP-SAT Solver...</span>
              </>
            ) : result ? (
              <>
                <RefreshCw className="h-4 w-4" />
                <span>Re-Generate Timetable</span>
              </>
            ) : selectedSections.length === 0 ? (
              <span>Pick Sections to Begin</span>
            ) : (
              <>
                <Zap className="h-4 w-4 text-amber-300" />
                <span>Generate ({selectedSections.length} Sections)</span>
              </>
            )}
          </button>

          {/* Hard Constraints Verification Badge */}
          <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[10px] text-slate-600 dark:text-slate-400">
            <span className="flex items-center gap-1 font-semibold">
              <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
              {result?.hard_conflict_free || result?.validation_status === "VALIDATED"
                ? "Hard-conflict-free"
                : result
                ? "Hard-rule validation not confirmed"
                : "Hard-rule validation not yet run"}
            </span>
            <span className="text-slate-600 dark:text-slate-400">
              {result?.demand_complete ?? resultOutcome === "complete"
                ? "Demand complete"
                : resultOutcome === "saved"
                ? "Partial draft saved"
                : "No accepted version"}
            </span>
          </div>
        </div>

      </div>
    </div>
  );
};
