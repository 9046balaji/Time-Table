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
import { SectionSolverRibbon } from "@/components/schedule/SectionSolverRibbon";
import { StackScheduleView } from "@/components/schedule/StackScheduleView";
import {
  mapRawSlotsToSlotEntries,
  getFacultyGridEntries,
  computeComparisonInsights,
  computeFreeRoomsAndFaculty,
  exportICalFeed,
} from "@/components/schedule/scheduleUtils";

const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"];
const PERIODS_LIST = [1, 2, 3, 4, 5, 6, 7, 8];

export default function SchedulePage() {
  const [selectedSection, setSelectedSection] = useState("II AIML-A");
  const [compareSection, setCompareSection] = useState("II AIML-B");
  const [compareViewType, setCompareViewType] = useState<'interleaved' | 'sideBySide'>('interleaved');
  const [selectedCohort, setSelectedCohort] = useState("II_AIML");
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
  const [selectedVersionId, setSelectedVersionId] = useState<number>(12);

  // View modes: matrix | stack | faculty | compare | inspector
  const [mode, setMode] = useState<'matrix' | 'stack' | 'faculty' | 'compare' | 'inspector'>('matrix');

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
  const { state: solverState, startSolver } = useSolver();
  const [facultyList, setFacultyList] = useState<Faculty[]>([]);
  const [selectedFacultyId, setSelectedFacultyId] = useState<number | null>(null);
  const [facultyTimetableData, setFacultyTimetableData] = useState<any>(null);
  const [loadingFacultyTimetable, setLoadingFacultyTimetable] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);

  // Auto-select section if passed in URL query param
  useEffect(() => {
    if (urlSection) {
      setSelectedSection(decodeURIComponent(urlSection));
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
  const [inspectorSortBy, setInspectorSortBy] = useState<"CODE_ASC" | "CAPACITY_DESC">("CODE_ASC");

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
    }).catch(() => {
      setDbSectionsList([]);
    });

    timetableApi.getVersions()
      .then(res => {
        const vList = Array.isArray(res.data) && res.data.length > 0 ? res.data : [
          { id: 46, version_label: 'V7', effective_date: '17-08-2026', hard_violations_count: 14, notes: 'Official VFSTR ACSE Timetable Version 7 (W.e.f 17-08-2026)', slots_count: 1667 }
        ];

        // Sort versions: V7 first (latest official), then V5, V3, then by slot count desc
        const sortedVersions = [...vList].sort((a: any, b: any) => {
          if (a.version_label === 'V7') return -1;
          if (b.version_label === 'V7') return 1;
          if (a.is_active && !b.is_active) return -1;
          if (!a.is_active && b.is_active) return 1;
          if (a.version_label === 'V5') return -1;
          if (b.version_label === 'V5') return 1;
          if (a.version_label === 'V3') return -1;
          if (b.version_label === 'V3') return 1;
          return (b.slots_count || 0) - (a.slots_count || 0);
        });
        setVersions(sortedVersions);

        if (urlVersionId) {
          const matched = sortedVersions.find((v: any) => String(v.id) === String(urlVersionId));
          if (matched) {
            setSelectedVersionId(matched.id);
            return;
          }
        }
        // Default: V7 (latest official), or first active version with most slots
        const v7 = sortedVersions.find((v: any) => v.version_label === 'V7' || v.is_active);
        setSelectedVersionId(v7 ? v7.id : sortedVersions[0].id);
      })
      .catch(() => {
        setVersions([
          { id: 46, version_label: 'V7', effective_date: '17-08-2026', hard_violations_count: 14, notes: 'Official VFSTR ACSE Timetable V7', slots_count: 1667 }
        ]);
        setSelectedVersionId(46);
      });

    timetableApi.getFaculty().then(res => {
      const facs = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setFacultyList(facs);
      if (facs.length > 0) {
        const topFac = facs.find((f: any) => f.name.includes("Srikantha") || f.name.includes("Srinivasa") || f.name.includes("Sudha")) || facs[0];
        setSelectedFacultyId(topFac.id);
      }
    });

    timetableApi.getRooms().then(res => {
      const rms = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setRoomList(rms);
    }).catch(() => setRoomList([]));

    timetableApi.getSubjects().then(res => {
      const subs = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setSubjectList(subs);
    }).catch(() => setSubjectList([]));
  }, [urlVersionId]);

  // Fetch full timetable slots for selected version so all views have complete data
  useEffect(() => {
    if (selectedVersionId) {
      timetableApi.getTimetable(selectedVersionId, 'ALL')
        .then((res) => {
          const rawSlots = res.data.slots || res.data.entries || (Array.isArray(res.data) ? res.data : []);
          setAllVersionSlots(rawSlots);
        })
        .catch(() => setAllVersionSlots([]));
    }
  }, [selectedVersionId]);

  // Filtered & Sorted Sections List
  const filteredAndSortedSections = useMemo(() => {
    const defaultCatalog = [
      { id: 1, name: "II AIML-A", year: "II", branch: "AIML" },
      { id: 2, name: "II AIML-B", year: "II", branch: "AIML" },
      { id: 3, name: "II AIML-C", year: "II", branch: "AIML" },
      { id: 4, name: "II AIML-D", year: "II", branch: "AIML" },
      { id: 5, name: "II AIML-E", year: "II", branch: "AIML" },
      { id: 6, name: "II AIML-F", year: "II", branch: "AIML" },
      { id: 7, name: "II AIML-G", year: "II", branch: "AIML" },
      { id: 8, name: "II AIML-H", year: "II", branch: "AIML" },
      { id: 9, name: "II AIML-I", year: "II", branch: "AIML" },
      { id: 10, name: "II AIML-J", year: "II", branch: "AIML" },
      { id: 11, name: "II AIML-K", year: "II", branch: "AIML" },
      { id: 12, name: "II AIML-L", year: "II", branch: "AIML" },
      { id: 13, name: "III AIML-A", year: "III", branch: "AIML" },
      { id: 14, name: "III AIML-B", year: "III", branch: "AIML" },
      { id: 15, name: "III AIML-C", year: "III", branch: "AIML" },
      { id: 16, name: "III AIML-D", year: "III", branch: "AIML" },
      { id: 17, name: "III AIML-E", year: "III", branch: "AIML" },
      { id: 18, name: "III AIML-F", year: "III", branch: "AIML" },
      { id: 19, name: "III AIML-G", year: "III", branch: "AIML" },
      { id: 20, name: "IV AIML-A", year: "IV", branch: "AIML" },
      { id: 21, name: "IV AIML-B", year: "IV", branch: "AIML" },
      { id: 22, name: "IV AIML-C", year: "IV", branch: "AIML" },
      { id: 23, name: "IV AIML-D", year: "IV", branch: "AIML" },
      { id: 24, name: "IV AIML-E", year: "IV", branch: "AIML" },
      { id: 25, name: "II BS(DS)", year: "II", branch: "BS(DS)" },
      { id: 26, name: "III BS(DS)", year: "III", branch: "BS(DS)" },
      { id: 27, name: "II CS-A", year: "II", branch: "CS" },
      { id: 28, name: "II CS-B", year: "II", branch: "CS" },
      { id: 29, name: "III CS", year: "III", branch: "CS" },
      { id: 30, name: "IV CS", year: "IV", branch: "CS" },
      { id: 31, name: "II CSBS", year: "II", branch: "CSBS" },
      { id: 32, name: "III CSBS", year: "III", branch: "CSBS" },
      { id: 33, name: "IV - CSBS", year: "IV", branch: "CSBS" },
      { id: 34, name: "II DS-A", year: "II", branch: "DS" },
      { id: 35, name: "II DS-B", year: "II", branch: "DS" },
      { id: 36, name: "III DS-A", year: "III", branch: "DS" },
      { id: 37, name: "III DS-B", year: "III", branch: "DS" },
      { id: 38, name: "IV DS", year: "IV", branch: "DS" },
      { id: 39, name: "II IOT", year: "II", branch: "IOT" },
      { id: 40, name: "III IOT", year: "III", branch: "IOT" },
      { id: 41, name: "II MSC (DS)", year: "II", branch: "MSC(DS)" },
      { id: 42, name: "sec1", year: "IV", branch: "CS" },
      { id: 43, name: "sec2", year: "IV", branch: "CS" },
      { id: 44, name: "sec3", year: "IV", branch: "CS" },
      { id: 45, name: "sec4", year: "IV", branch: "CS" },
      { id: 46, name: "sec5", year: "IV", branch: "CS" },
      { id: 47, name: "sec6", year: "IV", branch: "CS" },
      { id: 48, name: "sec7", year: "IV", branch: "CS" },
      { id: 49, name: "sec8", year: "IV", branch: "CS" },
      { id: 50, name: "sec9", year: "IV", branch: "CS" },
      { id: 51, name: "sec10", year: "IV", branch: "CS" },
      { id: 52, name: "sec11", year: "IV", branch: "CS" },
      { id: 53, name: "sec12", year: "IV", branch: "CS" },
      { id: 54, name: "sec13", year: "IV", branch: "CS" },
      { id: 55, name: "sec14", year: "IV", branch: "CS" },
      { id: 56, name: "sec15", year: "IV", branch: "CS" },
      { id: 57, name: "sec16", year: "IV", branch: "CS" },
      { id: 58, name: "sec17", year: "IV", branch: "CS" },
      { id: 59, name: "sec18", year: "IV", branch: "CS" },
      { id: 60, name: "sec19", year: "IV", branch: "CS" },
    ];


    let rawList = dbSectionsList.length > 0 ? dbSectionsList : defaultCatalog;

    let filtered = rawList.filter((s) => {
      const sName = typeof s === 'string' ? s : (s.name || s.section_name || String(s));
      
      let sYear = typeof s === 'object' && (s.year_level || s.year || s.label) ? String(s.year_level || s.year || s.label) : "";
      if (!sYear || sYear === "undefined") {
        if (sName.includes("II ") || sName.startsWith("II")) sYear = "II";
        else if (sName.includes("III ") || sName.startsWith("III")) sYear = "III";
        else if (sName.includes("IV ") || sName.startsWith("IV")) sYear = "IV";
        else sYear = "II";
      } else if (sYear === "2") sYear = "II";
      else if (sYear === "3") sYear = "III";
      else if (sYear === "4") sYear = "IV";

      let sBranch = typeof s === 'object' && s.branch ? String(s.branch) : "";
      if (!sBranch || sBranch === "undefined") {
        if (sName.includes("AIML")) sBranch = "AIML";
        else if (sName.includes("CSBS")) sBranch = "CSBS";
        else if (sName.includes("CS")) sBranch = "CS";
        else if (sName.includes("DS")) sBranch = "DS";
        else if (sName.includes("IOT")) sBranch = "IOT";
        else sBranch = "AIML";
      }

      if (sectionYearFilter !== "ALL" && !sYear.includes(sectionYearFilter) && !sName.includes(sectionYearFilter)) return false;
      if (sectionBranchFilter !== "ALL" && !sBranch.includes(sectionBranchFilter) && !sName.includes(sectionBranchFilter)) return false;
      return true;
    });

    if (filtered.length === 0) {
      filtered = rawList.filter((s) => {
        const sName = typeof s === 'string' ? s : (s.name || s.section_name || String(s));
        if (sectionYearFilter !== "ALL" && !sName.includes(sectionYearFilter)) return false;
        return true;
      });
    }

    if (filtered.length === 0) {
      filtered = defaultCatalog;
    }

    return filtered.sort((a, b) => {
      const nameA = typeof a === 'string' ? a : (a.name || a.section_name || String(a));
      const nameB = typeof b === 'string' ? b : (b.name || b.section_name || String(b));
      const yearA = typeof a === 'object' && a.year ? String(a.year) : "";
      const yearB = typeof b === 'object' && b.year ? String(b.year) : "";

      if (sectionSortBy === "NAME_ASC") return nameA.localeCompare(nameB, undefined, { numeric: true });
      if (sectionSortBy === "NAME_DESC") return nameB.localeCompare(nameA, undefined, { numeric: true });
      if (sectionSortBy === "YEAR_ASC") return yearA.localeCompare(yearB) || nameA.localeCompare(nameB, undefined, { numeric: true });
      if (sectionSortBy === "YEAR_DESC") return yearB.localeCompare(yearA) || nameA.localeCompare(nameB, undefined, { numeric: true });
      return 0;
    });
  }, [dbSectionsList, sectionYearFilter, sectionBranchFilter, sectionSortBy]);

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

  // Fetch faculty timetable slots
  useEffect(() => {
    if (mode === 'faculty' && selectedFacultyId) {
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
    }
  }, [selectedFacultyId, selectedVersionId, mode]);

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
      timetableApi.updateSlot({
        entry_id: draggedEntryId,
        version_id: selectedVersionId,
        day: targetDay,
        period: targetPeriod,
        section_name: selectedSection,
        subject_code: targetEntry.subjectCode,
        room_code: targetEntry.roomCode,
        faculty_names: facNames,
      }).catch(() => null);

      setLastSwapHistory({
        slotId: draggedEntryId,
        fromDay: oldDay,
        fromPeriod: oldPeriod,
        toDay: targetDay,
        toPeriod: targetPeriod
      });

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
      setToastMessage(`❌ Error saving slot move. Changes rolled back.`);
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

  // Free Slot & Room Inspector Calculation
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

  // Sorted & Filtered Faculty List for Faculty Schedules View
  const processedFacultyList = useMemo(() => {
    let list = facultyList.filter((f) => {
      // Search query
      if (facultySearchQuery) {
        const q = facultySearchQuery.toLowerCase();
        const matches = f.name.toLowerCase().includes(q) || (f.employee_id || "").toLowerCase().includes(q);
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
      // Department filter
      if (facultyDeptFilter !== "ALL") {
        const dept = (f.department || "").toUpperCase();
        if (!dept.includes(facultyDeptFilter.toUpperCase())) return false;
      }
      return true;
    });

    return list.sort((a, b) => {
      if (facultySortBy === "NAME_ASC") return a.name.localeCompare(b.name);
      if (facultySortBy === "NAME_DESC") return b.name.localeCompare(a.name);
      if (facultySortBy === "HOURS_DESC") return (b.current_weekly_hours || 12) - (a.current_weekly_hours || 12);
      if (facultySortBy === "HOURS_ASC") return (a.current_weekly_hours || 12) - (b.current_weekly_hours || 12);
      return 0;
    });
  }, [facultyList, facultySearchQuery, facultyCadreFilter, facultyDeptFilter, facultySortBy]);

  // Auto-sync selectedFacultyId if current selection is filtered out
  useEffect(() => {
    if (processedFacultyList.length > 0) {
      const exists = processedFacultyList.some((f) => f.id === selectedFacultyId);
      if (!exists) {
        setSelectedFacultyId(processedFacultyList[0].id);
      }
    }
  }, [processedFacultyList, selectedFacultyId]);
  // Instant fallback active entries derived from allVersionSlots if direct fetch is pending or section changed
  const activeEntries = useMemo(() => {
    if (entries.length > 0) return entries;
    if (allVersionSlots.length > 0 && selectedSection) {
      const targetClean = selectedSection.replace(/[\s\-]/g, '').toUpperCase();
      const filtered = allVersionSlots.filter((s: any) => {
        const sec = String(s.section || s.section_name || '').replace(/[\s\-]/g, '').toUpperCase();
        return sec === targetClean;
      });
      if (filtered.length > 0) return mapRawSlotsToSlotEntries(filtered);
    }
    return entries;
  }, [entries, allVersionSlots, selectedSection]);

  const activeCompareEntries = useMemo(() => {
    if (compareEntries.length > 0) return compareEntries;
    if (allVersionSlots.length > 0 && compareSection) {
      const targetClean = compareSection.replace(/[\s\-]/g, '').toUpperCase();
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
      await timetableApi.updateSlot(updatedData);
      setToastMessage(`Updated slot for ${updatedData.section_name} on ${updatedData.day} Period ${updatedData.period}`);
      setTimeout(() => setToastMessage(null), 4000);

      // Refresh slots
      const targetSecName = mode === 'stack' ? 'ALL' : selectedSection;
      const res = await timetableApi.getTimetable(selectedVersionId, targetSecName);
      const rawSlots = res.data.slots || res.data.entries || [];
      setCohortAllSlots(rawSlots);
      setEntries(mapRawSlotsToSlotEntries(rawSlots));
    } catch (err) {
      console.error("Failed to update slot:", err);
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
      const res = await timetableApi.exportSectionPdfs(selectedVersionId);
      const url = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `Timetable_${selectedSection}.pdf`);
      document.body.appendChild(link);
      link.click();
      link.remove();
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
    } catch (err) {
      console.error('Failed to download faculty PDF', err);
    } finally {
      setDownloadingPdf(false);
    }
  };

  const cohortSectionsMap: Record<string, string[]> = {
    "II_AIML": ["II AIML-A", "II AIML-B", "II AIML-C", "II AIML-D", "II AIML-E", "II AIML-F", "II AIML-G", "II AIML-H", "II AIML-I", "II AIML-J"],
    "III_AIML": ["III AIML-A", "III AIML-B", "III AIML-C", "III AIML-D", "III AIML-E", "III AIML-F", "III AIML-G"],
    "IV_AIML": ["IV AIML-A", "IV AIML-B", "IV AIML-C", "IV AIML-D", "IV AIML-E"],
    "OTHER": ["II CS-A", "II CS-B", "III CS", "IV CS", "II DS-A", "II DS-B", "III DS-A", "III DS-B", "IV DS"]
  };

  const stackSections = cohortSectionsMap[selectedCohort] || cohortSectionsMap["II_AIML"];

  return (
    <div className="space-y-6 w-full max-w-full pb-12">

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
        setSectionYearFilter={setSectionYearFilter}
        sectionBranchFilter={sectionBranchFilter}
        setSectionBranchFilter={setSectionBranchFilter}
        sectionSortBy={sectionSortBy}
        setSectionSortBy={setSectionSortBy}
        selectedSection={selectedSection}
        setSelectedSection={setSelectedSection}
        compareSection={compareSection}
        setCompareSection={setCompareSection}
        filteredAndSortedSections={filteredAndSortedSections}
        gridSearchQuery={gridSearchQuery}
        setGridSearchQuery={setGridSearchQuery}
        isSidePanelCollapsed={isSidePanelCollapsed}
        setIsSidePanelCollapsed={setIsSidePanelCollapsed}
      />

      {/* MODE 1: SINGLE SECTION MATRIX GRID — FULL 100% WIDTH */}
      {mode === 'matrix' && (
        <div className="space-y-5 w-full">
          <SectionSolverRibbon
            selectedSection={selectedSection}
            entries={activeEntries}
            solverState={solverState}
            onRunSolver={startSolver}
          />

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
                onSelectYearFilter={setSectionYearFilter}
                sectionBranchFilter={sectionBranchFilter}
                onSelectBranchFilter={setSectionBranchFilter}
                sectionSortBy={sectionSortBy}
                onSelectSortBy={setSectionSortBy}
                selectedSection={selectedSection}
                onSelectSection={setSelectedSection}
                filteredAndSortedSections={filteredAndSortedSections}
                onOpenInspector={() => setMode('inspector')}
                onExportICal={handleExportICalFeed}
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
          compareViewType={compareViewType}
          setCompareViewType={setCompareViewType}
          comparisonInsights={comparisonInsights}
          onCellClick={handleCellClick}
          versions={versions}
          selectedVersionId={selectedVersionId}
          onSelectVersionId={setSelectedVersionId}
          sectionYearFilter={sectionYearFilter}
          onSelectYearFilter={setSectionYearFilter}
          sectionBranchFilter={sectionBranchFilter}
          onSelectBranchFilter={setSectionBranchFilter}
          sectionSortBy={sectionSortBy}
          onSelectSortBy={setSectionSortBy}
          filteredAndSortedSections={filteredAndSortedSections}
          onOpenInspector={() => setMode('inspector')}
          onExportICal={handleExportICalFeed}
          onDownloadPdf={handleDownloadSinglePdf}
          onPrint={() => window.print()}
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
          setFacultySortBy={setFacultySortBy}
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
