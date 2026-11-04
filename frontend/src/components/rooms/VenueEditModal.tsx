"use client";

import React, { useState, useEffect } from "react";
import {
  X,
  Cpu,
  Monitor,
  Building2,
  Building,
  Sparkles,
  Hash,
  Layers,
  Users,
  Check,
  CheckCircle2,
  Trash2
} from "lucide-react";
import { Room } from "@/lib/types";
import { useFocusTrap } from "@/hooks/useFocusTrap";

interface VenueEditModalProps {
  isOpen: boolean;
  editingRoom: Partial<Room> | null;
  onClose: () => void;
  onSave: (payload: Partial<Room>) => void;
  onDelete?: (id: number) => void;
}

export const VenueEditModal: React.FC<VenueEditModalProps> = ({
  isOpen,
  editingRoom,
  onClose,
  onSave,
  onDelete,
}) => {
  const [formData, setFormData] = useState({
    code: "",
    room_type: "classroom",
    capacity: 66,
    floor: "6",
    block: "Aryabhatta Bhavan / U-Block",
    gpu_capable: false,
    is_available: true
  });

  useEffect(() => {
    if (editingRoom) {
      setFormData({
        code: editingRoom.code || "",
        room_type: editingRoom.room_type || (editingRoom as any).type || "classroom",
        capacity: editingRoom.capacity || 66,
        floor: String(editingRoom.floor || "6"),
        block: editingRoom.block || "Aryabhatta Bhavan / U-Block",
        gpu_capable: editingRoom.gpu_capable || (editingRoom.code ? editingRoom.code.includes("AFTF") : false),
        is_available: editingRoom.is_available ?? true
      });
    } else {
      setFormData({
        code: "",
        room_type: "classroom",
        capacity: 66,
        floor: "6",
        block: "Aryabhatta Bhavan / U-Block",
        gpu_capable: false,
        is_available: true
      });
    }
  }, [editingRoom, isOpen]);

  if (!isOpen) return null;

  const handleSelectRoomType = (type: "classroom" | "computer_lab" | "gpu_lab") => {
    setFormData((prev) => ({
      ...prev,
      room_type: type,
      gpu_capable: type === "gpu_lab" ? true : prev.gpu_capable
    }));
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onSave({
      code: formData.code,
      room_type: formData.room_type,
      capacity: Number(formData.capacity),
      floor: formData.floor,
      block: formData.block,
      gpu_capable: formData.gpu_capable,
      is_available: formData.is_available
    });
  };

  const handleDelete = () => {
    if (!editingRoom || !editingRoom.id || !onDelete) return;
    const confirmDelete = window.confirm(
      `Are you sure you want to permanently delete venue "${editingRoom.code}"? This will unlink it from any mapped schedules.`
    );
    if (confirmDelete) {
      onDelete(editingRoom.id);
    }
  };

  const dialogRef = useFocusTrap<HTMLDivElement>(isOpen, onClose);

  return (
    <div 
      onClick={onClose}
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-4 sm:p-6 animate-in fade-in duration-200"
    >
      <div 
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="venue-edit-title"
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-2xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800/80 rounded-3xl shadow-2xl p-6 sm:p-8 space-y-6 animate-in zoom-in-95 duration-200 my-auto max-h-[92vh] overflow-y-auto focus:outline-none"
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
                <h3 id="venue-edit-title" className="font-extrabold text-slate-900 dark:text-white text-lg tracking-tight">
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
            onClick={onClose}
            aria-label="Close modal"
            className="w-8 h-8 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 flex items-center justify-center transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* MODAL BODY FORM */}
        <form onSubmit={handleSubmit} className="space-y-5">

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
                  <Hash className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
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
                  <Building className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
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
              <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold">Quick Block:</span>
              {[
                "Aryabhatta Bhavan / U-Block",
                "Divisional Bhavan / H-Block",
                "Applied Facilities Block",
                "Central Library"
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
                  <span className="text-[10px] text-slate-600 dark:text-slate-400 font-bold">Presets:</span>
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
                <Layers className="w-4 h-4 absolute left-3.5 top-3 text-slate-500 dark:text-slate-400" />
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
            {editingRoom && onDelete ? (
              <button
                type="button"
                onClick={handleDelete}
                className="px-4 py-2.5 bg-red-50 hover:bg-red-100 dark:bg-red-950/50 dark:hover:bg-red-900/60 text-red-600 dark:text-red-400 rounded-2xl text-xs font-bold flex items-center gap-1.5 cursor-pointer transition-all border border-red-200 dark:border-red-900 shadow-2xs hover:shadow-sm"
              >
                <Trash2 className="w-4 h-4" />
                <span>Delete Venue</span>
              </button>
            ) : <div />}

            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={onClose}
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
  );
};
