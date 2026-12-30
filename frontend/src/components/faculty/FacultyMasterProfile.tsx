"use client";

import { confirmMasterDeletion } from '@/lib/master-delete-review';
import { useDirtyForm } from "@/hooks/useDirtyForm";
import { formatApiError } from "@/lib/api-errors";
import React, { useState, useEffect, useMemo, useCallback, useRef } from "react";
import {
  Users,
  Search,
  Plus,
  Edit,
  List,
  Download,
  ChevronRight,
  ChevronLeft,
  LayoutGrid,
} from "lucide-react";
import { downloadCsv } from '@/lib/csv-export';
import { AcademicYearMaster, CalendarShiftMaster, Faculty, FacultyCreateRequest, FacultyScheduleEntry, Subject, Section } from "@/lib/types";
import { timetableApi } from "@/lib/api";
import { AUTH_STATE_EVENT } from '@/lib/auth';
import { getActiveInstitutionMeta, institutionsApi } from '@/lib/institutionsApi';
import { getSavedEnum, getSavedPositiveInt, getSavedState, saveState } from '@/lib/persistence';
import { buildFacultyAvailabilityGrid, FacultyAvailabilityGrid } from './facultyAvailabilityGrid';
import { facultyAvailabilityScopeKey, GLOBAL_FACULTY_AVAILABILITY_SCOPE } from './facultyAvailabilityScope';
import { FacultyDetailModal } from "./FacultyDetailModal";
import { FacultyEditModal, facultyCadreLabel, type FacultyFormData } from "./FacultyEditModal";
import type { FacultyAvailabilityValue } from './facultyAvailabilityScope';

interface FacultyMasterProfileProps {
  facultyList: Faculty[];
  subjectList?: Subject[];
  sectionList?: Section[];
  initialSearch?: string;
  initialFacultyId?: number | null;
  activeVersionId?: number | string;
  activeVersionLabel?: string;
  loading?: boolean;
  loadError?: string | null;
  onRetryLoad?: () => void;
  onAddFaculty?: (newFac: FacultyCreateRequest) => Promise<void>;
  onUpdateFaculty?: (id: number, updatedFac: Partial<Faculty>) => Promise<void>;
  onDeleteFaculty?: (id: number) => Promise<void>;
}

const createDefaultAvailability = (): FacultyAvailabilityValue => ({});

interface FacultyAvailabilityScopeOption {
  id: string;
  label: string;
  academicYearId: number;
  shiftCode: string;
}

export const FacultyMasterProfile: React.FC<FacultyMasterProfileProps> = ({
  facultyList,
  initialSearch = "",
  initialFacultyId = null,
  activeVersionId,
  activeVersionLabel,
  loading = false,
  loadError = null,
  onRetryLoad,
  onAddFaculty,
  onUpdateFaculty,
  onDeleteFaculty
}) => {

  const [availabilityPeriodsByDay, setAvailabilityPeriodsByDay] = useState<FacultyAvailabilityGrid | null>(null);
  const [availabilityGridStatus, setAvailabilityGridStatus] = useState<'loading' | 'ready' | 'unavailable'>('loading');
  const [availabilityGridError, setAvailabilityGridError] = useState<string | null>(null);
  const [availabilityCatalogError, setAvailabilityCatalogError] = useState<string | null>(null);
  const [availabilityScopeOptions, setAvailabilityScopeOptions] = useState<FacultyAvailabilityScopeOption[]>([]);
  const [availabilityScopeId, setAvailabilityScopeId] = useState(GLOBAL_FACULTY_AVAILABILITY_SCOPE);
  const [globalAvailabilityGrid, setGlobalAvailabilityGrid] = useState<FacultyAvailabilityGrid | null>(null);
  const [availabilityReloadNonce, setAvailabilityReloadNonce] = useState(0);

  useEffect(() => {
    let active = true;
    const loadAvailabilityConfiguration = async () => {
      setAvailabilityGridStatus('loading');
      setAvailabilityGridError(null);
      setAvailabilityCatalogError(null);
      const [periodConfigResult, legacySlotsResult, yearsResult] = await Promise.allSettled([
        timetableApi.getPeriodConfigs(),
        timetableApi.getConfiguredTimeSlots(),
        timetableApi.getAcademicYears(),
      ]);
      const periodConfigs = periodConfigResult.status === 'fulfilled' && Array.isArray(periodConfigResult.value.data)
        ? periodConfigResult.value.data
        : [];
      const legacySlots = legacySlotsResult.status === 'fulfilled' && Array.isArray(legacySlotsResult.value.data)
        ? legacySlotsResult.value.data
        : [];
      let globalGrid = buildFacultyAvailabilityGrid(periodConfigs, legacySlots);
      if (!globalGrid) {
        const activeInstitution = getActiveInstitutionMeta();
        if (activeInstitution?.id) {
          try {
            const institutionResponse = await institutionsApi.get(activeInstitution.id);
            const institution = institutionResponse.data;
            globalGrid = buildFacultyAvailabilityGrid([], [], {
              working_days: institution.working_days,
              daily_periods: institution.daily_periods,
            });
          } catch {
            // Current server configuration must be fetched before a local
            // institution summary is trusted as the editor's calendar.
          }
        }
      }
      const years: AcademicYearMaster[] = yearsResult.status === 'fulfilled' && Array.isArray(yearsResult.value.data)
        ? yearsResult.value.data
        : [];
      const shiftResults = await Promise.allSettled(years.map((year) => timetableApi.getCalendarShifts(year.id)));
      if (!active) return;
      const options: FacultyAvailabilityScopeOption[] = [];
      let shiftCatalogFailed = false;
      shiftResults.forEach((result, index) => {
        if (result.status === 'rejected') {
          shiftCatalogFailed = true;
          return;
        }
        const shifts: CalendarShiftMaster[] = Array.isArray(result.value.data) ? result.value.data : [];
        for (const shift of shifts.filter((item) => item.is_active)) {
          const year = years[index];
          const yearLabel = year.label || `${year.year}-${String(year.year + 1).slice(-2)} · Semester ${year.semester}`;
          options.push({
            id: facultyAvailabilityScopeKey(year.id, shift.code),
            label: `${yearLabel} · ${shift.name || shift.code}`,
            academicYearId: year.id,
            shiftCode: shift.code.trim().toUpperCase(),
          });
        }
      });
      setAvailabilityScopeOptions(options);
      setGlobalAvailabilityGrid(globalGrid);
      if (!globalGrid) {
        const failure = periodConfigResult.status === 'rejected'
          ? periodConfigResult.reason
          : legacySlotsResult.status === 'rejected' ? legacySlotsResult.reason : null;
        setAvailabilityCatalogError(failure
          ? `Could not load the configured teaching calendar: ${formatApiError(failure)}`
          : 'No persisted teaching calendar is available. Save faculty details without changing availability, then reload after configuring the timetable calendar.');
      }
      if (shiftCatalogFailed || yearsResult.status === 'rejected') {
        setAvailabilityCatalogError((current) => current || 'Some academic-year shift calendars could not be loaded. Global availability remains available; year/shift scopes may be incomplete.');
      }
    };
    const onAuthStateChange = () => { setAvailabilityReloadNonce((value) => value + 1); };

    void loadAvailabilityConfiguration();
    window.addEventListener(AUTH_STATE_EVENT, onAuthStateChange);
    return () => {
      active = false;
      window.removeEventListener(AUTH_STATE_EVENT, onAuthStateChange);
    };
  }, [availabilityReloadNonce]);

  useEffect(() => {
    let active = true;
    const selectedScope = availabilityScopeOptions.find((scope) => scope.id === availabilityScopeId);
    const loadSelectedCalendar = async () => {
      setAvailabilityGridStatus('loading');
      setAvailabilityGridError(null);
      setAvailabilityPeriodsByDay(null);
      if (availabilityScopeId === GLOBAL_FACULTY_AVAILABILITY_SCOPE) {
        setAvailabilityPeriodsByDay(globalAvailabilityGrid);
        setAvailabilityGridStatus(globalAvailabilityGrid ? 'ready' : 'unavailable');
        return;
      }
      if (!selectedScope) {
        setAvailabilityPeriodsByDay(null);
        setAvailabilityGridStatus('unavailable');
        setAvailabilityGridError('The selected academic-year/shift calendar is no longer available. Reload the configuration list.');
        return;
      }
      try {
        const response = await timetableApi.getPeriodConfigs(selectedScope.shiftCode, selectedScope.academicYearId);
        if (!active) return;
        const rows = Array.isArray(response.data) ? response.data : [];
        const grid = buildFacultyAvailabilityGrid(rows, []);
        setAvailabilityPeriodsByDay(grid);
        setAvailabilityGridStatus(grid ? 'ready' : 'unavailable');
        if (!grid) setAvailabilityGridError(`No saved teaching periods are configured for ${selectedScope.label}. Configure that calendar before setting scoped availability.`);
      } catch (error: unknown) {
        if (!active) return;
        setAvailabilityPeriodsByDay(null);
        setAvailabilityGridStatus('unavailable');
        setAvailabilityGridError(`Could not load ${selectedScope.label}: ${formatApiError(error)}`);
      }
    };
    void loadSelectedCalendar();
    return () => { active = false; };
  }, [availabilityScopeId, availabilityScopeOptions, globalAvailabilityGrid, availabilityReloadNonce]);

  const countLabel = (count: number) => loading ? '…' : loadError ? '—' : String(count);

  const [searchQuery, setSearchQuery] = useState(initialSearch || "");
  const [quickFilter, setQuickFilter] = useState<"ALL" | "PROF" | "ASSOC" | "ASST" | "CAP" | "OVERLOAD">("ALL");
  const [scheduleFilter, setScheduleFilter] = useState<'ALL' | 'SCHEDULED' | 'ZERO' | 'UNKNOWN'>('ALL');
  const [sortBy, setSortBy] = useState<"NAME" | "NAME_DESC" | "LOAD_DESC" | "LOAD_ASC" | "CADRE">("NAME");
  const [viewMode, setViewMode] = useState<"GRID" | "TABLE">("TABLE");
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSizeOverride, setPageSizeOverride] = useState<number | null>(null);
  const [activeModalTab, setActiveModalTab] = useState<"SCHEDULE" | "ANALYTICS" | "COURSES" | "PREFERENCES">("SCHEDULE");
  const manuallySelectedView = useRef(false);
  const [prefsHydrated, setPrefsHydrated] = useState(false);

  useEffect(() => {
    if (initialSearch) {
      setSearchQuery(initialSearch);
    } else {
      setSearchQuery(getSavedState('vfstr_configure_faculty_search', undefined, ''));
    }
    setQuickFilter(getSavedEnum('vfstr_configure_faculty_filter', ['ALL', 'PROF', 'ASSOC', 'ASST', 'CAP', 'OVERLOAD'] as const, 'ALL'));
    setScheduleFilter(getSavedEnum('vfstr_configure_faculty_schedule_filter', ['ALL', 'SCHEDULED', 'ZERO', 'UNKNOWN'] as const, 'ALL'));
    setSortBy(getSavedEnum('vfstr_configure_faculty_sort', ['NAME', 'NAME_DESC', 'LOAD_DESC', 'LOAD_ASC', 'CADRE'] as const, 'NAME'));
    const savedView = getSavedState<string>('vfstr_configure_faculty_view', undefined, '');
    if (savedView === 'GRID' || savedView === 'TABLE') {
      manuallySelectedView.current = true;
      setViewMode(savedView);
    } else {
      setViewMode(window.innerWidth <= 1023 ? "GRID" : "TABLE");
    }
    const savedSize = getSavedPositiveInt('vfstr_configure_faculty_page_size');
    if (savedSize && [12, 24, 50].includes(savedSize)) setPageSizeOverride(savedSize);
    const savedPage = getSavedPositiveInt('vfstr_configure_faculty_page');
    if (savedPage) setCurrentPage(savedPage);
    setActiveModalTab(getSavedEnum('vfstr_configure_faculty_modal_tab', ['SCHEDULE', 'ANALYTICS', 'COURSES', 'PREFERENCES'] as const, 'SCHEDULE'));
    setPrefsHydrated(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!prefsHydrated) return;
    if (initialSearch) setSearchQuery(initialSearch);
  }, [initialSearch, prefsHydrated]);

  // Dense faculty tables are difficult to scan on narrow screens. Match the
  // venue workspace behavior by opening cards on compact viewports, while
  // respecting an explicit view choice made by the user.
  useEffect(() => {
    const applyResponsiveView = () => {
      if (!manuallySelectedView.current) setViewMode(window.innerWidth <= 1023 ? "GRID" : "TABLE");
    };
    window.addEventListener("resize", applyResponsiveView);
    return () => window.removeEventListener("resize", applyResponsiveView);
  }, []);

  useEffect(() => {
    if (!prefsHydrated) return;
    saveState('vfstr_configure_faculty_search', searchQuery);
    saveState('vfstr_configure_faculty_filter', quickFilter);
    saveState('vfstr_configure_faculty_schedule_filter', scheduleFilter);
    saveState('vfstr_configure_faculty_sort', sortBy);
    if (pageSizeOverride) saveState('vfstr_configure_faculty_page_size', pageSizeOverride);
    if (manuallySelectedView.current) saveState('vfstr_configure_faculty_view', viewMode);
  }, [prefsHydrated, searchQuery, quickFilter, scheduleFilter, sortBy, viewMode, pageSizeOverride]);

  // Workload values must come from the selected timetable version. Never
  // estimate hours from the number of subjects because that can turn a true
  // zero-hour assignment into a misleading non-zero workload.
  const getEffectiveHours = (fac: Faculty): number | null => {
    const fromApi = fac.current_weekly_hours ?? fac.hours_this_week;
    return typeof fromApi === "number" && Number.isFinite(fromApi) ? fromApi : null;
  };

  // Do not invent a workload limit for display or overload filters. A missing
  // configured cap is not equivalent to the edit form's default value.
  const getRecordedMaxHours = (fac: Faculty): number | null => {
    const value = fac.max_hours_per_week ?? fac.max_hours;
    return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
  };

  // A positive workload or non-empty section list proves that the selected
  // version query returned schedule evidence. If every row is empty, treat
  // every workload as unknown rather than presenting a query failure as zero.
  const hasScheduleEvidence = useMemo(() => facultyList.some((faculty) => {
    const hours = faculty.current_weekly_hours ?? faculty.hours_this_week;
    return (typeof hours === 'number' && Number.isFinite(hours) && hours > 0) || Boolean(faculty.assigned_sections?.length);
  }), [facultyList]);
  const getScheduleState = useCallback((faculty: Faculty): 'SCHEDULED' | 'ZERO' | 'UNKNOWN' => {
    if (!hasScheduleEvidence) return 'UNKNOWN';
    const hours = getEffectiveHours(faculty);
    if (hours === null) return 'UNKNOWN';
    return hours > 0 || Boolean(faculty.assigned_sections?.length) ? 'SCHEDULED' : 'ZERO';
  }, [hasScheduleEvidence]);
  const scheduleCounts = {
    scheduled: facultyList.filter((faculty) => getScheduleState(faculty) === 'SCHEDULED').length,
    zero: facultyList.filter((faculty) => getScheduleState(faculty) === 'ZERO').length,
    unknown: facultyList.filter((faculty) => getScheduleState(faculty) === 'UNKNOWN').length,
  };

  // Selected Faculty for Centered Master Dossier Modal
  const [selectedFacultyId, setSelectedFacultyId] = useState<number | null>(null);
  const appliedInitialFacultyId = React.useRef<number | null>(null);
  useEffect(() => {
    if (initialFacultyId == null || appliedInitialFacultyId.current === initialFacultyId) return;
    if (facultyList.some((faculty) => faculty.id === initialFacultyId)) {
      setSelectedFacultyId(initialFacultyId);
      appliedInitialFacultyId.current = initialFacultyId;
    }
  }, [initialFacultyId, facultyList]);
  const [facultySchedule, setFacultySchedule] = useState<FacultyScheduleEntry[]>([]);
  const [loadingSchedule, setLoadingSchedule] = useState(false);
  const [scheduleError, setScheduleError] = useState<string | null>(null);
  const [scheduleRequestNonce, setScheduleRequestNonce] = useState(0);
  useEffect(() => {
    if (!prefsHydrated) return;
    saveState('vfstr_configure_faculty_modal_tab', activeModalTab);
  }, [prefsHydrated, activeModalTab]);
  const [selectedSlotDetail, setSelectedSlotDetail] = useState<FacultyScheduleEntry | null>(null);
  const [copiedToast, setCopiedToast] = useState(false);

  // Edit Modal State
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingFaculty, setEditingFaculty] = useState<Partial<Faculty> | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const [availabilityTouched, setAvailabilityTouched] = useState(false);
  const [facultyLimitsTouched, setFacultyLimitsTouched] = useState(false);

  const [formData, setFormData, resetForm] = useDirtyForm<FacultyFormData>({
    name: "",
    employee_id: "",
    designation: "",
    cadre: "",
    admin_role: "",
    relief_hours: '',
    phone: "",
    email: "",
    max_hours_per_week: '',
    max_daily_classes: '',
    is_external: false,
    is_lab_only: false,
    subjects_taught_str: "",
    subject_preferences_str: "",
    availability: createDefaultAvailability()
  }, showEditModal);

  // Filtered & Sorted Faculty Roster
  const filteredFaculty = useMemo(() => {
    return facultyList
      .filter((fac) => {
        if (searchQuery) {
          const q = searchQuery.toLowerCase();
          const matchName = (fac.name || "").toLowerCase().includes(q);
          const matchEmpId = (fac.employee_id || "").toLowerCase().includes(q);
          const matchDesig = (fac.designation || "").toLowerCase().includes(q);
          const matchDept = (fac.department || "").toLowerCase().includes(q);
          const matchEmail = (fac.email || "").toLowerCase().includes(q);
          const matchPhone = (fac.phone || "").toLowerCase().includes(q);
          const matchSubj = (fac.subjects_taught || []).some((s) => s.toLowerCase().includes(q));
          if (!matchName && !matchEmpId && !matchDesig && !matchDept && !matchEmail && !matchPhone && !matchSubj) return false;
        }

        const curHours = getEffectiveHours(fac);
        const maxHours = getRecordedMaxHours(fac);
        const loadPct = curHours !== null && maxHours !== null ? (curHours / maxHours) * 100 : null;

        // Normalize designation for robust case-insensitive matching
        const normDesig = (fac.designation || '').toLowerCase().replace(/\./g, '').replace(/\s+/g, ' ').trim();
        const isProf = normDesig.includes('professor') && !normDesig.includes('associate') && !normDesig.includes('assistant');
        if (quickFilter === "PROF" && !isProf) return false;
        if (quickFilter === "ASSOC" && !normDesig.includes('associate')) return false;
        if (quickFilter === "ASST" && !normDesig.includes('assistant')) return false;
        if (quickFilter === "CAP" && (loadPct === null || loadPct < 75 || loadPct > 100)) return false;
        if (quickFilter === "OVERLOAD" && (curHours === null || maxHours === null || curHours <= maxHours)) return false;
        if (scheduleFilter !== 'ALL' && getScheduleState(fac) !== scheduleFilter) return false;

        return true;
      })
      .sort((a, b) => {
        if (sortBy === "NAME_DESC") {
          return (b.name || "").localeCompare(a.name || "");
        }
        if (sortBy === "CADRE") {
          const cadreOrder = (d?: string) => {
            const s = (d || '').toLowerCase();
            if (s.includes('dean') || s.includes('hod') || s.includes('head')) return 0;
            if (s.includes('prof') && !s.includes('assoc') && !s.includes('asst')) return 1;
            if (s.includes('assoc')) return 2;
            if (s.includes('asst')) return 3;
            return 4;
          };
          const diff = cadreOrder(a.designation) - cadreOrder(b.designation);
          if (diff !== 0) return diff;
          return (a.name || "").localeCompare(b.name || "");
        }
        const loadA = getEffectiveHours(a);
        const loadB = getEffectiveHours(b);
        if (sortBy === "LOAD_DESC") {
          const diff = (loadB ?? -1) - (loadA ?? -1);
          if (diff !== 0) return diff;
          return (a.name || "").localeCompare(b.name || "");
        }
        if (sortBy === "LOAD_ASC") {
          const diff = (loadA ?? Number.POSITIVE_INFINITY) - (loadB ?? Number.POSITIVE_INFINITY);
          if (diff !== 0) return diff;
          return (a.name || "").localeCompare(b.name || "");
        }
        return (a.name || "").localeCompare(b.name || "");
      });
  }, [facultyList, searchQuery, quickFilter, sortBy, scheduleFilter, getScheduleState]);

  const filtersActive = Boolean(searchQuery.trim()) || quickFilter !== 'ALL' || scheduleFilter !== 'ALL';
  const clearFilters = () => { setSearchQuery(''); setQuickFilter('ALL'); setScheduleFilter('ALL'); setCurrentPage(1); };
  const exportFacultyCsv = () => {
    downloadCsv(
      'faculty.csv',
      ['Name', 'Employee ID', 'Email', 'Designation', 'Cadre', 'Weekly Hours', 'Weekly Cap', 'Status'],
      filteredFaculty.map((fac) => [
        fac.name,
        fac.employee_id || '',
        fac.email || '',
        fac.designation || '',
        facultyCadreLabel(fac.cadre),
        getEffectiveHours(fac) ?? '',
        fac.max_hours_per_week ?? fac.max_hours ?? '',
        getScheduleState(fac),
      ]),
    );
  };

  // Pagination State for Decreasing Scroll & Side-by-Side Next-Next Navigation
  const itemsPerPage = pageSizeOverride ?? (viewMode === "GRID" ? 9 : 12);
  const prevFacultyFilterKey = useRef<string | null>(null);

  // Reset page when filters, search, or view changes (never stomp restored page during mount hydration)
  useEffect(() => {
    if (!prefsHydrated) return;
    const key = `${searchQuery}|${quickFilter}|${scheduleFilter}|${sortBy}|${viewMode}|${itemsPerPage}`;
    if (prevFacultyFilterKey.current !== null && prevFacultyFilterKey.current !== key) {
      setCurrentPage(1);
    }
    prevFacultyFilterKey.current = key;
  }, [prefsHydrated, searchQuery, quickFilter, scheduleFilter, sortBy, viewMode, itemsPerPage]);

  useEffect(() => {
    if (!prefsHydrated) return;
    saveState('vfstr_configure_faculty_page', currentPage);
  }, [prefsHydrated, currentPage]);

  const paginatedFaculty = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return filteredFaculty.slice(start, start + itemsPerPage);
  }, [filteredFaculty, currentPage, itemsPerPage]);

  const totalPages = Math.ceil(filteredFaculty.length / itemsPerPage) || 1;
  useEffect(() => {
    setCurrentPage((page) => Math.min(page, totalPages));
  }, [totalPages]);

  const scheduleScopeCount = scheduleFilter === 'ALL'
    ? facultyList.length
    : facultyList.filter((faculty) => getScheduleState(faculty) === scheduleFilter).length;

  const selectedFacultyIndex = useMemo(
    () => selectedFacultyId === null ? null : filteredFaculty.findIndex((faculty) => faculty.id === selectedFacultyId),
    [selectedFacultyId, filteredFaculty],
  );
  const selectedFaculty = useMemo(() => {
    if (selectedFacultyIndex === null || selectedFacultyIndex < 0) return null;
    return filteredFaculty[selectedFacultyIndex] || null;
  }, [selectedFacultyIndex, filteredFaculty]);

  useEffect(() => {
    if (selectedFacultyId !== null && selectedFacultyIndex === -1) {
      setSelectedFacultyId(null);
    }
  }, [selectedFacultyId, selectedFacultyIndex]);


  // Fetch teaching schedule whenever selectedFaculty changes
  useEffect(() => {
    let cancelled = false;
    if (selectedFaculty && selectedFaculty.id) {
      setLoadingSchedule(true);
      setScheduleError(null);
      setSelectedSlotDetail(null);
      timetableApi.getFacultyTimetable(selectedFaculty.id, activeVersionId)
        .then((res) => {
          if (cancelled) return;
          const payload = res.data as {
            entries?: FacultyScheduleEntry[];
            items?: FacultyScheduleEntry[];
            slots?: FacultyScheduleEntry[];
          } | FacultyScheduleEntry[];
          const items = Array.isArray(payload)
            ? payload
            : payload.entries || payload.items || payload.slots || [];
          setFacultySchedule(items);
        })
        .catch(() => {
          if (cancelled) return;
          setFacultySchedule([]);
          setScheduleError("Unable to load this instructor's schedule. The availability matrix has not been evaluated.");
        })
        .finally(() => {
          if (!cancelled) setLoadingSchedule(false);
        });
    } else {
      setFacultySchedule([]);
      setScheduleError(null);
      setSelectedSlotDetail(null);
    }
    return () => {
      cancelled = true;
    };
  }, [selectedFaculty, activeVersionId, scheduleRequestNonce]);


  const handleOpenAddModal = () => {
    setEditingFaculty(null);
    setMutationError(null);
    setAvailabilityScopeId(GLOBAL_FACULTY_AVAILABILITY_SCOPE);
    setAvailabilityTouched(false);
    setFacultyLimitsTouched(false);
    resetForm({
      name: "",
      employee_id: "",
      designation: "",
      cadre: "",
      admin_role: "",
      relief_hours: '',
      phone: "",
      email: "",
      max_hours_per_week: '',
      max_daily_classes: '',
      is_external: false,
      is_lab_only: false,
      subjects_taught_str: "",
      subject_preferences_str: "",
      availability: createDefaultAvailability()
    });
    setShowEditModal(true);
  };

  const handleOpenEditModal = (fac: Faculty) => {
    setEditingFaculty(fac);
    setMutationError(null);
    setAvailabilityScopeId(GLOBAL_FACULTY_AVAILABILITY_SCOPE);
    setAvailabilityTouched(false);
    setFacultyLimitsTouched(false);
    resetForm({
      name: fac.name || "",
      employee_id: fac.employee_id || "",
      designation: fac.designation ?? "",
      // An unrecorded legacy cadre stays unrecorded unless the user selects one.
      cadre: fac.cadre ?? "",
      admin_role: fac.admin_role || "",
      relief_hours: fac.relief_hours ?? '',
      phone: fac.phone || "",
      email: fac.email || "",
      max_hours_per_week: fac.max_hours_per_week ?? '',
      max_daily_classes: fac.max_daily_classes ?? '',
      is_external: fac.is_external || false,
      is_lab_only: fac.is_lab_only || false,
      subjects_taught_str: (fac.subjects_taught && fac.subjects_taught.length > 0)
        ? fac.subjects_taught.join(", ")
        : "",
      subject_preferences_str: (fac.subject_preferences || []).join(", "),
      availability: fac.availability || createDefaultAvailability()
    });
    setShowEditModal(true);
  };

  const handleSaveForm = async (e: React.FormEvent) => {
    e.preventDefault();
    const payload: Partial<Faculty> = {
      name: formData.name,
      employee_id: formData.employee_id.trim() || (editingFaculty?.employee_id ? "" : undefined),
      designation: formData.designation,
      cadre: formData.cadre || undefined,
      admin_role: formData.admin_role.trim() || undefined,
      phone: formData.phone.trim() || undefined,
      email: formData.email.trim(),
      is_external: formData.is_external,
      is_lab_only: formData.is_lab_only,
      subject_preferences: formData.subject_preferences_str
        .split(",")
        .map((code) => code.trim().toUpperCase())
        .filter(Boolean)
    };
    // Legacy records may lack explicit workload policy values. Preserve them
    // on unrelated edits instead of converting blank display state to policy.
    if (!editingFaculty) {
      if (!formData.name.trim() || !formData.designation.trim() || formData.relief_hours === '' || formData.max_hours_per_week === '' || formData.max_daily_classes === '') return;
      payload.relief_hours = Number(formData.relief_hours);
      payload.max_hours_per_week = Number(formData.max_hours_per_week);
      payload.max_daily_classes = Number(formData.max_daily_classes);
    } else if (facultyLimitsTouched) {
      if (formData.relief_hours !== '') payload.relief_hours = Number(formData.relief_hours);
      if (formData.max_hours_per_week !== '') payload.max_hours_per_week = Number(formData.max_hours_per_week);
      if (formData.max_daily_classes !== '') payload.max_daily_classes = Number(formData.max_daily_classes);
    }
    // Omitted availability means unrestricted in the API. Keep that meaning
    // when the grid is unavailable or the user did not edit availability.
    if (availabilityGridStatus === 'ready' && (availabilityTouched || Boolean(editingFaculty?.availability))) {
      payload.availability = formData.availability;
    }

    setIsSaving(true);
    setMutationError(null);
    try {
      if (editingFaculty && editingFaculty.id && onUpdateFaculty) {
        await onUpdateFaculty(editingFaculty.id, payload);
      } else if (onAddFaculty) {
        await onAddFaculty({
          ...payload,
          name: formData.name,
          designation: formData.designation.trim(),
          relief_hours: Number(formData.relief_hours),
          max_hours_per_week: Number(formData.max_hours_per_week),
          max_daily_classes: Number(formData.max_daily_classes),
        });
      }
      setShowEditModal(false);
    } catch (error: unknown) {
      setMutationError(formatApiError(error, "The faculty record was not saved. Review the fields and try again."));
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteCurrentFaculty = async () => {
    if (editingFaculty && editingFaculty.id && onDeleteFaculty) {
      setIsDeleting(true);
      setMutationError(null);
      try {
        if (!await confirmMasterDeletion('faculty', editingFaculty.id, `instructor ${editingFaculty.name}`)) return;
        await onDeleteFaculty(editingFaculty.id);
        setShowEditModal(false);
        if (selectedFaculty?.id === editingFaculty.id) {
          setSelectedFacultyId(null);
        }
      } catch (error: unknown) {
        setMutationError(formatApiError(error, "The faculty record could not be deleted. It may still be referenced by assignments or schedules."));
      } finally {
        setIsDeleting(false);
      }
    }
  };

  const handlePrevFaculty = () => {
    if (selectedFacultyIndex !== null && selectedFacultyIndex > 0) {
      setSelectedFacultyId(filteredFaculty[selectedFacultyIndex - 1].id);
      setSelectedSlotDetail(null);
    }
  };

  const handleNextFaculty = () => {
    if (selectedFacultyIndex !== null && selectedFacultyIndex < filteredFaculty.length - 1) {
      setSelectedFacultyId(filteredFaculty[selectedFacultyIndex + 1].id);
      setSelectedSlotDetail(null);
    }
  };

  const handleCopySchedule = () => {
    if (!selectedFaculty) return;
    const text = `Faculty Schedule - ${selectedFaculty.name} (${selectedFaculty.designation || "Designation unspecified"})\n` +
      `Employee ID: ${selectedFaculty.employee_id || selectedFaculty.id}\n` +
      `Total Scheduled Teaching Hours: ${facultySchedule.length}/${selectedFaculty.max_hours_per_week || 16}h\n` +
      `--------------------------------------------------\n` +
      facultySchedule.map(s => `${s.day} P${s.period}: ${s.subject} (${s.section || 'Cohort'}) in Room ${s.room}`).join('\n');
    navigator.clipboard.writeText(text)
      .then(() => {
        setCopiedToast(true);
        setTimeout(() => setCopiedToast(false), 2500);
      })
      .catch(() => setScheduleError("Unable to copy the schedule. Check browser clipboard permissions and try again."));
  };

  const handlePrintSchedule = () => {
    window.print();
  };

  return (
    <div className="space-y-3.5">
      {/* 2. HEADER ACTION & SEARCH TOOLBAR */}
      <div data-testid="faculty-toolbar" className="bg-white dark:bg-[#0f1011] p-3.5 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none grid grid-cols-1 gap-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="relative w-full sm:flex-1 sm:max-w-sm">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-[#475569] dark:text-[#8a8f98]" aria-hidden="true" />
            <input
              type="text"
              aria-label="Search faculty"
              placeholder="Search instructor name, employee ID, subjects…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full h-9 pl-8 pr-3 bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] rounded-lg text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] text-[#0d253d] dark:text-[#f7f8f8] placeholder:text-[#475569] dark:placeholder:text-[#8a8f98]"
            />
          </div>

          <div data-testid="faculty-toolbar-actions" className="flex flex-wrap items-center gap-2 sm:ml-auto">
            <label className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#e3e8ee] bg-[#f6f9fc] px-2.5 text-[11px] font-semibold text-[#475569] dark:border-[#23252a] dark:bg-[#141516] dark:text-[#8a8f98]">
              <span className="whitespace-nowrap">Schedule scope · {activeVersionLabel || 'selected'}</span>
              <select
                aria-label="Filter faculty by selected schedule workload"
                value={scheduleFilter}
                onChange={(event) => setScheduleFilter(event.target.value as typeof scheduleFilter)}
                disabled={loading || Boolean(loadError)}
                className="bg-transparent pr-1 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none cursor-pointer"
              >
                <option value="ALL" className="bg-white dark:bg-[#0f1011]">All records ({countLabel(facultyList.length)})</option>
                <option value="SCHEDULED" className="bg-white dark:bg-[#0f1011]">Scheduled ({countLabel(scheduleCounts.scheduled)})</option>
                <option value="ZERO" className="bg-white dark:bg-[#0f1011]">No schedule workload ({countLabel(scheduleCounts.zero)})</option>
                <option value="UNKNOWN" className="bg-white dark:bg-[#0f1011]">Unknown status ({countLabel(scheduleCounts.unknown)})</option>
              </select>
            </label>

            <select
              aria-label="Sort faculty"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
              className="h-9 px-2.5 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer"
            >
              <option value="NAME">Sort: Name A–Z</option>
              <option value="NAME_DESC">Sort: Name Z–A</option>
              <option value="CADRE">Sort: Seniority / Cadre</option>
              <option value="LOAD_DESC">Sort: Workload ↓</option>
              <option value="LOAD_ASC">Sort: Workload ↑</option>
            </select>
            <button
              type="button"
              onClick={exportFacultyCsv}
              disabled={loading || filteredFaculty.length === 0}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] px-2.5 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] hover:border-[#cbd5e1] disabled:opacity-50 whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
            >
              <Download className="w-3.5 h-3.5" aria-hidden="true" /> Export CSV
            </button>
            {filtersActive && (
              <button
                type="button"
                onClick={clearFilters}
                className="h-9 px-2.5 rounded-lg text-xs font-semibold text-[#533afd] dark:text-indigo-300 hover:bg-indigo-50 dark:hover:bg-indigo-950/50 whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
              >
                Clear filters
              </button>
            )}

            <div className="flex h-9 items-center bg-[#f6f9fc] dark:bg-[#141516] p-0.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a]">
              <button
                type="button"
                onClick={() => { manuallySelectedView.current = true; setViewMode("GRID"); }}
                title="Grid View"
                aria-label="Show faculty as cards"
                aria-pressed={viewMode === "GRID"}
                className={`p-1.5 rounded-md transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                  viewMode === "GRID"
                    ? "bg-white dark:bg-[#0f1011] text-[#533afd] dark:text-indigo-300 shadow-sm font-bold"
                    : "text-[#475569] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8]"
                }`}
              >
                <LayoutGrid className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => { manuallySelectedView.current = true; setViewMode("TABLE"); }}
                title="Table View"
                aria-label="Show faculty as a table"
                aria-pressed={viewMode === "TABLE"}
                className={`p-1.5 rounded-md transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                  viewMode === "TABLE"
                    ? "bg-white dark:bg-[#0f1011] text-[#533afd] dark:text-indigo-300 shadow-sm font-bold"
                    : "text-[#475569] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8]"
                }`}
              >
                <List className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            </div>

            <button
              onClick={handleOpenAddModal}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#533afd] hover:bg-[#442be0] px-3.5 text-xs font-semibold text-white transition-colors motion-reduce:transition-none whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2"
            >
              <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Instructor
            </button>
          </div>
        </div>

        {/* Quick Roster Filters */}
        <div data-testid="faculty-roster-filters" className="flex flex-wrap items-center gap-1.5 border-t border-[#e3e8ee] dark:border-[#23252a] pt-2.5">
          <button
            type="button"
            onClick={() => setQuickFilter("ALL")}
            aria-pressed={quickFilter === "ALL"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "ALL"
                ? "bg-[#0d253d] dark:bg-[#f7f8f8] text-white dark:text-[#0d253d] shadow-sm"
                : "bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            All ({countLabel(facultyList.length)})
          </button>
          <button
            type="button"
            onClick={() => setQuickFilter("PROF")}
            aria-pressed={quickFilter === "PROF"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "PROF"
                ? "bg-[#533afd] text-white shadow-sm"
                : "bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            Professors
          </button>
          <button
            type="button"
            onClick={() => setQuickFilter("ASSOC")}
            aria-pressed={quickFilter === "ASSOC"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "ASSOC"
                ? "bg-[#533afd] text-white shadow-sm"
                : "bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            Associate Profs
          </button>
          <button
            type="button"
            onClick={() => setQuickFilter("ASST")}
            aria-pressed={quickFilter === "ASST"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "ASST"
                ? "bg-[#533afd] text-white shadow-sm"
                : "bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            Assistant Profs
          </button>
          <button
            type="button"
            onClick={() => setQuickFilter("CAP")}
            aria-pressed={quickFilter === "CAP"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "CAP"
                ? "bg-amber-600 text-white shadow-sm"
                : "bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800/70"
            }`}
          >
            Near Cap
          </button>
          <button
            type="button"
            onClick={() => setQuickFilter("OVERLOAD")}
            aria-pressed={quickFilter === "OVERLOAD"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "OVERLOAD"
                ? "bg-red-600 text-white shadow-sm"
                : "bg-red-50 dark:bg-red-950/50 text-red-700 dark:text-red-300 border border-red-200 dark:border-red-800/70"
            }`}
          >
            Overloaded
          </button>
        </div>
      </div>

      {!loading && !loadError && scheduleFilter !== 'ALL' && (
        <p role="status" className="px-1 text-xs text-slate-600 dark:text-slate-300">
          Showing {filteredFaculty.length} matching of {scheduleScopeCount} faculty in this schedule scope; {facultyList.length - scheduleScopeCount} outside it. All records remain available under “All records”.
        </p>
      )}

      {/* 3. PRESENTATION LAYER (GRID CARDS OR MATRIX TABLE) */}
      {loadError && (
        <div role="alert" className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm dark:border-red-900 dark:bg-red-950/40">
          <div>
            <p className="font-bold text-red-800 dark:text-red-300">Faculty roster unavailable</p>
            <p className="mt-0.5 text-xs text-red-700 dark:text-red-400">{loadError}</p>
          </div>
          {onRetryLoad && (
            <button
              type="button"
              onClick={onRetryLoad}
              className="shrink-0 rounded-lg border border-red-300 bg-white px-3 py-1.5 text-xs font-bold text-red-700 hover:bg-red-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-500 dark:border-red-800 dark:bg-slate-900 dark:text-red-300 dark:hover:bg-red-950"
            >
              Retry loading
            </button>
          )}
        </div>
      )}

      {loading ? (
        <div aria-label="Loading faculty roster" className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {Array.from({ length: 8 }, (_, index) => (
          <div key={index} className="h-44 animate-pulse motion-reduce:animate-none rounded-xl border border-slate-200 bg-slate-100 dark:border-slate-800 dark:bg-slate-800/70" />
          ))}
        </div>
      ) : !loadError && filteredFaculty.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white px-6 py-10 text-center dark:border-slate-700 dark:bg-slate-900">
          <Users className="mx-auto h-8 w-8 text-slate-400" />
          <h3 className="mt-3 text-sm font-bold text-slate-900 dark:text-white">
            {facultyList.length === 0 ? "No faculty records available" : "No instructors match these filters"}
          </h3>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            {facultyList.length === 0
              ? "Add the first instructor or retry after the master-data service is available."
              : "Clear the search or choose a different workload filter."}
          </p>
        </div>
      ) : !loadError && viewMode === "GRID" ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
          {paginatedFaculty.map((fac) => {
            const empId = fac.employee_id?.trim() || null;
            const rankLabel = fac.designation?.trim() || "Not recorded";
            const cadreText = facultyCadreLabel(fac.cadre);
            const showDistinctCadre = cadreText !== 'Not recorded' && cadreText.toLowerCase() !== rankLabel.toLowerCase();
            const curHours = hasScheduleEvidence ? getEffectiveHours(fac) : null;
            const maxHours = getRecordedMaxHours(fac);
            const loadPercentage = curHours !== null && maxHours !== null ? Math.round((curHours / maxHours) * 100) : null;
            const isOverloaded = curHours !== null && maxHours !== null && curHours > maxHours;
            const isNearCap = loadPercentage !== null && loadPercentage >= 75 && !isOverloaded;

            const coursesList = hasScheduleEvidence ? fac.subjects_taught || [] : null;

            return (
              <div
                key={fac.id}
                className="group bg-white dark:bg-[#0f1011] p-4 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] hover:border-[#533afd]/60 dark:hover:border-indigo-400/60 hover:shadow-md transition-[border-color,box-shadow] duration-200 motion-reduce:transition-none relative flex flex-col justify-between"
              >
                <div>
                  <div className="flex items-start justify-between gap-2 mb-3">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div className="w-9 h-9 rounded-lg bg-[#533afd] text-white font-semibold text-xs flex items-center justify-center shrink-0">
                        {fac.name.slice(0, 2).toUpperCase()}
                      </div>
                      <div className="min-w-0">
                        <h3 className="font-semibold text-[#0d253d] dark:text-[#f7f8f8] text-sm group-hover:text-[#533afd] dark:group-hover:text-indigo-300 transition-colors motion-reduce:transition-none truncate">
                          {fac.name}
                        </h3>
                        <p className="text-[11px] text-[#475569] dark:text-[#8a8f98] truncate">
                          {rankLabel}{showDistinctCadre ? ` · ${cadreText}` : ''}
                        </p>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        handleOpenEditModal(fac);
                      }}
                      title="Edit Profile"
                      aria-label={`Edit ${fac.name}`}
                      className="shrink-0 opacity-70 group-hover:opacity-100 focus-visible:opacity-100 p-1.5 rounded-md text-[#475569] hover:text-[#533afd] hover:bg-indigo-50 dark:text-[#8a8f98] dark:hover:text-indigo-300 dark:hover:bg-indigo-950/50 transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                    >
                      <Edit className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                  </div>

                  <div className="flex items-center gap-1.5 flex-wrap mb-3 text-[11px]">
                    {empId ? (
                      <span className="font-semibold text-[#533afd] dark:text-indigo-300 bg-indigo-50/70 dark:bg-indigo-950/60 px-2 py-0.5 rounded-md border border-indigo-200/80 dark:border-indigo-800/70 font-mono whitespace-nowrap">
                        {empId}
                      </span>
                    ) : (
                      <span className="text-[#475569] dark:text-[#8a8f98] bg-[#f6f9fc] dark:bg-[#141516] px-2 py-0.5 rounded-md border border-[#e3e8ee] dark:border-[#23252a] whitespace-nowrap">
                        No ID
                      </span>
                    )}
                    {isOverloaded && (
                      <span className="font-semibold text-red-700 dark:text-red-300 bg-red-50 dark:bg-red-950/60 px-2 py-0.5 rounded-md border border-red-200 dark:border-red-800 whitespace-nowrap">
                        Over cap
                      </span>
                    )}
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-baseline justify-between gap-2 text-xs">
                      <span className="text-[#475569] dark:text-[#8a8f98] font-medium whitespace-nowrap">Weekly load</span>
                      <span className={`tabular-nums whitespace-nowrap ${isOverloaded ? "text-red-700 dark:text-red-400 font-bold" : isNearCap ? "text-amber-700 dark:text-amber-400 font-bold" : "text-[#0d253d] dark:text-[#f7f8f8] font-semibold"}`}>
                        {curHours === null
                          ? 'Unknown'
                          : maxHours === null
                            ? `${curHours}h (no cap)`
                            : `${curHours} / ${maxHours}h · ${loadPercentage}%`}
                      </span>
                    </div>

                    {loadPercentage !== null && <div className="w-full h-1.5 bg-[#f6f9fc] dark:bg-[#141516] rounded-full overflow-hidden border border-[#e3e8ee] dark:border-[#23252a]">
                      <div
                        className={`h-full rounded-full transition-[width] duration-300 motion-reduce:transition-none ${
                          isOverloaded ? "bg-red-600" : isNearCap ? "bg-amber-500" : "bg-[#533afd]"
                        }`}
                        style={{ width: `${Math.min(loadPercentage, 100)}%` }}
                      />
                    </div>}
                  </div>

                  <div className="mt-3 flex flex-wrap gap-1 min-h-[24px]">
                    {coursesList === null ? (
                      <span className="text-[11px] text-[#475569] dark:text-[#8a8f98] italic">Subjects unknown</span>
                    ) : coursesList.length === 0 ? (
                      <span className="text-[11px] text-[#475569] dark:text-[#8a8f98]">No subjects assigned</span>
                    ) : (
                      <>
                        {coursesList.slice(0, 3).map((course, cIdx) => (
                          <span key={cIdx} className="text-[11px] bg-[#f6f9fc] dark:bg-[#141516] text-[#0d253d] dark:text-[#f7f8f8] px-2 py-0.5 rounded-md font-medium border border-[#e3e8ee] dark:border-[#23252a] max-w-full truncate">
                            {course}
                          </span>
                        ))}
                        {coursesList.length > 3 && (
                          <span className="text-[11px] bg-indigo-50 dark:bg-indigo-950/60 text-[#533afd] dark:text-indigo-300 px-1.5 py-0.5 rounded-md font-semibold">
                            +{coursesList.length - 3}
                          </span>
                        )}
                      </>
                    )}
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => setSelectedFacultyId(fac.id)}
                  aria-label={`Inspect schedule dossier for ${fac.name}`}
                  className="mt-3 pt-2.5 border-t border-[#e3e8ee] dark:border-[#23252a] flex items-center justify-between text-xs text-[#533afd] dark:text-indigo-300 font-semibold group-hover:translate-x-0.5 transition-transform motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                >
                  <span>View schedule</span>
                  <ChevronRight className="w-3.5 h-3.5" aria-hidden="true" />
                </button>
              </div>
            );
          })}
        </div>
      ) : !loadError ? (
        <div className="bg-white dark:bg-[#0f1011] rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] font-bold uppercase tracking-wider border-b border-[#e3e8ee] dark:border-[#23252a]">
                <tr>
                  <th className="py-3.5 px-4">Instructor</th>
                  <th className="py-3.5 px-4">Employee ID</th>
                  <th className="py-3.5 px-4">Academic rank</th>
                  <th className="py-3.5 px-4">Institutional cadre</th>
                  <th className="py-3.5 px-4">Scheduled this week / configured cap</th>
                  <th className="py-3.5 px-4">Subjects in selected schedule</th>
                  <th className="py-3.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#e3e8ee] dark:divide-[#23252a] text-[#0d253d] dark:text-[#f7f8f8] font-medium">
                {paginatedFaculty.map((fac) => {
                  const empId = fac.employee_id?.trim() || null;
                  const curHours = hasScheduleEvidence ? getEffectiveHours(fac) : null;
                  const maxHours = getRecordedMaxHours(fac);
                  const loadPercentage = curHours !== null && maxHours !== null ? Math.round((curHours / maxHours) * 100) : null;
                  const isOverloaded = curHours !== null && maxHours !== null && curHours > maxHours;
                  const isNearCap = loadPercentage !== null && loadPercentage >= 75 && !isOverloaded;

                  return (
                    <tr
                      key={fac.id}
                      tabIndex={0}
                      aria-label={`Open schedule dossier for ${fac.name}`}
                      onClick={() => {
                        setSelectedFacultyId(fac.id);
                      }}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault();
                          setSelectedFacultyId(fac.id);
                        }
                      }}
                      className="hover:bg-[#f6f9fc] dark:hover:bg-[#141516] transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#533afd]"
                    >
                      <td className="py-3 px-4 align-middle">
                        <div className="flex items-center gap-2.5 min-w-[160px]">
                          <div className="w-7 h-7 rounded-lg bg-[#533afd] text-white font-semibold text-xs flex items-center justify-center shrink-0">
                            {fac.name.slice(0, 2).toUpperCase()}
                          </div>
                          <div className="min-w-0">
                            <span className="block font-semibold text-[#0d253d] dark:text-[#f7f8f8] whitespace-nowrap">{fac.name}</span>
                            {fac.email && <span className="block text-[11px] font-normal text-[#475569] dark:text-[#8a8f98] truncate max-w-[200px]">{fac.email}</span>}
                          </div>
                        </div>
                      </td>
                      <td className="py-3 px-4 align-middle text-[#475569] dark:text-[#8a8f98] font-mono text-xs tabular-nums whitespace-nowrap">
                        {empId || <span className="font-sans text-[#475569] dark:text-[#8a8f98]" aria-label="Not provided">—</span>}
                      </td>
                      <td className="py-3 px-4 align-middle whitespace-nowrap">
                        <span className="inline-flex px-2 py-0.5 bg-[#f6f9fc] dark:bg-[#141516] text-[#0d253d] dark:text-[#f7f8f8] rounded-md font-medium text-xs border border-[#e3e8ee] dark:border-[#23252a] whitespace-nowrap">
                          {fac.designation || "Not recorded"}
                        </span>
                      </td>
                      <td className="py-3 px-4 align-middle text-[#475569] dark:text-[#8a8f98] whitespace-nowrap">
                        {facultyCadreLabel(fac.cadre)}
                      </td>
                      <td className="py-3 px-4 align-middle whitespace-nowrap">
                        {curHours === null ? (
                          <span className="text-[#475569] dark:text-[#8a8f98]">Unknown</span>
                        ) : maxHours === null ? (
                          <span className="font-semibold tabular-nums text-[#0d253d] dark:text-[#f7f8f8]">{curHours}h <span className="text-[11px] font-normal text-[#475569] dark:text-[#8a8f98]">(no cap)</span></span>
                        ) : (
                          <div className="flex items-center gap-2">
                            <span className={`font-semibold tabular-nums ${isOverloaded ? 'text-red-700 dark:text-red-400' : isNearCap ? 'text-amber-700 dark:text-amber-400' : 'text-[#0d253d] dark:text-[#f7f8f8]'}`}>
                              {curHours} / {maxHours}h
                            </span>
                            <span className={`inline-flex px-1.5 py-0.5 rounded text-[11px] font-semibold tabular-nums ${isOverloaded ? 'bg-red-50 text-red-700 border border-red-200 dark:bg-red-950/60 dark:text-red-300 dark:border-red-800' : isNearCap ? 'bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950/60 dark:text-amber-300 dark:border-amber-800' : 'bg-[#f6f9fc] text-[#475569] border border-[#e3e8ee] dark:bg-[#141516] dark:text-[#8a8f98] dark:border-[#23252a]'}`}>
                              {loadPercentage}%{isOverloaded ? ' · Over' : ''}
                            </span>
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-4 align-middle">
                        {!hasScheduleEvidence ? (
                          <span className="text-[#475569] dark:text-[#8a8f98]">Unknown</span>
                        ) : fac.subjects_taught && fac.subjects_taught.length > 0 ? (
                          <div className="flex flex-wrap items-center gap-1 max-w-[220px]">
                            {fac.subjects_taught.slice(0, 2).map((code) => (
                              <span key={code} className="inline-flex px-1.5 py-0.5 rounded bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-[11px] font-medium text-[#0d253d] dark:text-[#f7f8f8] whitespace-nowrap">
                                {code}
                              </span>
                            ))}
                            {fac.subjects_taught.length > 2 && (
                              <span className="text-[11px] font-semibold text-[#533afd] dark:text-indigo-300">+{fac.subjects_taught.length - 2}</span>
                            )}
                          </div>
                        ) : (
                          <span className="text-[#475569] dark:text-[#8a8f98]">—</span>
                        )}
                      </td>
                      <td className="py-3 px-4 align-middle text-right whitespace-nowrap">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleOpenEditModal(fac);
                          }}
                          className="p-2 hover:bg-[#f6f9fc] dark:hover:bg-[#18191a] rounded-lg text-[#475569] dark:text-[#8a8f98] hover:text-[#533afd] dark:hover:text-indigo-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                          aria-label={`Edit ${fac.name}`}
                        >
                          <Edit className="w-4 h-4" aria-hidden="true" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {/* Pagination Controller (Eliminates long scrolling and adds side-by-side Next navigation) */}
      {!loading && !loadError && filteredFaculty.length > 0 && (
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 bg-white dark:bg-[#0f1011] p-4 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-sm text-xs font-medium">
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-[#475569] dark:text-[#8a8f98] tabular-nums">
              Showing <strong>{(currentPage - 1) * itemsPerPage + 1}</strong> to <strong>{Math.min(currentPage * itemsPerPage, filteredFaculty.length)}</strong> of <strong>{filteredFaculty.length}</strong> active faculty members
            </span>
            <select
              aria-label="Faculty per page"
              value={pageSizeOverride ?? (viewMode === "GRID" ? 9 : 12)}
              onChange={(e) => setPageSizeOverride(Number(e.target.value))}
              className="h-8 px-2 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] cursor-pointer"
            >
              <option value={12}>12 / page</option>
              <option value={24}>24 / page</option>
              <option value={50}>50 / page</option>
            </select>
          </div>

          {totalPages > 1 && <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={currentPage === 1}
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              className="px-3 py-1.5 rounded-xl bg-[#f6f9fc] dark:bg-[#141516] text-[#0d253d] dark:text-[#f7f8f8] border border-[#e3e8ee] dark:border-[#23252a] disabled:opacity-40 font-bold hover:bg-[#eef2f7] dark:hover:bg-[#18191a] transition-colors motion-reduce:transition-none cursor-pointer flex items-center gap-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
            >
              <ChevronLeft className="w-4 h-4" aria-hidden="true" />
              <span>Prev</span>
            </button>

            {/* Page Number Pills */}
            <div className="flex items-center gap-1">
              {Array.from({ length: totalPages }, (_, i) => i + 1)
                .filter((page) => page === 1 || page === totalPages || Math.abs(page - currentPage) <= 2)
                .map((page, idx, arr) => {
                  const prev = arr[idx - 1];
                  return (
                    <React.Fragment key={page}>
                      {prev && page - prev > 1 && (
                        <span className="px-1 text-[#475569] dark:text-[#8a8f98]">…</span>
                      )}
                      <button
                        type="button"
                        onClick={() => setCurrentPage(page)}
                        className={`w-8 h-8 rounded-xl font-bold text-xs tabular-nums transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                          currentPage === page
                            ? "bg-[#533afd] text-white shadow-sm"
                            : "bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
                        }`}
                      >
                        {page}
                      </button>
                    </React.Fragment>
                  );
                })}
            </div>

            <button
              type="button"
              disabled={currentPage === totalPages}
              onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
              className="px-3 py-1.5 rounded-xl bg-[#f6f9fc] dark:bg-[#141516] text-[#0d253d] dark:text-[#f7f8f8] border border-[#e3e8ee] dark:border-[#23252a] disabled:opacity-40 font-bold hover:bg-[#eef2f7] dark:hover:bg-[#18191a] transition-colors motion-reduce:transition-none cursor-pointer flex items-center gap-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
            >
              <span>Next</span>
              <ChevronRight className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>}
        </div>
      )}

      {/* 4. ULTRA-PREMIUM CENTERED MASTER DOSSIER MODAL DIALOG */}
      <FacultyDetailModal
        selectedFaculty={selectedFaculty}
        selectedFacultyIndex={selectedFacultyIndex}
        filteredFacultyLength={filteredFaculty.length}
        onClose={() => setSelectedFacultyId(null)}
        onPrevFaculty={handlePrevFaculty}
        onNextFaculty={handleNextFaculty}
        onOpenEditModal={handleOpenEditModal}
        activeModalTab={activeModalTab}
        setActiveModalTab={setActiveModalTab}
        facultySchedule={facultySchedule}
        loadingSchedule={loadingSchedule}
        selectedSlotDetail={selectedSlotDetail}
        setSelectedSlotDetail={setSelectedSlotDetail}
        onCopySchedule={handleCopySchedule}
        onPrintSchedule={handlePrintSchedule}
        copiedToast={copiedToast}
        activeVersionLabel={activeVersionLabel}
        scheduleError={scheduleError}
        onRetrySchedule={() => setScheduleRequestNonce((value) => value + 1)}
        calendarDays={(() => {
          const grid = availabilityPeriodsByDay || globalAvailabilityGrid;
          return grid ? Object.keys(grid).filter((d) => (grid[d] || []).length > 0) : [];
        })()}
        calendarPeriods={(() => {
          const grid = availabilityPeriodsByDay || globalAvailabilityGrid;
          if (!grid) return [];
          const periods = new Set<number>();
          Object.values(grid).forEach((arr) => (arr || []).forEach((p) => { if (Number.isFinite(p) && p > 0) periods.add(p); }));
          return Array.from(periods).sort((a, b) => a - b);
        })()}
      />


      {/* 5. ULTRA-PREMIUM ADD / EDIT FACULTY MODAL */}
      <FacultyEditModal
        show={showEditModal}
        onClose={() => setShowEditModal(false)}
        editingFaculty={editingFaculty}
        formData={formData}
        setFormData={setFormData}
        onSave={handleSaveForm}
        onDelete={editingFaculty && onDeleteFaculty ? handleDeleteCurrentFaculty : undefined}
        isSaving={isSaving}
        isDeleting={isDeleting}
        mutationError={mutationError}
        availabilityPeriodsByDay={availabilityPeriodsByDay}
        availabilityScopeOptions={availabilityScopeOptions}
        availabilityScopeId={availabilityScopeId}
        onAvailabilityScopeChange={setAvailabilityScopeId}
        availabilityGridStatus={availabilityGridStatus}
        availabilityGridError={availabilityGridError || availabilityCatalogError}
        onAvailabilityChange={() => setAvailabilityTouched(true)}
        onFacultyLimitsChange={() => setFacultyLimitsTouched(true)}
      />

    </div>
  );
};
