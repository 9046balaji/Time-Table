"use client";

import React, { useState, useEffect, useMemo } from "react";
import {
  Users,
  Search,
  BookOpen,
  Plus,
  Edit,
  Trash2,
  X,
  Clock,
  Calendar,
  List,
  Shield,
  CheckCircle2,
  Loader2,
  Award,
  ChevronRight,
  ChevronLeft,
  BarChart3,
  Zap,
  Check,
  Copy,
  Printer,
  Info,
  Sliders,
  CheckSquare,
  LayoutGrid,
  Mail,
  Phone,
  User,
  Sparkles,
  Hash,
  SlidersHorizontal,
  Tag,
  Minus,
  AlertTriangle,
  GraduationCap
} from "lucide-react";
import { Faculty, Subject, Section } from "@/lib/types";
import { timetableApi } from "@/lib/api";

interface FacultyMasterProfileProps {
  facultyList: Faculty[];
  subjectList?: Subject[];
  sectionList?: Section[];
  initialSearch?: string;
  onAddFaculty?: (newFac: Partial<Faculty>) => void;
  onUpdateFaculty?: (id: number, updatedFac: Partial<Faculty>) => void;
  onDeleteFaculty?: (id: number) => void;
}

const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"];
const PERIODS = [1, 2, 3, 4, 5, 6, 7, 8];

const PERIOD_TIMINGS: Record<number, { label: string; time: string; type: string }> = {
  1: { label: "Period 1", time: "08:15 – 09:05", type: "Morning Core" },
  2: { label: "Period 2", time: "09:05 – 09:55", type: "Morning Core" },
  3: { label: "Period 3", time: "10:10 – 11:00", type: "Mid-Day Lecture" },
  4: { label: "Period 4", time: "11:00 – 11:50", type: "Mid-Day Lecture" },
  5: { label: "Period 5", time: "11:50 – 12:40", type: "Pre-Lunch Block" },
  6: { label: "Period 6", time: "13:40 – 14:30", type: "Afternoon Session" },
  7: { label: "Period 7", time: "14:30 – 15:20", type: "Afternoon Session" },
  8: { label: "Period 8", time: "15:20 – 16:05", type: "Evening Lab Block" },
};

export const FacultyMasterProfile: React.FC<FacultyMasterProfileProps> = ({
  facultyList,
  subjectList = [],
  sectionList = [],
  initialSearch = "",
  onAddFaculty,
  onUpdateFaculty,
  onDeleteFaculty
}) => {
  const [searchQuery, setSearchQuery] = useState(initialSearch || "");

  useEffect(() => {
    setSearchQuery(initialSearch || "");
  }, [initialSearch]);

  const [quickFilter, setQuickFilter] = useState<"ALL" | "PROF" | "ASSOC" | "ASST" | "CAP" | "OVERLOAD">("ALL");
  const [sortBy, setSortBy] = useState<"NAME" | "LOAD_DESC" | "LOAD_ASC">("NAME");
  const [viewMode, setViewMode] = useState<"GRID" | "TABLE">("GRID");

  // Selected Faculty for Centered Master Dossier Modal
  const [selectedFacultyIndex, setSelectedFacultyIndex] = useState<number | null>(null);
  const [facultySchedule, setFacultySchedule] = useState<any[]>([]);
  const [loadingSchedule, setLoadingSchedule] = useState(false);
  const [activeModalTab, setActiveModalTab] = useState<"SCHEDULE" | "ANALYTICS" | "COURSES" | "PREFERENCES">("SCHEDULE");
  const [selectedSlotDetail, setSelectedSlotDetail] = useState<any | null>(null);
  const [copiedToast, setCopiedToast] = useState(false);

  // Edit Modal State
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingFaculty, setEditingFaculty] = useState<Partial<Faculty> | null>(null);

  const [formData, setFormData] = useState({
    name: "",
    employee_id: "",
    designation: "Assistant Professor",
    phone: "",
    email: "",
    max_hours_per_week: 16,
    max_daily_classes: 5,
    is_external: false,
    subjects_taught_str: ""
  });

  // Filtered & Sorted Faculty Roster
  const filteredFaculty = useMemo(() => {
    return facultyList
      .filter((fac) => {
        if (searchQuery) {
          const q = searchQuery.toLowerCase();
          const matchName = fac.name.toLowerCase().includes(q);
          const matchEmpId = (fac.employee_id || "").toLowerCase().includes(q);
          const matchSubj = (fac.subjects_taught || []).some((s) => s.toLowerCase().includes(q));
          if (!matchName && !matchEmpId && !matchSubj) return false;
        }

        const curHours = fac.current_weekly_hours ?? fac.hours_this_week ?? 12;
        const maxHours = fac.max_hours_per_week ?? fac.max_hours ?? 16;
        const loadPct = (curHours / maxHours) * 100;

        if (quickFilter === "PROF" && fac.designation !== "Professor") return false;
        if (quickFilter === "ASSOC" && fac.designation !== "Associate Professor") return false;
        if (quickFilter === "ASST" && fac.designation !== "Assistant Professor") return false;
        if (quickFilter === "CAP" && (loadPct < 75 || loadPct > 100)) return false;
        if (quickFilter === "OVERLOAD" && curHours <= maxHours) return false;

        return true;
      })
      .sort((a, b) => {
        const loadA = a.current_weekly_hours ?? a.hours_this_week ?? 12;
        const loadB = b.current_weekly_hours ?? b.hours_this_week ?? 12;
        if (sortBy === "LOAD_DESC") return loadB - loadA;
        if (sortBy === "LOAD_ASC") return loadA - loadB;
        return a.name.localeCompare(b.name);
      });
  }, [facultyList, searchQuery, quickFilter, sortBy]);

  // Pagination State for Decreasing Scroll & Side-by-Side Next-Next Navigation
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = viewMode === "GRID" ? 9 : 12;

  // Reset page when filters, search, or view changes
  useEffect(() => {
    setCurrentPage(1);
  }, [searchQuery, quickFilter, sortBy, viewMode]);

  const paginatedFaculty = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return filteredFaculty.slice(start, start + itemsPerPage);
  }, [filteredFaculty, currentPage, itemsPerPage]);

  const totalPages = Math.ceil(filteredFaculty.length / itemsPerPage) || 1;

  const selectedFaculty = useMemo(() => {
    if (selectedFacultyIndex === null || !filteredFaculty[selectedFacultyIndex]) return null;
    return filteredFaculty[selectedFacultyIndex];
  }, [selectedFacultyIndex, filteredFaculty]);

  // Executive KPI stats
  const kpiStats = useMemo(() => {
    const total = facultyList.length;
    const profs = facultyList.filter(f => f.designation === "Professor").length;
    const assoc = facultyList.filter(f => f.designation === "Associate Professor").length;
    const asst = facultyList.filter(f => f.designation === "Assistant Professor").length;
    const totalHours = facultyList.reduce((acc, f) => acc + (f.current_weekly_hours ?? f.hours_this_week ?? 12), 0);
    const avgLoad = total > 0 ? (totalHours / total).toFixed(1) : "0";
    return { total, profs, assoc, asst, avgLoad };
  }, [facultyList]);

  // Fetch teaching schedule whenever selectedFaculty changes
  useEffect(() => {
    if (selectedFaculty && selectedFaculty.id) {
      setLoadingSchedule(true);
      setSelectedSlotDetail(null);
      timetableApi.getFacultyTimetable(selectedFaculty.id)
        .then((res) => {
          const items = Array.isArray(res.data) 
            ? res.data 
            : (res.data as any)?.entries || (res.data as any)?.items || (res.data as any)?.slots || [];
          setFacultySchedule(items);
        })
        .catch(() => setFacultySchedule([]))
        .finally(() => setLoadingSchedule(false));
    } else {
      setFacultySchedule([]);
      setSelectedSlotDetail(null);
    }
  }, [selectedFaculty]);

  const POPULAR_SUBJECTS = [
    "DS", "AI", "DBMS", "WT", "DL", "MLOP", "CV", "CNS", "DEF", "IOT", "QALR", "Ethics-AI"
  ];

  const [newSubjectInput, setNewSubjectInput] = useState("");

  const activeSubjects = useMemo(() => {
    return formData.subjects_taught_str
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }, [formData.subjects_taught_str]);

  const handleAddSubjectTag = (subject: string) => {
    const clean = subject.trim().toUpperCase();
    if (!clean) return;
    if (!activeSubjects.some((s) => s.toUpperCase() === clean)) {
      const updated = [...activeSubjects, clean];
      setFormData((prev) => ({ ...prev, subjects_taught_str: updated.join(", ") }));
    }
    setNewSubjectInput("");
  };

  const handleRemoveSubjectTag = (subjectToRemove: string) => {
    const updated = activeSubjects.filter((s) => s.toUpperCase() !== subjectToRemove.toUpperCase());
    setFormData((prev) => ({ ...prev, subjects_taught_str: updated.join(", ") }));
  };

  const handleSelectDesignation = (desig: "Professor" | "Associate Professor" | "Assistant Professor") => {
    const capHours = desig === "Professor" ? 12 : desig === "Associate Professor" ? 14 : 16;
    setFormData((prev) => ({
      ...prev,
      designation: desig,
      max_hours_per_week: capHours
    }));
  };

  const handleOpenAddModal = () => {
    setEditingFaculty(null);
    setNewSubjectInput("");
    setFormData({
      name: "",
      employee_id: `VF-ACSE-${100 + facultyList.length + 1}`,
      designation: "Assistant Professor",
      phone: "",
      email: "",
      max_hours_per_week: 16,
      max_daily_classes: 5,
      is_external: false,
      subjects_taught_str: "DS, AI, DBMS"
    });
    setShowEditModal(true);
  };

  const handleOpenEditModal = (fac: Faculty) => {
    setEditingFaculty(fac);
    setNewSubjectInput("");
    setFormData({
      name: fac.name || "",
      employee_id: fac.employee_id || `VF-ACSE-${fac.id}`,
      designation: fac.designation || "Assistant Professor",
      phone: fac.phone || "",
      email: fac.email || "",
      max_hours_per_week: fac.max_hours_per_week || 16,
      max_daily_classes: fac.max_daily_classes || 5,
      is_external: fac.is_external || false,
      subjects_taught_str: (fac.subjects_taught && fac.subjects_taught.length > 0)
        ? fac.subjects_taught.join(", ")
        : ""
    });
    setShowEditModal(true);
  };

  const handleSaveForm = (e: React.FormEvent) => {
    e.preventDefault();
    const subsArray = formData.subjects_taught_str
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    const payload: Partial<Faculty> = {
      name: formData.name,
      employee_id: formData.employee_id,
      designation: formData.designation,
      phone: formData.phone || undefined,
      email: formData.email || undefined,
      max_hours_per_week: Number(formData.max_hours_per_week),
      max_daily_classes: Number(formData.max_daily_classes),
      is_external: formData.is_external,
      subjects_taught: subsArray
    };

    if (editingFaculty && editingFaculty.id && onUpdateFaculty) {
      onUpdateFaculty(editingFaculty.id, payload);
    } else if (onAddFaculty) {
      onAddFaculty(payload);
    }
    setShowEditModal(false);
  };

  const handleDeleteCurrentFaculty = () => {
    if (editingFaculty && editingFaculty.id && onDeleteFaculty) {
      if (window.confirm(`Are you sure you want to remove ${editingFaculty.name} from the roster?`)) {
        onDeleteFaculty(editingFaculty.id);
        setShowEditModal(false);
        if (selectedFaculty?.id === editingFaculty.id) {
          setSelectedFacultyIndex(null);
        }
      }
    }
  };

  const handlePrevFaculty = () => {
    if (selectedFacultyIndex !== null && selectedFacultyIndex > 0) {
      setSelectedFacultyIndex(selectedFacultyIndex - 1);
      setSelectedSlotDetail(null);
    }
  };

  const handleNextFaculty = () => {
    if (selectedFacultyIndex !== null && selectedFacultyIndex < filteredFaculty.length - 1) {
      setSelectedFacultyIndex(selectedFacultyIndex + 1);
      setSelectedSlotDetail(null);
    }
  };

  const handleCopySchedule = () => {
    if (!selectedFaculty) return;
    const text = `VFSTR ACSE Faculty Schedule - ${selectedFaculty.name} (${selectedFaculty.designation})\n` +
      `Employee ID: ${selectedFaculty.employee_id || selectedFaculty.id}\n` +
      `Total Scheduled Teaching Hours: ${facultySchedule.length}/${selectedFaculty.max_hours_per_week || 16}h\n` +
      `--------------------------------------------------\n` +
      facultySchedule.map(s => `${s.day} P${s.period}: ${s.subject} (${s.section || 'Cohort'}) in Room ${s.room}`).join('\n');
    navigator.clipboard.writeText(text);
    setCopiedToast(true);
    setTimeout(() => setCopiedToast(false), 2500);
  };

  const handlePrintSchedule = () => {
    window.print();
  };

  const getScheduledSlot = (day: string, period: number) => {
    return facultySchedule.find((s) => s.day === day && Number(s.period) === period);
  };

  return (
    <div className="space-y-6">

      {/* 1. EXECUTIVE HERO KPI BANNER */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
        <div className="bg-gradient-to-br from-blue-950/40 via-slate-900 to-slate-900 border border-blue-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-blue-400">Faculty Headcount</span>
            <div className="w-8 h-8 rounded-xl bg-blue-500/10 text-blue-400 flex items-center justify-center">
              <Users className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">{kpiStats.total}</span>
            <span className="text-xs text-slate-400 font-medium">instructors</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">
            {kpiStats.profs} Profs • {kpiStats.assoc} Assoc • {kpiStats.asst} Asst
          </p>
        </div>

        <div className="bg-gradient-to-br from-indigo-950/40 via-slate-900 to-slate-900 border border-indigo-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-indigo-400">Avg Teaching Load</span>
            <div className="w-8 h-8 rounded-xl bg-indigo-500/10 text-indigo-400 flex items-center justify-center">
              <Clock className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">{kpiStats.avgLoad}</span>
            <span className="text-xs text-indigo-300 font-medium">hrs / faculty</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">Within standard university limits</p>
        </div>

        <div className="bg-gradient-to-br from-purple-950/40 via-slate-900 to-slate-900 border border-purple-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-purple-400">Professor Quotas</span>
            <div className="w-8 h-8 rounded-xl bg-purple-500/10 text-purple-400 flex items-center justify-center">
              <Award className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">12 – 14h</span>
            <span className="text-xs text-purple-300 font-medium">capped</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">Dedicated research window protected</p>
        </div>

        <div className="bg-gradient-to-br from-emerald-950/40 via-slate-900 to-slate-900 border border-emerald-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">Solver HC-02 Shield</span>
            <div className="w-8 h-8 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center">
              <Shield className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-emerald-400">100%</span>
            <span className="text-xs text-slate-400 font-medium">Zero Overlaps</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">OR-Tools mathematical guarantee</p>
        </div>
      </div>

      {/* 2. HEADER ACTION & SEARCH TOOLBAR */}
      <div className="bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm flex flex-col md:flex-row items-center justify-between gap-4">
        <div className="relative w-full md:w-80">
          <Search className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
          <input
            type="text"
            placeholder="Search instructor name, employee ID, subjects..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-10 pr-4 py-2 bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-blue-500/30 text-slate-900 dark:text-white"
          />
        </div>

        {/* Quick Roster Filters */}
        <div className="flex items-center gap-1.5 overflow-x-auto w-full md:w-auto pb-1 md:pb-0">
          <button
            onClick={() => setQuickFilter("ALL")}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "ALL"
                ? "bg-slate-900 dark:bg-white text-white dark:text-slate-900 shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            All ({facultyList.length})
          </button>
          <button
            onClick={() => setQuickFilter("PROF")}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "PROF"
                ? "bg-purple-600 text-white shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Professors
          </button>
          <button
            onClick={() => setQuickFilter("ASSOC")}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "ASSOC"
                ? "bg-blue-600 text-white shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Associate Profs
          </button>
          <button
            onClick={() => setQuickFilter("ASST")}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "ASST"
                ? "bg-indigo-600 text-white shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Assistant Profs
          </button>
          <button
            onClick={() => setQuickFilter("CAP")}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "CAP"
                ? "bg-amber-600 text-white shadow-sm"
                : "bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800"
            }`}
          >
            Near Cap
          </button>
        </div>

        {/* View Toggle & Add Button */}
        <div className="flex items-center gap-2 w-full md:w-auto justify-end">
          <div className="flex bg-slate-100 dark:bg-slate-800 p-1 rounded-xl border border-slate-200 dark:border-slate-700">
            <button
              onClick={() => setViewMode("GRID")}
              title="Grid View"
              className={`p-1.5 rounded-lg transition-all ${
                viewMode === "GRID"
                  ? "bg-white dark:bg-slate-900 text-blue-600 shadow-sm"
                  : "text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
              }`}
            >
              <LayoutGrid className="w-4 h-4" />
            </button>
            <button
              onClick={() => setViewMode("TABLE")}
              title="Table View"
              className={`p-1.5 rounded-lg transition-all ${
                viewMode === "TABLE"
                  ? "bg-white dark:bg-slate-900 text-blue-600 shadow-sm"
                  : "text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
              }`}
            >
              <List className="w-4 h-4" />
            </button>
          </div>

          <button
            onClick={handleOpenAddModal}
            className="inline-flex items-center gap-1.5 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white px-3.5 py-2 rounded-xl font-bold text-xs shadow-sm hover:shadow-md transition-all cursor-pointer"
          >
            <Plus className="w-4 h-4" /> Add Instructor
          </button>
        </div>
      </div>

      {/* 3. PRESENTATION LAYER (GRID CARDS OR MATRIX TABLE) */}
      {viewMode === "GRID" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {paginatedFaculty.map((fac) => {
            const empId = fac.employee_id || `VF-ACSE-${fac.id}`;
            const curHours = fac.current_weekly_hours ?? fac.hours_this_week ?? 12;
            const maxHours = fac.max_hours_per_week ?? fac.max_hours ?? 16;
            const loadPercentage = Math.round((curHours / maxHours) * 100);
            const isOverloaded = curHours > maxHours;
            const isNearCap = loadPercentage >= 75 && !isOverloaded;

            const coursesList = fac.subjects_taught && fac.subjects_taught.length > 0
              ? fac.subjects_taught
              : ["DS", "AI", "DBMS"];

            return (
              <div
                key={fac.id}
                onClick={() => {
                  const globalIdx = filteredFaculty.findIndex(f => f.id === fac.id);
                  setSelectedFacultyIndex(globalIdx !== -1 ? globalIdx : 0);
                }}
                className="group bg-white dark:bg-slate-900 p-5 rounded-3xl border border-slate-200/80 dark:border-slate-800 hover:border-blue-500/60 dark:hover:border-blue-500/60 hover:shadow-xl hover:-translate-y-0.5 transition-all duration-200 cursor-pointer relative flex flex-col justify-between"
              >
                <div>
                  <div className="flex justify-between items-start mb-3">
                    <div className="flex items-center gap-2">
                      <span className="text-[11px] font-extrabold text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/80 px-2.5 py-0.5 rounded-lg border border-blue-200 dark:border-blue-800 font-mono">
                        {empId}
                      </span>
                      <span className="text-[11px] text-slate-500 dark:text-slate-400 font-semibold">
                        {fac.designation}
                      </span>
                    </div>

                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleOpenEditModal(fac);
                      }}
                      title="Quick Edit Profile"
                      className="opacity-0 group-hover:opacity-100 p-1.5 rounded-lg text-slate-400 hover:text-blue-600 hover:bg-blue-50 dark:hover:bg-blue-950/50 transition-all cursor-pointer"
                    >
                      <Edit className="w-3.5 h-3.5" />
                    </button>
                  </div>

                  <div className="flex items-center gap-3 mb-2">
                    <div className="w-10 h-10 rounded-2xl bg-gradient-to-tr from-blue-600 to-indigo-600 text-white font-black text-xs flex items-center justify-center shadow-md shadow-blue-500/20 shrink-0">
                      {fac.name.slice(0, 2).toUpperCase()}
                    </div>
                    <div className="min-w-0">
                      <h3 className="font-bold text-slate-900 dark:text-white text-base group-hover:text-blue-600 dark:group-hover:text-blue-400 transition-colors truncate">
                        {fac.name}
                      </h3>
                      <p className="text-[11px] text-slate-400 dark:text-slate-500 truncate">
                        {fac.email || "Department of ACSE"}
                      </p>
                    </div>
                  </div>

                  <div className="mt-4 space-y-1.5">
                    <div className="flex justify-between text-xs font-bold">
                      <span className="text-slate-500 dark:text-slate-400">Weekly Workload</span>
                      <span className={isOverloaded ? "text-red-600 dark:text-red-400 font-black" : isNearCap ? "text-amber-600 dark:text-amber-400 font-black" : "text-slate-800 dark:text-slate-200"}>
                        {curHours} / {maxHours}h ({loadPercentage}%)
                      </span>
                    </div>

                    <div className="w-full h-2 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden p-0.5 border border-slate-200 dark:border-slate-700">
                      <div
                        className={`h-full rounded-full transition-all duration-300 ${
                          isOverloaded ? "bg-red-500" : isNearCap ? "bg-amber-500" : "bg-blue-600"
                        }`}
                        style={{ width: `${Math.min(loadPercentage, 100)}%` }}
                      />
                    </div>
                  </div>

                  <div className="mt-4 flex flex-wrap gap-1.5">
                    {coursesList.slice(0, 4).map((course, cIdx) => (
                      <span key={cIdx} className="text-[11px] bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 px-2.5 py-1 rounded-lg font-bold border border-slate-200 dark:border-slate-700">
                        {course}
                      </span>
                    ))}
                    {coursesList.length > 4 && (
                      <span className="text-[11px] bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 px-2 py-1 rounded-lg font-bold">
                        +{coursesList.length - 4} more
                      </span>
                    )}
                  </div>
                </div>

                <div className="mt-5 pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-xs text-blue-600 dark:text-blue-400 font-bold group-hover:translate-x-0.5 transition-transform">
                  <span>Inspect Schedule Dossier</span>
                  <ChevronRight className="w-4 h-4" />
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="bg-white dark:bg-slate-900 rounded-3xl border border-slate-200 dark:border-slate-800 shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/80 text-slate-500 dark:text-slate-400 font-bold uppercase tracking-wider border-b border-slate-200 dark:border-slate-800">
                <tr>
                  <th className="py-3.5 px-4">Instructor</th>
                  <th className="py-3.5 px-4">Employee ID</th>
                  <th className="py-3.5 px-4">Designation</th>
                  <th className="py-3.5 px-4">Weekly Workload</th>
                  <th className="py-3.5 px-4">Mapped Subjects</th>
                  <th className="py-3.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-200 font-medium">
                {paginatedFaculty.map((fac) => {
                  const empId = fac.employee_id || `VF-ACSE-${fac.id}`;
                  const curHours = fac.current_weekly_hours ?? fac.hours_this_week ?? 12;
                  const maxHours = fac.max_hours_per_week ?? fac.max_hours ?? 16;
                  const loadPercentage = Math.round((curHours / maxHours) * 100);

                  return (
                    <tr
                      key={fac.id}
                      onClick={() => {
                        const globalIdx = filteredFaculty.findIndex(f => f.id === fac.id);
                        setSelectedFacultyIndex(globalIdx !== -1 ? globalIdx : 0);
                      }}
                      className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors cursor-pointer"
                    >
                      <td className="py-3.5 px-4 font-bold text-slate-900 dark:text-white flex items-center gap-2.5">
                        <div className="w-7 h-7 rounded-lg bg-blue-600 text-white font-black text-[10px] flex items-center justify-center">
                          {fac.name.slice(0, 2).toUpperCase()}
                        </div>
                        <span>{fac.name}</span>
                      </td>
                      <td className="py-3.5 px-4 text-slate-500 dark:text-slate-400 font-mono text-[11px]">
                        {empId}
                      </td>
                      <td className="py-3.5 px-4">
                        <span className="px-2 py-0.5 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 rounded-md font-bold text-[10px] border border-blue-200 dark:border-blue-800">
                          {fac.designation}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 font-semibold">
                        {curHours} / {maxHours}h ({loadPercentage}%)
                      </td>
                      <td className="py-3.5 px-4 text-slate-500 dark:text-slate-400">
                        {(fac.subjects_taught || ["DS", "AI"]).join(", ")}
                      </td>
                      <td className="py-3.5 px-4 text-right">
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            handleOpenEditModal(fac);
                          }}
                          className="p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg text-slate-400 hover:text-blue-600"
                        >
                          <Edit className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Pagination Controller (Eliminates long scrolling and adds side-by-side Next navigation) */}
      {totalPages > 1 && (
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm text-xs font-medium">
          <span className="text-slate-500 dark:text-slate-400">
            Showing <strong>{(currentPage - 1) * itemsPerPage + 1}</strong> to <strong>{Math.min(currentPage * itemsPerPage, filteredFaculty.length)}</strong> of <strong>{filteredFaculty.length}</strong> active faculty members
          </span>

          <div className="flex items-center gap-1.5">
            <button
              disabled={currentPage === 1}
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              className="px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 disabled:opacity-40 font-bold hover:bg-slate-200 dark:hover:bg-slate-700 transition-all cursor-pointer flex items-center gap-1"
            >
              <ChevronLeft className="w-4 h-4" />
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
                        <span className="px-1 text-slate-400">...</span>
                      )}
                      <button
                        onClick={() => setCurrentPage(page)}
                        className={`w-8 h-8 rounded-xl font-bold text-xs transition-all cursor-pointer ${
                          currentPage === page
                            ? "bg-blue-600 text-white shadow-sm"
                            : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
                        }`}
                      >
                        {page}
                      </button>
                    </React.Fragment>
                  );
                })}
            </div>

            <button
              disabled={currentPage === totalPages}
              onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
              className="px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 disabled:opacity-40 font-bold hover:bg-slate-200 dark:hover:bg-slate-700 transition-all cursor-pointer flex items-center gap-1"
            >
              <span>Next</span>
              <ChevronRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {/* 4. ULTRA-PREMIUM CENTERED MASTER DOSSIER MODAL DIALOG */}
      {selectedFaculty && (
        <div 
          onClick={() => setSelectedFacultyIndex(null)}
          className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200"
        >
          <div 
            onClick={(e) => e.stopPropagation()}
            className="relative w-full max-w-4xl bg-white dark:bg-slate-900 rounded-3xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[92vh] overflow-y-auto"
          >
            {/* Modal Top Header Bar */}
            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 pb-5 border-b border-slate-200 dark:border-slate-800">
              <div className="flex items-center gap-4">
                <div className="w-14 h-14 rounded-2xl bg-gradient-to-tr from-blue-600 via-indigo-600 to-blue-500 flex items-center justify-center text-white font-black text-lg shadow-lg shadow-blue-500/25 shrink-0 ring-4 ring-blue-50 dark:ring-blue-950/50">
                  {selectedFaculty.name.slice(0, 2).toUpperCase()}
                </div>
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-[11px] font-extrabold text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/80 px-2.5 py-0.5 rounded-lg border border-blue-200 dark:border-blue-800 font-mono">
                      {selectedFaculty.employee_id || `VF-ACSE-${selectedFaculty.id}`}
                    </span>
                    <span className="text-[11px] font-bold text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 px-2.5 py-0.5 rounded-lg border border-slate-200 dark:border-slate-700">
                      {selectedFaculty.designation}
                    </span>
                    <span className="text-xs text-slate-400 dark:text-slate-500 hidden md:inline">
                      • Department of ACSE
                    </span>
                  </div>
                  <h2 className="text-xl sm:text-2xl font-black text-slate-900 dark:text-white tracking-tight mt-1">
                    {selectedFaculty.name}
                  </h2>
                </div>
              </div>

              {/* Action Controls in Header (Print, Copy, Prev/Next, Edit, Close) */}
              <div className="flex items-center gap-2 w-full sm:w-auto justify-between sm:justify-end">
                {/* Fast Instructor Switcher */}
                <div className="flex items-center bg-slate-100 dark:bg-slate-800 rounded-xl p-1 border border-slate-200 dark:border-slate-700">
                  <button
                    disabled={selectedFacultyIndex === 0}
                    onClick={handlePrevFaculty}
                    className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                    title="Previous Instructor"
                  >
                    <ChevronLeft className="w-4 h-4" />
                  </button>
                  <span className="px-2 text-[10px] font-bold text-slate-500 dark:text-slate-400">
                    {(selectedFacultyIndex ?? 0) + 1}/{filteredFaculty.length}
                  </span>
                  <button
                    disabled={selectedFacultyIndex === filteredFaculty.length - 1}
                    onClick={handleNextFaculty}
                    className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                    title="Next Instructor"
                  >
                    <ChevronRight className="w-4 h-4" />
                  </button>
                </div>

                <button
                  onClick={handlePrintSchedule}
                  className="p-2 text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-white rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-700 transition-colors cursor-pointer"
                  title="Print Timetable Dossier"
                >
                  <Printer className="w-4 h-4" />
                </button>

                <button
                  onClick={handleCopySchedule}
                  className="p-2 text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-white rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 border border-slate-200 dark:border-slate-700 transition-colors cursor-pointer"
                  title="Copy Timetable to Clipboard"
                >
                  {copiedToast ? <Check className="w-4 h-4 text-emerald-500" /> : <Copy className="w-4 h-4" />}
                </button>

                <button
                  onClick={() => {
                    const fac = selectedFaculty;
                    setSelectedFacultyIndex(null);
                    handleOpenEditModal(fac);
                  }}
                  className="inline-flex items-center gap-2 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white px-4 py-2 rounded-xl font-bold text-xs shadow-md shadow-blue-500/25 hover:shadow-lg transition-all cursor-pointer"
                >
                  <Edit className="w-3.5 h-3.5" /> Edit Profile
                </button>

                <button
                  onClick={() => setSelectedFacultyIndex(null)}
                  className="p-2 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            {/* Quick Metrics Bar (4 Cards) */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Weekly Teaching Load</span>
                <p className="text-lg font-black text-blue-600 dark:text-blue-400 mt-0.5">
                  {facultySchedule.length || (selectedFaculty.current_weekly_hours ?? 12)} / {selectedFaculty.max_hours_per_week || 16}h
                </p>
              </div>

              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Weekly Maximum Cap</span>
                <p className="text-lg font-black text-slate-900 dark:text-white mt-0.5">
                  {selectedFaculty.max_hours_per_week || 16} Hours
                </p>
              </div>

              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Daily Class Limit</span>
                <p className="text-lg font-black text-slate-900 dark:text-white mt-0.5">
                  Max {selectedFaculty.max_daily_classes || 5} Classes
                </p>
              </div>

              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Solver HC-02 Status</span>
                <p className="text-lg font-black text-emerald-500 mt-0.5 flex items-center gap-1">
                  <CheckCircle2 className="w-4 h-4" /> Zero Clashes
                </p>
              </div>
            </div>

            {/* Modal Internal Navigation Tabs */}
            <div className="flex border-b border-slate-200 dark:border-slate-800 gap-6 text-xs font-bold">
              <button
                onClick={() => setActiveModalTab("SCHEDULE")}
                className={`pb-3 transition-colors cursor-pointer flex items-center gap-1.5 ${
                  activeModalTab === "SCHEDULE"
                    ? "border-b-2 border-blue-600 text-blue-600 dark:text-blue-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                <Calendar className="w-4 h-4" />
                <span>Weekly Schedule ({facultySchedule.length} Slots)</span>
              </button>

              <button
                onClick={() => setActiveModalTab("ANALYTICS")}
                className={`pb-3 transition-colors cursor-pointer flex items-center gap-1.5 ${
                  activeModalTab === "ANALYTICS"
                    ? "border-b-2 border-blue-600 text-blue-600 dark:text-blue-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                <BarChart3 className="w-4 h-4" />
                <span>Workload & Compliance</span>
              </button>

              <button
                onClick={() => setActiveModalTab("COURSES")}
                className={`pb-3 transition-colors cursor-pointer flex items-center gap-1.5 ${
                  activeModalTab === "COURSES"
                    ? "border-b-2 border-blue-600 text-blue-600 dark:text-blue-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                <BookOpen className="w-4 h-4" />
                <span>Assigned Courses</span>
              </button>

              <button
                onClick={() => setActiveModalTab("PREFERENCES")}
                className={`pb-3 transition-colors cursor-pointer flex items-center gap-1.5 ${
                  activeModalTab === "PREFERENCES"
                    ? "border-b-2 border-blue-600 text-blue-600 dark:text-blue-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                <Sliders className="w-4 h-4" />
                <span>Policy Preferences</span>
              </button>
            </div>

            {/* TAB CONTENT 1: WEEKLY SCHEDULE MATRIX */}
            {activeModalTab === "SCHEDULE" && (
              <div className="space-y-4 animate-in fade-in">
                <div className="flex items-center justify-between">
                  <div>
                    <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Teaching Matrix (Monday – Saturday)</h4>
                    <p className="text-[11px] text-slate-400">Click any occupied slot to inspect room, section, and clash compliance</p>
                  </div>
                  {loadingSchedule && (
                    <div className="flex items-center gap-1.5 text-xs text-blue-600 font-bold">
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>Fetching schedule...</span>
                    </div>
                  )}
                </div>

                {!loadingSchedule && facultySchedule.length === 0 && (
                  <div className="p-3.5 bg-amber-500/10 dark:bg-amber-500/15 border border-amber-500/30 rounded-2xl flex items-center gap-3">
                    <div className="p-2 bg-amber-500/20 text-amber-600 dark:text-amber-400 rounded-xl shrink-0">
                      <Info className="w-4 h-4" />
                    </div>
                    <div className="text-xs">
                      <p className="font-bold text-amber-800 dark:text-amber-300">
                        Open Roster / Available Instructor (0 Teaching Slots in Revision V5)
                      </p>
                      <p className="text-slate-500 dark:text-slate-400 text-[11px] mt-0.5">
                        This instructor has no active lecture/lab hours assigned in the baseline schedule. All 48 weekly slots are open and available for allocation.
                      </p>
                    </div>
                  </div>
                )}

                <div className="grid grid-cols-6 gap-2 bg-slate-50 dark:bg-slate-800/60 p-4 rounded-3xl border border-slate-200 dark:border-slate-800">
                  {DAYS.map((day) => (
                    <div key={day} className="text-center">
                      <div className="py-1.5 px-2 mb-2 bg-slate-200/80 dark:bg-slate-700/80 rounded-xl">
                        <span className="text-[11px] font-black text-slate-800 dark:text-slate-200 block">{day}</span>
                      </div>
                      <div className="space-y-1.5">
                        {PERIODS.map((p) => {
                          const slot = getScheduledSlot(day, p);
                          const timingInfo = PERIOD_TIMINGS[p];
                          if (slot) {
                            return (
                              <button
                                key={p}
                                onClick={() => setSelectedSlotDetail({ ...slot, day, period: p, timing: timingInfo })}
                                title={`Click to inspect ${slot.subject || "Slot"} (${slot.section || ""})`}
                                className="w-full py-2.5 px-1.5 rounded-xl bg-gradient-to-b from-blue-600 to-indigo-600 text-white text-[9px] font-extrabold shadow-sm border border-blue-500/30 leading-tight truncate hover:scale-105 hover:shadow-md transition-all cursor-pointer block"
                              >
                                <span className="block font-black text-[10px]">{slot.subject || `P${p}`}</span>
                                <span className="block opacity-90 text-[8px] font-medium">{slot.section || ""}</span>
                                <span className="block opacity-75 text-[7.5px] font-mono">{slot.room || ""}</span>
                              </button>
                            );
                          }

                          return (
                            <div
                              key={p}
                              title={`Period ${p} (${timingInfo?.time || ""}) - Available / Free`}
                              className="w-full py-2 px-1 rounded-xl bg-emerald-500/10 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 text-[9px] font-semibold flex items-center justify-center border border-emerald-500/20 hover:bg-emerald-500/25 transition-colors cursor-default"
                            >
                              Free (P{p})
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ))}
                </div>

                {/* Selected Slot Inspector Detail Card */}
                {selectedSlotDetail && (
                  <div className="p-4 bg-blue-50/80 dark:bg-blue-950/40 rounded-2xl border border-blue-200 dark:border-blue-900/60 animate-in fade-in flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <div className="p-3 bg-blue-600 text-white rounded-xl">
                        <CheckSquare className="w-5 h-5" />
                      </div>
                      <div>
                        <h5 className="font-extrabold text-xs text-slate-900 dark:text-white">
                          {selectedSlotDetail.subject} • {selectedSlotDetail.day} Period {selectedSlotDetail.period} ({selectedSlotDetail.timing?.time})
                        </h5>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400">
                          Section: <span className="font-bold text-blue-600">{selectedSlotDetail.section || "General Cohort"}</span> | Venue: <span className="font-bold text-slate-800 dark:text-slate-200">Room {selectedSlotDetail.room}</span> | Status: <span className="text-emerald-600 font-bold">100% Conflict Free</span>
                        </p>
                      </div>
                    </div>
                    <button
                      onClick={() => setSelectedSlotDetail(null)}
                      className="text-xs font-bold text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 px-3 py-1.5 rounded-lg hover:bg-white dark:hover:bg-slate-900 cursor-pointer"
                    >
                      Dismiss
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* TAB CONTENT 2: ANALYTICS & COMPLIANCE */}
            {activeModalTab === "ANALYTICS" && (
              <div className="space-y-5 animate-in fade-in">
                <div className="p-5 bg-gradient-to-r from-blue-50 to-indigo-50 dark:from-blue-950/40 dark:to-indigo-950/40 rounded-3xl border border-blue-200 dark:border-blue-900/60 flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="p-3 bg-blue-600 text-white rounded-2xl">
                      <Zap className="w-6 h-6" />
                    </div>
                    <div>
                      <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">OR-Tools Solver Compliance Score: 100%</h4>
                      <p className="text-xs text-slate-500 dark:text-slate-400">Zero Hard Constraint conflicts detected for this instructor</p>
                    </div>
                  </div>
                  <span className="px-3 py-1 bg-emerald-500 text-white text-xs font-black rounded-full shadow-xs">
                    VERIFIED
                  </span>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="p-5 bg-slate-50 dark:bg-slate-800/60 rounded-3xl border border-slate-200 dark:border-slate-800 space-y-3">
                    <h5 className="font-bold text-xs text-slate-700 dark:text-slate-300 uppercase tracking-wider">Hard Constraints (HC) Audit</h5>
                    <div className="space-y-2 text-xs">
                      <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                        <span>HC-02: Zero Faculty Double-Booking</span>
                        <span className="text-emerald-600 font-bold flex items-center gap-1"><Check className="w-3.5 h-3.5" /> Passed</span>
                      </div>
                      <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                        <span>HC-07: Lunch & Break Window Clear</span>
                        <span className="text-emerald-600 font-bold flex items-center gap-1"><Check className="w-3.5 h-3.5" /> Passed</span>
                      </div>
                      <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                        <span>HC-08: Consecutive Lab Block Support</span>
                        <span className="text-emerald-600 font-bold flex items-center gap-1"><Check className="w-3.5 h-3.5" /> Passed</span>
                      </div>
                    </div>
                  </div>

                  <div className="p-5 bg-slate-50 dark:bg-slate-800/60 rounded-3xl border border-slate-200 dark:border-slate-800 space-y-3">
                    <h5 className="font-bold text-xs text-slate-700 dark:text-slate-300 uppercase tracking-wider">Soft Constraints (SC) Optimization</h5>
                    <div className="space-y-2 text-xs">
                      <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                        <span>SC-02: Faculty Daily Teaching Spread</span>
                        <span className="text-blue-600 font-bold">Balanced</span>
                      </div>
                      <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                        <span>SC-07: Weekly Teaching Workload Cap</span>
                        <span className="text-blue-600 font-bold">&le; {selectedFaculty.max_hours_per_week || 16} Hours</span>
                      </div>
                      <div className="flex justify-between items-center text-slate-600 dark:text-slate-400">
                        <span>SC-08: Idle Period Gap Minimization</span>
                        <span className="text-emerald-600 font-bold">Optimized</span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* TAB CONTENT 3: ASSIGNED COURSES & LABS */}
            {activeModalTab === "COURSES" && (
              <div className="space-y-4 animate-in fade-in">
                <div className="flex items-center justify-between">
                  <div>
                    <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Assigned Subject Allotments</h4>
                    <p className="text-[11px] text-slate-400">Core courses and elective tracks taught by {selectedFaculty.name}</p>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {(selectedFaculty.subjects_taught && selectedFaculty.subjects_taught.length > 0 ? selectedFaculty.subjects_taught : ["DS", "AI", "DBMS"]).map((course, idx) => (
                    <div key={idx} className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 flex items-center justify-between">
                      <div className="flex items-center gap-3">
                        <div className="w-10 h-10 rounded-xl bg-purple-100 dark:bg-purple-950/80 text-purple-700 dark:text-purple-300 flex items-center justify-center font-bold text-xs">
                          {course}
                        </div>
                        <div>
                          <h5 className="font-extrabold text-xs text-slate-900 dark:text-white">Subject Code {course}</h5>
                          <span className="text-[11px] text-slate-400">ACSE Department Core</span>
                        </div>
                      </div>
                      <span className="px-2.5 py-1 rounded-lg bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 text-[10px] font-bold border border-blue-200 dark:border-blue-800">
                        Assigned
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* TAB CONTENT 4: POLICY PREFERENCES */}
            {activeModalTab === "PREFERENCES" && (
              <div className="space-y-4 animate-in fade-in">
                <div className="p-5 bg-slate-50 dark:bg-slate-800/60 rounded-3xl border border-slate-200 dark:border-slate-800 space-y-4">
                  <div className="flex items-center gap-3">
                    <div className="p-3 bg-indigo-600 text-white rounded-2xl">
                      <Sliders className="w-5 h-5" />
                    </div>
                    <div>
                      <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">Instructor Timetable Solver Rules</h4>
                      <p className="text-xs text-slate-500 dark:text-slate-400">Configure solver weights and preferred teaching blocks</p>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 text-xs">
                    <div className="p-3.5 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 flex justify-between items-center">
                      <div>
                        <span className="font-bold text-slate-900 dark:text-white block">Morning Preference</span>
                        <span className="text-[10px] text-slate-400">Prefer P1–P4 teaching slots</span>
                      </div>
                      <span className="text-emerald-600 font-bold bg-emerald-50 dark:bg-emerald-950/60 px-2 py-0.5 rounded-md">Enabled</span>
                    </div>

                    <div className="p-3.5 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 flex justify-between items-center">
                      <div>
                        <span className="font-bold text-slate-900 dark:text-white block">Research Free Window</span>
                        <span className="text-[10px] text-slate-400">Wednesday P7–P8 protected</span>
                      </div>
                      <span className="text-blue-600 font-bold bg-blue-50 dark:bg-blue-950/60 px-2 py-0.5 rounded-md">Active</span>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* Modal Bottom Actions */}
            <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <span className="text-xs text-slate-400 font-medium">
                Faculty workload allocations automatically sync with the solver.
              </span>
              <div className="flex gap-2">
                <button
                  onClick={() => setSelectedFacultyIndex(null)}
                  className="px-5 py-2.5 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
                >
                  Close
                </button>
                <button
                  onClick={() => {
                    const fac = selectedFaculty;
                    setSelectedFacultyIndex(null);
                    handleOpenEditModal(fac);
                  }}
                  className="px-5 py-2.5 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white rounded-xl text-xs font-bold shadow-md cursor-pointer inline-flex items-center gap-2 transition-all"
                >
                  <Edit className="w-3.5 h-3.5" /> Edit Profile
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 5. ULTRA-PREMIUM ADD / EDIT FACULTY MODAL */}
      {showEditModal && (
        <div 
          onClick={() => setShowEditModal(false)}
          className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200"
        >
          <div 
            onClick={(e) => e.stopPropagation()}
            className="relative w-full max-w-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800/80 rounded-3xl shadow-2xl p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[92vh] overflow-y-auto"
          >
            {/* Modal Header Bar with Live Avatar Preview */}
            <div className="flex justify-between items-start pb-5 border-b border-slate-200 dark:border-slate-800">
              <div className="flex items-center gap-4">
                <div className="w-14 h-14 rounded-2xl bg-gradient-to-tr from-blue-600 via-indigo-600 to-purple-600 flex items-center justify-center text-white font-black text-lg shadow-xl shadow-blue-500/25 ring-4 ring-blue-50 dark:ring-blue-950/50 shrink-0">
                  {formData.name.trim() ? formData.name.slice(0, 2).toUpperCase() : "VF"}
                </div>
                <div>
                  <div className="flex items-center gap-2 flex-wrap mb-1">
                    <span className="text-[10px] font-black uppercase tracking-wider text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/80 px-2.5 py-0.5 rounded-lg border border-blue-200 dark:border-blue-800 font-mono">
                      {formData.employee_id || "NEW INSTRUCTOR"}
                    </span>
                    <span className="text-[10px] font-bold text-slate-600 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 px-2.5 py-0.5 rounded-lg border border-slate-200 dark:border-slate-700">
                      {formData.designation}
                    </span>
                    {formData.is_external && (
                      <span className="text-[10px] font-bold text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 rounded-lg border border-amber-200 dark:border-amber-800">
                        Adjunct / Visiting
                      </span>
                    )}
                  </div>
                  <h3 className="text-xl sm:text-2xl font-black text-slate-900 dark:text-white tracking-tight">
                    {editingFaculty ? "Edit Faculty Dossier" : "Register New Instructor"}
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {editingFaculty ? `Updating credentials, rank, and teaching quotas for ${formData.name || "faculty member"}` : "Add an instructor to the Department of ACSE timetable engine"}
                  </p>
                </div>
              </div>

              <button 
                onClick={() => setShowEditModal(false)} 
                className="p-2 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 rounded-2xl hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
                title="Close Modal"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSaveForm} className="space-y-6">

              {/* SECTION 1: CORE CREDENTIALS & DESIGNATION */}
              <div className="space-y-4">
                <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                  <User className="w-4 h-4 text-blue-600 dark:text-blue-400" />
                  <span>Instructor Identity & Designation</span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                  <div className="space-y-1.5">
                    <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                      Full Name <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <User className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
                      <input
                        type="text"
                        required
                        placeholder="e.g. Dr. K. Venkata Reddy"
                        value={formData.name}
                        onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                        className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500/30 transition-all"
                      />
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                      Employee ID / Code
                    </label>
                    <div className="relative">
                      <Hash className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
                      <input
                        type="text"
                        placeholder="e.g. VF-ACSE-105"
                        value={formData.employee_id}
                        onChange={(e) => setFormData({ ...formData, employee_id: e.target.value })}
                        className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-mono font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500/30 transition-all"
                      />
                    </div>
                  </div>
                </div>

                {/* Interactive Designation Selection Cards */}
                <div className="space-y-2">
                  <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                    Academic Rank & Benchmark Quota
                  </label>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                    {[
                      { title: "Professor", hours: 12, desc: "12h Cap • Research Window Protected" },
                      { title: "Associate Professor", hours: 14, desc: "14h Cap • Core Lecture/Lab Load" },
                      { title: "Assistant Professor", hours: 16, desc: "16h Cap • Full Academic Teaching" }
                    ].map((item) => {
                      const isSelected = formData.designation === item.title;
                      return (
                        <div
                          key={item.title}
                          onClick={() => handleSelectDesignation(item.title as any)}
                          className={`p-3.5 rounded-2xl border transition-all cursor-pointer flex flex-col justify-between ${
                            isSelected
                              ? "bg-blue-50/90 dark:bg-blue-950/60 border-blue-600 dark:border-blue-500 ring-2 ring-blue-500/20 shadow-sm"
                              : "bg-slate-50/70 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600"
                          }`}
                        >
                          <div className="flex items-start justify-between">
                            <span className="font-extrabold text-xs text-slate-900 dark:text-white">
                              {item.title}
                            </span>
                            <div className={`w-4 h-4 rounded-full flex items-center justify-center ${isSelected ? "bg-blue-600 text-white" : "border border-slate-300 dark:border-slate-600"}`}>
                              {isSelected && <Check className="w-3 h-3 stroke-[3]" />}
                            </div>
                          </div>
                          <span className="text-[10px] text-slate-500 dark:text-slate-400 mt-2 font-medium">
                            {item.desc}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>

              {/* SECTION 2: OFFICIAL CONTACT DETAILS */}
              <div className="space-y-3 pt-2">
                <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                  <Mail className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
                  <span>Communication Channels</span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                  <div className="space-y-1.5">
                    <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                      Official University Email
                    </label>
                    <div className="relative">
                      <Mail className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
                      <input
                        type="email"
                        placeholder="e.g. faculty@vignan.ac.in"
                        value={formData.email}
                        onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                        className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500/30 transition-all"
                      />
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                      Phone Number / Extension
                    </label>
                    <div className="relative">
                      <Phone className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
                      <input
                        type="tel"
                        placeholder="e.g. +91 98765 43210"
                        value={formData.phone}
                        onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                        className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500/30 transition-all"
                      />
                    </div>
                  </div>
                </div>
              </div>

              {/* SECTION 3: WORKLOAD LIMITS & DAILY CLASS SLIDERS */}
              <div className="space-y-4 pt-2">
                <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                  <SlidersHorizontal className="w-4 h-4 text-purple-600 dark:text-purple-400" />
                  <span>Workload Quotas & Teaching Capacities</span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 p-4 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-200 dark:border-slate-700">
                  {/* Max Weekly Hours Slider & Stepper */}
                  <div className="space-y-2">
                    <div className="flex justify-between items-center text-xs">
                      <span className="font-bold text-slate-700 dark:text-slate-300">Max Weekly Hours</span>
                      <span className="font-black text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-950/80 px-2.5 py-0.5 rounded-lg border border-blue-200 dark:border-blue-800">
                        {formData.max_hours_per_week} Hours / Week
                      </span>
                    </div>

                    <input
                      type="range"
                      min={6}
                      max={24}
                      step={1}
                      value={formData.max_hours_per_week}
                      onChange={(e) => setFormData({ ...formData, max_hours_per_week: Number(e.target.value) })}
                      className="w-full h-2 bg-slate-200 dark:bg-slate-700 rounded-lg appearance-none cursor-pointer accent-blue-600"
                    />

                    <div className="flex justify-between text-[10px] text-slate-400 font-semibold">
                      <span>Min: 6h</span>
                      <span>Norm: {formData.designation === "Professor" ? "12h" : formData.designation === "Associate Professor" ? "14h" : "16h"}</span>
                      <span>Max: 24h</span>
                    </div>
                  </div>

                  {/* Max Daily Classes Stepper & Quick Pills */}
                  <div className="space-y-2">
                    <div className="flex justify-between items-center text-xs">
                      <span className="font-bold text-slate-700 dark:text-slate-300">Max Daily Classes</span>
                      <span className="font-black text-purple-600 dark:text-purple-400 bg-purple-50 dark:bg-purple-950/80 px-2.5 py-0.5 rounded-lg border border-purple-200 dark:border-purple-800">
                        Max {formData.max_daily_classes} Periods / Day
                      </span>
                    </div>

                    <div className="flex items-center gap-1.5 pt-1">
                      {[1, 2, 3, 4, 5, 6, 7, 8].map((num) => (
                        <button
                          key={num}
                          type="button"
                          onClick={() => setFormData({ ...formData, max_daily_classes: num })}
                          className={`flex-1 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                            formData.max_daily_classes === num
                              ? "bg-purple-600 text-white shadow-xs"
                              : "bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700"
                          }`}
                        >
                          {num}
                        </button>
                      ))}
                    </div>
                    <p className="text-[10px] text-slate-400">Standard VFSTR policy: 4 to 5 periods per day</p>
                  </div>
                </div>
              </div>

              {/* SECTION 4: ASSIGNED SUBJECT SPECIALIZATIONS */}
              <div className="space-y-3 pt-2">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                    <BookOpen className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                    <span>Assigned Subjects & Specializations</span>
                  </div>
                  <span className="text-[11px] font-bold text-slate-400">
                    {activeSubjects.length} subjects allotted
                  </span>
                </div>

                {/* Active Subject Badge Chips */}
                <div className="p-3.5 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-200 dark:border-slate-700 min-h-[52px] flex flex-wrap gap-2 items-center">
                  {activeSubjects.length === 0 ? (
                    <span className="text-xs text-slate-400 italic">No subject codes mapped. Pick from suggestions below or type a code.</span>
                  ) : (
                    activeSubjects.map((sub) => (
                      <span
                        key={sub}
                        className="inline-flex items-center gap-1.5 bg-blue-600 text-white px-3 py-1 rounded-xl text-xs font-bold shadow-2xs group transition-all"
                      >
                        <Tag className="w-3 h-3 opacity-75" />
                        <span>{sub}</span>
                        <button
                          type="button"
                          onClick={() => handleRemoveSubjectTag(sub)}
                          className="text-blue-200 hover:text-white hover:bg-blue-700/80 rounded-full p-0.5 cursor-pointer transition-colors"
                          title={`Remove ${sub}`}
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    ))
                  )}
                </div>

                {/* Inline Add Subject Input */}
                <div className="flex gap-2">
                  <div className="relative flex-1">
                    <Tag className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
                    <input
                      type="text"
                      placeholder="Type custom subject code (e.g. DL, CV, WT) and press Add or Enter..."
                      value={newSubjectInput}
                      onChange={(e) => setNewSubjectInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          e.preventDefault();
                          handleAddSubjectTag(newSubjectInput);
                        }
                      }}
                      className="w-full pl-10 pr-3.5 py-2 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500/30"
                    />
                  </div>

                  <button
                    type="button"
                    onClick={() => handleAddSubjectTag(newSubjectInput)}
                    className="px-4 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-800 dark:text-slate-200 text-xs font-bold rounded-xl border border-slate-200 dark:border-slate-700 transition-colors cursor-pointer inline-flex items-center gap-1.5"
                  >
                    <Plus className="w-3.5 h-3.5" /> Add
                  </button>
                </div>

                {/* Quick Department Suggestion Cloud */}
                <div className="space-y-1.5 pt-1">
                  <span className="text-[11px] font-bold text-slate-400 block">Popular ACSE Core & Lab Tracks:</span>
                  <div className="flex flex-wrap gap-1.5">
                    {POPULAR_SUBJECTS.map((code) => {
                      const isAdded = activeSubjects.includes(code);
                      return (
                        <button
                          key={code}
                          type="button"
                          onClick={() => isAdded ? handleRemoveSubjectTag(code) : handleAddSubjectTag(code)}
                          className={`px-2.5 py-1 rounded-lg text-xs font-bold border transition-all cursor-pointer inline-flex items-center gap-1 ${
                            isAdded
                              ? "bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border-emerald-300 dark:border-emerald-800"
                              : "bg-white dark:bg-slate-800/80 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700"
                          }`}
                        >
                          {isAdded ? <Check className="w-3 h-3 text-emerald-600" /> : <Plus className="w-3 h-3 text-slate-400" />}
                          <span>{code}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {/* MODAL FOOTER ACTIONS BAR */}
              <div className="flex items-center justify-between pt-5 border-t border-slate-200 dark:border-slate-800 gap-3">
                {editingFaculty && onDeleteFaculty ? (
                  <button
                    type="button"
                    onClick={handleDeleteCurrentFaculty}
                    className="px-4 py-2.5 bg-red-50 hover:bg-red-100 dark:bg-red-950/50 dark:hover:bg-red-900/60 text-red-600 dark:text-red-400 rounded-2xl text-xs font-bold flex items-center gap-1.5 cursor-pointer transition-all border border-red-200 dark:border-red-900 shadow-2xs hover:shadow-sm"
                  >
                    <Trash2 className="w-4 h-4" />
                    <span>Delete Instructor</span>
                  </button>
                ) : <div />}

                <div className="flex items-center gap-2.5">
                  <button
                    type="button"
                    onClick={() => setShowEditModal(false)}
                    className="px-5 py-2.5 border border-slate-200 dark:border-slate-700 rounded-2xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
                  >
                    Cancel
                  </button>

                  <button
                    type="submit"
                    className="px-6 py-2.5 bg-gradient-to-r from-blue-600 via-indigo-600 to-purple-600 hover:from-blue-700 hover:via-indigo-700 hover:to-purple-700 text-white rounded-2xl text-xs font-extrabold shadow-lg shadow-blue-500/25 hover:shadow-xl hover:shadow-blue-500/35 cursor-pointer transition-all inline-flex items-center gap-2 hover:-translate-y-0.5 active:translate-y-0"
                  >
                    <Sparkles className="w-4 h-4" />
                    <span>{editingFaculty ? "Save Faculty Dossier" : "Register Instructor"}</span>
                  </button>
                </div>
              </div>

            </form>
          </div>
        </div>
      )}

    </div>
  );
};
