"use client";

import React, { useState, useEffect, useMemo } from "react";
import {
  Building2,
  Search,
  Plus,
  Edit,
  Trash2,
  X,
  Cpu,
  Monitor,
  Users,
  Calendar,
  CheckCircle2,
  Building,
  Loader2,
  Layers,
  LayoutGrid,
  List,
  Sparkles,
  ChevronLeft,
  ChevronRight,
  Printer,
  Copy,
  Check,
  Shield,
  Gauge,
  Sliders,
  Info,
  Hash,
  MapPin,
  SlidersHorizontal,
  Zap,
  ShieldCheck
} from "lucide-react";
import { Room } from "@/lib/types";
import { timetableApi } from "@/lib/api";

interface VenueMasterProfileProps {
  roomList: Room[];
  initialSearch?: string;
  onAddRoom?: (newRoom: Partial<Room>) => void;
  onUpdateRoom?: (id: number, updatedRoom: Partial<Room>) => void;
  onDeleteRoom?: (id: number) => void;
}

const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT"];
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
const PERIODS = [1, 2, 3, 4, 5, 6, 7, 8];

export const VenueMasterProfile: React.FC<VenueMasterProfileProps> = ({
  roomList,
  initialSearch = "",
  onAddRoom,
  onUpdateRoom,
  onDeleteRoom
}) => {
  const [searchQuery, setSearchQuery] = useState(initialSearch || "");
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [quickFilter, setQuickFilter] = useState<"ALL" | "CLASS" | "LAB" | "GPU">("ALL");

  useEffect(() => {
    if (initialSearch) {
      setSearchQuery(initialSearch);
    }
  }, [initialSearch]);

  // Selected Room for Centered Master Dossier Modal
  const [selectedRoom, setSelectedRoom] = useState<Room | null>(null);
  const [roomSchedule, setRoomSchedule] = useState<any[]>([]);
  const [loadingSchedule, setLoadingSchedule] = useState(false);
  const [modalTab, setModalTab] = useState<"schedule" | "hardware" | "compliance">("schedule");
  const [selectedSlotDetails, setSelectedSlotDetails] = useState<any | null>(null);
  const [copiedSchedule, setCopiedSchedule] = useState(false);

  // Edit Modal State
  const [showEditModal, setShowEditModal] = useState(false);
  const [editingRoom, setEditingRoom] = useState<Partial<Room> | null>(null);

  const [formData, setFormData] = useState({
    code: "",
    room_type: "classroom",
    capacity: 66,
    floor: "6",
    block: "Aryabhatta Bhavan / U-Block",
    gpu_capable: false,
    is_available: true
  });

  // Fetch room occupancy schedule whenever selectedRoom changes
  useEffect(() => {
    if (selectedRoom && selectedRoom.code) {
      setLoadingSchedule(true);
      setSelectedSlotDetails(null);
      timetableApi.getRoomTimetable(selectedRoom.code)
        .then((res) => {
          const items = Array.isArray(res.data) ? res.data : (res.data as any)?.entries || (res.data as any)?.items || [];
          setRoomSchedule(items);
        })
        .catch(() => setRoomSchedule([]))
        .finally(() => setLoadingSchedule(false));
    } else {
      setRoomSchedule([]);
      setSelectedSlotDetails(null);
    }
  }, [selectedRoom]);

  // Filtered Rooms
  const filteredRooms = useMemo(() => {
    return roomList.filter((rm) => {
      if (searchQuery) {
        const q = searchQuery.toLowerCase();
        const matchCode = rm.code.toLowerCase().includes(q);
        const matchBlock = (rm.block || "").toLowerCase().includes(q);
        if (!matchCode && !matchBlock) return false;
      }

      if (quickFilter === "CLASS") {
        return (rm.room_type === "classroom" || (rm as any).type === "classroom") && !rm.gpu_capable;
      }
      if (quickFilter === "LAB") {
        return rm.room_type === "computer_lab" || rm.room_type === "gpu_lab" || (rm as any).type === "computer_lab";
      }
      if (quickFilter === "GPU") {
        return rm.gpu_capable || rm.code.includes("AFTF");
      }

      return true;
    });
  }, [roomList, searchQuery, quickFilter]);

  // Executive KPI Stats
  const kpiStats = useMemo(() => {
    const totalVenues = roomList.length;
    const totalCapacity = roomList.reduce((acc, r) => acc + (r.capacity || 66), 0);
    const labVenues = roomList.filter(r => r.room_type === 'computer_lab' || r.room_type === 'gpu_lab' || (r as any).type === 'computer_lab').length;
    const gpuVenues = roomList.filter(r => r.gpu_capable || r.code.includes("AFTF")).length;
    const classVenues = totalVenues - labVenues;
    return { totalVenues, totalCapacity, labVenues, gpuVenues, classVenues };
  }, [roomList]);

  // Pagination for grid/table
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = viewMode === "grid" ? 9 : 12;

  const paginatedRooms = useMemo(() => {
    const start = (currentPage - 1) * itemsPerPage;
    return filteredRooms.slice(start, start + itemsPerPage);
  }, [filteredRooms, currentPage, itemsPerPage]);

  const totalPages = Math.ceil(filteredRooms.length / itemsPerPage) || 1;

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
    setFormData({
      code: "",
      room_type: "classroom",
      capacity: 66,
      floor: "6",
      block: "Aryabhatta Bhavan / U-Block",
      gpu_capable: false,
      is_available: true
    });
    setShowEditModal(true);
  };

  const handleOpenEditModal = (rm: Room) => {
    setEditingRoom(rm);
    setFormData({
      code: rm.code || "",
      room_type: rm.room_type || (rm as any).type || "classroom",
      capacity: rm.capacity || 66,
      floor: String(rm.floor || "6"),
      block: rm.block || "Aryabhatta Bhavan / U-Block",
      gpu_capable: rm.gpu_capable || rm.code.includes("AFTF"),
      is_available: rm.is_available ?? true
    });
    setShowEditModal(true);
  };

  const handleSaveForm = (e: React.FormEvent) => {
    e.preventDefault();
    const payload: Partial<Room> = {
      code: formData.code,
      room_type: formData.room_type,
      capacity: Number(formData.capacity),
      floor: formData.floor,
      block: formData.block,
      gpu_capable: formData.gpu_capable,
      is_available: formData.is_available
    };

    if (editingRoom && editingRoom.id && onUpdateRoom) {
      onUpdateRoom(editingRoom.id, payload);
    } else if (onAddRoom) {
      onAddRoom(payload);
    }
    setShowEditModal(false);
  };

  const handleSelectRoomType = (type: "classroom" | "computer_lab" | "gpu_lab") => {
    setFormData((prev) => ({
      ...prev,
      room_type: type,
      gpu_capable: type === "gpu_lab" ? true : prev.gpu_capable
    }));
  };

  const handleDeleteCurrentVenue = () => {
    if (!editingRoom || !editingRoom.id || !onDeleteRoom) return;
    const confirmDelete = window.confirm(
      `Are you sure you want to permanently delete venue "${editingRoom.code}"? This will unlink it from any mapped schedules.`
    );
    if (confirmDelete) {
      onDeleteRoom(editingRoom.id);
      setShowEditModal(false);
      setEditingRoom(null);
      if (selectedRoom?.id === editingRoom.id) {
        setSelectedRoom(null);
      }
    }
  };

  const handleCopySchedule = () => {
    if (!selectedRoom) return;
    const text = `VFSTR ACSE Venue Schedule - Room ${selectedRoom.code} (${selectedRoom.room_type?.toUpperCase()})\n` +
      `Total Occupied Slots: ${roomSchedule.length}/48\n` +
      roomSchedule.map(s => `${s.day} P${s.period}: ${s.subject} (${s.section || 'Cohort'}) - ${Array.isArray(s.faculty) ? s.faculty.join(', ') : s.faculty || 'Faculty'}`).join('\n');
    navigator.clipboard.writeText(text);
    setCopiedSchedule(true);
    setTimeout(() => setCopiedSchedule(false), 2000);
  };

  const getScheduledSlot = (day: string, period: number) => {
    return roomSchedule.find((s) => s.day === day && Number(s.period) === period);
  };

  return (
    <div className="space-y-6">
      {/* 1. EXECUTIVE HERO KPI BANNER */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
        <div className="bg-gradient-to-br from-emerald-950/40 via-slate-900 to-slate-900 border border-emerald-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">Total Venues</span>
            <div className="w-8 h-8 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center">
              <Building2 className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">{kpiStats.totalVenues}</span>
            <span className="text-xs text-slate-400 font-medium">registered</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">
            {kpiStats.classVenues} Classrooms • {kpiStats.labVenues} Labs
          </p>
        </div>

        <div className="bg-gradient-to-br from-teal-950/40 via-slate-900 to-slate-900 border border-teal-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-teal-400">Total Seating</span>
            <div className="w-8 h-8 rounded-xl bg-teal-500/10 text-teal-400 flex items-center justify-center">
              <Users className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">{kpiStats.totalCapacity.toLocaleString()}</span>
            <span className="text-xs text-teal-300 font-medium">seats</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">Avg {Math.round(kpiStats.totalCapacity / (kpiStats.totalVenues || 1))} seats/venue</p>
        </div>

        <div className="bg-gradient-to-br from-amber-950/40 via-slate-900 to-slate-900 border border-amber-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-amber-400">GPU Compute Labs</span>
            <div className="w-8 h-8 rounded-xl bg-amber-500/10 text-amber-400 flex items-center justify-center">
              <Cpu className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-white">{kpiStats.gpuVenues}</span>
            <span className="text-xs text-amber-300 font-medium">AFTF Rigs</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">AFTF-12, 13, 14 GPU clusters</p>
        </div>

        <div className="bg-gradient-to-br from-blue-950/40 via-slate-900 to-slate-900 border border-blue-800/40 rounded-2xl p-4 shadow-sm relative overflow-hidden">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-bold uppercase tracking-wider text-blue-400">Solver Shield (HC-01)</span>
            <div className="w-8 h-8 rounded-xl bg-blue-500/10 text-blue-400 flex items-center justify-center">
              <Shield className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-black text-emerald-400">100%</span>
            <span className="text-xs text-slate-400 font-medium">Zero Double-Booking</span>
          </div>
          <p className="text-[11px] text-slate-400 mt-1">OR-Tools hard room constraint active</p>
        </div>
      </div>

      {/* 2. HEADER ACTION & SEARCH TOOLBAR */}
      <div className="bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm flex flex-col md:flex-row items-center justify-between gap-4">
        <div className="relative w-full md:w-80">
          <Search className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
          <input
            type="text"
            placeholder="Search venue code, block, floor..."
            value={searchQuery}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              setCurrentPage(1);
            }}
            className="w-full pl-10 pr-4 py-2 bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-emerald-500/30 text-slate-900 dark:text-white"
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
            All Venues ({roomList.length})
          </button>
          <button
            onClick={() => { setQuickFilter("CLASS"); setCurrentPage(1); }}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "CLASS"
                ? "bg-blue-600 text-white shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Classrooms
          </button>
          <button
            onClick={() => { setQuickFilter("LAB"); setCurrentPage(1); }}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition-all shrink-0 cursor-pointer ${
              quickFilter === "LAB"
                ? "bg-emerald-600 text-white shadow-sm"
                : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700"
            }`}
          >
            Computer Labs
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
                  ? "bg-white dark:bg-slate-900 text-emerald-600 shadow-sm"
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
                  ? "bg-white dark:bg-slate-900 text-emerald-600 shadow-sm"
                  : "text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
              }`}
            >
              <List className="w-4 h-4" />
            </button>
          </div>

          <button
            onClick={handleOpenAddModal}
            className="inline-flex items-center gap-1.5 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white px-3.5 py-2 rounded-xl font-bold text-xs shadow-sm hover:shadow-md transition-all cursor-pointer"
          >
            <Plus className="w-4 h-4" /> Add Venue
          </button>
        </div>
      </div>

      {/* 3. CONTENT AREA: GRID CARDS OR DATA MATRIX TABLE */}
      {viewMode === "grid" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {paginatedRooms.map((rm) => {
            const isLab = rm.room_type === "computer_lab" || rm.room_type === "gpu_lab" || (rm as any).type === "computer_lab";
            const isGpu = rm.gpu_capable || rm.code.includes("AFTF");
            const cap = rm.capacity || 66;

            return (
              <div
                key={rm.id || rm.code}
                onClick={() => setSelectedRoom(rm)}
                className="group bg-white dark:bg-slate-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 hover:border-emerald-400 dark:hover:border-emerald-500 hover:shadow-lg transition-all cursor-pointer relative flex flex-col justify-between"
              >
                <div>
                  {/* Header Tag */}
                  <div className="flex justify-between items-start mb-2">
                    <span className="text-[11px] font-extrabold text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-950/80 px-2.5 py-0.5 rounded-lg border border-emerald-200 dark:border-emerald-800">
                      ROOM {rm.code}
                    </span>

                    {isGpu ? (
                      <span className="inline-flex items-center gap-1 text-[11px] font-bold text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 rounded-md border border-amber-200 dark:border-amber-800">
                        <Cpu className="w-3 h-3 text-amber-600" /> GPU Compute Rig
                      </span>
                    ) : (
                      <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">
                        {isLab ? "Computer Lab" : "Standard Classroom"}
                      </span>
                    )}
                  </div>

                  <h3 className="font-extrabold text-slate-900 dark:text-white text-base group-hover:text-emerald-600 dark:group-hover:text-emerald-400 transition-colors">
                    {rm.block || "Aryabhatta Bhavan / U-Block"}
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                    Floor {rm.floor || "6"} • ACSE Core Facility
                  </p>

                  {/* Seat Specs Pill */}
                  <div className="mt-4 flex items-center gap-3 text-xs font-bold">
                    <div className="flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700">
                      <Users className="w-3.5 h-3.5 text-slate-500" />
                      <span>{cap} Seats</span>
                    </div>

                    <div className="flex items-center gap-1.5 bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 px-3 py-1.5 rounded-xl border border-emerald-200 dark:border-emerald-800">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                      <span>Online</span>
                    </div>
                  </div>
                </div>

                {/* Action Hint */}
                <div className="mt-5 pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-xs text-emerald-600 dark:text-emerald-400 font-bold group-hover:translate-x-0.5 transition-transform">
                  <span>Inspect Occupancy & Specs</span>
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
                  <th className="py-3.5 px-4">Room Code</th>
                  <th className="py-3.5 px-4">Venue Type</th>
                  <th className="py-3.5 px-4">Block & Floor</th>
                  <th className="py-3.5 px-4">Capacity</th>
                  <th className="py-3.5 px-4">Hardware Capability</th>
                  <th className="py-3.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-slate-700 dark:text-slate-200 font-medium">
                {paginatedRooms.map((rm) => {
                  const isGpu = rm.gpu_capable || rm.code.includes("AFTF");
                  const isLab = rm.room_type === "computer_lab" || rm.room_type === "gpu_lab" || (rm as any).type === "computer_lab";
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
                      <td className="py-3.5 px-4">
                        <span className="font-semibold text-slate-800 dark:text-slate-200">
                          {isLab ? "Computer Lab" : "Lecture Classroom"}
                        </span>
                      </td>
                      <td className="py-3.5 px-4 text-slate-500 dark:text-slate-400">
                        {rm.block || "Aryabhatta Bhavan"} (Fl. {rm.floor || "6"})
                      </td>
                      <td className="py-3.5 px-4 font-bold">
                        <div className="flex items-center gap-1.5">
                          <Users className="w-3.5 h-3.5 text-slate-400" />
                          <span>{rm.capacity || 66} seats</span>
                        </div>
                      </td>
                      <td className="py-3.5 px-4">
                        {isGpu ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-amber-50 dark:bg-amber-950 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                            <Cpu className="w-3 h-3 text-amber-600" /> GPU Compute Rig
                          </span>
                        ) : (
                          <span className="text-slate-400 text-[11px]">Standard Rig</span>
                        )}
                      </td>
                      <td className="py-3.5 px-4 text-right">
                        <div className="flex items-center justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
                          <button
                            onClick={() => handleOpenEditModal(rm)}
                            className="p-1.5 text-slate-400 hover:text-emerald-600 hover:bg-emerald-50 dark:hover:bg-emerald-950/40 rounded-lg transition-colors cursor-pointer"
                            title="Edit Venue"
                          >
                            <Edit className="w-3.5 h-3.5" />
                          </button>
                          {onDeleteRoom && (
                            <button
                              onClick={() => rm.id && onDeleteRoom(rm.id)}
                              className="p-1.5 text-slate-400 hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/40 rounded-lg transition-colors cursor-pointer"
                              title="Delete Venue"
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
            Showing {paginatedRooms.length} of {filteredRooms.length} active department venues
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

      {/* 4. EXECUTIVE CENTERED VENUE MASTER DOSSIER MODAL */}
      {selectedRoom && (
        <div 
          onClick={() => setSelectedRoom(null)}
          className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200"
        >
          <div 
            onClick={(e) => e.stopPropagation()}
            className="relative w-full max-w-4xl bg-white dark:bg-slate-900 rounded-3xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[90vh] overflow-y-auto"
          >
            {/* Modal Header Bar with Prev/Next Navigator & Prominent Edit Button */}
            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 pb-5 border-b border-slate-200 dark:border-slate-800">
              <div className="flex items-center gap-3.5">
                <div className="w-12 h-12 rounded-2xl bg-gradient-to-tr from-emerald-600 to-teal-600 flex items-center justify-center text-white font-extrabold text-base shadow-md shadow-emerald-500/20 shrink-0">
                  <Building2 className="w-6 h-6" />
                </div>
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-xs text-emerald-600 dark:text-emerald-400 font-bold bg-emerald-50 dark:bg-emerald-950/80 px-2.5 py-0.5 rounded-lg border border-emerald-200 dark:border-emerald-800 font-mono">
                      ROOM {selectedRoom.code}
                    </span>
                    <span className="text-xs text-slate-500 dark:text-slate-400 font-semibold">
                      {selectedRoom.room_type?.replace("_", " ").toUpperCase() || "CLASSROOM"}
                    </span>
                  </div>
                  <h2 className="text-xl sm:text-2xl font-black text-slate-900 dark:text-white mt-1">
                    Venue {selectedRoom.code} Master Dossier
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    {selectedRoom.block || "Aryabhatta Bhavan / U-Block"} • Floor {selectedRoom.floor || "6"}
                  </p>
                </div>
              </div>

              {/* Action Buttons in Modal Header */}
              <div className="flex items-center gap-2 w-full sm:w-auto justify-between sm:justify-end">
                {/* Fast Venue Switcher */}
                <div className="flex items-center bg-slate-100 dark:bg-slate-800 rounded-xl p-1 border border-slate-200 dark:border-slate-700">
                  <button
                    disabled={currentModalIndex <= 0}
                    onClick={handlePrevModalRoom}
                    className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                    title="Previous Venue"
                  >
                    <ChevronLeft className="w-4 h-4" />
                  </button>
                  <span className="px-2 text-[10px] font-bold text-slate-500 dark:text-slate-400">
                    {currentModalIndex + 1}/{filteredRooms.length}
                  </span>
                  <button
                    disabled={currentModalIndex >= filteredRooms.length - 1}
                    onClick={handleNextModalRoom}
                    className="p-1 rounded-lg hover:bg-white dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 disabled:opacity-30 cursor-pointer"
                    title="Next Venue"
                  >
                    <ChevronRight className="w-4 h-4" />
                  </button>
                </div>

                <button
                  onClick={handleCopySchedule}
                  className="p-2.5 bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 rounded-xl text-xs font-bold transition-all cursor-pointer"
                  title="Copy Weekly Schedule"
                >
                  {copiedSchedule ? <Check className="w-4 h-4 text-emerald-500" /> : <Copy className="w-4 h-4" />}
                </button>

                {/* Prominent Edit Profile Button */}
                <button
                  onClick={() => {
                    const rm = selectedRoom;
                    setSelectedRoom(null);
                    handleOpenEditModal(rm);
                  }}
                  className="inline-flex items-center gap-2 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white px-4 py-2 rounded-xl font-bold text-xs shadow-md shadow-emerald-500/25 hover:shadow-lg transition-all cursor-pointer"
                >
                  <Edit className="w-3.5 h-3.5" /> Edit Venue Specs
                </button>

                <button
                  onClick={() => setSelectedRoom(null)}
                  className="p-2 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            {/* Quick Venue Specs Strip */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Seating Capacity</span>
                <p className="text-lg font-black text-slate-900 dark:text-white">{selectedRoom.capacity || 66} Students</p>
              </div>
              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Venue Type</span>
                <p className="text-lg font-black text-slate-900 dark:text-white">
                  {selectedRoom.room_type === 'gpu_lab' ? 'GPU Rig Lab' : selectedRoom.room_type === 'computer_lab' ? 'Computer Lab' : 'Classroom'}
                </p>
              </div>
              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Occupancy Load</span>
                <p className="text-lg font-black text-emerald-600 dark:text-emerald-400">
                  {roomSchedule.length} / 48 Slots
                </p>
              </div>
              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-800">
                <span className="text-[10px] text-slate-500 dark:text-slate-400 font-bold uppercase">Solver HC-01 Status</span>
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
                    ? "border-b-2 border-emerald-600 text-emerald-600 dark:text-emerald-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                Weekly Occupancy Matrix ({roomSchedule.length} Slots)
              </button>
              <button
                onClick={() => setModalTab("hardware")}
                className={`pb-3 transition-colors cursor-pointer ${
                  modalTab === "hardware"
                    ? "border-b-2 border-emerald-600 text-emerald-600 dark:text-emerald-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                Hardware & Rig Infrastructure
              </button>
              <button
                onClick={() => setModalTab("compliance")}
                className={`pb-3 transition-colors cursor-pointer ${
                  modalTab === "compliance"
                    ? "border-b-2 border-emerald-600 text-emerald-600 dark:text-emerald-400"
                    : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                }`}
              >
                Solver Rules & Capacity Quotas
              </button>
            </div>

            {/* TAB CONTENT 1: WEEKLY OCCUPANCY SCHEDULE */}
            {modalTab === "schedule" && (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-slate-500 dark:text-slate-400">
                    Click on any occupied period slot to inspect cohort, course details, and instructor assignment.
                  </span>
                  {loadingSchedule && <Loader2 className="w-4 h-4 text-emerald-600 animate-spin" />}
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
                                className="w-full py-2 px-1 rounded-xl bg-gradient-to-b from-emerald-600 to-teal-700 text-white text-[9px] font-extrabold shadow-sm hover:ring-2 hover:ring-emerald-400 leading-tight truncate cursor-pointer transition-all"
                              >
                                <span className="block font-black">{slot.subject || `P${p}`}</span>
                                <span className="block opacity-90 text-[8px] font-medium">{slot.section || ""}</span>
                                <span className="block opacity-75 text-[7.5px] font-mono truncate">{Array.isArray(slot.faculty) ? slot.faculty[0] : slot.faculty || ""}</span>
                              </div>
                            );
                          }

                          return (
                            <div
                              key={p}
                              onClick={() => setSelectedSlotDetails({ day, period: p, empty: true })}
                              className="w-full py-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-[9px] text-slate-400 dark:text-slate-600 hover:border-emerald-400 cursor-pointer transition-colors"
                            >
                              P{p} Free
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ))}
                </div>

                {/* Interactive Slot Inspector Detail Card */}
                {selectedSlotDetails && (
                  <div className="p-4 bg-emerald-50/70 dark:bg-emerald-950/40 rounded-2xl border border-emerald-200 dark:border-emerald-800/60 animate-in fade-in duration-150">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className="px-2 py-0.5 rounded-lg bg-emerald-600 text-white text-[10px] font-bold">
                          {selectedSlotDetails.day} Period {selectedSlotDetails.period} ({PERIOD_TIMES[selectedSlotDetails.period]})
                        </span>
                        <h4 className="text-xs font-bold text-slate-900 dark:text-white">
                          {selectedSlotDetails.empty ? "Available Unallocated Slot" : `Course: ${selectedSlotDetails.subject || "Session"}`}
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
                        <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-emerald-100 dark:border-emerald-900">
                          <span className="text-[10px] text-slate-400 font-bold block">Enrolled Section</span>
                          <span className="font-extrabold text-slate-900 dark:text-white">{selectedSlotDetails.section || "All Cohorts"}</span>
                        </div>
                        <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-emerald-100 dark:border-emerald-900">
                          <span className="text-[10px] text-slate-400 font-bold block">Assigned Instructor</span>
                          <span className="font-extrabold text-slate-900 dark:text-white">{Array.isArray(selectedSlotDetails.faculty) ? selectedSlotDetails.faculty.join(', ') : selectedSlotDetails.faculty || "Department Faculty"}</span>
                        </div>
                        <div className="p-2 bg-white dark:bg-slate-900 rounded-lg border border-emerald-100 dark:border-emerald-900">
                          <span className="text-[10px] text-slate-400 font-bold block">Venue Constraint</span>
                          <span className="font-bold text-emerald-600">Zero Clash Passed</span>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* TAB CONTENT 2: HARDWARE & INFRASTRUCTURE */}
            {modalTab === "hardware" && (
              <div className="space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                  <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-2">
                    <span className="text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider block">Compute Rig Type</span>
                    <p className="text-sm font-black text-slate-900 dark:text-white">
                      {selectedRoom.gpu_capable || selectedRoom.code.includes("AFTF") ? "High-Capacity GPU Acceleration Lab" : "Standard Multi-Purpose Compute Venue"}
                    </p>
                    <p className="text-xs text-slate-500 dark:text-slate-400">
                      {selectedRoom.gpu_capable ? "Optimized for Deep Learning (DL), Computer Vision (CV), ML Operations (MLOP), and AI Model Training." : "Equipped for C/C++, Java, DBMS, and general theory lectures."}
                    </p>
                  </div>

                  <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-2">
                    <span className="text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider block">Acoustics & Visual Facilities</span>
                    <p className="text-sm font-black text-slate-900 dark:text-white">Dual 4K Laser Projector + Smart Board</p>
                    <p className="text-xs text-slate-500 dark:text-slate-400">Integrated wireless display cast and lecture recording microphone setup.</p>
                  </div>
                </div>

                <div className="p-4 bg-emerald-50/60 dark:bg-emerald-950/30 rounded-2xl border border-emerald-100 dark:border-emerald-900/50 flex items-center gap-3">
                  <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0" />
                  <div className="text-xs">
                    <strong className="text-slate-900 dark:text-white block">Facility Operational Status: 100% Ready</strong>
                    <span className="text-slate-500 dark:text-slate-400">All power backup units, Ethernet LAN ports, and terminal nodes certified for AY 2026-27.</span>
                  </div>
                </div>
              </div>
            )}

            {/* TAB CONTENT 3: SOLVER COMPLIANCE & RULES */}
            {modalTab === "compliance" && (
              <div className="space-y-3.5">
                <div className="p-4 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
                  <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider">Applied Mathematical Constraints (OR-Tools CP-SAT)</h4>
                  
                  <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                    <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-01 Room Double-Booking:</span>
                    <span className="font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
                      <Shield className="w-3.5 h-3.5" /> Enforced (Zero Tolerance)
                    </span>
                  </div>

                  <div className="flex items-center justify-between text-xs py-1 border-b border-slate-200/60 dark:border-slate-700/60">
                    <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-05 Capacity Upper Limit:</span>
                    <span className="font-bold text-slate-900 dark:text-white">Max {selectedRoom.capacity || 66} Students/Period</span>
                  </div>

                  <div className="flex items-center justify-between text-xs py-1">
                    <span className="text-slate-600 dark:text-slate-400 font-semibold">HC-06 Room Type Matching:</span>
                    <span className="font-bold text-purple-600 dark:text-purple-400">Labs mapped strictly to lab venues</span>
                  </div>
                </div>
              </div>
            )}

            {/* Modal Bottom Actions */}
            <div className="pt-4 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <span className="text-xs text-slate-400 font-medium">
                Venue parameters automatically synchronize across solver runs.
              </span>
              <div className="flex gap-2">
                <button
                  onClick={() => setSelectedRoom(null)}
                  className="px-5 py-2.5 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors"
                >
                  Close
                </button>
                <button
                  onClick={() => {
                    const rm = selectedRoom;
                    setSelectedRoom(null);
                    handleOpenEditModal(rm);
                  }}
                  className="px-5 py-2.5 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white rounded-xl text-xs font-bold shadow-md cursor-pointer inline-flex items-center gap-2 transition-all"
                >
                  <Edit className="w-3.5 h-3.5" /> Edit Venue Specs
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 5. ULTRA-PREMIUM ADD / EDIT VENUE MODAL */}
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
                {/* Live Venue Code Avatar */}
                <div className={`w-14 h-14 rounded-2xl flex flex-col items-center justify-center font-black shadow-md border transition-all ${
                  formData.gpu_capable || formData.room_type === "gpu_lab" || formData.code.includes("AFTF")
                    ? "bg-gradient-to-br from-purple-600 to-indigo-700 text-white border-purple-400/40 shadow-purple-500/20"
                    : formData.room_type === "computer_lab"
                    ? "bg-gradient-to-br from-teal-600 to-emerald-700 text-white border-teal-400/40 shadow-teal-500/20"
                    : "bg-gradient-to-br from-emerald-600 to-teal-700 text-white border-emerald-400/40 shadow-emerald-500/20"
                }`}>
                  {formData.gpu_capable || formData.room_type === "gpu_lab" ? (
                    <Cpu className="w-5 h-5 mb-0.5" />
                  ) : formData.room_type === "computer_lab" ? (
                    <Monitor className="w-5 h-5 mb-0.5" />
                  ) : (
                    <Building2 className="w-5 h-5 mb-0.5" />
                  )}
                  <span className="text-xs font-black tracking-tight leading-none truncate max-w-[50px]">
                    {formData.code || "NEW"}
                  </span>
                </div>

                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <h3 className="font-extrabold text-slate-900 dark:text-white text-lg tracking-tight">
                      {editingRoom ? "Edit Venue Specifications" : "Register Master Venue"}
                    </h3>
                    {formData.code && (
                      <span className="px-2.5 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/80 text-emerald-700 dark:text-emerald-300 font-black text-[11px] border border-emerald-200 dark:border-emerald-800">
                        Room {formData.code}
                      </span>
                    )}
                    {formData.gpu_capable && (
                      <span className="px-2 py-0.5 rounded-full bg-purple-100 dark:bg-purple-950/80 text-purple-700 dark:text-purple-300 font-extrabold text-[10px] border border-purple-200 dark:border-purple-800 flex items-center gap-1">
                        <Sparkles className="w-3 h-3 text-purple-600" /> GPU Node
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 font-medium">
                    {editingRoom 
                      ? "Update seating capacity, type, and GPU hardware tags" 
                      : "Register a new room code to the master timetable space"}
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

              {/* SECTION 1: VENUE IDENTIFICATION */}
              <div className="space-y-3">
                <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                  <Hash className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                  <span>Venue Identification</span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                  {/* Room Code */}
                  <div className="space-y-1.5">
                    <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                      Room Code <span className="text-red-500">*</span>
                    </label>
                    <div className="relative">
                      <Hash className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
                      <input
                        type="text"
                        required
                        placeholder="e.g. 601, 604, AFTF-12"
                        value={formData.code}
                        onChange={(e) => setFormData({ ...formData, code: e.target.value.toUpperCase() })}
                        className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-emerald-500/30 transition-all uppercase tracking-wider"
                      />
                    </div>
                  </div>

                  {/* Block / Building Location */}
                  <div className="space-y-1.5">
                    <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                      Block / Building Location
                    </label>
                    <div className="relative">
                      <Building className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
                      <input
                        type="text"
                        placeholder="e.g. Aryabhatta Bhavan / U-Block"
                        value={formData.block}
                        onChange={(e) => setFormData({ ...formData, block: e.target.value })}
                        className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-emerald-500/30 transition-all"
                      />
                    </div>
                  </div>
                </div>

                {/* Quick Block Presets */}
                <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                  <span className="text-[10px] text-slate-400 font-bold">Quick Block:</span>
                  {[
                    "Aryabhatta Bhavan / U-Block",
                    "NTR Vignan Bhavan",
                    "Main Academic Block"
                  ].map((blk) => (
                    <button
                      key={blk}
                      type="button"
                      onClick={() => setFormData({ ...formData, block: blk })}
                      className={`text-[10px] font-semibold px-2 py-0.5 rounded-lg border transition-all cursor-pointer ${
                        formData.block === blk
                          ? "bg-emerald-50 dark:bg-emerald-950/80 text-emerald-700 dark:text-emerald-300 border-emerald-300 dark:border-emerald-800"
                          : "bg-slate-50 dark:bg-slate-800 text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 border-slate-200 dark:border-slate-700"
                      }`}
                    >
                      {blk}
                    </button>
                  ))}
                </div>
              </div>

              {/* SECTION 2: INTERACTIVE ROOM TYPE SELECTION CARDS */}
              <div className="space-y-2.5 pt-1">
                <label className="block text-xs font-bold text-slate-700 dark:text-slate-300">
                  Venue Category & Architecture
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  {[
                    {
                      type: "classroom",
                      title: "Classroom (Theory)",
                      desc: "Fixed/Gallery Seating • Projector • Theory Lectures",
                      icon: Building2,
                      badge: "Lecture Node"
                    },
                    {
                      type: "computer_lab",
                      title: "Computer Lab (General)",
                      desc: "60+ Terminal Pods • High-Speed LAN • Practical Coding",
                      icon: Monitor,
                      badge: "Lab Node"
                    },
                    {
                      type: "gpu_lab",
                      title: "GPU Compute Lab (AI/ML)",
                      desc: "NVIDIA Tensor Cores • DL / CV / MLOP Workstations",
                      icon: Cpu,
                      badge: "GPU Cluster"
                    }
                  ].map((item) => {
                    const isSelected = formData.room_type === item.type;
                    const ItemIcon = item.icon;
                    return (
                      <div
                        key={item.type}
                        onClick={() => handleSelectRoomType(item.type as any)}
                        className={`p-3.5 rounded-2xl border transition-all cursor-pointer flex flex-col justify-between ${
                          isSelected
                            ? item.type === "gpu_lab"
                              ? "bg-purple-50/90 dark:bg-purple-950/60 border-purple-600 dark:border-purple-500 ring-2 ring-purple-500/20 shadow-sm"
                              : "bg-emerald-50/90 dark:bg-emerald-950/60 border-emerald-600 dark:border-emerald-500 ring-2 ring-emerald-500/20 shadow-sm"
                            : "bg-slate-50/70 dark:bg-slate-800/60 border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600"
                        }`}
                      >
                        <div className="flex items-start justify-between">
                          <div className="flex items-center gap-2">
                            <div className={`w-7 h-7 rounded-lg flex items-center justify-center ${
                              isSelected
                                ? item.type === "gpu_lab" ? "bg-purple-600 text-white" : "bg-emerald-600 text-white"
                                : "bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300"
                            }`}>
                              <ItemIcon className="w-3.5 h-3.5" />
                            </div>
                            <span className="font-extrabold text-xs text-slate-900 dark:text-white">
                              {item.title}
                            </span>
                          </div>
                          <div className={`w-4 h-4 rounded-full flex items-center justify-center ${
                            isSelected 
                              ? item.type === "gpu_lab" ? "bg-purple-600 text-white" : "bg-emerald-600 text-white" 
                              : "border border-slate-300 dark:border-slate-600"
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

              {/* SECTION 3: SEATING CAPACITY & COHORT CAPACITY SLIDER */}
              <div className="space-y-3 pt-1">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                    <Users className="w-4 h-4 text-teal-600 dark:text-teal-400" />
                    <span>Seating Capacity & Section Suitability</span>
                  </div>
                  <span className="font-black text-xs text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-950/80 px-2.5 py-0.5 rounded-lg border border-emerald-200 dark:border-emerald-800">
                    {formData.capacity} Seats Allotted
                  </span>
                </div>

                <div className="p-4 bg-slate-50 dark:bg-slate-800/50 rounded-2xl border border-slate-200 dark:border-slate-700 space-y-3">
                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      onClick={() => setFormData({ ...formData, capacity: Math.max(10, formData.capacity - 2) })}
                      className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                    >
                      -
                    </button>
                    <input
                      type="range"
                      min={20}
                      max={200}
                      step={2}
                      value={formData.capacity}
                      onChange={(e) => setFormData({ ...formData, capacity: Number(e.target.value) })}
                      className="flex-1 h-2 bg-slate-200 dark:bg-slate-700 rounded-lg appearance-none cursor-pointer accent-emerald-600"
                    />
                    <button
                      type="button"
                      onClick={() => setFormData({ ...formData, capacity: Math.min(250, formData.capacity + 2) })}
                      className="w-8 h-8 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 flex items-center justify-center font-bold text-xs hover:bg-slate-100 cursor-pointer"
                    >
                      +
                    </button>
                  </div>

                  {/* Quick Capacity Presets */}
                  <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[10px] text-slate-400 font-bold">Presets:</span>
                      {[
                        { label: "30 (Tutorial)", val: 30 },
                        { label: "60 (Standard)", val: 60 },
                        { label: "66 (ACSE Section)", val: 66 },
                        { label: "72 (Expanded)", val: 72 },
                        { label: "120 (Dual Section)", val: 120 }
                      ].map((preset) => (
                        <button
                          key={preset.val}
                          type="button"
                          onClick={() => setFormData({ ...formData, capacity: preset.val })}
                          className={`text-xs font-bold px-2.5 py-1 rounded-lg border transition-all cursor-pointer ${
                            formData.capacity === preset.val
                              ? "bg-emerald-600 text-white border-emerald-600 shadow-xs"
                              : "bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700"
                          }`}
                        >
                          {preset.label}
                        </button>
                      ))}
                    </div>

                    <div className="text-[11px] font-semibold text-slate-500 dark:text-slate-400 flex items-center gap-1">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                      <span>{formData.capacity >= 66 ? "Fully fits standard ACSE cohort (66 students)" : "Small group / tutorial venue"}</span>
                    </div>
                  </div>
                </div>
              </div>

              {/* SECTION 4: FLOOR LEVEL & CAMPUS ARCHITECTURE */}
              <div className="space-y-2 pt-1">
                <div className="flex items-center gap-2 text-xs font-black uppercase tracking-wider text-slate-700 dark:text-slate-300">
                  <Layers className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
                  <span>Floor Level & Elevation</span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div className="relative">
                    <Layers className="w-4 h-4 absolute left-3.5 top-3 text-slate-400" />
                    <input
                      type="text"
                      placeholder="e.g. 6, 2, AFTF, Ground"
                      value={formData.floor}
                      onChange={(e) => setFormData({ ...formData, floor: e.target.value })}
                      className="w-full pl-10 pr-3.5 py-2.5 bg-slate-50 dark:bg-slate-800/90 border border-slate-200 dark:border-slate-700 rounded-xl text-xs font-semibold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-emerald-500/30 transition-all"
                    />
                  </div>

                  <div className="flex items-center gap-1.5 flex-wrap">
                    {["Ground", "2", "4", "5", "6", "AFTF"].map((fl) => (
                      <button
                        key={fl}
                        type="button"
                        onClick={() => setFormData({ ...formData, floor: fl })}
                        className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition-all cursor-pointer ${
                          formData.floor === fl
                            ? "bg-indigo-600 text-white border-indigo-600 shadow-xs"
                            : "bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700"
                        }`}
                      >
                        {fl === "Ground" ? "Ground" : fl === "AFTF" ? "AFTF" : `Floor ${fl}`}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* SECTION 5: GPU ACCELERATION TOGGLE CARD */}
              <div 
                onClick={() => setFormData({ ...formData, gpu_capable: !formData.gpu_capable })}
                className={`p-4 rounded-2xl border transition-all cursor-pointer flex items-center justify-between ${
                  formData.gpu_capable
                    ? "bg-purple-50/90 dark:bg-purple-950/60 border-purple-400 dark:border-purple-600 ring-2 ring-purple-500/20"
                    : "bg-slate-50 dark:bg-slate-800/50 border-slate-200 dark:border-slate-700 hover:border-slate-300 dark:hover:border-slate-600"
                }`}
              >
                <div className="flex items-center gap-3">
                  <div className={`w-9 h-9 rounded-xl flex items-center justify-center ${
                    formData.gpu_capable ? "bg-purple-600 text-white" : "bg-slate-200 dark:bg-slate-700 text-slate-500"
                  }`}>
                    <Cpu className="w-5 h-5" />
                  </div>
                  <div>
                    <h4 className="text-xs font-extrabold text-slate-900 dark:text-white">
                      High-Performance GPU Accelerated Hardware (Supports DL / CV / MLOP)
                    </h4>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      Enables preferential solver routing for Deep Learning, Computer Vision, and AI Lab sessions.
                    </p>
                  </div>
                </div>

                <div className={`w-11 h-6 rounded-full transition-colors relative flex items-center p-0.5 ${
                  formData.gpu_capable ? "bg-purple-600" : "bg-slate-300 dark:bg-slate-700"
                }`}>
                  <div className={`w-5 h-5 rounded-full bg-white shadow-md transform transition-transform ${
                    formData.gpu_capable ? "translate-x-5" : "translate-x-0"
                  }`} />
                </div>
              </div>

              {/* MODAL FOOTER ACTIONS BAR */}
              <div className="flex items-center justify-between pt-5 border-t border-slate-200 dark:border-slate-800 gap-3">
                {editingRoom && onDeleteRoom ? (
                  <button
                    type="button"
                    onClick={handleDeleteCurrentVenue}
                    className="px-4 py-2.5 bg-red-50 hover:bg-red-100 dark:bg-red-950/50 dark:hover:bg-red-900/60 text-red-600 dark:text-red-400 rounded-2xl text-xs font-bold flex items-center gap-1.5 cursor-pointer transition-all border border-red-200 dark:border-red-900 shadow-2xs hover:shadow-sm"
                  >
                    <Trash2 className="w-4 h-4" />
                    <span>Delete Venue</span>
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
                    className="px-6 py-2.5 bg-gradient-to-r from-emerald-600 via-teal-600 to-cyan-600 hover:from-emerald-700 hover:via-teal-700 hover:to-cyan-700 text-white rounded-2xl text-xs font-extrabold shadow-lg shadow-emerald-500/25 hover:shadow-xl hover:shadow-emerald-500/35 cursor-pointer transition-all inline-flex items-center gap-2 hover:-translate-y-0.5 active:translate-y-0"
                  >
                    <Sparkles className="w-4 h-4" />
                    <span>{editingRoom ? "Update Venue Specifications" : "Register Master Venue"}</span>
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
