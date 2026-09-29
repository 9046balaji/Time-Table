"use client";

import React, { useState, useEffect, useMemo } from "react";
import {
  Search,
  Plus,
  Edit,
  Trash2,
  Users,
  LayoutGrid,
  List
} from "lucide-react";
import { Section } from "@/lib/types";
import { timetableApi } from "@/lib/api";
import { SectionQuotaStats } from "./SectionQuotaStats";
import { SectionDetailModal } from "./SectionDetailModal";
import { SectionEditModal } from "./SectionEditModal";

interface SectionMasterProfileProps {
  sectionList: Section[];
  initialSearch?: string;
  onAddSection?: (newSec: Partial<Section>) => void;
  onUpdateSection?: (id: number, updatedSec: Partial<Section>) => void;
  onDeleteSection?: (id: number) => void;
}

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

  // Edit Modal State
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingSection, setEditingSection] = useState<Partial<Section> | null>(null);

  // Fetch section schedule when selectedSection changes
  useEffect(() => {
    if (selectedSection && (selectedSection.id || selectedSection.name)) {
      setLoadingSchedule(true);
      timetableApi.getSectionTimetable(selectedSection.id || (selectedSection as any).name)
        .then((res) => {
          const items = Array.isArray(res.data) ? res.data : (res.data as any)?.entries || (res.data as any)?.items || [];
          setSectionSchedule(items);
        })
        .catch(() => setSectionSchedule([]))
        .finally(() => setLoadingSchedule(false));
    } else {
      setSectionSchedule([]);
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
    setShowEditModal(true);
  };

  const handleOpenEditModal = (sec: Section) => {
    setEditingSection(sec);
    setShowEditModal(true);
  };

  const handleSaveForm = (payload: Partial<Section>) => {
    if (editingSection && editingSection.id && onUpdateSection) {
      onUpdateSection(editingSection.id, payload);
    } else if (onAddSection) {
      onAddSection(payload);
    }
    setShowEditModal(false);
    setEditingSection(null);
  };

  const handleDeleteCurrentSection = (id: number) => {
    if (onDeleteSection) {
      onDeleteSection(id);
      setShowEditModal(false);
      setEditingSection(null);
      if (selectedSection?.id === id) {
        setSelectedSection(null);
      }
    }
  };

  return (
    <div className="space-y-3.5">
      {/* 1. EXECUTIVE HERO KPI BANNER */}
      <SectionQuotaStats stats={kpiStats} />

      {/* 2. HEADER ACTION & SEARCH TOOLBAR */}
      <div className="bg-white dark:bg-slate-900 p-2.5 sm:p-3 rounded-xl border border-slate-200 dark:border-slate-800 shadow-2xs flex flex-wrap lg:flex-nowrap items-center justify-between gap-2.5">
        <div className="relative w-full sm:w-72 shrink-0">
          <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            placeholder="Search cohort name, label..."
            value={searchQuery}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              setCurrentPage(1);
            }}
            className="w-full pl-8 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-lg text-xs font-semibold focus:outline-none focus:ring-1 focus:ring-amber-500 text-slate-900 dark:text-white"
          />
        </div>

        {/* Quick Category Filters */}
        <div className="flex items-center gap-1 overflow-x-auto no-scrollbar shrink-0">
          <button
            onClick={() => { setYearFilter("ALL"); setCurrentPage(1); }}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              yearFilter === "ALL"
                ? "bg-slate-900 dark:bg-white text-white dark:text-slate-900 shadow-xs"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            All ({sectionList.length})
          </button>
          <button
            onClick={() => { setYearFilter("2"); setCurrentPage(1); }}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              yearFilter === "2"
                ? "bg-amber-600 text-white shadow-xs"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Year II ({kpiStats.y2Count})
          </button>
          <button
            onClick={() => { setYearFilter("3"); setCurrentPage(1); }}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              yearFilter === "3"
                ? "bg-blue-600 text-white shadow-xs"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Year III ({kpiStats.y3Count})
          </button>
          <button
            onClick={() => { setYearFilter("4"); setCurrentPage(1); }}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              yearFilter === "4"
                ? "bg-purple-600 text-white shadow-xs"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Year IV ({kpiStats.y4Count})
          </button>
        </div>

        {/* View Toggle & Add Button */}
        <div className="flex items-center gap-2 shrink-0">
          <div className="flex bg-slate-100 dark:bg-slate-800 p-0.5 rounded-lg border border-slate-200 dark:border-slate-700">
            <button
              onClick={() => setViewMode("grid")}
              title="Grid View"
              className={`p-1 rounded-md transition-all ${
                viewMode === "grid"
                  ? "bg-white dark:bg-slate-900 text-amber-600 shadow-2xs font-bold"
                  : "text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
              }`}
            >
              <LayoutGrid className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => setViewMode("table")}
              title="Table View"
              className={`p-1 rounded-md transition-all ${
                viewMode === "table"
                  ? "bg-white dark:bg-slate-900 text-amber-600 shadow-2xs font-bold"
                  : "text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
              }`}
            >
              <List className="w-3.5 h-3.5" />
            </button>
          </div>

          <button
            onClick={handleOpenAddModal}
            className="inline-flex items-center gap-1.5 bg-gradient-to-r from-amber-600 to-orange-600 hover:from-amber-700 hover:to-orange-700 text-white px-3 py-1.5 rounded-xl font-bold text-xs shadow-sm hover:shadow-md transition-all cursor-pointer whitespace-nowrap"
          >
            <Plus className="w-3.5 h-3.5" /> Add Section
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
      <SectionDetailModal
        selectedSection={selectedSection}
        sectionSchedule={sectionSchedule}
        loadingSchedule={loadingSchedule}
        currentModalIndex={currentModalIndex}
        totalSections={filteredSections.length}
        onPrevSection={handlePrevModalSection}
        onNextSection={handleNextModalSection}
        onClose={() => setSelectedSection(null)}
        onOpenEdit={(sec) => {
          setSelectedSection(null);
          handleOpenEditModal(sec);
        }}
      />

      {/* 5. ULTRA-PREMIUM ADD / EDIT SECTION MODAL */}
      <SectionEditModal
        isOpen={showEditModal}
        editingSection={editingSection}
        onClose={() => {
          setShowEditModal(false);
          setEditingSection(null);
        }}
        onSave={handleSaveForm}
        onDelete={handleDeleteCurrentSection}
      />
    </div>
  );
};
