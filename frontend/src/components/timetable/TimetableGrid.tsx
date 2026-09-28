"use client";

import React, { useMemo, useState, useEffect } from "react";
import {
  Download,
  Maximize2,
  Minimize2,
  Filter,
  Search,
  AlertTriangle,
  BookOpen,
  FlaskConical,
  Bookmark,
  Building2,
  Printer,
  Sparkles,
  CheckCircle2,
  GraduationCap,
  Layers,
  ChevronDown,
  ChevronUp,
  Clock,
  Eye,
  ArrowRightLeft,
  X,
  Info,
  Calendar,
  Sparkle,
  Zap,
  Check,
  Flame,
  LayoutGrid,
  Users,
  MapPin,
  FileSpreadsheet
} from "lucide-react";
import { VfstrLogo } from "@/components/ui/VfstrLogo";
import { TimetableToolbar } from "./TimetableToolbar";
import { TimetableRoster, SubjectEntry } from "./TimetableRoster";
export type { SubjectEntry };

export interface SlotEntry {
  id: string;
  day: "MON" | "TUE" | "WED" | "THU" | "FRI" | "SAT";
  period: number;
  subjectCode: string;
  roomCode: string;
  facultyName?: string;
  facultyNames?: string[];
  sectionName?: string;
  subjectType: "L" | "P" | "T" | "LIBRARY" | "IDP" | "MINORS_HONORS" | "SL_EL" | "OE" | "CRT" | "QALR" | "BREAK" | "LUNCH" | "COUNSELLING";
  spanPeriods?: number;
  hasClash?: boolean;
  clashReason?: string;
}

interface TimetableGridProps {
  sectionName: string;
  entries: SlotEntry[];
  onCellClick?: (entry: SlotEntry) => void;
  onSlotSwap?: (draggedEntryId: string, targetDay: string, targetPeriod: number) => void;
  showDownloadBtn?: boolean;
  onDownloadPdf?: () => void;
  isFullWidth?: boolean;
  onToggleFullWidth?: () => void;
  hideHeader?: boolean;
  hideToolbar?: boolean;
  hideRoster?: boolean;
  compact?: boolean;
  // Integrated Navigation & Dropdown Props
  versions?: any[];
  selectedVersionId?: number;
  onSelectVersionId?: (id: number) => void;
  sectionYearFilter?: string;
  onSelectYearFilter?: (val: string) => void;
  sectionBranchFilter?: string;
  onSelectBranchFilter?: (val: string) => void;
  sectionSortBy?: string;
  onSelectSortBy?: (val: string) => void;
  selectedSection?: string;
  onSelectSection?: (val: string) => void;
  filteredAndSortedSections?: any[];
  onOpenInspector?: () => void;
  onExportICal?: () => void;
  // Faculty Mode Specific Props
  mode?: 'section' | 'faculty';
  facultyCadreFilter?: string;
  onSelectCadreFilter?: (cadre: string) => void;
  facultyDeptFilter?: string;
  onSelectDeptFilter?: (dept: string) => void;
  selectedFacultyId?: number | null;
  onSelectFacultyId?: (id: number) => void;
  processedFacultyList?: any[];
  facultySortBy?: string;
  onSelectFacultySortBy?: (val: string) => void;
}

const PERIODS = [
  { id: 1,    label: "1", time: "08:15 - 09:05", start: "08:15", end: "09:05" },
  { id: 2,    label: "2", time: "09:05 - 09:55", start: "09:05", end: "09:55" },
  { id: null, label: "BREAK", time: "09:55 - 10:10", isBreak: true },
  { id: 3,    label: "3", time: "10:10 - 11:00", start: "10:10", end: "11:00" },
  { id: 4,    label: "4", time: "11:00 - 11:50", start: "11:00", end: "11:50" },
  { id: 5,    label: "5", time: "11:50 - 12:40", start: "11:50", end: "12:40" },
  { id: null, label: "LUNCH", time: "12:40 - 01:40", isBreak: true },
  { id: 6,    label: "6", time: "01:40 - 02:30", start: "13:40", end: "14:30" },
  { id: 7,    label: "7", time: "02:30 - 03:20", start: "14:30", end: "15:20" },
  { id: 8,    label: "8", time: "03:20 - 04:05", start: "15:20", end: "16:05" },
] as const;

const DAYS = [
  { code: "MON", name: "Monday", num: 1 },
  { code: "TUE", name: "Tuesday", num: 2 },
  { code: "WED", name: "Wednesday", num: 3 },
  { code: "THU", name: "Thursday", num: 4 },
  { code: "FRI", name: "Friday", num: 5 },
  { code: "SAT", name: "Saturday", num: 6 },
] as const;

const SUBJECT_NAMES: Record<string, string> = {
  DS:          "Data Structures",
  DBMS:        "Data Base Management Systems",
  AI:          "Artificial Intelligence Search Methods for Problem Solving",
  OOPS:        "Object Oriented Programming",
  SFCDS:       "Statistical Foundation for Computing and Data Science",
  DMS:         "Discrete Mathematical Structures",
  DEF:         "Data Engineering Foundations",
  DL:          "Deep Learning & Neural Networks",
  WT:          "Web Technologies",
  CV:          "Computer Vision & Image Processing",
  ADS:         "Advanced Data Structures & Algorithms",
  MLOP:        "MLOps & AI Model Deployment",
  IDP:         "Interdisciplinary Project",
  CNS:         "Cryptography & Network Security",
  TM:          "Technical Modules",
  GENAI:       "Generative AI & LLMs",
  IOT:         "Internet of Things & Sensor Networks",
  QALR:        "Quantitative Aptitude & Logical Reasoning",
  KRR:         "Knowledge Representation & Reasoning",
  "Ethics-AI": "Ethics in Artificial Intelligence",
  OE:          "Open Elective Course",
  CRT:         "Campus Recruitment Training",
};

// Course vibrant color palette for "Colors / Course Hue" mode
const COURSE_PALETTE: Record<string, { bg: string; border: string; text: string; badge: string }> = {
  DS:          { bg: "bg-blue-50 dark:bg-blue-950/60", border: "border-blue-500", text: "text-blue-900 dark:text-blue-200", badge: "bg-blue-600 text-white" },
  DBMS:        { bg: "bg-cyan-50 dark:bg-cyan-950/60", border: "border-cyan-500", text: "text-cyan-900 dark:text-cyan-200", badge: "bg-cyan-600 text-white" },
  AI:          { bg: "bg-purple-50 dark:bg-purple-950/60", border: "border-purple-500", text: "text-purple-900 dark:text-purple-200", badge: "bg-purple-600 text-white" },
  OOPS:        { bg: "bg-indigo-50 dark:bg-indigo-950/60", border: "border-indigo-500", text: "text-indigo-900 dark:text-indigo-200", badge: "bg-indigo-600 text-white" },
  SFCDS:       { bg: "bg-emerald-50 dark:bg-emerald-950/60", border: "border-emerald-500", text: "text-emerald-900 dark:text-emerald-200", badge: "bg-emerald-600 text-white" },
  DMS:         { bg: "bg-teal-50 dark:bg-teal-950/60", border: "border-teal-500", text: "text-teal-900 dark:text-teal-200", badge: "bg-teal-600 text-white" },
  DEF:         { bg: "bg-amber-50 dark:bg-amber-950/60", border: "border-amber-500", text: "text-amber-900 dark:text-amber-200", badge: "bg-amber-600 text-white" },
  CC:          { bg: "bg-sky-50 dark:bg-sky-950/60", border: "border-sky-500", text: "text-sky-900 dark:text-sky-200", badge: "bg-sky-600 text-white" },
  DL:          { bg: "bg-violet-50 dark:bg-violet-950/60", border: "border-violet-500", text: "text-violet-900 dark:text-violet-200", badge: "bg-violet-600 text-white" },
  WT:          { bg: "bg-orange-50 dark:bg-orange-950/60", border: "border-orange-500", text: "text-orange-900 dark:text-orange-200", badge: "bg-orange-600 text-white" },
  CV:          { bg: "bg-rose-50 dark:bg-rose-950/60", border: "border-rose-500", text: "text-rose-900 dark:text-rose-200", badge: "bg-rose-600 text-white" },
  COUNSELLING: { bg: "bg-pink-50 dark:bg-pink-950/60", border: "border-pink-500", text: "text-pink-900 dark:text-pink-200", badge: "bg-pink-500 text-white" },
  LIBRARY:     { bg: "bg-yellow-50 dark:bg-yellow-950/60", border: "border-yellow-500", text: "text-yellow-900 dark:text-yellow-200", badge: "bg-yellow-600 text-white" },
  CRT:         { bg: "bg-fuchsia-50 dark:bg-fuchsia-950/60", border: "border-fuchsia-500", text: "text-fuchsia-900 dark:text-fuchsia-200", badge: "bg-fuchsia-600 text-white" },
  ADS:         { bg: "bg-lime-50 dark:bg-lime-950/60", border: "border-lime-500", text: "text-lime-900 dark:text-lime-200", badge: "bg-lime-600 text-white" },
  MLOP:        { bg: "bg-red-50 dark:bg-red-950/60", border: "border-red-500", text: "text-red-900 dark:text-red-200", badge: "bg-red-600 text-white" },
};

const DYNAMIC_PALETTES = [
  { bg: "bg-blue-50 dark:bg-blue-950/60", border: "border-blue-500", text: "text-blue-900 dark:text-blue-200", badge: "bg-blue-600 text-white" },
  { bg: "bg-emerald-50 dark:bg-emerald-950/60", border: "border-emerald-500", text: "text-emerald-900 dark:text-emerald-200", badge: "bg-emerald-600 text-white" },
  { bg: "bg-purple-50 dark:bg-purple-950/60", border: "border-purple-500", text: "text-purple-900 dark:text-purple-200", badge: "bg-purple-600 text-white" },
  { bg: "bg-amber-50 dark:bg-amber-950/60", border: "border-amber-500", text: "text-amber-900 dark:text-amber-200", badge: "bg-amber-600 text-white" },
  { bg: "bg-rose-50 dark:bg-rose-950/60", border: "border-rose-500", text: "text-rose-900 dark:text-rose-200", badge: "bg-rose-600 text-white" },
  { bg: "bg-cyan-50 dark:bg-cyan-950/60", border: "border-cyan-500", text: "text-cyan-900 dark:text-cyan-200", badge: "bg-cyan-600 text-white" },
  { bg: "bg-teal-50 dark:bg-teal-950/60", border: "border-teal-500", text: "text-teal-900 dark:text-teal-200", badge: "bg-teal-600 text-white" },
  { bg: "bg-indigo-50 dark:bg-indigo-950/60", border: "border-indigo-500", text: "text-indigo-900 dark:text-indigo-200", badge: "bg-indigo-600 text-white" },
  { bg: "bg-violet-50 dark:bg-violet-950/60", border: "border-violet-500", text: "text-violet-900 dark:text-violet-200", badge: "bg-violet-600 text-white" },
  { bg: "bg-sky-50 dark:bg-sky-950/60", border: "border-sky-500", text: "text-sky-900 dark:text-sky-200", badge: "bg-sky-600 text-white" },
];

function getCourseHueStyle(cleanSubject: string) {
  if (COURSE_PALETTE[cleanSubject]) return COURSE_PALETTE[cleanSubject];
  let hash = 0;
  for (let i = 0; i < cleanSubject.length; i++) {
    hash = (hash << 5) - hash + cleanSubject.charCodeAt(i);
    hash |= 0;
  }
  const idx = Math.abs(hash) % DYNAMIC_PALETTES.length;
  return DYNAMIC_PALETTES[idx];
}


const SKIP_CODES = new Set(["BREAK", "LUNCH", "LIBRARY", "SL/EL", "IDP", "MINORS_HONORS", "CRT", "SL_EL"]);

function shortFacultyName(entry: SlotEntry): string {
  const rawVal =
    Array.isArray(entry.facultyNames) && entry.facultyNames.length > 0
      ? entry.facultyNames[0]
      : entry.facultyName || "";
  const raw = typeof rawVal === "string" ? rawVal.trim() : String(rawVal || "").trim();
  if (!raw || raw === "undefined" || raw === "null") return "";
  const parts = raw.split(/\s+/);
  if (parts.length <= 2) return raw;
  const title = parts[0].match(/^(Dr|Mr|Ms|Prof)\.?$/i) ? parts[0] + " " : "";
  return title + parts[parts.length - 1];
}

function fullFacultyNames(entry: SlotEntry): string {
  if (Array.isArray(entry.facultyNames) && entry.facultyNames.length > 0) {
    return entry.facultyNames.map(f => typeof f === "string" ? f : String(f || "")).filter(Boolean).join(", ");
  }
  const raw = typeof entry.facultyName === "string" ? entry.facultyName : String(entry.facultyName || "");
  return raw && raw !== "undefined" && raw !== "null" ? raw : "";
}

export const TimetableGrid: React.FC<TimetableGridProps> = ({
  sectionName,
  entries,
  onCellClick,
  onSlotSwap,
  showDownloadBtn,
  onDownloadPdf,
  isFullWidth,
  onToggleFullWidth,
  hideHeader = false,
  hideToolbar = false,
  hideRoster = false,
  compact = false,
  versions,
  selectedVersionId,
  onSelectVersionId,
  sectionYearFilter,
  onSelectYearFilter,
  sectionBranchFilter,
  onSelectBranchFilter,
  sectionSortBy,
  onSelectSortBy,
  selectedSection,
  onSelectSection,
  filteredAndSortedSections,
  onOpenInspector,
  onExportICal,
  mode = 'section',
  facultyCadreFilter,
  onSelectCadreFilter,
  facultyDeptFilter,
  onSelectDeptFilter,
  selectedFacultyId,
  onSelectFacultyId,
  processedFacultyList,
  facultySortBy,
  onSelectFacultySortBy,
}) => {
  const [draggedSlotId, setDraggedSlotId] = useState<string | null>(null);
  const [activeFilter, setActiveFilter] = useState<string>("ALL");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [displayMode, setDisplayMode] = useState<"standard" | "faculty" | "venue" | "course_hue">("standard");
  const [density, setDensity] = useState<"compact" | "normal" | "spacious">("normal");
  const [showRoster, setShowRoster] = useState<boolean>(true);
  const [selectedSlot, setSelectedSlot] = useState<SlotEntry | null>(null);
  const [highlightSubject, setHighlightSubject] = useState<string | null>(null);

  const slotMap = useMemo(() => {
    const map = new Map<string, SlotEntry>();
    entries.forEach((e) => {
      map.set(`${e.day}_${e.period}`, e);
      const span = e.spanPeriods || (e.subjectType === "P" || e.subjectCode?.includes("(P)") ? 2 : 1);
      if (span > 1) {
        for (let s = 1; s < span; s++) {
          const targetP = e.period + s;
          if (!map.has(`${e.day}_${targetP}`)) {
            map.set(`${e.day}_${targetP}`, {
              ...e,
              id: `${e.id || "slot"}_p${targetP}`,
              period: targetP,
              spanPeriods: 1,
            });
          }
        }
      }
    });
    return map;
  }, [entries]);

  // Compute multi-period spans per day so labs render as one seamless wide cell (colSpan)
  const daySpans = useMemo(() => {
    const map = new Map<string, { span: number; skip: boolean }>();
    const periodGroups = [
      [1, 2],
      [3, 4, 5],
      [6, 7, 8],
    ];

    DAYS.forEach((d) => {
      const day = d.code;
      periodGroups.forEach((group) => {
        let i = 0;
        while (i < group.length) {
          const pStart = group[i];
          const entry = slotMap.get(`${day}_${pStart}`);

          if (!entry) {
            map.set(`${day}_${pStart}`, { span: 1, skip: false });
            i++;
            continue;
          }

          const isLab = entry.subjectType === "P" || entry.subjectCode?.includes("(P)");
          const isTaP = entry.subjectCode?.includes("(T&P)");
          const declaredSpan = entry.spanPeriods || 1;

          let span = 1;
          if (isLab || isTaP || declaredSpan > 1) {
            while (i + span < group.length) {
              const nextP = group[i + span];
              const nextEntry = slotMap.get(`${day}_${nextP}`);
              if (
                nextEntry &&
                nextEntry.subjectCode === entry.subjectCode &&
                nextEntry.roomCode === entry.roomCode
              ) {
                span++;
              } else {
                break;
              }
            }
          }

          map.set(`${day}_${pStart}`, { span, skip: false });
          for (let s = 1; s < span; s++) {
            map.set(`${day}_${group[i + s]}`, { span: 1, skip: true });
          }
          i += span;
        }
      });
    });

    return map;
  }, [slotMap]);

  // Extract all distinct subject codes for Quick-Highlight Pills
  const distinctSubjects = useMemo(() => {
    const set = new Set<string>();
    entries.forEach((e) => {
      if (!e || !e.subjectCode) return;
      const clean = e.subjectCode.replace("(P)", "").replace("(T&P)", "").replace("(T)", "").trim();
      if (clean && !SKIP_CODES.has(clean)) set.add(clean);
    });
    return Array.from(set).sort();
  }, [entries]);

  // Computed Detailed Metrics
  const stats = useMemo(() => {
    let lectures = 0;
    let labs = 0;
    let tutorials = 0;
    let library = 0;
    let special = 0;
    let clashes = 0;
    const uniqueRooms = new Set<string>();
    const uniqueFaculties = new Set<string>();

    entries.forEach((e) => {
      if (e.hasClash) clashes++;
      if (e.roomCode && e.roomCode !== "VIRTUAL_LIBRARY") uniqueRooms.add(e.roomCode);
      const fac = fullFacultyNames(e);
      if (fac) uniqueFaculties.add(fac);

      if (e.subjectType === "P" || e.subjectCode?.includes("(P)")) labs++;
      else if (e.subjectType === "T" || e.subjectCode?.includes("(T)")) tutorials++;
      else if (e.subjectType === "LIBRARY" || e.subjectCode?.includes("LIBRARY")) library++;
      else if (["MINORS_HONORS", "SL_EL", "OE", "CRT", "IDP"].includes(e.subjectType)) special++;
      else if (!["BREAK", "LUNCH"].includes(e.subjectType)) lectures++;
    });

    const totalHours = lectures + (labs * 1) + tutorials + library + special;

    return {
      total: entries.length,
      lectures,
      labs,
      tutorials,
      library,
      special,
      clashes,
      totalHours,
      roomsCount: uniqueRooms.size,
      facultiesCount: uniqueFaculties.size,
    };
  }, [entries]);

  const allocationRows = useMemo((): SubjectEntry[] => {
    const map = new Map<string, SubjectEntry>();
    entries.forEach((e) => {
      if (!e || !e.subjectCode) return;
      const strCode = typeof e.subjectCode === "string" ? e.subjectCode : String(e.subjectCode || "");
      const rawCode = strCode
        .replace("(P)", "").replace("(T&P)", "").replace("(T)", "").trim();
      if (!rawCode || SKIP_CODES.has(rawCode)) return;

      const hasTaP = strCode.includes("(T&P)");
      const hasP   = strCode.includes("(P)") || e.subjectType === "P";
      const hasT   = strCode.includes("(T)") || e.subjectType === "T";
      const type: SubjectEntry["type"] = hasTaP ? "T&P" : hasP ? "P" : hasT ? "T" : "L";
      const key = `${rawCode}__${type}`;
      const facs = fullFacultyNames(e);
      const fullName = SUBJECT_NAMES[rawCode] || rawCode;

      const existing = map.get(key);
      if (!existing) {
        map.set(key, { code: rawCode, fullName, type, faculty: facs });
      } else if (!existing.faculty && facs) {
        map.set(key, { ...existing, faculty: facs });
      } else if (existing.faculty && facs && !existing.faculty.includes(facs)) {
        map.set(key, { ...existing, faculty: existing.faculty + ", " + facs });
      }
    });
    const order: Record<string, number> = { L: 0, T: 1, P: 2, "T&P": 3 };
    return Array.from(map.values()).sort((a, b) => order[a.type] - order[b.type]);
  }, [entries]);

  const handleDragStart = (ev: React.DragEvent, entry: SlotEntry) => {
    ev.dataTransfer.setData("text/plain", entry.id);
    setDraggedSlotId(entry.id);
  };
  const handleDragOver  = (ev: React.DragEvent) => ev.preventDefault();
  const handleDrop      = (ev: React.DragEvent, day: string, period: number) => {
    ev.preventDefault();
    const id = ev.dataTransfer.getData("text/plain") || draggedSlotId;
    if (id) onSlotSwap?.(id, day, period);
    setDraggedSlotId(null);
  };

  const handlePrint = () => {
    window.print();
  };

  // High-Range Visibility Visual Style Engine
  const getSlotVisuals = (entry: SlotEntry | undefined) => {
    if (!entry) {
      return {
        cardStyle: "bg-slate-50/50 dark:bg-slate-900/40 border-dashed border-slate-200 dark:border-slate-800 hover:border-indigo-400 hover:bg-indigo-50/20",
        badgeStyle: "bg-slate-100 text-slate-400 dark:bg-slate-800 dark:text-slate-500",
        type: "EMPTY",
        isDimmed: false,
        isHighlighted: false,
      };
    }

    const cleanSubject = entry.subjectCode?.replace("(P)", "").replace("(T&P)", "").replace("(T)", "").trim();

    const matchesHighlight = highlightSubject ? cleanSubject === highlightSubject : true;

    const matchesFilter =
      activeFilter === "ALL" ||
      (activeFilter === "CLASH" && entry.hasClash) ||
      (activeFilter === "LAB" && (entry.subjectType === "P" || entry.subjectCode?.includes("(P)"))) ||
      (activeFilter === "LECTURE" && entry.subjectType === "L" && !entry.subjectCode?.includes("(P)")) ||
      (activeFilter === "TUTORIAL" && (entry.subjectType === "T" || entry.subjectCode?.includes("(T)"))) ||
      (activeFilter === "LIBRARY" && (entry.subjectType === "LIBRARY" || entry.subjectCode?.includes("LIBRARY")));

    const matchesSearch =
      !searchQuery.trim() ||
      entry.subjectCode.toLowerCase().includes(searchQuery.toLowerCase()) ||
      (entry.facultyName && entry.facultyName.toLowerCase().includes(searchQuery.toLowerCase())) ||
      (entry.roomCode && entry.roomCode.toLowerCase().includes(searchQuery.toLowerCase()));

    const isDimmed = !(matchesFilter && matchesSearch && matchesHighlight);
    const isHighlighted = (highlightSubject && cleanSubject === highlightSubject) || (searchQuery.trim().length > 0 && matchesSearch);

    // Hard Clash
    if (entry.hasClash) {
      return {
        cardStyle: "bg-rose-50/90 dark:bg-rose-950/80 border-l-[4px] border-l-rose-600 ring-1 ring-inset ring-rose-500/30 text-rose-950 dark:text-rose-100",
        badgeStyle: "bg-rose-600 text-white font-bold",
        type: "CLASH",
        isDimmed: false,
        isHighlighted: true,
      };
    }

    // Display mode: Course Hue / Colors
    if (displayMode === "course_hue") {
      const p = getCourseHueStyle(cleanSubject);
      return {
        cardStyle: `${p.bg} border-l-[4px] ${p.border} ${p.text}`,
        badgeStyle: p.badge,
        type: "COURSE_HUE",
        isDimmed,
        isHighlighted,
      };
    }

    const isLab = entry ? (entry.subjectType === "P" || entry.subjectCode?.includes("(P)")) : false;
    const isTutorial = entry ? (entry.subjectType === "T" || entry.subjectCode?.includes("(T)")) : false;
    const isLibrary = entry ? (entry.subjectType === "LIBRARY" || entry.subjectCode?.includes("LIBRARY")) : false;
    const isCounselling = entry ? (entry.subjectType === "COUNSELLING" || entry.subjectCode?.includes("COUNSEL") || entry.subjectCode?.includes("MENTOR")) : false;
    const isSkillCrt = entry ? (entry.subjectType === "CRT" || entry.subjectCode === "CC" || entry.subjectCode?.startsWith("CC ") || entry.subjectCode?.includes("CRT")) : false;
    const isSpecial = entry ? ["MINORS_HONORS", "SL_EL", "OE", "IDP"].includes(entry.subjectType) : false;

    if (isLab) {
      return {
        cardStyle: "bg-purple-50/90 dark:bg-purple-950/45 border-l-[4px] border-l-purple-600 dark:border-l-purple-400 hover:bg-purple-100/95 dark:hover:bg-purple-900/50 text-purple-950 dark:text-purple-100",
        badgeStyle: "bg-purple-600 text-white font-black shadow-xs",
        type: "LAB",
        isDimmed,
        isHighlighted,
      };
    }

    if (isTutorial) {
      return {
        cardStyle: "bg-emerald-50/90 dark:bg-emerald-950/45 border-l-[4px] border-l-emerald-600 dark:border-l-emerald-400 hover:bg-emerald-100/95 dark:hover:bg-emerald-900/50 text-emerald-950 dark:text-emerald-100",
        badgeStyle: "bg-emerald-600 text-white font-black shadow-xs",
        type: "TUTORIAL",
        isDimmed,
        isHighlighted,
      };
    }

    if (isLibrary) {
      return {
        cardStyle: "bg-amber-50/90 dark:bg-amber-950/45 border-l-[4px] border-l-amber-500 dark:border-l-amber-400 hover:bg-amber-100/95 dark:hover:bg-amber-900/50 text-amber-950 dark:text-amber-100",
        badgeStyle: "bg-amber-500 text-white font-black shadow-xs",
        type: "LIBRARY",
        isDimmed,
        isHighlighted,
      };
    }

    if (isCounselling) {
      return {
        cardStyle: "bg-rose-50/90 dark:bg-rose-950/45 border-l-[4px] border-l-rose-500 dark:border-l-rose-400 hover:bg-rose-100/95 dark:hover:bg-rose-900/50 text-rose-950 dark:text-rose-100",
        badgeStyle: "bg-rose-500 text-white font-black shadow-xs",
        type: "COUNSELLING",
        isDimmed,
        isHighlighted,
      };
    }

    if (isSkillCrt) {
      return {
        cardStyle: "bg-sky-50/90 dark:bg-sky-950/45 border-l-[4px] border-l-sky-600 dark:border-l-sky-400 hover:bg-sky-100/95 dark:hover:bg-sky-900/50 text-sky-950 dark:text-sky-100",
        badgeStyle: "bg-sky-600 text-white font-black shadow-xs",
        type: "CRT",
        isDimmed,
        isHighlighted,
      };
    }

    if (isSpecial) {
      return {
        cardStyle: "bg-indigo-50/85 dark:bg-indigo-950/40 border-l-[4px] border-l-indigo-600 dark:border-l-indigo-400 hover:bg-indigo-100/90 dark:hover:bg-indigo-900/40 text-indigo-950 dark:text-indigo-100",
        badgeStyle: "bg-indigo-600 text-white font-black shadow-xs",
        type: "SPECIAL",
        isDimmed,
        isHighlighted,
      };
    }

    // Standard Theory Lecture
    return {
      cardStyle: "bg-blue-50/75 dark:bg-blue-950/30 border-l-[4px] border-l-blue-600 dark:border-l-blue-400 hover:bg-blue-100/80 dark:hover:bg-blue-900/40 text-blue-950 dark:text-blue-100",
      badgeStyle: "bg-blue-600 text-white font-black shadow-xs",
      type: "LECTURE",
      isDimmed,
      isHighlighted,
    };
  };

  const effectiveDensity = compact ? "compact" : density;
  const heightClass =
    effectiveDensity === "compact" ? "min-h-[44px]" : effectiveDensity === "spacious" ? "min-h-[68px]" : "min-h-[50px]";

  return (
    <div className="w-full rounded-2xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-950 shadow-xl overflow-hidden transition-all print:shadow-none print:border-none">
      
      {/* 1. EXECUTIVE INSTITUTIONAL BANNER */}
      {!hideHeader && (
        <div className="p-3 sm:p-4 bg-gradient-to-r from-slate-950 via-slate-900 to-indigo-950 text-white border-b border-indigo-900/40 flex flex-col xl:flex-row items-start xl:items-center justify-between gap-3 relative overflow-hidden">
          {/* Subtle Ambient Background Glow */}
          <div className="absolute top-0 right-0 w-96 h-96 bg-indigo-500/10 rounded-full blur-3xl pointer-events-none -mr-20 -mt-20"></div>

          {/* Left: Brand Identity, Insignia & Section Metadata */}
          <div className="flex items-center gap-3 relative z-10">
            <div className="p-1.5 bg-white/10 backdrop-blur-md rounded-xl border border-white/20 shadow-md shrink-0">
              <VfstrLogo size={36} />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[10px] font-black uppercase tracking-wider text-indigo-300 bg-indigo-900/70 px-2 py-0.5 rounded border border-indigo-700/70">
                  VFSTR ACSE • Sem I 2026-27
                </span>
                <span className="text-slate-500 text-xs">•</span>
                <span className="text-xs font-semibold text-slate-300">
                  Timetable Matrix — {sectionName}
                </span>
              </div>

              <div className="mt-0.5 flex flex-wrap items-center gap-2.5">
                <h1 className="text-lg sm:text-xl font-black tracking-tight text-white flex items-center gap-2">
                  {sectionName}
                </h1>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-bold flex items-center gap-1.5 shadow-2xs">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
                  ACTIVE
                </span>
              </div>
            </div>
          </div>

          {/* Right: High-Visibility Summary KPI Chips */}
          <div className="flex flex-wrap items-center gap-2 w-full xl:w-auto relative z-10">
            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              <BookOpen className="w-3 h-3 text-blue-300" />
              <span className="text-slate-400 text-[10px] uppercase font-bold">Lec:</span>
              <span className="font-black text-white text-xs">{stats.lectures}</span>
            </div>

            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              <FlaskConical className="w-3 h-3 text-purple-300" />
              <span className="text-slate-400 text-[10px] uppercase font-bold">Lab:</span>
              <span className="font-black text-white text-xs">{stats.labs}</span>
            </div>

            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              <Bookmark className="w-3 h-3 text-emerald-300" />
              <span className="text-slate-400 text-[10px] uppercase font-bold">Tut:</span>
              <span className="font-black text-white text-xs">{stats.tutorials}</span>
            </div>

            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              <Users className="w-3 h-3 text-indigo-300" />
              <span className="text-slate-400 text-[10px] uppercase font-bold">Faculty:</span>
              <span className="font-black text-white text-xs">{stats.facultiesCount}</span>
            </div>

            {/* Clash Badge */}
            <div
              className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-bold border transition-all ${
                stats.clashes > 0
                  ? "bg-rose-600/30 text-rose-200 border-rose-500/60 shadow-lg shadow-rose-500/20 animate-pulse"
                  : "bg-emerald-600/20 text-emerald-200 border-emerald-500/40"
              }`}
            >
              {stats.clashes > 0 ? <AlertTriangle className="w-3 h-3 text-rose-400" /> : <CheckCircle2 className="w-3 h-3 text-emerald-300" />}
              <span className="font-black text-xs">{stats.clashes > 0 ? `${stats.clashes} Clashes` : "0 Clashes"}</span>
            </div>
          </div>
        </div>
      )}

      {/* 2. HIGH-RANGE INTERACTIVE COMMAND TOOLBAR */}
      {!hideToolbar && (
        <TimetableToolbar
          activeFilter={activeFilter}
          setActiveFilter={setActiveFilter}
          stats={stats}
          displayMode={displayMode}
          setDisplayMode={setDisplayMode}
          searchQuery={searchQuery}
          setSearchQuery={setSearchQuery}
          density={density}
          setDensity={setDensity}
          onPrint={handlePrint}
          showDownloadBtn={showDownloadBtn}
          onDownloadPdf={onDownloadPdf}
          isFullWidth={isFullWidth}
          onToggleFullWidth={onToggleFullWidth}
          distinctSubjects={distinctSubjects}
          highlightSubject={highlightSubject}
          setHighlightSubject={setHighlightSubject}
          versions={versions}
          selectedVersionId={selectedVersionId}
          onSelectVersionId={onSelectVersionId}
          sectionYearFilter={sectionYearFilter}
          onSelectYearFilter={onSelectYearFilter}
          sectionBranchFilter={sectionBranchFilter}
          onSelectBranchFilter={onSelectBranchFilter}
          sectionSortBy={sectionSortBy}
          onSelectSortBy={onSelectSortBy}
          selectedSection={selectedSection || sectionName}
          onSelectSection={onSelectSection}
          filteredAndSortedSections={filteredAndSortedSections}
          onOpenInspector={onOpenInspector}
          onExportICal={onExportICal}
          mode={mode}
          facultyCadreFilter={facultyCadreFilter}
          onSelectCadreFilter={onSelectCadreFilter}
          facultyDeptFilter={facultyDeptFilter}
          onSelectDeptFilter={onSelectDeptFilter}
          selectedFacultyId={selectedFacultyId}
          onSelectFacultyId={onSelectFacultyId}
          processedFacultyList={processedFacultyList}
          facultySortBy={facultySortBy}
          onSelectFacultySortBy={onSelectFacultySortBy}
        />
      )}

      {/* 3. TIMETABLE MATRIX HIGH-VISIBILITY GRID */}
      <div className="w-full overflow-x-auto relative">
        <table className="w-full border-collapse text-xs table-fixed min-w-[880px] border border-slate-300 dark:border-slate-700">
          <colgroup>
            <col className="w-[6%] min-w-[50px]" />
            <col className="w-[11%] min-w-[76px]" />
            <col className="w-[11%] min-w-[76px]" />
            <col className="w-[2.5%] min-w-[22px]" />
            <col className="w-[11%] min-w-[76px]" />
            <col className="w-[11%] min-w-[76px]" />
            <col className="w-[11%] min-w-[76px]" />
            <col className="w-[2.5%] min-w-[22px]" />
            <col className="w-[11%] min-w-[76px]" />
            <col className="w-[11%] min-w-[76px]" />
            <col className="w-[11%] min-w-[76px]" />
          </colgroup>
          <thead>
            {/* Period Header Row */}
            <tr className="bg-slate-100 dark:bg-slate-900 border-b border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 text-center font-black">
              <th className="py-2.5 px-1 border-r border-slate-300 dark:border-slate-700 bg-slate-200/90 dark:bg-slate-950 font-black text-xs uppercase tracking-wider text-slate-800 dark:text-slate-200 truncate">
                Day / Hr
              </th>
              <th className="py-2.5 px-1 border-r border-slate-300 dark:border-slate-700 text-xs sm:text-sm font-black">Period 1</th>
              <th className="py-2.5 px-1 border-r border-slate-300 dark:border-slate-700 text-xs sm:text-sm font-black">Period 2</th>
              <th className="py-1 px-1 border-x-2 border-amber-300 dark:border-amber-700 bg-amber-100 dark:bg-amber-950/60 text-[9.5px] text-amber-900 dark:text-amber-200 font-black uppercase tracking-wider">
                BREAK
              </th>
              <th className="py-2.5 px-1 border-r border-slate-300 dark:border-slate-700 text-xs sm:text-sm font-black">Period 3</th>
              <th className="py-2.5 px-1 border-r border-slate-300 dark:border-slate-700 text-xs sm:text-sm font-black">Period 4</th>
              <th className="py-2.5 px-1 border-r border-slate-300 dark:border-slate-700 text-xs sm:text-sm font-black">Period 5</th>
              <th className="py-1 px-1 border-x-2 border-indigo-300 dark:border-indigo-700 bg-indigo-100 dark:bg-indigo-950/60 text-[9.5px] text-indigo-900 dark:text-indigo-200 font-black uppercase tracking-wider">
                LUNCH
              </th>
              <th className="py-2.5 px-1 border-r border-slate-300 dark:border-slate-700 text-xs sm:text-sm font-black">Period 6</th>
              <th className="py-2.5 px-1 border-r border-slate-300 dark:border-slate-700 text-xs sm:text-sm font-black">Period 7</th>
              <th className="py-2.5 px-1 text-xs sm:text-sm font-black">Period 8</th>
            </tr>

            {/* Time Breakdown Subheader */}
            <tr className="bg-slate-50 dark:bg-slate-900/80 border-b border-slate-300 dark:border-slate-700 text-[9.5px] font-mono font-bold text-slate-600 dark:text-slate-400 text-center">
              <th className="py-1 px-0.5 border-r border-slate-300 dark:border-slate-700 bg-slate-100 dark:bg-slate-900 text-slate-600 dark:text-slate-400">
                TIMINGS
              </th>
              <th className="py-1 px-0.5 border-r border-slate-300 dark:border-slate-700">08:15–09:05</th>
              <th className="py-1 px-0.5 border-r border-slate-300 dark:border-slate-700">09:05–09:55</th>
              <th className="py-0.5 px-1 border-x-2 border-amber-300 dark:border-amber-700 bg-amber-50 dark:bg-amber-950/40 text-[8.5px] text-amber-900 dark:text-amber-300 font-bold">
                09:55–10:10
              </th>
              <th className="py-1 px-0.5 border-r border-slate-300 dark:border-slate-700">10:10–11:00</th>
              <th className="py-1 px-0.5 border-r border-slate-300 dark:border-slate-700">11:00–11:50</th>
              <th className="py-1 px-0.5 border-r border-slate-300 dark:border-slate-700">11:50–12:40</th>
              <th className="py-0.5 px-1 border-x-2 border-indigo-300 dark:border-indigo-700 bg-indigo-50 dark:bg-indigo-950/40 text-[8.5px] text-indigo-900 dark:text-indigo-300 font-bold">
                12:40–01:40
              </th>
              <th className="py-1 px-0.5 border-r border-slate-300 dark:border-slate-700">01:40–02:30</th>
              <th className="py-1 px-0.5 border-r border-slate-300 dark:border-slate-700">02:30–03:20</th>
              <th className="py-1 px-0.5">03:20–04:05</th>
            </tr>
          </thead>

          <tbody className="divide-y divide-slate-300 dark:divide-slate-700">
            {DAYS.map((dayObj, dIdx) => {
              const day = dayObj.code;
              return (
                <tr key={day} className="border-b border-slate-300 dark:border-slate-700 hover:bg-slate-50/50 dark:hover:bg-slate-900/30 transition-colors">
                  
                  {/* Leftmost Day Column */}
                  <td className="p-2 border-r border-slate-300 dark:border-slate-700 bg-slate-100 dark:bg-slate-900 text-slate-900 dark:text-white text-center font-black">
                    <div className="flex flex-col items-center">
                      <span className="text-sm sm:text-base font-black tracking-tight">{day}</span>
                      <span className="text-[9.5px] font-mono text-slate-500 font-bold">{dayObj.name}</span>
                    </div>
                  </td>

                  {PERIODS.map((p, pIdx) => {
                    // Spanning Break & Lunch Columns
                    if ("isBreak" in p && p.isBreak) {
                      if (dIdx === 0) {
                        const isLunch = p.label === "LUNCH";
                        return (
                          <td
                            key={pIdx}
                            rowSpan={6}
                            className={`border-x-2 text-center align-middle p-1.5 select-none ${
                              isLunch
                                ? "border-indigo-300 dark:border-indigo-700 bg-indigo-50/90 dark:bg-indigo-950/40"
                                : "border-amber-300 dark:border-amber-700 bg-amber-50/90 dark:bg-amber-950/40"
                            }`}
                          >
                            <div className={`flex flex-col items-center justify-center gap-1.5 rounded-full border py-6 px-1 shadow-2xs [writing-mode:vertical-lr] rotate-180 mx-auto ${
                              isLunch
                                ? "border-indigo-300 dark:border-indigo-700 bg-indigo-100/90 dark:bg-indigo-900/40"
                                : "border-amber-300 dark:border-amber-700 bg-amber-100/90 dark:bg-amber-900/40"
                            }`}>
                              <span className={`font-black tracking-widest text-[10px] uppercase ${
                                isLunch ? "text-indigo-900 dark:text-indigo-200" : "text-amber-900 dark:text-amber-200"
                              }`}>
                                {p.label}
                              </span>
                              <span className={`text-[8.5px] font-mono font-bold ${
                                isLunch ? "text-indigo-700 dark:text-indigo-400" : "text-amber-700 dark:text-amber-400"
                              }`}>
                                {isLunch ? "12:40 - 01:40" : "09:55 - 10:10"}
                              </span>
                            </div>
                          </td>
                        );
                      }
                      return null;
                    }

                    const periodId = p.id!;
                    const spanInfo = daySpans.get(`${day}_${periodId}`) || { span: 1, skip: false };
                    if (spanInfo.skip) return null;

                    const entry = slotMap.get(`${day}_${periodId}`);
                    const visuals = getSlotVisuals(entry);
                    const facShort = entry ? shortFacultyName(entry) : "";
                    const facFull  = entry ? fullFacultyNames(entry) : "";
                    const subjFull = entry?.subjectCode
                      ? SUBJECT_NAMES[entry.subjectCode.replace("(P)", "").replace("(T&P)", "").replace("(T)", "").trim()] || entry.subjectCode
                      : "";

                    const isSelected = selectedSlot?.id && entry?.id && selectedSlot.id === entry.id;
                    const isLab = entry ? (entry.subjectType === "P" || entry.subjectCode?.includes("(P)")) : false;

                    return (
                      <td
                        key={pIdx}
                        colSpan={spanInfo.span}
                        data-testid={`slot-cell-${day}-${periodId}`}
                        draggable={!!entry}
                        onDragStart={(ev) => entry && handleDragStart(ev, entry)}
                        onDragOver={handleDragOver}
                        onDrop={(ev) => handleDrop(ev, day, periodId)}
                        onClick={() => {
                          if (entry) {
                            setSelectedSlot(entry);
                            onCellClick?.(entry);
                          } else {
                            const newSlot: SlotEntry = {
                              id: "",
                              day: day as any,
                              period: periodId,
                              subjectCode: "",
                              roomCode: "",
                              sectionName: sectionName,
                              subjectType: "L",
                            };
                            setSelectedSlot(newSlot);
                            onCellClick?.(newSlot);
                          }
                        }}
                        className={`border-r border-b border-slate-200 dark:border-slate-800 p-0 align-top relative select-none ${heightClass}`}
                      >
                        {entry ? (
                          <div
                            title={`${subjFull} ${facFull ? `• ${facFull}` : ""} ${entry.roomCode ? `• Room ${entry.roomCode}` : ""}`}
                            className={`w-full h-full min-h-[50px] p-2 flex flex-col justify-between transition-colors duration-150 cursor-pointer ${
                              visuals.cardStyle
                            } ${
                              isSelected
                                ? "ring-2 ring-inset ring-slate-900 dark:ring-white z-10"
                                : ""
                            } ${visuals.isDimmed ? "opacity-25 grayscale" : "opacity-100"}`}
                          >
                            {/* Top Row: Subject Code & Compact Badge */}
                            <div className="flex items-center justify-between gap-1 w-full">
                              <div className="flex items-center gap-1.5 truncate">
                                <span className="font-black text-xs sm:text-sm tracking-tight text-slate-950 dark:text-white">
                                  {entry.subjectCode}
                                </span>
                                {spanInfo.span > 1 && (
                                  <span className="text-[10px] font-bold text-purple-700 dark:text-purple-300 shrink-0">
                                    ({spanInfo.span}h Contiguous)
                                  </span>
                                )}
                              </div>

                              <div className="flex items-center gap-1 shrink-0">
                                {spanInfo.span > 1 ? (
                                  <span className="inline-flex items-center gap-1 text-[9px] font-black px-1.5 py-0.5 rounded bg-purple-600 text-white shadow-xs">
                                    <FlaskConical className="w-2.5 h-2.5 text-white" />
                                    {spanInfo.span}H LAB
                                  </span>
                                ) : isLab ? (
                                  <span className="inline-flex items-center gap-0.5 text-[8.5px] font-black px-1.5 py-0.5 rounded bg-purple-600 text-white shadow-xs">
                                    <FlaskConical className="w-2 h-2 text-white" />
                                    LAB
                                  </span>
                                ) : entry.subjectType === "T" || entry.subjectCode?.includes("(T)") ? (
                                  <span className="inline-flex items-center gap-0.5 text-[8.5px] font-black px-1.5 py-0.5 rounded bg-emerald-600 text-white shadow-xs">
                                    <Bookmark className="w-2 h-2 text-white" />
                                    TUT
                                  </span>
                                ) : entry.subjectType === "LIBRARY" || entry.subjectCode?.includes("LIBRARY") ? (
                                  <span className="inline-flex items-center text-[8.5px] font-black px-1.5 py-0.5 rounded bg-amber-500 text-white shadow-xs">
                                    LIB
                                  </span>
                                ) : entry.subjectType === "COUNSELLING" || entry.subjectCode?.includes("COUNSEL") || entry.subjectCode?.includes("MENTOR") ? (
                                  <span className="inline-flex items-center text-[8.5px] font-black px-1.5 py-0.5 rounded bg-rose-500 text-white shadow-xs">
                                    MENTOR
                                  </span>
                                ) : entry.subjectType === "CRT" || entry.subjectCode === "CC" || entry.subjectCode?.startsWith("CC ") || entry.subjectCode?.includes("CRT") ? (
                                  <span className="inline-flex items-center text-[8.5px] font-black px-1.5 py-0.5 rounded bg-sky-600 text-white shadow-xs">
                                    SKILL
                                  </span>
                                ) : ["MINORS_HONORS", "SL_EL", "OE", "IDP"].includes(entry.subjectType) ? (
                                  <span className="inline-flex items-center text-[8.5px] font-black px-1.5 py-0.5 rounded bg-indigo-600 text-white shadow-xs">
                                    {entry.subjectType.replace("_", "/")}
                                  </span>
                                ) : (
                                  <span className="text-[8.5px] font-black px-1.5 py-0.5 rounded bg-blue-600 text-white shadow-xs">
                                    LEC
                                  </span>
                                )}

                                {entry.hasClash && (
                                  <span className="flex h-2 w-2 relative">
                                    <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
                                    <span className="relative inline-flex rounded-full h-2 w-2 bg-red-600"></span>
                                  </span>
                                )}
                              </div>
                            </div>

                            {/* Bottom Row: Room Code Badge & Faculty Name */}
                            <div className="flex items-center justify-between gap-1.5 pt-1 border-t border-slate-200/60 dark:border-slate-800/60 w-full text-[9.5px]">
                              {entry.roomCode && entry.roomCode !== "VIRTUAL_LIBRARY" ? (
                                <span className="inline-flex items-center gap-1 font-mono font-bold text-[9px] px-1.5 py-0.5 rounded bg-white dark:bg-slate-800 text-slate-800 dark:text-slate-200 border border-slate-200 dark:border-slate-700 shadow-2xs shrink-0">
                                  <Building2 className="w-2.5 h-2.5 text-slate-500 dark:text-slate-400" />
                                  {entry.roomCode}
                                </span>
                              ) : entry.roomCode === "VIRTUAL_LIBRARY" ? (
                                <span className="font-bold text-slate-700 dark:text-slate-300 text-[9px] italic">
                                  Library
                                </span>
                              ) : <span />}

                              {mode === "faculty" ? (
                                entry.sectionName && (
                                  <span
                                    className="text-slate-900 dark:text-white font-bold text-[9.5px] truncate max-w-[120px] text-right bg-white/70 dark:bg-slate-800 px-1.5 py-0.5 rounded border border-slate-200 dark:border-slate-700"
                                    title={entry.sectionName}
                                  >
                                    {entry.sectionName}
                                  </span>
                                )
                              ) : (
                                facShort && displayMode !== "faculty" && (
                                  <span
                                    className="text-slate-800 dark:text-slate-200 font-bold text-[9.5px] truncate max-w-[140px] text-right"
                                    title={facFull}
                                  >
                                    {facShort}
                                  </span>
                                )
                              )}
                            </div>
                          </div>
                        ) : (
                          <div className="w-full h-full min-h-[50px] flex items-center justify-center bg-slate-50/25 dark:bg-slate-900/15 text-slate-300 dark:text-slate-600 hover:bg-indigo-50/30 dark:hover:bg-indigo-950/20 hover:text-indigo-500 transition-colors cursor-pointer">
                            <span className="text-[10px] font-medium tracking-wider uppercase opacity-40">Free</span>
                          </div>
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* 4. ACTIVE SLOT INSPECTOR DRAWER (When a slot is clicked) */}
      {selectedSlot && (
        <div className="p-4 sm:p-5 bg-gradient-to-r from-indigo-50 via-slate-50 to-indigo-50 dark:from-slate-900 dark:via-indigo-950/40 dark:to-slate-900 border-t border-indigo-200 dark:border-indigo-900 flex flex-col md:flex-row items-start md:items-center justify-between gap-4 transition-all">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-2xl bg-indigo-600 text-white font-black text-sm shadow-md shrink-0">
              {selectedSlot.subjectCode || "NEW"}
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h4 className="text-sm font-black text-slate-900 dark:text-white">
                  {selectedSlot.subjectCode
                    ? SUBJECT_NAMES[selectedSlot.subjectCode.replace("(P)", "").replace("(T&P)", "").replace("(T)", "").trim()] || selectedSlot.subjectCode
                    : "Unassigned Time Slot"}
                </h4>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-indigo-200 dark:bg-indigo-900 text-indigo-900 dark:text-indigo-200 font-bold">
                  {selectedSlot.day} • Period {selectedSlot.period}
                </span>
                {selectedSlot.hasClash && (
                  <span className="text-[10px] font-black px-2 py-0.5 rounded bg-red-600 text-white animate-pulse">
                    CLASH: {selectedSlot.clashReason}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5 flex flex-wrap items-center gap-3">
                <span>
                  <strong>Instructor:</strong> {fullFacultyNames(selectedSlot) || "Department Instructor"}
                </span>
                <span>•</span>
                <span>
                  <strong>Venue:</strong> Room {selectedSlot.roomCode || "Not Assigned"}
                </span>
                <span>•</span>
                <span>
                  <strong>Section:</strong> {selectedSlot.sectionName || sectionName}
                </span>
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 self-end md:self-center">
            <button
              onClick={() => onCellClick?.(selectedSlot)}
              className="px-3.5 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-black shadow-md cursor-pointer transition-colors"
            >
              Edit Slot in Modal
            </button>
            <button
              onClick={() => setSelectedSlot(null)}
              className="p-1.5 rounded-xl border border-slate-300 dark:border-slate-700 text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {/* 5. FACULTY & COURSE ALLOCATION ROSTER */}
      {!hideRoster && (
        <TimetableRoster
          sectionName={sectionName}
          allocationRows={allocationRows}
          showRoster={showRoster}
          setShowRoster={setShowRoster}
        />
      )}
    </div>
  );
};