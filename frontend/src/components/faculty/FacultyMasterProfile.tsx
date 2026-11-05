"use client";

import { confirmMasterDeletion } from '@/lib/master-delete-review';
import { useDirtyForm } from "@/hooks/useDirtyForm";
import { formatApiError } from "@/lib/api-errors";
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
import { Faculty, FacultyScheduleEntry, Subject, Section } from "@/lib/types";
import { timetableApi } from "@/lib/api";
import { FacultyDetailModal } from "./FacultyDetailModal";
import { FacultyEditModal } from "./FacultyEditModal";

interface FacultyMasterProfileProps {
  facultyList: Faculty[];
  subjectList?: Subject[];
  sectionList?: Section[];
  initialSearch?: string;
  activeVersionId?: number | string;
  activeVersionLabel?: string;
  loading?: boolean;
  loadError?: string | null;
  onRetryLoad?: () => void;
  onAddFaculty?: (newFac: Partial<Faculty>) => Promise<void>;
  onUpdateFaculty?: (id: number, updatedFac: Partial<Faculty>) => Promise<void>;
  onDeleteFaculty?: (id: number) => Promise<void>;
}

const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"];
const PERIODS = [1, 2, 3, 4, 5, 6, 7, 8];

const createDefaultAvailability = (): Record<string, number[]> =>
  Object.fromEntries(DAYS.map((day) => [day, [...PERIODS]]));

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
  initialSearch = "",
  activeVersionId,
  activeVersionLabel,
  loading = false,
  loadError = null,
  onRetryLoad,
  onAddFaculty,
  onUpdateFaculty,
  onDeleteFaculty
}) => {

  const [searchQuery, setSearchQuery] = useState(initialSearch || "");

  useEffect(() => {
    setSearchQuery(initialSearch || "");
  }, [initialSearch]);

  const [quickFilter, setQuickFilter] = useState<"ALL" | "PROF" | "ASSOC" | "ASST" | "CAP" | "OVERLOAD">("ALL");
  const [sortBy, setSortBy] = useState<"NAME" | "NAME_DESC" | "LOAD_DESC" | "LOAD_ASC" | "CADRE">("NAME");
  const [viewMode, setViewMode] = useState<"GRID" | "TABLE">("GRID");

  // Workload values must come from the selected timetable version. Never
  // estimate hours from the number of subjects because that can turn a true
  // zero-hour assignment into a misleading non-zero workload.
  const getEffectiveHours = (fac: Faculty): number => {
    const fromApi = fac.current_weekly_hours ?? fac.hours_this_week;
    return typeof fromApi === "number" && Number.isFinite(fromApi) ? fromApi : 0;
  };

  // Selected Faculty for Centered Master Dossier Modal
  const [selectedFacultyId, setSelectedFacultyId] = useState<number | null>(null);
  const [facultySchedule, setFacultySchedule] = useState<FacultyScheduleEntry[]>([]);
  const [loadingSchedule, setLoadingSchedule] = useState(false);
  const [scheduleError, setScheduleError] = useState<string | null>(null);
  const [scheduleRequestNonce, setScheduleRequestNonce] = useState(0);
  const [activeModalTab, setActiveModalTab] = useState<"SCHEDULE" | "ANALYTICS" | "COURSES" | "PREFERENCES">("SCHEDULE");
  const [selectedSlotDetail, setSelectedSlotDetail] = useState<FacultyScheduleEntry | null>(null);
  const [copiedToast, setCopiedToast] = useState(false);

  // Edit Modal State
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingFaculty, setEditingFaculty] = useState<Partial<Faculty> | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [mutationError, setMutationError] = useState<string | null>(null);

  const [formData, setFormData, resetForm] = useDirtyForm({
    name: "",
    employee_id: "",
    designation: "Assistant Professor",
    cadre: "CADRE_REGULAR_ASST_PROF",
    admin_role: "",
    relief_hours: 0,
    phone: "",
    email: "",
    max_hours_per_week: 16,
    max_daily_classes: 5,
    is_external: false,
    subjects_taught_str: "",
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
        const maxHours = fac.max_hours_per_week ?? fac.max_hours ?? 16;
        const loadPct = maxHours > 0 ? (curHours / maxHours) * 100 : 0;

        // Normalize designation for robust case-insensitive matching
        const normDesig = (fac.designation || '').toLowerCase().replace(/\./g, '').replace(/\s+/g, ' ').trim();
        const isProf = normDesig.includes('professor') && !normDesig.includes('associate') && !normDesig.includes('assistant');
        if (quickFilter === "PROF" && !isProf) return false;
        if (quickFilter === "ASSOC" && !normDesig.includes('associate')) return false;
        if (quickFilter === "ASST" && !normDesig.includes('assistant')) return false;
        if (quickFilter === "CAP" && (loadPct < 75 || loadPct > 100)) return false;
        if (quickFilter === "OVERLOAD" && curHours <= maxHours) return false;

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
          const diff = loadB - loadA;
          if (diff !== 0) return diff;
          return (a.name || "").localeCompare(b.name || "");
        }
        if (sortBy === "LOAD_ASC") {
          const diff = loadA - loadB;
          if (diff !== 0) return diff;
          return (a.name || "").localeCompare(b.name || "");
        }
        return (a.name || "").localeCompare(b.name || "");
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
    resetForm({
      name: "",
      employee_id: "",
      designation: "Assistant Professor",
      cadre: "CADRE_REGULAR_ASST_PROF",
      admin_role: "",
      relief_hours: 0,
      phone: "",
      email: "",
      max_hours_per_week: 16,
      max_daily_classes: 5,
      is_external: false,
      subjects_taught_str: "",
      availability: createDefaultAvailability()
    });
    setShowEditModal(true);
  };

  const handleOpenEditModal = (fac: Faculty) => {
    setEditingFaculty(fac);
    setMutationError(null);
    resetForm({
      name: fac.name || "",
      employee_id: fac.employee_id || `VF-ACSE-${fac.id}`,
      designation: fac.designation || "Assistant Professor",
      cadre: fac.cadre || "CADRE_REGULAR_ASST_PROF",
      admin_role: fac.admin_role || "",
      relief_hours: fac.relief_hours || 0,
      phone: fac.phone || "",
      email: fac.email || "",
      max_hours_per_week: fac.max_hours_per_week || 16,
      max_daily_classes: fac.max_daily_classes || 5,
      is_external: fac.is_external || false,
      subjects_taught_str: (fac.subjects_taught && fac.subjects_taught.length > 0)
        ? fac.subjects_taught.join(", ")
        : "",
      availability: fac.availability || createDefaultAvailability()
    });
    setShowEditModal(true);
  };

  const handleSaveForm = async (e: React.FormEvent) => {
    e.preventDefault();
    const payload: Partial<Faculty> = {
      name: formData.name,
      employee_id: formData.employee_id,
      designation: formData.designation,
      cadre: formData.cadre,
      admin_role: formData.admin_role.trim(),
      relief_hours: Number(formData.relief_hours),
      phone: formData.phone.trim() || "N/A",
      email: formData.email.trim(),
      max_hours_per_week: Number(formData.max_hours_per_week),
      max_daily_classes: Number(formData.max_daily_classes),
      is_external: formData.is_external,
      availability: formData.availability
    };

    setIsSaving(true);
    setMutationError(null);
    try {
      if (editingFaculty && editingFaculty.id && onUpdateFaculty) {
        await onUpdateFaculty(editingFaculty.id, payload);
      } else if (onAddFaculty) {
        await onAddFaculty(payload);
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
    const text = `VFSTR ACSE Faculty Schedule - ${selectedFaculty.name} (${selectedFaculty.designation})\n` +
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

  const getScheduledSlot = (day: string, period: number) => {
    return facultySchedule.find((s) => s.day === day && Number(s.period) === period);
  };

  return (
    <div className="space-y-3.5">
      {/* 2. HEADER ACTION & SEARCH TOOLBAR */}
      <div className="bg-white dark:bg-slate-900 p-2.5 sm:p-3 rounded-xl border border-slate-200 dark:border-slate-800 shadow-2xs flex flex-wrap lg:flex-nowrap items-center justify-between gap-2.5">
        <div className="relative w-full sm:w-72 shrink-0">
          <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-500 dark:text-slate-400" />
          <input
            type="text"
            placeholder="Search instructor name, employee ID, subjects..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-8 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-lg text-xs font-semibold focus:outline-none focus:ring-1 focus:ring-blue-500 text-slate-900 dark:text-white"
          />
        </div>

        {/* Quick Roster Filters */}
        <div className="flex min-w-0 max-w-full items-center gap-1 overflow-x-auto no-scrollbar">
          <button
            onClick={() => setQuickFilter("ALL")}
            aria-pressed={quickFilter === "ALL"}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "ALL"
                ? "bg-slate-900 dark:bg-white text-white dark:text-slate-900 shadow-xs"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            All ({facultyList.length})
          </button>
          <button
            onClick={() => setQuickFilter("PROF")}
            aria-pressed={quickFilter === "PROF"}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "PROF"
                ? "bg-purple-600 text-white shadow-xs"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Professors
          </button>
          <button
            onClick={() => setQuickFilter("ASSOC")}
            aria-pressed={quickFilter === "ASSOC"}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "ASSOC"
                ? "bg-blue-600 text-white shadow-xs"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Associate Profs
          </button>
          <button
            onClick={() => setQuickFilter("ASST")}
            aria-pressed={quickFilter === "ASST"}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "ASST"
                ? "bg-indigo-600 text-white shadow-xs"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Assistant Profs
          </button>
          <button
            onClick={() => setQuickFilter("CAP")}
            aria-pressed={quickFilter === "CAP"}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "CAP"
                ? "bg-amber-600 text-white shadow-xs"
                : "bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800"
            }`}
          >
            Near Cap
          </button>
          <button
            onClick={() => setQuickFilter("OVERLOAD")}
            aria-pressed={quickFilter === "OVERLOAD"}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "OVERLOAD"
                ? "bg-red-600 text-white shadow-xs"
                : "bg-red-50 dark:bg-red-950/60 text-red-700 dark:text-red-300 border border-red-200 dark:border-red-800"
            }`}
          >
            Overloaded
          </button>
        </div>

        {/* Sort + View Toggle & Add Button */}
        <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
          {/* Sort control */}
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
            className="px-2 py-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-bold text-slate-700 dark:text-slate-300 focus:outline-none focus:ring-1 focus:ring-blue-500 cursor-pointer"
          >
            <option value="NAME">Sort: Name A–Z</option>
            <option value="NAME_DESC">Sort: Name Z–A</option>
            <option value="CADRE">Sort: Seniority / Cadre</option>
            <option value="LOAD_DESC">Sort: Workload ↓</option>
            <option value="LOAD_ASC">Sort: Workload ↑</option>
          </select>
          <div className="flex bg-slate-100 dark:bg-slate-800 p-0.5 rounded-lg border border-slate-200 dark:border-slate-700">
            <button
              onClick={() => setViewMode("GRID")}
              title="Grid View"
              aria-label="Show faculty as cards"
              aria-pressed={viewMode === "GRID"}
              className={`p-1 rounded-md transition-all ${
                viewMode === "GRID"
                  ? "bg-white dark:bg-slate-900 text-blue-600 shadow-2xs font-bold"
                  : "text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
              }`}
            >
              <LayoutGrid className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => setViewMode("TABLE")}
              title="Table View"
              aria-label="Show faculty as a table"
              aria-pressed={viewMode === "TABLE"}
              className={`p-1 rounded-md transition-all ${
                viewMode === "TABLE"
                  ? "bg-white dark:bg-slate-900 text-blue-600 shadow-2xs font-bold"
                  : "text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
              }`}
            >
              <List className="w-3.5 h-3.5" />
            </button>
          </div>

          <button
            onClick={handleOpenAddModal}
            className="inline-flex items-center gap-1.5 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white px-3 py-1.5 rounded-xl font-bold text-xs shadow-sm hover:shadow-md transition-all cursor-pointer whitespace-nowrap"
          >
            <Plus className="w-3.5 h-3.5" /> Add Instructor
          </button>
        </div>
      </div>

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
            <div key={index} className="h-44 animate-pulse rounded-xl border border-slate-200 bg-slate-100 dark:border-slate-800 dark:bg-slate-800/70" />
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
            const empId = fac.employee_id || `VF-ACSE-${fac.id}`;
            const curHours = getEffectiveHours(fac);
            const maxHours = fac.max_hours_per_week ?? fac.max_hours ?? 16;
            const loadPercentage = maxHours > 0 ? Math.round((curHours / maxHours) * 100) : 0;
            const isOverloaded = curHours > maxHours;
            const isNearCap = loadPercentage >= 75 && !isOverloaded;

            const coursesList = fac.subjects_taught && fac.subjects_taught.length > 0
              ? fac.subjects_taught
              : [];

            return (
              <div
                key={fac.id}
                role="button"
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
                className="group bg-white dark:bg-slate-900 p-3.5 rounded-xl border border-slate-200/80 dark:border-slate-800 hover:border-blue-500/60 dark:hover:border-blue-500/60 hover:shadow-md  transition-all duration-200 cursor-pointer relative flex flex-col justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
              >
                <div>
                  <div className="flex justify-between items-start mb-2">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="text-xs font-bold text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/80 px-2 py-0.5 rounded-md border border-blue-200 dark:border-blue-800 font-mono">
                        {empId}
                      </span>
                      <span className="text-xs text-slate-500 dark:text-slate-400 font-medium">
                        {fac.designation}
                      </span>
                    </div>

                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleOpenEditModal(fac);
                      }}
                      title="Quick Edit Profile"
                      aria-label={`Edit ${fac.name}`}
                      className="opacity-0 group-hover:opacity-100 p-1 rounded-md text-slate-400 hover:text-blue-600 hover:bg-blue-50 dark:hover:bg-blue-950/50 transition-all cursor-pointer"
                    >
                      <Edit className="w-3 h-3" />
                    </button>
                  </div>

                  <div className="flex items-center gap-2.5 mb-2">
                    <div className="w-8 h-8 rounded-lg bg-gradient-to-tr from-blue-600 to-indigo-600 text-white font-bold text-xs flex items-center justify-center shadow-xs shrink-0">
                      {fac.name.slice(0, 2).toUpperCase()}
                    </div>
                    <div className="min-w-0">
                      <h3 className="font-bold text-slate-900 dark:text-white text-xs sm:text-sm group-hover:text-blue-600 dark:group-hover:text-blue-400 transition-colors truncate">
                        {fac.name}
                      </h3>
                      <p className="text-xs text-slate-500 dark:text-slate-400 truncate">
                        {fac.email || "Department of ACSE"}
                      </p>
                    </div>
                  </div>

                  <div className="mt-2.5 space-y-1">
                    <div className="flex justify-between text-xs font-semibold">
                      <span className="text-slate-500 dark:text-slate-400">Weekly Workload</span>
                      <span className={isOverloaded ? "text-red-600 dark:text-red-400 font-bold" : isNearCap ? "text-amber-600 dark:text-amber-400 font-bold" : "text-slate-800 dark:text-slate-200 font-medium"}>
                        {curHours} / {maxHours}h ({loadPercentage}%)
                      </span>
                    </div>

                    <div className="w-full h-1.5 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden border border-slate-200/70 dark:border-slate-700/70">
                      <div
                        className={`h-full rounded-full transition-all duration-300 ${
                          isOverloaded ? "bg-red-500" : isNearCap ? "bg-amber-500" : "bg-blue-600"
                        }`}
                        style={{ width: `${Math.min(loadPercentage, 100)}%` }}
                      />
                    </div>
                  </div>

                  <div className="mt-2.5 flex flex-wrap gap-1">
                    {coursesList.length === 0 ? (
                      <span className="text-xs text-slate-500 dark:text-slate-400 italic">No subjects assigned</span>
                    ) : (
                      <>
                        {coursesList.slice(0, 4).map((course, cIdx) => (
                          <span key={cIdx} className="text-xs bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 px-2 py-0.5 rounded-md font-semibold border border-slate-200/80 dark:border-slate-700/80">
                            {course}
                          </span>
                        ))}
                        {coursesList.length > 4 && (
                          <span className="text-xs bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 px-1.5 py-0.5 rounded-md font-semibold">
                            +{coursesList.length - 4}
                          </span>
                        )}
                      </>
                    )}
                  </div>
                </div>

                <div className="mt-3 pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-xs text-blue-600 dark:text-blue-400 font-semibold group-hover:translate-x-0.5 transition-transform">
                  <span>Inspect Schedule Dossier</span>
                  <ChevronRight className="w-3.5 h-3.5" />
                </div>
              </div>
            );
          })}
        </div>
      ) : !loadError ? (
        <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-xs overflow-hidden">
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
                  const curHours = getEffectiveHours(fac);
                  const maxHours = fac.max_hours_per_week ?? fac.max_hours ?? 16;
                  const loadPercentage = maxHours > 0 ? Math.round((curHours / maxHours) * 100) : 0;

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
                      className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue-500"
                    >
                      <td className="py-3.5 px-4 font-bold text-slate-900 dark:text-white flex items-center gap-2.5">
                        <div className="w-7 h-7 rounded-lg bg-blue-600 text-white font-semibold text-xs flex items-center justify-center">
                          {fac.name.slice(0, 2).toUpperCase()}
                        </div>
                        <span>{fac.name}</span>
                      </td>
                      <td className="py-3.5 px-4 text-slate-500 dark:text-slate-400 font-mono text-xs">
                        {empId}
                      </td>
                      <td className="py-3.5 px-4">
                        <span className="px-2 py-0.5 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 rounded-md font-bold text-xs border border-blue-200 dark:border-blue-800">
                          {fac.designation}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 font-semibold">
                        {curHours} / {maxHours}h ({loadPercentage}%)
                      </td>
                      <td className="py-3.5 px-4 text-slate-500 dark:text-slate-400">
                        {(fac.subjects_taught && fac.subjects_taught.length > 0)
                          ? fac.subjects_taught.join(", ")
                          : <span className="italic text-slate-500 dark:text-slate-400">—</span>
                        }
                      </td>
                      <td className="py-3.5 px-4 text-right">
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            handleOpenEditModal(fac);
                          }}
                          className="p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg text-slate-500 dark:text-slate-400 hover:text-blue-600"
                          aria-label={`Edit ${fac.name}`}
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
      ) : null}

      {/* Pagination Controller (Eliminates long scrolling and adds side-by-side Next navigation) */}
      {!loading && !loadError && totalPages > 1 && (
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
                        <span className="px-1 text-slate-500 dark:text-slate-400">...</span>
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
      />

    </div>
  );
};
