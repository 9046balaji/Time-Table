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
import { FacultyWorkloadStats } from "./FacultyWorkloadStats";
import { FacultyDetailModal } from "./FacultyDetailModal";
import { FacultyEditModal } from "./FacultyEditModal";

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
      <FacultyWorkloadStats kpiStats={kpiStats} />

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
      <FacultyDetailModal
        selectedFaculty={selectedFaculty}
        selectedFacultyIndex={selectedFacultyIndex}
        filteredFacultyLength={filteredFaculty.length}
        onClose={() => setSelectedFacultyIndex(null)}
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
      />

    </div>
  );
};
