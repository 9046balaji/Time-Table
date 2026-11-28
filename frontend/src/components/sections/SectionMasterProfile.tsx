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
import { confirmMasterDeletion } from "@/lib/master-delete-review";
import { formatApiError } from "@/lib/api-errors";
import { Section } from "@/lib/types";
import { timetableApi } from "@/lib/api";
import { SectionDetailModal } from "./SectionDetailModal";
import { SectionEditModal } from "./SectionEditModal";

interface SectionMasterProfileProps {
  sectionList: Section[];
  initialSearch?: string;
  activeVersionId?: number | string;
  activeVersionLabel?: string;
  onAddSection?: (newSec: Partial<Section>) => Promise<void>;
  onUpdateSection?: (id: number, updatedSec: Partial<Section>) => Promise<void>;
  onDeleteSection?: (id: number) => Promise<void>;
}

export const SectionMasterProfile: React.FC<SectionMasterProfileProps> = ({
  sectionList,
  initialSearch = "",
  activeVersionId,
  activeVersionLabel,
  onAddSection,
  onUpdateSection,
  onDeleteSection
}) => {
  const [searchQuery, setSearchQuery] = useState(initialSearch || "");
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [yearFilter, setYearFilter] = useState<"ALL" | "1" | "2" | "3" | "4">("ALL");
  const [sortBy, setSortBy] = useState<"NAME_ASC" | "YEAR_ASC" | "YEAR_DESC" | "STRENGTH_DESC">("NAME_ASC");

  useEffect(() => {
    if (initialSearch) {
      setSearchQuery(initialSearch);
    }
  }, [initialSearch]);

  // Selected Section for Centered Master Dossier Modal
  const [selectedSection, setSelectedSection] = useState<Section | null>(null);
  const [sectionSchedule, setSectionSchedule] = useState<Record<string, unknown>[]>([]);
  const [loadingSchedule, setLoadingSchedule] = useState(false);
  const [scheduleError, setScheduleError] = useState<string | null>(null);
  const [scheduleRequestNonce, setScheduleRequestNonce] = useState(0);
  const [tableActionError, setTableActionError] = useState<string | null>(null);

  // Edit Modal State
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingSection, setEditingSection] = useState<Partial<Section> | null>(null);

  // Fetch section schedule when selectedSection or activeVersionId changes
  useEffect(() => {
    let cancelled = false;
    if (selectedSection && (selectedSection.name || selectedSection.id)) {
      setLoadingSchedule(true);
      setScheduleError(null);
      const secIdentifier = selectedSection.name || String(selectedSection.id);
      timetableApi.getSectionTimetable(secIdentifier, activeVersionId)
        .then((res) => {
          if (cancelled) return;
          const raw: unknown = res.data;
          const envelope = typeof raw === "object" && raw !== null ? raw as Record<string, unknown> : {};
          const items: unknown[] = Array.isArray(raw) ? raw : Array.isArray(envelope.entries) ? envelope.entries : Array.isArray(envelope.items) ? envelope.items : [];
          setSectionSchedule(items.filter((item): item is Record<string, unknown> => typeof item === "object" && item !== null));
        })
        .catch((error: unknown) => {
          if (cancelled) return;
          setSectionSchedule([]);
          setScheduleError(formatApiError(error, "Unable to load this section timetable right now."));
        })
        .finally(() => {
          if (!cancelled) setLoadingSchedule(false);
        });
    } else {
      setSectionSchedule([]);
      setScheduleError(null);
    }
    return () => {
      cancelled = true;
    };
  }, [selectedSection, activeVersionId, scheduleRequestNonce]);

  // Filtered & Sorted Sections
  const getYearNum = (s: Section): number => {
    const raw = s.year ?? s.year_level;
    if (typeof raw === 'number' && !isNaN(raw) && raw >= 1 && raw <= 4) return raw;
    const str = String(raw ?? s.name ?? '').trim();
    if (/^IV\b/i.test(str) || /\bYear\s*4\b/i.test(str) || /\b4th\b/i.test(str)) return 4;
    if (/^III\b/i.test(str) || /\bYear\s*3\b/i.test(str) || /\b3rd\b/i.test(str)) return 3;
    if (/^II\b/i.test(str) || /\bYear\s*2\b/i.test(str) || /\b2nd\b/i.test(str)) return 2;
    if (/^I\b/i.test(str) || /\bYear\s*1\b/i.test(str) || /\b1st\b/i.test(str)) return 1;
    const d = str.replace(/\D/g, '');
    if (d) {
      const n = parseInt(d.charAt(0), 10);
      if (n >= 1 && n <= 4) return n;
    }
    return 2;
  };

  const getProgramCode = (name: string): string => {
    if (!name) return 'ACSE';
    const withoutRoman = name.replace(/^(IV|III|II|I)\s+/i, '').trim();
    const cleaned = withoutRoman.replace(/^\d+(st|nd|rd|th)?\s*(year)?\s*/i, '').trim();
    return cleaned.split(/[-\s]/)[0]?.toUpperCase() || 'ACSE';
  };

  const filteredSections = useMemo(() => {
    return sectionList
      .filter((sec) => {
        if (searchQuery) {
          const q = searchQuery.toLowerCase();
          const matchName = (sec.name || '').toLowerCase().includes(q);
          const matchLabel = (sec.label || '').toLowerCase().includes(q);
          const matchBranch = (sec.branch || '').toLowerCase().includes(q);
          const matchProgram = getProgramCode(sec.name || '').toLowerCase().includes(q);
          if (!matchName && !matchLabel && !matchBranch && !matchProgram) return false;
        }

        if (yearFilter !== 'ALL') {
          const yr = getYearNum(sec);
          return String(yr) === yearFilter;
        }

        return true;
      })
      .sort((a, b) => {
        const yA = getYearNum(a);
        const yB = getYearNum(b);
        if (sortBy === 'YEAR_ASC') {
          const diff = yA - yB;
          return diff !== 0 ? diff : (a.name || '').localeCompare(b.name || '');
        }
        if (sortBy === 'YEAR_DESC') {
          const diff = yB - yA;
          return diff !== 0 ? diff : (a.name || '').localeCompare(b.name || '');
        }
        if (sortBy === 'STRENGTH_DESC') {
          const diff = (b.strength || 0) - (a.strength || 0);
          return diff !== 0 ? diff : (a.name || '').localeCompare(b.name || '');
        }
        if ((sortBy as string) === 'STRENGTH_ASC') {
          const diff = (a.strength || 0) - (b.strength || 0);
          return diff !== 0 ? diff : (a.name || '').localeCompare(b.name || '');
        }
        if ((sortBy as string) === 'NAME_DESC') {
          return (b.name || '').localeCompare(a.name || '');
        }
        // NAME_ASC (default)
        return (a.name || '').localeCompare(b.name || '');
      });
  }, [sectionList, searchQuery, yearFilter, sortBy]);

  // Year Level Counts for Quick Filter Badges
  const yearCounts = useMemo(() => {
    return {
      y1: sectionList.filter((s) => getYearNum(s) === 1).length,
      y2: sectionList.filter((s) => getYearNum(s) === 2).length,
      y3: sectionList.filter((s) => getYearNum(s) === 3).length,
      y4: sectionList.filter((s) => getYearNum(s) === 4).length,
    };
  }, [sectionList]);

  // Pagination
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 12;

  // Reset page when search, filter, or sort changes
  useEffect(() => {
    setCurrentPage(1);
  }, [searchQuery, yearFilter, sortBy, viewMode]);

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

  const handleSaveForm = async (payload: Partial<Section>) => {
    if (editingSection && editingSection.id && onUpdateSection) {
      await onUpdateSection(editingSection.id, payload);
    } else if (onAddSection) {
      await onAddSection(payload);
    }
    setShowEditModal(false);
    setEditingSection(null);
  };

  const handleDeleteCurrentSection = async (id: number) => {
    if (onDeleteSection) {
      await onDeleteSection(id);
      setShowEditModal(false);
      setEditingSection(null);
      if (selectedSection?.id === id) {
        setSelectedSection(null);
      }
    }
  };

  const handleDeleteTableSection = async (sec: Section) => {
    if (!sec.id || !onDeleteSection) return;
    setTableActionError(null);
    try {
      if (!await confirmMasterDeletion("sections", sec.id, `section ${sec.name}`)) return;
      await onDeleteSection(sec.id);
      if (selectedSection?.id === sec.id) {
        setSelectedSection(null);
      }
    } catch (error: unknown) {
      setTableActionError(formatApiError(error, `Unable to delete section ${sec.name}.`));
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
      <div className="bg-white dark:bg-slate-900 p-2.5 sm:p-3 rounded-xl border border-slate-200 dark:border-slate-800 shadow-2xs flex flex-wrap lg:flex-nowrap items-center justify-between gap-2.5">
        <div className="relative w-full sm:w-72 shrink-0">
          <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-500 dark:text-slate-400" />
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
        <div className="flex min-w-0 max-w-full items-center gap-1 overflow-x-auto no-scrollbar">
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
          {yearCounts.y1 > 0 && (
            <button
              onClick={() => { setYearFilter("1"); setCurrentPage(1); }}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
                yearFilter === "1"
                  ? "bg-emerald-600 text-white shadow-xs"
                  : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
              }`}
            >
              Year I ({yearCounts.y1})
            </button>
          )}
          <button
            onClick={() => { setYearFilter("2"); setCurrentPage(1); }}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              yearFilter === "2"
                ? "bg-amber-600 text-white shadow-xs"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Year II ({yearCounts.y2})
          </button>
          <button
            onClick={() => { setYearFilter("3"); setCurrentPage(1); }}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              yearFilter === "3"
                ? "bg-blue-600 text-white shadow-xs"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Year III ({yearCounts.y3})
          </button>
          <button
            onClick={() => { setYearFilter("4"); setCurrentPage(1); }}
            className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all shrink-0 cursor-pointer ${
              yearFilter === "4"
                ? "bg-purple-600 text-white shadow-xs"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Year IV ({yearCounts.y4})
          </button>
        </div>

        {/* Sort + View Toggle & Add Button */}
        <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
            className="px-2 py-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-bold text-slate-700 dark:text-slate-300 focus:outline-none focus:ring-1 focus:ring-amber-500 cursor-pointer"
          >
            <option value="NAME_ASC">Sort: Name A–Z</option>
            <option value="YEAR_ASC">Sort: Year ↑</option>
            <option value="YEAR_DESC">Sort: Year ↓</option>
            <option value="STRENGTH_DESC">Sort: Strength ↓</option>
          </select>

          <div className="flex bg-slate-100 dark:bg-slate-800 p-0.5 rounded-lg border border-slate-200 dark:border-slate-700">
            <button
              type="button"
              onClick={() => setViewMode("grid")}
              title="Grid View"
              aria-label="Show sections as cards"
              aria-pressed={viewMode === "grid"}
              className={`p-1 rounded-md transition-colors cursor-pointer ${
                viewMode === "grid"
                  ? "bg-white dark:bg-slate-900 text-amber-600 shadow-2xs font-bold"
                  : "text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
              }`}
            >
              <LayoutGrid className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setViewMode("table")}
              title="Table View"
              aria-label="Show sections as a table"
              aria-pressed={viewMode === "table"}
              className={`p-1 rounded-md transition-colors cursor-pointer ${
                viewMode === "table"
                  ? "bg-white dark:bg-slate-900 text-amber-600 shadow-2xs font-bold"
                  : "text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200"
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
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
          {paginatedSections.map((sec) => {
            const yearNum = sec.year ?? sec.year_level ?? 2;
            const yearInt = typeof yearNum === 'number' ? yearNum : parseInt(String(yearNum).replace(/\D/g, ''), 10) || 2;

            // Extract program code from section name e.g. "II AIML-A" -> "AIML"
            const programCode = (() => {
              const withoutYear = (sec.name || '').replace(/^(IV|I{1,3}V?)\s+/i, '').trim();
              return withoutYear.split(/[-\s]/)[0] || (sec.branch || 'ACSE');
            })();

            // Year-specific weekly slot target (HC-12)
            const weeklyTarget = yearInt === 2 ? 36 : yearInt === 3 ? 45 : yearInt === 4 ? 39 : 36;

            // Special constraints for this year
            const specialRules: { label: string; color: string }[] = [];
            if (yearInt === 4) specialRules.push({ label: 'P1-P2 SL/EL', color: 'bg-purple-100 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300' });
            if (yearInt === 2) specialRules.push({ label: 'Library Slot', color: 'bg-blue-100 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300' });
            if (yearInt === 2) specialRules.push({ label: 'IIC Slot', color: 'bg-teal-100 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300' });
            if (yearInt === 3 || yearInt === 4) specialRules.push({ label: 'Wed/Thu Minors', color: 'bg-indigo-100 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300' });

            // Year color theme
            const yearColors: Record<number, string> = {
              1: 'bg-emerald-50 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800',
              2: 'bg-amber-50 dark:bg-amber-950 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800',
              3: 'bg-blue-50 dark:bg-blue-950 text-blue-700 dark:text-blue-300 border-blue-200 dark:border-blue-800',
              4: 'bg-purple-50 dark:bg-purple-950 text-purple-700 dark:text-purple-300 border-purple-200 dark:border-purple-800',
            };
            const yearColor = yearColors[yearInt] || yearColors[2];

            return (
            <div
              key={sec.id || sec.name}
              onClick={() => setSelectedSection(sec)}
              className="group bg-white dark:bg-slate-900 p-3.5 rounded-xl border border-slate-200/80 dark:border-slate-800 hover:border-amber-500/60 dark:hover:border-amber-500/60 hover:shadow-md  transition-all duration-200 cursor-pointer relative flex flex-col gap-2.5"
            >
              {/* Header Row: Name + Year Badge */}
              <div className="flex items-start justify-between gap-1">
                <div className="min-w-0 flex-1">
                  <span className="text-xs font-semibold text-slate-900 dark:text-white group-hover:text-amber-600 transition-colors leading-tight block truncate">
                    {sec.name}
                  </span>
                  {sec.branch && (
                    <span className="text-xs text-slate-500 dark:text-slate-400 font-medium block truncate mt-0.5">
                      {sec.branch}
                    </span>
                  )}
                </div>
                <span className={`px-2 py-0.5 text-xs font-bold rounded-full border shrink-0 ${yearColor}`}>
                  Yr {yearInt}
                </span>
              </div>

              {/* Program + Status Row */}
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center px-2 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-bold text-slate-700 dark:text-slate-300 font-mono">
                  {programCode}
                </span>
                <span className={`inline-flex items-center gap-1 text-xs font-semibold ${sec.is_active ? 'text-emerald-700 dark:text-emerald-300' : 'text-slate-600 dark:text-slate-400'}`}>
                  <span aria-hidden="true" className={`w-1.5 h-1.5 rounded-full inline-block ${sec.is_active ? 'bg-emerald-600' : 'bg-slate-400'}`} />
                  {sec.is_active === true ? "Active" : sec.is_active === false ? "Inactive" : "Status not recorded"}
                </span>
              </div>

              {/* Weekly Slots Target + Capacity */}
              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-xs font-semibold">
                  <span className="text-slate-500 dark:text-slate-400">Weekly Slots</span>
                  <span className="text-slate-800 dark:text-slate-200 font-bold">{weeklyTarget} h/wk target</span>
                </div>
                <p className="text-sm text-slate-600 dark:text-slate-300">{sec.scheduled_slots ?? 0} scheduled periods in the selected version</p>
                <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
                  <span>Enrolled Students</span>
                  <span className="font-bold text-slate-700 dark:text-slate-300">{sec.strength || 60}</span>
                </div>
              </div>

              {/* Special Constraint Chips */}
              {specialRules.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {specialRules.map((rule) => (
                    <span key={rule.label} className={`text-xs font-bold px-1.5 py-0.5 rounded ${rule.color}`}>
                      {rule.label}
                    </span>
                  ))}
                </div>
              )}

              {/* Footer */}
              <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-xs text-amber-600 dark:text-amber-400 font-bold group-hover:translate-x-0.5 transition-transform">
                <span>View Timetable</span>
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
              <thead className="bg-slate-50 dark:bg-slate-800/80 border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400 uppercase text-xs font-bold tracking-wider">
                <tr>
                  <th className="py-3.5 px-4">Section Name</th>
                  <th className="py-3.5 px-4">Year Level</th>
                  <th className="py-3.5 px-4">Cohort Strength</th>
                  <th className="py-3.5 px-4">Special Rules</th>
                  <th className="py-3.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-200 font-medium">
                {paginatedSections.map((sec) => {
                  const yearNum = sec.year ?? sec.year_level ?? 2;
                  const yearInt = typeof yearNum === 'number' ? yearNum : parseInt(String(yearNum).replace(/\D/g, ''), 10) || 2;
                  return (
                  <tr
                    key={sec.id || sec.name}
                    tabIndex={0}
                    aria-label={`Open timetable details for section ${sec.name}`}
                    onClick={() => setSelectedSection(sec)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        setSelectedSection(sec);
                      }
                    }}
                    className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-amber-500"
                  >
                    <td className="py-3.5 px-4 font-bold text-slate-900 dark:text-white">
                      <span className="bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 px-2.5 py-1 rounded-lg border border-amber-200 dark:border-amber-800 font-bold">
                        {sec.name}
                      </span>
                    </td>
                    <td className="py-3.5 px-4 font-semibold">
                      Year {yearInt} B.Tech ACSE
                    </td>
                    <td className="py-3.5 px-4 font-bold">
                      <div className="flex items-center gap-1.5">
                        <Users className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400" />
                        <span>{sec.strength || 66} Students</span>
                      </div>
                    </td>
                    <td className="py-3.5 px-4 text-slate-500">
                      {yearInt === 4 ? "P1-P2 SL/EL Block" : yearInt === 2 ? "1 Library + 1 IIC Slot" : "45 Teaching Slots"}
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <div className="flex items-center justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
                        <button
                          onClick={() => handleOpenEditModal(sec)}
                          className="p-1.5 text-slate-500 dark:text-slate-400 hover:text-amber-600 hover:bg-amber-50 dark:hover:bg-amber-950/40 rounded-lg transition-colors cursor-pointer"
                          title="Edit Section"
                        >
                          <Edit className="w-3.5 h-3.5" />
                        </button>
                        {onDeleteSection && (
                          <button
                            type="button"
                            onClick={() => void handleDeleteTableSection(sec)}
                            className="p-1.5 text-slate-500 dark:text-slate-400 hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/40 rounded-lg transition-colors cursor-pointer"
                            aria-label={`Delete section ${sec.name}`}
                            title="Delete Section"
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
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm text-xs font-medium">
          <span className="text-slate-500 dark:text-slate-400">
            Showing <strong>{(currentPage - 1) * itemsPerPage + 1}</strong> to <strong>{Math.min(currentPage * itemsPerPage, filteredSections.length)}</strong> of <strong>{filteredSections.length}</strong> active section cohorts
          </span>
          <div className="flex items-center gap-1.5">
            <button
              disabled={currentPage === 1}
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              className="px-3 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 disabled:opacity-40 font-bold hover:bg-slate-200 dark:hover:bg-slate-700 transition-all cursor-pointer flex items-center gap-1"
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
                        <span className="px-1 text-slate-500 dark:text-slate-400">...</span>
                      )}
                      <button
                        onClick={() => setCurrentPage(page)}
                        className={`w-8 h-8 rounded-xl font-bold text-xs transition-all cursor-pointer ${
                          currentPage === page
                            ? "bg-amber-600 text-white shadow-sm"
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
              <span>Next</span> →
            </button>
          </div>
        </div>
      )}

      {/* 4. EXECUTIVE CENTERED SECTION MASTER DOSSIER MODAL */}
      <SectionDetailModal
        selectedSection={selectedSection}
        activeVersionLabel={activeVersionLabel}
        sectionSchedule={sectionSchedule}
        loadingSchedule={loadingSchedule}
        scheduleError={scheduleError}
        onRetrySchedule={() => setScheduleRequestNonce((nonce) => nonce + 1)}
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
