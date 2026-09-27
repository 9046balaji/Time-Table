'use client';

import React, { useState, useMemo } from 'react';
import {
  Building2,
  Users,
  Search,
  Filter,
  CheckCircle2,
  AlertTriangle,
  FlaskConical,
  Sparkles,
  Layers,
  Calendar,
  Clock,
  Printer,
  Download,
  LayoutGrid,
  ArrowUpDown,
  BookOpen,
  GraduationCap,
} from 'lucide-react';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';
import { Faculty } from '@/lib/types';
import { mapRawSlotsToSlotEntries } from './scheduleUtils';

const DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
const PERIODS_LIST = [1, 2, 3, 4, 5, 6, 7, 8];

export interface VenueInspectorViewProps {
  allVersionSlots: any[];
  cohortAllSlots: any[];
  roomList: any[];
  facultyList: Faculty[];
  subjectList?: any[];
  versions: any[];
  selectedVersionId: number;
  onSelectVersionId: (id: number) => void;
  inspectDay: string;
  setInspectDay: (d: string) => void;
  inspectPeriod: number;
  setInspectPeriod: (p: number) => void;
  onCellClick?: (slot: SlotEntry) => void;
  onSelectFaculty?: (id: number) => void;
}

export function VenueInspectorView({
  allVersionSlots,
  cohortAllSlots,
  roomList,
  facultyList,
  subjectList = [],
  versions,
  selectedVersionId,
  onSelectVersionId,
  inspectDay,
  setInspectDay,
  inspectPeriod,
  setInspectPeriod,
  onCellClick,
  onSelectFaculty,
}: VenueInspectorViewProps) {
  // View sub-mode: Slot Availability Inspector vs Weekly Room Schedule Matrix
  const [viewSubMode, setViewSubMode] = useState<'availability' | 'matrix'>('availability');

  // Selected Room for Weekly Room Schedule Matrix
  const [selectedRoomCode, setSelectedRoomCode] = useState<string>('601');

  // Filter & Search states
  const [categoryFilter, setCategoryFilter] = useState<'ALL' | 'CLASSROOM' | 'LAB' | 'GPU' | 'FACULTY' | 'OCCUPIED'>('ALL');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [sortBy, setSortBy] = useState<'CODE_ASC' | 'CODE_DESC' | 'CAP_DESC' | 'CAP_ASC'>('CODE_ASC');

  // Active slots source
  const activeSlots = allVersionSlots.length > 0 ? allVersionSlots : cohortAllSlots;

  // Compute Occupied and Vacant resources for the selected Day & Period
  const {
    vacantRooms,
    occupiedRoomsList,
    availableFaculty,
    occupiedFacultyList,
  } = useMemo(() => {
    const occRoomsMap = new Map<string, any>();
    const occFacultySet = new Set<string>();

    activeSlots.forEach((s) => {
      if (s.day === inspectDay && Number(s.period) === Number(inspectPeriod)) {
        const rCode = String(s.room || s.room_code || '').trim();
        if (rCode && rCode !== 'VIRTUAL_LIBRARY') {
          occRoomsMap.set(rCode.toUpperCase(), s);
        }

        if (Array.isArray(s.faculty)) {
          s.faculty.forEach((f: any) => occFacultySet.add(String(f).trim().toLowerCase()));
        } else if (Array.isArray(s.faculty_names)) {
          s.faculty_names.forEach((f: any) => occFacultySet.add(String(f).trim().toLowerCase()));
        } else if (typeof s.faculty === 'string' && s.faculty) {
          occFacultySet.add(s.faculty.trim().toLowerCase());
        }
      }
    });

    const sourceRooms = roomList.length > 0 ? roomList : [
      { code: "601", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "602", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "603", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "604", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
      { code: "605", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
      { code: "606", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
      { code: "607", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "608", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "609", room_type: "Classroom", capacity: 60, block: "Block-VI" },
      { code: "611", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
      { code: "612", room_type: "Computer Lab", capacity: 60, block: "Block-VI" },
      { code: "AFTF-12", room_type: "GPU Lab", capacity: 70, block: "AFTF Floor" },
      { code: "AFTF-13", room_type: "GPU Lab", capacity: 70, block: "AFTF Floor" },
      { code: "AFTF-14", room_type: "GPU Lab", capacity: 70, block: "AFTF Floor" },
    ];

    const vacant: any[] = [];
    const occupied: any[] = [];

    sourceRooms.forEach((rm) => {
      const code = String(rm.code || rm.room_code || rm).trim().toUpperCase();
      if (occRoomsMap.has(code)) {
        occupied.push({
          ...rm,
          slotInfo: occRoomsMap.get(code),
        });
      } else {
        vacant.push(rm);
      }
    });

    const availFac = facultyList.filter((f) => !occFacultySet.has(f.name.trim().toLowerCase()));

    return {
      vacantRooms: vacant,
      occupiedRoomsList: occupied,
      availableFaculty: availFac,
      occupiedFacultyList: Array.from(occFacultySet),
    };
  }, [activeSlots, inspectDay, inspectPeriod, roomList, facultyList]);

  // Derived breakdowns of free venues
  const freeClassrooms = useMemo(() => {
    return vacantRooms.filter((rm) => {
      const t = String(rm.room_type || rm.type || '').toUpperCase();
      const c = String(rm.code || '').toUpperCase();
      return !t.includes('LAB') && !c.includes('AFTF') && !rm.gpu_capable;
    });
  }, [vacantRooms]);

  const freeLabs = useMemo(() => {
    return vacantRooms.filter((rm) => {
      const t = String(rm.room_type || rm.type || '').toUpperCase();
      const c = String(rm.code || '').toUpperCase();
      return (t.includes('LAB') || c.includes('LAB')) && !c.includes('AFTF') && !rm.gpu_capable;
    });
  }, [vacantRooms]);

  const freeGpuLabs = useMemo(() => {
    return vacantRooms.filter((rm) => {
      const t = String(rm.room_type || rm.type || '').toUpperCase();
      const c = String(rm.code || '').toUpperCase();
      return t.includes('GPU') || c.includes('AFTF') || Boolean(rm.gpu_capable);
    });
  }, [vacantRooms]);

  // Filtered and Sorted list for Slot Availability view
  const processedAvailabilityList = useMemo(() => {
    let list: any[] = [];

    if (categoryFilter === 'ALL') {
      list = [
        ...vacantRooms.map((r) => ({ ...r, _kind: 'venue' })),
        ...occupiedRoomsList.map((r) => ({ ...r, _kind: 'occupied' })),
      ];
    } else if (categoryFilter === 'CLASSROOM') {
      list = freeClassrooms.map((r) => ({ ...r, _kind: 'venue' }));
    } else if (categoryFilter === 'LAB') {
      list = freeLabs.map((r) => ({ ...r, _kind: 'venue' }));
    } else if (categoryFilter === 'GPU') {
      list = freeGpuLabs.map((r) => ({ ...r, _kind: 'venue' }));
    } else if (categoryFilter === 'FACULTY') {
      list = availableFaculty.map((f) => ({ ...f, _kind: 'faculty' }));
    } else if (categoryFilter === 'OCCUPIED') {
      list = occupiedRoomsList.map((r) => ({ ...r, _kind: 'occupied' }));
    }

    // Search filter
    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      list = list.filter((item) => {
        if (item._kind === 'faculty') {
          return item.name.toLowerCase().includes(q) || (item.employee_id || '').toLowerCase().includes(q) || (item.department || '').toLowerCase().includes(q);
        }
        const code = String(item.code || item.room_code || '').toLowerCase();
        const block = String(item.block || '').toLowerCase();
        const sec = String(item.slotInfo?.section_name || item.slotInfo?.section || '').toLowerCase();
        const subj = String(item.slotInfo?.subject_code || item.slotInfo?.subject || '').toLowerCase();
        return code.includes(q) || block.includes(q) || sec.includes(q) || subj.includes(q);
      });
    }

    // Sorting
    return list.sort((a, b) => {
      if (a._kind === 'faculty') {
        if (sortBy === 'CODE_DESC') return b.name.localeCompare(a.name);
        return a.name.localeCompare(b.name);
      }

      // In ALL view, put vacant rooms first, then occupied
      if (categoryFilter === 'ALL' && a._kind !== b._kind) {
        return a._kind === 'venue' ? -1 : 1;
      }

      const codeA = String(a.code || a.room_code || '');
      const codeB = String(b.code || b.room_code || '');
      const capA = a.capacity || 60;
      const capB = b.capacity || 60;

      if (sortBy === 'CODE_ASC') return codeA.localeCompare(codeB, undefined, { numeric: true });
      if (sortBy === 'CODE_DESC') return codeB.localeCompare(codeA, undefined, { numeric: true });
      if (sortBy === 'CAP_DESC') return capB - capA;
      if (sortBy === 'CAP_ASC') return capA - capB;
      return 0;
    });
  }, [categoryFilter, vacantRooms, freeClassrooms, freeLabs, freeGpuLabs, availableFaculty, occupiedRoomsList, searchQuery, sortBy]);

  // Weekly Room Matrix Entries for the selected room
  const roomWeeklyEntries = useMemo((): SlotEntry[] => {
    if (!selectedRoomCode) return [];
    const normalized = selectedRoomCode.trim().toUpperCase();
    const rawRoomSlots = activeSlots.filter((s) => {
      const r = String(s.room || s.room_code || '').trim().toUpperCase();
      return r === normalized || r === `ROOM ${normalized}` || r.startsWith(normalized);
    });
    return mapRawSlotsToSlotEntries(rawRoomSlots);
  }, [selectedRoomCode, activeSlots]);

  const handlePrint = () => {
    window.print();
  };

  return (
    <div className="space-y-5 w-full">
      {/* 1. Executive Telemetry Ribbon (Matching Single Grid, Compare & Faculty View) */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 w-full">
        {/* Card 1: Slot Identity & View Mode Switcher */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2.5 rounded-xl bg-gradient-to-br from-emerald-600 to-teal-700 text-white shadow-md shadow-emerald-500/20 shrink-0">
                <Building2 className="w-5 h-5" />
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <h3 className="text-sm font-black text-slate-900 dark:text-white truncate">
                    Free Venue &amp; Resource Inspector
                  </h3>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-emerald-100 text-emerald-800 dark:bg-emerald-950/80 dark:text-emerald-300 font-bold border border-emerald-200 dark:border-emerald-800">
                    REAL-TIME
                  </span>
                </div>
                <div className="flex items-center gap-1.5 mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                  <span>Slot: <strong className="text-slate-800 dark:text-slate-200">{inspectDay} Period {inspectPeriod}</strong></span>
                  <span>•</span>
                  <span><strong>{vacantRooms.length}</strong> Vacant / <strong>{occupiedRoomsList.length}</strong> Occupied</span>
                </div>
              </div>
            </div>

            <div className="px-2.5 py-1 rounded-xl text-xs font-black border flex items-center gap-1 bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 border-emerald-200 dark:border-emerald-800 shrink-0">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
              <span>{vacantRooms.length} Available</span>
            </div>
          </div>

          {/* Segmented View Switcher: Slot Availability vs Weekly Room Matrix */}
          <div className="flex items-center bg-slate-100 dark:bg-slate-800/80 p-1 rounded-xl border border-slate-200 dark:border-slate-700/80 w-full text-xs">
            <button
              type="button"
              onClick={() => setViewSubMode('availability')}
              className={`flex-1 flex items-center justify-center gap-1.5 py-1.5 rounded-lg font-bold transition-all cursor-pointer ${
                viewSubMode === 'availability'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              <LayoutGrid className="w-3.5 h-3.5" />
              Slot Availability
            </button>
            <button
              type="button"
              onClick={() => setViewSubMode('matrix')}
              className={`flex-1 flex items-center justify-center gap-1.5 py-1.5 rounded-lg font-bold transition-all cursor-pointer ${
                viewSubMode === 'matrix'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              <Calendar className="w-3.5 h-3.5" />
              Weekly Room Matrix
            </button>
          </div>
        </div>

        {/* Card 2: 4-Stat Telemetry Mini-Grid */}
        <div className="lg:col-span-2 bg-gradient-to-r from-slate-950 via-slate-900 to-indigo-950 border border-indigo-800/40 rounded-2xl p-4 shadow-md text-white flex flex-col justify-center">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 w-full">
            {/* Free Classrooms */}
            <div className="flex flex-col">
              <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Free Classrooms</span>
              <span className="font-black text-sm text-white flex items-center gap-1.5 mt-0.5">
                <Building2 className="w-4 h-4 text-emerald-400" />
                {freeClassrooms.length} Rooms
              </span>
              <span className="text-[10px] text-slate-400 mt-1">Theory ready</span>
            </div>

            {/* Free Labs */}
            <div className="flex flex-col">
              <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Free Computer Labs</span>
              <span className="font-black text-sm text-white flex items-center gap-1.5 mt-0.5">
                <FlaskConical className="w-4 h-4 text-blue-400" />
                {freeLabs.length} Labs
              </span>
              <span className="text-[10px] text-slate-400 mt-1">General computing</span>
            </div>

            {/* Free GPU Venues */}
            <div className="flex flex-col">
              <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Free GPU Venues</span>
              <span className="font-black text-sm text-white flex items-center gap-1.5 mt-0.5">
                <Sparkles className="w-4 h-4 text-purple-400" />
                {freeGpuLabs.length} GPU Labs
              </span>
              <span className="text-[10px] text-slate-400 mt-1">AI / DL ready</span>
            </div>

            {/* Available Faculty */}
            <div className="flex flex-col">
              <span className="text-[10px] font-extrabold uppercase tracking-wider text-slate-400">Available Faculty</span>
              <span className="font-black text-sm text-white flex items-center gap-1.5 mt-0.5">
                <Users className="w-4 h-4 text-amber-400" />
                {availableFaculty.length} Instructors
              </span>
              <span className="text-[10px] text-slate-400 mt-1">Free for substitution</span>
            </div>
          </div>
        </div>
      </div>

      {/* 2. Unified Command & Scope Toolbar (Matching Single Grid, Compare & Faculty View Pattern) */}
      <div className="px-4 sm:px-6 py-2.5 bg-slate-50/95 dark:bg-slate-900/95 border border-slate-300 dark:border-slate-700 rounded-2xl shadow-xs flex flex-wrap lg:flex-nowrap items-center justify-between gap-2.5 text-xs">
        {/* Left: Scope & Time Selectors */}
        <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
          {/* Version Selector */}
          {versions && versions.length > 0 && (
            <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2.5 py-1 rounded-xl shadow-2xs">
              <Layers className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
              <select
                value={selectedVersionId}
                onChange={(e) => onSelectVersionId(Number(e.target.value))}
                className="bg-transparent text-slate-800 dark:text-slate-100 font-bold text-xs outline-none cursor-pointer max-w-[170px] truncate"
                title="Select Timetable Version Track"
              >
                {versions.map((v) => (
                  <option key={v.id} value={v.id} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100">
                    V-{v.version_label} ({v.hard_violations_count} Clashes)
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Day Selector */}
          <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2.5 py-1 rounded-xl shadow-2xs">
            <Calendar className="w-3.5 h-3.5 text-slate-500 shrink-0" />
            <span className="text-[10px] font-extrabold uppercase text-slate-400 hidden sm:inline">Day:</span>
            <select
              value={inspectDay}
              onChange={(e) => setInspectDay(e.target.value)}
              className="bg-transparent text-slate-800 dark:text-slate-100 font-black text-xs outline-none cursor-pointer"
              title="Select Day of the Week"
            >
              {DAYS.map((d) => (
                <option key={d} value={d} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 font-bold">
                  {d}
                </option>
              ))}
            </select>
          </div>

          {/* Period Selector */}
          <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2.5 py-1 rounded-xl shadow-2xs">
            <Clock className="w-3.5 h-3.5 text-slate-500 shrink-0" />
            <span className="text-[10px] font-extrabold uppercase text-slate-400 hidden sm:inline">Period:</span>
            <select
              value={inspectPeriod}
              onChange={(e) => setInspectPeriod(Number(e.target.value))}
              className="bg-transparent text-slate-800 dark:text-slate-100 font-black text-xs outline-none cursor-pointer"
              title="Select Period Slot"
            >
              {PERIODS_LIST.map((p) => (
                <option key={p} value={p} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 font-bold">
                  Period {p}
                </option>
              ))}
            </select>
          </div>

          {/* Room Selector (When in Weekly Room Matrix mode) */}
          {viewSubMode === 'matrix' && (
            <div className="flex items-center gap-1.5 bg-emerald-50 dark:bg-emerald-950/80 border border-emerald-300 dark:border-emerald-700 px-2.5 py-1 rounded-xl shadow-2xs">
              <Building2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
              <span className="text-[10px] font-extrabold uppercase text-emerald-700 dark:text-emerald-300">Room:</span>
              <select
                value={selectedRoomCode}
                onChange={(e) => setSelectedRoomCode(e.target.value)}
                className="bg-transparent text-emerald-950 dark:text-emerald-100 font-black text-xs outline-none cursor-pointer max-w-[180px] truncate"
                title="Select Target Venue"
              >
                {(roomList.length > 0 ? roomList : [
                  { code: "601", room_type: "Classroom" },
                  { code: "602", room_type: "Classroom" },
                  { code: "603", room_type: "Classroom" },
                  { code: "604", room_type: "Computer Lab" },
                  { code: "605", room_type: "Computer Lab" },
                  { code: "606", room_type: "Computer Lab" },
                  { code: "607", room_type: "Classroom" },
                  { code: "608", room_type: "Classroom" },
                  { code: "609", room_type: "Classroom" },
                  { code: "611", room_type: "Computer Lab" },
                  { code: "612", room_type: "Computer Lab" },
                  { code: "AFTF-12", room_type: "GPU Lab" },
                  { code: "AFTF-13", room_type: "GPU Lab" },
                  { code: "AFTF-14", room_type: "GPU Lab" },
                ]).map((rm: any) => {
                  const c = String(rm.code || rm.room_code || rm);
                  const t = rm.room_type || rm.type || '';
                  return (
                    <option key={c} value={c} className="bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 font-bold">
                      Room {c} {t ? `(${t})` : ''}
                    </option>
                  );
                })}
              </select>
            </div>
          )}

          {/* Quick Search */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search room, faculty, subject..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="pl-7 pr-3 py-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-emerald-500 w-36 sm:w-48 shadow-2xs"
            />
            {searchQuery && (
              <button
                onClick={() => setSearchQuery('')}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 text-xs font-bold"
              >
                ✕
              </button>
            )}
          </div>

          {/* 4-Way Sorting */}
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as any)}
            className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer"
            title="Sort Available Resources"
          >
            <option value="CODE_ASC" className="bg-white dark:bg-slate-900">Sort Code (A-Z)</option>
            <option value="CODE_DESC" className="bg-white dark:bg-slate-900">Sort Code (Z-A)</option>
            <option value="CAP_DESC" className="bg-white dark:bg-slate-900">Capacity (High→Low)</option>
            <option value="CAP_ASC" className="bg-white dark:bg-slate-900">Capacity (Low→High)</option>
          </select>
        </div>

        {/* Right: Actions Cluster */}
        <div className="flex items-center gap-1.5 shrink-0">
          <button
            onClick={handlePrint}
            title="Print Inspection Report"
            className="p-1.5 rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 cursor-pointer shadow-2xs transition-colors"
          >
            <Printer className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={handlePrint}
            title="Export Inspection PDF"
            className="flex items-center gap-1 px-2.5 py-1 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white font-black text-xs shadow-md shadow-emerald-500/20 cursor-pointer transition-all whitespace-nowrap"
          >
            <Download className="w-3 h-3" />
            <span>PDF</span>
          </button>
        </div>
      </div>

      {/* 3. BODY CONTENT: Slot Availability vs Weekly Room Matrix */}
      {viewSubMode === 'availability' ? (
        <div className="space-y-4">
          {/* Category Filter Pills with Live Badges */}
          <div className="flex items-center gap-1.5 overflow-x-auto pb-1 text-xs">
            <button
              onClick={() => setCategoryFilter('ALL')}
              className={`px-3 py-1.5 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 ${
                categoryFilter === 'ALL'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100'
              }`}
            >
              All Venues <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">{vacantRooms.length}</span>
            </button>
            <button
              onClick={() => setCategoryFilter('CLASSROOM')}
              className={`px-3 py-1.5 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 ${
                categoryFilter === 'CLASSROOM'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100'
              }`}
            >
              Classrooms <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">{freeClassrooms.length}</span>
            </button>
            <button
              onClick={() => setCategoryFilter('LAB')}
              className={`px-3 py-1.5 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 ${
                categoryFilter === 'LAB'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100'
              }`}
            >
              Computer Labs <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">{freeLabs.length}</span>
            </button>
            <button
              onClick={() => setCategoryFilter('GPU')}
              className={`px-3 py-1.5 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 ${
                categoryFilter === 'GPU'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100'
              }`}
            >
              GPU Labs <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">{freeGpuLabs.length}</span>
            </button>
            <button
              onClick={() => setCategoryFilter('FACULTY')}
              className={`px-3 py-1.5 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 ${
                categoryFilter === 'FACULTY'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100'
              }`}
            >
              Available Faculty <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">{availableFaculty.length}</span>
            </button>
            <button
              onClick={() => setCategoryFilter('OCCUPIED')}
              className={`px-3 py-1.5 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 ${
                categoryFilter === 'OCCUPIED'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100'
              }`}
            >
              Occupied Venues <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-rose-700/60 text-white">{occupiedRoomsList.length}</span>
            </button>
          </div>

          {/* Cards Grid */}
          {processedAvailabilityList.length === 0 ? (
            <div className="py-16 text-center text-slate-400 text-sm font-medium bg-white dark:bg-slate-900 rounded-2xl border border-dashed border-slate-200 dark:border-slate-800">
              No matching resources found for {inspectDay} Period {inspectPeriod}.
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
              {processedAvailabilityList.map((item, idx) => {
                if (item._kind === 'faculty') {
                  return (
                    <div
                      key={`fac-${item.id || idx}`}
                      className="bg-white dark:bg-slate-900 p-3.5 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-2xs hover:shadow-md transition-all flex flex-col justify-between gap-3"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-2.5">
                          <div className="p-2 rounded-xl bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400 border border-amber-200 dark:border-amber-800 shrink-0">
                            <Users className="w-4 h-4" />
                          </div>
                          <div>
                            <h4 className="font-extrabold text-xs text-slate-900 dark:text-white truncate">
                              {item.name}
                            </h4>
                            <span className="text-[10.5px] font-semibold text-slate-500 dark:text-slate-400 block truncate">
                              {item.designation || 'Instructor'}
                            </span>
                          </div>
                        </div>
                        <span className="text-[9.5px] font-mono font-bold px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 shrink-0">
                          FREE
                        </span>
                      </div>

                      <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] text-slate-500">
                        <span>Dept: <strong className="text-slate-700 dark:text-slate-300">{item.department || 'ACSE'}</strong></span>
                        {onSelectFaculty && (
                          <button
                            onClick={() => onSelectFaculty(item.id)}
                            className="text-blue-600 dark:text-blue-400 font-bold hover:underline cursor-pointer"
                          >
                            View Schedule →
                          </button>
                        )}
                      </div>
                    </div>
                  );
                }

                if (item._kind === 'occupied') {
                  const code = String(item.code || item.room_code || '');
                  const sec = item.slotInfo?.section_name || 'Assigned Cohort';
                  const subj = item.slotInfo?.subject_code || 'Subject';
                  const fac = item.slotInfo?.faculty || (item.slotInfo?.faculty_names && item.slotInfo?.faculty_names[0]) || 'Instructor';

                  return (
                    <div
                      key={`occ-${code}-${idx}`}
                      className="bg-white dark:bg-slate-900 p-3.5 rounded-2xl border border-rose-200 dark:border-rose-900/60 shadow-2xs hover:shadow-md transition-all flex flex-col justify-between gap-3"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-2.5">
                          <div className="p-2 rounded-xl bg-rose-50 dark:bg-rose-950/60 text-rose-600 dark:text-rose-400 border border-rose-200 dark:border-rose-800 shrink-0">
                            <Building2 className="w-4 h-4" />
                          </div>
                          <div>
                            <h4 className="font-extrabold text-xs text-slate-900 dark:text-white">
                              Room {code}
                            </h4>
                            <span className="text-[10px] text-slate-400 block font-medium">
                              {item.block || 'Academic Block'}
                            </span>
                          </div>
                        </div>
                        <span className="text-[9.5px] font-black px-1.5 py-0.5 rounded bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300 shrink-0">
                          OCCUPIED
                        </span>
                      </div>

                      <div className="p-2 rounded-xl bg-slate-50 dark:bg-slate-800/80 border border-slate-100 dark:border-slate-700/60 space-y-1 text-xs">
                        <div className="flex items-center justify-between">
                          <span className="font-black text-indigo-700 dark:text-indigo-300">{sec}</span>
                          <span className="font-extrabold text-slate-800 dark:text-slate-100">{subj}</span>
                        </div>
                        <div className="text-[10.5px] text-slate-500 dark:text-slate-400 truncate">
                          👨‍🏫 {fac}
                        </div>
                      </div>

                      <button
                        onClick={() => {
                          setSelectedRoomCode(code);
                          setViewSubMode('matrix');
                        }}
                        className="w-full py-1 text-center font-bold text-xs text-slate-600 dark:text-slate-300 hover:text-blue-600 dark:hover:text-blue-400 border border-dashed border-slate-300 dark:border-slate-700 rounded-xl transition-all cursor-pointer"
                      >
                        Inspect Weekly Room Matrix →
                      </button>
                    </div>
                  );
                }

                // Default: Vacant Venue Card
                const code = String(item.code || item.room_code || '');
                const cap = item.capacity || 60;
                const block = item.block || 'Block-VI';
                const isGpu = Boolean(item.gpu_capable) || code.includes('AFTF');
                const isLab = String(item.room_type || '').toUpperCase().includes('LAB') || isGpu;

                return (
                  <div
                    key={`vacant-${code}-${idx}`}
                    className={`p-3.5 rounded-2xl border shadow-2xs hover:shadow-md transition-all flex flex-col justify-between gap-3 ${
                      isGpu
                        ? 'bg-purple-50/50 dark:bg-purple-950/20 border-purple-200 dark:border-purple-800'
                        : isLab
                        ? 'bg-blue-50/50 dark:bg-blue-950/20 border-blue-200 dark:border-blue-800'
                        : 'bg-emerald-50/50 dark:bg-emerald-950/20 border-emerald-200 dark:border-emerald-800'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <div
                          className={`p-2 rounded-xl border shrink-0 ${
                            isGpu
                              ? 'bg-purple-100 dark:bg-purple-950 text-purple-700 dark:text-purple-300 border-purple-300 dark:border-purple-700'
                              : isLab
                              ? 'bg-blue-100 dark:bg-blue-950 text-blue-700 dark:text-blue-300 border-blue-300 dark:border-blue-700'
                              : 'bg-emerald-100 dark:bg-emerald-950 text-emerald-700 dark:text-emerald-300 border-emerald-300 dark:border-emerald-700'
                          }`}
                        >
                          {isGpu ? <Sparkles className="w-4 h-4" /> : isLab ? <FlaskConical className="w-4 h-4" /> : <Building2 className="w-4 h-4" />}
                        </div>
                        <div>
                          <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">
                            Room {code}
                          </h4>
                          <span className="text-[10.5px] font-semibold text-slate-500 dark:text-slate-400 block">
                            {block}
                          </span>
                        </div>
                      </div>

                      <span
                        className={`text-[9.5px] font-black px-2 py-0.5 rounded-md uppercase tracking-wider shrink-0 ${
                          isGpu
                            ? 'bg-purple-200 text-purple-900 dark:bg-purple-900 dark:text-purple-200'
                            : isLab
                            ? 'bg-blue-200 text-blue-900 dark:bg-blue-900 dark:text-blue-200'
                            : 'bg-emerald-200 text-emerald-900 dark:bg-emerald-900 dark:text-emerald-200'
                        }`}
                      >
                        {isGpu ? 'GPU LAB' : isLab ? 'LAB' : 'CLASS'}
                      </span>
                    </div>

                    <div className="flex items-center justify-between text-xs pt-2 border-t border-slate-200/60 dark:border-slate-700/60">
                      <span className="font-bold text-slate-600 dark:text-slate-300">{cap} Capacity</span>
                      <button
                        onClick={() => {
                          setSelectedRoomCode(code);
                          setViewSubMode('matrix');
                        }}
                        className="text-emerald-700 dark:text-emerald-300 font-extrabold hover:underline cursor-pointer"
                      >
                        Weekly Matrix →
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      ) : (
        /* Weekly Room Schedule Matrix */
        <div className="w-full space-y-3">
          <div className="flex items-center justify-between px-4 py-2.5 bg-emerald-50/80 dark:bg-emerald-950/60 rounded-2xl border border-emerald-200 dark:border-emerald-800">
            <div className="flex items-center gap-2">
              <Building2 className="w-4 h-4 text-emerald-600" />
              <h3 className="font-black text-sm text-emerald-950 dark:text-emerald-100">
                Room {selectedRoomCode} Weekly Utilization Matrix
              </h3>
            </div>
            <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-900/80 text-emerald-800 dark:text-emerald-200">
              {roomWeeklyEntries.length} Occupied Slots
            </span>
          </div>

          <TimetableGrid
            sectionName={`Room ${selectedRoomCode}`}
            entries={roomWeeklyEntries}
            onCellClick={onCellClick}
            hideHeader={false}
            showDownloadBtn={true}
            isFullWidth={true}
          />
        </div>
      )}
    </div>
  );
}
