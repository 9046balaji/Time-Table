"use client";

import React, { useState, useEffect, useMemo } from "react";
import Link from "next/link";
import {
  Download,
  Search,
  Plus,
  Edit,
  Trash2,
  Users,
  Layers,
  LayoutGrid,
  List
} from "lucide-react";
import { confirmMasterDeletion } from "@/lib/master-delete-review";
import { formatApiError } from "@/lib/api-errors";
import { downloadCsv } from "@/lib/csv-export";
import { Section } from "@/lib/types";
import { parseAcademicYearLevel } from "@/lib/academicYearLevel";
import { timetableApi } from "@/lib/api";
import { getSavedEnum, getSavedPositiveInt, getSavedState, saveState } from "@/lib/persistence";
import { PeriodCalendarSnapshot } from "@/lib/historicalCalendar";
import { SectionDetailModal } from "./SectionDetailModal";
import { SectionEditModal } from "./SectionEditModal";

interface SectionMasterProfileProps {
  sectionList: Section[];
  initialSearch?: string;
  initialSectionId?: number | null;
  activeVersionId?: number | string;
  activeVersionLabel?: string;
  onAddSection?: (newSec: Partial<Section>) => Promise<void>;
  onUpdateSection?: (id: number, updatedSec: Partial<Section>) => Promise<void>;
  onDeleteSection?: (id: number) => Promise<void>;
}

export const SectionMasterProfile: React.FC<SectionMasterProfileProps> = ({
  sectionList,
  initialSearch = "",
  initialSectionId = null,
  activeVersionId,
  activeVersionLabel,
  onAddSection,
  onUpdateSection,
  onDeleteSection
}) => {
  const [searchQuery, setSearchQuery] = useState(initialSearch || "");
  const [viewMode, setViewMode] = useState<"grid" | "table">("table");
  const [yearFilter, setYearFilter] = useState<string>("ALL");
  const [branchFilter, setBranchFilter] = useState<string>("ALL");
  const [sortBy, setSortBy] = useState<"NAME_ASC" | "YEAR_ASC" | "YEAR_DESC" | "STRENGTH_DESC">("NAME_ASC");
  const [currentPage, setCurrentPage] = useState(1);
  const [itemsPerPage, setItemsPerPage] = useState(12);
  const [prefsHydrated, setPrefsHydrated] = useState(false);

  useEffect(() => {
    if (initialSearch) {
      setSearchQuery(initialSearch);
    } else {
      setSearchQuery(getSavedState('vfstr_configure_sections_search', undefined, ''));
    }
    setYearFilter(getSavedState('vfstr_configure_sections_year_filter', undefined, 'ALL') || 'ALL');
    setBranchFilter(getSavedState('vfstr_configure_sections_branch_filter', undefined, 'ALL') || 'ALL');
    setSortBy(getSavedEnum('vfstr_configure_sections_sort', ['NAME_ASC', 'YEAR_ASC', 'YEAR_DESC', 'STRENGTH_DESC'] as const, 'NAME_ASC'));
    setViewMode(getSavedEnum('vfstr_configure_sections_view', ['grid', 'table'] as const, 'table'));
    const savedSize = getSavedPositiveInt('vfstr_configure_sections_page_size');
    if (savedSize && [12, 24, 50].includes(savedSize)) setItemsPerPage(savedSize);
    const savedPage = getSavedPositiveInt('vfstr_configure_sections_page');
    if (savedPage) setCurrentPage(savedPage);
    setPrefsHydrated(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!prefsHydrated) return;
    if (initialSearch) {
      setSearchQuery(initialSearch);
    }
  }, [initialSearch, prefsHydrated]);

  useEffect(() => {
    if (!prefsHydrated) return;
    saveState('vfstr_configure_sections_search', searchQuery);
    saveState('vfstr_configure_sections_year_filter', yearFilter);
    saveState('vfstr_configure_sections_branch_filter', branchFilter);
    saveState('vfstr_configure_sections_sort', sortBy);
    saveState('vfstr_configure_sections_view', viewMode);
    saveState('vfstr_configure_sections_page_size', itemsPerPage);
  }, [prefsHydrated, searchQuery, yearFilter, branchFilter, sortBy, viewMode, itemsPerPage]);

  // Selected Section for Centered Master Dossier Modal
  const [selectedSection, setSelectedSection] = useState<Section | null>(null);
  const appliedInitialSectionId = React.useRef<number | null>(null);
  useEffect(() => {
    if (initialSectionId == null || appliedInitialSectionId.current === initialSectionId) return;
    const targetSection = sectionList.find((section) => section.id === initialSectionId);
    if (targetSection) {
      setSelectedSection(targetSection);
      appliedInitialSectionId.current = initialSectionId;
    }
  }, [initialSectionId, sectionList]);
  const [sectionSchedule, setSectionSchedule] = useState<Record<string, unknown>[]>([]);
  const [loadingSchedule, setLoadingSchedule] = useState(false);
  const [scheduleError, setScheduleError] = useState<string | null>(null);
  const [scheduleRequestNonce, setScheduleRequestNonce] = useState(0);
  const [calendarSnapshot, setCalendarSnapshot] = useState<PeriodCalendarSnapshot | null>(null);
  const [calendarStatus, setCalendarStatus] = useState<'loading' | 'VERIFIED' | 'UNAVAILABLE_LEGACY' | 'UNVERIFIED' | 'ERROR'>('UNAVAILABLE_LEGACY');
  const [tableActionError, setTableActionError] = useState<string | null>(null);

  // Edit Modal State
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingSection, setEditingSection] = useState<Partial<Section> | null>(null);

  // Fetch section schedule when selectedSection or activeVersionId changes
  useEffect(() => {
    let cancelled = false;
    if (selectedSection && (selectedSection.name || selectedSection.id)) {
      // Resolve by stable section ID so duplicate names in different years cannot mix schedules.
      setSectionSchedule([]);
      setLoadingSchedule(true);
      setScheduleError(null);
      const secIdentifier = String(selectedSection.id);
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

  useEffect(() => {
    let cancelled = false;
    if (!selectedSection) {
      setCalendarSnapshot(null);
      setCalendarStatus('UNAVAILABLE_LEGACY');
      return () => { cancelled = true; };
    }
    if (activeVersionId == null || String(activeVersionId).trim() === '') {
      setCalendarSnapshot(null);
      setCalendarStatus('UNAVAILABLE_LEGACY');
      return () => { cancelled = true; };
    }

    setCalendarSnapshot(null);
    setCalendarStatus('loading');
    timetableApi.getVersionCalendar(activeVersionId)
      .then((response) => {
        if (cancelled) return;
        const result = response.data;
        const yearMatches = selectedSection.academic_year_id == null
          || Number(selectedSection.academic_year_id) === Number(result.academic_year_id);
        setCalendarStatus(result.status === 'VERIFIED' && !yearMatches ? 'UNVERIFIED' : result.status);
        setCalendarSnapshot(result.status === 'VERIFIED' && yearMatches ? result.snapshot : null);
      })
      .catch(() => {
        if (cancelled) return;
        setCalendarSnapshot(null);
        setCalendarStatus('ERROR');
      });
    return () => { cancelled = true; };
  }, [selectedSection, activeVersionId, scheduleRequestNonce]);

  // Filtered & Sorted Sections
  const getYearNum = (s: Section): number | null => {
    return parseAcademicYearLevel(s.year ?? s.year_level) ?? null;
  };

  const filteredSections = useMemo(() => {
    return sectionList
      .filter((sec) => {
        if (searchQuery) {
          const q = searchQuery.toLowerCase();
          const matchName = (sec.name || '').toLowerCase().includes(q);
          const matchLabel = (sec.label || '').toLowerCase().includes(q);
          const matchBranch = [sec.branch, sec.branch_code, sec.branch_name]
            .some((value) => String(value || '').toLowerCase().includes(q));
          if (!matchName && !matchLabel && !matchBranch) return false;
        }

        if (yearFilter !== 'ALL') {
          const yr = getYearNum(sec);
          if (yearFilter === 'UNKNOWN' ? yr !== null : String(yr) !== yearFilter) return false;
        }

        if (branchFilter !== 'ALL') {
          const secBranch = (sec.branch_code || sec.branch || sec.branch_name || '').trim();
          if (secBranch !== branchFilter) return false;
        }

        return true;
      })
      .sort((a, b) => {
        const yA = getYearNum(a);
        const yB = getYearNum(b);
        if (sortBy === 'YEAR_ASC') {
          const diff = (yA ?? 99) - (yB ?? 99);
          return diff !== 0 ? diff : (a.name || '').localeCompare(b.name || '');
        }
        if (sortBy === 'YEAR_DESC') {
          const diff = (yB ?? -1) - (yA ?? -1);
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
  }, [sectionList, searchQuery, yearFilter, branchFilter, sortBy]);

  const branchOptions = useMemo(() => (
    Array.from(new Set(sectionList.map((sec) => (sec.branch_code || sec.branch || sec.branch_name || '').trim()).filter(Boolean)))
      .sort((a, b) => a.localeCompare(b))
  ), [sectionList]);
  const filtersActive = Boolean(searchQuery.trim()) || yearFilter !== 'ALL' || branchFilter !== 'ALL';
  const clearFilters = () => { setSearchQuery(''); setYearFilter('ALL'); setBranchFilter('ALL'); setCurrentPage(1); };
  const exportSectionsCsv = () => {
    downloadCsv(
      'sections.csv',
      ['Section Name', 'Label', 'Year Level', 'Branch', 'Strength', 'Occupied Slots', 'Status'],
      filteredSections.map((sec) => [
        sec.name,
        sec.label || '',
        getYearNum(sec) ?? '',
        (sec.branch_code || sec.branch || sec.branch_name || '').trim(),
        sec.strength ?? '',
        sec.scheduled_slots ?? '',
        sec.is_active === false ? 'Inactive' : 'Active',
      ]),
    );
  };

  // Year Level Counts for Quick Filter Badges
  const yearCounts = useMemo(() => {
    const configuredCounts = new Map<number, number>();
    for (const section of sectionList) {
      const year = getYearNum(section);
      if (year !== null) configuredCounts.set(year, (configuredCounts.get(year) || 0) + 1);
    }
    return {
      years: [...configuredCounts.entries()].sort(([left], [right]) => left - right),
      unknown: sectionList.filter((s) => getYearNum(s) === null).length,
    };
  }, [sectionList]);

  // Pagination
  const prevSectionFilterKey = React.useRef<string | null>(null);

  // Reset page when search, filter, or sort changes (skip initial hydration restore)
  useEffect(() => {
    if (!prefsHydrated) return;
    const key = `${searchQuery}|${yearFilter}|${branchFilter}|${sortBy}|${viewMode}|${itemsPerPage}`;
    if (prevSectionFilterKey.current !== null && prevSectionFilterKey.current !== key) {
      setCurrentPage(1);
    }
    prevSectionFilterKey.current = key;
  }, [prefsHydrated, searchQuery, yearFilter, branchFilter, sortBy, viewMode, itemsPerPage]);

  useEffect(() => {
    if (!prefsHydrated) return;
    saveState('vfstr_configure_sections_page', currentPage);
  }, [prefsHydrated, currentPage]);

  const paginatedSections = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return filteredSections.slice(start, start + itemsPerPage);
  }, [filteredSections, currentPage, itemsPerPage]);

  const totalPages = Math.ceil(filteredSections.length / itemsPerPage) || 1;

  // Keep the visible page valid when deletions or incoming data reduce the result set.
  useEffect(() => {
    setCurrentPage((page) => Math.min(page, totalPages));
  }, [totalPages]);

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
      <div className="bg-white dark:bg-[#0f1011] p-3.5 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="relative w-full sm:flex-1 sm:max-w-sm">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-[#475569] dark:text-[#8a8f98]" aria-hidden="true" />
            <input
              type="text"
              aria-label="Search sections"
              placeholder="Search cohort name, label…"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full h-9 pl-8 pr-3 bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] rounded-lg text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] text-[#0d253d] dark:text-[#f7f8f8] placeholder:text-[#475569] dark:placeholder:text-[#8a8f98]"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
            {branchOptions.length > 0 && (
              <select
                aria-label="Filter sections by branch"
                value={branchFilter}
                onChange={(e) => setBranchFilter(e.target.value)}
                className="h-9 max-w-[160px] px-2.5 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer"
              >
                <option value="ALL">All branches</option>
                {branchOptions.map((br) => <option key={br} value={br}>{br}</option>)}
              </select>
            )}
            <select
              aria-label="Sort sections"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
              className="h-9 px-2.5 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer"
            >
              <option value="NAME_ASC">Sort: Name A–Z</option>
              <option value="YEAR_ASC">Sort: Year ↑</option>
              <option value="YEAR_DESC">Sort: Year ↓</option>
              <option value="STRENGTH_DESC">Sort: Strength ↓</option>
            </select>
            <button
              type="button"
              onClick={exportSectionsCsv}
              disabled={filteredSections.length === 0}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] px-2.5 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] hover:border-[#cbd5e1] disabled:opacity-50 whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
            >
              <Download className="w-3.5 h-3.5" aria-hidden="true" /> Export CSV
            </button>
            {filtersActive && (
              <button
                type="button"
                onClick={clearFilters}
                className="h-9 px-2.5 rounded-lg text-xs font-semibold text-[#533afd] dark:text-indigo-300 hover:bg-indigo-50 dark:hover:bg-indigo-950/50 whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
              >
                Clear filters
              </button>
            )}

            <div className="flex h-9 items-center bg-[#f6f9fc] dark:bg-[#141516] p-0.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a]">
              <button
                type="button"
                onClick={() => setViewMode("grid")}
                title="Grid View"
                aria-label="Show sections as cards"
                aria-pressed={viewMode === "grid"}
                className={`p-1.5 rounded-md transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                  viewMode === "grid"
                    ? "bg-white dark:bg-[#0f1011] text-[#533afd] dark:text-indigo-300 shadow-sm font-bold"
                    : "text-[#475569] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8]"
                }`}
              >
                <LayoutGrid className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => setViewMode("table")}
                title="Table View"
                aria-label="Show sections as a table"
                aria-pressed={viewMode === "table"}
                className={`p-1.5 rounded-md transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                  viewMode === "table"
                    ? "bg-white dark:bg-[#0f1011] text-[#533afd] dark:text-indigo-300 shadow-sm font-bold"
                    : "text-[#475569] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8]"
                }`}
              >
                <List className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            </div>

            <button
              onClick={handleOpenAddModal}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-[#533afd] hover:bg-[#442be0] px-3.5 text-xs font-semibold text-white transition-colors motion-reduce:transition-none whitespace-nowrap cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2"
            >
              <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Section
            </button>
          </div>
        </div>

        {/* Quick Category Filters */}
        <div className="flex flex-wrap items-center gap-1.5 border-t border-[#e3e8ee] dark:border-[#23252a] pt-2.5">
          <button
            type="button"
            aria-pressed={yearFilter === "ALL"}
            onClick={() => { setYearFilter("ALL"); setCurrentPage(1); }}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              yearFilter === "ALL"
                ? "bg-[#0d253d] dark:bg-[#f7f8f8] text-white dark:text-[#0d253d] shadow-sm"
                : "bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            All ({sectionList.length})
          </button>
          {yearCounts.years.map(([year, count]) => <button
            key={year}
            type="button"
            aria-pressed={yearFilter === String(year)}
            onClick={() => { setYearFilter(String(year)); setCurrentPage(1); }}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${yearFilter === String(year) ? "bg-[#533afd] text-white shadow-sm" : "bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"}`}
          >Year {year} ({count})</button>)}
          {yearCounts.unknown > 0 && <button
            type="button"
            aria-pressed={yearFilter === "UNKNOWN"}
            onClick={() => { setYearFilter("UNKNOWN"); setCurrentPage(1); }}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${yearFilter === "UNKNOWN" ? "bg-[#0d253d] text-white dark:bg-[#f7f8f8] dark:text-[#0d253d] shadow-sm" : "bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"}`}
          >Year level missing ({yearCounts.unknown})</button>}
        </div>
      </div>

      {/* 3. CONTENT AREA: GRID CARDS OR DATA MATRIX TABLE */}
      {viewMode === "grid" ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
          {paginatedSections.map((sec) => {
            const yearInt = getYearNum(sec);
            const branchLabel = (sec.branch_code || sec.branch || sec.branch_name || '').trim();

            // Year color theme
            const yearColors: Record<number, string> = {
              1: 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-800 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800',
              2: 'bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-800',
              3: 'bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border-blue-200 dark:border-blue-800',
              4: 'bg-purple-50 dark:bg-purple-950/60 text-purple-700 dark:text-purple-300 border-purple-200 dark:border-purple-800',
              5: 'bg-cyan-50 dark:bg-cyan-950/60 text-cyan-800 dark:text-cyan-300 border-cyan-200 dark:border-cyan-800',
              6: 'bg-orange-50 dark:bg-orange-950/60 text-orange-800 dark:text-orange-300 border-orange-200 dark:border-orange-800',
            };
            const yearColor = yearInt === null
              ? 'bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700'
              : yearColors[yearInt] || 'bg-indigo-50 dark:bg-indigo-950 text-indigo-700 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800';

            return (
            <div
              key={sec.id || sec.name}
              role="button"
              tabIndex={0}
              aria-label={`View timetable details for section ${sec.name}`}
              onClick={() => setSelectedSection(sec)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault();
                  setSelectedSection(sec);
                }
              }}
              className="group bg-white dark:bg-[#0f1011] p-4 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] hover:border-[#533afd]/60 dark:hover:border-indigo-400/60 hover:shadow-md transition-[border-color,box-shadow] duration-200 motion-reduce:transition-none cursor-pointer relative flex flex-col gap-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] focus-visible:ring-offset-2"
            >
              {/* Header Row: Name + Year Badge */}
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <span className="text-sm font-semibold text-[#0d253d] dark:text-[#f7f8f8] group-hover:text-[#533afd] dark:group-hover:text-indigo-300 transition-colors motion-reduce:transition-none leading-tight block truncate">
                    {sec.name}
                  </span>
                  <span className="text-[11px] text-[#475569] dark:text-[#8a8f98] font-medium block truncate mt-0.5">
                    {branchLabel || (sec.is_active === true ? "Active cohort" : sec.is_active === false ? "Inactive cohort" : "Cohort")}
                  </span>
                </div>
                <span className={`px-2 py-0.5 text-[11px] font-semibold rounded-full border shrink-0 whitespace-nowrap ${yearColor}`}>
                  {yearInt === null ? 'Year n/a' : `Year ${yearInt}`}
                </span>
              </div>

              {/* Compact Metrics */}
              <div className="flex items-center justify-between gap-2 text-[11px] font-semibold">
                <span className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-[#0d253d] dark:text-[#f7f8f8] tabular-nums whitespace-nowrap">
                  <Users className="w-3 h-3 text-[#475569] dark:text-[#8a8f98]" aria-hidden="true" />
                  {sec.strength == null ? '—' : `${sec.strength} students`}
                </span>
                <span className="text-[#0d253d] dark:text-[#f7f8f8] tabular-nums whitespace-nowrap">
                  {sec.scheduled_slots == null ? '—' : `${sec.scheduled_slots} slots`}
                </span>
              </div>

              {/* Footer */}
              <div className="pt-2.5 border-t border-[#e3e8ee] dark:border-[#23252a] flex items-center justify-between text-xs text-[#533afd] dark:text-indigo-300 font-semibold group-hover:translate-x-0.5 transition-transform motion-reduce:transition-none">
                <span>View timetable</span>
                <span aria-hidden="true">→</span>
              </div>
            </div>
            );
          })}
        </div>
      ) : (
        <div className="bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-2xl shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#f6f9fc] dark:bg-[#141516] border-b border-[#e3e8ee] dark:border-[#23252a] text-[#475569] dark:text-[#8a8f98] uppercase text-xs font-bold tracking-wider">
                <tr>
                  <th className="py-3 px-4 whitespace-nowrap">Section</th>
                  <th className="py-3 px-4 whitespace-nowrap">Year Level</th>
                  <th className="py-3 px-4 whitespace-nowrap">Students</th>
                  <th className="py-3 px-4 whitespace-nowrap">Scheduled</th>
                  <th className="py-3 px-4 whitespace-nowrap">Status</th>
                  <th className="py-3 px-4 text-right whitespace-nowrap">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-200 font-medium">
                {paginatedSections.map((sec) => {
                  const yearInt = getYearNum(sec);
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
                    <td className="py-3 px-4 align-middle whitespace-nowrap">
                      <span className="inline-flex bg-amber-50 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 px-2.5 py-0.5 rounded-md border border-amber-200 dark:border-amber-800 font-semibold whitespace-nowrap">
                        {sec.name}
                      </span>
                    </td>
                    <td className="py-3 px-4 align-middle font-medium whitespace-nowrap text-[#0d253d] dark:text-[#f7f8f8]">
                      {yearInt === null ? '—' : `Year ${yearInt}`}{sec.branch ? ` · ${sec.branch}` : ''}
                    </td>
                    <td className="py-3 px-4 align-middle font-semibold whitespace-nowrap tabular-nums">
                      <div className="inline-flex items-center gap-1.5">
                        <Users className="w-3.5 h-3.5 text-[#475569] dark:text-[#8a8f98]" aria-hidden="true" />
                        <span>{sec.strength == null ? '—' : `${sec.strength} students`}</span>
                      </div>
                    </td>
                    <td className="py-3 px-4 align-middle whitespace-nowrap tabular-nums font-medium text-[#0d253d] dark:text-[#f7f8f8]">
                      {sec.scheduled_slots == null ? '—' : `${sec.scheduled_slots} slots`}
                    </td>
                    <td className="py-3 px-4 align-middle whitespace-nowrap">
                      {sec.is_active === true ? (
                        <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-800 dark:text-emerald-300">
                          <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-emerald-600" /> Active
                        </span>
                      ) : sec.is_active === false ? (
                        <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#475569] dark:text-[#8a8f98]">
                          <span aria-hidden="true" className="w-1.5 h-1.5 rounded-full bg-slate-400" /> Inactive
                        </span>
                      ) : (
                        <span className="text-[#475569] dark:text-[#8a8f98]">—</span>
                      )}
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <div className="flex items-center justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
                        {sec.id != null && (
                          <Link
                            href={`/configure?tab=assignments&section_id=${sec.id}`}
                            className="p-2 text-[#475569] dark:text-[#8a8f98] hover:text-[#533afd] dark:hover:text-indigo-300 hover:bg-[#f6f9fc] dark:hover:bg-[#18191a] rounded-lg transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                            aria-label={`Manage assignments for section ${sec.name}`}
                            title="Manage Assignments"
                          >
                            <Layers className="w-3.5 h-3.5" aria-hidden="true" />
                          </Link>
                        )}
                        <button
                          type="button"
                          onClick={() => handleOpenEditModal(sec)}
                          className="p-2 text-[#475569] dark:text-[#8a8f98] hover:text-[#533afd] dark:hover:text-indigo-300 hover:bg-[#f6f9fc] dark:hover:bg-[#18191a] rounded-lg transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                          aria-label={`Edit section ${sec.name}`}
                          title="Edit Section"
                        >
                          <Edit className="w-3.5 h-3.5" aria-hidden="true" />
                        </button>
                        {onDeleteSection && (
                          <button
                            type="button"
                            onClick={() => void handleDeleteTableSection(sec)}
                            className="p-2 text-[#475569] dark:text-[#8a8f98] hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/40 rounded-lg transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                            aria-label={`Delete section ${sec.name}`}
                            title="Delete Section"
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
      {filteredSections.length > 0 && (
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 bg-white dark:bg-[#0f1011] p-4 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-sm text-xs font-medium">
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-[#475569] dark:text-[#8a8f98] tabular-nums">
              Showing <strong>{(currentPage - 1) * itemsPerPage + 1}</strong> to <strong>{Math.min(currentPage * itemsPerPage, filteredSections.length)}</strong> of <strong>{filteredSections.length}</strong> section cohorts
            </span>
            <select
              aria-label="Sections per page"
              value={itemsPerPage}
              onChange={(e) => setItemsPerPage(Number(e.target.value))}
              className="h-8 px-2 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] cursor-pointer"
            >
              <option value={12}>12 / page</option>
              <option value={24}>24 / page</option>
              <option value={50}>50 / page</option>
            </select>
          </div>
          {totalPages > 1 && <div className="flex items-center gap-1.5">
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
                        <span className="px-1 text-[#475569] dark:text-[#8a8f98]">…</span>
                      )}
                      <button
                        type="button"
                        onClick={() => setCurrentPage(page)}
                        className={`w-8 h-8 rounded-xl font-bold text-xs tabular-nums transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
                          currentPage === page
                            ? "bg-[#533afd] text-white shadow-sm"
                            : "bg-[#f6f9fc] dark:bg-[#141516] text-[#475569] dark:text-[#8a8f98] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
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
          </div>}
        </div>
      )}

      {/* 4. EXECUTIVE CENTERED SECTION MASTER DOSSIER MODAL */}
      <SectionDetailModal
        selectedSection={selectedSection}
        activeVersionLabel={activeVersionLabel}
        sectionSchedule={sectionSchedule}
        calendarSnapshot={calendarSnapshot}
        calendarStatus={calendarStatus}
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
