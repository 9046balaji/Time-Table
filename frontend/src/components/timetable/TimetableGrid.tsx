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
  subjectType: "L" | "P" | "T" | "LIBRARY" | "IDP" | "MINORS_HONORS" | "SL_EL" | "OE" | "CRT" | "QALR" | "BREAK" | "LUNCH";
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

// Course vibrant color palette for "Heatmap / Course Hue" mode
const COURSE_PALETTE: Record<string, { bg: string; border: string; text: string; badge: string }> = {
  DS:    { bg: "bg-blue-50 dark:bg-blue-950/60", border: "border-blue-500", text: "text-blue-900 dark:text-blue-200", badge: "bg-blue-600 text-white" },
  DBMS:  { bg: "bg-cyan-50 dark:bg-cyan-950/60", border: "border-cyan-500", text: "text-cyan-900 dark:text-cyan-200", badge: "bg-cyan-600 text-white" },
  AI:    { bg: "bg-purple-50 dark:bg-purple-950/60", border: "border-purple-500", text: "text-purple-900 dark:text-purple-200", badge: "bg-purple-600 text-white" },
  OOPS:  { bg: "bg-indigo-50 dark:bg-indigo-950/60", border: "border-indigo-500", text: "text-indigo-900 dark:text-indigo-200", badge: "bg-indigo-600 text-white" },
  SFCDS: { bg: "bg-emerald-50 dark:bg-emerald-950/60", border: "border-emerald-500", text: "text-emerald-900 dark:text-emerald-200", badge: "bg-emerald-600 text-white" },
  DMS:   { bg: "bg-teal-50 dark:bg-teal-950/60", border: "border-teal-500", text: "text-teal-900 dark:text-teal-200", badge: "bg-teal-600 text-white" },
  DL:    { bg: "bg-violet-50 dark:bg-violet-950/60", border: "border-violet-500", text: "text-violet-900 dark:text-violet-200", badge: "bg-violet-600 text-white" },
  WT:    { bg: "bg-amber-50 dark:bg-amber-950/60", border: "border-amber-500", text: "text-amber-900 dark:text-amber-200", badge: "bg-amber-600 text-white" },
  CV:    { bg: "bg-rose-50 dark:bg-rose-950/60", border: "border-rose-500", text: "text-rose-900 dark:text-rose-200", badge: "bg-rose-600 text-white" },
};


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
    entries.forEach((e) => map.set(`${e.day}_${e.period}`, e));
    return map;
  }, [entries]);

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
        cardStyle: "bg-rose-50 dark:bg-rose-950/70 border-l-[3.5px] border-l-red-600 border-t border-r border-b border-red-400 dark:border-red-600 shadow-sm",
        badgeStyle: "bg-red-600 text-white font-black",
        type: "CLASH",
        isDimmed: false,
        isHighlighted: true,
      };
    }

    // Display mode: Course Hue
    if (displayMode === "course_hue" && COURSE_PALETTE[cleanSubject]) {
      const p = COURSE_PALETTE[cleanSubject];
      return {
        cardStyle: `${p.bg} border-l-[3.5px] ${p.border} border-t border-r border-b border-slate-300 dark:border-slate-700 shadow-2xs`,
        badgeStyle: p.badge,
        type: "COURSE_HUE",
        isDimmed,
        isHighlighted,
      };
    }

    const isLab = entry.subjectType === "P" || entry.subjectCode?.includes("(P)");
    const isTutorial = entry.subjectType === "T" || entry.subjectCode?.includes("(T)");
    const isLibrary = entry.subjectType === "LIBRARY" || entry.subjectCode?.includes("LIBRARY");
    const isSpecial = ["MINORS_HONORS", "SL_EL", "OE", "CRT", "IDP"].includes(entry.subjectType);

    if (isLab) {
      return {
        cardStyle: "bg-purple-50/70 dark:bg-purple-950/30 border-l-[3.5px] border-l-purple-600 dark:border-l-purple-400 border-t border-r border-b border-slate-300 dark:border-slate-700 shadow-2xs",
        badgeStyle: "bg-purple-600 text-white font-black shadow-2xs",
        type: "LAB",
        isDimmed,
        isHighlighted,
      };
    }

    if (isTutorial) {
      return {
        cardStyle: "bg-emerald-50/70 dark:bg-emerald-950/30 border-l-[3.5px] border-l-emerald-600 dark:border-l-emerald-400 border-t border-r border-b border-slate-300 dark:border-slate-700 shadow-2xs",
        badgeStyle: "bg-emerald-600 text-white font-black shadow-2xs",
        type: "TUTORIAL",
        isDimmed,
        isHighlighted,
      };
    }

    if (isLibrary) {
      return {
        cardStyle: "bg-amber-50/70 dark:bg-amber-950/30 border-l-[3.5px] border-l-amber-600 dark:border-l-amber-400 border-t border-r border-b border-slate-300 dark:border-slate-700 shadow-2xs",
        badgeStyle: "bg-amber-600 text-white font-black shadow-2xs",
        type: "LIBRARY",
        isDimmed,
        isHighlighted,
      };
    }

    if (isSpecial) {
      return {
        cardStyle: "bg-indigo-50/70 dark:bg-indigo-950/30 border-l-[3.5px] border-l-indigo-600 dark:border-l-indigo-400 border-t border-r border-b border-slate-300 dark:border-slate-700 shadow-2xs",
        badgeStyle: "bg-indigo-600 text-white font-black shadow-2xs",
        type: "SPECIAL",
        isDimmed,
      };
    }

    // Standard Lecture
    return {
      cardStyle: "bg-blue-50/60 dark:bg-blue-950/25 border-l-[3.5px] border-l-blue-600 dark:border-l-blue-400 border-t border-r border-b border-slate-300 dark:border-slate-700 shadow-2xs",
      badgeStyle: "bg-blue-600 text-white font-black shadow-2xs",
      type: "LECTURE",
      isDimmed,
      isHighlighted,
    };
  };

  const effectiveDensity = compact ? "compact" : density;
  const heightClass =
    effectiveDensity === "compact" ? "min-h-[56px]" : effectiveDensity === "spacious" ? "min-h-[96px]" : "min-h-[76px]";

  return (
    <div className="w-full rounded-3xl border border-slate-200/90 dark:border-slate-800 bg-white dark:bg-slate-950 shadow-2xl overflow-hidden transition-all print:shadow-none print:border-none">
      
      {/* 1. EXECUTIVE INSTITUTIONAL BANNER */}
      {!hideHeader && (
        <div className="p-4 sm:p-6 bg-gradient-to-r from-slate-950 via-slate-900 to-indigo-950 text-white border-b border-indigo-900/40 flex flex-col xl:flex-row items-start xl:items-center justify-between gap-5 relative overflow-hidden">
          {/* Subtle Ambient Background Glow */}
          <div className="absolute top-0 right-0 w-96 h-96 bg-indigo-500/10 rounded-full blur-3xl pointer-events-none -mr-20 -mt-20"></div>

          {/* Left: Brand Identity, Insignia & Section Metadata */}
          <div className="flex items-center gap-4 relative z-10">
            <div className="p-2 bg-white/10 backdrop-blur-md rounded-2xl border border-white/20 shadow-lg shrink-0">
              <VfstrLogo size={46} />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[10.5px] font-black uppercase tracking-wider text-indigo-300 bg-indigo-900/70 px-2.5 py-0.5 rounded-md border border-indigo-700/70">
                  VFSTR ACSE • Sem I 2026-27
                </span>
                <span className="text-slate-500 text-xs">•</span>
                <span className="text-xs font-semibold text-slate-300">
                  Timetable Matrix — {sectionName}
                </span>
              </div>

              <div className="mt-1 flex flex-wrap items-center gap-3">
                <h1 className="text-xl sm:text-2xl font-black tracking-tight text-white flex items-center gap-2.5">
                  {sectionName}
                </h1>
                <span className="text-xs font-mono px-3 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-bold flex items-center gap-1.5 shadow-xs">
                  <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
                  ACTIVE LIVE WORKING
                </span>
              </div>
            </div>
          </div>

          {/* Right: High-Visibility Summary KPI Chips */}
          <div className="flex flex-wrap items-center gap-2 sm:gap-2.5 w-full xl:w-auto relative z-10">
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              <div className="p-1 rounded-md bg-blue-500/30 text-blue-300">
                <BookOpen className="w-3.5 h-3.5" />
              </div>
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold block">Lectures</span>
                <span className="font-black text-white text-xs">{stats.lectures} Slots</span>
              </div>
            </div>

            <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              <div className="p-1 rounded-md bg-purple-500/30 text-purple-300">
                <FlaskConical className="w-3.5 h-3.5" />
              </div>
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold block">Labs</span>
                <span className="font-black text-white text-xs">{stats.labs} Sessions</span>
              </div>
            </div>

            <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              <div className="p-1 rounded-md bg-emerald-500/30 text-emerald-300">
                <Bookmark className="w-3.5 h-3.5" />
              </div>
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold block">Tutorials</span>
                <span className="font-black text-white text-xs">{stats.tutorials} Slots</span>
              </div>
            </div>

            <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-white/10 backdrop-blur-md border border-white/15 text-xs">
              <div className="p-1 rounded-md bg-indigo-500/30 text-indigo-300">
                <Users className="w-3.5 h-3.5" />
              </div>
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold block">Instructors</span>
                <span className="font-black text-white text-xs">{stats.facultiesCount} Active</span>
              </div>
            </div>

            {/* Clash Badge */}
            <div
              className={`flex items-center gap-2 px-3 py-1.5 rounded-xl text-xs font-bold border transition-all ${
                stats.clashes > 0
                  ? "bg-rose-600/30 text-rose-200 border-rose-500/60 shadow-lg shadow-rose-500/20 animate-pulse"
                  : "bg-emerald-600/20 text-emerald-200 border-emerald-500/40"
              }`}
            >
              <div className={`p-1 rounded-md ${stats.clashes > 0 ? "bg-rose-500 text-white" : "bg-emerald-500/30 text-emerald-300"}`}>
                {stats.clashes > 0 ? <AlertTriangle className="w-3.5 h-3.5" /> : <CheckCircle2 className="w-3.5 h-3.5" />}
              </div>
              <div>
                <span className="text-[10px] uppercase font-bold block opacity-80">Integrity</span>
                <span className="font-black text-xs">{stats.clashes > 0 ? `${stats.clashes} Clashes Detected` : "0 Clashes • Verified"}</span>
              </div>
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
        <table className="w-full border-collapse text-xs table-fixed min-w-[900px] border border-slate-300 dark:border-slate-700">
          <colgroup>
            <col className="w-[7.5%] min-w-[65px]" />
            <col className="w-[10.875%] min-w-[85px]" />
            <col className="w-[10.875%] min-w-[85px]" />
            <col className="w-[2.5%] min-w-[28px]" />
            <col className="w-[10.875%] min-w-[85px]" />
            <col className="w-[10.875%] min-w-[85px]" />
            <col className="w-[10.875%] min-w-[85px]" />
            <col className="w-[2.5%] min-w-[28px]" />
            <col className="w-[10.875%] min-w-[85px]" />
            <col className="w-[10.875%] min-w-[85px]" />
            <col className="w-[10.875%] min-w-[85px]" />
          </colgroup>
          <thead>
            {/* Period Header Row */}
            <tr className="bg-slate-100 dark:bg-slate-900 border-b border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 text-center font-black">
              <th className="p-2.5 border-r border-slate-300 dark:border-slate-700 bg-slate-200/90 dark:bg-slate-950 font-black text-xs uppercase tracking-wider text-slate-800 dark:text-slate-200 truncate">
                Day / Hr
              </th>
              <th className="p-2.5 border-r border-slate-300 dark:border-slate-700 text-sm">Period 1</th>
              <th className="p-2.5 border-r border-slate-300 dark:border-slate-700 text-sm">Period 2</th>
              <th className="p-0.5 border-r border-slate-300 dark:border-slate-700 bg-amber-100/90 dark:bg-amber-950/50 text-[9px] text-amber-900 dark:text-amber-300 font-black">
                BREAK
              </th>
              <th className="p-2.5 border-r border-slate-300 dark:border-slate-700 text-sm">Period 3</th>
              <th className="p-2.5 border-r border-slate-300 dark:border-slate-700 text-sm">Period 4</th>
              <th className="p-2.5 border-r border-slate-300 dark:border-slate-700 text-sm">Period 5</th>
              <th className="p-0.5 border-r border-slate-300 dark:border-slate-700 bg-indigo-100/90 dark:bg-indigo-950/50 text-[9px] text-indigo-900 dark:text-indigo-300 font-black">
                LUNCH
              </th>
              <th className="p-2.5 border-r border-slate-300 dark:border-slate-700 text-sm">Period 6</th>
              <th className="p-2.5 border-r border-slate-300 dark:border-slate-700 text-sm">Period 7</th>
              <th className="p-2.5 text-sm">Period 8</th>
            </tr>

            {/* Time Breakdown Subheader */}
            <tr className="bg-slate-50 dark:bg-slate-900/80 border-b border-slate-300 dark:border-slate-700 text-[10px] font-mono font-bold text-slate-600 dark:text-slate-400 text-center">
              <th className="p-1 border-r border-slate-300 dark:border-slate-700 bg-slate-100 dark:bg-slate-900 text-slate-600 dark:text-slate-400">
                TIMINGS
              </th>
              <th className="p-1 border-r border-slate-300 dark:border-slate-700">08:15–09:05</th>
              <th className="p-1 border-r border-slate-300 dark:border-slate-700">09:05–09:55</th>
              <th className="p-0.5 border-r border-slate-300 dark:border-slate-700 bg-amber-50/80 dark:bg-amber-950/30 text-[8.5px] text-amber-800 dark:text-amber-400">
                09:55
              </th>
              <th className="p-1 border-r border-slate-300 dark:border-slate-700">10:10–11:00</th>
              <th className="p-1 border-r border-slate-300 dark:border-slate-700">11:00–11:50</th>
              <th className="p-1 border-r border-slate-300 dark:border-slate-700">11:50–12:40</th>
              <th className="p-0.5 border-r border-slate-300 dark:border-slate-700 bg-indigo-50/80 dark:bg-indigo-950/30 text-[8.5px] text-indigo-800 dark:text-indigo-400">
                12:40
              </th>
              <th className="p-1 border-r border-slate-300 dark:border-slate-700">01:40–02:30</th>
              <th className="p-1 border-r border-slate-300 dark:border-slate-700">02:30–03:20</th>
              <th className="p-1">03:20–04:05</th>
            </tr>
          </thead>

          <tbody className="divide-y divide-slate-300 dark:divide-slate-700">
            {DAYS.map((dayObj, dIdx) => {
              const day = dayObj.code;
              let skipPeriods = 0;
              return (
                <tr key={day} className="border-b border-slate-300 dark:border-slate-700 hover:bg-slate-50/50 dark:hover:bg-slate-900/30 transition-colors">
                  
                  {/* Leftmost Day Column */}
                  <td className="p-2.5 border-r border-slate-300 dark:border-slate-700 bg-slate-100 dark:bg-slate-900 text-slate-900 dark:text-white text-center font-black">
                    <div className="flex flex-col items-center">
                      <span className="text-base font-black tracking-tight">{day}</span>
                      <span className="text-[10px] font-mono text-slate-500 font-bold">{dayObj.name}</span>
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
                            className={`border-r border-slate-300 dark:border-slate-700 text-center align-middle p-1 select-none ${
                              isLunch
                                ? "bg-slate-100/90 dark:bg-slate-900/90"
                                : "bg-amber-50/70 dark:bg-amber-950/30"
                            }`}
                          >
                            <div className="flex flex-col items-center justify-center gap-1 font-bold tracking-wider text-[10px] [writing-mode:vertical-lr] rotate-180 py-4 uppercase">
                              <span className={`font-black tracking-widest ${isLunch ? 'text-indigo-900 dark:text-indigo-300' : 'text-amber-900 dark:text-amber-400'}`}>{p.label}</span>
                              <span className="text-[8.5px] font-mono opacity-80">{p.time?.split(" - ")[0]}</span>
                            </div>
                          </td>
                        );
                      }
                      return null;
                    }

                    if (skipPeriods > 0) {
                      skipPeriods--;
                      return null;
                    }

                    const periodId = p.id!;
                    const entry = slotMap.get(`${day}_${periodId}`);
                    const colSpan = entry?.spanPeriods && entry.spanPeriods > 1 ? entry.spanPeriods : 1;
                    if (colSpan > 1) skipPeriods = colSpan - 1;

                    const visuals = getSlotVisuals(entry);
                    const facShort = entry ? shortFacultyName(entry) : "";
                    const facFull  = entry ? fullFacultyNames(entry) : "";
                    const subjFull = entry?.subjectCode
                      ? SUBJECT_NAMES[entry.subjectCode.replace("(P)", "").replace("(T&P)", "").replace("(T)", "").trim()] || entry.subjectCode
                      : "";

                    const isSelected = selectedSlot?.id && entry?.id && selectedSlot.id === entry.id;

                    return (
                      <td
                        key={pIdx}
                        colSpan={colSpan}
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
                        className={`border-r border-slate-300 dark:border-slate-700 text-center transition-all cursor-pointer ${heightClass} align-middle p-1.5 relative select-none ${
                          visuals.cardStyle
                        } ${visuals.isDimmed ? "opacity-25 grayscale" : "opacity-100"} ${
                          isSelected ? "ring-4 ring-indigo-500 z-30 scale-[1.02] shadow-xl" : ""
                        } hover:scale-[1.015] hover:z-20 hover:shadow-xl`}
                      >
                        {entry ? (
                          <div className="flex flex-col items-center justify-between h-full p-1 gap-1">
                            
                            {/* Top Badge: Subject Code & Continuous Lab Tag */}
                            <div className="w-full flex items-center justify-between gap-1">
                              
                              {/* Subject Code */}
                              <span className="font-black text-slate-950 dark:text-white text-xs sm:text-[13px] tracking-tight truncate flex items-center gap-1">
                                {entry.subjectCode}
                              </span>

                              {/* Lab Span Tag */}
                              {colSpan > 1 && (
                                <span className="text-[9px] font-black px-1.5 py-0.5 rounded-full bg-violet-200 dark:bg-violet-900/90 text-violet-950 dark:text-violet-100 font-mono shadow-2xs flex items-center gap-0.5">
                                  <FlaskConical className="w-2.5 h-2.5" />
                                  {colSpan}H LAB
                                </span>
                              )}

                              {/* Clash Beacon */}
                              {entry.hasClash && (
                                <span className="flex h-2.5 w-2.5 relative">
                                  <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
                                  <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-red-600"></span>
                                </span>
                              )}
                            </div>

                            {/* Center Content: View Mode dependent rendering */}
                            {displayMode === "faculty" ? (
                              <div className="w-full py-0.5 px-1 bg-indigo-100/90 dark:bg-indigo-950/80 rounded border border-indigo-200 dark:border-indigo-800 font-black text-indigo-950 dark:text-indigo-200 text-[10px] truncate">
                                {mode === "faculty" ? `🎓 ${entry.sectionName || "Section"}` : `👨‍🏫 ${facShort || "Unassigned"}`}
                              </div>
                            ) : displayMode === "venue" ? (
                              <div className="w-full py-0.5 px-1 bg-amber-100/90 dark:bg-amber-950/80 rounded border border-amber-200 dark:border-amber-800 font-black text-amber-950 dark:text-amber-200 text-[10px] truncate">
                                🏢 Room {entry.roomCode || "TBD"}
                              </div>
                            ) : (
                              /* Standard View: Section / Multi-Room Badge if cross-assigned */
                              entry.sectionName && entry.sectionName !== sectionName ? (
                                <div className="text-purple-900 dark:text-purple-200 font-black text-[9.5px] leading-none bg-purple-200/90 dark:bg-purple-950/90 px-1.5 py-0.5 rounded border border-purple-300 dark:border-purple-800 truncate max-w-full">
                                  {entry.sectionName}
                                </div>
                              ) : null
                            )}

                            {/* Bottom Row: Room Code Badge + Faculty Subtext */}
                            <div className="w-full flex items-center justify-between gap-1 text-[10px]">
                              {entry.roomCode && entry.roomCode !== "VIRTUAL_LIBRARY" ? (
                                <span className="font-bold px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-300 dark:border-slate-700 text-[10px] font-mono tracking-tight shadow-2xs flex items-center gap-0.5">
                                  <Building2 className="w-2.5 h-2.5 text-slate-500" />
                                  {entry.roomCode}
                                </span>
                              ) : entry.roomCode === "VIRTUAL_LIBRARY" ? (
                                <span className="font-bold text-amber-700 dark:text-amber-300 text-[10px] italic">
                                  Library
                                </span>
                              ) : <span />}

                              {mode === "faculty" ? (
                                entry.sectionName && (
                                  <span
                                    className="text-indigo-700 dark:text-indigo-300 font-extrabold text-[10px] truncate max-w-[95px] text-right bg-indigo-50 dark:bg-indigo-950/60 px-1 py-0.5 rounded border border-indigo-200 dark:border-indigo-800"
                                    title={entry.sectionName}
                                  >
                                    {entry.sectionName}
                                  </span>
                                )
                              ) : (
                                facShort && displayMode !== "faculty" && (
                                  <span
                                    className="text-slate-700 dark:text-slate-300 font-bold text-[10px] truncate max-w-[95px] text-right"
                                    title={facFull}
                                  >
                                    {facShort}
                                  </span>
                                )
                              )}
                            </div>
                          </div>
                        ) : (
                          <div className="flex items-center justify-center h-full min-h-[44px] text-slate-400 dark:text-slate-500 hover:text-indigo-500 transition-colors bg-slate-50/50 dark:bg-slate-900/30 rounded-md border border-dashed border-slate-200 dark:border-slate-800 m-0.5">
                            <span className="text-[11px] font-semibold">Free</span>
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