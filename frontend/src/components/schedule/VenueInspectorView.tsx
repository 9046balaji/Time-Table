'use client';

import React, { useState, useMemo } from 'react';
import { formatVersionStatusTag } from '@/lib/versionSort';
import {
  Building2,
  Search,
  Filter,
  CheckCircle2,
  FlaskConical,
  Sparkles,
  Layers,
  Calendar,
  Clock,
  Printer,
  Download,
  LayoutGrid,
  Cpu,
  ChevronRight,
} from 'lucide-react';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';
import { Faculty, ConfiguredTimeSlot, PeriodConfigSlot } from '@/lib/types';
import { mapRawSlotsToSlotEntries } from './scheduleUtils';
import { getVenueEnrichedMetadata } from '@/lib/constants/venueFeatures';

const DEFAULT_DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
const DEFAULT_PERIODS_LIST = [1, 2, 3, 4, 5, 6, 7, 8];

export interface VenueInspectorViewProps {
  allVersionSlots: any[];
  cohortAllSlots: any[];
  roomList: any[];
  facultyList?: Faculty[];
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
  sortBy?: 'CODE_ASC' | 'CODE_DESC' | 'CAP_DESC' | 'CAP_ASC' | 'UTIL_DESC';
  setSortBy?: (s: any) => void;
  onCellClick?: (slot: SlotEntry) => void;
  onSelectFaculty?: (id: number) => void;
  calendarDays?: string[];
  calendarPeriods?: number[];
  bookableCoordinates?: Array<{ day: string; period: number; shift_code?: string | null }>;
  timeSlots?: ConfiguredTimeSlot[];
  periodConfigs?: PeriodConfigSlot[];
  initialRoomCode?: string;
}

export function VenueInspectorView({
  allVersionSlots,
  cohortAllSlots,
  roomList,
  versions,
  selectedVersionId,
  onSelectVersionId,
  calendarDays,
  calendarPeriods,
  bookableCoordinates,
  inspectDay,
  setInspectDay,
  inspectPeriod,
  setInspectPeriod,
  searchQuery: externalSearchQuery,
  setSearchQuery,
  sortBy: externalSortBy,
  setSortBy,
  onCellClick,
  timeSlots,
  periodConfigs,
  initialRoomCode,
}: VenueInspectorViewProps) {
  // View sub-mode: Slot Availability Inspector vs Weekly Room Schedule Matrix
  const [viewSubMode, setViewSubMode] = useState<'availability' | 'matrix'>(() =>
    initialRoomCode ? 'matrix' : 'availability'
  );

  // Selected Room for Weekly Room Schedule Matrix
  const [selectedRoomCode, setSelectedRoomCode] = useState<string>(() => initialRoomCode || '');

  React.useEffect(() => {
    const trimmed = String(initialRoomCode || '').trim();
    if (!trimmed) return;
    setViewSubMode('matrix');
    setSelectedRoomCode(trimmed);
  }, [initialRoomCode]);

  // Filter & Search states
  const [categoryFilter, setCategoryFilter] = useState<'ALL_FREE' | 'ALL_VENUES' | 'CLASSROOM' | 'LAB' | 'GPU' | 'PROJECT' | 'OCCUPIED'>('ALL_FREE');
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'FREE' | 'OCCUPIED'>('ALL');
  const [localSearchQuery, setLocalSearchQuery] = useState<string>('');
  const [localSortBy, setLocalSortBy] = useState<'CODE_ASC' | 'CODE_DESC' | 'CAP_DESC' | 'CAP_ASC' | 'UTIL_DESC'>('CODE_ASC');

  const activeSearchQuery = externalSearchQuery !== undefined ? externalSearchQuery : localSearchQuery;
  const activeSetSearchQuery = setSearchQuery || setLocalSearchQuery;
  const activeSortBy = externalSortBy !== undefined ? externalSortBy : localSortBy;
  const activeSetSortBy = setSortBy || setLocalSortBy;

  // Active slots source
  const activeSlots = allVersionSlots.length > 0 ? allVersionSlots : cohortAllSlots;

  // Filter out non-physical rooms like VIRTUAL_LIBRARY from roomList
  const physicalRoomsList = useMemo(() => {
    return (roomList || []).filter((rm: any) => {
      const code = String(rm.code || rm.room_code || rm || '').trim().toUpperCase();
      const type = String(rm.room_type || rm.type || '').toUpperCase();
      return code && code !== 'VIRTUAL_LIBRARY' && type !== 'VIRTUAL_ROOM' && rm.is_available !== false;
    });
  }, [roomList]);

  // Auto-sync selectedRoomCode when physicalRoomsList loads if current is not found
  React.useEffect(() => {
    if (physicalRoomsList.length > 0) {
      const exists = physicalRoomsList.some((rm: any) => {
        const code = String(rm.code || rm.room_code || rm).trim().toUpperCase();
        return code === selectedRoomCode.toUpperCase() || code.includes(selectedRoomCode.toUpperCase());
      });
      if (!exists) {
        const firstValid = physicalRoomsList.find((rm: any) => {
          const code = String(rm.code || rm.room_code || rm).trim();
          return code && code !== '--' && code !== '/AL/IL' && code !== 'VIRTUAL_LIBRARY';
        }) || physicalRoomsList[0];
        if (firstValid) {
          setSelectedRoomCode(String(firstValid.code || firstValid.room_code || firstValid));
        }
      }
    }
  }, [physicalRoomsList, selectedRoomCode]);

  // Compute Occupied and Vacant rooms for the selected Day & Period
  const {
    vacantRooms,
    occupiedRoomsList,
    allCategorizedRooms,
  } = useMemo(() => {
    const occRoomsMap = new Map<string, any>();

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
      }
    });

    const vacant: any[] = [];
    const occupied: any[] = [];
    const allRooms: any[] = [];

    physicalRoomsList.forEach((rm) => {
      const code = String(rm.code || rm.room_code || rm).trim();
      const upper = code.toUpperCase();
      const norm = cleanCode(code);
      const isOcc = occRoomsMap.has(upper) || occRoomsMap.has(norm);
      const slotInfo = occRoomsMap.get(upper) || occRoomsMap.get(norm) || null;

      const itemWithMeta = {
        ...rm,
        _kind: isOcc ? 'occupied' : 'venue',
        isOccupied: isOcc,
        slotInfo,
      };

      allRooms.push(itemWithMeta);
      if (isOcc) {
        occupied.push(itemWithMeta);
      } else {
        vacant.push(itemWithMeta);
      }
    });

    return {
      vacantRooms: vacant,
      occupiedRoomsList: occupied,
      allCategorizedRooms: allRooms,
    };
  }, [activeSlots, inspectDay, inspectPeriod, physicalRoomsList]);

  // Derived breakdowns of physical rooms
  const freeClassrooms = useMemo(() => {
    return vacantRooms.filter((rm) => {
      const meta = getVenueEnrichedMetadata(rm);
      return meta.roomType === 'classroom';
    });
  }, [vacantRooms]);

  const allClassrooms = useMemo(() => {
    return allCategorizedRooms.filter((rm) => {
      const meta = getVenueEnrichedMetadata(rm);
      return meta.roomType === 'classroom';
    });
  }, [allCategorizedRooms]);

  const freeLabs = useMemo(() => {
    return vacantRooms.filter((rm) => {
      const meta = getVenueEnrichedMetadata(rm);
      return meta.roomType === 'computer_lab';
    });
  }, [vacantRooms]);

  const allLabs = useMemo(() => {
    return allCategorizedRooms.filter((rm) => {
      const meta = getVenueEnrichedMetadata(rm);
      return meta.roomType === 'computer_lab';
    });
  }, [allCategorizedRooms]);

  const freeGpuLabs = useMemo(() => {
    return vacantRooms.filter((rm) => {
      const meta = getVenueEnrichedMetadata(rm);
      return meta.roomType === 'gpu_lab';
    });
  }, [vacantRooms]);

  const allGpuLabs = useMemo(() => {
    return allCategorizedRooms.filter((rm) => {
      const meta = getVenueEnrichedMetadata(rm);
      return meta.roomType === 'gpu_lab';
    });
  }, [allCategorizedRooms]);

  const freeProjectRooms = useMemo(() => {
    return vacantRooms.filter((rm) => {
      const meta = getVenueEnrichedMetadata(rm);
      return meta.roomType === 'project_room';
    });
  }, [vacantRooms]);

  const allProjectRooms = useMemo(() => {
    return allCategorizedRooms.filter((rm) => {
      const meta = getVenueEnrichedMetadata(rm);
      return meta.roomType === 'project_room';
    });
  }, [allCategorizedRooms]);

  // Filtered and Sorted list for Slot Availability view
  const processedAvailabilityList = useMemo(() => {
    let list: any[] = [];

    if (categoryFilter === 'ALL_FREE') {
      list = [...vacantRooms];
    } else if (categoryFilter === 'ALL_VENUES') {
      list = [...allCategorizedRooms];
    } else if (categoryFilter === 'CLASSROOM') {
      list = allCategorizedRooms.filter((rm) => getVenueEnrichedMetadata(rm).roomType === 'classroom');
    } else if (categoryFilter === 'LAB') {
      list = allCategorizedRooms.filter((rm) => getVenueEnrichedMetadata(rm).roomType === 'computer_lab');
    } else if (categoryFilter === 'GPU') {
      list = allCategorizedRooms.filter((rm) => getVenueEnrichedMetadata(rm).roomType === 'gpu_lab');
    } else if (categoryFilter === 'PROJECT') {
      list = allCategorizedRooms.filter((rm) => getVenueEnrichedMetadata(rm).roomType === 'project_room');
    } else if (categoryFilter === 'OCCUPIED') {
      list = [...occupiedRoomsList];
    }

    // Secondary status filter
    if (statusFilter === 'FREE') {
      list = list.filter((item) => !item.isOccupied);
    } else if (statusFilter === 'OCCUPIED') {
      list = list.filter((item) => item.isOccupied);
    }

    // Quick Search filter
    if (activeSearchQuery) {
      const q = activeSearchQuery.toLowerCase().trim();
      list = list.filter((item) => {
        const meta = getVenueEnrichedMetadata(item);
        const code = String(item.code || item.room_code || '').toLowerCase();
        const block = String(item.block || meta.block || '').toLowerCase();
        const floor = String(item.floor || meta.floorLabel || '').toLowerCase();
        const type = String(meta.typeLabel || '').toLowerCase();
        const desc = String(meta.description || '').toLowerCase();
        const features = meta.features.join(' ').toLowerCase();

        const sec = String(item.slotInfo?.section_name || item.slotInfo?.section || '').toLowerCase();
        const subj = String(item.slotInfo?.subject_code || item.slotInfo?.subject || '').toLowerCase();
        const facList = Array.isArray(item.slotInfo?.faculty)
          ? item.slotInfo.faculty.join(' ')
          : Array.isArray(item.slotInfo?.facultyNames)
          ? item.slotInfo.facultyNames.join(' ')
          : String(item.slotInfo?.faculty || item.slotInfo?.faculty_name || item.slotInfo?.facultyName || '');
        const matchesFac = facList.toLowerCase().includes(q);

        return (
          code.includes(q) ||
          block.includes(q) ||
          floor.includes(q) ||
          type.includes(q) ||
          desc.includes(q) ||
          features.includes(q) ||
          sec.includes(q) ||
          subj.includes(q) ||
          matchesFac
        );
      });
    }

    // Sorting
    return list.sort((a, b) => {
      const codeA = String(a.code || a.room_code || '');
      const codeB = String(b.code || b.room_code || '');
      const capA = Number(a.capacity || 60);
      const capB = Number(b.capacity || 60);
      const utilA = Number(a.utilization_pct || 0);
      const utilB = Number(b.utilization_pct || 0);

      if (activeSortBy === 'CODE_ASC') return codeA.localeCompare(codeB, undefined, { numeric: true });
      if (activeSortBy === 'CODE_DESC') return codeB.localeCompare(codeA, undefined, { numeric: true });
      if (activeSortBy === 'CAP_DESC') return capB - capA;
      if (activeSortBy === 'CAP_ASC') return capA - capB;
      if (activeSortBy === 'UTIL_DESC') return utilB - utilA;
      return 0;
    });
  }, [categoryFilter, statusFilter, vacantRooms, occupiedRoomsList, allCategorizedRooms, activeSearchQuery, activeSortBy]);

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
    <div className="w-full rounded-2xl border border-border bg-card shadow-md overflow-hidden transition-all print:shadow-none print:border-none">
      {/* 1. EXECUTIVE INSTITUTIONAL BANNER */}
      <div className="py-2.5 px-3 sm:px-5 bg-gradient-to-r from-slate-950 via-slate-900 to-emerald-950 text-white border-b border-emerald-900/40 flex flex-col xl:flex-row items-start xl:items-center justify-between gap-3 relative overflow-hidden">
        {/* Ambient Glow */}
        <div className="absolute top-0 right-0 w-96 h-96 bg-emerald-500/10 rounded-full blur-3xl pointer-events-none -mr-20 -mt-20"></div>

        {/* Left: Brand Identity & Title */}
        <div className="flex items-center gap-3 relative z-10">
          <div className="p-2.5 bg-emerald-500/20 backdrop-blur-md rounded-xl border border-emerald-500/30 text-emerald-300 shadow-sm shrink-0">
            <Building2 className="w-5 h-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[10px] font-black uppercase tracking-wider text-emerald-300 bg-emerald-900/70 px-2 py-0.5 rounded border border-emerald-700/70">
                PHYSICAL VENUE &amp; ROOM INSPECTOR
              </span>
              <span className="text-slate-500 text-xs">•</span>
              <span className="text-xs font-semibold text-slate-300">
                Inspection Slot: {inspectDay} Period {inspectPeriod}
              </span>
            </div>

            <div className="mt-0.5 flex flex-wrap items-center gap-2.5">
              <h1 className="text-lg sm:text-xl font-black tracking-tight text-white flex items-center gap-2">
                Free Venues &amp; Room Directory
              </h1>
              <span className="text-[10.5px] font-mono px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-bold flex items-center gap-1.5 shadow-2xs">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
                {vacantRooms.length} of {physicalRoomsList.length} Venues Free
              </span>
            </div>
          </div>
        </div>

        {/* Right: Summary KPI Chips */}
        <div className="flex flex-wrap items-center gap-2 w-full xl:w-auto relative z-10">
          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <Building2 className="w-3.5 h-3.5 text-emerald-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">Classrooms:</span>
            <span className="font-black text-white text-xs">
              {freeClassrooms.length}{' '}
              <span className="text-slate-400 text-[10px] font-normal">/ {allClassrooms.length}</span>
            </span>
          </div>

          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <FlaskConical className="w-3.5 h-3.5 text-blue-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">Comp Labs:</span>
            <span className="font-black text-white text-xs">
              {freeLabs.length} <span className="text-slate-400 text-[10px] font-normal">/ {allLabs.length}</span>
            </span>
          </div>

          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <Sparkles className="w-3.5 h-3.5 text-purple-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">GPU Labs:</span>
            <span className="font-black text-white text-xs">
              {freeGpuLabs.length}{' '}
              <span className="text-slate-400 text-[10px] font-normal">/ {allGpuLabs.length}</span>
            </span>
          </div>

          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/10 backdrop-blur-md border border-white/15 text-xs">
            <Cpu className="w-3.5 h-3.5 text-amber-300" />
            <span className="text-slate-400 text-[10px] uppercase font-bold">Project:</span>
            <span className="font-black text-white text-xs">
              {freeProjectRooms.length}{' '}
              <span className="text-slate-400 text-[10px] font-normal">/ {allProjectRooms.length}</span>
            </span>
          </div>

          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-rose-500/20 backdrop-blur-md border border-rose-500/30 text-xs">
            <span className="w-2 h-2 rounded-full bg-rose-400"></span>
            <span className="text-rose-200 text-[10px] uppercase font-bold">Occupied:</span>
            <span className="font-black text-rose-300 text-xs">{occupiedRoomsList.length}</span>
          </div>
        </div>
      </div>

      {/* 2. Unified Command & Scope Toolbar */}
      <div className="px-3 sm:px-4 py-2 bg-muted/30 border-b border-border flex flex-col gap-2 text-xs">
        {/* Tier 1: Submode Switcher & Day/Period Selectors (Left) + Search & Sorting (Right) */}
        <div className="flex flex-wrap items-center justify-between gap-2 pb-1.5 border-b border-border/60">
          {/* Left: View Mode & Time Slot Selectors */}
          <div className="flex items-center gap-2 flex-wrap min-w-0">
            {/* View Submode Switcher Pills */}
            <div className="flex items-center gap-0.5 bg-muted p-0.5 rounded-xl border border-border shadow-2xs shrink-0">
              <button
                onClick={() => setViewSubMode('availability')}
                className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                  viewSubMode === 'availability'
                    ? 'bg-emerald-700 text-white shadow-xs font-black'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <LayoutGrid className="w-3.5 h-3.5" />
                <span>Venue Availability</span>
              </button>
              <button
                onClick={() => setViewSubMode('matrix')}
                className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                  viewSubMode === 'matrix'
                    ? 'bg-emerald-700 text-white shadow-xs font-black'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Calendar className="w-3.5 h-3.5" />
                <span>Weekly Room Matrix</span>
              </button>
            </div>

            {/* Version Track Selector */}
            {versions && versions.length > 0 && (
              <div className="flex items-center gap-1 bg-background border border-border px-2 py-0.5 rounded-xl shadow-2xs shrink-0">
                <Layers className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                <select
                  value={selectedVersionId}
                  onChange={(e) => onSelectVersionId(Number(e.target.value))}
                  className="bg-transparent text-foreground font-bold text-xs outline-none cursor-pointer max-w-[200px] truncate"
                  title="Select Timetable Version Track"
                  aria-label="Select Timetable Version"
                >
                  {versions.map((v) => (
                    <option key={v.id} value={v.id} className="bg-background text-foreground">
                      V-{v.version_label} ({v.hard_violations_count} Clashes{formatVersionStatusTag(v)})
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* Day Selector (In Availability mode) */}
            {viewSubMode === 'availability' && (
              <div className="flex items-center gap-1 bg-background border border-border px-2.5 py-1 rounded-xl shadow-2xs shrink-0">
                <Calendar className="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                <span className="text-[10px] font-extrabold uppercase text-muted-foreground hidden sm:inline">
                  Day:
                </span>
                <select
                  value={inspectDay}
                  onChange={(e) => setInspectDay(e.target.value)}
                  className="bg-transparent text-foreground font-black text-xs outline-none cursor-pointer"
                  title="Select Day of the Week"
                  aria-label="Select Day of Week"
                >
                  {(calendarDays && calendarDays.length > 0
                    ? calendarDays.map((d) => d.trim().toUpperCase())
                    : Array.from(new Set([...DEFAULT_DAYS, ...allVersionSlots.map((s) => String(s?.day || '').trim().toUpperCase()).filter(Boolean)]))
                  ).map((d) => (
                    <option key={d} value={d} className="bg-background text-foreground font-bold">
                      {d}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* Period Selector (In Availability mode) */}
            {viewSubMode === 'availability' && (
              <div className="flex items-center gap-1 bg-background border border-border px-2.5 py-1 rounded-xl shadow-2xs shrink-0">
                <Clock className="w-3.5 h-3.5 text-muted-foreground shrink-0" />
                <span className="text-[10px] font-extrabold uppercase text-muted-foreground hidden sm:inline">
                  Period:
                </span>
                <select
                  value={inspectPeriod}
                  onChange={(e) => setInspectPeriod(Number(e.target.value))}
                  className="bg-transparent text-foreground font-black text-xs outline-none cursor-pointer"
                  title="Select Period Slot"
                  aria-label="Select Period Slot"
                >
                  {(calendarPeriods && calendarPeriods.length > 0
                    ? [...calendarPeriods].sort((a, b) => a - b)
                    : (() => {
                        const maxP = allVersionSlots.reduce((m, s) => Math.max(m, Number(s?.period) || 0), 0);
                        return maxP > DEFAULT_PERIODS_LIST.length
                          ? Array.from({ length: maxP }, (_, i) => i + 1)
                          : DEFAULT_PERIODS_LIST;
                      })()
                  ).map((p) => (
                    <option key={p} value={p} className="bg-background text-foreground font-bold">
                      Period {p}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* Room Selector (When in Weekly Room Matrix mode) */}
            {viewSubMode === 'matrix' && (
              <div className="flex items-center gap-1.5 bg-emerald-500/10 border border-emerald-500/20 px-2.5 py-1 rounded-xl shadow-2xs shrink-0">
                <Building2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                <span className="text-[10px] font-extrabold uppercase text-emerald-700 dark:text-emerald-300">
                  Room:
                </span>
                <select
                  value={selectedRoomCode}
                  onChange={(e) => setSelectedRoomCode(e.target.value)}
                  className="bg-transparent text-foreground font-black text-xs outline-none cursor-pointer max-w-[260px] truncate"
                  title="Select Target Venue"
                  aria-label="Select Target Venue"
                >
                  {physicalRoomsList.map((rm: any) => {
                    const c = String(rm.code || rm.room_code || rm);
                    const meta = getVenueEnrichedMetadata(rm);
                    return (
                      <option key={c} value={c} className="bg-background text-foreground font-bold">
                        Room {c} ({meta.typeLabel} · {meta.floorLabel})
                      </option>
                    );
                  })}
                </select>
              </div>
            )}
          </div>

          {/* Right: Quick Search, Sort & Print Actions */}
          <div className="flex flex-wrap items-center gap-1.5">
            {viewSubMode === 'availability' && (
              <>
                {/* Quick Search */}
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    placeholder="Search venue or feature..."
                    value={activeSearchQuery}
                    onChange={(e) => activeSetSearchQuery(e.target.value)}
                    aria-label="Search venue"
                    className="!pl-8 !pr-7 h-8 bg-background border border-border rounded-xl text-xs font-semibold text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-emerald-500 w-48 sm:w-56 shadow-2xs"
                  />
                  {activeSearchQuery && (
                    <button
                      onClick={() => activeSetSearchQuery('')}
                      aria-label="Clear search"
                      className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground text-xs font-bold cursor-pointer"
                    >
                      ✕
                    </button>
                  )}
                </div>

                {/* 5-Way Sorting */}
                <select
                  value={activeSortBy}
                  onChange={(e) => activeSetSortBy(e.target.value as any)}
                  className="h-8 bg-background border border-border text-foreground px-2.5 rounded-xl text-xs font-bold shadow-2xs outline-none cursor-pointer shrink-0"
                  title="Sort Venues"
                  aria-label="Sort Venues"
                >
                  <option value="CODE_ASC">Room Code (A-Z)</option>
                  <option value="CODE_DESC">Room Code (Z-A)</option>
                  <option value="CAP_DESC">Cap (High→Low)</option>
                  <option value="CAP_ASC">Cap (Low→High)</option>
                  <option value="UTIL_DESC">Util (High→Low)</option>
                </select>
              </>
            )}

            <button
              onClick={handlePrint}
              title="Print Inspection Report"
              aria-label="Print Report"
              className="p-1.5 rounded-xl border border-border bg-background hover:bg-muted text-foreground cursor-pointer shadow-2xs transition-colors"
            >
              <Printer className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={handlePrint}
              title="Export Inspection PDF"
              className="flex items-center gap-1 px-2.5 py-1 rounded-xl bg-gradient-to-r from-emerald-700 to-teal-700 hover:from-emerald-800 hover:to-teal-800 text-white font-black text-xs shadow-md shadow-emerald-500/20 cursor-pointer transition-all whitespace-nowrap"
            >
              <Download className="w-3 h-3" />
              <span>PDF</span>
            </button>
          </div>
        </div>

        {/* Tier 2: Category Filter Pills & Status Filter */}
        {viewSubMode === 'availability' && (
          <div className="flex flex-wrap items-center justify-between gap-2 py-0.5 text-xs">
            {/* Primary Venue Category Filters */}
            <div className="flex items-center gap-1 overflow-x-auto no-scrollbar">
              <span className="font-extrabold text-muted-foreground mr-1 flex items-center gap-1 text-[11px] uppercase tracking-wider shrink-0">
                <Filter className="w-3 h-3 text-emerald-600 dark:text-emerald-400" /> Filter:
              </span>

              {/* 1. All Free Venues (Default) */}
              <button
                onClick={() => setCategoryFilter('ALL_FREE')}
                className={`px-2.5 py-1 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 text-xs ${
                  categoryFilter === 'ALL_FREE'
                    ? 'bg-emerald-700 text-white shadow-xs font-black'
                    : 'bg-background border border-border text-foreground hover:bg-muted'
                }`}
              >
                All Free Venues{' '}
                <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">
                  {vacantRooms.length}
                </span>
              </button>

              {/* 2. All Venues */}
              <button
                onClick={() => setCategoryFilter('ALL_VENUES')}
                className={`px-2.5 py-1 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 text-xs ${
                  categoryFilter === 'ALL_VENUES'
                    ? 'bg-foreground text-background shadow-xs font-black'
                    : 'bg-background border border-border text-foreground hover:bg-muted'
                }`}
              >
                All Venues{' '}
                <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-muted-foreground/30 text-foreground">
                  {physicalRoomsList.length}
                </span>
              </button>

              {/* 3. Classrooms */}
              <button
                onClick={() => setCategoryFilter('CLASSROOM')}
                className={`px-2.5 py-1 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 text-xs ${
                  categoryFilter === 'CLASSROOM'
                    ? 'bg-emerald-700 text-white shadow-xs font-black'
                    : 'bg-background border border-border text-foreground hover:bg-muted'
                }`}
              >
                Classrooms{' '}
                <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-700/60 text-white">
                  {freeClassrooms.length} free
                </span>
              </button>

              {/* 4. Computer Labs */}
              <button
                onClick={() => setCategoryFilter('LAB')}
                className={`px-2.5 py-1 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 text-xs ${
                  categoryFilter === 'LAB'
                    ? 'bg-blue-600 text-white shadow-xs font-black'
                    : 'bg-background border border-border text-foreground hover:bg-muted'
                }`}
              >
                Computer Labs{' '}
                <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-blue-700/60 text-white">
                  {freeLabs.length} free
                </span>
              </button>

              {/* 5. GPU AI Labs */}
              <button
                onClick={() => setCategoryFilter('GPU')}
                className={`px-2.5 py-1 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 text-xs ${
                  categoryFilter === 'GPU'
                    ? 'bg-purple-600 text-white shadow-xs font-black'
                    : 'bg-background border border-border text-foreground hover:bg-muted'
                }`}
              >
                GPU AI Labs{' '}
                <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-purple-700/60 text-white">
                  {freeGpuLabs.length} free
                </span>
              </button>

              {/* 6. Project Labs */}
              <button
                onClick={() => setCategoryFilter('PROJECT')}
                className={`px-2.5 py-1 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 text-xs ${
                  categoryFilter === 'PROJECT'
                    ? 'bg-amber-600 text-white shadow-xs font-black'
                    : 'bg-background border border-border text-foreground hover:bg-muted'
                }`}
              >
                Project Labs{' '}
                <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-amber-700/60 text-white">
                  {freeProjectRooms.length} free
                </span>
              </button>

              {/* 7. Occupied Only */}
              <button
                onClick={() => setCategoryFilter('OCCUPIED')}
                className={`px-2.5 py-1 rounded-xl font-bold transition-all cursor-pointer shrink-0 flex items-center gap-1.5 text-xs ${
                  categoryFilter === 'OCCUPIED'
                    ? 'bg-rose-600 text-white shadow-xs font-black'
                    : 'bg-background border border-border text-foreground hover:bg-muted'
                }`}
              >
                Occupied Only{' '}
                <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-rose-700/60 text-white">
                  {occupiedRoomsList.length}
                </span>
              </button>
            </div>

            {/* Secondary Status Toggle */}
            {categoryFilter !== 'ALL_FREE' && categoryFilter !== 'OCCUPIED' && (
              <div className="flex items-center gap-1 bg-muted p-0.5 rounded-xl border border-border shrink-0">
                <span className="text-[10px] font-extrabold uppercase text-muted-foreground px-1.5">Status:</span>
                <button
                  onClick={() => setStatusFilter('ALL')}
                  className={`px-2 py-0.5 rounded-lg text-[11px] font-bold transition-all cursor-pointer ${
                    statusFilter === 'ALL'
                      ? 'bg-primary text-primary-foreground shadow-2xs font-extrabold'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  All
                </button>
                <button
                  onClick={() => setStatusFilter('FREE')}
                  className={`px-2 py-0.5 rounded-lg text-[11px] font-bold transition-all cursor-pointer ${
                    statusFilter === 'FREE'
                      ? 'bg-emerald-700 text-white shadow-2xs font-extrabold'
                      : 'text-muted-foreground hover:text-emerald-600'
                  }`}
                >
                  Free
                </button>
                <button
                  onClick={() => setStatusFilter('OCCUPIED')}
                  className={`px-2 py-0.5 rounded-lg text-[11px] font-bold transition-all cursor-pointer ${
                    statusFilter === 'OCCUPIED'
                      ? 'bg-rose-600 text-white shadow-2xs font-extrabold'
                      : 'text-muted-foreground hover:text-rose-600'
                  }`}
                >
                  Occupied
                </button>
              </div>
            )}
          </div>
        )}
      </div>

      {/* 3. BODY CONTENT: Slot Availability vs Weekly Room Matrix */}
      <div className="p-3.5 sm:p-5 space-y-4">
        {viewSubMode === 'availability' ? (
          <div className="space-y-4">
            {/* Cards Grid */}
            {processedAvailabilityList.length === 0 ? (
              <div className="py-20 text-center text-muted-foreground text-sm font-medium bg-card rounded-2xl border border-dashed border-border space-y-2">
                <Building2 className="w-10 h-10 text-muted-foreground/40 mx-auto" />
                <h4 className="font-bold text-foreground">No matching venues found</h4>
                <p className="text-xs text-muted-foreground max-w-sm mx-auto">
                  No physical rooms matched your search and filter criteria for {inspectDay} Period {inspectPeriod}.
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4 gap-3.5">
                {processedAvailabilityList.map((item, idx) => {
                  const meta = getVenueEnrichedMetadata(item);
                  const code = meta.code;
                  const isOcc = Boolean(item.isOccupied);
                  const cap = meta.capacity;
                  const isGpu = meta.gpuCapable;
                  const isLab = meta.roomType === 'computer_lab';
                  const isProj = meta.roomType === 'project_room';
                  const utilPct = Number(item.utilization_pct || 0);
                  const occSlots = Number(item.occupied_slots || 0);

                  // CASE 1: OCCUPIED ROOM CARD
                  if (isOcc) {
                    const sec = item.slotInfo?.section_name || item.slotInfo?.section || 'Assigned Cohort';
                    const subj = item.slotInfo?.subject_code || item.slotInfo?.subject || 'Subject';
                    const fac = Array.isArray(item.slotInfo?.faculty)
                      ? item.slotInfo.faculty.join(', ')
                      : Array.isArray(item.slotInfo?.facultyNames)
                      ? item.slotInfo.facultyNames.join(', ')
                      : String(
                          item.slotInfo?.faculty ||
                            item.slotInfo?.faculty_name ||
                            item.slotInfo?.facultyName ||
                            'Instructor'
                        );

                    return (
                      <div
                        key={`occ-${code}-${idx}`}
                        className="bg-card p-4 rounded-2xl border border-rose-200 dark:border-rose-900/60 shadow-2xs hover:shadow-md transition-all flex flex-col justify-between gap-3 relative overflow-hidden group"
                      >
                        {/* Status accent bar */}
                        <div className="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-rose-500 to-amber-500"></div>

                        {/* Top: Header & Badges */}
                        <div className="space-y-2">
                        <div className="flex items-start justify-between gap-2 min-w-0">
                          <div className="flex items-center gap-2.5 min-w-0 flex-1">
                            <div className="p-2 rounded-xl bg-rose-500/10 text-rose-600 dark:text-rose-400 border border-rose-200 dark:border-rose-800 shrink-0">
                              <Building2 className="w-4 h-4" />
                            </div>
                            <div className="min-w-0 flex-1">
                              <div className="flex items-center gap-1.5 flex-wrap">
                                <h4 className="font-black text-sm text-foreground whitespace-nowrap">Room {code}</h4>
                                <span className="text-[10px] font-bold text-muted-foreground bg-muted px-1.5 py-0.2 rounded border border-border whitespace-nowrap">
                                  {meta.floorLabel}
                                </span>
                              </div>
                              <span className="text-[10.5px] font-semibold text-muted-foreground block truncate">
                                {meta.block}
                              </span>
                            </div>
                          </div>

                          <span className="text-[9px] font-black px-2 py-0.5 rounded-md bg-rose-500/10 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800 shrink-0 uppercase tracking-wider whitespace-nowrap">
                            OCCUPIED
                          </span>
                        </div>

                          {/* Room Typology Chip */}
                          <div className="flex items-center gap-1.5">
                            <span className="text-[9.5px] font-extrabold uppercase px-1.5 py-0.2 rounded bg-muted text-muted-foreground border border-border">
                              {meta.typeLabel}
                            </span>
                            <span className="text-[9.5px] font-semibold text-muted-foreground">· {cap} Seats</span>
                          </div>

                          {/* Occupying Class Box */}
                          <div className="p-2.5 rounded-xl bg-rose-500/5 border border-rose-200/60 dark:border-rose-900/40 space-y-1 text-xs">
                            <div className="flex items-center justify-between">
                              <span className="font-black text-primary text-xs">{sec}</span>
                              <span className="font-extrabold text-foreground text-xs">{subj}</span>
                            </div>
                            <div className="text-[10.5px] font-medium text-muted-foreground truncate">
                              👨‍🏫 {fac}
                            </div>
                          </div>

                          {/* Room Features Pills */}
                          <div className="flex flex-wrap items-center gap-1 pt-1">
                            {meta.features.slice(0, 3).map((feat, fIdx) => (
                              <span
                                key={fIdx}
                                className="text-[9px] font-medium bg-muted/60 px-1.5 py-0.5 rounded border border-border text-muted-foreground"
                              >
                                {feat}
                              </span>
                            ))}
                            {meta.features.length > 3 && (
                              <span className="text-[9px] font-bold text-muted-foreground">
                                +{meta.features.length - 3}
                              </span>
                            )}
                          </div>
                        </div>

                        {/* Bottom: Utilization & Quick Action */}
                        <div className="space-y-2 pt-2 border-t border-border">
                          {utilPct > 0 && (
                            <div className="space-y-1">
                              <div className="flex items-center justify-between text-[10px] text-muted-foreground">
                                <span>Weekly Utilization:</span>
                                <span className="font-bold text-foreground">
                                  {utilPct}% ({occSlots}/{(() => {
                                    if (bookableCoordinates !== undefined) {
                                      return new Set(bookableCoordinates.map((c) => `${String(c.shift_code || '').trim().toUpperCase()}|${String(c.day).trim().toUpperCase()}-${Number(c.period)}`)).size;
                                    }
                                    return 'calendar unavailable';
                                  })()})
                                </span>
                              </div>
                              <div className="w-full h-1 bg-muted rounded-full overflow-hidden">
                                <div
                                  className="h-full bg-rose-500 rounded-full"
                                  style={{ width: `${Math.min(100, utilPct)}%` }}
                                ></div>
                              </div>
                            </div>
                          )}

                          <button
                            onClick={() => {
                              setSelectedRoomCode(code);
                              setViewSubMode('matrix');
                            }}
                            className="w-full py-1 text-center font-bold text-xs text-muted-foreground hover:text-rose-600 dark:hover:text-rose-400 border border-dashed border-border rounded-xl transition-all cursor-pointer flex items-center justify-center gap-1 group-hover:border-rose-400"
                          >
                            <span>Inspect Weekly Matrix</span>
                            <ChevronRight className="w-3 h-3" />
                          </button>
                        </div>
                      </div>
                    );
                  }

                  // CASE 2: VACANT ROOM CARD (100% Free Venue)
                  return (
                    <div
                      key={`vacant-${code}-${idx}`}
                      className={`p-4 rounded-2xl border shadow-2xs hover:shadow-md transition-all flex flex-col justify-between gap-3 relative overflow-hidden group ${
                        isGpu
                          ? 'bg-purple-500/5 border-purple-500/20'
                          : isProj
                          ? 'bg-amber-500/5 border-amber-500/20'
                          : isLab
                          ? 'bg-blue-500/5 border-blue-500/20'
                          : 'bg-emerald-500/5 border-emerald-500/20'
                      }`}
                    >
                      {/* Top Status Accent Bar */}
                      <div
                        className={`absolute top-0 left-0 right-0 h-1 ${
                          isGpu
                            ? 'bg-gradient-to-r from-purple-500 to-indigo-500'
                            : isProj
                            ? 'bg-gradient-to-r from-amber-500 to-orange-500'
                            : isLab
                            ? 'bg-gradient-to-r from-blue-500 to-cyan-500'
                            : 'bg-gradient-to-r from-emerald-500 to-teal-500'
                        }`}
                      ></div>

                      {/* Header: Room Code + Floor + Live Status */}
                      <div className="space-y-2">
                        <div className="flex items-start justify-between gap-2 min-w-0">
                          <div className="flex items-center gap-2.5 min-w-0 flex-1">
                            <div
                              className={`p-2 rounded-xl shrink-0 ${
                                isGpu
                                  ? 'bg-purple-500/10 text-purple-600 dark:text-purple-400 border border-purple-500/20'
                                  : isProj
                                  ? 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20'
                                  : isLab
                                  ? 'bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/20'
                                  : 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20'
                              }`}
                            >
                              {isGpu ? (
                                <Sparkles className="w-4 h-4" />
                              ) : isProj ? (
                                <Cpu className="w-4 h-4" />
                              ) : isLab ? (
                                <FlaskConical className="w-4 h-4" />
                              ) : (
                                <Building2 className="w-4 h-4" />
                              )}
                            </div>
                            <div className="min-w-0 flex-1">
                              <div className="flex items-center gap-1.5 flex-wrap">
                                <h4 className="font-black text-sm text-foreground whitespace-nowrap">Room {code}</h4>
                                <span className="text-[10px] font-bold text-muted-foreground bg-muted px-1.5 py-0.2 rounded border border-border whitespace-nowrap">
                                  {meta.floorLabel}
                                </span>
                              </div>
                              <span className="text-[10.5px] font-semibold text-muted-foreground block truncate">
                                {meta.block}
                              </span>
                            </div>
                          </div>

                          {/* Free Status Pill */}
                          <div className="flex flex-col items-end gap-1 shrink-0">
                            <span
                              className={`text-[9px] font-black px-2 py-0.5 rounded-md uppercase tracking-wider whitespace-nowrap ${
                                isGpu
                                  ? 'bg-purple-500/20 text-purple-700 dark:text-purple-300'
                                  : isProj
                                  ? 'bg-amber-500/20 text-amber-700 dark:text-amber-300'
                                  : isLab
                                  ? 'bg-blue-500/20 text-blue-700 dark:text-blue-300'
                                  : 'bg-emerald-500/20 text-emerald-700 dark:text-emerald-300'
                              }`}
                            >
                              {isGpu ? 'GPU AI LAB' : isProj ? 'PROJECT' : isLab ? 'COMP LAB' : 'CLASSROOM'}
                            </span>
                            <span className="text-[9.5px] font-extrabold text-emerald-700 dark:text-emerald-300 flex items-center gap-1 whitespace-nowrap">
                              <CheckCircle2 className="w-3 h-3 text-emerald-600 dark:text-emerald-400" /> FREE
                            </span>
                          </div>
                        </div>

                        {/* Typology & Purpose Description */}
                        <div className="space-y-1">
                          <p className="text-[10.5px] font-semibold text-muted-foreground line-clamp-2">
                            {meta.description}
                          </p>
                        </div>

                        {/* Room Amenities & Feature Pills */}
                        <div className="flex flex-wrap items-center gap-1 pt-1">
                          {meta.features.slice(0, 4).map((feat, fIdx) => (
                            <span
                              key={fIdx}
                              className="text-[9.5px] font-medium bg-background px-1.5 py-0.5 rounded-md border border-border text-muted-foreground"
                            >
                              {feat}
                            </span>
                          ))}
                          {meta.features.length > 4 && (
                            <span className="text-[9px] font-bold text-muted-foreground">
                              +{meta.features.length - 4}
                            </span>
                          )}
                        </div>
                      </div>

                      {/* Bottom: Capacity, Weekly Utilization & Action */}
                      <div className="space-y-2 pt-2 border-t border-border text-xs">
                        <div className="flex items-center justify-between font-bold text-muted-foreground text-[11px]">
                          <span>{cap} Capacity</span>
                          <span className="text-[10px] text-muted-foreground font-medium">
                            {(() => {
                              if (bookableCoordinates === undefined) return utilPct > 0 ? `${utilPct}% Weekly booked (${occSlots}/calendar unavailable)` : 'Calendar unavailable';
                              const total = new Set(bookableCoordinates.map((c) => `${String(c.shift_code || '').trim().toUpperCase()}|${String(c.day).trim().toUpperCase()}-${Number(c.period)}`)).size;
                              if (total === 0) return '0 bookable slots';
                              return utilPct > 0 ? `${utilPct}% Weekly booked (${occSlots}/${total})` : `0 / ${total} booked`;
                            })()}
                          </span>
                        </div>

                        <div className="w-full h-1.5 bg-muted rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full transition-all ${
                              isGpu ? 'bg-purple-500' : isProj ? 'bg-amber-500' : isLab ? 'bg-blue-500' : 'bg-emerald-500'
                            }`}
                            style={{ width: `${Math.min(100, Math.max(0, utilPct))}%` }}
                          ></div>
                        </div>

                        <button
                          onClick={() => {
                            setSelectedRoomCode(code);
                            setViewSubMode('matrix');
                          }}
                          className="w-full py-1 text-center font-extrabold text-xs text-emerald-700 dark:text-emerald-300 hover:text-emerald-800 dark:hover:text-emerald-200 bg-background hover:bg-muted border border-border rounded-xl transition-all cursor-pointer flex items-center justify-center gap-1 shadow-2xs group-hover:border-emerald-400"
                        >
                          <span>Weekly Schedule Matrix</span>
                          <ChevronRight className="w-3 h-3" />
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
            <div className="flex items-center justify-between px-4 py-2.5 bg-emerald-500/10 rounded-2xl border border-emerald-500/20">
              <div className="flex items-center gap-2">
                <Building2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                <h3 className="font-black text-sm text-foreground">
                  Room {selectedRoomCode} Weekly Utilization Matrix
                </h3>
                {(() => {
                  const currentRoom = physicalRoomsList.find(
                    (r: any) => String(r.code || r.room_code || r).toUpperCase() === selectedRoomCode.toUpperCase()
                  );
                  if (currentRoom) {
                    const meta = getVenueEnrichedMetadata(currentRoom);
                    return (
                      <span className="text-[10px] font-bold bg-background px-2 py-0.5 rounded-full border border-border text-emerald-700 dark:text-emerald-300 hidden sm:inline">
                        {meta.typeLabel} · {meta.floorLabel} · {meta.capacity} Seats
                      </span>
                    );
                  }
                  return null;
                })()}
              </div>
              <span className="text-xs font-mono font-bold px-2.5 py-0.5 rounded-full bg-emerald-500/10 text-emerald-700 dark:text-emerald-300">
                {roomWeeklyEntries.length > 0
                  ? `${roomWeeklyEntries.length} Scheduled Slots / Week`
                  : '0 Scheduled Slots (100% Vacant)'}
              </span>
            </div>

            {roomWeeklyEntries.length === 0 && (
              <div className="p-8 text-center bg-emerald-500/5 rounded-2xl border border-dashed border-emerald-500/30 space-y-2">
                <CheckCircle2 className="w-8 h-8 text-emerald-600 dark:text-emerald-400 mx-auto" />
                <h4 className="font-bold text-sm text-foreground">
                  Room {selectedRoomCode} is Completely Free All Week
                </h4>
                <p className="text-xs text-muted-foreground max-w-md mx-auto">
                  No classes or sections are scheduled in this venue for the entire week (Monday–Saturday). This venue has
                  100% vacancy available for ad-hoc bookings or timetable adjustments.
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
              timeSlots={timeSlots}
              periodConfigs={periodConfigs}
            />
          </div>
        )}
      </div>
    </div>
  );
}
