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
import { formatIndian12Hour } from "@/lib/dateUtils";
import { TimetableToolbar } from "./TimetableToolbar";
import { TimetableRoster, SubjectEntry } from "./TimetableRoster";
export type { SubjectEntry };

export interface SlotEntry {
  id: string;
  day: "MON" | "TUE" | "WED" | "THU" | "FRI" | "SAT";
  period: number;
  subjectCode: string;
  subjectName?: string;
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
  // Mode Specific Props (Section Timetable vs Faculty Master vs Room Utilization)
  mode?: 'section' | 'faculty' | 'room';
  facultyCadreFilter?: string;
  onSelectCadreFilter?: (cadre: string) => void;
  facultyDeptFilter?: string;
  onSelectDeptFilter?: (dept: string) => void;
  selectedFacultyId?: number | null;
  onSelectFacultyId?: (id: number) => void;
  processedFacultyList?: any[];
  facultySortBy?: string;
  onSelectFacultySortBy?: (val: string) => void;
  searchQuery?: string;
  onSearchQueryChange?: (val: string) => void;
  facultyDesignation?: string;
  facultyEmployeeId?: string;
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
  // Common Abbreviations
  DS:          "Data Structures",
  DBMS:        "Database Management Systems",
  AI:          "Artificial Intelligence",
  OOPS:        "Object Oriented Programming",
  SFCDS:       "Statistical Foundation for Computing and Data Science",
  DMS:         "Discrete Mathematical Structures",
  DEF:         "Data Engineering Foundations",
  DL:          "Deep Learning",
  WT:          "Web Technologies",
  CV:          "Computer Vision",
  ADS:         "Advanced Data Structures",
  MLOP:        "MLOps",
  IDP:         "Interdisciplinary Project",
  CNS:         "Cryptography & Network Security",
  TM:          "Text Mining",
  GENAI:       "Generative AI & LLMs",
  IOT:         "Internet of Things",
  QALR:        "Quantitative Aptitude & Logical Reasoning",
  KRR:         "Knowledge Representation & Reasoning",
  "Ethics-AI": "Ethics in Artificial Intelligence",
  OE:          "Open Elective",
  CRT:         "Campus Recruitment Training",
  SL:          "Self Learning / Experiential Learning",
  LIB:         "Library Reading Slot",
  COUNSELLING: "Student Mentoring & Counselling",

  // Institutional Subject Codes
  "22AM201": "Artificial Intelligence Search Methods",
  "22AM202": "Digital Logic and Computer Organization",
  "22AM203": "Design and Analysis of Algorithms",
  "22AM204": "Machine Learning",
  "22AM205": "Data Engineering Foundations",
  "22AM301": "Deep Learning",
  "22AM302": "Inter-Disciplinary Project – Phase I",
  "22AM303": "Industry Interface Course",
  "22AM304": "Fundamentals of Image Processing",
  "22AM305": "Reinforcement Learning",
  "22AM306": "Inter-Disciplinary Project – Phase II",
  "22AM401": "Knowledge Representation and Reasoning",
  "22AM402": "Text Mining",
  "22AM403": "Internship / Project Work",
  "22AM404": "Ethics in Computing and AI",
  "22AM801": "Cloud Computing",
  "22AM802": "Compiler Design",
  "22AM803": "Computer Vision",
  "22AM804": "Cryptography and Network Security",
  "22AM805": "Data Science using Python",
  "22AM806": "Data Warehousing and Data Mining",
  "22AM807": "Nature Inspired Computing Methods",
  "22AM808": "Soft Computing",
  "22AM809": "Introduction to Software Engineering",
  "22AM810": "Internet of Things",
  "22AM811": "Generative AI and Agentic Systems",
  "22AM812": "Machine Learning Operations",
  "22AM951": "Optimization Techniques",
  "22AM952": "Evolutionary Computing",
  "22AM953": "Kernel Methods for Pattern Analysis",
  "22AM954": "Parallel and Distributed Computing",
  "22AM956": "Capstone Project",
  "22BD102": "Design Thinking & Orientation",
  "22BD201": "Data Handling and Visualization",
  "22BD202": "Foundations for Machine Learning",
  "22BD301": "Machine Learning - II",
  "22CB305": "Usability Design and Software Apps",
  "22CB801": "Innovation & IP Management",
  "22CB802": "IT Project Management",
  "22CN001": "Student Mentoring & Counselling",
  "22CS103": "IT Workshop and Tools",
  "22CS104": "Python Programming",
  "22CS201": "Database Management Systems",
  "22CS203": "Object-Oriented Programming (JAVA)",
  "22CS204": "Computer Networks",
  "22CS207": "Operating Systems",
  "22CS208": "Foundations of Information Security",
  "22CS209": "Mathematical Foundations for Security",
  "22CS303": "Web Technologies",
  "22CS310": "Computing Ethics",
  "22CS402": "Big Data Analytics",
  "22CS406": "Privacy & Intrusion Detection",
  "22CS801": "Advanced Data Structures",
  "22CS802": "Advanced JAVA Programming",
  "22CS803": "Computer Graphics",
  "22CS808": "Mobile Application Development",
  "22CS811": "Cloud Security",
  "22CS812": "Data Wrangling and Visualization",
  "22CS813": "Ethical Hacking",
  "22CS816": "Web and Database Security",
  "22CS958": "Penetration Testing & Assessment",
  "22CT201": "Environmental Studies",
  "22DS201": "Foundations of Data Science & EDA",
  "22DS203": "Formal Languages & Automata Theory",
  "22DS801": "Applied Time Series & Forecasting",
  "22EE101": "Basics of Electrical & Electronics",
  "22EN102": "English Proficiency & Communication",
  "22EN104": "Technical English Communication",
  "22EN105": "Business English Communication",
  "22IK101": "Indian Knowledge Systems",
  "22IT201": "Microprocessor & Microcontrollers",
  "22IT301": "Full Stack Development for AI",
  "22IT801": "AI Integrated Embedded Systems",
  "22LB001": "Departmental Library Reading Slot",
  "22ME101": "Engineering Graphics",
  "22MH301": "Global Minors / Honours Slot",
  "22MS201": "Management Science",
  "22MT101": "Elementary Mathematics",
  "22MT103": "Linear Algebra & Differential Equations",
  "22MT105": "Advanced Engineering Mathematics",
  "22MT107": "Discrete Mathematical Structures",
  "22MT503": "Cloud and Edge AI",
  "22MT504": "Data Engineering Pipelines",
  "22MT506": "Mathematics for AI & Data Science",
  "22OE301": "Open Elective (NPTEL / MOOCs)",
  "22PY105": "Semiconductor Physics",
  "22PY201": "Physics for Quantum Computing",
  "22SA101": "Physical Fitness, Sports & Games-I",
  "22SA102": "Orientation Session",
  "22SA103": "Physical Fitness, Sports & Games-II",
  "22SA201": "Life Skills-I",
  "22SA202": "Life Skills-II",
  "22SL401": "Self Learning / Experiential Learning",
  "22ST101": "Statistics for Data Science - 1",
  "22ST203": "Probability & Statistics for ML",
  "22TP101": "Constitution of India",
  "22TP103": "Programming in C",
  "22TP104": "Basic Coding Competency",
  "22TP202": "Data Structures using Python",
  "22TP203": "Advanced Coding Competency",
  "22TP204": "Professional Communication",
  "22TP301": "Soft Skills Laboratory",
  "22TP302": "Quantitative Aptitude & Reasoning",
  "22TP303": "CRT: Full Stack Development",
  AAI:         "Applied Artificial Intelligence",
  "CAL/AL/P":  "Computer Aided Learning Lab",
  "CC & A":    "Cloud Computing & Applications",
  "CC&CL":     "Cloud Computing & Cloud Lab"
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

const TimetableGridComponent: React.FC<TimetableGridProps> = ({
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
  searchQuery: externalSearchQuery,
  onSearchQueryChange,
  facultyDesignation,
  facultyEmployeeId,
}) => {
  const [draggedSlotId, setDraggedSlotId] = useState<string | null>(null);
  const [activeFilter, setActiveFilter] = useState<string>("ALL");
  const [localSearchQuery, setLocalSearchQuery] = useState<string>("");
  const activeSearchQuery = externalSearchQuery !== undefined ? externalSearchQuery : localSearchQuery;
  const handleSearchChange = onSearchQueryChange || setLocalSearchQuery;
  const [density, setDensity] = useState<"compact" | "normal" | "spacious">("normal");
  const [showRoster, setShowRoster] = useState<boolean>(true);
  const [selectedSlot, setSelectedSlot] = useState<SlotEntry | null>(null);
  const [highlightSubject, setHighlightSubject] = useState<string | null>(null);

  const currentVersion = useMemo(() => {
    if (!versions || !selectedVersionId) return null;
    return versions.find((v) => v.id === selectedVersionId);
  }, [versions, selectedVersionId]);

  const createdTimeDisplay = useMemo(() => {
    const firstEntryCreated = entries && entries.length > 0 ? (entries[0] as any).created_at_ist : null;
    if (firstEntryCreated) return formatIndian12Hour(firstEntryCreated);
    if (currentVersion?.created_at_ist) return formatIndian12Hour(currentVersion.created_at_ist);
    if (currentVersion?.created_at) return formatIndian12Hour(currentVersion.created_at);
    if (currentVersion?.effective_date) return currentVersion.effective_date;
    return null;
  }, [entries, currentVersion]);

  const slotMap = useMemo(() => {
    const map = new Map<string, SlotEntry>();
    // 1. Populate all explicit entries first
    entries.forEach((e) => {
      map.set(`${e.day}_${e.period}`, e);
    });

    const periodGroups = [
      [1, 2],
      [3, 4, 5],
      [6, 7, 8],
    ];
    const groupOf = (p: number) => periodGroups.find((g) => g.includes(p));

    // 2. Expand only if this is the start of a multi-period session and subsequent periods are absent
    entries.forEach((e) => {
      const isContinuation = entries.some(
        (o) =>
          o.day === e.day &&
          o.period === e.period - 1 &&
          (o.subjectCode || "") === (e.subjectCode || "") &&
          (o.roomCode || "") === (e.roomCode || "")
      );
      if (isContinuation) return;

      const span = e.spanPeriods || (e.subjectType === "P" || e.subjectCode?.includes("(P)") ? 2 : 1);
      if (span > 1) {
        const grp = groupOf(e.period);
        if (grp) {
          const maxPInGroup = Math.max(...grp);
          for (let s = 1; s < span; s++) {
            const targetP = e.period + s;
            if (targetP <= maxPInGroup && !map.has(`${e.day}_${targetP}`)) {
              map.set(`${e.day}_${targetP}`, {
                ...e,
                id: `${e.id || "slot"}_p${targetP}`,
                period: targetP,
                spanPeriods: 1,
              });
            }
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

          // Check for any multi-period combined class across consecutive periods in the same group
          // (Labs, Tutorials, QALR, CRT, Minors, double lectures, or identical subject + room)
          let span = 1;
          const cleanSubj = entry.subjectCode?.trim().toUpperCase();
          if (cleanSubj && !["BREAK", "LUNCH"].includes(cleanSubj)) {
            // Strictly cap consecutive span at 2 periods for regular teaching subjects
            const maxAllowedSpan = cleanSubj === "SL" ? 3 : 2;
            while (i + span < group.length && span < maxAllowedSpan) {
              const nextP = group[i + span];
              const nextEntry = slotMap.get(`${day}_${nextP}`);
              if (
                nextEntry &&
                nextEntry.subjectCode?.trim().toUpperCase() === cleanSubj &&
                (nextEntry.roomCode || "") === (entry.roomCode || "")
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
    const uniqueSections = new Set<string>();

    entries.forEach((e) => {
      if (e.hasClash) clashes++;
      if (e.roomCode && e.roomCode !== "VIRTUAL_LIBRARY") uniqueRooms.add(e.roomCode);
      if (e.sectionName) uniqueSections.add(e.sectionName);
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
      sectionsCount: uniqueSections.size,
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
      const fullName = e.subjectName || (rawCode ? SUBJECT_NAMES[rawCode] : "") || rawCode;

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
        cardStyle: "bg-slate-50/40 dark:bg-slate-900/25 border border-dashed border-slate-200 dark:border-slate-800/80 hover:border-indigo-400 hover:bg-indigo-50/20 dark:hover:bg-indigo-950/20",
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

    const q = activeSearchQuery.toLowerCase().trim();
    const fullNameFromMap = SUBJECT_NAMES[cleanSubject]?.toLowerCase() || "";
    const matchesSearch =
      !q ||
      entry.subjectCode.toLowerCase().includes(q) ||
      fullNameFromMap.includes(q) ||
      (entry.facultyName && entry.facultyName.toLowerCase().includes(q)) ||
      (Array.isArray(entry.facultyNames) && entry.facultyNames.some((fn: string) => fn.toLowerCase().includes(q))) ||
      (entry.sectionName && entry.sectionName.toLowerCase().includes(q)) ||
      (entry.roomCode && entry.roomCode.toLowerCase().includes(q)) ||
      (entry.clashReason && entry.clashReason.toLowerCase().includes(q));

    const isDimmed = !(matchesFilter && matchesSearch && matchesHighlight);
    const isHighlighted = (highlightSubject && cleanSubject === highlightSubject) || (q.length > 0 && matchesSearch);

    // 1. Hard Clash
    if (entry.hasClash) {
      const clashDimmed = q.length > 0 ? !matchesSearch : false;
      return {
        cardStyle: "bg-rose-50/95 dark:bg-rose-950/80 border border-rose-300 dark:border-rose-800 border-l-[4px] border-l-rose-600 ring-1 ring-inset ring-rose-500/40 text-rose-950 dark:text-rose-100 shadow-sm",
        badgeStyle: "bg-rose-600 text-white font-bold",
        type: "CLASH",
        isDimmed: clashDimmed,
        isHighlighted: !clashDimmed,
      };
    }

    // 2. Standard / Institutional Excel Mode
    const isSkillCrt = entry.subjectType === "CRT" || cleanSubject === "CC" || entry.subjectCode?.startsWith("CC ") || entry.subjectCode?.includes("CRT");

    if (isSkillCrt || cleanSubject === "CC") {
      return {
        cardStyle: "bg-[#FFFF54] dark:bg-yellow-400 text-black border-slate-900/60 dark:border-slate-600 font-extrabold shadow-2xs hover:brightness-95",
        badgeStyle: "bg-yellow-500 text-black font-extrabold",
        type: "SLOT",
        isDimmed,
        isHighlighted,
      };
    }

    return {
      cardStyle: "bg-white dark:bg-slate-900 text-black dark:text-white border-slate-900/40 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800 transition-all",
      badgeStyle: "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-bold",
      type: "SLOT",
      isDimmed,
      isHighlighted,
    };
  };

  const effectiveDensity = compact ? "compact" : density;
  const heightClass =
    effectiveDensity === "compact" ? "min-h-[44px]" : effectiveDensity === "spacious" ? "min-h-[68px]" : "min-h-[52px]";

  return (
    <div className="w-full rounded-2xl border-2 border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-950 shadow-xl overflow-hidden transition-all print:shadow-none print:border-none">
      
      {/* 1. EXECUTIVE INSTITUTIONAL BANNER */}
      {!hideHeader && (
        <div className="py-2 px-3 sm:px-4 bg-gradient-to-r from-slate-950 via-slate-900 to-indigo-950 text-white border-b border-indigo-900/40 flex flex-col xl:flex-row items-start xl:items-center justify-between gap-2.5 relative overflow-hidden">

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
                  VFSTR ACSE • {mode === 'faculty' ? 'FACULTY MASTER SCHEDULE' : mode === 'room' ? 'ROOM UTILIZATION MATRIX' : 'Sem I 2026-27'}
                </span>
                <span className="text-slate-500 text-xs">•</span>
                <span className="text-xs font-semibold text-slate-300">
                  {mode === 'faculty' ? 'Faculty Schedule Matrix' : mode === 'room' ? `Weekly Venue Utilization — ${sectionName}` : `Timetable Matrix — ${sectionName}`}
                </span>
              </div>

              <div className="mt-0.5 flex flex-wrap items-center gap-2.5">
                <h1 className="text-lg sm:text-xl font-black tracking-tight text-white flex items-center gap-2">
                  {sectionName}
                </h1>
                {facultyDesignation && (
                  <span className="text-[11px] font-bold text-slate-200 bg-white/10 px-2 py-0.5 rounded-md border border-white/15">
                    {facultyDesignation}
                  </span>
                )}
                {facultyEmployeeId && (
                  <span className="text-[10px] font-mono font-bold text-indigo-300 bg-indigo-950/70 px-2 py-0.5 rounded-md border border-indigo-700/60">
                    {facultyEmployeeId}
                  </span>
                )}
                <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-bold flex items-center gap-1.5 shadow-2xs">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
                  ACTIVE
                </span>
                {createdTimeDisplay && (
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-white/10 text-indigo-200 border border-white/15 flex items-center gap-1.5 shadow-2xs" title="Schedule Creation Timestamp (IST)">
                    <Clock className="w-3 h-3 text-indigo-300 shrink-0" />
                    <span>Created: <strong>{createdTimeDisplay}</strong></span>
                  </span>
                )}
              </div>
            </div>
          </div>

          {/* Right: High-Visibility Summary KPI Chips */}
          <div className="flex flex-wrap items-center gap-2 w-full xl:w-auto relative z-10">
            {mode === 'faculty' && (
              <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
                <Clock className="w-3 h-3 text-amber-300" />
                <span className="text-slate-400 text-[10px] uppercase font-bold">Total:</span>
                <span className="font-black text-white text-xs">{stats.totalHours}h</span>
              </div>
            )}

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
              {mode === 'faculty' ? <Building2 className="w-3 h-3 text-amber-300" /> : mode === 'room' ? <GraduationCap className="w-3 h-3 text-cyan-300" /> : <Users className="w-3 h-3 text-indigo-300" />}
              <span className="text-slate-400 text-[10px] uppercase font-bold">{mode === 'faculty' ? 'Rooms:' : mode === 'room' ? 'Sections:' : 'Faculty:'}</span>
              <span className="font-black text-white text-xs">{mode === 'faculty' ? stats.roomsCount : mode === 'room' ? stats.sectionsCount : stats.facultiesCount}</span>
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
          searchQuery={activeSearchQuery}
          setSearchQuery={handleSearchChange}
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

      {/* 3. OFFICIAL INSTITUTIONAL LAVENDER SECTION HEADER BAR (Displayed in print or when executive banner is hidden) */}
      {hideHeader && (
        <div className="w-full bg-[#B4A2CD] text-black font-extrabold text-sm sm:text-base py-1 px-4 text-center tracking-wide border-b-2 border-slate-900 dark:border-slate-700 uppercase select-none">
          {sectionName || "II AIML-D"}
        </div>
      )}
      <div className="hidden print:block w-full bg-[#B4A2CD] text-black font-extrabold text-sm py-1 px-4 text-center tracking-wide border-b-2 border-slate-900 uppercase select-none">
        {sectionName || "II AIML-D"}
      </div>

      {/* 4. TIMETABLE MATRIX HIGH-VISIBILITY GRID */}
      <div className="w-full overflow-x-auto relative bg-white dark:bg-slate-950">
        <table className="w-full border-collapse text-xs table-fixed min-w-[880px] border-2 border-slate-900 dark:border-slate-700">
          <colgroup>
            <col className="w-[8%] min-w-[65px]" />
            <col className="w-[10.5%] min-w-[76px]" />
            <col className="w-[10.5%] min-w-[76px]" />
            <col className="w-[3.5%] min-w-[30px]" />
            <col className="w-[10.5%] min-w-[76px]" />
            <col className="w-[10.5%] min-w-[76px]" />
            <col className="w-[10.5%] min-w-[76px]" />
            <col className="w-[3.5%] min-w-[30px]" />
            <col className="w-[10.5%] min-w-[76px]" />
            <col className="w-[10.5%] min-w-[76px]" />
            <col className="w-[11.5%] min-w-[80px]" />
          </colgroup>
          <thead>
            {/* Row 1: Period Header Numbers & Spanning Break/Lunch Headers */}
            <tr className="bg-white dark:bg-slate-900 border-b border-slate-900 dark:border-slate-700 text-black dark:text-white text-center font-extrabold">
              <th className="py-2 px-1 border-r border-slate-900 dark:border-slate-700 font-extrabold text-xs uppercase tracking-wider text-black dark:text-white">
                Period
              </th>
              <th className="py-2 px-1 border-r border-slate-900 dark:border-slate-700 text-xs sm:text-sm font-extrabold">1</th>
              <th className="py-2 px-1 border-r border-slate-900 dark:border-slate-700 text-xs sm:text-sm font-extrabold">2</th>
              <th rowSpan={2} className="py-1 px-1 border-r border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-900 text-[10px] text-black dark:text-white font-extrabold">
                09:55 - 10:10
              </th>
              <th className="py-2 px-1 border-r border-slate-900 dark:border-slate-700 text-xs sm:text-sm font-extrabold">3</th>
              <th className="py-2 px-1 border-r border-slate-900 dark:border-slate-700 text-xs sm:text-sm font-extrabold">4</th>
              <th className="py-2 px-1 border-r border-slate-900 dark:border-slate-700 text-xs sm:text-sm font-extrabold">5</th>
              <th rowSpan={2} className="py-1 px-1 border-r border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-900 text-[10px] text-black dark:text-white font-extrabold">
                12:40 - 1:30
              </th>
              <th className="py-2 px-1 border-r border-slate-900 dark:border-slate-700 text-xs sm:text-sm font-extrabold">6</th>
              <th className="py-2 px-1 border-r border-slate-900 dark:border-slate-700 text-xs sm:text-sm font-extrabold">7</th>
              <th className="py-2 px-1 text-xs sm:text-sm font-extrabold">8</th>
            </tr>

            {/* Row 2: Day/Hour Subheader & Specific Timings */}
            <tr className="bg-white dark:bg-slate-900 border-b-2 border-slate-900 dark:border-slate-700 text-[10px] sm:text-[11px] font-bold text-black dark:text-white text-center">
              <th className="py-1 px-1 border-r border-slate-900 dark:border-slate-700 font-extrabold text-xs text-black dark:text-white">
                Day/Hour
              </th>
              <th className="py-1 px-0.5 border-r border-slate-900 dark:border-slate-700">8:15-9:05</th>
              <th className="py-1 px-0.5 border-r border-slate-900 dark:border-slate-700">9:05-09:55</th>
              {/* Break header rowSpan=2 */}
              <th className="py-1 px-0.5 border-r border-slate-900 dark:border-slate-700">10:10-11:00</th>
              <th className="py-1 px-0.5 border-r border-slate-900 dark:border-slate-700">11:00-11:50</th>
              <th className="py-1 px-0.5 border-r border-slate-900 dark:border-slate-700">11:50-12:40</th>
              {/* Lunch header rowSpan=2 */}
              <th className="py-1 px-0.5 border-r border-slate-900 dark:border-slate-700">1:40-2:30</th>
              <th className="py-1 px-0.5 border-r border-slate-900 dark:border-slate-700">2:30-3:20</th>
              <th className="py-1 px-0.5">3:20-4:05</th>
            </tr>
          </thead>

          <tbody className="divide-y border-b border-slate-900 dark:border-slate-700">
            {DAYS.map((dayObj, dIdx) => {
              const day = dayObj.code;
              return (
                <tr key={day} className="border-b border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-900">
                  
                  {/* Leftmost Day Column */}
                  <td className="p-2 border-r border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-900 text-black dark:text-white text-center font-extrabold text-xs sm:text-sm">
                    {day}
                  </td>

                  {PERIODS.map((p, pIdx) => {
                    // Spanning Break & Lunch Columns (Vertical Letter Stack)
                    if ("isBreak" in p && p.isBreak) {
                      if (dIdx === 0) {
                        const isLunch = p.label === "LUNCH";
                        return (
                          <td
                            key={pIdx}
                            rowSpan={6}
                            className="border-r border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-900 text-center align-middle p-1 select-none"
                          >
                            <div className="flex flex-col items-center justify-center font-black text-xs text-black dark:text-white tracking-widest gap-2.5 sm:gap-3 py-4">
                              {isLunch ? (
                                <>
                                  <span>L</span>
                                  <span>U</span>
                                  <span>N</span>
                                  <span>C</span>
                                  <span>H</span>
                                </>
                              ) : (
                                <>
                                  <span>B</span>
                                  <span>R</span>
                                  <span>E</span>
                                  <span>A</span>
                                  <span>K</span>
                                </>
                              )}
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
                    const cleanCode = entry?.subjectCode ? entry.subjectCode.replace("(P)", "").replace("(T&P)", "").replace("(T)", "").trim() : "";
                    const subjFull = entry?.subjectName || (cleanCode ? SUBJECT_NAMES[cleanCode] : "") || entry?.subjectCode || "";

                    const isSelected = selectedSlot?.id && entry?.id && selectedSlot.id === entry.id;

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
                        className={`border-r border-slate-900 dark:border-slate-700 p-0 align-middle text-center relative select-none ${heightClass}`}
                      >
                        {entry ? (
                          <div
                            title={`${subjFull} ${facFull ? `• ${facFull}` : ""} ${entry.roomCode ? `• Room ${entry.roomCode}` : ""}`}
                            className={`w-full h-full min-h-[50px] p-1.5 sm:p-2 flex flex-col items-center justify-center transition-colors duration-150 cursor-pointer ${
                              visuals.cardStyle
                            } ${
                              isSelected
                                ? "ring-2 ring-inset ring-blue-600 z-10"
                                : ""
                            } ${visuals.isDimmed ? "opacity-25 grayscale" : "opacity-100"}`}
                          >
                            {/* Subject Name (Centered, Bold Text) */}
                            <div className="font-extrabold text-xs sm:text-[12px] text-black dark:text-white tracking-tight leading-tight text-center line-clamp-2" title={`${subjFull} (${entry.subjectCode})`}>
                              {subjFull}
                            </div>
                            {/* Subject Code (Subtitle) */}
                            {entry.subjectCode && entry.subjectCode !== subjFull && (
                              <div className="text-[10px] font-semibold text-slate-600 dark:text-slate-400 text-center tracking-tight mt-0.5">
                                {entry.subjectCode}
                              </div>
                            )}

                            {/* Mode Specific Display */}
                            {mode === "room" ? (
                              <>
                                {/* In Room Mode: Prominently show Section / Class occupying the room */}
                                {entry.sectionName && (
                                  <div className="font-black text-[10px] sm:text-[11px] text-blue-800 dark:text-blue-200 bg-blue-100/90 dark:bg-blue-950/80 px-1.5 py-0.5 rounded border border-blue-300 dark:border-blue-700 mt-1 text-center truncate max-w-full shadow-2xs">
                                    {entry.sectionName}
                                  </div>
                                )}
                                {/* Faculty Instructor Name */}
                                {facShort && (
                                  <div className="text-[9.5px] font-bold text-slate-700 dark:text-slate-300 text-center mt-0.5 truncate max-w-full" title={facFull}>
                                    {facShort}
                                  </div>
                                )}
                              </>
                            ) : (
                              <>
                                {/* Room Number (Centered, Bright Red Text) */}
                                {entry.roomCode && entry.roomCode !== "VIRTUAL_LIBRARY" ? (
                                  <div className="font-bold text-xs sm:text-[12px] text-[#DC2626] dark:text-red-400 leading-tight mt-0.5 text-center">
                                    {entry.roomCode}
                                  </div>
                                ) : entry.roomCode === "VIRTUAL_LIBRARY" ? (
                                  <div className="font-bold text-[10px] text-slate-700 dark:text-slate-300 italic text-center mt-0.5">
                                    Library
                                  </div>
                                ) : null}

                                {/* Section name in faculty display mode */}
                                {mode === "faculty" && entry.sectionName ? (
                                  <div className="text-[9px] font-bold text-slate-700 dark:text-slate-300 text-center mt-0.5 truncate max-w-full">
                                    {entry.sectionName}
                                  </div>
                                ) : null}
                              </>
                            )}

                            {/* Combined Multi-Period Indicator */}
                            {spanInfo.span > 1 && (
                              <div className="text-[9px] font-bold text-indigo-700 dark:text-indigo-300 bg-indigo-50 dark:bg-indigo-950/60 px-1.5 py-0.2 rounded border border-indigo-200 dark:border-indigo-800 mt-0.5">
                                {spanInfo.span} Periods ({spanInfo.span}h)
                              </div>
                            )}

                            {entry.hasClash && (
                              <span className="absolute top-1 right-1 flex h-2 w-2">
                                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75"></span>
                                <span className="relative inline-flex rounded-full h-2 w-2 bg-red-600"></span>
                              </span>
                            )}
                          </div>
                        ) : (
                          <div className="w-full h-full min-h-[50px] flex items-center justify-center bg-white dark:bg-slate-900 transition-colors cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800">
                            <span className="text-[10px] font-medium opacity-0 hover:opacity-40">Free</span>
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
                  {selectedSlot.subjectName || (selectedSlot.subjectCode
                    ? SUBJECT_NAMES[selectedSlot.subjectCode.replace("(P)", "").replace("(T&P)", "").replace("(T)", "").trim()] || selectedSlot.subjectCode
                    : "Unassigned Time Slot")}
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

export const TimetableGrid = React.memo(TimetableGridComponent);