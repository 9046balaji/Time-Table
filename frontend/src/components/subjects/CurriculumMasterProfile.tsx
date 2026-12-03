"use client";

import React, { useState, useEffect, useMemo } from "react";
import {
  Search,
  Plus,
  Edit,
  Trash2,
  Cpu,
  LayoutGrid,
  List
} from "lucide-react";
import { confirmMasterDeletion } from "@/lib/master-delete-review";
import { formatApiError } from "@/lib/api-errors";
import { Subject } from "@/lib/types";
import { CurriculumDetailModal } from "./CurriculumDetailModal";
import { CurriculumEditModal } from "./CurriculumEditModal";

interface CurriculumMasterProfileProps {
  subjectList: Subject[];
  initialSearch?: string;
  initialSubjectId?: number | null;
  activeVersionId?: number | string;
  activeVersionLabel?: string;
  onAddSubject?: (newSub: Partial<Subject>) => Promise<void>;
  onUpdateSubject?: (id: number, updatedSub: Partial<Subject>) => Promise<void>;
  onDeleteSubject?: (id: number) => Promise<void>;
}

const getSubjectTypeLabel = (subject: Subject): string => {
  const types: string[] = [];
  const slotType = subject.slot_type?.toUpperCase();
  const isPractical = subject.is_lab || slotType === "P" || (subject.lab_hours || 0) > 0;

  if ((subject.lecture_hours || 0) > 0 || slotType === "L") types.push("Lecture");
  if ((subject.tutorial_hours || 0) > 0 || slotType === "T") types.push("Tutorial");
  if (isPractical) types.push("Practical Lab");
  if (types.length > 0) return types.join(" + ");

  const specialTypes: Record<string, string> = {
    LIBRARY: "Library",
    IIC: "IIC",
    SL_EL: "Self Learning / Experiential Learning",
    OE: "Open Elective",
    CRT: "CRT",
    IDP: "IDP",
    M_H: "Minors & Honors",
  };
  return specialTypes[slotType || ""] || slotType?.replaceAll("_", " ") || "Type not recorded";
};

export const CurriculumMasterProfile: React.FC<CurriculumMasterProfileProps> = ({
  subjectList,
  initialSearch = "",
  initialSubjectId = null,
  activeVersionId,
  activeVersionLabel,
  onAddSubject,
  onUpdateSubject,
  onDeleteSubject
}) => {
  const [searchQuery, setSearchQuery] = useState(initialSearch || "");
  const [viewMode, setViewMode] = useState<"grid" | "table">("table");
  const manuallySelectedViewMode = React.useRef(false);
  const [quickFilter, setQuickFilter] = useState<"ALL" | "LEC" | "LAB" | "GPU">("ALL");
  const [sortBy, setSortBy] = useState<"CODE_ASC" | "CODE_DESC" | "NAME_ASC" | "NAME_DESC" | "HOURS_DESC" | "HOURS_ASC">("CODE_ASC");

  useEffect(() => {
    const applyResponsiveDefault = () => {
      if (!manuallySelectedViewMode.current) {
        setViewMode(window.innerWidth <= 1023 ? "grid" : "table");
      }
    };

    applyResponsiveDefault();
    window.addEventListener("resize", applyResponsiveDefault);
    return () => window.removeEventListener("resize", applyResponsiveDefault);
  }, []);

  const selectViewMode = (mode: "grid" | "table") => {
    manuallySelectedViewMode.current = true;
    setViewMode(mode);
  };

  useEffect(() => {
    if (initialSearch) {
      setSearchQuery(initialSearch);
    }
  }, [initialSearch]);

  // Selected Subject for Centered Master Dossier Modal
  const [selectedSubject, setSelectedSubject] = useState<Subject | null>(null);
  const appliedInitialSubjectId = React.useRef<number | null>(null);
  useEffect(() => {
    if (initialSubjectId == null || appliedInitialSubjectId.current === initialSubjectId) return;
    const targetSubject = subjectList.find((subject) => subject.id === initialSubjectId);
    if (targetSubject) {
      setSelectedSubject(targetSubject);
      appliedInitialSubjectId.current = initialSubjectId;
    }
  }, [initialSubjectId, subjectList]);

  // Edit Modal State
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingSubject, setEditingSubject] = useState<Partial<Subject> | null>(null);
  const [tableActionError, setTableActionError] = useState<string | null>(null);

  // Filtered & Sorted Subjects
  const filteredSubjects = useMemo(() => {
    const compareCodes = (c1: string, c2: string) => c1.localeCompare(c2, undefined, { numeric: true });

    return subjectList
      .filter((sub) => {
        if (searchQuery) {
          const q = searchQuery.toLowerCase();
          const matchCode = (sub.code || "").toLowerCase().includes(q);
          const matchName = (sub.full_name || sub.name || "").toLowerCase().includes(q);

          const matchHours = String(sub.lecture_hours + sub.tutorial_hours + sub.lab_hours).includes(q);
          const matchSlotType = (sub.slot_type || "").toLowerCase().includes(q);

          if (!matchCode && !matchName && !matchHours && !matchSlotType) return false;
        }

        const isLab = sub.is_lab || sub.slot_type === "P" || (sub.lab_hours || 0) > 0;
        const hasLecture = sub.slot_type === "L" || (sub.lecture_hours || 0) > 0;
        const isGpu = sub.gpu_required;

        if (quickFilter === "LEC" && !hasLecture) return false;
        if (quickFilter === "LAB" && !isLab) return false;
        if (quickFilter === "GPU" && !isGpu) return false;

        return true;
      })
      .sort((a, b) => {
        const nameA = a.full_name || a.name || a.code || "";
        const nameB = b.full_name || b.name || b.code || "";

        if (sortBy === "NAME_ASC") {
          const diff = nameA.localeCompare(nameB);
          return diff !== 0 ? diff : compareCodes(a.code || "", b.code || "");
        }
        if (sortBy === "NAME_DESC") {
          const diff = nameB.localeCompare(nameA);
          return diff !== 0 ? diff : compareCodes(a.code || "", b.code || "");
        }
        if (sortBy === "CODE_DESC") {
          return compareCodes(b.code || "", a.code || "");
        }
        if (sortBy === "HOURS_DESC") {
          const hA = (a.lecture_hours || 0) + (a.tutorial_hours || 0) + (a.lab_hours || 0);
          const hB = (b.lecture_hours || 0) + (b.tutorial_hours || 0) + (b.lab_hours || 0);
          const diff = hB - hA;
          return diff !== 0 ? diff : compareCodes(a.code || "", b.code || "");
        }
        if (sortBy === "HOURS_ASC") {
          const hA = (a.lecture_hours || 0) + (a.tutorial_hours || 0) + (a.lab_hours || 0);
          const hB = (b.lecture_hours || 0) + (b.tutorial_hours || 0) + (b.lab_hours || 0);
          const diff = hA - hB;
          return diff !== 0 ? diff : compareCodes(a.code || "", b.code || "");
        }
        return compareCodes(a.code || "", b.code || "");
      });
  }, [subjectList, searchQuery, quickFilter, sortBy]);

  // Pagination
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 12;

  // Reset page when search, filter, or sort changes
  useEffect(() => {
    setCurrentPage(1);
  }, [searchQuery, quickFilter, sortBy, viewMode]);

  const paginatedSubjects = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return filteredSubjects.slice(start, start + itemsPerPage);
  }, [filteredSubjects, currentPage, itemsPerPage]);

  const totalPages = Math.ceil(filteredSubjects.length / itemsPerPage) || 1;

  useEffect(() => {
    setCurrentPage((page) => Math.min(page, totalPages));
  }, [totalPages]);

  // Navigation inside Modal (Prev / Next Course)
  const currentModalIndex = useMemo(() => {
    if (!selectedSubject) return -1;
    return filteredSubjects.findIndex((s) => s.id === selectedSubject.id || s.code === selectedSubject.code);
  }, [selectedSubject, filteredSubjects]);

  const handlePrevModalSubject = () => {
    if (currentModalIndex > 0) {
      setSelectedSubject(filteredSubjects[currentModalIndex - 1]);
    }
  };

  const handleNextModalSubject = () => {
    if (currentModalIndex < filteredSubjects.length - 1) {
      setSelectedSubject(filteredSubjects[currentModalIndex + 1]);
    }
  };

  const handleOpenAddModal = () => {
    setEditingSubject(null);
    setShowEditModal(true);
  };

  const handleOpenEditModal = (sub: Subject) => {
    setEditingSubject(sub);
    setShowEditModal(true);
  };

  const handleSaveForm = async (payload: Partial<Subject>) => {
    if (editingSubject && editingSubject.id && onUpdateSubject) {
      await onUpdateSubject(editingSubject.id, payload);
    } else if (onAddSubject) {
      await onAddSubject(payload);
    }
    setShowEditModal(false);
    setEditingSubject(null);
  };

  const handleDeleteCurrentSubject = async (id: number) => {
    if (onDeleteSubject) {
      await onDeleteSubject(id);
      setShowEditModal(false);
      setEditingSubject(null);
      if (selectedSubject?.id === id) {
        setSelectedSubject(null);
      }
    }
  };

  const handleDeleteTableSubject = async (sub: Subject) => {
    if (!sub.id || !onDeleteSubject) return;
    setTableActionError(null);
    try {
      if (!await confirmMasterDeletion("subjects", sub.id, `course ${sub.code}`)) return;
      await onDeleteSubject(sub.id);
      if (selectedSubject?.id === sub.id) {
        setSelectedSubject(null);
      }
    } catch (error: unknown) {
      setTableActionError(formatApiError(error, `Unable to delete course ${sub.code}.`));
    }
  };

  return (
    <div className="space-y-3.5">
      {tableActionError && (
        <div role="alert" className="flex items-center justify-between gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-semibold text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
          <span>{tableActionError}</span>
          <button type="button" onClick={() => setTableActionError(null)} className="underline">Dismiss</button>
        </div>
      )}
      {/* HEADER ACTION & SEARCH TOOLBAR */}
      <div className="bg-white dark:bg-[#0f1011] p-3.5 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="relative w-full sm:flex-1 sm:max-w-sm">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-[#64748d] dark:text-[#8a8f98]" aria-hidden="true" />
            <input
              type="text"
              aria-label="Search courses"
              placeholder="Search course code, full title…"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full h-9 pl-8 pr-3 bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] rounded-lg text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] text-[#0d253d] dark:text-[#f7f8f8] placeholder:text-[#64748d] dark:placeholder:text-[#8a8f98]"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
            <select
              aria-label="Sort courses"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
              className="h-9 px-2.5 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer"
            >
              <option value="CODE_ASC">Sort: Code A–Z</option>
              <option value="CODE_DESC">Sort: Code Z–A</option>
              <option value="NAME_ASC">Sort: Title A–Z</option>
              <option value="NAME_DESC">Sort: Title Z–A</option>
              <option value="HOURS_DESC">Sort: Weekly periods ↓</option>
              <option value="HOURS_ASC">Sort: Weekly periods ↑</option>
            </select>

            <div className="flex h-9 items-center bg-[#f6f9fc] dark:bg-[#141516] p-0.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a]">
              <button
                type="button"
                onClick={() => selectViewMode("grid")}
                title="Grid View"
                aria-label="Show courses as cards"
                aria-pressed={viewMode === "grid"}
                className={`p-1.5 rounded-md transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                  viewMode === "grid"
                    ? "bg-white dark:bg-[#0f1011] text-[#533afd] dark:text-indigo-300 shadow-sm font-bold"
                    : "text-[#64748d] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8]"
                }`}
              >
                <LayoutGrid className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => selectViewMode("table")}
                title="Table View"
                aria-label="Show courses as a table"
                aria-pressed={viewMode === "table"}
                className={`p-1.5 rounded-md transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                  viewMode === "table"
                    ? "bg-white dark:bg-[#0f1011] text-[#533afd] dark:text-indigo-300 shadow-sm font-bold"
                    : "text-[#64748d] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8]"
                }`}
              >
                <List className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            </div>

            <button
              onClick={handleOpenAddModal}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#533afd] hover:bg-[#442be0] px-3.5 text-xs font-semibold text-white transition-colors motion-reduce:transition-none whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2"
            >
              <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Course
            </button>
          </div>
        </div>

        {/* Quick Category Filters */}
        <div className="flex flex-wrap items-center gap-1.5 border-t border-[#e3e8ee] dark:border-[#23252a] pt-2.5">
          <button
            type="button"
            onClick={() => { setQuickFilter("ALL"); setCurrentPage(1); }}
            aria-pressed={quickFilter === "ALL"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "ALL"
                ? "bg-[#0d253d] dark:bg-[#f7f8f8] text-white dark:text-[#0d253d] shadow-sm"
                : "bg-[#f6f9fc] dark:bg-[#141516] text-[#64748d] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            All ({subjectList.length})
          </button>
          <button
            type="button"
            onClick={() => { setQuickFilter("LEC"); setCurrentPage(1); }}
            aria-pressed={quickFilter === "LEC"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "LEC"
                ? "bg-[#533afd] text-white shadow-sm"
                : "bg-[#f6f9fc] dark:bg-[#141516] text-[#64748d] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            Theory Lectures
          </button>
          <button
            type="button"
            onClick={() => { setQuickFilter("LAB"); setCurrentPage(1); }}
            aria-pressed={quickFilter === "LAB"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "LAB"
                ? "bg-[#533afd] text-white shadow-sm"
                : "bg-[#f6f9fc] dark:bg-[#141516] text-[#64748d] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            Practical Labs
          </button>
          <button
            type="button"
            onClick={() => { setQuickFilter("GPU"); setCurrentPage(1); }}
            aria-pressed={quickFilter === "GPU"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "GPU"
                ? "bg-amber-600 text-white shadow-sm"
                : "bg-amber-50 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800/70"
            }`}
          >
            <Cpu className="w-3 h-3 inline mr-1" aria-hidden="true" /> GPU AI/ML
          </button>
        </div>
      </div>

      {/* 3. CONTENT AREA: GRID CARDS OR DATA MATRIX TABLE */}
      {viewMode === "grid" ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
          {paginatedSubjects.map((sub) => {
            const totalHours = (sub.lecture_hours || 0) + (sub.tutorial_hours || 0) + (sub.lab_hours || 0);

            return (
              <div
                key={sub.id || sub.code}
                role="button"
                tabIndex={0}
                aria-label={`Inspect course ${sub.code}: ${sub.full_name || sub.name}`}
                onClick={() => setSelectedSubject(sub)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    setSelectedSubject(sub);
                  }
                }}
                className="group bg-white dark:bg-[#0f1011] p-4 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] hover:border-[#533afd]/60 dark:hover:border-indigo-400/60 hover:shadow-md transition-[border-color,box-shadow] duration-200 motion-reduce:transition-none cursor-pointer relative flex flex-col justify-between min-h-[190px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2"
              >
                <div>
                  {/* Header Tag */}
                  <div className="flex justify-between items-start mb-2">
                    <span className="text-xs font-semibold text-[#533afd] dark:text-indigo-300 bg-indigo-50/70 dark:bg-indigo-950/60 px-2.5 py-0.5 rounded-lg border border-indigo-200/80 dark:border-indigo-800/70 font-mono">
                      {sub.code}
                    </span>

                    {sub.gpu_required ? (
                      <span className="inline-flex items-center gap-1 text-xs font-bold text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 rounded-md border border-amber-200 dark:border-amber-800">
                        <Cpu className="w-3 h-3 text-amber-600" aria-hidden="true" /> GPU Required
                      </span>
                    ) : (
                      <span className="text-xs font-semibold text-[#64748d] dark:text-[#8a8f98]">
                        {getSubjectTypeLabel(sub)}
                      </span>
                    )}
                  </div>

                  <h3 className="font-semibold text-[#0d253d] dark:text-[#f7f8f8] text-base group-hover:text-[#533afd] dark:group-hover:text-indigo-300 transition-colors motion-reduce:transition-none">
                    {sub.full_name || sub.name}
                  </h3>

                  {/* Credit Breakdown Bar */}
                  <div className="mt-4 flex items-center gap-2 text-xs font-bold flex-wrap">
                    <span className="px-2 py-1 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 rounded-lg border border-blue-200 dark:border-blue-800">
                      L: {sub.lecture_hours || 0}h
                    </span>
                    <span className="px-2 py-1 bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 rounded-lg border border-emerald-200 dark:border-emerald-800">
                      T: {sub.tutorial_hours || 0}h
                    </span>
                    <span className="px-2 py-1 bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 rounded-lg border border-purple-200 dark:border-purple-800">
                      P: {sub.lab_hours || 0}h
                    </span>
                    <span className="text-slate-500 dark:text-slate-400 text-xs ml-auto">
                      Total {totalHours} hrs/wk
                    </span>
                  </div>
                </div>

                {/* Action Hint */}
                <div className="mt-5 pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-xs text-purple-600 dark:text-purple-400 font-bold group-hover:translate-x-0.5 transition-transform">
                  <span>Inspect Syllabus & Policies</span>
                  <span>→</span>
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-2xl shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#f6f9fc] dark:bg-[#141516] border-b border-[#e3e8ee] dark:border-[#23252a] text-[#64748d] dark:text-[#8a8f98] uppercase text-xs font-bold tracking-wider">
                <tr>
                  <th className="py-3.5 px-4">Course Code</th>
                  <th className="py-3.5 px-4">Course Full Name</th>
                  <th className="py-3.5 px-4">Type</th>
                  <th className="py-3.5 px-4">L-T-P Hours</th>
                  <th className="py-3.5 px-4">Hardware Req</th>
                  <th className="py-3.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-200 font-medium">
                {paginatedSubjects.map((sub) => {
                  const isLab = sub.is_lab || sub.slot_type === "P" || (sub.lab_hours || 0) > 0;
                  return (
                    <tr
                      key={sub.id || sub.code}
                      tabIndex={0}
                      aria-label={`Inspect course ${sub.code}`}
                      onClick={() => setSelectedSubject(sub)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault();
                          setSelectedSubject(sub);
                        }
                      }}
                      className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-purple-500"
                    >
                      <td className="py-3.5 px-4 font-bold text-slate-900 dark:text-white">
                        <span className="bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 px-2 py-1 rounded-lg border border-purple-200 dark:border-purple-800 font-mono">
                          {sub.code}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 font-bold text-slate-900 dark:text-white">
                        {sub.full_name || sub.name}
                      </td>
                      <td className="py-3.5 px-4">
                        <span className={`px-2 py-0.5 rounded-full text-xs font-bold ${
                          isLab ? 'bg-purple-50 dark:bg-purple-950 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800' : 'bg-blue-50 dark:bg-blue-950 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800'
                        }`}>
                          {getSubjectTypeLabel(sub)}
                        </span>
                      </td>
                      <td className="py-3.5 px-4">
                        <span className="font-mono text-xs font-bold text-slate-800 dark:text-slate-200">
                          {sub.lecture_hours || 0}-{sub.tutorial_hours || 0}-{sub.lab_hours || 0}
                        </span>
                        <span className="text-slate-500 dark:text-slate-400 text-xs ml-1.5 font-medium">
                          ({(sub.lecture_hours || 0) + (sub.tutorial_hours || 0) + (sub.lab_hours || 0)}h/wk)
                        </span>
                      </td>
                      <td className="py-3.5 px-4">
                        {sub.gpu_required ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-bold bg-amber-50 dark:bg-amber-950 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                            <Cpu className="w-3 h-3 text-amber-600" /> GPU Required
                          </span>
                        ) : (
                          <span className="text-slate-500 dark:text-slate-400 text-xs">Standard Venue</span>
                        )}
                      </td>
                      <td className="py-3.5 px-4 text-right">
                        <div className="flex items-center justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
                          <button
                            type="button"
                            onClick={() => handleOpenEditModal(sub)}
                            className="p-2 text-[#64748d] dark:text-[#8a8f98] hover:text-[#533afd] dark:hover:text-indigo-300 hover:bg-[#f6f9fc] dark:hover:bg-[#18191a] rounded-lg transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                            aria-label={`Edit course ${sub.code}`}
                            title="Edit Course"
                          >
                            <Edit className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                          {onDeleteSubject && (
                            <button
                              type="button"
                              onClick={() => void handleDeleteTableSubject(sub)}
                              className="p-2 text-[#64748d] dark:text-[#8a8f98] hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/40 rounded-lg transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                              aria-label={`Delete course ${sub.code}`}
                              title="Delete Course"
                            >
                              <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Pagination Controls */}
      {totalPages > 1 && (
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 bg-white dark:bg-[#0f1011] p-4 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-sm text-xs font-medium">
          <span className="text-[#64748d] dark:text-[#8a8f98] tabular-nums">
            Showing <strong>{(currentPage - 1) * itemsPerPage + 1}</strong> to <strong>{Math.min(currentPage * itemsPerPage, filteredSubjects.length)}</strong> of <strong>{filteredSubjects.length}</strong> curriculum courses
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={currentPage === 1}
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              className="px-3 py-1.5 rounded-xl bg-[#f6f9fc] dark:bg-[#141516] text-[#0d253d] dark:text-[#f7f8f8] border border-[#e3e8ee] dark:border-[#23252a] disabled:opacity-40 font-bold hover:bg-[#eef2f7] dark:hover:bg-[#18191a] transition-colors motion-reduce:transition-none cursor-pointer flex items-center gap-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
            >
              ← <span>Prev</span>
            </button>

            <div className="flex items-center gap-1">
              {Array.from({ length: totalPages }, (_, i) => i + 1)
                .filter((page) => page === 1 || page === totalPages || Math.abs(page - currentPage) <= 2)
                .map((page, idx, arr) => {
                  const prev = arr[idx - 1];
                  return (
                    <React.Fragment key={page}>
                      {prev && page - prev > 1 && (
                        <span className="px-1 text-[#64748d] dark:text-[#8a8f98]">…</span>
                      )}
                      <button
                        type="button"
                        onClick={() => setCurrentPage(page)}
                        className={`w-8 h-8 rounded-xl font-bold text-xs tabular-nums transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                          currentPage === page
                            ? "bg-[#533afd] text-white shadow-sm"
                            : "bg-[#f6f9fc] dark:bg-[#141516] text-[#64748d] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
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
              <span>Next</span> →
            </button>
          </div>
        </div>
      )}

      {/* 4. EXECUTIVE CENTERED COURSE MASTER DOSSIER MODAL */}
      <CurriculumDetailModal
        selectedSubject={selectedSubject}
        activeVersionLabel={activeVersionLabel}
        currentModalIndex={currentModalIndex}
        totalSubjects={filteredSubjects.length}
        onPrevSubject={handlePrevModalSubject}
        onNextSubject={handleNextModalSubject}
        onClose={() => setSelectedSubject(null)}
        onOpenEdit={(sub) => {
          setSelectedSubject(null);
          handleOpenEditModal(sub);
        }}
      />

      {/* 5. ULTRA-PREMIUM ADD / EDIT COURSE MODAL */}
      <CurriculumEditModal
        isOpen={showEditModal}
        editingSubject={editingSubject}
        onClose={() => {
          setShowEditModal(false);
          setEditingSubject(null);
        }}
        onSave={handleSaveForm}
        onDelete={handleDeleteCurrentSubject}
      />
    </div>
  );
};
