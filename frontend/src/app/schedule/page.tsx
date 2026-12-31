"use client";

import React, { useState, useEffect, useMemo, useRef } from "react";
import { sortVersionsByOrder, pickDefaultVersion } from "@/lib/versionSort";
import {
  Loader2,
  CheckCircle2,
  Wand2,
  Undo2,
  Send,
} from "lucide-react";
import { TimetableGrid, SlotEntry } from "@/components/timetable/TimetableGrid";
import { SlotEditorModal } from "@/components/timetable/SlotEditorModal";
import { getApiBaseUrl, timetableApi } from "@/lib/api";
import { fetchCurrentUser } from "@/lib/auth";
import { periodConfigsFromHistoricalSnapshot } from "@/lib/historicalCalendar";
import { describeTimetableNotificationOutcome, resolveTimetableChangeSetState } from "@/lib/timetableNotificationOutcome";
import { toast } from "@/hooks/useToast";


import { BranchMaster, ConfiguredTimeSlot, DepartmentMaster, Faculty, PeriodConfigSlot } from "@/lib/types";
import { useSolver } from "@/hooks/useSolver";
import { SolverProgress } from "@/components/solver/SolverProgress";
import { useSearchParams } from "next/navigation";
import { CompareView } from "@/components/schedule/CompareView";
import { FacultyScheduleView } from "@/components/schedule/FacultyScheduleView";
import { FreeVenueInspector } from "@/components/schedule/FreeVenueInspector";
import { VenueInspectorView } from "@/components/schedule/VenueInspectorView";
import { ScheduleToolbar } from "@/components/schedule/ScheduleToolbar";
import { StackScheduleView } from "@/components/schedule/StackScheduleView";
import { ScheduleDataLoadNotice } from "@/components/schedule/ScheduleDataLoadNotice";
import {
  mapRawSlotsToSlotEntries,
  getFacultyGridEntries,
  computeComparisonInsights,
  computeFreeRoomsAndFaculty,
  exportICalFeed,
  updateRoomsRuntimeCache,
} from "@/components/schedule/scheduleUtils";

import { initializeSubjectCatalog } from "@/lib/constants/curriculumCatalog";
import { getSavedState, saveState, saveActiveVersion, getActiveVersion } from "@/lib/persistence";
import {
  getScheduleBranchValue,
  getScheduleCohortKey,
  getScheduleCohortOptions,
  getScheduleFacultyDepartmentOptions,
  getScheduleScopeOptions,
  getScheduleYearSortValue,
  getScheduleYearValue,
  matchesScheduleFacultyDepartmentFilter,
} from "@/lib/scheduleSectionOptions";

export default function SchedulePage() {
  const [selectedSection, setSelectedSectionState] = useState("");
  const [compareSection, setCompareSection] = useState("");
  const [selectedCohort, setSelectedCohort] = useState("");
  const [entries, setEntries] = useState<SlotEntry[]>([]);
  const [compareEntries, setCompareEntries] = useState<SlotEntry[]>([]);
  const [cohortAllSlots, setCohortAllSlots] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [isSidePanelCollapsed, setIsSidePanelCollapsed] = useState(false);
  const [userRole, setUserRole] = useState<string | null>(null);
  const canReadConfigureMaster = useMemo(
    () =>
      userRole !== null &&
      ['SUPER_ADMIN', 'ADMIN', 'INSTITUTION_ADMIN', 'HOD', 'DEPT_COORDINATOR'].includes(userRole),
    [userRole],
  );

  useEffect(() => {
    let active = true;
    fetchCurrentUser(getApiBaseUrl())
      .then((res) => {
        if (!active) return;
        setUserRole(res.ok ? String(res.data?.role || '').toUpperCase() : '');
      })
      .catch(() => {
        if (active) setUserRole('');
      });
    return () => { active = false; };
  }, []);

  // Slot Editor Modal State
  const [editingSlot, setEditingSlot] = useState<SlotEntry | null>(null);
  const [isSlotEditorOpen, setIsSlotEditorOpen] = useState(false);
  const [roomList, setRoomList] = useState<any[]>([]);
  const [subjectList, setSubjectList] = useState<any[]>([]);
  const [masterDataLoadFailures, setMasterDataLoadFailures] = useState<string[]>([]);
  const [masterDataRetryKey, setMasterDataRetryKey] = useState(0);

  // Versions tracking
  const [versions, setVersions] = useState<any[]>([]);
  const [selectedVersionId, setSelectedVersionIdState] = useState<number>(0);

  // View modes: matrix | stack | faculty | compare | inspector
  const [mode, setModeState] = useState<'matrix' | 'stack' | 'faculty' | 'compare' | 'inspector'>('matrix');

  // Persistence Wrappers
  const setSelectedSection = (sec: string) => {
    setSelectedSectionState(sec);
    saveState('vfstr_selected_section', sec, 'section');
  };

  const setMode = (m: 'matrix' | 'stack' | 'faculty' | 'compare' | 'inspector') => {
    setModeState(m);
    saveState('vfstr_schedule_mode', m, 'mode');
  };

  const setSelectedVersionId = (vId: number) => {
    setSelectedVersionIdState(vId);
    const v = versions.find((item) => item.id === vId);
    saveActiveVersion(vId, 'version_id', v?.version_label || `V#${vId}`, v?.created_at_ist || undefined);
  };

  // Inspector Drawer State (Free Slot / Venue / Faculty Inspector)
  const [isInspectorOpen, setIsInspectorOpen] = useState(false);
  const [inspectDay, setInspectDay] = useState("MON");
  const [inspectPeriod, setInspectPeriod] = useState<number>(1);
  const [allVersionSlots, setAllVersionSlots] = useState<any[]>([]);
  const [inspectorRoomTypeFilter, setInspectorRoomTypeFilter] = useState<'ALL' | 'CLASSROOM' | 'LAB' | 'GPU'>('ALL');

  // Drag & Drop Undo state
  const [lastSwapHistory, setLastSwapHistory] = useState<{
    slotId: string;
    fromDay: string;
    fromPeriod: number;
    toDay: string;
    toPeriod: number;
  } | null>(null);

  const searchParams = useSearchParams();
  const urlVersionId = searchParams?.get("version_id");
  const urlSection = searchParams?.get("section");
  const urlAction = searchParams?.get("action");
  const urlMode = searchParams?.get("mode");
  const urlFacultyId = searchParams?.get("faculty_id");
  const urlRoomCode = searchParams?.get("room_code");
  const urlSearch = searchParams?.get("search");
  const {
    state: solverState,
    startSolver,
    cancelSolver,
    retrySolver,
    reconnectSolver,
  } = useSolver();
  const [facultyList, setFacultyList] = useState<Faculty[]>([]);
  const [departmentList, setDepartmentList] = useState<DepartmentMaster[]>([]);
  const [branchMasterList, setBranchMasterList] = useState<BranchMaster[]>([]);
  const [selectedFacultyId, setSelectedFacultyIdState] = useState<number | null>(null);
  const [configuredTimeSlots, setConfiguredTimeSlots] = useState<ConfiguredTimeSlot[]>([]);
  const [periodConfigs, setPeriodConfigs] = useState<PeriodConfigSlot[]>([]);
  const [historicalCalendarStatus, setHistoricalCalendarStatus] = useState<'LOADING' | 'VERIFIED' | 'UNAVAILABLE_LEGACY' | 'UNVERIFIED'>('LOADING');
  const [historicalCalendarShift, setHistoricalCalendarShift] = useState<string | undefined>();

  const setSelectedFacultyId = (facId: number | null) => {
    setSelectedFacultyIdState(facId);
    if (facId) saveState('vfstr_selected_faculty_id', String(facId), 'faculty_id');
  };

  const [facultyTimetableData, setFacultyTimetableData] = useState<any>(null);
  const [, setLoadingFacultyTimetable] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [notificationChangeSet, setNotificationChangeSetState] = useState<number | null>(null);
  const [notificationOutcomeUnknown, setNotificationOutcomeUnknown] = useState(false);
  const [notificationStatusUnavailable, setNotificationStatusUnavailable] = useState(false);
  const setNotificationChangeSet = (changeSetId: number | null) => {
    setNotificationChangeSetState(changeSetId);
    setNotificationOutcomeUnknown(false);
    setNotificationStatusUnavailable(false);
  };
  const [sendingTimetableNotice, setSendingTimetableNotice] = useState(false);
  const [cascadePrompt, setCascadePrompt] = useState<{
    reason: string;
    suggestions: Array<{
      rank: number;
      moved_count: number;
      moves: Array<{ section: string; subject: string; new_day: string; new_period: number; new_room: string }>;
      entries: Record<string, unknown>[];
    }>;
  } | null>(null);
  const [applyingCascade, setApplyingCascade] = useState(false);

  useEffect(() => {
    if (!selectedVersionId) return;
    timetableApi.getPendingTimetableChangeSet(selectedVersionId)
      .then((response) => {
        const state = resolveTimetableChangeSetState(response.data ?? {});
        setNotificationChangeSet(state.pendingId);
        setNotificationOutcomeUnknown(state.outcomeUnknown);
        setNotificationStatusUnavailable(false);
      })
      .catch(() => {
        setNotificationChangeSet(null);
        setNotificationOutcomeUnknown(false);
        setNotificationStatusUnavailable(true);
      });
  }, [selectedVersionId]);

  const sendChangedTimetables = async () => {
    if (!notificationChangeSet || sendingTimetableNotice) return;
    setSendingTimetableNotice(true);
    try {
      const response = await timetableApi.dispatchTimetableChangeSet(notificationChangeSet);
      const result = response.data;
      const outcome = describeTimetableNotificationOutcome(result);
      toast[outcome.kind](outcome.title, outcome.message);
      const pending = await timetableApi.getPendingTimetableChangeSet(selectedVersionId);
      const state = resolveTimetableChangeSetState(pending.data ?? {});
      setNotificationChangeSet(state.pendingId);
      setNotificationOutcomeUnknown(state.outcomeUnknown);
      setNotificationStatusUnavailable(false);
    } catch {
      let outcomeUnknown = false;
      let statusUnavailable = false;
      try {
        const pending = await timetableApi.getPendingTimetableChangeSet(selectedVersionId);
        const state = resolveTimetableChangeSetState(pending.data ?? {});
        setNotificationChangeSet(state.pendingId);
        setNotificationOutcomeUnknown(state.outcomeUnknown);
        setNotificationStatusUnavailable(false);
        outcomeUnknown = state.outcomeUnknown;
      } catch {
        setNotificationStatusUnavailable(true);
        statusUnavailable = true;
      }
      if (outcomeUnknown) {
        toast.warning("Notification outcome unknown", "The provider may have received some messages. Do not resend until delivery is reconciled.");
      } else if (statusUnavailable) {
        toast.warning("Notification status unavailable", "The saved change status could not be checked. Do not dispatch until status is available.");
      } else {
        toast.error("Notification failed", "Could not send the updated timetables. Check the WhatsApp gateway before trying again.");
      }
    } finally {
      setSendingTimetableNotice(false);
    }
  };

  // Restore saved section & mode from URL query or localStorage on initial mount
  useEffect(() => {
    const savedSec = getSavedState('vfstr_selected_section', 'section', '');
    if (savedSec && !selectedSection) {
      setSelectedSectionState(savedSec);
    }
    const initialMode = urlMode || getSavedState('vfstr_schedule_mode', 'mode', 'matrix');
    if (initialMode && ['matrix', 'stack', 'faculty', 'compare', 'inspector'].includes(initialMode)) {
      setModeState(initialMode as any);
    }
  }, [urlMode]);

  // Auto-sync mode and faculty if passed in URL query param
  useEffect(() => {
    if (urlMode && ['matrix', 'stack', 'faculty', 'compare', 'inspector'].includes(urlMode)) {
      setModeState(urlMode as any);
      saveState('vfstr_schedule_mode', urlMode, 'mode');
    }
    if (urlFacultyId) {
      const parsedId = Number(urlFacultyId);
      if (!isNaN(parsedId) && parsedId > 0) {
        setSelectedFacultyIdState(parsedId);
        saveState('vfstr_selected_faculty_id', String(parsedId), 'faculty_id');
      }
    }
  }, [urlMode, urlFacultyId]);

  // Auto-select section if passed in URL query param
  useEffect(() => {
    if (urlSection) {
      const decoded = decodeURIComponent(urlSection);
      setSelectedSectionState(decoded);
      saveState('vfstr_selected_section', decoded, 'section');
    }
  }, [urlSection]);

  // A solve request must use the selected year and shift shown in the solve
  // panel. `action=solve` opens that panel; it cannot submit an implicit scope.

  // Search & Sort states for Schedule Workbench
  const [gridSearchQuery, setGridSearchQuery] = useState("");
  const [facultySearchQuery, setFacultySearchQuery] = useState("");
  const [facultySortBy, setFacultySortBy] = useState<string>("NAME_ASC");
  const [facultyCadreFilter, setFacultyCadreFilter] = useState<string>("ALL");
  const [facultyDeptFilter, setFacultyDeptFilter] = useState<string>("ALL");
  const [inspectorSearchQuery, setInspectorSearchQuery] = useState("");
  const [inspectorSortBy, setInspectorSortBy] = useState<'CODE_ASC' | 'CODE_DESC' | 'CAP_DESC' | 'CAP_ASC'>("CODE_ASC");

  // Dynamic Section Filtering & Sorting states
  const [dbSectionsList, setDbSectionsList] = useState<any[]>([]);
  const [sectionProfiles, setSectionProfiles] = useState<Record<string, unknown>[]>([]);
  const [sectionYearFilter, setSectionYearFilter] = useState<string>("ALL");
  const [sectionBranchFilter, setSectionBranchFilter] = useState<string>("ALL");
  const [sectionSortBy, setSectionSortBy] = useState<string>("NAME_ASC");
  const workbenchPrefsHydrated = useRef(false);

  // Restore all persisted Workbench view/filter/sort/search preferences on mount
  useEffect(() => {
    setCompareSection(getSavedState('vfstr_schedule_compare_section', undefined, ''));
    setSelectedCohort(getSavedState('vfstr_schedule_selected_cohort', undefined, ''));
    setIsSidePanelCollapsed(getSavedState<string>('vfstr_schedule_side_panel_collapsed', undefined, 'false') === 'true');
    const savedDay = getSavedState('vfstr_schedule_inspect_day', undefined, 'MON');
    if (['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'].includes(savedDay)) setInspectDay(savedDay);
    const savedPeriod = Number(getSavedState('vfstr_schedule_inspect_period', undefined, '1'));
    if (Number.isInteger(savedPeriod) && savedPeriod >= 1 && savedPeriod <= 16) setInspectPeriod(savedPeriod);
    const savedRoomType = getSavedState('vfstr_schedule_inspector_room_type', undefined, 'ALL');
    if (['ALL', 'CLASSROOM', 'LAB', 'GPU'].includes(savedRoomType)) {
      setInspectorRoomTypeFilter(savedRoomType as 'ALL' | 'CLASSROOM' | 'LAB' | 'GPU');
    }
    setGridSearchQuery(getSavedState('vfstr_schedule_grid_search', undefined, ''));
    setFacultySearchQuery(getSavedState('vfstr_schedule_faculty_search', undefined, ''));
    setFacultySortBy(getSavedState('vfstr_schedule_faculty_sort', undefined, 'NAME_ASC'));
    setFacultyCadreFilter(getSavedState('vfstr_schedule_faculty_cadre', undefined, 'ALL'));
    setFacultyDeptFilter(getSavedState('vfstr_schedule_faculty_dept', undefined, 'ALL'));
    setInspectorSearchQuery(getSavedState('vfstr_schedule_inspector_search', undefined, ''));
    const savedInspSort = getSavedState('vfstr_schedule_inspector_sort', undefined, 'CODE_ASC');
    if (['CODE_ASC', 'CODE_DESC', 'CAP_DESC', 'CAP_ASC'].includes(savedInspSort)) {
      setInspectorSortBy(savedInspSort as 'CODE_ASC' | 'CODE_DESC' | 'CAP_DESC' | 'CAP_ASC');
    }
    setSectionYearFilter(getSavedState('vfstr_schedule_year_filter', undefined, 'ALL'));
    setSectionBranchFilter(getSavedState('vfstr_schedule_branch_filter', undefined, 'ALL'));
    setSectionSortBy(getSavedState('vfstr_schedule_section_sort', undefined, 'NAME_ASC'));
    workbenchPrefsHydrated.current = true;
  }, []);

  // Persist every Workbench option until the user explicitly changes it
  useEffect(() => {
    if (!workbenchPrefsHydrated.current) return;
    saveState('vfstr_schedule_compare_section', compareSection);
    saveState('vfstr_schedule_selected_cohort', selectedCohort);
    saveState('vfstr_schedule_side_panel_collapsed', String(isSidePanelCollapsed));
    saveState('vfstr_schedule_inspect_day', inspectDay);
    saveState('vfstr_schedule_inspect_period', String(inspectPeriod));
    saveState('vfstr_schedule_inspector_room_type', inspectorRoomTypeFilter);
    saveState('vfstr_schedule_grid_search', gridSearchQuery);
    saveState('vfstr_schedule_faculty_search', facultySearchQuery);
    saveState('vfstr_schedule_faculty_sort', facultySortBy);
    saveState('vfstr_schedule_faculty_cadre', facultyCadreFilter);
    saveState('vfstr_schedule_faculty_dept', facultyDeptFilter);
    saveState('vfstr_schedule_inspector_search', inspectorSearchQuery);
    saveState('vfstr_schedule_inspector_sort', inspectorSortBy);
    saveState('vfstr_schedule_year_filter', sectionYearFilter);
    saveState('vfstr_schedule_branch_filter', sectionBranchFilter);
    saveState('vfstr_schedule_section_sort', sectionSortBy);
  }, [
    compareSection,
    selectedCohort,
    isSidePanelCollapsed,
    inspectDay,
    inspectPeriod,
    inspectorRoomTypeFilter,
    gridSearchQuery,
    facultySearchQuery,
    facultySortBy,
    facultyCadreFilter,
    facultyDeptFilter,
    inspectorSearchQuery,
    inspectorSortBy,
    sectionYearFilter,
    sectionBranchFilter,
    sectionSortBy,
  ]);

  const selectedSectionCalendarScope = useMemo(() => {
    const matches = dbSectionsList.filter((item) => (item.name || item.section_name) === selectedSection);
    const section = matches.length === 1 ? matches[0] : undefined;
    const profile = sectionProfiles.find((item) => String(item.section_id) === String(section?.id));
    return {
      academicYearId: Number(section?.academic_year_id) || undefined,
      shiftCode: String(profile?.shift_code || "").trim().toUpperCase() || undefined,
    };
  }, [dbSectionsList, sectionProfiles, selectedSection]);

  useEffect(() => {
    if (!canReadConfigureMaster) {
      setSectionProfiles([]);
      return;
    }
    let cancelled = false;
    timetableApi.getSectionProfiles()
      .then((res) => {
        if (cancelled) return;
        setSectionProfiles(Array.isArray(res.data) ? res.data : []);
        setMasterDataLoadFailures((current) => current.filter((resource) => resource !== 'section shift profiles'));
      })
      .catch(() => {
        if (!cancelled) {
          setSectionProfiles([]);
          setMasterDataLoadFailures((current) => current.includes('section shift profiles')
            ? current : [...current, 'section shift profiles']);
        }
      });
    return () => { cancelled = true; };
  }, [masterDataRetryKey, canReadConfigureMaster]);

  useEffect(() => {
    let cancelled = false;
    setPeriodConfigs([]);
    setConfiguredTimeSlots([]);
    setHistoricalCalendarShift(undefined);
    if (!selectedVersionId || selectedVersionId <= 0) {
      setHistoricalCalendarStatus('UNAVAILABLE_LEGACY');
      return () => { cancelled = true; };
    }

    const loadHistoricalCalendar = async () => {
      try {
        const response = await timetableApi.getVersionCalendar(selectedVersionId);
        if (cancelled) return;
        const versionAcademicYearId = Number(response.data.academic_year_id);
        const calendar = response.data.status === 'VERIFIED'
          && response.data.snapshot
          && versionAcademicYearId === selectedSectionCalendarScope.academicYearId
          ? periodConfigsFromHistoricalSnapshot(
              response.data.snapshot,
              selectedSectionCalendarScope.shiftCode,
              versionAcademicYearId,
            )
          : null;
        if (calendar) {
          setPeriodConfigs(calendar.rows);
          setHistoricalCalendarShift(calendar.shiftId);
          setHistoricalCalendarStatus('VERIFIED');
        } else {
          setHistoricalCalendarStatus(response.data.status === 'VERIFIED' ? 'UNVERIFIED' : response.data.status);
        }
      } catch {
        if (!cancelled) setHistoricalCalendarStatus('UNVERIFIED');
      }
    };
    setHistoricalCalendarStatus('LOADING');
    void loadHistoricalCalendar();
    return () => { cancelled = true; };
  }, [selectedVersionId, selectedSectionCalendarScope.academicYearId, selectedSectionCalendarScope.shiftCode]);

  // Load versions, faculty list, and sections list
  useEffect(() => {
    let cancelled = false;
    setMasterDataLoadFailures([]);
    const reportFailure = (resource: string) => {
      if (cancelled) return;
      setMasterDataLoadFailures((current) => current.includes(resource) ? current : [...current, resource]);
    };
    const clearFailure = (resource: string) => {
      if (cancelled) return;
      setMasterDataLoadFailures((current) => current.filter((item) => item !== resource));
    };
    timetableApi.getSections().then(res => {
      if (cancelled) return;
      clearFailure('sections');
      const secs = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setDbSectionsList(secs);

      const savedSec = getSavedState('vfstr_selected_section', 'section', '');
      const targetSec = savedSec || selectedSection;

      if (secs.length > 0) {
        const matched = secs.find((s: any) => (s.name || s.section_name) === targetSec);
        const activeName = matched ? (matched.name || matched.section_name) : (secs[0].name || secs[0].section_name || '');

        setSelectedSectionState(activeName);
        saveState('vfstr_selected_section', activeName, 'section');

        const sec2 = secs.find((s: any) => (s.name || s.section_name) !== activeName) || secs[0];
        setCompareSection(sec2?.name || sec2?.section_name || activeName);

        const selectedSectionRecord = secs.find((s: any) => (s.name || s.section_name) === activeName);
        setSelectedCohort(getScheduleCohortKey(selectedSectionRecord));
      }
    }).catch(() => {
      if (cancelled) return;
      setDbSectionsList([]);
      reportFailure('sections');
    });

    timetableApi.getVersions()
      .then(res => {
        if (cancelled) return;
        clearFailure('timetable versions');
        const vList = Array.isArray(res.data) && res.data.length > 0 ? res.data : [];
        if (!vList.length) {
          setVersions([]);
          setLoading(false);
          return;
        }

        // Sort versions consistently in ascending version order (V1, V2, ..., V7, ..., V89)
        const sortedVersions = sortVersionsByOrder(vList);
        setVersions(sortedVersions);

        const savedVersionId = getActiveVersion();

        if (urlVersionId) {
          const matched = sortedVersions.find((v: any) => String(v.id) === String(urlVersionId));
          if (matched) {
            setSelectedVersionIdState(matched.id);
            saveActiveVersion(matched.id, 'version_id', matched.version_label || `V#${matched.id}`, matched.created_at_ist || undefined);
            return;
          }
        }
        // Preserve the user's selected version across pages before falling back to current/active.
        if (savedVersionId) {
          const matched = sortedVersions.find((v: any) => String(v.id) === String(savedVersionId));
          if (matched) {
            setSelectedVersionIdState(matched.id);
            saveActiveVersion(matched.id, 'version_id', matched.version_label || `V#${matched.id}`, matched.created_at_ist || undefined);
            return;
          }
        }
        const defaultVer = pickDefaultVersion(sortedVersions);
        if (defaultVer) {
          setSelectedVersionIdState(defaultVer.id);
          saveActiveVersion(defaultVer.id, 'version_id', defaultVer.version_label || `V#${defaultVer.id}`, defaultVer.created_at_ist || undefined);
        }
      })
      .catch(() => {
        if (cancelled) return;
        setVersions([]);
        setLoading(false);
        reportFailure('timetable versions');
      });

    if (!canReadConfigureMaster) {
      setFacultyList([]);
      setDepartmentList([]);
      setBranchMasterList([]);
      setRoomList([]);
      setSubjectList([]);
      return () => { cancelled = true; };
    }

    timetableApi.getFaculty().then(res => {
      if (cancelled) return;
      clearFailure('faculty');
      const facs = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setFacultyList(facs);
      if (facs.length > 0) {
        const savedFacId = urlFacultyId || getSavedState('vfstr_selected_faculty_id', 'faculty_id', '');
        const matchedFac = savedFacId ? facs.find((f: any) => String(f.id) === String(savedFacId)) : null;
        const activeFacId = matchedFac ? matchedFac.id : facs[0].id;
        setSelectedFacultyIdState(activeFacId);
        saveState('vfstr_selected_faculty_id', String(activeFacId), 'faculty_id');
      }
    }).catch(() => {
      if (cancelled) return;
      setFacultyList([]);
      reportFailure('faculty');
    });

    timetableApi.getDepartments().then((res) => {
      if (cancelled) return;
      clearFailure('departments');
      setDepartmentList(Array.isArray(res.data) ? res.data : []);
    }).catch(() => { if (!cancelled) { setDepartmentList([]); reportFailure('departments'); } });

    timetableApi.getBranches().then((res) => {
      if (cancelled) return;
      clearFailure('branches');
      setBranchMasterList(Array.isArray(res.data) ? res.data : []);
    }).catch(() => { if (!cancelled) { setBranchMasterList([]); reportFailure('branches'); } });

    timetableApi.getRooms().then(res => {
      if (cancelled) return;
      clearFailure('rooms');
      const rms = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setRoomList(rms);
      updateRoomsRuntimeCache(rms);
    }).catch(() => { if (!cancelled) { setRoomList([]); reportFailure('rooms'); } });

    timetableApi.getSubjects().then(res => {
      if (cancelled) return;
      clearFailure('subjects');
      const subs = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setSubjectList(subs);
      initializeSubjectCatalog();
    }).catch(() => { if (!cancelled) { setSubjectList([]); reportFailure('subjects'); } });
    return () => { cancelled = true; };
  }, [urlVersionId, masterDataRetryKey, canReadConfigureMaster]);

  // The matrix view fetches only its selected section below. Fetch the full
  // timetable only when a view that needs cross-section data is active.
  useEffect(() => {
    if (!selectedVersionId || selectedVersionId <= 0
      || !['stack', 'faculty', 'compare', 'inspector'].includes(mode)) return;
    let cancelled = false;
    timetableApi.getTimetable(selectedVersionId, 'ALL')
      .then((res) => {
        if (cancelled) return;
        setMasterDataLoadFailures((current) => current.filter((resource) => resource !== 'all-section timetable'));
        const rawSlots = res.data.entries || res.data.slots || (Array.isArray(res.data) ? res.data : []);
        setAllVersionSlots(rawSlots);
        setCohortAllSlots((prev) => (prev.length === 0 ? rawSlots : prev));

        // Auto-switch to an existing section if the current section is absent from this version
        if (rawSlots.length > 0 && !urlSection) {
          const versionSecs = Array.from(
            new Set(rawSlots.map((s: any) => s.section || s.section_name || s.sectionName).filter(Boolean))
          );
          if (versionSecs.length > 0 && (!selectedSection || !versionSecs.includes(selectedSection))) {
            setSelectedSection(versionSecs[0] as string);
          }
        }
      })
      .catch(() => {
        if (cancelled) return;
        setAllVersionSlots([]);
        setMasterDataLoadFailures((current) => current.includes('all-section timetable')
          ? current : [...current, 'all-section timetable']);
      });
    return () => { cancelled = true; };
  }, [selectedVersionId, urlSection, mode, masterDataRetryKey]);

  const sectionProfilesById = useMemo(() => {
    const profileEntries: Array<[string, Record<string, unknown>]> = sectionProfiles
      .filter((profile) => profile.section_id !== null && profile.section_id !== undefined)
      .map((profile) => [String(profile.section_id), profile]);
    return new Map(profileEntries);
  }, [sectionProfiles]);
  const scheduleCohortSections = useMemo(() => dbSectionsList.map((section) => {
    const profile = section.id !== null && section.id !== undefined
      ? sectionProfilesById.get(String(section.id))
      : undefined;
    return { ...section, shift_code: profile?.shift_code };
  }), [dbSectionsList, sectionProfilesById]);

  // Slot editing is limited to sections whose persisted year and shift match
  // the verified calendar snapshot for this version. Name-only section rows
  // cannot establish that relationship and are intentionally excluded.
  const slotEditorAcademicYearId = Number(periodConfigs[0]?.academic_year_id);
  const slotEditorScopeVerified = historicalCalendarStatus === 'VERIFIED'
    && Number.isInteger(slotEditorAcademicYearId)
    && slotEditorAcademicYearId === selectedSectionCalendarScope.academicYearId
    && String(historicalCalendarShift || '').trim().toUpperCase() === selectedSectionCalendarScope.shiftCode;
  const slotEditorSections = useMemo(() => {
    const calendarShift = String(historicalCalendarShift || '').trim().toUpperCase();
    if (!slotEditorScopeVerified
      || !Number.isInteger(slotEditorAcademicYearId)
      || slotEditorAcademicYearId <= 0
      || !calendarShift) return [];
    return scheduleCohortSections.filter((section) =>
      Number(section.academic_year_id) === slotEditorAcademicYearId
      && String(section.shift_code || '').trim().toUpperCase() === calendarShift,
    );
  }, [historicalCalendarShift, scheduleCohortSections, slotEditorAcademicYearId, slotEditorScopeVerified]);

  // Year, branch, and cohort options stay scoped to this institution's loaded section records.
  const scheduleScopeOptions = useMemo(() => getScheduleScopeOptions(dbSectionsList), [dbSectionsList]);
  const scheduleCohortOptions = useMemo(() => getScheduleCohortOptions(scheduleCohortSections), [scheduleCohortSections]);

  // Read configured values from section metadata; missing values stay explicitly unassigned.
  const getSectionYearLevel = (s: any): string => {
    return getScheduleYearValue(s);
  };

  const getSectionBranch = (s: any): string => {
    return getScheduleBranchValue(s);
  };

  // Filtered & Sorted Sections List — 100% DB driven with strict cohort equality
  const filteredAndSortedSections = useMemo(() => {
    const rawList = dbSectionsList;

    const filtered = rawList.filter((s) => {
      const sName = typeof s === 'string' ? s : (s.name || s.section_name || String(s));
      const sYear = getSectionYearLevel(s);
      const sBranch = getSectionBranch(s);

      // Strict equality comparison for Academic Year filter (prevents "I" matching "II", "III", "IV")
      if (sectionYearFilter !== "ALL" && sYear !== sectionYearFilter) return false;

      // Branch filter matching
      if (sectionBranchFilter !== "ALL" && sBranch !== sectionBranchFilter) return false;

      // Filter by global gridSearchQuery across section name and branch
      if (gridSearchQuery && gridSearchQuery.trim()) {
        const q = gridSearchQuery.toLowerCase().trim();
        const matchesName = sName.toLowerCase().includes(q);
        const matchesBranch = sBranch.toLowerCase().includes(q);
        if (!matchesName && !matchesBranch) return false;
      }

      return true;
    });

    return filtered.sort((a, b) => {
      const nameA = typeof a === 'string' ? a : (a.name || a.section_name || String(a));
      const nameB = typeof b === 'string' ? b : (b.name || b.section_name || String(b));
      const yearA = getSectionYearLevel(a);
      const yearB = getSectionYearLevel(b);
      const rankA = getScheduleYearSortValue(yearA);
      const rankB = getScheduleYearSortValue(yearB);

      if (sectionSortBy === "NAME_ASC") return nameA.localeCompare(nameB, undefined, { numeric: true });
      if (sectionSortBy === "NAME_DESC") return nameB.localeCompare(nameA, undefined, { numeric: true });
      if (sectionSortBy === "YEAR_ASC") return (rankA - rankB) || nameA.localeCompare(nameB, undefined, { numeric: true });
      if (sectionSortBy === "YEAR_DESC") return (rankB - rankA) || nameA.localeCompare(nameB, undefined, { numeric: true });
      return 0;
    });
  }, [dbSectionsList, sectionYearFilter, sectionBranchFilter, sectionSortBy, gridSearchQuery]);

  // Active Section Year Filter handler that updates year filter AND auto-focuses the top section of that year
  const handleSelectYearFilter = (val: string) => {
    setSectionYearFilter(val);
    const newFiltered = dbSectionsList.filter((s) => {
      const sYear = getSectionYearLevel(s);
      if (val !== "ALL" && sYear !== val) return false;
      if (sectionBranchFilter !== "ALL") {
        if (getSectionBranch(s) !== sectionBranchFilter) return false;
      }
      return true;
    });
    if (newFiltered.length > 0) {
      const secNames = newFiltered.map((s) => typeof s === 'string' ? s : (s.name || s.section_name || String(s)));
      if (!secNames.includes(selectedSection)) {
        setSelectedSection(secNames[0]);
      }
    }
  };

  // Active Section Branch Filter handler that updates branch filter AND auto-focuses the top section of that branch
  const handleSelectBranchFilter = (val: string) => {
    setSectionBranchFilter(val);
    const newFiltered = dbSectionsList.filter((s) => {
      const sYear = getSectionYearLevel(s);
      if (sectionYearFilter !== "ALL" && sYear !== sectionYearFilter) return false;
      if (val !== "ALL" && getSectionBranch(s) !== val) return false;
      return true;
    });
    if (newFiltered.length > 0) {
      const secNames = newFiltered.map((s) => typeof s === 'string' ? s : (s.name || s.section_name || String(s)));
      if (!secNames.includes(selectedSection)) {
        setSelectedSection(secNames[0]);
      }
    }
  };

  // Sorting reorders selector options without changing the user's current section.
  const handleSelectSectionSortBy = (newSort: string) => setSectionSortBy(newSort);

  // Auto-sync selectedSection & compareSection if current selection is filtered out
  useEffect(() => {
    if (filteredAndSortedSections.length > 0) {
      const secNames = filteredAndSortedSections.map((s) => typeof s === 'string' ? s : (s.name || s.section_name || String(s)));
      if (!secNames.includes(selectedSection)) {
        setSelectedSection(secNames[0]);
      }
      if (!secNames.includes(compareSection)) {
        setCompareSection(secNames[Math.min(1, secNames.length - 1)]);
      }
    }
  }, [filteredAndSortedSections, selectedSection, compareSection]);

  useEffect(() => {
    if (sectionYearFilter !== "ALL" && !scheduleScopeOptions.years.some((option) => option.value === sectionYearFilter)) {
      setSectionYearFilter("ALL");
    }
    if (sectionBranchFilter !== "ALL" && !scheduleScopeOptions.branches.some((option) => option.value === sectionBranchFilter)) {
      setSectionBranchFilter("ALL");
    }
  }, [scheduleScopeOptions, sectionYearFilter, sectionBranchFilter]);



  // Fetch primary section slots (reuse allVersionSlots when already loaded for this version)
  useEffect(() => {
    if (!selectedVersionId || selectedVersionId <= 0) return;
    if (mode !== 'stack' && !selectedSection) return;
    let cancelled = false;

    if (mode === 'matrix' || mode === 'stack' || mode === 'compare') {
      if (allVersionSlots.length > 0) {
        if (mode === 'stack') {
          setEntries(mapRawSlotsToSlotEntries(allVersionSlots));
          setLoading(false);
          return;
        }
        const targetClean = selectedSection.replace(/[\s-]/g, '').toUpperCase();
        const sliced = allVersionSlots.filter((s: any) => {
          const sec = String(s.section || s.section_name || '').replace(/[\s-]/g, '').toUpperCase();
          return sec === targetClean;
        });
        if (sliced.length > 0) {
          setEntries(mapRawSlotsToSlotEntries(sliced));
          setLoading(false);
          return;
        }
      }

      setLoading(true);
      const targetSecName = mode === 'stack' ? 'ALL' : selectedSection;
      timetableApi.getTimetable(selectedVersionId, targetSecName)
        .then((res) => {
          if (cancelled) return;
          setMasterDataLoadFailures((current) => current.filter((resource) => resource !== 'selected section timetable'));
          const rawSlots = res.data.slots || res.data.entries || [];
          if (targetSecName === 'ALL') {
            setCohortAllSlots(rawSlots);
            setAllVersionSlots(rawSlots);
          }
          setEntries(mapRawSlotsToSlotEntries(rawSlots));
        })
        .catch((err) => {
          if (cancelled) return;
          console.error("Failed to load primary section slots:", err);
          setEntries([]);
          setMasterDataLoadFailures((current) => current.includes('selected section timetable')
            ? current : [...current, 'selected section timetable']);
        })
        .finally(() => { if (!cancelled) setLoading(false); });
    }
    return () => { cancelled = true; };
  }, [selectedSection, selectedVersionId, mode, allVersionSlots, masterDataRetryKey]);

  // Fetch comparison section slots when in compare mode (slice from allVersionSlots when available)
  useEffect(() => {
    if (!selectedVersionId || selectedVersionId <= 0) return;
    if (mode === 'compare' && compareSection) {
      let cancelled = false;
      if (allVersionSlots.length > 0) {
        const targetClean = compareSection.replace(/[\s-]/g, '').toUpperCase();
        const sliced = allVersionSlots.filter((s: any) => {
          const sec = String(s.section || s.section_name || '').replace(/[\s-]/g, '').toUpperCase();
          return sec === targetClean;
        });
        if (sliced.length > 0) {
          setCompareEntries(mapRawSlotsToSlotEntries(sliced));
          return;
        }
      }
      timetableApi.getTimetable(selectedVersionId, compareSection)
        .then((res) => {
          if (cancelled) return;
          setMasterDataLoadFailures((current) => current.filter((resource) => resource !== 'comparison timetable'));
          const rawSlots = res.data.slots || res.data.entries || [];
          setCompareEntries(mapRawSlotsToSlotEntries(rawSlots));
        })
        .catch((err) => {
          if (cancelled) return;
          console.error("Failed to load compare section slots:", err);
          setCompareEntries([]);
          setMasterDataLoadFailures((current) => current.includes('comparison timetable')
            ? current : [...current, 'comparison timetable']);
        });
      return () => { cancelled = true; };
    }
  }, [compareSection, selectedVersionId, mode, allVersionSlots, masterDataRetryKey]);

  // Fetch faculty timetable slots — pre-fetched on facultyId/versionId change regardless of mode
  // so data is ready instantly when user switches to faculty view
  useEffect(() => {
    if (!selectedVersionId || selectedVersionId <= 0) return;
    if (!selectedFacultyId) return;
    let cancelled = false;
    setLoadingFacultyTimetable(true);
    timetableApi.getFacultyTimetable(selectedFacultyId, selectedVersionId)
      .then((res) => {
        if (cancelled) return;
        setMasterDataLoadFailures((current) => current.filter((resource) => resource !== 'faculty timetable'));
        setFacultyTimetableData(res.data);
      })
      .catch((err) => {
        if (cancelled) return;
        console.error("Failed to load faculty timetable:", err);
        setFacultyTimetableData(null);
        setMasterDataLoadFailures((current) => current.includes('faculty timetable')
          ? current : [...current, 'faculty timetable']);
      })
      .finally(() => { if (!cancelled) setLoadingFacultyTimetable(false); });
    return () => { cancelled = true; };
  }, [selectedFacultyId, selectedVersionId, masterDataRetryKey]);

  const requestCascadeSuggestions = async (
    targetEntry: SlotEntry,
    desiredDay: string,
    desiredPeriod: number,
    reason: string
  ) => {
    const sourceSlots = allVersionSlots.length > 0 ? allVersionSlots : cohortAllSlots;
    if (!sourceSlots || sourceSlots.length === 0) return;

    const targetIndex = sourceSlots.findIndex((s: any) => String(s.id) === String(targetEntry.id));
    if (targetIndex < 0) return;

    try {
      const res = await timetableApi.suggestCascadeMoves({
        entries: sourceSlots,
        target_index: targetIndex,
        desired_day: desiredDay,
        desired_period: desiredPeriod,
        desired_room: targetEntry.roomCode || '',
        rooms: roomList,
        max_suggestions: 3,
        max_depth: 3,
      });
      const suggestions = res.data?.suggestions || [];
      if (suggestions.length > 0) {
        setCascadePrompt({ reason, suggestions });
      }
    } catch {
      // Best-effort suggestion; rollback already succeeded
    }
  };

  const applyCascadeSuggestion = async (suggestion: {
    moves: Array<{ section: string; subject: string; new_day: string; new_period: number; new_room: string }>;
  }) => {
    if (!suggestion.moves.length || applyingCascade) return;
    setApplyingCascade(true);
    try {
      const sourceSlots = allVersionSlots.length > 0 ? allVersionSlots : cohortAllSlots;
      for (const mv of suggestion.moves) {
        const matched = sourceSlots.find((s: any) => {
          const sec = String(s.section || s.section_name || '').trim().toUpperCase();
          const subj = String(s.subject_code || s.subject || '').trim().toUpperCase();
          return sec === mv.section.trim().toUpperCase() && subj.startsWith(mv.subject.trim().toUpperCase());
        });
        if (!matched) continue;
        const facNames = Array.isArray(matched.faculty)
          ? matched.faculty
          : Array.isArray(matched.faculty_names)
            ? matched.faculty_names
            : [];
        const res = await timetableApi.updateSlot({
          entry_id: matched.id,
          version_id: selectedVersionId,
          day: mv.new_day,
          period: mv.new_period,
          section_name: mv.section,
          subject_code: matched.subject_code || matched.subject || mv.subject,
          room_code: mv.new_room,
          faculty_names: facNames,
        });
        if (Number.isInteger(res?.data?.change_set_id)) {
          setNotificationChangeSet(res.data.change_set_id);
        }
      }
      const allRes = await timetableApi.getTimetable(selectedVersionId, 'ALL');
      const rawSlots = allRes.data.slots || allRes.data.entries || [];
      setAllVersionSlots(rawSlots);
      setCohortAllSlots(rawSlots);
      setCascadePrompt(null);
      toast.success("Cascade Repair Applied", `Applied ${suggestion.moves.length} coordinated move(s).`);
    } catch (err) {
      toast.error("Cascade Repair Failed", (err as any)?.response?.data?.detail || "Could not apply all cascade moves.");
    } finally {
      setApplyingCascade(false);
    }
  };

  // Drag-and-Drop Slot Swap Handler with Live Pre-Validation, Lab Span Sync & Optimistic Rollback
  const handleSlotSwap = async (draggedEntryId: string, targetDay: string, targetPeriod: number) => {
    const targetEntry = entries.find((e) => e.id === draggedEntryId);
    if (!targetEntry) return;

    const oldDay = targetEntry.day;
    const oldPeriod = targetEntry.period;

    // Detect 2-period lab companion (HC-08: never split a 2h lab across break/lunch)
    const isLab = targetEntry.subjectType === 'P' || targetEntry.subjectCode?.includes('(P)');
    const companionEntry = isLab
      ? entries.find(
        (e) =>
          e.id !== targetEntry.id &&
          e.day === oldDay &&
          e.period === oldPeriod + 1 &&
          e.subjectCode === targetEntry.subjectCode &&
          e.roomCode === targetEntry.roomCode
      )
      : undefined;

    if (companionEntry && ![1, 3, 4, 6, 7].includes(targetPeriod)) {
      toast.warning(
        "Invalid Lab Start Period",
        "2-period lab sessions can only start at Period 1, 3, 4, 6, or 7 without crossing break or lunch."
      );
      return;
    }

    // Optimistic Update
    setEntries((prevEntries) => {
      return prevEntries.map((e) => {
        if (e.id === draggedEntryId) {
          return { ...e, day: targetDay as any, period: targetPeriod };
        }
        if (companionEntry && e.id === companionEntry.id) {
          return { ...e, day: targetDay as any, period: targetPeriod + 1 };
        }
        return e;
      });
    });

    try {
      const facNames = targetEntry.facultyNames && targetEntry.facultyNames.length > 0
        ? targetEntry.facultyNames
        : (targetEntry.facultyName ? [targetEntry.facultyName] : []);

      // Live O(1) Pre-Validation Check
      const valRes = await timetableApi.validateSlotMove({
        entry_id: draggedEntryId,
        version_id: selectedVersionId,
        from_day: oldDay,
        from_period: oldPeriod,
        target_day: targetDay,
        target_period: targetPeriod,
        to_day: targetDay,
        to_period: targetPeriod,
        target_room_code: targetEntry.roomCode,
        room_code: targetEntry.roomCode,
        section_name: selectedSection,
        faculty_names: facNames,
      }).catch(() => null);

      if (!valRes || !valRes.data || valRes.data.is_valid === false) {
        // Rollback Optimistic Change on Conflict or unavailable validation
        const conflictReason = valRes?.data?.conflict_reason || 'Move validation service unavailable; change rolled back.';
        setEntries((prevEntries) =>
          prevEntries.map((e) => {
            if (e.id === draggedEntryId) {
              return { ...targetEntry, day: oldDay, period: oldPeriod, hasClash: true, clashReason: conflictReason };
            }
            if (companionEntry && e.id === companionEntry.id) {
              return { ...companionEntry, day: oldDay, period: oldPeriod + 1 };
            }
            return e;
          })
        );
        const reason = valRes?.data?.conflict_reason || conflictReason;
        toast.warning("Conflict Detected", `${reason}. Slot swap rolled back!`);
        requestCascadeSuggestions(targetEntry, targetDay, targetPeriod, reason);
        return;
      }

      // Persist Validated Slot Assignment to Backend with full metadata preserved
      const updateRes = await timetableApi.updateSlot({
        entry_id: draggedEntryId,
        version_id: selectedVersionId,
        day: targetDay,
        period: targetPeriod,
        section_name: selectedSection,
        subject_code: targetEntry.subjectCode,
        room_code: targetEntry.roomCode,
        faculty_names: facNames,
      });

      if (Number.isInteger(updateRes?.data?.change_set_id)) {
        setNotificationChangeSet(updateRes.data.change_set_id);
      }

      if (updateRes?.data && (updateRes.data.success === false || updateRes.data.status === "conflict")) {
        // Rollback Optimistic Change on Conflict
        setEntries((prevEntries) =>
          prevEntries.map((e) => {
            if (e.id === draggedEntryId) {
              return { ...targetEntry, day: oldDay, period: oldPeriod, hasClash: true, clashReason: updateRes.data.message };
            }
            if (companionEntry && e.id === companionEntry.id) {
              return { ...companionEntry, day: oldDay, period: oldPeriod + 1 };
            }
            return e;
          })
        );
        const reason = updateRes.data.message || "Conflict detected with another room or faculty";
        toast.warning("Cannot Move Slot", `${reason}. Changes rolled back!`);
        requestCascadeSuggestions(targetEntry, targetDay, targetPeriod, reason);
        return;
      }

      // Move 2nd period of lab pair if present
      if (companionEntry) {
        await timetableApi.updateSlot({
          entry_id: companionEntry.id,
          version_id: selectedVersionId,
          day: targetDay,
          period: targetPeriod + 1,
          section_name: selectedSection,
          subject_code: companionEntry.subjectCode,
          room_code: companionEntry.roomCode,
          faculty_names: facNames,
        });
      }

      setCascadePrompt(null);
      setLastSwapHistory({
        slotId: draggedEntryId,
        fromDay: oldDay,
        fromPeriod: oldPeriod,
        toDay: targetDay,
        toPeriod: targetPeriod
      });

      // Synchronize allVersionSlots in background to keep Inspector and Compare up-to-date
      timetableApi.getTimetable(selectedVersionId, 'ALL')
        .then((res) => {
          const rawSlots = res.data.slots || res.data.entries || (Array.isArray(res.data) ? res.data : []);
          setAllVersionSlots(rawSlots);
          setCohortAllSlots(rawSlots);
        })
        .catch((err) => {
          console.warn('Failed to refresh full timetable slots after move:', err);
          toast.warning('View Refresh Delayed', 'Slot move saved, but Inspector/Compare views could not refresh.');
        });

      toast.success(
        "Slot Moved",
        `Successfully moved ${targetEntry.subjectCode} to ${targetDay} Period ${targetPeriod}.`
      );
    } catch (err) {
      // Rollback on Network / Server Error
      setEntries((prevEntries) => {
        const idx = prevEntries.findIndex((e) => e.id === draggedEntryId);
        if (idx === -1) return prevEntries;
        const reverted = [...prevEntries];
        reverted[idx] = { ...targetEntry, day: oldDay, period: oldPeriod };
        return reverted;
      });
      toast.error(
        "Error Saving Slot Move",
        (err as any)?.response?.data?.detail || "Changes rolled back."
      );
    }
  };

  // Undo Last Swap (persists revert to backend)
  const handleUndoSwap = async () => {
    if (!lastSwapHistory) return;
    const swap = lastSwapHistory;
    const targetEntry = entries.find((e) => e.id === swap.slotId);
    if (!targetEntry) {
      setLastSwapHistory(null);
      return;
    }

    // Optimistic revert
    setEntries((prev) => {
      const idx = prev.findIndex((e) => e.id === swap.slotId);
      if (idx === -1) return prev;
      const updated = [...prev];
      updated[idx] = {
        ...updated[idx],
        day: swap.fromDay as any,
        period: swap.fromPeriod
      };
      return updated;
    });
    setLastSwapHistory(null);

    try {
      const facNames = targetEntry.facultyNames && targetEntry.facultyNames.length > 0
        ? targetEntry.facultyNames
        : (targetEntry.facultyName ? [targetEntry.facultyName] : []);

      const res = await timetableApi.updateSlot({
        entry_id: swap.slotId,
        version_id: selectedVersionId,
        day: swap.fromDay,
        period: swap.fromPeriod,
        section_name: targetEntry.sectionName || selectedSection,
        subject_code: targetEntry.subjectCode,
        room_code: targetEntry.roomCode,
        faculty_names: facNames,
      });

      if (res?.data && (res.data.success === false || res.data.status === "conflict")) {
        // Rollback if backend rejects revert
        setEntries((prev) => {
          const idx = prev.findIndex((e) => e.id === swap.slotId);
          if (idx === -1) return prev;
          const reverted = [...prev];
          reverted[idx] = { ...targetEntry, day: swap.toDay as any, period: swap.toPeriod };
          return reverted;
        });
        toast.warning("Cannot Revert Swap", res.data.message || "Backend rejected revert due to a conflict.");
        return;
      }

      if (Number.isInteger(res?.data?.change_set_id)) {
        setNotificationChangeSet(res.data.change_set_id);
      }

      timetableApi.getTimetable(selectedVersionId, 'ALL')
        .then((allRes) => {
          const rawSlots = allRes.data.slots || allRes.data.entries || (Array.isArray(allRes.data) ? allRes.data : []);
          setAllVersionSlots(rawSlots);
          setCohortAllSlots(rawSlots);
        })
        .catch((err) => {
          console.warn('Failed to refresh full timetable slots after undo:', err);
          toast.warning('View Refresh Delayed', 'Slot revert saved, but Inspector/Compare views could not refresh.');
        });

      toast.info(
        "Slot Move Reverted",
        `Reverted slot swap back to ${swap.fromDay} Period ${swap.fromPeriod}`
      );
    } catch (err) {
      setEntries((prev) => {
        const idx = prev.findIndex((e) => e.id === swap.slotId);
        if (idx === -1) return prev;
        const reverted = [...prev];
        reverted[idx] = { ...targetEntry, day: swap.toDay as any, period: swap.toPeriod };
        return reverted;
      });
      toast.error(
        "Failed to Revert Slot Move",
        (err as any)?.response?.data?.detail || "Could not persist undo to server."
      );
    }
  };

  // Free Slot & Room Inspector Calculation — computed eagerly whenever data or filters change
  // Previously gated behind isInspectorOpen which caused empty results on first open
  const freeRoomsAndFaculty = useMemo(() => {
    return computeFreeRoomsAndFaculty({
      allVersionSlots,
      cohortAllSlots,
      inspectDay,
      inspectPeriod,
      roomList,
      facultyList,
      inspectorSearchQuery,
      inspectorRoomTypeFilter,
    });
  }, [allVersionSlots, cohortAllSlots, inspectDay, inspectPeriod, roomList, facultyList, inspectorSearchQuery, inspectorRoomTypeFilter]);

  // Dynamic Map of Teaching Hours and Taught Branches per Faculty in the Selected Version
  const { facultyHoursMap, facultyBranchesMap } = useMemo(() => {
    const hoursMap = new Map<number, number>();
    const branchesMap = new Map<number, Set<string>>();
    const branchBySectionId = new Map<string, string>();
    const branchesBySectionName = new Map<string, Set<string>>();
    const normalizeSectionName = (value: unknown) => String(value ?? '').trim().toLocaleLowerCase();

    for (const section of dbSectionsList) {
      const branch = getSectionBranch(section);
      if (section.id !== null && section.id !== undefined) branchBySectionId.set(String(section.id), branch);
      const sectionName = normalizeSectionName(section.name || section.section_name);
      if (!sectionName) continue;
      const branches = branchesBySectionName.get(sectionName) || new Set<string>();
      branches.add(branch);
      branchesBySectionName.set(sectionName, branches);
    }

    const slots = allVersionSlots.length > 0 ? allVersionSlots : cohortAllSlots;
    for (const s of slots) {
      const fids: any[] = Array.isArray(s.faculty_ids)
        ? s.faculty_ids
        : s.faculty_id
          ? [s.faculty_id]
          : [];

      const sectionId = s.section_id ?? s.sectionId;
      const sectionName = normalizeSectionName(s.section || s.section_name || s.sectionName);
      const nameMatches = branchesBySectionName.get(sectionName);
      const sBranch = sectionId !== null && sectionId !== undefined && branchBySectionId.has(String(sectionId))
        ? branchBySectionId.get(String(sectionId))!
        : nameMatches?.size === 1
          ? [...nameMatches][0]
          : 'UNKNOWN';

      for (const fid of fids) {
        const numId = Number(fid);
        if (!isNaN(numId) && numId > 0) {
          hoursMap.set(numId, (hoursMap.get(numId) || 0) + 1);
          if (!branchesMap.has(numId)) {
            branchesMap.set(numId, new Set<string>());
          }
          branchesMap.get(numId)!.add(sBranch);
        }
      }
    }
    return { facultyHoursMap: hoursMap, facultyBranchesMap: branchesMap };
  }, [allVersionSlots, cohortAllSlots, dbSectionsList]);

  const facultyDepartmentOptions = useMemo(
    () => getScheduleFacultyDepartmentOptions(facultyList, dbSectionsList, departmentList, branchMasterList),
    [facultyList, dbSectionsList, departmentList, branchMasterList],
  );

  useEffect(() => {
    if (facultyDeptFilter !== 'ALL' && !facultyDepartmentOptions.some((option) => option.value === facultyDeptFilter)) {
      setFacultyDeptFilter('ALL');
    }
  }, [facultyDeptFilter, facultyDepartmentOptions]);

  // Auto-switch to an active faculty member on initial load if current selected faculty has 0 hours
  useEffect(() => {
    if (facultyList.length > 0 && facultyHoursMap.size > 0 && !urlFacultyId) {
      const currentHours = selectedFacultyId ? (facultyHoursMap.get(selectedFacultyId) || 0) : 0;
      if (currentHours === 0) {
        const activeFac = facultyList.find((f) => (facultyHoursMap.get(f.id) || 0) > 0);
        if (activeFac) {
          setSelectedFacultyId(activeFac.id);
        }
      }
    }
  }, [facultyHoursMap, facultyList]);

  // Sorted & Filtered Faculty List for Faculty Schedules View
  const processedFacultyList = useMemo(() => {
    let list = facultyList.map((f) => {
      const liveHours = facultyHoursMap.get(f.id);
      return {
        ...f,
        hours: liveHours !== undefined ? liveHours : (f.current_weekly_hours || 0),
      };
    });

    list = list.filter((f) => {
      // Search query across name, employee_id, designation, phone
      if (facultySearchQuery) {
        const q = facultySearchQuery.toLowerCase().trim();
        const matches =
          (f.name || "").toLowerCase().includes(q) ||
          (f.employee_id || "").toLowerCase().includes(q) ||
          (f.designation || "").toLowerCase().includes(q) ||
          (f.phone || "").toLowerCase().includes(q);
        if (!matches) return false;
      }
      // Cadre filter
      if (facultyCadreFilter !== "ALL") {
        const desig = (f.designation || "").toUpperCase();
        if (facultyCadreFilter === "PROF" && !desig.includes("PROFESSOR")) return false;
        if (facultyCadreFilter === "ASSOC" && !desig.includes("ASSOC")) return false;
        if (facultyCadreFilter === "ASST" && !desig.includes("ASST")) return false;
        if (facultyCadreFilter === "HOD_DEAN" && !desig.includes("HOD") && !desig.includes("DEAN") && !desig.includes("HEAD")) return false;
      }
      if (!matchesScheduleFacultyDepartmentFilter(
        f,
        facultyDeptFilter,
        facultyDepartmentOptions,
        facultyBranchesMap.get(f.id),
      )) return false;
      return true;
    });

    return list.sort((a, b) => {
      const nameOrder = a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' });
      if (facultySortBy === "NAME_ASC") return nameOrder;
      if (facultySortBy === "NAME_DESC") return -nameOrder;
      if (facultySortBy === "HOURS_DESC") return (b.hours - a.hours) || nameOrder;
      if (facultySortBy === "HOURS_ASC") return (a.hours - b.hours) || nameOrder;
      // Default: prioritize faculty with active teaching hours first, then alphabetical
      if (b.hours !== a.hours) return b.hours - a.hours;
      return nameOrder;
    });
  }, [facultyList, facultyHoursMap, facultyBranchesMap, facultySearchQuery, facultyCadreFilter, facultyDeptFilter, facultyDepartmentOptions, facultySortBy]);

  // Auto-sync selectedFacultyId if current selection is filtered out
  useEffect(() => {
    if (processedFacultyList.length > 0) {
      const exists = processedFacultyList.some((f) => f.id === selectedFacultyId);
      if (!exists) {
        setSelectedFacultyId(processedFacultyList[0].id);
      }
    }
  }, [processedFacultyList, selectedFacultyId]);

  // Sorting reorders faculty selector options without changing the selected instructor.
  const handleSelectFacultySortBy = (newSort: string) => setFacultySortBy(newSort);
  // Active entries filtered strictly to selectedSection with instant fallback to allVersionSlots
  const activeEntries = useMemo(() => {
    if (!selectedSection) return [];
    const targetClean = selectedSection.replace(/[\s-]/g, '').toUpperCase();

    // 1. If entries are loaded and match selectedSection
    const matchingEntries = entries.filter((e) => {
      const sec = String((e as any).section || e.sectionName || '').replace(/[\s-]/g, '').toUpperCase();
      return !sec || sec === targetClean;
    });
    if (matchingEntries.length > 0 && (mode !== 'stack' || matchingEntries.length < entries.length)) {
      return matchingEntries;
    }

    // 2. Instant slice from pre-fetched allVersionSlots
    if (allVersionSlots.length > 0) {
      const filtered = allVersionSlots.filter((s: any) => {
        const sec = String(s.section || s.section_name || '').replace(/[\s-]/g, '').toUpperCase();
        return sec === targetClean;
      });
      if (filtered.length > 0) return mapRawSlotsToSlotEntries(filtered);
    }
    return matchingEntries.length > 0 ? matchingEntries : entries;
  }, [entries, allVersionSlots, selectedSection, mode]);

  const activeCompareEntries = useMemo(() => {
    if (!compareSection) return [];
    const targetClean = compareSection.replace(/[\s-]/g, '').toUpperCase();

    const matching = compareEntries.filter((e) => {
      const sec = String((e as any).section || e.sectionName || '').replace(/[\s-]/g, '').toUpperCase();
      return !sec || sec === targetClean;
    });
    if (matching.length > 0) return matching;

    if (allVersionSlots.length > 0) {
      const filtered = allVersionSlots.filter((s: any) => {
        const sec = String(s.section || s.section_name || '').replace(/[\s-]/g, '').toUpperCase();
        return sec === targetClean;
      });
      if (filtered.length > 0) return mapRawSlotsToSlotEntries(filtered);
    }
    return compareEntries;
  }, [compareEntries, allVersionSlots, compareSection]);

  // Comparative Intelligence between selectedSection and compareSection
  const comparisonCalendarDomain = useMemo(() => {
    const calendarRows = periodConfigs.length > 0 ? periodConfigs : configuredTimeSlots;
    const scopedRows = calendarRows.filter((row: any) => !row.shift_id || !selectedSectionCalendarScope.shiftCode
      || String(row.shift_id || row.shift_code).toUpperCase() === selectedSectionCalendarScope.shiftCode);
    const dayPeriods: Record<string, number[]> = {};
    for (const row of scopedRows as any[]) {
      const day = String(row.day || "").toUpperCase();
      const period = Number(row.period);
      if (!day || !Number.isInteger(period) || period <= 0 || row.is_blocked) continue;
      dayPeriods[day] ||= [];
      if (!dayPeriods[day].includes(period)) dayPeriods[day].push(period);
    }
    for (const entry of [...activeEntries, ...activeCompareEntries]) {
      const day = entry.day.toUpperCase();
      dayPeriods[day] ||= [];
      if (!dayPeriods[day].includes(entry.period)) dayPeriods[day].push(entry.period);
    }
    return {
      days: Array.from(new Set([
        ...scopedRows.map((row: any) => String(row.day || "").toUpperCase()).filter(Boolean),
        ...activeEntries.map((entry) => entry.day.toUpperCase()),
        ...activeCompareEntries.map((entry) => entry.day.toUpperCase()),
      ])),
      periods: Array.from(new Set([
        ...scopedRows.map((row: any) => Number(row.period)).filter((period: number) => Number.isInteger(period) && period > 0),
        ...activeEntries.map((entry) => entry.period),
        ...activeCompareEntries.map((entry) => entry.period),
      ])),
      dayPeriods,
    };
  }, [periodConfigs, configuredTimeSlots, selectedSectionCalendarScope.shiftCode, activeEntries, activeCompareEntries]);

  const comparisonInsights = useMemo(() => {
    if (mode !== 'compare') return null;
    return computeComparisonInsights(activeEntries, activeCompareEntries, comparisonCalendarDomain);
  }, [mode, activeEntries, activeCompareEntries, comparisonCalendarDomain]);

  // Interactive Cell Click & Slot Editor Handlers
  const handleCellClick = (slot: SlotEntry) => {
    setEditingSlot(slot);
    setIsSlotEditorOpen(true);
  };

  const handleSaveSlotModal = async (updatedData: any) => {
    try {
      const res = await timetableApi.updateSlot(updatedData);
      if (res?.data && (res.data.success === false || res.data.status === "conflict")) {
        toast.warning(
          "Conflict Detected",
          res.data.message || "Failed to update slot due to room or faculty conflict"
        );
        return;
      }
      if (Number.isInteger(res?.data?.change_set_id)) {
        setNotificationChangeSet(res.data.change_set_id);
      }
      toast.success(
        "Slot Updated",
        `Updated slot for ${updatedData.section_name} on ${updatedData.day} Period ${updatedData.period}`
      );

      // Refresh slots for current section
      const targetSecName = mode === 'stack' ? 'ALL' : selectedSection;
      const refRes = await timetableApi.getTimetable(selectedVersionId, targetSecName);
      const rawSlots = refRes.data.slots || refRes.data.entries || [];
      if (targetSecName === 'ALL') {
        setCohortAllSlots(rawSlots);
      }
      setEntries(mapRawSlotsToSlotEntries(rawSlots));

      // Refresh global version slots for Inspector
      timetableApi.getTimetable(selectedVersionId, 'ALL')
        .then((allRes) => {
          const allRaw = allRes.data.slots || allRes.data.entries || (Array.isArray(allRes.data) ? allRes.data : []);
          setAllVersionSlots(allRaw);
          setCohortAllSlots(allRaw);
        })
        .catch((err) => {
          console.warn('Failed to refresh full timetable slots after edit:', err);
          toast.warning('View Refresh Delayed', 'Slot edit saved, but Inspector/Compare views could not refresh.');
        });
    } catch (err) {
      console.error("Failed to update slot:", err);
      toast.error(
        "Failed to Update Slot",
        (err as any)?.response?.data?.detail || "Network/Server Error"
      );
    }
  };

  const handleDeleteSlotModal = async (entryId: string) => {
    const deletedEntry = entries.find((e) => e.id === entryId);
    const isLab = deletedEntry && (deletedEntry.subjectType === 'P' || deletedEntry.subjectCode?.includes('(P)'));
    const companionEntry = isLab
      ? entries.find(
        (e) =>
          e.id !== entryId &&
          e.day === deletedEntry.day &&
          e.period === deletedEntry.period + 1 &&
          e.subjectCode === deletedEntry.subjectCode &&
          e.roomCode === deletedEntry.roomCode
      )
      : undefined;

    try {
      if (entryId && !entryId.startsWith("slot_") && !isNaN(Number(entryId))) {
        await timetableApi.deleteSlot(Number(entryId), selectedVersionId);
      }
      if (companionEntry && !companionEntry.id.startsWith("slot_") && !isNaN(Number(companionEntry.id))) {
        await timetableApi.deleteSlot(Number(companionEntry.id), selectedVersionId);
      }
    } catch (err) {
      console.error("Failed to delete slot from backend:", err);
      toast.error(
        "Failed to Clear Slot",
        (err as any)?.response?.data?.detail || "Could not delete slot on server."
      );
      return;
    }
    const removedIds = new Set([String(entryId), ...(companionEntry ? [String(companionEntry.id)] : [])]);
    setEntries(prev => prev.filter(e => !removedIds.has(String(e.id))));
    setCohortAllSlots(prev => prev.filter(e => !removedIds.has(String(e.id))));
    setAllVersionSlots(prev => prev.filter((e: any) => !removedIds.has(String(e.id))));
    toast.info("Slot Cleared", companionEntry ? "2-period lab assignment has been cleared." : "Slot assignment has been cleared.");
  };

  // Active faculty object & entries fallback calculation
  const activeFacultyObject = useMemo(() => {
    return facultyList.find(f => f.id === selectedFacultyId) || processedFacultyList[0] || null;
  }, [facultyList, processedFacultyList, selectedFacultyId]);

  const facultyGridEntries = useMemo((): SlotEntry[] => {
    const slotsSource = allVersionSlots.length > 0 ? allVersionSlots : cohortAllSlots;
    return getFacultyGridEntries(facultyTimetableData, activeFacultyObject, slotsSource);
  }, [facultyTimetableData, cohortAllSlots, allVersionSlots, activeFacultyObject]);

  // Export iCal (.ics) Calendar Feed
  const handleExportICalFeed = () => {
    exportICalFeed(entries, selectedSection);
  };

  const handleDownloadSinglePdf = async () => {
    setDownloadingPdf(true);
    try {
      let res;
      try {
        res = await timetableApi.exportSingleSectionPdf(selectedSection, selectedVersionId);
      } catch {
        res = await timetableApi.exportSectionPdfs(selectedVersionId);
      }
      const url = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `Timetable_${selectedSection}.pdf`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      console.error('Download PDF error:', err);
      toast.error('PDF Download Failed', 'Could not export the section timetable PDF.');
    } finally {
      setDownloadingPdf(false);
    }
  };

  const handleDownloadFacultyPdf = async () => {
    if (!selectedFacultyId) return;
    setDownloadingPdf(true);
    try {
      const res = await timetableApi.exportSingleFacultyPdf(selectedFacultyId, selectedVersionId);
      const facObj = facultyList.find(f => f.id === selectedFacultyId);
      const fnameClean = facObj?.name.replace(/[^a-zA-Z0-9]/g, '_') || `Faculty_${selectedFacultyId}`;
      const url = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `Timetable_V${selectedVersionId}_Schedule_${fnameClean}.pdf`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      console.error('Failed to download faculty PDF', err);
      toast.error('PDF Download Failed', 'Could not export the faculty timetable PDF.');
    } finally {
      setDownloadingPdf(false);
    }
  };

  // Cohort→Sections map built dynamically from DB sections list — no hardcoded section names
  const cohortSectionsMap = useMemo(() => {
    const map: Record<string, string[]> = {};
    scheduleCohortSections.forEach((s: any) => {
      const key = getScheduleCohortKey(s);
      if (!map[key]) map[key] = [];
      const name = s.name || s.section_name || '';
      if (name) map[key].push(name);
    });
    return map;
  }, [scheduleCohortSections]);

  const stackSections = cohortSectionsMap[selectedCohort] || [];

  const selectedSectionCohortKey = useMemo(() => {
    const section = dbSectionsList.find((item) => (item.name || item.section_name) === selectedSection);
    const profile = section?.id !== null && section?.id !== undefined
      ? sectionProfilesById.get(String(section.id))
      : undefined;
    return section ? getScheduleCohortKey({ ...section, shift_code: profile?.shift_code }) : '';
  }, [dbSectionsList, sectionProfilesById, selectedSection]);

  useEffect(() => {
    const available = scheduleCohortOptions.map((option) => option.value);
    if (!available.includes(selectedCohort)) {
      setSelectedCohort(available.includes(selectedSectionCohortKey) ? selectedSectionCohortKey : available[0] || '');
    }
  }, [scheduleCohortOptions, selectedCohort, selectedSectionCohortKey]);

  return (
    <div className="space-y-2 w-full max-w-full pb-4">

      {(notificationChangeSet !== null || notificationOutcomeUnknown || notificationStatusUnavailable) && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card px-4 py-3 text-card-foreground shadow-sm" role="status">
          <div>
            {notificationStatusUnavailable ? (
              <>
                <p className="text-sm font-semibold">Notification status unavailable</p>
                <p className="text-xs text-muted-foreground">The saved change status could not be verified. Do not dispatch until status can be checked.</p>
              </>
            ) : notificationOutcomeUnknown ? (
              <>
                <p className="text-sm font-semibold">Notification delivery outcome unknown</p>
                <p className="text-xs text-muted-foreground">A dispatch is marked as processing, but delivery is not confirmed. Do not resend until the provider outcome is reconciled.</p>
              </>
            ) : (
              <>
                <p className="text-sm font-semibold">Timetable change saved</p>
                <p className="text-xs text-muted-foreground">Send the updated section schedule and the revised personal schedules for affected faculty.</p>
              </>
            )}
          </div>
          {resolveTimetableChangeSetState({ change_set_id: notificationChangeSet, outcome_unknown: notificationOutcomeUnknown, status_unavailable: notificationStatusUnavailable }).canDispatch && (
            <div className="flex items-center gap-2">
              <button type="button" onClick={sendChangedTimetables} disabled={sendingTimetableNotice} className="inline-flex items-center gap-2 rounded-lg bg-primary px-3 py-2 text-sm font-semibold text-primary-foreground hover:bg-primary-hover disabled:opacity-50">
                {sendingTimetableNotice ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
                {sendingTimetableNotice ? "Sending…" : "Send notification"}
              </button>
            </div>
          )}
        </div>
      )}

      {cascadePrompt && cascadePrompt.suggestions.length > 0 && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-foreground shadow-sm space-y-2" role="region" aria-label="Cascade repair suggestions">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Wand2 className="h-4 w-4 text-amber-600 dark:text-amber-400 shrink-0" />
              <p className="text-xs sm:text-sm font-bold">
                Cascade Repair Available ({cascadePrompt.reason})
              </p>
            </div>
            <button
              type="button"
              onClick={() => setCascadePrompt(null)}
              aria-label="Dismiss cascade suggestions"
              className="text-xs font-bold text-muted-foreground hover:text-foreground px-1.5 py-0.5 rounded"
            >
              ✕
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            {cascadePrompt.suggestions.map((sug) => (
              <div key={sug.rank} className="flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-1.5 text-xs">
                <span className="font-semibold">
                  Option #{sug.rank} ({sug.moved_count} move{sug.moved_count === 1 ? '' : 's'}):{' '}
                  {sug.moves.map((m) => `${m.section} ${m.subject} → ${m.new_day} P${m.new_period}${m.new_room ? ` (${m.new_room})` : ''}`).join(', ')}
                </span>
                <button
                  type="button"
                  disabled={applyingCascade}
                  onClick={() => applyCascadeSuggestion(sug)}
                  className="inline-flex items-center gap-1 rounded-md bg-primary px-2.5 py-1 text-[11px] font-bold text-primary-foreground hover:bg-primary-hover disabled:opacity-50 cursor-pointer shrink-0"
                >
                  {applyingCascade ? <Loader2 className="h-3 w-3 animate-spin" /> : <CheckCircle2 className="h-3 w-3" />}
                  Apply
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Floating Undo Action Pill */}
      {lastSwapHistory && (
        <div className="fixed bottom-6 right-6 z-50 flex items-center gap-3 bg-card text-foreground px-4 py-2.5 rounded-2xl shadow-xl border border-border backdrop-blur-md animate-in slide-in-from-bottom-4 duration-200">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-primary" />
            <span className="text-xs font-semibold">Slot moved</span>
          </div>
          <button
            onClick={handleUndoSwap}
            className="px-2.5 py-1 bg-primary hover:bg-primary-hover text-primary-foreground rounded-xl text-xs font-bold flex items-center gap-1.5 shadow-2xs transition-colors cursor-pointer"
          >
            <Undo2 className="w-3.5 h-3.5" /> Undo
          </button>
          <button
            onClick={() => setLastSwapHistory(null)}
            aria-label="Dismiss Undo"
            className="text-muted-foreground hover:text-foreground p-1 text-xs font-bold rounded-lg transition-colors cursor-pointer"
          >
            ✕
          </button>
        </div>
      )}

      <ScheduleToolbar
        mode={mode}
        setMode={setMode}
        versions={versions}
        selectedVersionId={selectedVersionId}
        setSelectedVersionId={setSelectedVersionId}
        onExportICal={handleExportICalFeed}
        sectionYearFilter={sectionYearFilter}
        setSectionYearFilter={handleSelectYearFilter}
        sectionBranchFilter={sectionBranchFilter}
        setSectionBranchFilter={handleSelectBranchFilter}
        sectionSortBy={sectionSortBy}
        setSectionSortBy={handleSelectSectionSortBy}
        selectedSection={selectedSection}
        setSelectedSection={setSelectedSection}
        compareSection={compareSection}
        setCompareSection={setCompareSection}
        filteredAndSortedSections={filteredAndSortedSections}
        gridSearchQuery={gridSearchQuery}
        setGridSearchQuery={setGridSearchQuery}
        isSidePanelCollapsed={isSidePanelCollapsed}
        setIsSidePanelCollapsed={setIsSidePanelCollapsed}
        facultyCadreFilter={facultyCadreFilter}
        setFacultyCadreFilter={setFacultyCadreFilter}
        facultyDeptFilter={facultyDeptFilter}
        setFacultyDeptFilter={setFacultyDeptFilter}
        facultySortBy={facultySortBy}
        setFacultySortBy={handleSelectFacultySortBy}
        selectedFacultyId={selectedFacultyId}
        setSelectedFacultyId={setSelectedFacultyId}
        processedFacultyList={processedFacultyList}
      />

      <ScheduleDataLoadNotice
        resources={masterDataLoadFailures}
        onRetry={() => setMasterDataRetryKey((current) => current + 1)}
      />

      {(urlAction === "solve" || solverState.runId !== null) && (
        <SolverProgress
          state={solverState}
          onRunSolver={startSolver}
          onCancel={cancelSolver}
          onRetry={retrySolver}
          onReconnect={reconnectSolver}
        />
      )}

      {/* MODE 1: SINGLE SECTION MATRIX GRID — FULL 100% WIDTH */}
      {mode === 'matrix' && (
        <div className="space-y-1.5 w-full">


          {/* Full-Width Master Timetable Matrix */}
          <div className="w-full">
            {historicalCalendarStatus !== 'LOADING' && historicalCalendarStatus !== 'VERIFIED' && (
              <p role="status" className="mb-2 rounded-lg border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs text-muted-foreground">
                This version has no verifiable saved calendar for the selected shift. The grid shows this version’s entries without claiming current break or period times are historical.
              </p>
            )}
            {loading && activeEntries.length === 0 ? (
              <div className="w-full h-80 rounded-3xl border border-border bg-card flex flex-col items-center justify-center text-muted-foreground gap-2">
                <Loader2 className="w-8 h-8 animate-spin text-primary" />
                <p className="text-xs font-semibold">Loading {selectedSection} Schedule...</p>
              </div>
            ) : (
              <TimetableGrid
                sectionName={selectedSection}
                entries={activeEntries}
                onSlotSwap={handleSlotSwap}
                onCellClick={handleCellClick}
                showDownloadBtn={true}
                onDownloadPdf={handleDownloadSinglePdf}
                isFullWidth={true}
                hideHeader={false}
                versions={versions}
                selectedVersionId={selectedVersionId}
                onSelectVersionId={setSelectedVersionId}
                sectionYearFilter={sectionYearFilter}
                onSelectYearFilter={handleSelectYearFilter}
                sectionBranchFilter={sectionBranchFilter}
                onSelectBranchFilter={handleSelectBranchFilter}
                yearFilterOptions={scheduleScopeOptions.years}
                branchFilterOptions={scheduleScopeOptions.branches}
                sectionSortBy={sectionSortBy}
                onSelectSortBy={handleSelectSectionSortBy}
                selectedSection={selectedSection}
                onSelectSection={setSelectedSection}
                filteredAndSortedSections={filteredAndSortedSections}
                searchQuery={gridSearchQuery}
                onSearchQueryChange={setGridSearchQuery}
                onOpenInspector={() => setMode('inspector')}
                onExportICal={handleExportICalFeed}
                subjectList={subjectList}
                timeSlots={configuredTimeSlots}
                periodConfigs={periodConfigs}
                shiftId={historicalCalendarShift}
              />
            )}
          </div>
        </div>
      )}

      {/* MODE 2: COHORT COMPARISON SUITE */}
      {mode === 'compare' && (
        <CompareView
          selectedSection={selectedSection}
          setSelectedSection={setSelectedSection}
          compareSection={compareSection}
          setCompareSection={setCompareSection}
          entries={activeEntries}
          compareEntries={activeCompareEntries}
          comparisonInsights={comparisonInsights}
          onCellClick={handleCellClick}
          versions={versions}
          selectedVersionId={selectedVersionId}
          onSelectVersionId={setSelectedVersionId}
          sectionYearFilter={sectionYearFilter}
          onSelectYearFilter={handleSelectYearFilter}
          sectionBranchFilter={sectionBranchFilter}
          onSelectBranchFilter={handleSelectBranchFilter}
          yearFilterOptions={scheduleScopeOptions.years}
          branchFilterOptions={scheduleScopeOptions.branches}
          sectionSortBy={sectionSortBy}
          onSelectSortBy={handleSelectSectionSortBy}
          filteredAndSortedSections={filteredAndSortedSections}
          searchQuery={gridSearchQuery}
          setSearchQuery={setGridSearchQuery}
          onOpenInspector={() => setMode('inspector')}
          onExportICal={handleExportICalFeed}
          onDownloadPdf={handleDownloadSinglePdf}
          onPrint={() => window.print()}
          subjectList={subjectList}
        />
      )}

      {/* MODE 3: VERTICAL STACK VIEW */}
      {mode === 'stack' && (
        <StackScheduleView
          selectedCohort={selectedCohort}
          setSelectedCohort={setSelectedCohort}
          stackSections={stackSections}
          entries={entries}
          onCellClick={handleCellClick}
          availableCohorts={scheduleCohortOptions}
          sectionRecords={scheduleCohortSections}
          yearFilterOptions={scheduleScopeOptions.years}
          branchFilterOptions={scheduleScopeOptions.branches}
          initialSearch={urlSearch || undefined}
          subjectList={subjectList}
          timeSlots={configuredTimeSlots}
          periodConfigs={periodConfigs}
        />
      )}

      {/* MODE 4: FACULTY SCHEDULES */}
      {mode === 'faculty' && (
        <FacultyScheduleView
          facultyList={facultyList}
          processedFacultyList={processedFacultyList}
          selectedFacultyId={selectedFacultyId}
          setSelectedFacultyId={setSelectedFacultyId}
          facultySearchQuery={facultySearchQuery}
          setFacultySearchQuery={setFacultySearchQuery}
          facultySortBy={facultySortBy}
          setFacultySortBy={handleSelectFacultySortBy}
          facultyCadreFilter={facultyCadreFilter}
          setFacultyCadreFilter={setFacultyCadreFilter}
          facultyDeptFilter={facultyDeptFilter}
          setFacultyDeptFilter={setFacultyDeptFilter}
          facultyDepartmentOptions={facultyDepartmentOptions}
          activeFacultyObject={activeFacultyObject}
          facultyGridEntries={facultyGridEntries}
          downloadingPdf={downloadingPdf}
          onDownloadPdf={handleDownloadFacultyPdf}
          onCellClick={handleCellClick}
          versions={versions}
          selectedVersionId={selectedVersionId}
          onSelectVersionId={setSelectedVersionId}
          onOpenInspector={() => setMode('inspector')}
          onExportICal={handleExportICalFeed}
          subjectList={subjectList}
          timeSlots={configuredTimeSlots}
          periodConfigs={periodConfigs}
        />
      )}

      {/* MODE 5: FREE VENUES & RESOURCES INSPECTOR */}
      {mode === 'inspector' && (
        <VenueInspectorView
          allVersionSlots={allVersionSlots}
          cohortAllSlots={cohortAllSlots}
          roomList={roomList}
          facultyList={facultyList}
          subjectList={subjectList}
          timeSlots={configuredTimeSlots}
          periodConfigs={periodConfigs}
          versions={versions}
          selectedVersionId={selectedVersionId}
          onSelectVersionId={setSelectedVersionId}
          initialRoomCode={urlRoomCode || undefined}
          inspectDay={inspectDay}
          setInspectDay={setInspectDay}
          inspectPeriod={inspectPeriod}
          setInspectPeriod={setInspectPeriod}
          searchQuery={inspectorSearchQuery}
          setSearchQuery={setInspectorSearchQuery}
          sortBy={inspectorSortBy}
          setSortBy={setInspectorSortBy}
          onCellClick={handleCellClick}
          onSelectFaculty={(facId) => {
            setSelectedFacultyId(facId);
            setMode('faculty');
          }}
          calendarDays={(() => {
            const source = Array.isArray(periodConfigs) && periodConfigs.length > 0
              ? periodConfigs.filter((s: any) => !s?.is_blocked)
              : Array.isArray(configuredTimeSlots) && configuredTimeSlots.length > 0
                ? configuredTimeSlots.filter((s: any) => !s?.is_blocked)
                : [];
            return Array.from(new Set(source.map((s: any) => String(s?.day || '').trim().toUpperCase()).filter(Boolean)));
          })()}
          calendarPeriods={(() => {
            const source = Array.isArray(periodConfigs) && periodConfigs.length > 0
              ? periodConfigs.filter((s: any) => !s?.is_blocked)
              : Array.isArray(configuredTimeSlots) && configuredTimeSlots.length > 0
                ? configuredTimeSlots.filter((s: any) => !s?.is_blocked)
                : [];
            return Array.from(new Set(source.map((s: any) => Number(s?.period)).filter((p: number) => Number.isFinite(p) && p > 0))).sort((a: number, b: number) => a - b);
          })()}
          bookableCoordinates={(() => {
            const raw = Array.isArray(periodConfigs) && periodConfigs.length > 0
              ? periodConfigs
              : Array.isArray(configuredTimeSlots) && configuredTimeSlots.length > 0
                ? configuredTimeSlots
                : null;
            if (!raw) return undefined;
            const source = raw.filter((s: any) => !s?.is_blocked);
            return Array.from(
              new Map(
                source
                  .map((s: any) => ({
                    day: String(s?.day || '').trim().toUpperCase(),
                    period: Number(s?.period),
                    shift_code: String(s?.shift_code || s?.shift_id || '').trim().toUpperCase() || null,
                  }))
                  .filter((c: { day: string; period: number; shift_code: string | null }) => Boolean(c.day) && Number.isFinite(c.period) && c.period > 0)
                  .map((c: { day: string; period: number; shift_code: string | null }) => [`${c.shift_code || ''}|${c.day}-${c.period}`, c])
              ).values()
            );
          })()}
        />
      )}

      {/* SLIDE-OVER FREE VENUE INSPECTOR DRAWER */}
      <FreeVenueInspector
        isOpen={isInspectorOpen}
        onClose={() => setIsInspectorOpen(false)}
        inspectDay={inspectDay}
        setInspectDay={setInspectDay}
        inspectPeriod={inspectPeriod}
        setInspectPeriod={setInspectPeriod}
        inspectorSearchQuery={inspectorSearchQuery}
        setInspectorSearchQuery={setInspectorSearchQuery}
        inspectorRoomTypeFilter={inspectorRoomTypeFilter}
        setInspectorRoomTypeFilter={setInspectorRoomTypeFilter}
        vacantRooms={freeRoomsAndFaculty.vacantRooms}
        availableFaculty={freeRoomsAndFaculty.availableFaculty}
        occupiedRoomsCount={freeRoomsAndFaculty.occupiedRoomsCount}
      />

      {/* INTERACTIVE SLOT EDITOR MODAL */}
      <SlotEditorModal
        isOpen={isSlotEditorOpen}
        onClose={() => setIsSlotEditorOpen(false)}
        slot={editingSlot}
        versionId={selectedVersionId}
        calendarState={historicalCalendarStatus === 'LOADING' ? 'loading' : slotEditorScopeVerified ? 'verified' : 'unavailable'}
        calendarShiftCode={historicalCalendarShift}
        calendarAcademicYearId={slotEditorAcademicYearId}
        calendarCoordinates={periodConfigs}
        sectionsList={slotEditorSections}
        facultyList={facultyList}
        roomList={roomList}
        subjectList={subjectList}
        cohortAllSlots={allVersionSlots.length > 0 ? allVersionSlots : cohortAllSlots}
        onSaveSlot={handleSaveSlotModal}
        onDeleteSlot={handleDeleteSlotModal}
      />

    </div>
  );
}
