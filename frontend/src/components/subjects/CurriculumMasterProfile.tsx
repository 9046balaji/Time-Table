"use client";

import React, { useState, useEffect, useMemo } from "react";
import {
  BookOpen,
  Search,
  Plus,
  Edit,
  Trash2,
  X,
  Cpu,
  Clock,
  Zap,
  Award,
  Bookmark,
  CheckCircle2,
  LayoutGrid,
  List,
  ChevronLeft,
  ChevronRight,
  Copy,
  Check,
  Shield,
  Layers,
  Sparkles,
  Sliders,
  Info,
  Hash,
  SlidersHorizontal,
  Tag
} from "lucide-react";
import { Subject } from "@/lib/types";

interface CurriculumMasterProfileProps {
  subjectList: Subject[];
  initialSearch?: string;
  onAddSubject?: (newSub: Partial<Subject>) => void;
  onUpdateSubject?: (id: number, updatedSub: Partial<Subject>) => void;
  onDeleteSubject?: (id: number) => void;
}

export const CurriculumMasterProfile: React.FC<CurriculumMasterProfileProps> = ({
  subjectList,
  initialSearch = "",
  onAddSubject,
  onUpdateSubject,
  onDeleteSubject
}) => {
  const [searchQuery, setSearchQuery] = useState(initialSearch || "");
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [quickFilter, setQuickFilter] = useState<"ALL" | "LEC" | "LAB" | "GPU">("ALL");

  useEffect(() => {
    if (initialSearch) {
      setSearchQuery(initialSearch);
    }
  }, [initialSearch]);

  // Selected Subject for Centered Master Dossier Modal
  const [selectedSubject, setSelectedSubject] = useState<Subject | null>(null);
  const [modalTab, setModalTab] = useState<"credits" | "solver" | "venues">("credits");
  const [copiedSummary, setCopiedSummary] = useState(false);

  // Edit Modal State
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingSubject, setEditingSubject] = useState<Partial<Subject> | null>(null);

  const [formData, setFormData] = useState({
    code: "",
    full_name: "",
    year_level: "II Year",
    branch: "CSE (AIML)",
    lecture_hours: 3,
    tutorial_hours: 0,
    lab_hours: 0,
    slot_type: "L",
    requires_consecutive: 2,
    gpu_required: false
  });

  // Filtered Subjects
  const filteredSubjects = useMemo(() => {
    return subjectList.filter((sub) => {
      if (searchQuery) {
        const q = searchQuery.toLowerCase();
        const matchCode = sub.code.toLowerCase().includes(q);
        const matchName = (sub.full_name || (sub as any).name || "").toLowerCase().includes(q);
        if (!matchCode && !matchName) return false;
      }

      const isLab = sub.is_lab || sub.slot_type === "P" || (sub.lab_hours || 0) > 0;
      const isGpu = sub.gpu_required;

      if (quickFilter === "LEC" && isLab) return false;
      if (quickFilter === "LAB" && !isLab) return false;
      if (quickFilter === "GPU" && !isGpu) return false;

      return true;
    });
  }, [subjectList, searchQuery, quickFilter]);

  // Executive KPI Stats
  const kpiStats = useMemo(() => {
    const totalCourses = subjectList.length;
    const totalHours = subjectList.reduce((acc, s) => acc + (s.lecture_hours || 0) + (s.tutorial_hours || 0) + (s.lab_hours || 0), 0);
    const labCourses = subjectList.filter(s => s.is_lab || s.slot_type === 'P' || (s.lab_hours || 0) > 0).length;
    const gpuCourses = subjectList.filter(s => s.gpu_required).length;
    const lecCourses = totalCourses - labCourses;
    return { totalCourses, totalHours, labCourses, gpuCourses, lecCourses };
  }, [subjectList]);

  // Pagination
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = viewMode === "grid" ? 9 : 12;

  const paginatedSubjects = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return filteredSubjects.slice(start, start + itemsPerPage);
  }, [filteredSubjects, currentPage, itemsPerPage]);

  const totalPages = Math.ceil(filteredSubjects.length / itemsPerPage) || 1;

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
    setFormData({
      code: "",
      full_name: "",
      year_level: "II Year",
      branch: "CSE (AIML)",
      lecture_hours: 3,
      tutorial_hours: 0,
      lab_hours: 0,
      slot_type: "L",
      requires_consecutive: 2,
      gpu_required: false
    });
    setShowEditModal(true);
  };

  const handleOpenEditModal = (sub: Subject) => {
    setEditingSubject(sub);
    setFormData({
      code: sub.code || "",
      full_name: sub.full_name || (sub as any).name || "",
      year_level: String(sub.year_level || "II Year"),
      branch: sub.branch || "CSE (AIML)",
      lecture_hours: sub.lecture_hours ?? 3,
      tutorial_hours: sub.tutorial_hours ?? 0,
      lab_hours: sub.lab_hours ?? 0,
      slot_type: sub.slot_type || (sub.is_lab ? "P" : "L"),
      requires_consecutive: sub.requires_consecutive ?? 2,
      gpu_required: sub.gpu_required ?? false
    });
    setShowEditModal(true);
  };

  const handleSaveForm = (e: React.FormEvent) => {
    e.preventDefault();
    const isLab = formData.slot_type === "P" || formData.lab_hours > 0;
    const payload: Partial<Subject> = {
      code: formData.code,
      full_name: formData.full_name,
      lecture_hours: Number(formData.lecture_hours),
      tutorial_hours: Number(formData.tutorial_hours),
      lab_hours: Number(formData.lab_hours),
      slot_type: formData.slot_type,
      is_lab: isLab,
      requires_consecutive: Number(formData.requires_consecutive),
      gpu_required: formData.gpu_required
    };

    if (editingSubject && editingSubject.id && onUpdateSubject) {
      onUpdateSubject(editingSubject.id, payload);
    } else if (onAddSubject) {
      onAddSubject(payload);
    }
    setShowEditModal(false);
  };

  const handleSelectSlotType = (type: "L" | "P" | "T" | "T&P") => {
    setFormData((prev) => {
      let lec = prev.lecture_hours;
      let tut = prev.tutorial_hours;
      let lab = prev.lab_hours;
      let gpu = prev.gpu_required;
      let consecutive = prev.requires_consecutive;

      if (type === "L") {
        lec = lec || 3;
        lab = 0;
        tut = 0;
      } else if (type === "P") {
        lab = lab || 3;
        consecutive = 3;
      } else if (type === "T") {
        tut = tut || 1;
        lab = 0;
      } else if (type === "T&P") {
        tut = tut || 1;
        lab = lab || 2;
        consecutive = 2;
      }

      return {
        ...prev,
        slot_type: type,
        lecture_hours: lec,
        tutorial_hours: tut,
        lab_hours: lab,
        gpu_required: gpu,
        requires_consecutive: consecutive
      };
    });
  };

  const handleDeleteCurrentSubject = () => {
    if (!editingSubject || !editingSubject.id || !onDeleteSubject) return;
    const confirmDelete = window.confirm(
      `Are you sure you want to permanently delete course "${editingSubject.code}: ${editingSubject.full_name || (editingSubject as any).name}"?`
    );
    if (confirmDelete) {
      onDeleteSubject(editingSubject.id);
      setShowEditModal(false);
      setEditingSubject(null);
      if (selectedSubject?.id === editingSubject.id) {
        setSelectedSubject(null);
      }
    }
  };

  const handleCopySummary = () => {
    if (!selectedSubject) return;
    const text = `VFSTR ACSE Course Curriculum Specs - ${selectedSubject.code}: ${selectedSubject.full_name || (selectedSubject as any).name}\n` +
      `Lecture: ${selectedSubject.lecture_hours || 0}h | Tutorial: ${selectedSubject.tutorial_hours || 0}h | Practical: ${selectedSubject.lab_hours || 0}h\n` +
      `Slot Type: ${selectedSubject.slot_type} | Consecutive: ${selectedSubject.requires_consecutive || 2} periods | GPU: ${selectedSubject.gpu_required ? 'Yes' : 'No'}`;
    navigator.clipboard.writeText(text);
    setCopiedSummary(true);
    setTimeout(() => setCopiedSummary(false), 2000);
  };

  return (
    <div className="space-y-6">
      {/* 1. EXECUTIVE HERO KPI BANNER */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
        <div className="bg-gradient-to-br from-purple-950/40 via-slate-900 to-slate-900 border border-purple-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-purple-400">Total Courses</span>
            <div className="w-8 h-8 rounded-xl bg-purple-500/10 text-purple-400 flex items-center justify-center">
              <BookOpen className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">{kpiStats.totalCourses}</span>
            <span className="text-xs text-slate-400 font-medium">registered</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">
            {kpiStats.lecCourses} Lecture Modules • {kpiStats.labCourses} Labs
          </p>
        </div>

        <div className="bg-gradient-to-br from-indigo-950/40 via-slate-900 to-slate-900 border border-indigo-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-indigo-400">Contact Hours</span>
            <div className="w-8 h-8 rounded-xl bg-indigo-500/10 text-indigo-400 flex items-center justify-center">
              <Clock className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">{kpiStats.totalHours}</span>
            <span className="text-xs text-indigo-300 font-medium">hrs / week</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">Cumulative departmental workload</p>
        </div>

        <div className="bg-gradient-to-br from-amber-950/40 via-slate-900 to-slate-900 border border-amber-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-amber-400">GPU Labs Required</span>
            <div className="w-8 h-8 rounded-xl bg-amber-500/10 text-amber-400 flex items-center justify-center">
              <Cpu className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">{kpiStats.gpuCourses}</span>
            <span className="text-xs text-amber-300 font-medium">AI/ML Core</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">DL, CV, MLOP, GenAI compute modules</p>
        </div>

        <div className="bg-gradient-to-br from-emerald-950/40 via-slate-900 to-slate-900 border border-emerald-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">Solver HC-08 Policy</span>
            <div className="w-8 h-8 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center">
              <Shield className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-emerald-400">100%</span>
            <span className="text-xs text-slate-400 font-medium">Horizontal Lab Span</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">2–3 continuous periods strictly grouped</p>
        </div>
      </div>

      {/* 2. HEADER ACTION & SEARCH TOOLBAR */}
      <div className="bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm flex flex-col md:flex-row items-center justify-between gap-4">
        <div className="relative w-full md:w-80">
          <Search className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
          <input
            type="text"
            placeholder="Search course code, full title..."
            value={searchQuery}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              setCurrentPage(1);
            }}
            className="w-full pl-10 pr-4 py-2 bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-purple-500/30 text-slate-900 dark:text-white"
          />
        </div>

        {/* Quick Category Filters */}
        <div className="flex items-center gap-1.5 overflow-x-auto w-full md:w-auto pb-1 md:pb-0">
          <button
            onClick={() => { setQuickFilter("ALL"); setCurrentPage(1); }}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "ALL"
                ? "bg-slate-900 dark:bg-white text-white dark:text-slate-900 shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            All Courses ({subjectList.length})
          </button>
          <button
            onClick={() => { setQuickFilter("LEC"); setCurrentPage(1); }}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "LEC"
                ? "bg-blue-600 text-white shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Lectures Only
          </button>
          <button
            onClick={() => { setQuickFilter("LAB"); setCurrentPage(1); }}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "LAB"
                ? "bg-purple-600 text-white shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Practical Labs
          </button>
          <button
            onClick={() => { setQuickFilter("GPU"); setCurrentPage(1); }}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "GPU"
                ? "bg-amber-600 text-white shadow-sm"
                : "bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800"
            }`}
          >
            <Cpu className="w-3 h-3 inline mr-1" /> GPU High-Capacity
          </button>
        </div>

        {/* View Toggle & Add Button */}
        <div className="flex items-center gap-2 w-full md:w-auto justify-end">
          <div className="flex bg-slate-100 dark:bg-slate-800 p-1 rounded-xl border border-slate-200 dark:border-slate-700">
            <button
              onClick={() => setViewMode("grid")}
              title="Grid View"
              className={`p-1.5 rounded-lg transition-all ${
                viewMode === "grid"
                  ? "bg-white dark:bg-slate-900 text-purple-600 shadow-sm"
                  : "text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
              }`}
            >
              <LayoutGrid className="w-4 h-4" />
            </button>
            <button
              onClick={() => setViewMode("table")}
              title="Table View"
              className={`p-1.5 rounded-lg transition-all ${
                viewMode === "table"
                  ? "bg-white dark:bg-slate-900 text-purple-600 shadow-sm"
                  : "text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
              }`}
            >
              <List className="w-4 h-4" />
            </button>
          </div>

          <button
            onClick={handleOpenAddModal}
            className="inline-flex items-center gap-1.5 bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-700 hover:to-indigo-700 text-white px-3.5 py-2 rounded-xl font-bold text-xs shadow-sm hover:shadow-md transition-all cursor-pointer"
          >
            <Plus className="w-4 h-4" /> Add Course
          </button>
        </div>
      </div>

      {/* 3. CONTENT AREA: GRID CARDS OR DATA MATRIX TABLE */}
      {viewMode === "grid" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {paginatedSubjects.map((sub) => {
            const isLab = sub.is_lab || sub.slot_type === "P" || (sub.lab_hours || 0) > 0;
            const totalHours = (sub.lecture_hours || 0) + (sub.tutorial_hours || 0) + (sub.lab_hours || 0);

            return (
              <div
                key={sub.id || sub.code}
                onClick={() => setSelectedSubject(sub)}
                className="group bg-white dark:bg-slate-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 hover:border-purple-400 dark:hover:border-purple-500 hover:shadow-lg transition-all cursor-pointer relative flex flex-col justify-between"
              >
                <div>
                  {/* Header Tag */}
                  <div className="flex justify-between items-start mb-2">
                    <span className="text-[11px] font-extrabold text-purple-700 dark:text-purple-300 bg-purple-50 dark:bg-purple-950/80 px-2.5 py-0.5 rounded-lg border border-purple-200 dark:border-purple-800 font-mono">
                      {sub.code}
                    </span>

                    {sub.gpu_required ? (
                      <span className="inline-flex items-center gap-1 text-[11px] font-bold text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 rounded-md border border-amber-200 dark:border-amber-800">
                        <Cpu className="w-3 h-3 text-amber-600" /> GPU Required
                      </span>
                    ) : (
                      <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">
                        {isLab ? "Practical Lab" : "Lecture Subject"}
                      </span>
                    )}
                  </div>

                  <h3 className="font-extrabold text-slate-900 dark:text-white text-base group-hover:text-purple-600 dark:group-hover:text-purple-400 transition-colors">
                    {sub.full_name || (sub as any).name}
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
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/80 border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400 uppercase text-[10px] font-bold tracking-wider">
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
                      onClick={() => setSelectedSubject(sub)}
                      className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors cursor-pointer"
                    >
                      <td className="py-3.5 px-4 font-bold text-slate-900 dark:text-white">
                        <span className="bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 px-2 py-1 rounded-lg border border-purple-200 dark:border-purple-800 font-mono">
                          {sub.code}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 font-bold text-slate-900 dark:text-white">
                        {sub.full_name || (sub as any).name}
                      </td>
                      <td className="py-3.5 px-4">
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          isLab ? 'bg-purple-50 dark:bg-purple-950 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800' : 'bg-blue-50 dark:bg-blue-950 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800'
                        }`}>
                          {isLab ? 'Practical Lab' : 'Lecture'}
                        </span>
                      </td>
                      <td className="py-3.5 px-4">
                        <span className="font-mono text-xs font-bold text-slate-800 dark:text-slate-200">
                          {sub.lecture_hours || 0}-{sub.tutorial_hours || 0}-{sub.lab_hours || 0}
                        </span>
                        <span className="text-slate-400 text-[10px] ml-1.5 font-medium">
                          ({(sub.lecture_hours || 0) + (sub.tutorial_hours || 0) + (sub.lab_hours || 0)}h/wk)
                        </span>
                      </td>
                      <td className="py-3.5 px-4">
                        {sub.gpu_required ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-50 dark:bg-amber-950 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                            <Cpu className="w-3 h-3 text-amber-600" /> GPU Required
                          </span>
                        ) : (
                          <span className="text-slate-400 text-[11px]">Standard Venue</span>
                        )}
                      </td>
                      <td className="py-3.5 px-4 text-right">
                        <div className="flex items-center justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
                          <button
                            onClick={() => handleOpenEditModal(sub)}
                            className="p-1.5 text-slate-400 hover:text-purple-600 hover:bg-purple-50 dark:hover:bg-purple-950/40 rounded-lg transition-colors cursor-pointer"
                            title="Edit Course"
                          >
                            <Edit className="w-3.5 h-3.5" />
                          </button>
                          {onDeleteSubject && (
                            <button
                              onClick={() => sub.id && onDeleteSubject(sub.id)}
                              className="p-1.5 text-slate-400 hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/40 rounded-lg transition-colors cursor-pointer"
                              title="Delete Course"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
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
        <div className="flex items-center justify-between bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm text-xs font-medium">
          <span className="text-slate-500 dark:text-slate-400">
            Showing {paginatedSubjects.length} of {filteredSubjects.length} active curriculum courses
          </span>
          <div className="flex items-center gap-1.5">
            <button
              disabled={currentPage === 1}
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              className="px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 disabled:opacity-40 font-bold transition-all cursor-pointer"
            >
              Prev
            </button>
            <span className="px-3 font-bold text-slate-800 dark:text-slate-200">
              Page {currentPage} of {totalPages}
            </span>
            <button
              disabled={currentPage === totalPages}
              onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
              className="px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 disabled:opacity-40 font-bold transition-all cursor-pointer"
            >
              Next
            </button>
          </div>
        </div>
      )}

      {/* 4. EXECUTIVE CENTERED COURSE MASTER DOSSIER MODAL */}
      {selectedSubject && (
        <div 
          onClick={() => setSelectedSubject(null)}
          className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200"
        >
          <div 
            onClick={(e) => e.stopPropagation()}
            className="relative w-full max-w-4xl bg-white dark:bg-slate-900 rounded-3xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[90vh] overflow-y-auto"
          >
            {/* Modal Header Bar with Prev/Next Navigator & Prominent Edit Button */}
            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 pb-5 border-b border-slate-200 dark:border-slate-800">
              <div className="flex items-center gap-3.5">
                <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-purple-600 to-indigo-600 flex items-center justify-center text-white font-extrabold text-base shadow-md shadow-purple-500/20 shrink-0">
                  <BookOpen className="w-6 h-6" />
                </div>
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-xs text-purple-600 dark:text-purple-400 font-bold bg-purple-50 dark:bg-purple-950/80 px-2.5 py-0.5 rounded-lg border border-purple-200 dark:border-purple-800 font-mono">
                      COURSE {selectedSubject.code}
                    </span>
                    <span className="text-xs text-slate-500 dark:text-slate-400 font-semibold">
                      {selectedSubject.slot_type === "P" ? "Practical Lab" : selectedSubject.slot_type === "T" ? "Tutorial" : "Lecture Course"}
                    </span>
                  </div>
                  <h2 className="text-xl sm:text-2xl font-black text-slate-900 dark:text-white mt-1">
                    {selectedSubject.full_name || (selectedSubject as any).name}
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    B.Tech ACSE Core & Specialization Curriculum Track
                  </p>
                </div>
              </div>

              {/* Action Buttons in Modal Header */}
              <div className="flex items-center gap-2 w-full sm:w-auto justify-between sm:justify-end">
                {/* Fast Course Switcher */}
                <div className="flex items-center bg-slate-100 dark:bg-slate-800 rounded-xl p-1 border border-slate-200 dark:border-slate-700">
                  <button
                    disabled={currentModalIndex <= 0}
                    onClick={handlePrevModalSubject}
                    className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                    title="Previous Course"
                  >
                    <ChevronLeft className="w-4 h-4" />
                  </button>
                  <span className="px-2 text-[10px] font-bold text-slate-500 dark:text-slate-400">
                    {currentModalIndex + 1}/{filteredSubjects.length}
                  </span>
                  <button
                    disabled={currentModalIndex >= filteredSubjects.length - 1}
                    onClick={handleNextModalSubject}
                    className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                    title="Next Course"
                  >
                    <ChevronRight className="w-4 h-4" />
                  </button>
                </div>

                <button
                  onClick={handleCopySummary}
                  className="p-2.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 rounded-xl text-xs font-bold transition-all cursor-pointer"
                  title="Copy Course Syllabus Specs"
                >
                  {copiedSummary ? <Check className="w-4 h-4 text-purple-500" /> : <Copy className="w-4 h-4" />}
                </button>

                {/* Prominent Edit Profile Button */}
                <button
                  onClick={() => {
                    const sub = selectedSubject;
                    setSelectedSubject(null);
                    handleOpenEditModal(sub);
                  }}
                  className="inline-flex items-center gap-2 bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-700 hover:to-indigo-700 text-white px-4 py-2 rounded-xl font-bold text-xs shadow-md shadow-purple-500/25 hover:shadow-lg transition-all cursor-pointer"
                >
                  <Edit className="w-3.5 h-3.5" /> Edit Course Specs
                </button>

                <button
                  onClick={() => setSelectedSubject(null)}
                  className="p-2 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            {/* Teaching Hours Breakdown (L-T-P) Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
              <div className="p-4 bg-blue-50/60 dark:bg-blue-950/30 rounded-2xl border border-blue-100 dark:border-blue-900/50 text-center">
                <span className="text-[11px] text-blue-700 dark:text-blue-300 font-bold uppercase tracking-wider">Lecture (L)</span>
                <p className="text-2xl font-black text-blue-950 dark:text-blue-100 mt-1">
                  {selectedSubject.lecture_hours || 0} <span className="text-xs font-semibold">Hours</span>
                </p>
                <span className="text-[10px] text-blue-500 block mt-0.5">Theory Concepts & Whiteboard</span>
              </div>

              <div className="p-4 bg-emerald-50/60 dark:bg-emerald-950/30 rounded-2xl border border-emerald-100 dark:border-emerald-900/50 text-center">
                <span className="text-[11px] text-emerald-700 dark:text-emerald-300 font-bold uppercase tracking-wider">Tutorial (T)</span>
                <p className="text-2xl font-black text-emerald-950 dark:text-emerald-100 mt-1">
                  {selectedSubject.tutorial_hours || 0} <span className="text-xs font-semibold">Hours</span>
                </p>
                <span className="text-[10px] text-emerald-500 block mt-0.5">Problem Solving & Quizzes</span>
              </div>

              <div className="p-4 bg-purple-50/60 dark:bg-purple-950/30 rounded-2xl border border-purple-100 dark:border-purple-900/50 text-center">
                <span className="text-[11px] text-purple-700 dark:text-purple-300 font-bold uppercase tracking-wider">Practical (P)</span>
                <p className="text-2xl font-black text-purple-950 dark:text-purple-100 mt-1">
                  {selectedSubject.lab_hours || 0} <span className="text-xs font-semibold">Hours</span>
                </p>
                <span className="text-[10px] text-purple-500 block mt-0.5">Hands-on Lab Experiments</span>
              </div>
            </div>

            {/* Internal Modal Navigation Tabs */}
            <div className="flex border-b border-slate-200 dark:border-slate-800 gap-6 text-xs font-bold">
              <button
                onClick={() => setModalTab("credits")}
                className={`pb-3 transition-colors cursor-pointer ${
                  modalTab === "credits"
                    ? "border-b-2 border-purple-600 text-purple-600 dark:text-purple-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                Curriculum Structure & Credits
              </button>
              <button
                onClick={() => setModalTab("solver")}
                className={`pb-3 transition-colors cursor-pointer ${
                  modalTab === "solver"
                    ? "border-b-2 border-purple-600 text-purple-600 dark:text-purple-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                Solver Rules & Consecutiveness (HC-08)
              </button>
              <button
                onClick={() => setModalTab("venues")}
                className={`pb-3 transition-colors cursor-pointer ${
                  modalTab === "venues"
                    ? "border-b-2 border-purple-600 text-purple-600 dark:text-purple-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                Hardware & Eligible Venues
              </button>
            </div>

            {/* TAB CONTENT 1: CREDITS & STRUCTURE */}
            {modalTab === "credits" && (
              <div className="space-y-4">
                <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
                  <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Total Weekly Contact Load</h4>
                  <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                    <span className="text-slate-500 dark:text-slate-400">Total Weekly Contact Hours:</span>
                    <span className="font-extrabold text-slate-900 dark:text-white">
                      {(selectedSubject.lecture_hours || 0) + (selectedSubject.tutorial_hours || 0) + (selectedSubject.lab_hours || 0)} Contact Hours / Week
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                    <span className="text-slate-500 dark:text-slate-400">Academic Slot Code:</span>
                    <span className="font-bold text-purple-600 dark:text-purple-400 font-mono">
                      {selectedSubject.slot_type || (selectedSubject.is_lab ? "P" : "L")}
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-xs py-1">
                    <span className="text-slate-500 dark:text-slate-400">Academic Department:</span>
                    <span className="font-semibold text-slate-800 dark:text-slate-200">Applied Computer Science & Engineering (ACSE)</span>
                  </div>
                </div>
              </div>
            )}

            {/* TAB CONTENT 2: SOLVER RULES */}
            {modalTab === "solver" && (
              <div className="space-y-3.5">
                <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
                  <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">CP-SAT Solver Scheduling Directives</h4>
                  
                  <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                    <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-04 Subject Frequency:</span>
                    <span className="font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Exact Weekly Hours Enforced
                    </span>
                  </div>

                  <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                    <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-08 Lab Consecutiveness:</span>
                    <span className="font-bold text-purple-600 dark:text-purple-400">
                      {selectedSubject.requires_consecutive || 2} Continuous Periods (Merged Cell)
                    </span>
                  </div>

                  <div className="flex items-center justify-between text-xs py-1">
                    <span className="text-slate-600 dark:text-slate-400 font-semibold">SC-01 Daily Workload Balance:</span>
                    <span className="font-bold text-slate-800 dark:text-slate-200">Max 1 Lab Session Per Section / Day</span>
                  </div>
                </div>
              </div>
            )}

            {/* TAB CONTENT 3: VENUES */}
            {modalTab === "venues" && (
              <div className="space-y-4">
                <div className="p-4 bg-purple-50/60 dark:bg-purple-950/30 rounded-2xl border border-purple-100 dark:border-purple-900/50 flex items-center gap-3">
                  <Cpu className="w-5 h-5 text-purple-600 shrink-0" />
                  <div className="text-xs">
                    <strong className="text-slate-900 dark:text-white block">
                      {selectedSubject.gpu_required ? "Requires High-GPU Computing Cluster" : "Standard Lecture / General Lab Venue"}
                    </strong>
                    <span className="text-slate-500 dark:text-slate-400">
                      {selectedSubject.gpu_required ? "Mapped to AFTF-12, AFTF-13, and AFTF-14 high-throughput nodes." : "Mapped to general classrooms (601-619) or standard labs (604-617)."}
                    </span>
                  </div>
                </div>
              </div>
            )}

            {/* Modal Bottom Actions */}
            <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <span className="text-xs text-slate-400 font-medium">
                Syllabus & credit allocations sync automatically with the scheduling engine.
              </span>
              <div className="flex gap-2">
                <button
                  onClick={() => setSelectedSubject(null)}
                  className="px-5 py-2.5 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
                >
                  Close
                </button>
                <button
                  onClick={() => {
                    const sub = selectedSubject;
                    setSelectedSubject(null);
                    handleOpenEditModal(sub);
                  }}
                  className="px-5 py-2.5 bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-700 hover:to-indigo-700 text-white rounded-xl text-xs font-bold shadow-md cursor-pointer inline-flex items-center gap-2 transition-all"
                >
                  <Edit className="w-3.5 h-3.5" /> Edit Course Specs
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 5. ULTRA-PREMIUM ADD / EDIT COURSE MODAL */}
      {showEditModal && (
        <div 
          onClick={() => setShowEditModal(false)}
          className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200"
        >
          <div 
            onClick={(e) => e.stopPropagation()}
            className="relative w-full max-w-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800/80 rounded-3xl shadow-2xl p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[92vh] overflow-y-auto"
          >
            {/* MODAL HEADER WITH LIVE PREVIEW */}
            <div className="flex items-start justify-between pb-5 border-b border-slate-200 dark:border-slate-800">
              <div className="flex items-center gap-4">
                {/* Dynamic Subject Monogram Avatar */}
                <div className={`w-14 h-14 rounded-2xl flex flex-col items-center justify-center font-black shadow-md border transition-all ${
                  formData.gpu_required
                    ? "bg-gradient-to-br from-purple-600 to-indigo-700 text-white border-purple-400/40 shadow-purple-500/20"
                    : formData.slot_type === "P"
                    ? "bg-gradient-to-br from-indigo-600 to-blue-700 text-white border-indigo-400/40 shadow-indigo-500/20"
                    : formData.slot_type === "T"
                    ? "bg-gradient-to-br from-amber-600 to-orange-700 text-white border-amber-400/40 shadow-amber-500/20"
                    : "bg-gradient-to-br from-blue-600 to-indigo-700 text-white border-blue-400/40 shadow-blue-500/20"
                }`}>
                  <BookOpen className="w-5 h-5 mb-0.5 opacity-90" />
                  <span className="text-xs font-black tracking-tight leading-none truncate max-w-[50px]">
                    {formData.code || "CRS"}
                  </span>
                </div>

                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <h3 className="font-extrabold text-slate-900 dark:text-white text-lg tracking-tight">
                      {editingSubject ? "Edit Course Curriculum" : "Add Master Course"}
                    </h3>
                    {formData.code && (
                      <span className="px-2.5 py-0.5 rounded-full bg-purple-50 dark:bg-purple-950/80 text-purple-700 dark:text-purple-300 font-black text-[11px] border border-purple-200 dark:border-purple-800">
                        {formData.code}
                      </span>
                    )}
                    <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/80 text-blue-700 dark:text-blue-300 font-extrabold text-[10px] border border-blue-200 dark:border-blue-800">
                      Total {Number(formData.lecture_hours || 0) + Number(formData.tutorial_hours || 0) + Number(formData.lab_hours || 0)}h / Wk
                    </span>
                    {formData.gpu_required && (
                      <span className="px-2 py-0.5 rounded-full bg-purple-100 dark:bg-purple-950/80 text-purple-700 dark:text-purple-300 font-extrabold text-[10px] border border-purple-200 dark:border-purple-800 flex items-center gap-1">
                        <Sparkles className="w-3 h-3 text-purple-600" /> GPU Lab Required
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 font-medium">
                    {editingSubject 
                      ? "Update course code, title, and L-T-P lecture credit hours" 
                      : "Register a new core/elective course to the curriculum space"}
                  </p>
                </div>
              </div>

              <button 
                type="button"
                onClick={() => setShowEditModal(false)}
                className="w-8 h-8 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 flex items-center justify-center transition-colors cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* MODAL BODY FORM */}
            <form onSubmit={handleSaveForm} className="space-y-5">

              {/* SECTION 1: COURSE IDENTIFICATION */}
              <div className="space-y-3">
                <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                  <Hash className="w-4 h-4 text-purple-600 dark:text-purple-400" />
                  <span>Course Identification</span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
                  {/* Course Code */}
                  <div className="space-y-1.5 sm:col-span-1">
                    <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                      Course Code <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <Hash className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
                      <input
                        type="text"
                        required
                        placeholder="e.g. DS, AI, WT"
                        value={formData.code}
                        onChange={(e) => setFormData({ ...formData, code: e.target.value.toUpperCase() })}
                        className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-purple-500/30 transition-all uppercase tracking-wider"
                      />
                    </div>
                  </div>

                  {/* Full Course Title */}
                  <div className="space-y-1.5 sm:col-span-2">
                    <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                      Full Course Title <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <BookOpen className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
                      <input
                        type="text"
                        required
                        placeholder="e.g. Data Structures & Algorithms"
                        value={formData.full_name}
                        onChange={(e) => setFormData({ ...formData, full_name: e.target.value })}
                        className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-purple-500/30 transition-all"
                      />
                    </div>
                  </div>
                </div>
              </div>

              {/* SECTION 2: INTERACTIVE SLOT TYPE SELECTION CARDS */}
              <div className="space-y-2.5 pt-1">
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Pedagogy Slot Category & Delivery Type
                </label>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  {[
                    {
                      type: "L",
                      title: "Theory Lecture (L)",
                      desc: "Core Theory Sessions • Standard Classroom",
                      badge: "Lecture"
                    },
                    {
                      type: "P",
                      title: "Practical Lab (P)",
                      desc: "2-3 Consecutive Periods • Computer / GPU Lab",
                      badge: "Lab Block"
                    },
                    {
                      type: "T",
                      title: "Tutorial (T)",
                      desc: "Problem Solving & Discussion • Classroom",
                      badge: "Tutorial"
                    },
                    {
                      type: "T&P",
                      title: "Combined (T&P)",
                      desc: "Integrated Tutorial & Lab Sessions",
                      badge: "Combined"
                    }
                  ].map((item) => {
                    const isSelected = formData.slot_type === item.type;
                    return (
                      <div
                        key={item.type}
                        onClick={() => handleSelectSlotType(item.type as any)}
                        className={`p-3 rounded-2xl border transition-all cursor-pointer flex flex-col justify-between ${
                          isSelected
                            ? "bg-purple-50/90 dark:bg-purple-950/60 border-purple-600 dark:border-purple-500 ring-2 ring-purple-500/20 shadow-sm"
                            : "bg-slate-50/70 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600"
                        }`}
                      >
                        <div className="flex items-start justify-between">
                          <span className="font-extrabold text-xs text-slate-900 dark:text-white">
                            {item.title}
                          </span>
                          <div className={`w-4 h-4 rounded-full flex items-center justify-center shrink-0 ${
                            isSelected ? "bg-purple-600 text-white" : "border border-slate-300 dark:border-slate-600"
                          }`}>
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

              {/* SECTION 3: L-T-P CREDIT DISTRIBUTION INTERACTIVE STEPPERS */}
              <div className="space-y-3 pt-1">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                    <SlidersHorizontal className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
                    <span>L-T-P Teaching Hours Breakdown</span>
                  </div>
                  <span className="font-black text-xs text-purple-600 dark:text-purple-400 bg-purple-50 dark:bg-purple-950/80 px-2.5 py-0.5 rounded-lg border border-purple-200 dark:border-purple-800">
                    {formData.lecture_hours}L + {formData.tutorial_hours}T + {formData.lab_hours}P = {Number(formData.lecture_hours) + Number(formData.tutorial_hours) + Number(formData.lab_hours)} Hours/Wk
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 p-4 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-200 dark:border-slate-700">
                  {/* Lecture (L) Stepper */}
                  <div className="space-y-2">
                    <div className="flex justify-between items-center text-xs">
                      <span className="font-bold text-slate-700 dark:text-slate-300">Lecture (L) Hrs</span>
                      <span className="font-extrabold text-blue-600 dark:text-blue-400">{formData.lecture_hours} h/wk</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setFormData({ ...formData, lecture_hours: Math.max(0, formData.lecture_hours - 1) })}
                        className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                      >
                        -
                      </button>
                      <input
                        type="number"
                        min={0}
                        max={10}
                        value={formData.lecture_hours}
                        onChange={(e) => setFormData({ ...formData, lecture_hours: Number(e.target.value) })}
                        className="flex-1 text-center py-1.5 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg text-xs font-bold text-slate-900 dark:text-white"
                      />
                      <button
                        type="button"
                        onClick={() => setFormData({ ...formData, lecture_hours: Math.min(10, formData.lecture_hours + 1) })}
                        className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                      >
                        +
                      </button>
                    </div>
                  </div>

                  {/* Tutorial (T) Stepper */}
                  <div className="space-y-2">
                    <div className="flex justify-between items-center text-xs">
                      <span className="font-bold text-slate-700 dark:text-slate-300">Tutorial (T) Hrs</span>
                      <span className="font-extrabold text-amber-600 dark:text-amber-400">{formData.tutorial_hours} h/wk</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setFormData({ ...formData, tutorial_hours: Math.max(0, formData.tutorial_hours - 1) })}
                        className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                      >
                        -
                      </button>
                      <input
                        type="number"
                        min={0}
                        max={5}
                        value={formData.tutorial_hours}
                        onChange={(e) => setFormData({ ...formData, tutorial_hours: Number(e.target.value) })}
                        className="flex-1 text-center py-1.5 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg text-xs font-bold text-slate-900 dark:text-white"
                      />
                      <button
                        type="button"
                        onClick={() => setFormData({ ...formData, tutorial_hours: Math.min(5, formData.tutorial_hours + 1) })}
                        className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                      >
                        +
                      </button>
                    </div>
                  </div>

                  {/* Practical (P) Stepper */}
                  <div className="space-y-2">
                    <div className="flex justify-between items-center text-xs">
                      <span className="font-bold text-slate-700 dark:text-slate-300">Practical (P) Hrs</span>
                      <span className="font-extrabold text-indigo-600 dark:text-indigo-400">{formData.lab_hours} h/wk</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setFormData({ ...formData, lab_hours: Math.max(0, formData.lab_hours - 1) })}
                        className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                      >
                        -
                      </button>
                      <input
                        type="number"
                        min={0}
                        max={10}
                        value={formData.lab_hours}
                        onChange={(e) => setFormData({ ...formData, lab_hours: Number(e.target.value) })}
                        className="flex-1 text-center py-1.5 bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg text-xs font-bold text-slate-900 dark:text-white"
                      />
                      <button
                        type="button"
                        onClick={() => setFormData({ ...formData, lab_hours: Math.min(10, formData.lab_hours + 1) })}
                        className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                      >
                        +
                      </button>
                    </div>
                  </div>
                </div>
              </div>

              {/* SECTION 4: GPU ACCELERATION TOGGLE CARD */}
              <div 
                onClick={() => setFormData({ ...formData, gpu_required: !formData.gpu_required })}
                className={`p-4 rounded-2xl border transition-all cursor-pointer flex items-center justify-between ${
                  formData.gpu_required
                    ? "bg-purple-50/90 dark:bg-purple-950/60 border-purple-400 dark:border-purple-600 ring-2 ring-purple-500/20"
                    : "bg-slate-50 dark:bg-slate-800/50 border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600"
                }`}
              >
                <div className="flex items-center gap-3">
                  <div className={`w-9 h-9 rounded-xl flex items-center justify-center ${
                    formData.gpu_required ? "bg-purple-600 text-white" : "bg-slate-200 dark:bg-slate-700 text-slate-500"
                  }`}>
                    <Cpu className="w-5 h-5" />
                  </div>
                  <div>
                    <h4 className="text-xs font-extrabold text-slate-900 dark:text-white">
                      Requires High-Performance GPU Hardware Acceleration
                    </h4>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      Instructs solver to allocate AFTF-12/13/14 GPU nodes for intensive DL/CV/MLOP practicals.
                    </p>
                  </div>
                </div>

                <div className={`w-11 h-6 rounded-full transition-colors relative flex items-center p-0.5 ${
                  formData.gpu_required ? "bg-purple-600" : "bg-slate-300 dark:bg-slate-700"
                }`}>
                  <div className={`w-5 h-5 rounded-full bg-white shadow-md transform transition-transform ${
                    formData.gpu_required ? "translate-x-5" : "translate-x-0"
                  }`} />
                </div>
              </div>

              {/* MODAL FOOTER ACTIONS BAR */}
              <div className="flex items-center justify-between pt-5 border-t border-slate-200 dark:border-slate-800 gap-3">
                {editingSubject && onDeleteSubject ? (
                  <button
                    type="button"
                    onClick={handleDeleteCurrentSubject}
                    className="px-4 py-2.5 bg-red-50 hover:bg-red-100 dark:bg-red-950/50 dark:hover:bg-red-900/60 text-red-600 dark:text-red-400 rounded-2xl text-xs font-bold flex items-center gap-1.5 cursor-pointer transition-all border border-red-200 dark:border-red-900 shadow-2xs hover:shadow-sm"
                  >
                    <Trash2 className="w-4 h-4" />
                    <span>Delete Course</span>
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
                    className="px-6 py-2.5 bg-gradient-to-r from-purple-600 via-indigo-600 to-blue-600 hover:from-purple-700 hover:via-indigo-700 hover:to-blue-700 text-white rounded-2xl text-xs font-extrabold shadow-lg shadow-purple-500/25 hover:shadow-xl hover:shadow-purple-500/35 cursor-pointer transition-all inline-flex items-center gap-2 hover:-translate-y-0.5 active:translate-y-0"
                  >
                    <Sparkles className="w-4 h-4" />
                    <span>{editingSubject ? "Update Course Specification" : "Register Master Course"}</span>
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
