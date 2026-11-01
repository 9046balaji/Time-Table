"use client";

import React, { useState, useEffect, useMemo } from "react";
import Link from "next/link";
import {
  Grid,
  Sparkles,
  AlertTriangle,
  Layers,
  UserCheck,
  Download,
  Loader2,
  RefreshCw,
  LayoutList,
  Bot,
  CheckCircle2,
  Wand2,
  Search,
  Calendar,
  Columns,
  Undo2,
  FileSpreadsheet,
  Printer,
  X,
  Maximize2,
  PanelRightOpen,
  PanelRightClose,
  Users,
  Building2,
  FlaskConical,
  ArrowRightLeft
} from "lucide-react";
import { TimetableGrid, SlotEntry } from "@/components/timetable/TimetableGrid";
import { SlotEditorModal } from "@/components/timetable/SlotEditorModal";
import { timetableApi } from "@/lib/api";


import { Faculty } from "@/lib/types";
import { useSolver } from "@/hooks/useSolver";
import { useSearchParams } from "next/navigation";
import { CompareView } from "@/components/schedule/CompareView";
import { FacultyScheduleView } from "@/components/schedule/FacultyScheduleView";
import { FreeVenueInspector } from "@/components/schedule/FreeVenueInspector";
import { VenueInspectorView } from "@/components/schedule/VenueInspectorView";
import { ScheduleToolbar } from "@/components/schedule/ScheduleToolbar";
import { StackScheduleView } from "@/components/schedule/StackScheduleView";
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

const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"];
const PERIODS_LIST = [1, 2, 3, 4, 5, 6, 7, 8];

export default function SchedulePage() {
  const [selectedSection, setSelectedSectionState] = useState("");
  const [compareSection, setCompareSection] = useState("");
  const [selectedCohort, setSelectedCohort] = useState("");
  const [entries, setEntries] = useState<SlotEntry[]>([]);
  const [compareEntries, setCompareEntries] = useState<SlotEntry[]>([]);
  const [cohortAllSlots, setCohortAllSlots] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [isSidePanelCollapsed, setIsSidePanelCollapsed] = useState(false);

  // Slot Editor Modal State
  const [editingSlot, setEditingSlot] = useState<SlotEntry | null>(null);
  const [isSlotEditorOpen, setIsSlotEditorOpen] = useState(false);
  const [roomList, setRoomList] = useState<any[]>([]);
  const [subjectList, setSubjectList] = useState<any[]>([]);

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
    saveActiveVersion(vId);
  };

  // Inspector Drawer State (Free Slot / Venue / Faculty Inspector)
  const [isInspectorOpen, setIsInspectorOpen] = useState(false);
  const [inspectDay, setInspectDay] = useState("MON");
  const [inspectPeriod, setInspectPeriod] = useState<number>(1);
  const [allVersionSlots, setAllVersionSlots] = useState<any[]>([]);
  const [inspectorRoomTypeFilter, setInspectorRoomTypeFilter] = useState<'ALL' | 'CLASSROOM' | 'LAB' | 'GPU'>('ALL');

  // Drag & Drop Toast / Undo state
  const [lastSwapHistory, setLastSwapHistory] = useState<{
    slotId: string;
    fromDay: string;
    fromPeriod: number;
    toDay: string;
    toPeriod: number;
  } | null>(null);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  const searchParams = useSearchParams();
  const urlVersionId = searchParams?.get("version_id");
  const urlSection = searchParams?.get("section");
  const urlAction = searchParams?.get("action");
  const urlMode = searchParams?.get("mode");
  const urlFacultyId = searchParams?.get("faculty_id");
  const { state: solverState, startSolver } = useSolver();
  const [facultyList, setFacultyList] = useState<Faculty[]>([]);
  const [selectedFacultyId, setSelectedFacultyIdState] = useState<number | null>(null);

  const setSelectedFacultyId = (facId: number | null) => {
    setSelectedFacultyIdState(facId);
    if (facId) saveState('vfstr_selected_faculty_id', String(facId), 'faculty_id');
  };

  const [facultyTimetableData, setFacultyTimetableData] = useState<any>(null);
  const [loadingFacultyTimetable, setLoadingFacultyTimetable] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);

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

  // Auto-launch solver if action=solve is passed in URL query param
  useEffect(() => {
    if (urlAction === "solve") {
      startSolver("CP-SAT");
    }
  }, [urlAction, startSolver]);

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
  const [sectionYearFilter, setSectionYearFilter] = useState<string>("ALL");
  const [sectionBranchFilter, setSectionBranchFilter] = useState<string>("ALL");
  const [sectionSortBy, setSectionSortBy] = useState<string>("NAME_ASC");

  // Load versions, faculty list, and sections list
  useEffect(() => {
    timetableApi.getSections().then(res => {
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

        const branch = activeName.includes('AIML') ? 'AIML' :
          activeName.includes('CSBS') ? 'CSBS' :
          activeName.includes('BS(DS)') ? 'BS(DS)' :
          activeName.includes('MSC(DS)') ? 'MSC(DS)' :
          activeName.includes('MTECH') ? 'MTECH' :
          activeName.includes('DS') ? 'DS' :
          activeName.includes('IOT') ? 'IOT' : 'CS';
        const year = activeName.startsWith('I ') ? 'I' : activeName.startsWith('II ') ? 'II' : activeName.startsWith('III ') ? 'III' : 'IV';
        setSelectedCohort(`${year}_${branch}`);
      }
    }).catch(() => {
      setDbSectionsList([]);
    });

    timetableApi.getVersions()
      .then(res => {
        const vList = Array.isArray(res.data) && res.data.length > 0 ? res.data : [];
        if (!vList.length) { setVersions([]); return; }

        // Sort versions: is_current first, then is_active, then highest slots_count, then ID desc
        const sortedVersions = [...vList].sort((a: any, b: any) => {
          const aCur = Boolean(a.is_current);
          const bCur = Boolean(b.is_current);
          if (aCur && !bCur) return -1;
          if (!aCur && bCur) return 1;
          const aAct = Boolean(a.is_active);
          const bAct = Boolean(b.is_active);
          if (aAct && !bAct) return -1;
          if (!aAct && bAct) return 1;
          const aSlots = a.slots_count || a.slots?.length || a.entries_count || 0;
          const bSlots = b.slots_count || b.slots?.length || b.entries_count || 0;
          if (bSlots !== aSlots) return bSlots - aSlots;
          return b.id - a.id;
        });
        setVersions(sortedVersions);

        const savedVersionId = getActiveVersion();
        const targetVId = urlVersionId || savedVersionId;

        if (targetVId) {
          const matched = sortedVersions.find((v: any) => String(v.id) === String(targetVId));
          if (matched) {
            setSelectedVersionIdState(matched.id);
            saveActiveVersion(matched.id);
            return;
          }
        }
        // Default: current or active version with the highest slots count
        const activeVer = sortedVersions.find((v: any) => v.is_current) || sortedVersions.find((v: any) => v.is_active) || sortedVersions[0];
        const defaultVerId = activeVer ? activeVer.id : sortedVersions[0].id;
        setSelectedVersionIdState(defaultVerId);
        saveActiveVersion(defaultVerId);
      })
      .catch(() => {
        setVersions([]);
      });

    timetableApi.getFaculty().then(res => {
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
      setFacultyList([]);
    });

    timetableApi.getRooms().then(res => {
      const rms = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setRoomList(rms);
      updateRoomsRuntimeCache(rms);
    }).catch(() => setRoomList([]));

    timetableApi.getSubjects().then(res => {
      const subs = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setSubjectList(subs);
      initializeSubjectCatalog();
    }).catch(() => setSubjectList([]));
  }, [urlVersionId]);

  // Fetch full timetable slots for selected version so ALL views (faculty, inspector, compare) have complete data
  // This fires immediately when versionId resolves — not deferred behind mode changes
  useEffect(() => {
    if (!selectedVersionId || selectedVersionId <= 0) return;
    timetableApi.getTimetable(selectedVersionId, 'ALL')
      .then((res) => {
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
      .catch(() => setAllVersionSlots([]));
  }, [selectedVersionId, urlSection]);

  // Roman numeral rank mapping for robust cohort sorting
  const ROMAN_YEAR_RANK: Record<string, number> = { I: 1, II: 2, III: 3, IV: 4 };

  // Helper to extract true academic year cohort from section name or properties
  const getSectionYearLevel = (s: any): string => {
    const sName = typeof s === 'string' ? s : (s?.name || s?.section_name || s?.sectionName || '');
    const cleanName = sName.trim().toUpperCase();
    if (cleanName.startsWith('IV') && (cleanName.length === 2 || /[\s\-_]/.test(cleanName[2]))) return 'IV';
    if (cleanName.startsWith('III') && (cleanName.length === 3 || /[\s\-_]/.test(cleanName[3]))) return 'III';
    if (cleanName.startsWith('II') && (cleanName.length === 2 || /[\s\-_]/.test(cleanName[2]))) return 'II';
    if (cleanName.startsWith('I') && (cleanName.length === 1 || /[\s\-_]/.test(cleanName[1]))) return 'I';

    if (typeof s === 'object' && s !== null) {
      const rawYear = String(s.year ?? '');
      const rawLevel = String(s.year_level ?? '');
      if (rawYear === '4' || rawLevel.includes('4')) return 'IV';
      if (rawYear === '3' || rawLevel.includes('3')) return 'III';
      if (rawYear === '2' || rawLevel.includes('2')) return 'II';
      if (rawYear === '1' || rawLevel.includes('1')) return 'I';
    }
    return 'II';
  };

  // Helper to extract true branch specialization from section name or properties
  const getSectionBranch = (s: any): string => {
    const sName = typeof s === 'string' ? s : (s?.name || s?.section_name || s?.sectionName || '');
    const cleanName = sName.trim().toUpperCase().replace(/\s+/g, '');
    if (cleanName.includes('BS(DS)')) return 'BS(DS)';
    if (cleanName.includes('MSC(DS)')) return 'MSC(DS)';
    if (cleanName.includes('MTECH') || cleanName.includes('M.TECH')) return 'M.TECH';
    if (cleanName.includes('CSBS')) return 'CSBS';
    if (cleanName.includes('AIML')) return 'AIML';
    if (cleanName.includes('IOT')) return 'IOT';
    if (cleanName.includes('DS')) return 'DS';
    if (cleanName.includes('CS')) return 'CS';
    return typeof s === 'object' && s?.branch ? String(s.branch).toUpperCase() : 'OTHER';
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
      if (sectionBranchFilter !== "ALL") {
        const cleanSName = sName.toUpperCase().replace(/\s+/g, '');
        const cleanFilter = sectionBranchFilter.toUpperCase().replace(/\s+/g, '');
        const matchesBranch = sBranch === sectionBranchFilter ||
                              cleanSName.includes(cleanFilter) ||
                              (sectionBranchFilter === "DS" && (sBranch === "DS" || sBranch === "BS(DS)" || sBranch === "MSC(DS)"));
        if (!matchesBranch) return false;
      }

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
      const rankA = ROMAN_YEAR_RANK[yearA] || 2;
      const rankB = ROMAN_YEAR_RANK[yearB] || 2;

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
        const sBranch = getSectionBranch(s);
        const sName = (typeof s === 'string' ? s : (s.name || s.section_name || "")).toUpperCase().replace(/\s+/g, '');
        const cleanFilter = sectionBranchFilter.toUpperCase().replace(/\s+/g, '');
        if (sBranch !== sectionBranchFilter && !sName.includes(cleanFilter) && !(sectionBranchFilter === "DS" && (sBranch === "BS(DS)" || sBranch === "MSC(DS)"))) {
          return false;
        }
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
      if (val !== "ALL") {
        const sBranch = getSectionBranch(s);
        const sName = (typeof s === 'string' ? s : (s.name || s.section_name || "")).toUpperCase().replace(/\s+/g, '');
        const cleanFilter = val.toUpperCase().replace(/\s+/g, '');
        if (sBranch !== val && !sName.includes(cleanFilter) && !(val === "DS" && (sBranch === "BS(DS)" || sBranch === "MSC(DS)"))) {
          return false;
        }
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

  // Active Section Sort handler that updates sort order AND auto-focuses the top section of the new order
  const handleSelectSectionSortBy = (newSort: string) => {
    setSectionSortBy(newSort);
    if (filteredAndSortedSections.length > 0) {
      const sorted = [...filteredAndSortedSections].sort((a, b) => {
        const nameA = typeof a === 'string' ? a : (a.name || a.section_name || String(a));
        const nameB = typeof b === 'string' ? b : (b.name || b.section_name || String(b));
        const yearA = getSectionYearLevel(a);
        const yearB = getSectionYearLevel(b);
        const rankA = ROMAN_YEAR_RANK[yearA] || 2;
        const rankB = ROMAN_YEAR_RANK[yearB] || 2;

        if (newSort === "NAME_ASC") return nameA.localeCompare(nameB, undefined, { numeric: true });
        if (newSort === "NAME_DESC") return nameB.localeCompare(nameA, undefined, { numeric: true });
        if (newSort === "YEAR_ASC") return (rankA - rankB) || nameA.localeCompare(nameB, undefined, { numeric: true });
        if (newSort === "YEAR_DESC") return (rankB - rankA) || nameA.localeCompare(nameB, undefined, { numeric: true });
        return 0;
      });
      const topSec = typeof sorted[0] === 'string' ? sorted[0] : (sorted[0].name || sorted[0].section_name || String(sorted[0]));
      if (topSec) {
        setSelectedSection(topSec);
        if (sorted.length > 1) {
          const secondSec = typeof sorted[1] === 'string' ? sorted[1] : (sorted[1].name || sorted[1].section_name || String(sorted[1]));
          setCompareSection(secondSec);
        }
      }
    }
  };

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



  // Fetch primary section slots
  useEffect(() => {
    if (!selectedVersionId || selectedVersionId <= 0) return;
    if (mode !== 'stack' && !selectedSection) return;

    if (mode === 'matrix' || mode === 'stack' || mode === 'compare') {
      setLoading(true);
      const targetSecName = mode === 'stack' ? 'ALL' : selectedSection;
      timetableApi.getTimetable(selectedVersionId, targetSecName)
        .then((res) => {
          const rawSlots = res.data.slots || res.data.entries || [];
          setCohortAllSlots(rawSlots);
          setEntries(mapRawSlotsToSlotEntries(rawSlots));
        })
        .catch((err) => {
          console.error("Failed to load primary section slots:", err);
          setEntries([]);
        })
        .finally(() => setLoading(false));
    }
  }, [selectedSection, selectedVersionId, mode]);

  // Fetch comparison section slots when in compare mode
  useEffect(() => {
    if (!selectedVersionId || selectedVersionId <= 0) return;
    if (mode === 'compare' && compareSection) {
      timetableApi.getTimetable(selectedVersionId, compareSection)
        .then((res) => {
          const rawSlots = res.data.slots || res.data.entries || [];
          setCompareEntries(mapRawSlotsToSlotEntries(rawSlots));
        })
        .catch((err) => {
          console.error("Failed to load compare section slots:", err);
          setCompareEntries([]);
        });
    }
  }, [compareSection, selectedVersionId, mode]);

  // Fetch faculty timetable slots — pre-fetched on facultyId/versionId change regardless of mode
  // so data is ready instantly when user switches to faculty view
  useEffect(() => {
    if (!selectedVersionId || selectedVersionId <= 0) return;
    if (!selectedFacultyId) return;
    setLoadingFacultyTimetable(true);
    timetableApi.getFacultyTimetable(selectedFacultyId, selectedVersionId)
      .then((res) => {
        setFacultyTimetableData(res.data);
      })
      .catch((err) => {
        console.error("Failed to load faculty timetable:", err);
        setFacultyTimetableData(null);
      })
      .finally(() => setLoadingFacultyTimetable(false));
  }, [selectedFacultyId, selectedVersionId]);

  // Drag-and-Drop Slot Swap Handler with Live Pre-Validation & Optimistic Rollback
  const handleSlotSwap = async (draggedEntryId: string, targetDay: string, targetPeriod: number) => {
    const targetEntry = entries.find((e) => e.id === draggedEntryId);
    if (!targetEntry) return;

    const oldDay = targetEntry.day;
    const oldPeriod = targetEntry.period;

    // Optimistic Update
    setEntries((prevEntries) => {
      const idx = prevEntries.findIndex((e) => e.id === draggedEntryId);
      if (idx === -1) return prevEntries;
      const updated = [...prevEntries];
      updated[idx] = { ...targetEntry, day: targetDay as any, period: targetPeriod };
      return updated;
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

      if (valRes && valRes.data && valRes.data.is_valid === false) {
        // Rollback Optimistic Change on Conflict
        setEntries((prevEntries) => {
          const idx = prevEntries.findIndex((e) => e.id === draggedEntryId);
          if (idx === -1) return prevEntries;
          const reverted = [...prevEntries];
          reverted[idx] = { ...targetEntry, day: oldDay, period: oldPeriod, hasClash: true, clashReason: valRes.data.conflict_reason };
          return reverted;
        });
        setToastMessage(`⚠️ Conflict Detected: ${valRes.data.conflict_reason || "Room or Faculty double-booked"}. Slot swap rolled back!`);
        setTimeout(() => setToastMessage(null), 5000);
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

      if (updateRes?.data && (updateRes.data.success === false || updateRes.data.status === "conflict")) {
        // Rollback Optimistic Change on Conflict
        setEntries((prevEntries) => {
          const idx = prevEntries.findIndex((e) => e.id === draggedEntryId);
          if (idx === -1) return prevEntries;
          const reverted = [...prevEntries];
          reverted[idx] = { ...targetEntry, day: oldDay, period: oldPeriod, hasClash: true, clashReason: updateRes.data.message };
          return reverted;
        });
        setToastMessage(`⚠️ Cannot move: ${updateRes.data.message || "Conflict detected with another room or faculty"}. Changes rolled back!`);
        setTimeout(() => setToastMessage(null), 5000);
        return;
      }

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
        })
        .catch(() => {});

      setToastMessage(`✅ Successfully moved ${targetEntry.subjectCode} to ${targetDay} Period ${targetPeriod}.`);
      setTimeout(() => setToastMessage(null), 4000);
    } catch (err) {
      // Rollback on Network / Server Error
      setEntries((prevEntries) => {
        const idx = prevEntries.findIndex((e) => e.id === draggedEntryId);
        if (idx === -1) return prevEntries;
        const reverted = [...prevEntries];
        reverted[idx] = { ...targetEntry, day: oldDay, period: oldPeriod };
        return reverted;
      });
      setToastMessage(`❌ Error saving slot move: ${(err as any)?.response?.data?.detail || "Changes rolled back."}`);
      setTimeout(() => setToastMessage(null), 4000);
    }
  };

  // Undo Last Swap
  const handleUndoSwap = () => {
    if (!lastSwapHistory) return;
    setEntries((prev) => {
      const idx = prev.findIndex((e) => e.id === lastSwapHistory.slotId);
      if (idx === -1) return prev;
      const updated = [...prev];
      updated[idx] = {
        ...updated[idx],
        day: lastSwapHistory.fromDay as any,
        period: lastSwapHistory.fromPeriod
      };
      return updated;
    });
    setToastMessage(`Reverted slot swap back to ${lastSwapHistory.fromDay} Period ${lastSwapHistory.fromPeriod}`);
    setLastSwapHistory(null);
    setTimeout(() => setToastMessage(null), 4000);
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
    const slots = allVersionSlots.length > 0 ? allVersionSlots : cohortAllSlots;
    for (const s of slots) {
      const fids: any[] = Array.isArray(s.faculty_ids)
        ? s.faculty_ids
        : s.faculty_id
        ? [s.faculty_id]
        : [];

      const secName = String(s.section || s.section_name || s.sectionName || "").toUpperCase();
      let sBranch = "AIML";
      if (secName.includes("CSBS")) sBranch = "CSBS";
      else if (secName.includes("BS(DS)") || secName.includes("BS (DS)")) sBranch = "DS";
      else if (secName.includes("MSC(DS)") || secName.includes("MSC (DS)")) sBranch = "DS";
      else if (secName.includes("MTECH") || secName.includes("M.TECH")) sBranch = "DS";
      else if (secName.includes("DS")) sBranch = "DS";
      else if (secName.includes("IOT")) sBranch = "IOT";
      else if (secName.includes("CS")) sBranch = "CS";
      else if (secName.includes("AIML")) sBranch = "AIML";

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
  }, [allVersionSlots, cohortAllSlots]);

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
      // Department / Specialization filter: support department name or taught branch specialization
      if (facultyDeptFilter !== "ALL") {
        if (facultyDeptFilter === "ACSE") {
          const dept = (f.department || (f.dept_id === 1 ? "ACSE" : "")).toUpperCase();
          if (!dept.includes("ACSE")) return false;
        } else {
          // For AIML, DS, CSBS: Check if instructor teaches in sections of that branch or has branch in metadata
          const taughtBranches = facultyBranchesMap.get(f.id);
          const hasTaught = taughtBranches ? taughtBranches.has(facultyDeptFilter) : false;
          const dept = (f.department || "").toUpperCase();
          const desig = (f.designation || "").toUpperCase();
          const matchesMeta = dept.includes(facultyDeptFilter) || desig.includes(facultyDeptFilter);
          if (!hasTaught && !matchesMeta) return false;
        }
      }
      return true;
    });

    return list.sort((a, b) => {
      if (facultySortBy === "NAME_ASC") return a.name.localeCompare(b.name);
      if (facultySortBy === "NAME_DESC") return b.name.localeCompare(a.name);
      if (facultySortBy === "HOURS_DESC") return b.hours - a.hours;
      if (facultySortBy === "HOURS_ASC") return a.hours - b.hours;
      // Default: prioritize faculty with active teaching hours first, then alphabetical
      if (b.hours !== a.hours) return b.hours - a.hours;
      return a.name.localeCompare(b.name);
    });
  }, [facultyList, facultyHoursMap, facultyBranchesMap, facultySearchQuery, facultyCadreFilter, facultyDeptFilter, facultySortBy]);

  // Auto-sync selectedFacultyId if current selection is filtered out
  useEffect(() => {
    if (processedFacultyList.length > 0) {
      const exists = processedFacultyList.some((f) => f.id === selectedFacultyId);
      if (!exists) {
        setSelectedFacultyId(processedFacultyList[0].id);
      }
    }
  }, [processedFacultyList, selectedFacultyId]);

  // Active Faculty Sort handler that updates sort order AND auto-focuses the top faculty of the new order
  const handleSelectFacultySortBy = (newSort: string) => {
    setFacultySortBy(newSort);
    if (processedFacultyList.length > 0) {
      const sorted = [...processedFacultyList].sort((a, b) => {
        if (newSort === "NAME_ASC") return a.name.localeCompare(b.name);
        if (newSort === "NAME_DESC") return b.name.localeCompare(a.name);
        if (newSort === "HOURS_DESC") return b.hours - a.hours;
        if (newSort === "HOURS_ASC") return a.hours - b.hours;
        if (b.hours !== a.hours) return b.hours - a.hours;
        return a.name.localeCompare(b.name);
      });
      if (sorted[0] && sorted[0].id !== selectedFacultyId) {
        setSelectedFacultyId(sorted[0].id);
      }
    }
  };
  // Active entries filtered strictly to selectedSection with instant fallback to allVersionSlots
  const activeEntries = useMemo(() => {
    if (!selectedSection) return [];
    const targetClean = selectedSection.replace(/[\s\-]/g, '').toUpperCase();

    // 1. If entries are loaded and match selectedSection
    const matchingEntries = entries.filter((e) => {
      const sec = String((e as any).section || e.sectionName || '').replace(/[\s\-]/g, '').toUpperCase();
      return !sec || sec === targetClean;
    });
    if (matchingEntries.length > 0 && (mode !== 'stack' || matchingEntries.length < entries.length)) {
      return matchingEntries;
    }

    // 2. Instant slice from pre-fetched allVersionSlots
    if (allVersionSlots.length > 0) {
      const filtered = allVersionSlots.filter((s: any) => {
        const sec = String(s.section || s.section_name || '').replace(/[\s\-]/g, '').toUpperCase();
        return sec === targetClean;
      });
      if (filtered.length > 0) return mapRawSlotsToSlotEntries(filtered);
    }
    return matchingEntries.length > 0 ? matchingEntries : entries;
  }, [entries, allVersionSlots, selectedSection, mode]);

  const activeCompareEntries = useMemo(() => {
    if (!compareSection) return [];
    const targetClean = compareSection.replace(/[\s\-]/g, '').toUpperCase();

    const matching = compareEntries.filter((e) => {
      const sec = String((e as any).section || e.sectionName || '').replace(/[\s\-]/g, '').toUpperCase();
      return !sec || sec === targetClean;
    });
    if (matching.length > 0) return matching;

    if (allVersionSlots.length > 0) {
      const filtered = allVersionSlots.filter((s: any) => {
        const sec = String(s.section || s.section_name || '').replace(/[\s\-]/g, '').toUpperCase();
        return sec === targetClean;
      });
      if (filtered.length > 0) return mapRawSlotsToSlotEntries(filtered);
    }
    return compareEntries;
  }, [compareEntries, allVersionSlots, compareSection]);

  // Comparative Intelligence between selectedSection and compareSection
  const comparisonInsights = useMemo(() => {
    if (mode !== 'compare') return null;
    return computeComparisonInsights(activeEntries, activeCompareEntries);
  }, [mode, activeEntries, activeCompareEntries]);

  // Interactive Cell Click & Slot Editor Handlers
  const handleCellClick = (slot: SlotEntry) => {
    setEditingSlot(slot);
    setIsSlotEditorOpen(true);
  };

  const handleSaveSlotModal = async (updatedData: any) => {
    try {
      const res = await timetableApi.updateSlot(updatedData);
      if (res?.data && (res.data.success === false || res.data.status === "conflict")) {
        setToastMessage(`⚠️ ${res.data.message || "Failed to update slot due to room/faculty conflict"}`);
        setTimeout(() => setToastMessage(null), 5000);
        return;
      }
      setToastMessage(`Updated slot for ${updatedData.section_name} on ${updatedData.day} Period ${updatedData.period}`);
      setTimeout(() => setToastMessage(null), 4000);

      // Refresh slots for current section
      const targetSecName = mode === 'stack' ? 'ALL' : selectedSection;
      const refRes = await timetableApi.getTimetable(selectedVersionId, targetSecName);
      const rawSlots = refRes.data.slots || refRes.data.entries || [];
      setCohortAllSlots(rawSlots);
      setEntries(mapRawSlotsToSlotEntries(rawSlots));

      // Refresh global version slots for Inspector
      timetableApi.getTimetable(selectedVersionId, 'ALL')
        .then((allRes) => {
          const allRaw = allRes.data.slots || allRes.data.entries || (Array.isArray(allRes.data) ? allRes.data : []);
          setAllVersionSlots(allRaw);
        })
        .catch(() => {});
    } catch (err) {
      console.error("Failed to update slot:", err);
      setToastMessage(`❌ Failed to update slot: ${(err as any)?.response?.data?.detail || "Network/Server Error"}`);
      setTimeout(() => setToastMessage(null), 5000);
    }
  };

  const handleDeleteSlotModal = async (entryId: string) => {
    try {
      if (entryId && !entryId.startsWith("slot_") && !isNaN(Number(entryId))) {
        await timetableApi.deleteSlot(Number(entryId), selectedVersionId);
      }
    } catch (err) {
      console.error("Failed to delete slot from backend:", err);
    }
    setEntries(prev => prev.filter(e => e.id !== entryId));
    setCohortAllSlots(prev => prev.filter(e => String(e.id) !== String(entryId)));
    setAllVersionSlots(prev => prev.filter((e: any) => String(e.id) !== String(entryId)));
    setToastMessage("Slot assignment cleared.");
    setTimeout(() => setToastMessage(null), 4000);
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
      link.setAttribute('download', `VFSTR_V${selectedVersionId}_Schedule_${fnameClean}.pdf`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      console.error('Failed to download faculty PDF', err);
    } finally {
      setDownloadingPdf(false);
    }
  };

  // Cohort→Sections map built dynamically from DB sections list — no hardcoded section names
  const cohortSectionsMap = useMemo(() => {
    const map: Record<string, string[]> = {};
    dbSectionsList.forEach((s: any) => {
      const sName: string = s.name || s.section_name || '';
      const yearLevel: string = s.year_level ? String(s.year_level) : '';
      const yearNum: string = s.year ? String(s.year) : '';
      const branch: string = s.branch || (
        sName.includes('AIML') ? 'AIML' :
        sName.includes('CSBS') ? 'CSBS' :
        sName.includes('BS(DS)') ? 'BS(DS)' :
        sName.includes('MSC(DS)') ? 'MSC(DS)' :
        sName.includes('MTECH') ? 'MTECH' :
        sName.includes('DS') ? 'DS' :
        sName.includes('IOT') ? 'IOT' :
        sName.includes('CS') ? 'CS' : 'OTHER'
      );
      const year: string = (yearNum === '1' || yearLevel.includes('1') || sName.startsWith('I ')) ? 'I' :
        (yearNum === '2' || yearLevel.includes('2') || sName.startsWith('II ')) ? 'II' :
        (yearNum === '3' || yearLevel.includes('3') || sName.startsWith('III ')) ? 'III' :
        (yearNum === '4' || yearLevel.includes('4') || sName.startsWith('IV ')) ? 'IV' : 'II';
      const key = `${year}_${branch}`;
      if (!map[key]) map[key] = [];
      map[key].push(sName);
    });
    return map;
  }, [dbSectionsList]);

  const stackSections = cohortSectionsMap[selectedCohort] || Object.values(cohortSectionsMap)[0] || [];

  return (
    <div className="space-y-2 w-full max-w-full pb-4">

      {/* Floating Toast Notification */}
      {toastMessage && (
        <div className="fixed bottom-6 right-6 z-50 bg-slate-900 text-white px-4 py-3 rounded-xl shadow-2xl border border-slate-700 flex items-center gap-3 animate-in slide-in-from-bottom-5 duration-300">
          <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
          <span className="text-xs font-semibold">{toastMessage}</span>
          {lastSwapHistory && (
            <button
              onClick={handleUndoSwap}
              className="px-2.5 py-1 bg-blue-600 hover:bg-blue-500 rounded-lg text-[11px] font-bold flex items-center gap-1 text-white shadow-sm"
            >
              <Undo2 className="w-3 h-3" /> Undo
            </button>
          )}
          <button onClick={() => setToastMessage(null)} className="text-slate-400 hover:text-white text-xs font-bold ml-1">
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
        onOpenInspector={() => setMode('inspector')}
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

      {/* MODE 1: SINGLE SECTION MATRIX GRID — FULL 100% WIDTH */}
      {mode === 'matrix' && (
        <div className="space-y-1.5 w-full">


          {/* Full-Width Master Timetable Matrix */}
          <div className="w-full">
            {loading && activeEntries.length === 0 ? (
              <div className="w-full h-80 rounded-3xl border border-slate-200 bg-white flex flex-col items-center justify-center text-slate-400 gap-2">
                <Loader2 className="w-8 h-8 animate-spin text-blue-600" />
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
          versions={versions}
          selectedVersionId={selectedVersionId}
          onSelectVersionId={setSelectedVersionId}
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
        />
      )}

      {/* SLIDE-OVER FREE VENUE & FACULTY INSPECTOR DRAWER */}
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
        sectionsList={filteredAndSortedSections}
        facultyList={facultyList}
        roomList={roomList}
        subjectList={subjectList}
        cohortAllSlots={cohortAllSlots}
        onSaveSlot={handleSaveSlotModal}
        onDeleteSlot={handleDeleteSlotModal}
      />

    </div>
  );
}
