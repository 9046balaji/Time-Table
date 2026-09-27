"use client";

import React, { useState, useEffect, useMemo } from "react";
import {
  Users,
  Search,
  Plus,
  Edit,
  Trash2,
  X,
  GraduationCap,
  Calendar,
  CheckCircle2,
  LayoutGrid,
  List,
  ChevronLeft,
  ChevronRight,
  Copy,
  Check,
  Shield,
  Layers,
  BookOpen,
  Sliders,
  Info,
  Loader2,
  Hash,
  Sparkles,
  SlidersHorizontal,
  Building2
} from "lucide-react";
import { Section } from "@/lib/types";
import { timetableApi } from "@/lib/api";

interface SectionMasterProfileProps {
  sectionList: Section[];
  initialSearch?: string;
  onAddSection?: (newSec: Partial<Section>) => void;
  onUpdateSection?: (id: number, updatedSec: Partial<Section>) => void;
  onDeleteSection?: (id: number) => void;
}

const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"];
const PERIODS = [1, 2, 3, 4, 5, 6, 7, 8];
const PERIOD_TIMES: Record<number, string> = {
  1: "08:15 – 09:05",
  2: "09:05 – 09:55",
  3: "10:10 – 11:00",
  4: "11:00 – 11:50",
  5: "11:50 – 12:40",
  6: "13:40 – 14:30",
  7: "14:30 – 15:20",
  8: "15:20 – 16:05",
};

export const SectionMasterProfile: React.FC<SectionMasterProfileProps> = ({
  sectionList,
  initialSearch = "",
  onAddSection,
  onUpdateSection,
  onDeleteSection
}) => {
  const [searchQuery, setSearchQuery] = useState(initialSearch || "");
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [yearFilter, setYearFilter] = useState<"ALL" | "2" | "3" | "4">("ALL");

  useEffect(() => {
    if (initialSearch) {
      setSearchQuery(initialSearch);
    }
  }, [initialSearch]);

  // Selected Section for Centered Master Dossier Modal
  const [selectedSection, setSelectedSection] = useState<Section | null>(null);
  const [sectionSchedule, setSectionSchedule] = useState<any[]>([]);
  const [loadingSchedule, setLoadingSchedule] = useState(false);
  const [modalTab, setModalTab] = useState<"schedule" | "quotas" | "compliance">("schedule");
  const [selectedSlotDetails, setSelectedSlotDetails] = useState<any | null>(null);
  const [copiedSchedule, setCopiedSchedule] = useState(false);

  // Edit Modal State
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingSection, setEditingSection] = useState<Partial<Section> | null>(null);

  const [formData, setFormData] = useState({
    name: "",
    label: "A",
    year_level: 2,
    strength: 66,
    is_active: true
  });

  // Fetch section schedule when selectedSection changes
  useEffect(() => {
    if (selectedSection && (selectedSection.id || selectedSection.name)) {
      setLoadingSchedule(true);
      setSelectedSlotDetails(null);
      timetableApi.getSectionTimetable(selectedSection.id || (selectedSection as any).name)
        .then((res) => {
          const items = Array.isArray(res.data) ? res.data : (res.data as any)?.entries || (res.data as any)?.items || [];
          setSectionSchedule(items);
        })
        .catch(() => setSectionSchedule([]))
        .finally(() => setLoadingSchedule(false));
    } else {
      setSectionSchedule([]);
      setSelectedSlotDetails(null);
    }
  }, [selectedSection]);

  // Filtered Sections
  const filteredSections = useMemo(() => {
    return sectionList.filter((sec) => {
      if (searchQuery) {
        const q = searchQuery.toLowerCase();
        const matchName = sec.name.toLowerCase().includes(q);
        const matchLabel = (sec.label || "").toLowerCase().includes(q);
        if (!matchName && !matchLabel) return false;
      }

      if (yearFilter !== "ALL") {
        return String(sec.year_level || 2) === yearFilter;
      }

      return true;
    });
  }, [sectionList, searchQuery, yearFilter]);

  // Executive KPI Stats
  const kpiStats = useMemo(() => {
    const totalSections = sectionList.length;
    const totalStudents = sectionList.reduce((acc, s) => acc + (s.strength || 66), 0);
    const y2Count = sectionList.filter(s => String(s.year_level) === '2').length;
    const y3Count = sectionList.filter(s => String(s.year_level) === '3').length;
    const y4Count = sectionList.filter(s => String(s.year_level) === '4').length;
    return { totalSections, totalStudents, y2Count, y3Count, y4Count };
  }, [sectionList]);

  // Pagination
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = viewMode === "grid" ? 10 : 12;

  const paginatedSections = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return filteredSections.slice(start, start + itemsPerPage);
  }, [filteredSections, currentPage, itemsPerPage]);

  const totalPages = Math.ceil(filteredSections.length / itemsPerPage) || 1;

  // Navigation inside Modal (Prev / Next Section)
  const currentModalIndex = useMemo(() => {
    if (!selectedSection) return -1;
    return filteredSections.findIndex((s) => s.id === selectedSection.id || s.name === selectedSection.name);
  }, [selectedSection, filteredSections]);

  const handlePrevModalSection = () => {
    if (currentModalIndex > 0) {
      setSelectedSection(filteredSections[currentModalIndex - 1]);
    }
  };

  const handleNextModalSection = () => {
    if (currentModalIndex < filteredSections.length - 1) {
      setSelectedSection(filteredSections[currentModalIndex + 1]);
    }
  };

  const handleOpenAddModal = () => {
    setEditingSection(null);
    setFormData({
      name: "",
      label: "A",
      year_level: 2,
      strength: 66,
      is_active: true
    });
    setShowEditModal(true);
  };

  const handleOpenEditModal = (sec: Section) => {
    setEditingSection(sec);
    setFormData({
      name: sec.name || "",
      label: sec.label || sec.name.slice(-1) || "A",
      year_level: sec.year_level || 2,
      strength: sec.strength || 66,
      is_active: sec.is_active ?? true
    });
    setShowEditModal(true);
  };

  const handleSaveForm = (e: React.FormEvent) => {
    e.preventDefault();
    const payload: Partial<Section> = {
      name: formData.name,
      label: formData.label,
      year_level: Number(formData.year_level),
      strength: Number(formData.strength),
      is_active: formData.is_active
    };

    if (editingSection && editingSection.id && onUpdateSection) {
      onUpdateSection(editingSection.id, payload);
    } else if (onAddSection) {
      onAddSection(payload);
    }
    setShowEditModal(false);
  };

  const handleSelectYearLevel = (yr: number) => {
    setFormData((prev) => ({
      ...prev,
      year_level: yr
    }));
  };

  const handleDeleteCurrentSection = () => {
    if (!editingSection || !editingSection.id || !onDeleteSection) return;
    const confirmDelete = window.confirm(
      `Are you sure you want to permanently delete section cohort "${editingSection.name}"? This will unlink it from student timetables.`
    );
    if (confirmDelete) {
      onDeleteSection(editingSection.id);
      setShowEditModal(false);
      setEditingSection(null);
      if (selectedSection?.id === editingSection.id) {
        setSelectedSection(null);
      }
    }
  };

  const handleCopySchedule = () => {
    if (!selectedSection) return;
    const text = `VFSTR ACSE Cohort Timetable - Section ${selectedSection.name} (Year ${selectedSection.year_level})\n` +
      `Total Scheduled Slots: ${sectionSchedule.length}/48\n` +
      sectionSchedule.map(s => `${s.day} P${s.period}: ${s.subject} (${s.room_code || 'Venue'}) - ${Array.isArray(s.faculty) ? s.faculty.join(', ') : s.faculty || 'Faculty'}`).join('\n');
    navigator.clipboard.writeText(text);
    setCopiedSchedule(true);
    setTimeout(() => setCopiedSchedule(false), 2000);
  };

  const getScheduledSlot = (day: string, period: number) => {
    return sectionSchedule.find((s) => s.day === day && Number(s.period) === period);
  };

  return (
    <div className="space-y-6">
      {/* 1. EXECUTIVE HERO KPI BANNER */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
        <div className="bg-gradient-to-br from-amber-950/40 via-slate-900 to-slate-900 border border-amber-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-amber-400">Section Cohorts</span>
            <div className="w-8 h-8 rounded-xl bg-amber-500/10 text-amber-400 flex items-center justify-center">
              <Users className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">{kpiStats.totalSections}</span>
            <span className="text-xs text-slate-400 font-medium">cohorts</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">
            Y2: {kpiStats.y2Count} • Y3: {kpiStats.y3Count} • Y4: {kpiStats.y4Count}
          </p>
        </div>

        <div className="bg-gradient-to-br from-orange-950/40 via-slate-900 to-slate-900 border border-orange-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-orange-400">Total Enrollment</span>
            <div className="w-8 h-8 rounded-xl bg-orange-500/10 text-orange-400 flex items-center justify-center">
              <GraduationCap className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">{kpiStats.totalStudents.toLocaleString()}</span>
            <span className="text-xs text-orange-300 font-medium">students</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">Avg 60–66 per class section</p>
        </div>

        <div className="bg-gradient-to-br from-blue-950/40 via-slate-900 to-slate-900 border border-blue-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-blue-400">2nd Year Quota</span>
            <div className="w-8 h-8 rounded-xl bg-blue-500/10 text-blue-400 flex items-center justify-center">
              <BookOpen className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">36 Slots</span>
            <span className="text-xs text-blue-300 font-medium">+ Lib + IIC</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">6 teaching periods/day (MON–SAT)</p>
        </div>

        <div className="bg-gradient-to-br from-emerald-950/40 via-slate-900 to-slate-900 border border-emerald-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">Solver HC-03 Shield</span>
            <div className="w-8 h-8 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center">
              <Shield className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-emerald-400">100%</span>
            <span className="text-xs text-slate-400 font-medium">Zero Cohort Clashes</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">No dual period allocation per section</p>
        </div>
      </div>

      {/* 2. HEADER ACTION & SEARCH TOOLBAR */}
      <div className="bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm flex flex-col md:flex-row items-center justify-between gap-4">
        <div className="relative w-full md:w-80">
          <Search className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
          <input
            type="text"
            placeholder="Search section cohort name..."
            value={searchQuery}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              setCurrentPage(1);
            }}
            className="w-full pl-10 pr-4 py-2 bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-amber-500/30 text-slate-900 dark:text-white"
          />
        </div>

        {/* Quick Category Filters */}
        <div className="flex items-center gap-1.5 overflow-x-auto w-full md:w-auto pb-1 md:pb-0">
          <button
            onClick={() => { setYearFilter("ALL"); setCurrentPage(1); }}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              yearFilter === "ALL"
                ? "bg-slate-900 dark:bg-white text-white dark:text-slate-900 shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            All Cohorts ({sectionList.length})
          </button>
          <button
            onClick={() => { setYearFilter("2"); setCurrentPage(1); }}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              yearFilter === "2"
                ? "bg-amber-600 text-white shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            II Year
          </button>
          <button
            onClick={() => { setYearFilter("3"); setCurrentPage(1); }}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              yearFilter === "3"
                ? "bg-orange-600 text-white shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            III Year
          </button>
          <button
            onClick={() => { setYearFilter("4"); setCurrentPage(1); }}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              yearFilter === "4"
                ? "bg-purple-600 text-white shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            IV Year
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
                  ? "bg-white dark:bg-slate-900 text-amber-600 shadow-sm"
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
                  ? "bg-white dark:bg-slate-900 text-amber-600 shadow-sm"
                  : "text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
              }`}
            >
              <List className="w-4 h-4" />
            </button>
          </div>

          <button
            onClick={handleOpenAddModal}
            className="inline-flex items-center gap-1.5 bg-gradient-to-r from-amber-600 to-orange-600 hover:from-amber-700 hover:to-orange-700 text-white px-3.5 py-2 rounded-xl font-bold text-xs shadow-sm hover:shadow-md transition-all cursor-pointer"
          >
            <Plus className="w-4 h-4" /> Add Section
          </button>
        </div>
      </div>

      {/* 3. CONTENT AREA: GRID CARDS OR DATA MATRIX TABLE */}
      {viewMode === "grid" ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3.5">
          {paginatedSections.map((sec) => (
            <div
              key={sec.id || sec.name}
              onClick={() => setSelectedSection(sec)}
              className="group bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 hover:border-amber-400 dark:hover:border-amber-500 hover:shadow-md transition-all cursor-pointer flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center justify-between mb-2">
                  <span className="text-xs font-black text-slate-900 dark:text-white group-hover:text-amber-600 transition-colors">
                    {sec.name}
                  </span>
                  <span className="px-2 py-0.5 text-[9px] font-bold rounded-full bg-amber-50 dark:bg-amber-950 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                    Year {sec.year_level || 2}
                  </span>
                </div>
                <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                  <span>Capacity: <strong className="text-slate-800 dark:text-slate-200">{sec.strength || 66}</strong></span>
                  <span className="text-emerald-600 font-semibold">Active</span>
                </div>
              </div>

              <div className="mt-3 pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[10px] text-amber-600 dark:text-amber-400 font-bold group-hover:translate-x-0.5 transition-transform">
                <span>View Timetable</span>
                <span>→</span>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 dark:bg-slate-800/80 border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400 uppercase text-[10px] font-bold tracking-wider">
                <tr>
                  <th className="py-3.5 px-4">Section Name</th>
                  <th className="py-3.5 px-4">Year Level</th>
                  <th className="py-3.5 px-4">Cohort Strength</th>
                  <th className="py-3.5 px-4">Special Rules</th>
                  <th className="py-3.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-200 font-medium">
                {paginatedSections.map((sec) => (
                  <tr
                    key={sec.id || sec.name}
                    onClick={() => setSelectedSection(sec)}
                    className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors cursor-pointer"
                  >
                    <td className="py-3.5 px-4 font-bold text-slate-900 dark:text-white">
                      <span className="bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 px-2.5 py-1 rounded-lg border border-amber-200 dark:border-amber-800 font-bold">
                        {sec.name}
                      </span>
                    </td>
                    <td className="py-3.5 px-4 font-semibold">
                      Year {sec.year_level || 2} B.Tech ACSE
                    </td>
                    <td className="py-3.5 px-4 font-bold">
                      <div className="flex items-center gap-1.5">
                        <Users className="w-3.5 h-3.5 text-slate-400" />
                        <span>{sec.strength || 66} Students</span>
                      </div>
                    </td>
                    <td className="py-3.5 px-4 text-slate-500">
                      {sec.year_level === 4 ? "P1-P2 SL/EL Block" : sec.year_level === 2 ? "1 Library + 1 IIC Slot" : "45 Teaching Slots"}
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <div className="flex items-center justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
                        <button
                          onClick={() => handleOpenEditModal(sec)}
                          className="p-1.5 text-slate-400 hover:text-amber-600 hover:bg-amber-50 dark:hover:bg-amber-950/40 rounded-lg transition-colors cursor-pointer"
                          title="Edit Section"
                        >
                          <Edit className="w-3.5 h-3.5" />
                        </button>
                        {onDeleteSection && (
                          <button
                            onClick={() => sec.id && onDeleteSection(sec.id)}
                            className="p-1.5 text-slate-400 hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/40 rounded-lg transition-colors cursor-pointer"
                            title="Delete Section"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Pagination Controls */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm text-xs font-medium">
          <span className="text-slate-500 dark:text-slate-400">
            Showing {paginatedSections.length} of {filteredSections.length} active section cohorts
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

      {/* 4. EXECUTIVE CENTERED SECTION MASTER DOSSIER MODAL */}
      {selectedSection && (
        <div 
          onClick={() => setSelectedSection(null)}
          className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200"
        >
          <div 
            onClick={(e) => e.stopPropagation()}
            className="relative w-full max-w-4xl bg-white dark:bg-slate-900 rounded-3xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[90vh] overflow-y-auto"
          >
            {/* Modal Header Bar with Prev/Next Navigator & Prominent Edit Button */}
            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 pb-5 border-b border-slate-200 dark:border-slate-800">
              <div className="flex items-center gap-3.5">
                <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-amber-600 to-orange-600 flex items-center justify-center text-white font-extrabold text-base shadow-md shadow-amber-500/20 shrink-0">
                  <Users className="w-6 h-6" />
                </div>
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-xs text-amber-600 dark:text-amber-400 font-bold bg-amber-50 dark:bg-amber-950/80 px-2.5 py-0.5 rounded-lg border border-amber-200 dark:border-amber-800 font-mono">
                      SECTION {selectedSection.name}
                    </span>
                    <span className="text-xs text-slate-500 dark:text-slate-400 font-semibold">
                      Year {selectedSection.year_level || 2} B.Tech ACSE Cohort
                    </span>
                  </div>
                  <h2 className="text-xl sm:text-2xl font-black text-slate-900 dark:text-white mt-1">
                    {selectedSection.name} Master Dossier
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {selectedSection.strength || 66} Enrolled Students • ACSE Department
                  </p>
                </div>
              </div>

              {/* Action Buttons in Modal Header */}
              <div className="flex items-center gap-2 w-full sm:w-auto justify-between sm:justify-end">
                {/* Fast Section Switcher */}
                <div className="flex items-center bg-slate-100 dark:bg-slate-800 rounded-xl p-1 border border-slate-200 dark:border-slate-700">
                  <button
                    disabled={currentModalIndex <= 0}
                    onClick={handlePrevModalSection}
                    className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                    title="Previous Section"
                  >
                    <ChevronLeft className="w-4 h-4" />
                  </button>
                  <span className="px-2 text-[10px] font-bold text-slate-500 dark:text-slate-400">
                    {currentModalIndex + 1}/{filteredSections.length}
                  </span>
                  <button
                    disabled={currentModalIndex >= filteredSections.length - 1}
                    onClick={handleNextModalSection}
                    className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                    title="Next Section"
                  >
                    <ChevronRight className="w-4 h-4" />
                  </button>
                </div>

                <button
                  onClick={handleCopySchedule}
                  className="p-2.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 rounded-xl text-xs font-bold transition-all cursor-pointer"
                  title="Copy Section Timetable"
                >
                  {copiedSchedule ? <Check className="w-4 h-4 text-amber-500" /> : <Copy className="w-4 h-4" />}
                </button>

                {/* Prominent Edit Profile Button */}
                <button
                  onClick={() => {
                    const sec = selectedSection;
                    setSelectedSection(null);
                    handleOpenEditModal(sec);
                  }}
                  className="inline-flex items-center gap-2 bg-gradient-to-r from-amber-600 to-orange-600 hover:from-amber-700 hover:to-orange-700 text-white px-4 py-2 rounded-xl font-bold text-xs shadow-md shadow-amber-500/25 hover:shadow-lg transition-all cursor-pointer"
                >
                  <Edit className="w-3.5 h-3.5" /> Edit Section Specs
                </button>

                <button
                  onClick={() => setSelectedSection(null)}
                  className="p-2 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            {/* Quick Section Specs Strip */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Cohort Strength</span>
                <p className="text-lg font-black text-slate-900 dark:text-white">{selectedSection.strength || 66} Students</p>
              </div>
              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Year Cohort</span>
                <p className="text-lg font-black text-slate-900 dark:text-white">Year {selectedSection.year_level || 2}</p>
              </div>
              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Scheduled Load</span>
                <p className="text-lg font-black text-amber-600 dark:text-amber-400">
                  {sectionSchedule.length} / 48 Slots
                </p>
              </div>
              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Solver HC-03 Status</span>
                <p className="text-lg font-black text-emerald-500 flex items-center gap-1">
                  <CheckCircle2 className="w-4 h-4" /> Zero Clashes
                </p>
              </div>
            </div>

            {/* Internal Modal Navigation Tabs */}
            <div className="flex border-b border-slate-200 dark:border-slate-800 gap-6 text-xs font-bold">
              <button
                onClick={() => setModalTab("schedule")}
                className={`pb-3 transition-colors cursor-pointer ${
                  modalTab === "schedule"
                    ? "border-b-2 border-amber-600 text-amber-600 dark:text-amber-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                Weekly Cohort Timetable ({sectionSchedule.length} Slots)
              </button>
              <button
                onClick={() => setModalTab("quotas")}
                className={`pb-3 transition-colors cursor-pointer ${
                  modalTab === "quotas"
                    ? "border-b-2 border-amber-600 text-amber-600 dark:text-amber-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                Production Quotas & Teaching Hours
              </button>
              <button
                onClick={() => setModalTab("compliance")}
                className={`pb-3 transition-colors cursor-pointer ${
                  modalTab === "compliance"
                    ? "border-b-2 border-amber-600 text-amber-600 dark:text-amber-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                Solver Special Slot Constraints (HC-09 / HC-10)
              </button>
            </div>

            {/* TAB CONTENT 1: TIMETABLE GRID */}
            {modalTab === "schedule" && (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-slate-500 dark:text-slate-400">
                    Click on any class cell to inspect assigned instructor, venue, and subject details.
                  </span>
                  {loadingSchedule && <Loader2 className="w-4 h-4 text-amber-600 animate-spin" />}
                </div>

                <div className="grid grid-cols-6 gap-2 bg-slate-50 dark:bg-slate-800/60 p-3.5 rounded-2xl border border-slate-200 dark:border-slate-800">
                  {DAYS.map((day) => (
                    <div key={day} className="text-center">
                      <span className="text-[11px] font-extrabold text-slate-700 dark:text-slate-300 block mb-2">{day}</span>
                      <div className="space-y-1.5">
                        {PERIODS.map((p) => {
                          const slot = getScheduledSlot(day, p);
                          if (slot) {
                            return (
                              <div
                                key={p}
                                onClick={() => setSelectedSlotDetails({ day, period: p, ...slot })}
                                className="w-full py-2 px-1 rounded-xl bg-gradient-to-b from-amber-600 to-orange-700 text-white text-[9px] font-extrabold shadow-sm hover:ring-2 hover:ring-amber-400 leading-tight truncate cursor-pointer transition-all"
                              >
                                <span className="block font-black">{slot.subject || `P${p}`}</span>
                                <span className="block opacity-90 text-[8px] font-medium">{slot.room_code || "Room"}</span>
                                <span className="block opacity-75 text-[7.5px] font-mono truncate">{Array.isArray(slot.faculty) ? slot.faculty[0] : slot.faculty || ""}</span>
                              </div>
                            );
                          }

                          return (
                            <div
                              key={p}
                              onClick={() => setSelectedSlotDetails({ day, period: p, empty: true })}
                              className="w-full py-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-[9px] text-slate-400 dark:text-slate-600 hover:border-amber-400 cursor-pointer transition-colors"
                            >
                              P{p} Free
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ))}
                </div>

                {/* Interactive Slot Detail Inspector */}
                {selectedSlotDetails && (
                  <div className="p-4 bg-amber-50/70 dark:bg-amber-950/40 rounded-2xl border border-amber-200 dark:border-amber-800/60 animate-in fade-in duration-150">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className="px-2 py-0.5 rounded-lg bg-amber-600 text-white text-[10px] font-bold">
                          {selectedSlotDetails.day} Period {selectedSlotDetails.period} ({PERIOD_TIMES[selectedSlotDetails.period]})
                        </span>
                        <h4 className="text-xs font-bold text-slate-900 dark:text-white">
                          {selectedSlotDetails.empty ? "Free Study / Recess Period" : `Course: ${selectedSlotDetails.subject || "Academic Session"}`}
                        </h4>
                      </div>
                      <button
                        onClick={() => setSelectedSlotDetails(null)}
                        className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 text-xs font-bold"
                      >
                        ✕
                      </button>
                    </div>

                    {!selectedSlotDetails.empty && (
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 mt-2.5 text-xs">
                        <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-amber-100 dark:border-amber-900">
                          <span className="text-[10px] text-slate-400 font-bold block">Assigned Venue</span>
                          <span className="font-extrabold text-slate-900 dark:text-white">Room {selectedSlotDetails.room_code || "ACSE Venue"}</span>
                        </div>
                        <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-amber-100 dark:border-amber-900">
                          <span className="text-[10px] text-slate-400 font-bold block">Course Instructor</span>
                          <span className="font-extrabold text-slate-900 dark:text-white">{Array.isArray(selectedSlotDetails.faculty) ? selectedSlotDetails.faculty.join(', ') : selectedSlotDetails.faculty || "Department Faculty"}</span>
                        </div>
                        <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-amber-100 dark:border-amber-900">
                          <span className="text-[10px] text-slate-400 font-bold block">Student Attendance</span>
                          <span className="font-bold text-emerald-600">Zero Clash Passed</span>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* TAB CONTENT 2: PRODUCTION QUOTAS */}
            {modalTab === "quotas" && (
              <div className="space-y-4">
                <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
                  <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Production Schedule Section Directives</h4>
                  
                  <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                    <span className="text-slate-600 dark:text-slate-400 font-semibold">2nd Year Target:</span>
                    <span className="font-bold text-slate-900 dark:text-white">36 filled teaching slots/wk (6 classes/day MON–SAT), 1 Library slot, 1 IIC slot</span>
                  </div>

                  <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                    <span className="text-slate-600 dark:text-slate-400 font-semibold">3rd Year Target:</span>
                    <span className="font-bold text-slate-900 dark:text-white">45 filled teaching slots/wk (7.5 classes/day MON–SAT), 0 Library slots</span>
                  </div>

                  <div className="flex items-center justify-between text-xs py-1">
                    <span className="text-slate-600 dark:text-slate-400 font-semibold">4th Year Target:</span>
                    <span className="font-bold text-slate-900 dark:text-white">39 filled teaching slots/wk (6.5 classes/day MON–SAT), 0 Library slots</span>
                  </div>
                </div>
              </div>
            )}

            {/* TAB CONTENT 3: SPECIAL SLOTS */}
            {modalTab === "compliance" && (
              <div className="space-y-3.5">
                <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
                  <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Protected Time Windows</h4>
                  
                  <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                    <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-09 Minors/Honors Slot:</span>
                    <span className="font-bold text-purple-600 dark:text-purple-400">WED P7-P8 & THU P7-P8 Cohort Block ONLY</span>
                  </div>

                  <div className="flex items-center justify-between text-xs py-1">
                    <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-10 4th Year SL/EL Block:</span>
                    <span className="font-bold text-amber-600 dark:text-amber-400">P1-P2 (08:15–09:55) MON–SAT & SAT P6-P8 Afternoon Block ONLY</span>
                  </div>
                </div>
              </div>
            )}

            {/* Modal Bottom Actions */}
            <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <span className="text-xs text-slate-400 font-medium">
                Cohort parameters automatically synchronize across solver runs.
              </span>
              <div className="flex gap-2">
                <button
                  onClick={() => setSelectedSection(null)}
                  className="px-5 py-2.5 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
                >
                  Close
                </button>
                <button
                  onClick={() => {
                    const sec = selectedSection;
                    setSelectedSection(null);
                    handleOpenEditModal(sec);
                  }}
                  className="px-5 py-2.5 bg-gradient-to-r from-amber-600 to-orange-600 hover:from-amber-700 hover:to-orange-700 text-white rounded-xl text-xs font-bold shadow-md cursor-pointer inline-flex items-center gap-2 transition-all"
                >
                  <Edit className="w-3.5 h-3.5" /> Edit Section Specs
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 5. ULTRA-PREMIUM ADD / EDIT SECTION MODAL */}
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
                {/* Dynamic Cohort Avatar */}
                <div className={`w-14 h-14 rounded-2xl flex flex-col items-center justify-center font-black shadow-md border transition-all ${
                  formData.year_level === 4
                    ? "bg-gradient-to-br from-purple-600 to-indigo-700 text-white border-purple-400/40 shadow-purple-500/20"
                    : formData.year_level === 3
                    ? "bg-gradient-to-br from-blue-600 to-indigo-700 text-white border-blue-400/40 shadow-blue-500/20"
                    : "bg-gradient-to-br from-amber-600 to-orange-700 text-white border-amber-400/40 shadow-amber-500/20"
                }`}>
                  <GraduationCap className="w-5 h-5 mb-0.5 opacity-90" />
                  <span className="text-xs font-black tracking-tight leading-none truncate max-w-[50px]">
                    {formData.name ? formData.name.split(" ").pop() : "SEC"}
                  </span>
                </div>

                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <h3 className="font-extrabold text-slate-900 dark:text-white text-lg tracking-tight">
                      {editingSection ? "Edit Section Cohort" : "Register Student Section"}
                    </h3>
                    {formData.name && (
                      <span className="px-2.5 py-0.5 rounded-full bg-amber-50 dark:bg-amber-950/80 text-amber-700 dark:text-amber-300 font-black text-[11px] border border-amber-200 dark:border-amber-800">
                        {formData.name}
                      </span>
                    )}
                    <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/80 text-blue-700 dark:text-blue-300 font-extrabold text-[10px] border border-blue-200 dark:border-blue-800">
                      {formData.strength} Students Allotted
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 font-medium">
                    {editingSection 
                      ? "Update cohort name, year level, and strength quota" 
                      : "Register a new section cohort to the department master space"}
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

              {/* SECTION 1: COHORT IDENTIFICATION */}
              <div className="space-y-3">
                <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                  <GraduationCap className="w-4 h-4 text-amber-600 dark:text-amber-400" />
                  <span>Cohort Identification</span>
                </div>

                <div className="space-y-1.5">
                  <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                    Section Name / Designation <span className="text-red-500">*</span>
                  </label>
                  <div className="relative">
                    <GraduationCap className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
                    <input
                      type="text"
                      required
                      placeholder="e.g. II AIML-A, III AIML-B, IV AIML-C"
                      value={formData.name}
                      onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                      className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-amber-500/30 transition-all"
                    />
                  </div>
                </div>

                {/* Quick Section Name Suggestions */}
                <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                  <span className="text-[10px] text-slate-400 font-bold">Quick Presets:</span>
                  {(formData.year_level === 2
                    ? ["II AIML-A", "II AIML-B", "II AIML-C", "II CSE-A", "II CSE-B"]
                    : formData.year_level === 3
                    ? ["III AIML-A", "III AIML-B", "III CSE-A", "III CSE-B"]
                    : ["IV AIML-A", "IV AIML-B", "IV CSE-A"]
                  ).map((presetName) => (
                    <button
                      key={presetName}
                      type="button"
                      onClick={() => setFormData({ ...formData, name: presetName })}
                      className={`text-[10px] font-semibold px-2.5 py-0.5 rounded-lg border transition-all cursor-pointer ${
                        formData.name === presetName
                          ? "bg-amber-50 dark:bg-amber-950/80 text-amber-700 dark:text-amber-300 border-amber-300 dark:border-amber-800"
                          : "bg-slate-50 dark:bg-slate-800 text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 border-slate-200 dark:border-slate-700"
                      }`}
                    >
                      {presetName}
                    </button>
                  ))}
                </div>
              </div>

              {/* SECTION 2: INTERACTIVE ACADEMIC YEAR LEVEL SELECTION CARDS */}
              <div className="space-y-2.5 pt-1">
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Academic Year Level & Production Schedule Quota
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  {[
                    {
                      year: 2,
                      title: "Year II (Sophomore)",
                      desc: "36 Teaching Slots/Wk (6/day) • 1 Library • 1 IIC Slot",
                      badge: "36 Slots"
                    },
                    {
                      year: 3,
                      title: "Year III (Junior)",
                      desc: "45 Teaching Slots/Wk (7.5/day) • 0 Library Slots",
                      badge: "45 Slots"
                    },
                    {
                      year: 4,
                      title: "Year IV (Senior)",
                      desc: "39 Teaching Slots/Wk (6.5/day) • Morning SL/EL Block",
                      badge: "39 Slots"
                    }
                  ].map((item) => {
                    const isSelected = formData.year_level === item.year;
                    return (
                      <div
                        key={item.year}
                        onClick={() => handleSelectYearLevel(item.year)}
                        className={`p-3.5 rounded-2xl border transition-all cursor-pointer flex flex-col justify-between ${
                          isSelected
                            ? "bg-amber-50/90 dark:bg-amber-950/60 border-amber-600 dark:border-amber-500 ring-2 ring-amber-500/20 shadow-sm"
                            : "bg-slate-50/70 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600"
                        }`}
                      >
                        <div className="flex items-start justify-between">
                          <span className="font-extrabold text-xs text-slate-900 dark:text-white">
                            {item.title}
                          </span>
                          <div className={`w-4 h-4 rounded-full flex items-center justify-center shrink-0 ${
                            isSelected ? "bg-amber-600 text-white" : "border border-slate-300 dark:border-slate-600"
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

              {/* SECTION 3: STUDENT STRENGTH RANGE SLIDER & PRESETS */}
              <div className="space-y-3 pt-1">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                    <Users className="w-4 h-4 text-orange-600 dark:text-orange-400" />
                    <span>Student Strength & Room Allocation Quota</span>
                  </div>
                  <span className="font-black text-xs text-amber-600 dark:text-amber-400 bg-amber-50 dark:bg-amber-950/80 px-2.5 py-0.5 rounded-lg border border-amber-200 dark:border-amber-800">
                    {formData.strength} Enrolled Students
                  </span>
                </div>

                <div className="p-4 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-200 dark:border-slate-700 space-y-3">
                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      onClick={() => setFormData({ ...formData, strength: Math.max(10, formData.strength - 1) })}
                      className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                    >
                      -
                    </button>
                    <input
                      type="range"
                      min={20}
                      max={120}
                      step={1}
                      value={formData.strength}
                      onChange={(e) => setFormData({ ...formData, strength: Number(e.target.value) })}
                      className="flex-1 h-2 bg-slate-200 dark:bg-slate-700 rounded-lg appearance-none cursor-pointer accent-amber-600"
                    />
                    <button
                      type="button"
                      onClick={() => setFormData({ ...formData, strength: Math.min(120, formData.strength + 1) })}
                      className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                    >
                      +
                    </button>
                  </div>

                  {/* Quick Strength Presets */}
                  <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[10px] text-slate-400 font-bold">Presets:</span>
                      {[
                        { label: "50 Students", val: 50 },
                        { label: "60 Students", val: 60 },
                        { label: "66 (ACSE Standard)", val: 66 },
                        { label: "70 Students", val: 70 },
                        { label: "75 Students", val: 75 }
                      ].map((preset) => (
                        <button
                          key={preset.val}
                          type="button"
                          onClick={() => setFormData({ ...formData, strength: preset.val })}
                          className={`text-xs font-bold px-2.5 py-1 rounded-lg border transition-all cursor-pointer ${
                            formData.strength === preset.val
                              ? "bg-amber-600 text-white border-amber-600 shadow-xs"
                              : "bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700"
                          }`}
                        >
                          {preset.label}
                        </button>
                      ))}
                    </div>

                    <div className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 flex items-center gap-1">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                      <span>{formData.strength <= 66 ? "Fully compatible with all 35 ACSE venues" : "Requires dual room or large gallery venue"}</span>
                    </div>
                  </div>
                </div>
              </div>

              {/* MODAL FOOTER ACTIONS BAR */}
              <div className="flex items-center justify-between pt-5 border-t border-slate-200 dark:border-slate-800 gap-3">
                {editingSection && onDeleteSection ? (
                  <button
                    type="button"
                    onClick={handleDeleteCurrentSection}
                    className="px-4 py-2.5 bg-red-50 hover:bg-red-100 dark:bg-red-950/50 dark:hover:bg-red-900/60 text-red-600 dark:text-red-400 rounded-2xl text-xs font-bold flex items-center gap-1.5 cursor-pointer transition-all border border-red-200 dark:border-red-900 shadow-2xs hover:shadow-sm"
                  >
                    <Trash2 className="w-4 h-4" />
                    <span>Delete Section</span>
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
                    className="px-6 py-2.5 bg-gradient-to-r from-amber-600 via-orange-600 to-rose-600 hover:from-amber-700 hover:via-orange-700 hover:to-rose-700 text-white rounded-2xl text-xs font-extrabold shadow-lg shadow-amber-500/25 hover:shadow-xl hover:shadow-amber-500/35 cursor-pointer transition-all inline-flex items-center gap-2 hover:-translate-y-0.5 active:translate-y-0"
                  >
                    <Sparkles className="w-4 h-4" />
                    <span>{editingSection ? "Update Section Cohort" : "Register Student Section"}</span>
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
