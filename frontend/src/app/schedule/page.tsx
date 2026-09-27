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
  const [selectedVersionId, setSelectedVersionId] = useState<number>(5);

  // View modes: matrix | stack | faculty | compare
  const [mode, setMode] = useState<'matrix' | 'stack' | 'faculty' | 'compare'>('matrix');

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
  const [facultySortBy, setFacultySortBy] = useState<"NAME_ASC" | "HOURS_DESC">("NAME_ASC");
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
          { id: 5, version_label: 'V5', effective_date: '15-07-2026', hard_violations_count: 51, notes: 'Current baseline imported from V5 Excel dataset' },
          { id: 3, version_label: 'V3', effective_date: '13-07-2026', hard_violations_count: 64, notes: 'Previous revision imported from V3 Excel dataset' }
        ];
        setVersions(vList);
        if (urlVersionId) {
          const matched = vList.find((v: any) => String(v.id) === String(urlVersionId));
          if (matched) {
            setSelectedVersionId(matched.id);
            return;
          }
        }
        setSelectedVersionId(vList[0].id);
      })
      .catch(() => {
        setVersions([
          { id: 5, version_label: 'V5', effective_date: '15-07-2026', hard_violations_count: 51, notes: 'Current baseline' }
        ]);
        setSelectedVersionId(5);
      });

    timetableApi.getFaculty().then(res => {
      const facs = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setFacultyList(facs);
      if (facs.length > 0) setSelectedFacultyId(facs[0].id);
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

  // Fetch full timetable slots for selected version when Free Venue Inspector is opened
  useEffect(() => {
    if (isInspectorOpen && selectedVersionId) {
      timetableApi.getTimetable(selectedVersionId, 'ALL')
        .then((res) => {
          const rawSlots = res.data.slots || res.data.entries || (Array.isArray(res.data) ? res.data : []);
          setAllVersionSlots(rawSlots);
        })
        .catch(() => setAllVersionSlots([]));
    }
  }, [isInspectorOpen, selectedVersionId]);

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
      if (sectionSortBy === "NAME_ASC") return nameA.localeCompare(nameB, undefined, { numeric: true });
      if (sectionSortBy === "NAME_DESC") return nameB.localeCompare(nameA, undefined, { numeric: true });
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
          const mapped: SlotEntry[] = rawSlots.map((s: any, idx: number) => {
            const facList: string[] = Array.isArray(s.faculty)
              ? s.faculty.map((f: any) => String(f))
              : (Array.isArray(s.faculty_names)
                  ? s.faculty_names.map((f: any) => String(f))
                  : (typeof s.faculty === 'string' && s.faculty ? [s.faculty] : []));

            const facStr: string = typeof s.faculty === 'string'
              ? s.faculty
              : (facList.length > 0 ? facList.join(', ') : '');

            const subjStr: string = String(s.subject || s.subject_code || 'LECTURE');

            return {
              id: String(s.id || idx),
              day: s.day,
              period: s.period,
              subjectCode: subjStr,
              roomCode: String(s.room || s.room_code || ''),
              facultyName: facStr,
              facultyNames: facList,
              sectionName: String(s.section || s.section_name || ''),
              subjectType: subjStr.includes('(P)') ? 'P' : (subjStr.includes('(T)') ? 'T' : 'L'),
              spanPeriods: subjStr.includes('(P)') ? 2 : 1,
              hasClash: Boolean(s.has_clash),
              clashReason: String(s.clash_reason || ''),
            };
          });
          setEntries(mapped);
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
          const mapped: SlotEntry[] = rawSlots.map((s: any, idx: number) => {
            const facStr: string = typeof s.faculty === 'string' ? s.faculty : (Array.isArray(s.faculty_names) ? s.faculty_names.join(', ') : '');
            const subjStr: string = String(s.subject || s.subject_code || 'LECTURE');
            return {
              id: String(s.id || idx),
              day: s.day,
              period: s.period,
              subjectCode: subjStr,
              roomCode: String(s.room || s.room_code || ''),
              facultyName: facStr,
              sectionName: String(s.section || s.section_name || ''),
              subjectType: subjStr.includes('(P)') ? 'P' : (subjStr.includes('(T)') ? 'T' : 'L'),
              spanPeriods: subjStr.includes('(P)') ? 2 : 1,
              hasClash: Boolean(s.has_clash),
              clashReason: String(s.clash_reason || ''),
            };
          });
          setCompareEntries(mapped);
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
    const occupiedRooms = new Set<string>();
    const occupiedFaculty = new Set<string>();

    const slotsToCheck = allVersionSlots.length > 0 ? allVersionSlots : cohortAllSlots;

    slotsToCheck.forEach((s) => {
      if (s.day === inspectDay && s.period === inspectPeriod) {
        if (s.room) occupiedRooms.add(String(s.room));
        if (s.room_code) occupiedRooms.add(String(s.room_code));
        if (s.faculty) {
          if (Array.isArray(s.faculty)) s.faculty.forEach((f: any) => occupiedFaculty.add(String(f)));
          else occupiedFaculty.add(String(s.faculty));
        }
        if (Array.isArray(s.faculty_names)) {
          s.faculty_names.forEach((f: any) => occupiedFaculty.add(String(f)));
        }
      }
    });

    const defaultRoomsList = [
      { code: "601", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "602", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "603", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "604", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
      { code: "605", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
      { code: "606", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
      { code: "607", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "608", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "609", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "611", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
      { code: "612", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
      { code: "AFTF-12", room_type: "GPU Lab", capacity: 70, block: "AFTF Floor" },
      { code: "AFTF-13", room_type: "GPU Lab", capacity: 70, block: "AFTF Floor" },
      { code: "AFTF-14", room_type: "GPU Lab", capacity: 70, block: "AFTF Floor" },
    ];

    const sourceRooms = roomList.length > 0 ? roomList : defaultRoomsList;

    let baseVacant = sourceRooms.filter((rm: any) => {
      const code = String(rm.code || rm.room_code || rm);
      return !occupiedRooms.has(code);
    });

    const baseFaculty = facultyList.filter((f) => !occupiedFaculty.has(f.name));

    // Room type filter
    if (inspectorRoomTypeFilter !== 'ALL') {
      baseVacant = baseVacant.filter((rm: any) => {
        const typeStr = String(rm.room_type || rm.type || "").toUpperCase();
        const codeStr = String(rm.code || rm.room_code || "").toUpperCase();
        if (inspectorRoomTypeFilter === 'LAB') return typeStr.includes("LAB") || codeStr.includes("LAB");
        if (inspectorRoomTypeFilter === 'GPU') return typeStr.includes("GPU") || codeStr.includes("AFTF") || Boolean(rm.gpu_capable);
        if (inspectorRoomTypeFilter === 'CLASSROOM') return typeStr.includes("CLASS") || (!typeStr.includes("LAB") && !codeStr.includes("AFTF"));
        return true;
      });
    }

    // Filter & Sort Vacant Rooms
    let filteredVacant = baseVacant;
    if (inspectorSearchQuery) {
      const q = inspectorSearchQuery.toLowerCase();
      filteredVacant = filteredVacant.filter((rm: any) => {
        const code = String(rm.code || rm.room_code || rm).toLowerCase();
        const block = String(rm.block || "").toLowerCase();
        return code.includes(q) || block.includes(q);
      });
    }

    // Filter & Sort Available Faculty
    let filteredFaculty = baseFaculty;
    if (inspectorSearchQuery) {
      const q = inspectorSearchQuery.toLowerCase();
      filteredFaculty = filteredFaculty.filter((f: Faculty) => f.name.toLowerCase().includes(q) || (f.employee_id || "").toLowerCase().includes(q));
    }

    return { vacantRooms: filteredVacant, availableFaculty: filteredFaculty, occupiedRoomsCount: occupiedRooms.size };

  }, [allVersionSlots, cohortAllSlots, inspectDay, inspectPeriod, roomList, facultyList, inspectorSearchQuery, inspectorRoomTypeFilter]);

  // Sorted & Filtered Faculty List for Faculty Schedules View
  const processedFacultyList = useMemo(() => {
    let list = facultyList.filter(f => {
      if (!facultySearchQuery) return true;
      const q = facultySearchQuery.toLowerCase();
      return f.name.toLowerCase().includes(q) || (f.employee_id || "").toLowerCase().includes(q);
    });

    return list.sort((a, b) => {
      if (facultySortBy === "NAME_ASC") return a.name.localeCompare(b.name);
      if (facultySortBy === "HOURS_DESC") return (b.current_weekly_hours || 12) - (a.current_weekly_hours || 12);
      return 0;
    });
  }, [facultyList, facultySearchQuery, facultySortBy]);

  // Auto-sync selectedFacultyId if current selection is filtered out
  useEffect(() => {
    if (processedFacultyList.length > 0) {
      const exists = processedFacultyList.some((f) => f.id === selectedFacultyId);
      if (!exists) {
        setSelectedFacultyId(processedFacultyList[0].id);
      }
    }
  }, [processedFacultyList, selectedFacultyId]);
  // Comparative Intelligence between selectedSection and compareSection
  const comparisonInsights = useMemo(() => {
    if (mode !== 'compare') return null;

    const facA = new Set<string>();
    entries.forEach(e => {
      const f = e.facultyName || (Array.isArray(e.facultyNames) && e.facultyNames[0]);
      if (f && f !== "Unassigned" && f !== "null") facA.add(f);
    });

    const facB = new Set<string>();
    compareEntries.forEach(e => {
      const f = e.facultyName || (Array.isArray(e.facultyNames) && e.facultyNames[0]);
      if (f && f !== "Unassigned" && f !== "null") facB.add(f);
    });

    const sharedFaculty = Array.from(facA).filter(f => facB.has(f));

    const slotMapA = new Map<string, SlotEntry>();
    entries.forEach(e => slotMapA.set(`${e.day}_${e.period}`, e));

    const slotMapB = new Map<string, SlotEntry>();
    compareEntries.forEach(e => slotMapB.set(`${e.day}_${e.period}`, e));

    let roomClashes = 0;
    let facultyClashes = 0;
    let commonFreePeriods = 0;
    let simultaneousLabs = 0;

    const DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'] as const;
    const PERIOD_IDS = [1, 2, 3, 4, 5, 6, 7, 8];

    DAYS.forEach(day => {
      PERIOD_IDS.forEach(period => {
        const a = slotMapA.get(`${day}_${period}`);
        const b = slotMapB.get(`${day}_${period}`);

        if (!a && !b) {
          commonFreePeriods++;
        }

        if (a && b) {
          if (a.roomCode && b.roomCode && a.roomCode === b.roomCode && a.roomCode !== "VIRTUAL_LIBRARY") {
            roomClashes++;
          }

          const fA = a.facultyName || (a.facultyNames && a.facultyNames[0]);
          const fB = b.facultyName || (b.facultyNames && b.facultyNames[0]);
          if (fA && fB && fA === fB && fA !== "Unassigned") {
            facultyClashes++;
          }

          if ((a.subjectType === 'P' || a.subjectCode.includes('(P)')) && (b.subjectType === 'P' || b.subjectCode.includes('(P)'))) {
            simultaneousLabs++;
          }
        }
      });
    });

    return {
      sharedFaculty,
      roomClashes,
      facultyClashes,
      commonFreePeriods,
      simultaneousLabs,
      totalSlotsA: entries.length,
      totalSlotsB: compareEntries.length,
      slotMapA,
      slotMapB,
    };
  }, [mode, entries, compareEntries]);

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
      const mapped: SlotEntry[] = rawSlots.map((s: any, idx: number) => {
        const facList: string[] = Array.isArray(s.faculty)
          ? s.faculty.map((f: any) => String(f))
          : (Array.isArray(s.faculty_names)
              ? s.faculty_names.map((f: any) => String(f))
              : (typeof s.faculty === 'string' && s.faculty ? [s.faculty] : []));

        const facStr: string = typeof s.faculty === 'string'
          ? s.faculty
          : (facList.length > 0 ? facList.join(', ') : '');

        const subjStr: string = String(s.subject || s.subject_code || 'LECTURE');

        return {
          id: String(s.id || idx),
          day: s.day,
          period: s.period,
          subjectCode: subjStr,
          roomCode: String(s.room || s.room_code || ''),
          facultyName: facStr,
          facultyNames: facList,
          sectionName: String(s.section || s.section_name || ''),
          subjectType: subjStr.includes('(P)') ? 'P' : (subjStr.includes('(T)') ? 'T' : 'L'),
          spanPeriods: subjStr.includes('(P)') ? 2 : 1,
          hasClash: Boolean(s.has_clash),
          clashReason: String(s.clash_reason || ''),
        };
      });
      setEntries(mapped);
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
    let raw = facultyTimetableData?.entries || facultyTimetableData?.slots || [];

    if ((!raw || raw.length === 0) && activeFacultyObject && cohortAllSlots.length > 0) {
      const facNameClean = activeFacultyObject.name.replace(/^(Dr|Mr|Ms|Prof)\.?\s*/i, '').trim().toLowerCase();
      const tokens = facNameClean.split(/\s+/).filter((t: string) => t.length >= 3);

      raw = cohortAllSlots.filter(s => {
        const sFac = String(s.faculty || s.faculty_names || '').toLowerCase();
        if (!sFac) return false;
        if (sFac.includes(facNameClean) || facNameClean.includes(sFac)) return true;
        return tokens.some((t: string) => sFac.includes(t));
      });
    }

    return (raw || []).map((e: any, idx: number) => {
      const subjStr = String(e.subject || e.subject_code || "LECTURE");
      const roomStr = String(e.room || e.room_code || "");
      const secStr = String(e.section || e.section_name || "");
      const facNameStr = activeFacultyObject?.name || facultyTimetableData?.faculty_name || "Faculty";

      let subType: SlotEntry['subjectType'] = "L";
      if (subjStr.includes("(P)")) subType = "P";
      else if (subjStr.includes("(T)")) subType = "T";
      else if (subjStr.includes("LIBRARY")) subType = "LIBRARY";

      return {
        id: String(e.id || `fac_${idx}`),
        day: e.day,
        period: Number(e.period),
        subjectCode: subjStr,
        roomCode: roomStr,
        sectionName: secStr,
        subjectType: subType,
        spanPeriods: subType === "P" ? 2 : 1,
        facultyName: facNameStr,
      };
    });
  }, [facultyTimetableData, cohortAllSlots, activeFacultyObject]);


  // Export iCal (.ics) Calendar Feed
  const exportICalFeed = () => {
    let icsContent = "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//VFSTR ACSE Timetable//EN\n";
    entries.forEach((e) => {
      icsContent += "BEGIN:VEVENT\n";
      icsContent += `SUMMARY:${e.subjectCode} (${e.roomCode})\n`;
      icsContent += `DESCRIPTION:Faculty: ${e.facultyName || 'VFSTR Faculty'}\\nSection: ${selectedSection}\n`;
      icsContent += `LOCATION:VFSTR Room ${e.roomCode}\n`;
      icsContent += "END:VEVENT\n";
    });
    icsContent += "END:VCALENDAR";

    const blob = new Blob([icsContent], { type: "text/calendar;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `VFSTR_${selectedSection.replace(/\s+/g, '_')}_Schedule.ics`;
    document.body.appendChild(link);
    link.click();
    link.remove();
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

      {/* Top Header & Navigation Bar */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-slate-100">Timetable Schedule Workbench</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">Interactive Section Grids, Side-by-Side Comparison & Free Venue Inspector</p>
        </div>

        {/* Mode Selector */}
        <div className="flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800/80 p-1.5 rounded-2xl border border-slate-200 dark:border-slate-700 shadow-sm shrink-0 overflow-x-auto">
          <button
            onClick={() => setMode('matrix')}
            className={`flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'matrix' ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-sm' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <Grid className="w-4 h-4 text-blue-600 dark:text-blue-400" /> Section Grid
          </button>

          <button
            onClick={() => setMode('compare')}
            className={`flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'compare' ? 'bg-purple-600 text-white shadow-md' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <Columns className="w-4 h-4" /> Compare 2 Sections
          </button>

          <button
            onClick={() => setMode('faculty')}
            className={`flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
              mode === 'faculty' ? 'bg-indigo-600 text-white shadow-md' : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
            }`}
          >
            <UserCheck className="w-4 h-4" /> Faculty Schedules
          </button>

          <Link
            href="/ai-scheduler"
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap text-purple-700 dark:text-purple-300 bg-purple-50 dark:bg-purple-950/40 border border-purple-200 dark:border-purple-800 hover:bg-purple-100 dark:hover:bg-purple-900/60"
          >
            <Sparkles className="w-4 h-4 text-purple-600 dark:text-purple-400" /> AI Draft Wizard
          </Link>

          <Link
            href="/agent"
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold transition-all cursor-pointer whitespace-nowrap text-indigo-700 dark:text-indigo-300 bg-indigo-50 dark:bg-indigo-950/40 border border-indigo-200 dark:border-indigo-800 hover:bg-indigo-100 dark:hover:bg-indigo-900/60"
          >
            <Bot className="w-4 h-4 text-indigo-600 dark:text-indigo-400" /> 7-Agent Policy Studio
          </Link>
        </div>
      </div>

      {/* Version Selector & Free Slot Inspector Trigger Bar */}
      <div className="bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2.5 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 rounded-xl border border-blue-200 dark:border-blue-800/60">
            <Layers className="w-5 h-5" />
          </div>
          <div>
            <label className="text-xs font-bold text-slate-700 dark:text-slate-300 block">Timetable Version Track:</label>
            <select
              value={selectedVersionId}
              onChange={(e) => setSelectedVersionId(Number(e.target.value))}
              className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 px-4 py-1.5 rounded-xl text-xs font-bold shadow-sm focus:outline-none cursor-pointer mt-0.5"
            >
              {versions.map(v => (
                <option key={v.id} value={v.id}>
                  Version {v.version_label} ({v.effective_date}) — {v.hard_violations_count} Hard Clashes
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Free Slot Inspector Trigger Button & iCal Exporter */}
        <div className="flex items-center gap-2">
          <button
            onClick={() => setIsInspectorOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900 text-white text-xs font-bold hover:bg-slate-800 transition-all shadow-sm"
          >
            <Search className="w-3.5 h-3.5 text-blue-400" /> Free Venue Inspector
          </button>
          <button
            onClick={exportICalFeed}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-bold text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
          >
            <Calendar className="w-3.5 h-3.5 text-purple-600" /> iCal (.ics)
          </button>
        </div>
      </div>

      {/* SHARED SECTION FILTERING & SORTING BAR FOR MATRIX AND COMPARE MODES */}
      {(mode === 'matrix' || mode === 'compare') && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm gap-4">
          <div className="flex flex-wrap items-center gap-2.5 w-full sm:w-auto">
            {/* Year Filter */}
            <select
              value={sectionYearFilter}
              onChange={(e) => setSectionYearFilter(e.target.value)}
              className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 px-3 py-1.5 rounded-xl text-xs font-bold shadow-sm focus:outline-none cursor-pointer"
            >
              <option value="ALL">All Academic Years</option>
              <option value="II">II Year (Sem I)</option>
              <option value="III">III Year (Sem I)</option>
              <option value="IV">IV Year (Sem I)</option>
            </select>

            {/* Branch Filter */}
            <select
              value={sectionBranchFilter}
              onChange={(e) => setSectionBranchFilter(e.target.value)}
              className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 px-3 py-1.5 rounded-xl text-xs font-bold shadow-sm focus:outline-none cursor-pointer"
            >
              <option value="ALL">All Branches</option>
              <option value="AIML">AIML (AI & ML)</option>
              <option value="CS">CS (Core CSE)</option>
              <option value="DS">DS (Data Science)</option>
              <option value="CSBS">CSBS (Business Systems)</option>
              <option value="IOT">IOT (Internet of Things)</option>
              <option value="BS(DS)">BS(DS) (B.Sc Data Science)</option>
              <option value="MSC(DS)">MSC(DS) (M.Sc Data Science)</option>
              <option value="M.TECH">M.TECH (Master of Tech)</option>
              <option value="MINORHONORS">Minors & Honors</option>
            </select>

            {/* Section Sort */}
            <select
              value={sectionSortBy}
              onChange={(e) => setSectionSortBy(e.target.value)}
              className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 px-3 py-1.5 rounded-xl text-xs font-bold shadow-sm focus:outline-none cursor-pointer"
            >
              <option value="NAME_ASC">Sort: Section (A-Z)</option>
              <option value="NAME_DESC">Sort: Section (Z-A)</option>
            </select>

            {mode === 'matrix' && (
              <div className="flex items-center gap-1.5">
                <label className="text-xs font-bold text-slate-600 dark:text-slate-400">Section:</label>
                <select
                  value={selectedSection}
                  onChange={(e) => setSelectedSection(e.target.value)}
                  className="bg-blue-50 dark:bg-blue-950/80 border border-blue-300 dark:border-blue-700 text-blue-900 dark:text-blue-100 px-4 py-1.5 rounded-xl text-xs font-black shadow-sm focus:outline-none cursor-pointer"
                >
                  {filteredAndSortedSections.map((s, idx) => {
                    const secName = typeof s === 'string' ? s : (s.name || s.section_name || String(s));
                    return (
                      <option key={idx} value={secName}>
                        {secName}
                      </option>
                    );
                  })}
                </select>
              </div>
            )}

            {mode === 'compare' && (
              <div className="flex items-center gap-3">
                <div className="flex items-center gap-1.5">
                  <label className="text-xs font-bold text-slate-600 dark:text-slate-400">Section A:</label>
                  <select
                    value={selectedSection}
                    onChange={(e) => setSelectedSection(e.target.value)}
                    className="bg-blue-50 dark:bg-blue-950/80 border border-blue-300 dark:border-blue-700 text-blue-900 dark:text-blue-100 px-3 py-1.5 rounded-xl text-xs font-black shadow-sm focus:outline-none cursor-pointer"
                  >
                    {filteredAndSortedSections.map((s, idx) => {
                      const secName = typeof s === 'string' ? s : (s.name || s.section_name || String(s));
                      return (
                        <option key={idx} value={secName}>
                          {secName}
                        </option>
                      );
                    })}
                  </select>
                </div>

                <span className="text-xs font-extrabold text-purple-600 dark:text-purple-400">VS</span>

                <div className="flex items-center gap-1.5">
                  <label className="text-xs font-bold text-slate-600 dark:text-slate-400">Section B:</label>
                  <select
                    value={compareSection}
                    onChange={(e) => setCompareSection(e.target.value)}
                    className="bg-purple-50 dark:bg-purple-950/80 border border-purple-300 dark:border-purple-700 text-purple-900 dark:text-purple-100 px-3 py-1.5 rounded-xl text-xs font-black shadow-sm focus:outline-none cursor-pointer"
                  >
                    {filteredAndSortedSections.map((s, idx) => {
                      const secName = typeof s === 'string' ? s : (s.name || s.section_name || String(s));
                      return (
                        <option key={idx} value={secName}>
                          {secName}
                        </option>
                      );
                    })}
                  </select>
                </div>
              </div>
            )}

            {/* Grid Live Search Box */}
            <div className="relative w-full sm:w-64">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                placeholder="Search subject, room, or faculty..."
                value={gridSearchQuery}
                onChange={(e) => setGridSearchQuery(e.target.value)}
                className="w-full pl-8 pr-7 py-1.5 text-xs bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none font-medium"
              />
              {gridSearchQuery && (
                <button onClick={() => setGridSearchQuery("")} className="absolute right-2.5 top-2 text-slate-400 hover:text-slate-600 dark:hover:text-white font-bold text-xs">
                  ✕
                </button>
              )}
            </div>

            {/* Expand / Collapse Side Panel Button */}
            {mode === 'matrix' && (
              <button
                onClick={() => setIsSidePanelCollapsed(prev => !prev)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all shadow-sm cursor-pointer border ${
                  isSidePanelCollapsed
                    ? "bg-purple-600 text-white border-purple-500 hover:bg-purple-700"
                    : "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 border-slate-300 dark:border-slate-700 hover:bg-slate-200"
                }`}
                title={isSidePanelCollapsed ? "Show Metrics & Solver Panel" : "Expand Timetable Grid to 100% Full Screen Width"}
              >
                {isSidePanelCollapsed ? (
                  <>
                    <PanelRightOpen className="w-3.5 h-3.5 text-purple-200" /> Show Metrics
                  </>
                ) : (
                  <>
                    <Maximize2 className="w-3.5 h-3.5 text-blue-600" /> Full Width Grid
                  </>
                )}
              </button>
            )}
          </div>

          <div className="flex items-center gap-2 text-xs font-semibold text-slate-500">
            <span>Available Sections: {filteredAndSortedSections.length}</span>
          </div>
        </div>
      )}




      {/* MODE 1: SINGLE SECTION MATRIX GRID — FULL 100% WIDTH */}
      {mode === 'matrix' && (
        <div className="space-y-5 w-full">
          {/* Quick CP-SAT AI Solver & Section Metrics Intelligence Ribbon */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 w-full">
            {/* Section Live Metrics */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="p-2.5 rounded-xl bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400 border border-amber-200 dark:border-amber-800">
                  <AlertTriangle className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="font-extrabold text-xs text-slate-800 dark:text-slate-200">
                    Section {selectedSection}
                  </h3>
                  <div className="flex items-center gap-3 mt-1 text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                    <span>Total: <strong className="text-slate-900 dark:text-white">{entries.length}</strong></span>
                    <span>•</span>
                    <span>Labs: <strong className="text-purple-600 dark:text-purple-400">{entries.filter(e => e.subjectType === 'P').length}</strong></span>
                  </div>
                </div>
              </div>

              <div className={`px-3 py-1.5 rounded-xl text-xs font-black border flex items-center gap-1.5 ${
                entries.filter(e => e.hasClash).length > 0
                  ? 'bg-rose-50 dark:bg-rose-950/60 text-rose-600 border-rose-200 dark:border-rose-800 animate-pulse'
                  : 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 border-emerald-200 dark:border-emerald-800'
              }`}>
                {entries.filter(e => e.hasClash).length > 0 ? (
                  <>
                    <AlertTriangle className="w-3.5 h-3.5" />
                    <span>{entries.filter(e => e.hasClash).length} Clashes</span>
                  </>
                ) : (
                  <>
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
                    <span>0 Clashes</span>
                  </>
                )}
              </div>
            </div>

            {/* CP-SAT Solver Control Card */}
            <div className="lg:col-span-2 bg-gradient-to-r from-slate-950 via-slate-900 to-indigo-950 border border-indigo-800/40 rounded-2xl p-4 shadow-md text-white flex flex-col sm:flex-row items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className={`p-2.5 rounded-xl shrink-0 ${solverState.isComplete ? 'bg-emerald-600' : solverState.isSolving ? 'bg-purple-600 animate-pulse' : 'bg-blue-600'}`}>
                  {solverState.isSolving ? <Loader2 className="w-5 h-5 animate-spin" /> : solverState.isComplete ? <CheckCircle2 className="w-5 h-5" /> : <Bot className="w-5 h-5" />}
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="font-extrabold text-sm leading-tight text-white">Google OR-Tools CP-SAT</h3>
                    <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-md bg-blue-500/20 text-blue-300 border border-blue-500/30">
                      8 THREADS
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-300 mt-0.5 truncate max-w-md">
                    {solverState.message || "Fast parallel constraint engine ready to optimize full section cohort."}
                  </p>
                </div>
              </div>

              <button
                onClick={() => startSolver('CP-SAT')}
                disabled={solverState.isSolving}
                className="w-full sm:w-auto shrink-0 inline-flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-500 disabled:bg-slate-700 text-white font-black text-xs px-5 py-2.5 rounded-xl transition-all shadow-md cursor-pointer"
              >
                {solverState.isSolving ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" /> Solving...
                  </>
                ) : (
                  <>
                    <Sparkles className="w-3.5 h-3.5 text-blue-200" /> Run AI Solver Engine
                  </>
                )}
              </button>
            </div>
          </div>

          {/* Full-Width Master Timetable Matrix */}
          <div className="w-full">
            {loading ? (
              <div className="w-full h-80 rounded-3xl border border-slate-200 bg-white flex flex-col items-center justify-center text-slate-400 gap-2">
                <Loader2 className="w-8 h-8 animate-spin text-blue-600" />
                <p className="text-xs font-semibold">Loading {selectedSection} Schedule...</p>
              </div>
            ) : (
              <TimetableGrid
                sectionName={selectedSection}
                entries={entries}
                onSlotSwap={handleSlotSwap}
                onCellClick={handleCellClick}
                showDownloadBtn={true}
                onDownloadPdf={handleDownloadSinglePdf}
                isFullWidth={true}
                hideHeader={true}
              />
            )}
          </div>
        </div>
      )}

      {/* MODE 2: COHORT COMPARISON SUITE */}
      {mode === 'compare' && (
        <div className="space-y-6">
          {/* Comparison Control & Telemetry Header */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 sm:p-5 shadow-sm space-y-4">
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
              <div className="flex flex-wrap items-center gap-3">
                <div className="p-2.5 rounded-xl bg-purple-50 dark:bg-purple-950/60 text-purple-600 dark:text-purple-400 border border-purple-200 dark:border-purple-800">
                  <Columns className="w-5 h-5" />
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-base font-black text-slate-900 dark:text-white">
                      Cohort Comparison Suite
                    </h3>
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-purple-100 text-purple-800 dark:bg-purple-950/80 dark:text-purple-300 font-bold border border-purple-200 dark:border-purple-800">
                      LIVE COMPARISON
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Comparative schedule alignment, shared resources & physical venue feasibility between <strong className="text-blue-600 dark:text-blue-400">{selectedSection}</strong> and <strong className="text-purple-600 dark:text-purple-400">{compareSection}</strong>.
                  </p>
                </div>
              </div>

              {/* View Layout Toggle: Interleaved Diff vs Side-by-Side */}
              <div className="flex items-center bg-slate-100 dark:bg-slate-800 p-1 rounded-xl border border-slate-200 dark:border-slate-700 self-start lg:self-center">
                <button
                  type="button"
                  onClick={() => setCompareViewType('interleaved')}
                  className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                    compareViewType === 'interleaved'
                      ? 'bg-purple-600 text-white shadow-xs'
                      : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
                  }`}
                >
                  <LayoutList className="w-3.5 h-3.5" />
                  Day-by-Day Diff (Full Width)
                </button>
                <button
                  type="button"
                  onClick={() => setCompareViewType('sideBySide')}
                  className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                    compareViewType === 'sideBySide'
                      ? 'bg-purple-600 text-white shadow-xs'
                      : 'text-slate-600 dark:text-slate-300 hover:text-slate-900'
                  }`}
                >
                  <Columns className="w-3.5 h-3.5" />
                  Synchronized Dual Column
                </button>
              </div>
            </div>

            {/* Comparison Metrics Ribbon */}
            {comparisonInsights && (
              <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-5 gap-3 pt-3 border-t border-slate-100 dark:border-slate-800 text-xs">
                <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
                  <span className="text-[10px] font-bold text-slate-400 uppercase block">Shared Instructors</span>
                  <span className="font-black text-slate-900 dark:text-white text-xs flex items-center gap-1 mt-0.5">
                    <Users className="w-3.5 h-3.5 text-indigo-600" />
                    {comparisonInsights.sharedFaculty.length} Active
                  </span>
                </div>

                <div className={`p-2.5 rounded-xl border ${
                  comparisonInsights.roomClashes > 0
                    ? 'bg-rose-50 dark:bg-rose-950/40 border-rose-200 dark:border-rose-800 text-rose-700 dark:text-rose-300 animate-pulse'
                    : 'bg-slate-50 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white'
                }`}>
                  <span className="text-[10px] font-bold text-slate-400 uppercase block">Simultaneous Venue Clashes</span>
                  <span className="font-black text-xs flex items-center gap-1 mt-0.5">
                    <Building2 className="w-3.5 h-3.5 text-amber-600" />
                    {comparisonInsights.roomClashes} Conflicts
                  </span>
                </div>

                <div className={`p-2.5 rounded-xl border ${
                  comparisonInsights.facultyClashes > 0
                    ? 'bg-rose-50 dark:bg-rose-950/40 border-rose-200 dark:border-rose-800 text-rose-700 dark:text-rose-300 animate-pulse'
                    : 'bg-slate-50 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white'
                }`}>
                  <span className="text-[10px] font-bold text-slate-400 uppercase block">Faculty Clashes</span>
                  <span className="font-black text-xs flex items-center gap-1 mt-0.5">
                    <AlertTriangle className="w-3.5 h-3.5 text-rose-600" />
                    {comparisonInsights.facultyClashes} Conflicts
                  </span>
                </div>

                <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700">
                  <span className="text-[10px] font-bold text-slate-400 uppercase block">Concurrent Lab Slots</span>
                  <span className="font-black text-slate-900 dark:text-white text-xs flex items-center gap-1 mt-0.5">
                    <FlaskConical className="w-3.5 h-3.5 text-purple-600" />
                    {comparisonInsights.simultaneousLabs} Slots
                  </span>
                </div>

                <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700 col-span-2 sm:col-span-1">
                  <span className="text-[10px] font-bold text-slate-400 uppercase block">Total Teaching Slots</span>
                  <span className="font-black text-slate-900 dark:text-white text-xs flex items-center gap-1 mt-0.5">
                    <span className="text-blue-600 font-mono font-bold">{comparisonInsights.totalSlotsA}</span>
                    <span className="text-slate-400 font-normal">vs</span>
                    <span className="text-purple-600 font-mono font-bold">{comparisonInsights.totalSlotsB}</span>
                  </span>
                </div>
              </div>
            )}
          </div>

          {/* VIEW TYPE 1: DAY-BY-DAY INTERLEAVED DIFF (FULL WIDTH) */}
          {compareViewType === 'interleaved' && comparisonInsights && (
            <div className="w-full overflow-x-auto rounded-2xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 shadow-md">
              <table className="w-full border-collapse text-xs table-fixed min-w-[1050px]">
                <colgroup>
                  <col className="w-[110px]" />
                  <col className="w-[105px]" />
                  <col className="w-[105px]" />
                  <col className="w-[32px]" />
                  <col className="w-[105px]" />
                  <col className="w-[105px]" />
                  <col className="w-[105px]" />
                  <col className="w-[32px]" />
                  <col className="w-[105px]" />
                  <col className="w-[105px]" />
                  <col className="w-[105px]" />
                </colgroup>
                <thead>
                  <tr className="bg-slate-100 dark:bg-slate-900 border-b border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 text-center font-black">
                    <th className="p-2 border-r border-slate-300 dark:border-slate-700 bg-slate-200/90 dark:bg-slate-950 text-xs uppercase tracking-wider text-slate-800 dark:text-slate-200">
                      Day / Cohort
                    </th>
                    <th className="p-2 border-r border-slate-300 dark:border-slate-700">Period 1<br/><span className="text-[10px] font-mono text-slate-500 font-normal">08:15–09:05</span></th>
                    <th className="p-2 border-r border-slate-300 dark:border-slate-700">Period 2<br/><span className="text-[10px] font-mono text-slate-500 font-normal">09:05–09:55</span></th>
                    <th className="p-0.5 border-r border-slate-300 dark:border-slate-700 bg-amber-100/90 dark:bg-amber-950/50 text-[9px] text-amber-900 dark:text-amber-300 font-black">B</th>
                    <th className="p-2 border-r border-slate-300 dark:border-slate-700">Period 3<br/><span className="text-[10px] font-mono text-slate-500 font-normal">10:10–11:00</span></th>
                    <th className="p-2 border-r border-slate-300 dark:border-slate-700">Period 4<br/><span className="text-[10px] font-mono text-slate-500 font-normal">11:00–11:50</span></th>
                    <th className="p-2 border-r border-slate-300 dark:border-slate-700">Period 5<br/><span className="text-[10px] font-mono text-slate-500 font-normal">11:50–12:40</span></th>
                    <th className="p-0.5 border-r border-slate-300 dark:border-slate-700 bg-indigo-100/90 dark:bg-indigo-950/50 text-[9px] text-indigo-900 dark:text-indigo-300 font-black">L</th>
                    <th className="p-2 border-r border-slate-300 dark:border-slate-700">Period 6<br/><span className="text-[10px] font-mono text-slate-500 font-normal">01:40–02:30</span></th>
                    <th className="p-2 border-r border-slate-300 dark:border-slate-700">Period 7<br/><span className="text-[10px] font-mono text-slate-500 font-normal">02:30–03:20</span></th>
                    <th className="p-2">Period 8<br/><span className="text-[10px] font-mono text-slate-500 font-normal">03:20–04:05</span></th>
                  </tr>
                </thead>

                <tbody className="divide-y divide-slate-300 dark:divide-slate-700">
                  {DAYS.map((day) => {
                    const renderCell = (entry: SlotEntry | undefined, otherEntry: SlotEntry | undefined, cohortColor: 'blue' | 'purple', pId: number) => {
                      const isRoomClash = entry && otherEntry && entry.roomCode && otherEntry.roomCode && entry.roomCode === otherEntry.roomCode && entry.roomCode !== "VIRTUAL_LIBRARY";
                      const fA = entry?.facultyName || (entry?.facultyNames && entry.facultyNames[0]);
                      const fB = otherEntry?.facultyName || (otherEntry?.facultyNames && otherEntry.facultyNames[0]);
                      const isFacClash = fA && fB && fA === fB && fA !== "Unassigned";
                      const isClash = isRoomClash || isFacClash || entry?.hasClash;

                      if (!entry) {
                        return (
                          <td key={pId} className="border-r border-slate-300 dark:border-slate-700 p-1.5 align-middle bg-slate-50/30 dark:bg-slate-900/20 text-center">
                            <div className="h-12 rounded-lg border border-dashed border-slate-200 dark:border-slate-800 flex items-center justify-center text-slate-400 dark:text-slate-600 text-[10.5px]">
                              Free
                            </div>
                          </td>
                        );
                      }

                      const isLab = entry.subjectType === "P" || entry.subjectCode?.includes("(P)");
                      const isTut = entry.subjectType === "T" || entry.subjectCode?.includes("(T)");
                      const borderLeftColor = isClash
                        ? "border-l-rose-600"
                        : isLab
                        ? "border-l-purple-600"
                        : isTut
                        ? "border-l-emerald-600"
                        : "border-l-blue-600";

                      const bgColor = isClash
                        ? "bg-rose-50/80 dark:bg-rose-950/40"
                        : isLab
                        ? "bg-purple-50/60 dark:bg-purple-950/25"
                        : isTut
                        ? "bg-emerald-50/60 dark:bg-emerald-950/25"
                        : "bg-blue-50/60 dark:bg-blue-950/25";

                      const facShort = entry.facultyName || (Array.isArray(entry.facultyNames) && entry.facultyNames[0]) || "";

                      return (
                        <td
                          key={pId}
                          onClick={() => handleCellClick(entry)}
                          className={`border-r border-slate-300 dark:border-slate-700 p-1.5 align-middle cursor-pointer transition-all hover:scale-[1.01] hover:z-10`}
                        >
                          <div className={`h-12 p-1.5 rounded-lg border-l-[3.5px] ${borderLeftColor} border-t border-r border-b border-slate-300 dark:border-slate-700 ${bgColor} flex flex-col justify-between shadow-2xs`}>
                            <div className="flex items-center justify-between gap-1">
                              <span className="font-black text-slate-950 dark:text-white text-xs truncate">
                                {entry.subjectCode}
                              </span>
                              {isClash && (
                                <span className="text-[8.5px] font-black px-1 rounded bg-rose-600 text-white animate-pulse">
                                  {isRoomClash ? `CLASH R:${entry.roomCode}` : 'FAC CLASH'}
                                </span>
                              )}
                              {isLab && !isClash && (
                                <span className="text-[8.5px] font-black px-1 rounded bg-purple-200 dark:bg-purple-900 text-purple-900 dark:text-purple-200">
                                  LAB
                                </span>
                              )}
                            </div>

                            <div className="flex items-center justify-between gap-1 text-[9.5px]">
                              {entry.roomCode ? (
                                <span className="font-bold px-1 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-300 dark:border-slate-700 font-mono">
                                  {entry.roomCode}
                                </span>
                              ) : <span />}
                              {facShort && (
                                <span className="text-slate-600 dark:text-slate-400 font-semibold truncate max-w-[65px] text-right">
                                  {facShort}
                                </span>
                              )}
                            </div>
                          </div>
                        </td>
                      );
                    };

                    return (
                      <React.Fragment key={day}>
                        {/* Day Header Row */}
                        <tr className="bg-slate-100/90 dark:bg-slate-800/90 border-t-2 border-b border-slate-300 dark:border-slate-700">
                          <td colSpan={11} className="py-2 px-3 font-black text-xs uppercase tracking-wider text-slate-800 dark:text-slate-200">
                            <span className="inline-flex items-center gap-2">
                              <Calendar className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
                              {day} • Dual Cohort Period Alignment
                            </span>
                          </td>
                        </tr>

                        {/* Row 1: Section A */}
                        <tr className="hover:bg-blue-50/20 dark:hover:bg-blue-950/10 transition-colors">
                          <td className="p-2 border-r border-slate-300 dark:border-slate-700 bg-blue-50/60 dark:bg-blue-950/30 text-center align-middle">
                            <span className="font-black text-xs text-blue-900 dark:text-blue-200 block truncate" title={selectedSection}>
                              {selectedSection}
                            </span>
                            <span className="text-[9.5px] font-mono text-blue-600 dark:text-blue-400 font-bold block">
                              Section A
                            </span>
                          </td>
                          {renderCell(comparisonInsights.slotMapA.get(`${day}_1`), comparisonInsights.slotMapB.get(`${day}_1`), 'blue', 1)}
                          {renderCell(comparisonInsights.slotMapA.get(`${day}_2`), comparisonInsights.slotMapB.get(`${day}_2`), 'blue', 2)}
                          <td className="border-r border-slate-300 dark:border-slate-700 bg-amber-50/70 dark:bg-amber-950/30 text-center font-bold text-[9px] text-amber-900 dark:text-amber-400 p-0.5">
                            B
                          </td>
                          {renderCell(comparisonInsights.slotMapA.get(`${day}_3`), comparisonInsights.slotMapB.get(`${day}_3`), 'blue', 3)}
                          {renderCell(comparisonInsights.slotMapA.get(`${day}_4`), comparisonInsights.slotMapB.get(`${day}_4`), 'blue', 4)}
                          {renderCell(comparisonInsights.slotMapA.get(`${day}_5`), comparisonInsights.slotMapB.get(`${day}_5`), 'blue', 5)}
                          <td className="border-r border-slate-300 dark:border-slate-700 bg-slate-100/90 dark:bg-slate-900/90 text-center font-bold text-[9px] text-indigo-900 dark:text-indigo-300 p-0.5">
                            L
                          </td>
                          {renderCell(comparisonInsights.slotMapA.get(`${day}_6`), comparisonInsights.slotMapB.get(`${day}_6`), 'blue', 6)}
                          {renderCell(comparisonInsights.slotMapA.get(`${day}_7`), comparisonInsights.slotMapB.get(`${day}_7`), 'blue', 7)}
                          {renderCell(comparisonInsights.slotMapA.get(`${day}_8`), comparisonInsights.slotMapB.get(`${day}_8`), 'blue', 8)}
                        </tr>

                        {/* Row 2: Section B */}
                        <tr className="border-b border-slate-300 dark:border-slate-700 hover:bg-purple-50/20 dark:hover:bg-purple-950/10 transition-colors">
                          <td className="p-2 border-r border-slate-300 dark:border-slate-700 bg-purple-50/60 dark:bg-purple-950/30 text-center align-middle">
                            <span className="font-black text-xs text-purple-900 dark:text-purple-200 block truncate" title={compareSection}>
                              {compareSection}
                            </span>
                            <span className="text-[9.5px] font-mono text-purple-600 dark:text-purple-400 font-bold block">
                              Section B
                            </span>
                          </td>
                          {renderCell(comparisonInsights.slotMapB.get(`${day}_1`), comparisonInsights.slotMapA.get(`${day}_1`), 'purple', 1)}
                          {renderCell(comparisonInsights.slotMapB.get(`${day}_2`), comparisonInsights.slotMapA.get(`${day}_2`), 'purple', 2)}
                          <td className="border-r border-slate-300 dark:border-slate-700 bg-amber-50/70 dark:bg-amber-950/30 text-center font-bold text-[9px] text-amber-900 dark:text-amber-400 p-0.5">
                            B
                          </td>
                          {renderCell(comparisonInsights.slotMapB.get(`${day}_3`), comparisonInsights.slotMapA.get(`${day}_3`), 'purple', 3)}
                          {renderCell(comparisonInsights.slotMapB.get(`${day}_4`), comparisonInsights.slotMapA.get(`${day}_4`), 'purple', 4)}
                          {renderCell(comparisonInsights.slotMapB.get(`${day}_5`), comparisonInsights.slotMapA.get(`${day}_5`), 'purple', 5)}
                          <td className="border-r border-slate-300 dark:border-slate-700 bg-slate-100/90 dark:bg-slate-900/90 text-center font-bold text-[9px] text-indigo-900 dark:text-indigo-300 p-0.5">
                            L
                          </td>
                          {renderCell(comparisonInsights.slotMapB.get(`${day}_6`), comparisonInsights.slotMapA.get(`${day}_6`), 'purple', 6)}
                          {renderCell(comparisonInsights.slotMapB.get(`${day}_7`), comparisonInsights.slotMapA.get(`${day}_7`), 'purple', 7)}
                          {renderCell(comparisonInsights.slotMapB.get(`${day}_8`), comparisonInsights.slotMapA.get(`${day}_8`), 'purple', 8)}
                        </tr>
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {/* VIEW TYPE 2: SYNCHRONIZED DUAL COLUMN */}
          {compareViewType === 'sideBySide' && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="space-y-2.5">
                <div className="flex items-center justify-between px-4 py-2.5 bg-blue-50 dark:bg-blue-950/60 rounded-2xl border border-blue-200 dark:border-blue-800 shadow-xs">
                  <div className="flex items-center gap-2">
                    <Grid className="w-4 h-4 text-blue-600" />
                    <h3 className="font-black text-sm text-blue-900 dark:text-blue-100">{selectedSection}</h3>
                  </div>
                  <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-full bg-blue-100 dark:bg-blue-900/80 text-blue-800 dark:text-blue-200">
                    {entries.length} Slots
                  </span>
                </div>
                <TimetableGrid
                  sectionName={selectedSection}
                  entries={entries}
                  onCellClick={handleCellClick}
                  hideHeader={true}
                  hideToolbar={true}
                  hideRoster={true}
                  compact={true}
                />
              </div>

              <div className="space-y-2.5">
                <div className="flex items-center justify-between px-4 py-2.5 bg-purple-50 dark:bg-purple-950/60 rounded-2xl border border-purple-200 dark:border-purple-800 shadow-xs">
                  <div className="flex items-center gap-2">
                    <Grid className="w-4 h-4 text-purple-600" />
                    <h3 className="font-black text-sm text-purple-900 dark:text-purple-100">{compareSection}</h3>
                  </div>
                  <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-full bg-purple-100 dark:bg-purple-900/80 text-purple-800 dark:text-purple-200">
                    {compareEntries.length} Slots
                  </span>
                </div>
                <TimetableGrid
                  sectionName={compareSection}
                  entries={compareEntries}
                  onCellClick={handleCellClick}
                  hideHeader={true}
                  hideToolbar={true}
                  hideRoster={true}
                  compact={true}
                />
              </div>
            </div>
          )}
        </div>
      )}

      {/* MODE 3: VERTICAL STACK VIEW */}
      {mode === 'stack' && (
        <div className="space-y-6">
          <div className="bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm flex items-center justify-between">
            <div className="flex items-center gap-2">
              <label className="text-xs font-bold text-slate-600 dark:text-slate-400">Select Cohort:</label>
              <select
                value={selectedCohort}
                onChange={(e) => setSelectedCohort(e.target.value)}
                className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 px-4 py-1.5 rounded-xl text-xs font-bold shadow-sm focus:outline-none cursor-pointer"
              >
                <option value="II_AIML">II Year AIML Cohort (Sections A-J)</option>
                <option value="III_AIML">III Year AIML Cohort (Sections A-G)</option>
                <option value="IV_AIML">IV Year AIML Cohort (Sections A-E)</option>
                <option value="OTHER">Other Specialized Branches (CS / DS)</option>
              </select>
            </div>
          </div>

          <div className="space-y-8">
            {stackSections.map((secName) => {
              const secEntries = entries.filter((e) => e.sectionName === secName);
              return (
                <div key={secName} className="space-y-2">
                  <h3 className="text-sm font-bold text-slate-800 dark:text-slate-200 px-1">{secName}</h3>
                  <TimetableGrid sectionName={secName} entries={secEntries} onCellClick={handleCellClick} hideHeader={true} hideToolbar={true} compact={true} />
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* MODE 4: FACULTY SCHEDULES */}
      {mode === 'faculty' && (
        <div className="bg-white dark:bg-slate-900 p-6 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm space-y-6">
          <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 border-b border-slate-200 dark:border-slate-800 pb-4">
            <div>
              <h3 className="text-lg font-extrabold text-slate-900 dark:text-white flex items-center gap-2">
                <UserCheck className="w-5 h-5 text-blue-600" /> Faculty Personal Schedule
              </h3>
              <p className="text-xs text-slate-500 mt-1">Select a faculty member to view their individual teaching matrix.</p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {/* Faculty Search Input */}
              <div className="relative w-48">
                <Search className="w-3 h-3 text-slate-400 absolute left-2.5 top-2.5" />
                <input
                  type="text"
                  placeholder="Search faculty..."
                  value={facultySearchQuery}
                  onChange={(e) => setFacultySearchQuery(e.target.value)}
                  className="w-full pl-7 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none"
                />
              </div>

              {/* Faculty Sort Select */}
              <select
                value={facultySortBy}
                onChange={(e) => setFacultySortBy(e.target.value as any)}
                className="px-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white"
              >
                <option value="NAME_ASC">Sort: Name (A-Z)</option>
                <option value="HOURS_DESC">Sort: Hours (High→Low)</option>
              </select>

              {/* Faculty Dropdown */}
              <select
                value={selectedFacultyId || ""}
                onChange={(e) => setSelectedFacultyId(Number(e.target.value))}
                className="px-3 py-1.5 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white max-w-xs"
              >
                {processedFacultyList.map((f) => (
                  <option key={f.id} value={f.id}>{f.name} ({f.employee_id || `VF-${f.id}`})</option>
                ))}
              </select>

              <button
                onClick={handleDownloadFacultyPdf}
                disabled={downloadingPdf}
                className="px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold transition-colors cursor-pointer"
              >
                Download PDF
              </button>
            </div>

          </div>

          {activeFacultyObject && (
            <TimetableGrid
              sectionName={`${activeFacultyObject.name} Schedule`}
              entries={facultyGridEntries}
              onCellClick={handleCellClick}
            />
          )}
        </div>
      )}

      {/* SLIDE-OVER FREE VENUE & FACULTY INSPECTOR DRAWER */}
      {isInspectorOpen && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-sm flex justify-end animate-in fade-in duration-200">
          <div className="w-full max-w-md bg-white dark:bg-slate-900 h-full p-6 shadow-2xl overflow-y-auto space-y-6 border-l border-slate-200 dark:border-slate-800">
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-4">
              <div className="flex items-center gap-2">
                <Search className="w-5 h-5 text-blue-600" />
                <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Free Venue & Faculty Inspector</h3>
              </div>
              <button onClick={() => setIsInspectorOpen(false)} className="text-slate-400 hover:text-slate-700 dark:hover:text-white text-sm font-bold">
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Time Selector */}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-bold text-slate-500 block mb-1">Select Day:</label>
                <select
                  value={inspectDay}
                  onChange={(e) => setInspectDay(e.target.value)}
                  className="w-full px-3 py-2 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white"
                >
                  {DAYS.map((d) => (
                    <option key={d} value={d}>{d}</option>
                  ))}
                </select>
              </div>

              <div>
                <label className="text-xs font-bold text-slate-500 block mb-1">Select Period:</label>
                <select
                  value={inspectPeriod}
                  onChange={(e) => setInspectPeriod(Number(e.target.value))}
                  className="w-full px-3 py-2 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white"
                >
                  {PERIODS_LIST.map((p) => (
                    <option key={p} value={p}>Period {p}</option>
                  ))}
                </select>
              </div>
            </div>

            {/* Inspector Search Input */}
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                placeholder="Search vacant room code or faculty name..."
                value={inspectorSearchQuery}
                onChange={(e) => setInspectorSearchQuery(e.target.value)}
                className="w-full pl-8 pr-7 py-1.5 text-xs bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none font-medium"
              />
              {inspectorSearchQuery && (
                <button onClick={() => setInspectorSearchQuery("")} className="absolute right-2.5 top-2 text-slate-400 hover:text-slate-600 dark:hover:text-white font-bold text-xs">
                  ✕
                </button>
              )}
            </div>

            {/* Room Type Filter Pills */}
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="text-[11px] font-bold text-slate-400">Type:</span>
              {[
                { id: 'ALL', label: 'All' },
                { id: 'CLASSROOM', label: 'Classrooms' },
                { id: 'LAB', label: 'Labs' },
                { id: 'GPU', label: 'GPU Labs' }
              ].map(f => (
                <button
                  key={f.id}
                  onClick={() => setInspectorRoomTypeFilter(f.id as any)}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-bold transition-all cursor-pointer ${
                    inspectorRoomTypeFilter === f.id
                      ? 'bg-blue-600 text-white shadow-sm'
                      : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-200'
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>

            {/* Vacant Rooms List */}
            <div className="space-y-3">
              <h4 className="text-xs font-extrabold uppercase tracking-wider text-emerald-600 dark:text-emerald-400 flex items-center justify-between">
                <span>Vacant Venues ({freeRoomsAndFaculty.vacantRooms.length})</span>
                <span className="text-[10px] font-bold text-slate-400">
                  {inspectDay} P{inspectPeriod} · {freeRoomsAndFaculty.occupiedRoomsCount} occupied
                </span>
              </h4>
              {freeRoomsAndFaculty.vacantRooms.length === 0 ? (
                <div className="py-6 text-center text-xs text-slate-400 font-medium bg-slate-50 dark:bg-slate-800/50 rounded-xl border border-dashed border-slate-200 dark:border-slate-700">
                  No vacant rooms found for {inspectDay} Period {inspectPeriod} matching filters.
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2 max-h-64 overflow-y-auto pr-1">
                  {freeRoomsAndFaculty.vacantRooms.map((rm: any) => {
                    const code = String(rm.code || rm.room_code || rm);
                    const type = String(rm.room_type || rm.type || (code.includes("AFTF") ? "GPU Lab" : code.startsWith("60") && parseInt(code) >= 604 && parseInt(code) <= 617 ? "Computer Lab" : "Classroom"));
                    const cap = rm.capacity || 60;
                    const block = rm.block || "Block-VI";
                    const isGpu = Boolean(rm.gpu_capable) || code.includes("AFTF");
                    const isLab = type.toUpperCase().includes("LAB") || isGpu;

                    return (
                      <div
                        key={code}
                        className={`p-3 rounded-xl border flex flex-col justify-between text-left transition-all ${
                          isGpu
                            ? "bg-purple-50/60 dark:bg-purple-950/30 border-purple-200 dark:border-purple-800"
                            : isLab
                            ? "bg-indigo-50/60 dark:bg-indigo-950/30 border-indigo-200 dark:border-indigo-800"
                            : "bg-emerald-50/60 dark:bg-emerald-950/30 border-emerald-200 dark:border-emerald-800"
                        }`}
                      >
                        <div className="flex items-center justify-between mb-1">
                          <span className="font-black text-xs text-slate-900 dark:text-white">Room {code}</span>
                          <span className={`text-[9px] px-1.5 py-0.5 rounded font-extrabold ${
                            isGpu ? "bg-purple-200 text-purple-800 dark:bg-purple-900 dark:text-purple-200" :
                            isLab ? "bg-indigo-200 text-indigo-800 dark:bg-indigo-900 dark:text-indigo-200" :
                            "bg-emerald-200 text-emerald-800 dark:bg-emerald-900 dark:text-emerald-200"
                          }`}>
                            {isGpu ? "GPU LAB" : isLab ? "LAB" : "CLASS"}
                          </span>
                        </div>
                        <div className="flex items-center justify-between text-[10px] text-slate-500 dark:text-slate-400 font-medium">
                          <span>{cap} Seats</span>
                          <span>{block}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Available Unassigned Faculty List */}
            <div className="space-y-3 pt-2">
              <h4 className="text-xs font-extrabold uppercase tracking-wider text-blue-600 dark:text-blue-400 flex items-center justify-between">
                <span>Available Faculty ({freeRoomsAndFaculty.availableFaculty.length})</span>
                <span className="text-[10px] font-bold text-slate-400">{inspectDay} P{inspectPeriod}</span>
              </h4>
              <div className="space-y-1.5 max-h-60 overflow-y-auto pr-1">
                {freeRoomsAndFaculty.availableFaculty.map((fac) => (
                  <div key={fac.id} className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 flex items-center justify-between text-xs">
                    <span className="font-bold text-slate-800 dark:text-slate-200">{fac.name}</span>
                    <span className="text-[10px] text-slate-400">{fac.designation || 'Instructor'}</span>
                  </div>
                ))}
              </div>
            </div>

            <button
              onClick={() => setIsInspectorOpen(false)}
              className="w-full py-2.5 bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs rounded-xl transition-colors shadow-md"
            >
              Close Inspector
            </button>
          </div>
        </div>
      )}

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
