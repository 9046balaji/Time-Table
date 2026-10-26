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
  searchQuery?: string;
  setSearchQuery?: (q: string) => void;
  sortBy?: 'CODE_ASC' | 'CODE_DESC' | 'CAP_DESC' | 'CAP_ASC';
  setSortBy?: (s: 'CODE_ASC' | 'CODE_DESC' | 'CAP_DESC' | 'CAP_ASC') => void;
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
  searchQuery: externalSearchQuery,
  setSearchQuery,
  sortBy: externalSortBy,
  setSortBy,
  onCellClick,
  onSelectFaculty,
}: VenueInspectorViewProps) {
  // View sub-mode: Slot Availability Inspector vs Weekly Room Schedule Matrix
  const [viewSubMode, setViewSubMode] = useState<'availability' | 'matrix'>('availability');

  // Selected Room for Weekly Room Schedule Matrix
  const [selectedRoomCode, setSelectedRoomCode] = useState<string>('601');

  // Auto-sync selectedRoomCode when roomList loads if '601' is not in roomList
  React.useEffect(() => {
    if (roomList.length > 0) {
      const exists = roomList.some((rm: any) => {
        const code = String(rm.code || rm.room_code || rm).trim().toUpperCase();
        return code === selectedRoomCode.toUpperCase() || code.includes(selectedRoomCode.toUpperCase());
      });
      if (!exists) {
        const firstValid = roomList.find((rm: any) => {
          const code = String(rm.code || rm.room_code || rm).trim();
          return code && code !== '--' && code !== '/AL/IL' && code !== 'VIRTUAL_LIBRARY';
        }) || roomList[0];
        if (firstValid) {
          setSelectedRoomCode(String(firstValid.code || firstValid.room_code || firstValid));
        }
      }
    }
  }, [roomList, selectedRoomCode]);

  // Filter & Search states (supports controlled or local state)
  const [categoryFilter, setCategoryFilter] = useState<'ALL' | 'CLASSROOM' | 'LAB' | 'GPU' | 'FACULTY' | 'OCCUPIED'>('ALL');
  const [localSearchQuery, setLocalSearchQuery] = useState<string>('');
  const [localSortBy, setLocalSortBy] = useState<'CODE_ASC' | 'CODE_DESC' | 'CAP_DESC' | 'CAP_ASC'>('CODE_ASC');

  const activeSearchQuery = externalSearchQuery !== undefined ? externalSearchQuery : localSearchQuery;
  const activeSetSearchQuery = setSearchQuery || setLocalSearchQuery;
  const activeSortBy = externalSortBy !== undefined ? externalSortBy : localSortBy;
  const activeSetSortBy = setSortBy || setLocalSortBy;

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

    function cleanCode(code: string) {
      return String(code || '').replace(/[^A-Za-z0-9]/g, '').toUpperCase();
    }

    activeSlots.forEach((s) => {
      if (s.day === inspectDay && Number(s.period) === Number(inspectPeriod)) {
        const rCode = String(s.room || s.room_code || s.roomCode || '').trim();
        if (rCode && rCode !== 'VIRTUAL_LIBRARY') {
          occRoomsMap.set(rCode.toUpperCase(), s);
          occRoomsMap.set(cleanCode(rCode), s);
        }

        const facArr = Array.isArray(s.faculty)
          ? s.faculty
          : Array.isArray(s.facultyNames)
          ? s.facultyNames
          : Array.isArray(s.faculty_names)
          ? s.faculty_names
          : typeof s.faculty === 'string' && s.faculty
          ? [s.faculty]
          : typeof s.facultyName === 'string' && s.facultyName
          ? [s.facultyName]
          : [];

        facArr.forEach((f: any) => {
          if (f) {
            const fStr = String(f).trim().toLowerCase();
            occFacultySet.add(fStr);
            occFacultySet.add(fStr.replace(/^(dr|prof|mr|ms|mrs|smt|sri)\.?\s*/i, '').replace(/[^a-z0-9]/g, ' ').trim());
          }
        });

        const fids = Array.isArray(s.faculty_ids) ? s.faculty_ids : (s.faculty_id ? [s.faculty_id] : []);
        fids.forEach((fid: any) => {
          if (fid) occFacultySet.add(`fid_${fid}`);
        });
      }
    });

    // 100% DB-driven rooms list
    const sourceRooms = roomList;

    const vacant: any[] = [];
    const occupied: any[] = [];

    sourceRooms.forEach((rm) => {
      const code = String(rm.code || rm.room_code || rm).trim();
      const upper = code.toUpperCase();
      const norm = cleanCode(code);
      const isOcc = occRoomsMap.has(upper) || occRoomsMap.has(norm);
      if (isOcc) {
        occupied.push({
          ...rm,
          slotInfo: occRoomsMap.get(upper) || occRoomsMap.get(norm),
        });
      } else {
        vacant.push(rm);
      }
    });

    const availFac = facultyList.filter((f) => {
      const fName = String(f.name || '').trim().toLowerCase();
      const fClean = fName.replace(/^(dr|prof|mr|ms|mrs|smt|sri)\.?\s*/i, '').replace(/[^a-z0-9]/g, ' ').trim();
      const isOcc = occFacultySet.has(fName) || occFacultySet.has(fClean) || (f.id ? occFacultySet.has(`fid_${f.id}`) : false);
      return !isOcc;
    });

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
        ...availableFaculty.map((f) => ({ ...f, _kind: 'faculty' })),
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
    if (activeSearchQuery) {
      const q = activeSearchQuery.toLowerCase().trim();
      list = list.filter((item) => {
        if (item._kind === 'faculty') {
          return (
            (item.name || '').toLowerCase().includes(q) ||
            (item.employee_id || '').toLowerCase().includes(q) ||
            (item.department || '').toLowerCase().includes(q)
          );
        }
        const code = String(item.code || item.room_code || '').toLowerCase();
        const block = String(item.block || '').toLowerCase();
        const sec = String(item.slotInfo?.section_name || item.slotInfo?.section || '').toLowerCase();
        const subj = String(item.slotInfo?.subject_code || item.slotInfo?.subject || '').toLowerCase();
        const facList = Array.isArray(item.slotInfo?.faculty)
          ? item.slotInfo.faculty.join(' ')
          : Array.isArray(item.slotInfo?.facultyNames)
          ? item.slotInfo.facultyNames.join(' ')
          : String(item.slotInfo?.faculty || item.slotInfo?.faculty_name || item.slotInfo?.facultyName || '');
        const matchesFac = facList.toLowerCase().includes(q);
        return code.includes(q) || block.includes(q) || sec.includes(q) || subj.includes(q) || matchesFac;
      });
    }

    // Sorting
    return list.sort((a, b) => {
      // In ALL view, preserve group precedence: vacant rooms first, then available faculty, then occupied
      if (categoryFilter === 'ALL' && a._kind !== b._kind) {
        const order: Record<string, number> = { venue: 1, faculty: 2, occupied: 3 };
        return (order[a._kind] || 99) - (order[b._kind] || 99);
      }

      if (a._kind === 'faculty' && b._kind === 'faculty') {
        if (activeSortBy === 'CODE_DESC') return (b.name || '').localeCompare(a.name || '');
        return (a.name || '').localeCompare(b.name || '');
      }

      const codeA = String(a.code || a.room_code || '');
      const codeB = String(b.code || b.room_code || '');
      const capA = Number(a.capacity || 60);
      const capB = Number(b.capacity || 60);

      if (activeSortBy === 'CODE_ASC') return codeA.localeCompare(codeB, undefined, { numeric: true });
      if (activeSortBy === 'CODE_DESC') return codeB.localeCompare(codeA, undefined, { numeric: true });
      if (activeSortBy === 'CAP_DESC') return capB - capA;
      if (activeSortBy === 'CAP_ASC') return capA - capB;
      return 0;
    });
  }, [categoryFilter, vacantRooms, freeClassrooms, freeLabs, freeGpuLabs, availableFaculty, occupiedRoomsList, activeSearchQuery, activeSortBy]);

  // Weekly Room Matrix Entries for the selected room
  const roomWeeklyEntries = useMemo((): SlotEntry[] => {
    if (!selectedRoomCode) return [];
    const normalized = selectedRoomCode.trim().toUpperCase();
    const cleanNorm = normalized.replace(/[^A-Z0-9]/g, '');

    const rawRoomSlots = activeSlots.filter((s) => {
      const r = String(s.room || s.room_code || s.roomCode || '').trim().toUpperCase();
      if (!r || r === 'VIRTUAL_LIBRARY') return false;
      if (r === normalized || r === `ROOM ${normalized}` || `ROOM ${r}` === normalized) return true;
      const cleanR = r.replace(/[^A-Z0-9]/g, '');
      if (cleanNorm && cleanR === cleanNorm) return true;
      if (cleanR.startsWith('ROOM') && cleanR.slice(4) === cleanNorm) return true;
      if (cleanNorm.startsWith('ROOM') && cleanNorm.slice(4) === cleanR) return true;
      return false;
    });
    return mapRawSlotsToSlotEntries(rawRoomSlots);
  }, [selectedRoomCode, activeSlots]);

  const handlePrint = () => {
    window.print();
  };

  return (
    <div className="w-full rounded-2xl border-2 border-slate-900 dark:border-slate-700 bg-white dark:bg-slate-950 shadow-xl overflow-hidden transition-all print:shadow-none print:border-none">
      {/* 1. EXECUTIVE INSTITUTIONAL BANNER (Matching Section Grid Pattern) */}
      <div className="py-2 px-3 sm:px-4 bg-gradient-to-r from-slate-950 via-slate-900 to-emerald-950 text-white border-b border-emerald-900/40 flex flex-col xl:flex-row items-start xl:items-center justify-between gap-2.5 relative overflow-hidden">
        {/* Ambient Glow */}
        <div className="absolute top-0 right-0 w-96 h-96 bg-emerald-500/10 rounded-full blur-3xl pointer-events-none -mr-20 -mt-20"></div>

        {/* Left: Brand Identity & Title */}
        <div className="flex items-center gap-3 relative z-10">
          <div className="p-2 bg-emerald-500/20 backdrop-blur-md rounded-xl border border-emerald-500/30 text-emerald-400 shadow-md shrink-0">
            <Building2 className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[10px] font-black uppercase tracking-wider text-emerald-300 bg-emerald-900/70 px-2 py-0.5 rounded border border-emerald-700/70">
                VFSTR ACSE • REAL-TIME VENUE &amp; RESOURCE INSPECTOR
              </span>
              <span className="text-slate-500 text-xs">•</span>
              <span className="text-xs font-semibold text-slate-300">
                Slot: {inspectDay} Period {inspectPeriod}
              </span>
            </div>

            <div className="mt-0.5 flex flex-wrap items-center gap-2.5">
              <h1 className="text-lg sm:text-xl font-black tracking-tight text-white flex items-center gap-2">
                Free Venues &amp; Available Resources
              </h1>
              <span className="text-[10px] font-mono px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-bold flex items-center gap-1.5 shadow-2xs">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
                {vacantRooms.length} Available
              </span>
            </div>
          </div>
        </div>

        {/* Right: High-Visibility Summary KPI Chips */}
        <div className="flex flex-wrap items-center gap-2 w-full xl:w-auto relative z-10">
          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <Building2 className="w-3.5 h-3.5 text-emerald-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">Classrooms:</span>
            <span className="font-black text-white text-xs">{freeClassrooms.length}</span>
          </div>

          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <FlaskConical className="w-3.5 h-3.5 text-blue-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">Labs:</span>
            <span className="font-black text-white text-xs">{freeLabs.length}</span>
          </div>

          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <Sparkles className="w-3.5 h-3.5 text-purple-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">GPU Labs:</span>
            <span className="font-black text-white text-xs">{freeGpuLabs.length}</span>
          </div>

          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <Users className="w-3.5 h-3.5 text-amber-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">Faculty:</span>
            <span className="font-black text-white text-xs">{availableFaculty.length}</span>
          </div>
        </div>
      </div>

      {/* 2. Unified Command & Scope Toolbar */}
      <div className="px-3 sm:px-4 py-1.5 bg-slate-50/95 dark:bg-slate-900/95 border-b border-slate-300 dark:border-slate-700 flex flex-col gap-1.5 text-xs">
        
        {/* Tier 1: Mode Switcher & Time/Scope Selectors (Left) + Search & Actions (Right) */}
        <div className="flex flex-wrap lg:flex-nowrap items-center justify-between gap-1.5 pb-1 border-b border-slate-200/90 dark:border-slate-800">
          {/* Left: Submode Switcher & Selectors */}
          <div className="flex items-center gap-1.5 flex-wrap sm:flex-nowrap">
            {/* View Submode Switcher Pills */}
            <div className="flex items-center gap-0.5 bg-slate-200/80 dark:bg-slate-800 p-0.5 rounded-xl border border-slate-300 dark:border-slate-700 shadow-2xs shrink-0">
              <button
                onClick={() => setViewSubMode('availability')}
                className={`px-2 py-0.5 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1 ${
                  viewSubMode === 'availability'
                    ? 'bg-emerald-600 text-white shadow-xs font-black'
                    : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                <LayoutGrid className="w-3.5 h-3.5" />
                <span>Availability</span>
              </button>
              <button
                onClick={() => setViewSubMode('matrix')}
                className={`px-2 py-0.5 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1 ${
                  viewSubMode === 'matrix'
                    ? 'bg-emerald-600 text-white shadow-xs font-black'
                    : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                <Calendar className="w-3.5 h-3.5" />
                <span>Room Matrix</span>
              </button>
            </div>

            {/* Version Selector */}
            {versions && versions.length > 0 && (
              <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2 py-0.5 rounded-xl shadow-2xs shrink-0">
                <Layers className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                <select
                  value={selectedVersionId}
                  onChange={(e) => onSelectVersionId(Number(e.target.value))}
                  className="bg-transparent text-slate-800 dark:text-slate-100 font-bold text-xs outline-none cursor-pointer max-w-[125px] truncate"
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

            {/* Day Selector (In Availability mode) */}
            {viewSubMode === 'availability' && (
              <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2 py-0.5 rounded-xl shadow-2xs shrink-0">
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
            )}

            {/* Period Selector (In Availability mode) */}
            {viewSubMode === 'availability' && (
              <div className="flex items-center gap-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 px-2 py-0.5 rounded-xl shadow-2xs shrink-0">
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
            )}

            {/* Room Selector (When in Weekly Room Matrix mode) */}
            {viewSubMode === 'matrix' && (
              <div className="flex items-center gap-1.5 bg-emerald-50 dark:bg-emerald-950/80 border border-emerald-300 dark:border-emerald-700 px-2.5 py-0.5 rounded-xl shadow-2xs shrink-0">
                <Building2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                <span className="text-[10px] font-extrabold uppercase text-emerald-700 dark:text-emerald-300">Room:</span>
                <select
                  value={selectedRoomCode}
                  onChange={(e) => setSelectedRoomCode(e.target.value)}
                  className="bg-transparent text-emerald-950 dark:text-emerald-100 font-black text-xs outline-none cursor-pointer max-w-[170px] truncate"
                  title="Select Target Venue"
                >
                  {roomList.map((rm: any) => {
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
          </div>

          {/* Right: Quick Search & Actions */}
          <div className="flex items-center gap-1.5 shrink-0">
            {/* Quick Search */}
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                placeholder="Search room, faculty, subject..."
                value={activeSearchQuery}
                onChange={(e) => activeSetSearchQuery(e.target.value)}
                className="pl-7 pr-3 py-1 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-semibold text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-emerald-500 w-32 sm:w-40 shadow-2xs"
              />
              {activeSearchQuery && (
                <button
                  onClick={() => activeSetSearchQuery('')}
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 text-xs font-bold"
                >
                  ✕
                </button>
              )}
            </div>

            {/* 4-Way Sorting */}
            <select
              value={activeSortBy}
              onChange={(e) => activeSetSortBy(e.target.value as any)}
              className="bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 px-2 py-1 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer max-w-[110px] truncate shrink-0"
              title="Sort Available Resources"
            >
              <option value="CODE_ASC" className="bg-white dark:bg-slate-900">Sort Code (A-Z)</option>
              <option value="CODE_DESC" className="bg-white dark:bg-slate-900">Sort Code (Z-A)</option>
              <option value="CAP_DESC" className="bg-white dark:bg-slate-900">Cap (High→Low)</option>
              <option value="CAP_ASC" className="bg-white dark:bg-slate-900">Cap (Low→High)</option>
            </select>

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

        {/* Tier 2: Category Filter Pills (When in Availability submode) */}
        {viewSubMode === 'availability' && (
          <div className="flex items-center gap-1 overflow-x-auto no-scrollbar py-0.5 text-xs">
            <span className="font-extrabold text-slate-400 dark:text-slate-500 mr-1 flex items-center gap-1 text-[11px] uppercase tracking-wider shrink-0">
              <Filter className="w-3 h-3 text-emerald-600 dark:text-emerald-400" /> Filter:
            </span>
            <button
              onClick={() => setCategoryFilter('ALL')}
              className={`px-2 py-0.5 rounded-lg font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1 text-xs ${
                categoryFilter === 'ALL'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
              }`}
            >
              All Free Venues <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">{vacantRooms.length}</span>
            </button>
            <button
              onClick={() => setCategoryFilter('CLASSROOM')}
              className={`px-2 py-0.5 rounded-lg font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1 text-xs ${
                categoryFilter === 'CLASSROOM'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
              }`}
            >
              Classrooms <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">{freeClassrooms.length}</span>
            </button>
            <button
              onClick={() => setCategoryFilter('LAB')}
              className={`px-2 py-0.5 rounded-lg font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1 text-xs ${
                categoryFilter === 'LAB'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
              }`}
            >
              Labs <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">{freeLabs.length}</span>
            </button>
            <button
              onClick={() => setCategoryFilter('GPU')}
              className={`px-2 py-0.5 rounded-lg font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1 text-xs ${
                categoryFilter === 'GPU'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
              }`}
            >
              GPU Labs <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">{freeGpuLabs.length}</span>
            </button>
            <button
              onClick={() => setCategoryFilter('FACULTY')}
              className={`px-2 py-0.5 rounded-lg font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1 text-xs ${
                categoryFilter === 'FACULTY'
                  ? 'bg-emerald-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
              }`}
            >
              Faculty <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">{availableFaculty.length}</span>
            </button>
            <button
              onClick={() => setCategoryFilter('OCCUPIED')}
              className={`px-2 py-0.5 rounded-lg font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1 text-xs ${
                categoryFilter === 'OCCUPIED'
                  ? 'bg-rose-600 text-white shadow-xs font-black'
                  : 'bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'
              }`}
            >
              Occupied <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-rose-700/60 text-white">{occupiedRoomsList.length}</span>
            </button>
          </div>
        )}
      </div>

      {/* 3. BODY CONTENT: Slot Availability vs Weekly Room Matrix */}
      <div className="p-4 sm:p-5 space-y-4">
        {viewSubMode === 'availability' ? (
          <div className="space-y-4">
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
              {roomWeeklyEntries.length > 0 ? `${roomWeeklyEntries.length} Scheduled Slots` : '0 Scheduled Slots (100% Vacant)'}
            </span>
          </div>

          {roomWeeklyEntries.length === 0 && (
            <div className="p-8 text-center bg-emerald-50/40 dark:bg-emerald-950/20 rounded-2xl border border-dashed border-emerald-300 dark:border-emerald-800 space-y-2">
              <CheckCircle2 className="w-8 h-8 text-emerald-600 dark:text-emerald-400 mx-auto" />
              <h4 className="font-bold text-sm text-slate-800 dark:text-slate-200">
                Room {selectedRoomCode} is Completely Free All Week
              </h4>
              <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto">
                No classes or sections are scheduled in this venue for the entire week (Monday–Saturday). This venue has 100% vacancy available for ad-hoc bookings or timetable adjustments.
              </p>
            </div>
          )}

          <TimetableGrid
            sectionName={`Room ${selectedRoomCode}`}
            entries={roomWeeklyEntries}
            mode="room"
            versions={versions}
            selectedVersionId={selectedVersionId}
            onSelectVersionId={onSelectVersionId}
            onCellClick={onCellClick}
            hideHeader={false}
            showDownloadBtn={true}
            isFullWidth={true}
          />
        </div>
      )}
      </div>
    </div>
  );
}
