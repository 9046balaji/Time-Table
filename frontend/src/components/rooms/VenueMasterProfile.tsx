"use client";

import { confirmMasterDeletion } from '@/lib/master-delete-review';
import React, { useState, useEffect, useMemo, useRef } from "react";
import {
  Search,
  Plus,
  Edit,
  Eye,
  Trash2,
  Cpu,
  Users,
  LayoutGrid,
  List,
  CheckCircle2,
  AlertCircle,
  Building2,
  Upload,
  Download
} from "lucide-react";
import { Room, RoomScheduleEntry } from "@/lib/types";
import { timetableApi } from "@/lib/api";
import { VenueDetailModal } from "./VenueDetailModal";
import { VenueEditModal } from "./VenueEditModal";

interface VenueMasterProfileProps {
  roomList: Room[];
  initialSearch?: string;
  initialVenueId?: number | null;
  activeVersionId?: number | string;
  activeVersionLabel?: string;
  loading?: boolean;
  loadError?: string | null;
  onRetryLoad?: () => void;
  onAddRoom?: (newRoom: Partial<Room>) => Promise<void>;
  onUpdateRoom?: (id: number, updatedRoom: Partial<Room>) => Promise<void>;
  onDeleteRoom?: (id: number) => Promise<void>;
  onImportRooms?: (file: File) => Promise<void>;
  onExportRooms?: () => Promise<void>;
}

const roomTypeFor = (room: Room) => (room.room_type || room.type || "").trim().toLowerCase();
const hasPendingRoomClassification = (room: Room) =>
  ["", "unspecified", "unknown", "unclassified"].includes(roomTypeFor(room));
const roomTypeLabel = (room: Room) => {
  const type = roomTypeFor(room);
  if (hasPendingRoomClassification(room)) return "Needs classification";
  if (type === "gpu_lab" || room.gpu_capable) return "GPU Compute Rig";
  if (type === "computer_lab") return "Computer Lab";
  if (type === "virtual_room") return "Virtual Study Venue";
  if (type === "project_room") return "Project Innovation Lab";
  if (type === "activity_room") return "Activity / Seminar Hall";
  if (type === "classroom") return "Lecture Classroom";
  return type.replaceAll("_", " ");
};
const roomBlockLabel = (room: Room) => {
  const block = (room.block || "").trim();
  return !block || ["UNSPECIFIED", "UNKNOWN"].includes(block.toUpperCase())
    ? "Location not recorded"
    : block;
};

export const VenueMasterProfile: React.FC<VenueMasterProfileProps> = ({
  roomList,
  initialSearch = "",
  initialVenueId = null,
  activeVersionId,
  activeVersionLabel,
  loading = false,
  loadError = null,
  onRetryLoad,
  onAddRoom,
  onUpdateRoom,
  onDeleteRoom,
  onImportRooms,
  onExportRooms
}) => {
  const isVirtualVenue = (room: Room) => ["virtual", "virtual_room", "online", "external"].includes((room.room_type || room.type || "").trim().toLowerCase());
  const virtualScheduleLabel = (room: Room) => room.session_count !== undefined
    ? `N/A (virtual) · ${room.session_count} scheduled sessions`
    : `N/A (virtual) · ${room.occupied_slots ?? 0} scheduled periods`;
  const countLabel = (count: number) => loading ? '…' : loadError ? '—' : String(count);
  const [searchQuery, setSearchQuery] = useState(initialSearch || "");
  const [viewMode, setViewMode] = useState<"grid" | "table">("table");
  const manuallySelectedView = useRef(false);
  const [quickFilter, setQuickFilter] = useState<"ALL" | "CLASS" | "LAB" | "GPU" | "SPECIAL" | "UNCLASSIFIED">("ALL");
  const [sortBy, setSortBy] = useState<"CODE_ASC" | "CAPACITY_DESC" | "CAPACITY_ASC" | "BLOCK_ASC">("CODE_ASC");

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const compactViewport = window.matchMedia("(max-width: 1023px)");
    const applyResponsiveView = () => {
      if (!manuallySelectedView.current) setViewMode(compactViewport.matches ? "grid" : "table");
    };
    applyResponsiveView();
    compactViewport.addEventListener?.("change", applyResponsiveView);
    return () => compactViewport.removeEventListener?.("change", applyResponsiveView);
  }, []);

  useEffect(() => {
    if (initialSearch) {
      setSearchQuery(initialSearch);
    }
  }, [initialSearch]);

  // Selected Room for Centered Master Dossier Modal
  const [selectedRoom, setSelectedRoom] = useState<Room | null>(null);
  const appliedInitialVenueId = React.useRef<number | null>(null);
  useEffect(() => {
    if (initialVenueId == null || appliedInitialVenueId.current === initialVenueId) return;
    const targetRoom = roomList.find((room) => room.id === initialVenueId);
    if (targetRoom) {
      setSelectedRoom(targetRoom);
      appliedInitialVenueId.current = initialVenueId;
    }
  }, [initialVenueId, roomList]);
  const [roomSchedule, setRoomSchedule] = useState<RoomScheduleEntry[]>([]);
  const [loadingSchedule, setLoadingSchedule] = useState(false);
  const [scheduleError, setScheduleError] = useState<string | null>(null);
  const [scheduleRequestNonce, setScheduleRequestNonce] = useState(0);

  // Edit Modal State
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingRoom, setEditingRoom] = useState<Partial<Room> | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [mutationError, setMutationError] = useState<string | null>(null);
  const [bulkActionError, setBulkActionError] = useState<string | null>(null);
  const [bulkActionPending, setBulkActionPending] = useState(false);
  const importInputRef = useRef<HTMLInputElement>(null);

  const handleImportFile = async (file?: File) => {
    if (!file || !onImportRooms) return;
    setBulkActionPending(true);
    setBulkActionError(null);
    try {
      await onImportRooms(file);
    } catch (error) {
      setBulkActionError(error instanceof Error ? error.message : "Unable to import venue CSV data.");
    } finally {
      setBulkActionPending(false);
      if (importInputRef.current) importInputRef.current.value = "";
    }
  };

  const handleExport = async () => {
    if (!onExportRooms) return;
    setBulkActionPending(true);
    setBulkActionError(null);
    try {
      await onExportRooms();
    } catch (error) {
      setBulkActionError(error instanceof Error ? error.message : "Unable to export venue utilization.");
    } finally {
      setBulkActionPending(false);
    }
  };

  // Fetch room occupancy schedule whenever selectedRoom or activeVersionId changes
  useEffect(() => {
    let cancelled = false;
    if (selectedRoom && selectedRoom.code) {
      setLoadingSchedule(true);
      setScheduleError(null);
      timetableApi.getRoomTimetable(selectedRoom.code, activeVersionId)
        .then((res) => {
          if (cancelled) return;
          const payload = res.data as { entries?: RoomScheduleEntry[]; items?: RoomScheduleEntry[] } | RoomScheduleEntry[];
          const items = Array.isArray(payload) ? payload : payload.entries || payload.items || [];
          setRoomSchedule(items);
        })
        .catch(() => {
          if (cancelled) return;
          setRoomSchedule([]);
          setScheduleError("Unable to load this venue schedule. Availability has not been evaluated.");
        })
        .finally(() => {
          if (!cancelled) setLoadingSchedule(false);
        });
    } else {
      setRoomSchedule([]);
      setScheduleError(null);
    }
    return () => { cancelled = true; };
  }, [selectedRoom, activeVersionId, scheduleRequestNonce]);

  // Filtered & Sorted Rooms
  const filteredRooms = useMemo(() => {
    const compareCodes = (c1: string, c2: string) => c1.localeCompare(c2, undefined, { numeric: true });

    return roomList
      .filter((rm) => {
        if (searchQuery) {
          const q = searchQuery.toLowerCase();
          const matchCode = (rm.code || "").toLowerCase().includes(q);
          const matchBlock = (rm.block || "").toLowerCase().includes(q);
          const matchType = (rm.room_type || rm.type || "").toLowerCase().includes(q);
          const matchClassificationStatus = hasPendingRoomClassification(rm)
            && "needs classification pending unclassified".includes(q);
          const matchCap = String(rm.capacity || "").includes(q);
          const matchFloor = String(rm.floor || "").toLowerCase().includes(q);
          const matchAlias = (rm.aliases || []).some((alias) => alias.toLowerCase().includes(q));
          const matchGpu = rm.gpu_capable && 'gpu'.includes(q);
          if (!matchCode && !matchBlock && !matchType && !matchClassificationStatus && !matchCap && !matchFloor && !matchGpu && !matchAlias) return false;
        }

        const normType = roomTypeFor(rm);
        if (quickFilter === "UNCLASSIFIED") return hasPendingRoomClassification(rm);
        if (quickFilter === "CLASS") {
          return normType.includes("class") && !rm.gpu_capable;
        }
        if (quickFilter === "LAB") {
          return (normType.includes("lab") || normType.includes("computer")) && !rm.gpu_capable && !normType.includes("gpu");
        }
        if (quickFilter === "GPU") {
          return Boolean(rm.gpu_capable) || normType.includes("gpu");
        }
        if (quickFilter === "SPECIAL") {
          return normType.includes("virtual") || normType.includes("project") || normType.includes("activity") || normType.includes("seminar");
        }

        return true;
      })
      .sort((a, b) => {
        if (sortBy === "CAPACITY_DESC") {
          const diff = (b.capacity || 0) - (a.capacity || 0);
          return diff !== 0 ? diff : compareCodes(a.code || "", b.code || "");
        }
        if (sortBy === "CAPACITY_ASC") {
          const diff = (a.capacity || 0) - (b.capacity || 0);
          return diff !== 0 ? diff : compareCodes(a.code || "", b.code || "");
        }
        if (sortBy === "BLOCK_ASC") {
          const diff = (a.block || "").localeCompare(b.block || "");
          return diff !== 0 ? diff : compareCodes(a.code || "", b.code || "");
        }
        return compareCodes(a.code || "", b.code || "");
      });
  }, [roomList, searchQuery, quickFilter, sortBy]);

  // Pagination for grid/table
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 12;

  // Reset page when search, filter, or sort changes
  useEffect(() => {
    setCurrentPage(1);
  }, [searchQuery, quickFilter, sortBy, viewMode]);

  const paginatedRooms = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return filteredRooms.slice(start, start + itemsPerPage);
  }, [filteredRooms, currentPage, itemsPerPage]);

  const totalPages = Math.ceil(filteredRooms.length / itemsPerPage) || 1;

  useEffect(() => {
    setCurrentPage((page) => Math.min(page, totalPages));
  }, [totalPages]);

  // Navigation inside Modal (Prev / Next Venue)
  const currentModalIndex = useMemo(() => {
    if (!selectedRoom) return -1;
    return filteredRooms.findIndex((r) => r.id === selectedRoom.id || r.code === selectedRoom.code);
  }, [selectedRoom, filteredRooms]);

  const handlePrevModalRoom = () => {
    if (currentModalIndex > 0) {
      setSelectedRoom(filteredRooms[currentModalIndex - 1]);
    }
  };

  const handleNextModalRoom = () => {
    if (currentModalIndex < filteredRooms.length - 1) {
      setSelectedRoom(filteredRooms[currentModalIndex + 1]);
    }
  };

  const handleOpenAddModal = () => {
    setEditingRoom(null);
    setMutationError(null);
    setShowEditModal(true);
  };

  const handleOpenEditModal = (rm: Room) => {
    setEditingRoom(rm);
    setMutationError(null);
    setShowEditModal(true);
  };

  const handleSaveForm = async (payload: Partial<Room>) => {
    setIsSaving(true);
    setMutationError(null);
    try {
      if (editingRoom && editingRoom.id && onUpdateRoom) {
        await onUpdateRoom(editingRoom.id, payload);
      } else if (onAddRoom) {
        await onAddRoom(payload);
      }
      setShowEditModal(false);
      setEditingRoom(null);
    } catch (error) {
      setMutationError(error instanceof Error ? error.message : "Unable to save venue specifications.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleDeleteCurrentVenue = async (id: number) => {
    if (!onDeleteRoom) return;
    setIsDeleting(true);
    setMutationError(null);
    try {
      if (!await confirmMasterDeletion('rooms', id, `venue ${editingRoom?.code || id}`)) return;
      await onDeleteRoom(id);
      setShowEditModal(false);
      setEditingRoom(null);
      if (selectedRoom?.id === id) {
        setSelectedRoom(null);
      }
    } catch (error) {
      setMutationError(error instanceof Error ? error.message : "Unable to delete this venue.");
    } finally {
      setIsDeleting(false);
    }
  };

  const handleDeleteVenueFromList = async (room: Room) => {
    if (!onDeleteRoom || !room.id) return;
    setIsDeleting(true);
    setBulkActionError(null);
    try {
      if (!await confirmMasterDeletion("rooms", room.id, `venue ${room.code || room.id}`)) return;
      await onDeleteRoom(room.id);
      if (selectedRoom?.id === room.id) setSelectedRoom(null);
    } catch (error) {
      setBulkActionError(error instanceof Error ? error.message : "Unable to delete this venue.");
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <div className="space-y-3.5">
      {/* HEADER ACTION & SEARCH TOOLBAR */}
      <div className="bg-white dark:bg-[#0f1011] p-3.5 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="relative w-full sm:flex-1 sm:max-w-sm">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-[#64748d] dark:text-[#8a8f98]" aria-hidden="true" />
            <input
              type="text"
              aria-label="Search venues"
              placeholder="Search venue code, block, floor…"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setCurrentPage(1);
              }}
              className="w-full h-9 pl-8 pr-3 bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] rounded-lg text-xs font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] text-[#0d253d] dark:text-[#f7f8f8] placeholder:text-[#64748d] dark:placeholder:text-[#8a8f98]"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
            <input
              ref={importInputRef}
              type="file"
              accept=".csv,text/csv"
              className="sr-only"
              onChange={(event) => void handleImportFile(event.target.files?.[0])}
            />
            {onImportRooms && (
              <button
                type="button"
                disabled={bulkActionPending}
                onClick={() => importInputRef.current?.click()}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] px-2.5 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] hover:border-[#cbd5e1] dark:hover:border-[#34373e] disabled:opacity-50 transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer"
              >
                <Upload className="h-3.5 w-3.5" aria-hidden="true" /> Import CSV
              </button>
            )}
            {onExportRooms && (
              <button
                type="button"
                disabled={bulkActionPending}
                onClick={() => void handleExport()}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc] dark:bg-[#141516] px-2.5 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] hover:border-[#cbd5e1] dark:hover:border-[#34373e] disabled:opacity-50 transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" /> Export utilization
              </button>
            )}
            <select
              aria-label="Sort venues"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
              className="h-9 px-2.5 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer"
            >
              <option value="CODE_ASC">Sort: Code A–Z</option>
              <option value="CAPACITY_DESC">Sort: Capacity ↓</option>
              <option value="CAPACITY_ASC">Sort: Capacity ↑</option>
              <option value="BLOCK_ASC">Sort: Block A–Z</option>
            </select>

            <div className="flex h-9 items-center bg-[#f6f9fc] dark:bg-[#141516] p-0.5 rounded-lg border border-[#e3e8ee] dark:border-[#23252a]">
              <button
                type="button"
                onClick={() => { manuallySelectedView.current = true; setViewMode("grid"); }}
                title="Grid View"
                aria-label="Show venues as cards"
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
                onClick={() => { manuallySelectedView.current = true; setViewMode("table"); }}
                title="Table View"
                aria-label="Show venues as a table"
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
              <Plus className="w-3.5 h-3.5" aria-hidden="true" /> Add Venue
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
            All ({countLabel(roomList.length)})
          </button>
          <button
            type="button"
            onClick={() => { setQuickFilter("CLASS"); setCurrentPage(1); }}
            aria-pressed={quickFilter === "CLASS"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "CLASS"
                ? "bg-[#533afd] text-white shadow-sm"
                : "bg-[#f6f9fc] dark:bg-[#141516] text-[#64748d] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            Classrooms ({countLabel(roomList.filter((r) => (r.room_type || "").toLowerCase().includes("class") && !r.gpu_capable).length)})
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
            Computer Labs ({countLabel(roomList.filter((r) => ((r.room_type || "").toLowerCase().includes("lab") || (r.room_type || "").toLowerCase().includes("computer")) && !r.gpu_capable && !(r.room_type || "").toLowerCase().includes("gpu")).length)})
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
            <Cpu className="w-3 h-3 inline mr-1" aria-hidden="true" /> GPU Labs ({countLabel(roomList.filter((r) => r.gpu_capable || (r.room_type || "").toLowerCase().includes("gpu")).length)})
          </button>
          <button
            type="button"
            onClick={() => { setQuickFilter("SPECIAL"); setCurrentPage(1); }}
            aria-pressed={quickFilter === "SPECIAL"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "SPECIAL"
                ? "bg-[#533afd] text-white shadow-sm"
                : "bg-[#f6f9fc] dark:bg-[#141516] text-[#64748d] dark:text-[#8a8f98] border border-[#e3e8ee] dark:border-[#23252a] hover:text-[#0d253d] dark:hover:text-[#f7f8f8]"
            }`}
          >
            Special / Virtual ({countLabel(roomList.filter((r) => ["virtual", "project", "activity", "seminar"].some((k) => (r.room_type || "").toLowerCase().includes(k))).length)})
          </button>
          <button
            type="button"
            onClick={() => { setQuickFilter("UNCLASSIFIED"); setCurrentPage(1); }}
            aria-pressed={quickFilter === "UNCLASSIFIED"}
            className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors motion-reduce:transition-none shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] ${
              quickFilter === "UNCLASSIFIED"
                ? "bg-amber-700 text-white shadow-sm"
                : "bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800/70"
            }`}
          >
            Needs classification ({countLabel(roomList.filter(hasPendingRoomClassification).length)})
          </button>
        </div>
      </div>

      {bulkActionError && (
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs font-semibold text-red-700 dark:border-red-900 dark:bg-red-950/50 dark:text-red-300">
          {bulkActionError}
        </div>
      )}

      {loading && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4" aria-label="Loading venues">
          {Array.from({ length: 8 }, (_, index) => <div key={index} className="h-48 animate-pulse motion-reduce:animate-none rounded-xl bg-slate-200 dark:bg-slate-800" />)}
        </div>
      )}

      {!loading && loadError && (
        <div role="alert" className="flex flex-col items-start gap-3 rounded-2xl border border-red-200 bg-red-50 p-5 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{loadError}</span>
          </div>
          {onRetryLoad && <button onClick={onRetryLoad} className="rounded-xl bg-red-600 px-4 py-2 text-xs font-bold text-white">Retry venue data</button>}
        </div>
      )}

      {!loading && !loadError && filteredRooms.length === 0 && (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center dark:border-slate-700 dark:bg-slate-900">
          <Building2 className="mx-auto h-8 w-8 text-slate-400" />
          <h3 className="mt-3 text-sm font-semibold text-slate-900 dark:text-white">No venues match this view</h3>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Clear the search or filter, or register a new venue.</p>
        </div>
      )}

      {/* 3. CONTENT AREA: GRID CARDS OR DATA MATRIX TABLE */}
      {!loading && !loadError && filteredRooms.length > 0 && (viewMode === "grid" ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
          {paginatedRooms.map((rm) => {
            const isGpu = Boolean(rm.gpu_capable);
            const cap = rm.capacity;

            const pendingClassification = hasPendingRoomClassification(rm);
            const venueType = roomTypeLabel(rm);

            return (
              <div
                key={rm.id || rm.code}
                role="button"
                tabIndex={0}
                onClick={() => setSelectedRoom(rm)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    setSelectedRoom(rm);
                  }
                }}
                className="group bg-white dark:bg-[#0f1011] p-4 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] hover:border-[#533afd]/60 dark:hover:border-indigo-400/60 hover:shadow-md transition-[border-color,box-shadow] duration-200 motion-reduce:transition-none cursor-pointer relative flex flex-col justify-between min-h-[200px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
              >
                <div>
                  {/* Header Tag */}
                  <div className="flex justify-between items-start mb-2">
                    <span className="text-xs font-semibold text-[#533afd] dark:text-indigo-300 bg-indigo-50/70 dark:bg-indigo-950/60 px-2.5 py-0.5 rounded-lg border border-indigo-200/80 dark:border-indigo-800/70 font-mono">
                      ROOM {rm.code}
                    </span>

                    {isGpu ? (
                      <span className="inline-flex items-center gap-1 text-xs font-bold text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 rounded-md border border-amber-200 dark:border-amber-800">
                        <Cpu className="w-3 h-3 text-amber-600" aria-hidden="true" /> GPU Compute Rig
                      </span>
                    ) : (
                      <span className={`text-xs font-semibold px-2 py-0.5 rounded-md border ${pendingClassification
                        ? "text-amber-800 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/50 border-amber-200 dark:border-amber-800"
                        : "text-[#64748d] dark:text-[#8a8f98] border-transparent"
                      }`}>
                        {venueType}
                      </span>
                    )}
                  </div>

                  <h3 className="font-semibold text-[#0d253d] dark:text-[#f7f8f8] text-base group-hover:text-[#533afd] dark:group-hover:text-indigo-300 transition-colors motion-reduce:transition-none">
                    {roomBlockLabel(rm)}
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    {rm.floor ? `Floor ${rm.floor}` : "Floor not recorded"} • {rm.is_available === false ? "Unavailable" : "Available"}
                  </p>
                  {!!rm.aliases?.length && (
                    <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                      <span className="font-semibold">Also known as:</span> {rm.aliases.join(", ")}
                    </p>
                  )}

                  {/* Seat Specs Pill & Live Occupancy Load */}
                  <div className="mt-3.5 space-y-2">
                    <div className="flex items-center justify-between text-xs font-bold">
                      <div className="flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700">
                        <Users className="w-3.5 h-3.5 text-slate-500" aria-hidden="true" />
                        <span>{isVirtualVenue(rm) ? "N/A (virtual capacity)" : `${cap} Seats`}</span>
                      </div>

                      {rm.occupied_slots !== undefined && isVirtualVenue(rm) && (
                        <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-600 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300">
                          <span>{virtualScheduleLabel(rm)}</span>
                        </div>
                      )}
                      {rm.occupied_slots !== undefined && !isVirtualVenue(rm) && (
                        <div className={`flex items-center gap-1 px-2 py-0.5 rounded-lg text-xs font-semibold border ${
                          rm.occupied_slots === 0
                            ? 'bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400 border-slate-200 dark:border-slate-700'
                            : rm.occupied_slots > 48
                            ? 'bg-amber-50 dark:bg-amber-950/70 text-amber-700 dark:text-amber-300 border-amber-200 dark:border-amber-800'
                            : 'bg-emerald-50 dark:bg-emerald-950/70 text-emerald-700 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800'
                        }`}>
                          <CheckCircle2 className="w-3 h-3 text-emerald-600" />
                          <span>{rm.occupied_slots}/48 Slots ({rm.utilization_pct ?? 0}%)</span>
                        </div>
                      )}
                    </div>

                    {/* Progress Bar */}
                    {rm.occupied_slots !== undefined && !isVirtualVenue(rm) && (
                      <div className="w-full bg-slate-100 dark:bg-slate-800 h-1.5 rounded-full overflow-hidden">
                        <div
                          className={`h-full rounded-full transition-[width] duration-300 motion-reduce:transition-none ${
                            rm.occupied_slots > 48
                              ? 'bg-amber-500'
                              : rm.occupied_slots >= 40
                              ? 'bg-blue-600'
                              : rm.occupied_slots > 0
                              ? 'bg-emerald-500'
                              : 'bg-slate-300 dark:bg-slate-700'
                          }`}
                          style={{ width: `${Math.min(100, rm.utilization_pct ?? 0)}%` }}
                        />
                      </div>
                    )}
                  </div>
                </div>

                {/* Action Hint */}
                <div className="mt-4 pt-2.5 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-xs text-emerald-700 dark:text-emerald-400 font-bold group-hover:translate-x-0.5 transition-transform">
                  <span>Inspect Occupancy & Specs</span>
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
                  <th className="py-3.5 px-4">Room Code</th>
                  <th className="py-3.5 px-4">Aliases</th>
                  <th className="py-3.5 px-4">Venue Type</th>
                  <th className="py-3.5 px-4">Block & Floor</th>
                  <th className="py-3.5 px-4">Capacity</th>
                  <th className="py-3.5 px-4">Weekly Occupancy</th>
                  <th className="py-3.5 px-4">Hardware Capability</th>
                  <th className="py-3.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-200 font-medium">
                {paginatedRooms.map((rm) => {
                  const isGpu = Boolean(rm.gpu_capable);
                  const pendingClassification = hasPendingRoomClassification(rm);
                  const venueType = roomTypeLabel(rm);

                  return (
                    <tr
                      key={rm.id || rm.code}
                      onClick={() => setSelectedRoom(rm)}
                      className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors cursor-pointer"
                    >
                      <td className="py-3.5 px-4 font-bold text-slate-900 dark:text-white">
                        <span className="bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 px-2 py-1 rounded-lg border border-emerald-200 dark:border-emerald-800 font-mono">
                          {rm.code}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 text-slate-500 dark:text-slate-400">
                        {rm.aliases?.length ? rm.aliases.join(", ") : "—"}
                      </td>
                      <td className="py-3.5 px-4">
                        <span className={`font-semibold ${pendingClassification
                          ? "text-amber-800 dark:text-amber-300"
                          : "text-slate-800 dark:text-slate-200"
                        }`}>
                          {venueType}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 text-slate-500 dark:text-slate-400">
                        {roomBlockLabel(rm)} ({rm.floor ? `Fl. ${rm.floor}` : "floor not recorded"})
                      </td>
                      <td className="py-3.5 px-4 font-bold">
                        <div className="flex items-center gap-1.5">
                          <Users className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400" />
                          <span>{isVirtualVenue(rm) ? 'N/A (virtual capacity)' : `${rm.capacity} seats`}</span>
                        </div>
                      </td>
                      <td className="py-3.5 px-4 font-bold">
                        <div className="flex flex-col gap-0.5">
                          <span className="text-xs text-slate-900 dark:text-white font-semibold">
                            {rm.occupied_slots === undefined ? '—' : isVirtualVenue(rm) ? virtualScheduleLabel(rm) : `${rm.occupied_slots} / 48 slots`}
                          </span>
                          {rm.utilization_pct !== undefined && !isVirtualVenue(rm) && (
                            <span className={`text-xs font-bold ${
                              rm.occupied_slots && rm.occupied_slots > 48 ? 'text-amber-700' : 'text-slate-500'
                            }`}>
                              {rm.utilization_pct}% utilization
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="py-3.5 px-4">
                        {isGpu ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-bold bg-amber-50 dark:bg-amber-950 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                            <Cpu className="w-3 h-3 text-amber-600" /> GPU Compute Rig
                          </span>
                        ) : (
                          <span className="text-slate-500 dark:text-slate-400 text-xs">{pendingClassification ? "Hardware not verified" : "Standard Rig"}</span>
                        )}
                      </td>
                      <td className="py-3.5 px-4 text-right">
                        <div className="flex items-center justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
                          <button
                            type="button"
                            onClick={() => setSelectedRoom(rm)}
                            className="p-2 text-[#64748d] dark:text-[#8a8f98] hover:text-[#533afd] dark:hover:text-indigo-300 hover:bg-[#f6f9fc] dark:hover:bg-[#18191a] rounded-lg transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                            aria-label={`View details for venue ${rm.code}`}
                            title="View Venue Details"
                          >
                            <Eye className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleOpenEditModal(rm)}
                            className="p-2 text-[#64748d] dark:text-[#8a8f98] hover:text-[#533afd] dark:hover:text-indigo-300 hover:bg-[#f6f9fc] dark:hover:bg-[#18191a] rounded-lg transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                            aria-label={`Edit venue ${rm.code}`}
                            title="Edit Venue"
                          >
                            <Edit className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                          {onDeleteRoom && (
                            <button
                              type="button"
                              onClick={(event) => { event.stopPropagation(); void handleDeleteVenueFromList(rm); }}
                              className="p-2 text-[#64748d] dark:text-[#8a8f98] hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/40 rounded-lg transition-colors motion-reduce:transition-none cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
                              aria-label={`Delete venue ${rm.code}`}
                              title="Delete Venue"
                              disabled={isDeleting}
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
      ))}

      {/* Pagination Controls */}
      {!loading && !loadError && totalPages > 1 && (
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 bg-white dark:bg-[#0f1011] p-4 rounded-2xl border border-[#e3e8ee] dark:border-[#23252a] shadow-sm text-xs font-medium">
          <span className="text-[#64748d] dark:text-[#8a8f98] tabular-nums">
            Showing <strong>{(currentPage - 1) * itemsPerPage + 1}</strong> to <strong>{Math.min(currentPage * itemsPerPage, filteredRooms.length)}</strong> of <strong>{filteredRooms.length}</strong> active department venues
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

      {/* 4. EXECUTIVE CENTERED VENUE MASTER DOSSIER MODAL */}
      <VenueDetailModal
        selectedRoom={selectedRoom}
        activeVersionLabel={activeVersionLabel}
        roomSchedule={roomSchedule}
        loadingSchedule={loadingSchedule}
        scheduleError={scheduleError}
        onRetrySchedule={() => setScheduleRequestNonce((nonce) => nonce + 1)}
        currentModalIndex={currentModalIndex}
        totalRooms={filteredRooms.length}
        onPrevRoom={handlePrevModalRoom}
        onNextRoom={handleNextModalRoom}
        onClose={() => setSelectedRoom(null)}
        onOpenEdit={(rm) => {
          setSelectedRoom(null);
          handleOpenEditModal(rm);
        }}
      />

      {/* 5. ULTRA-PREMIUM ADD / EDIT VENUE MODAL */}
      <VenueEditModal
        isOpen={showEditModal}
        editingRoom={editingRoom}
        onClose={() => {
          setShowEditModal(false);
          setEditingRoom(null);
        }}
        onSave={handleSaveForm}
        onDelete={handleDeleteCurrentVenue}
        isSaving={isSaving}
        isDeleting={isDeleting}
        mutationError={mutationError}
      />
    </div>
  );
};
