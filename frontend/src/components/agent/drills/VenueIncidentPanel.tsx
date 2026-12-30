'use client';

import React, { useState, useMemo } from 'react';
import {
  DoorClosed,
  Play,
  Search,
  Clock,
  Cpu,
  LayoutGrid,
  List,
} from 'lucide-react';
import { EntitySelect } from '../StudioUI';
import { downloadRows } from '../StudioResultsTable';
import { getSavedState, saveState } from '@/lib/persistence';
import { DrillScenarioId, RoomEntity, DisruptionScope, RelocationPolicy, TimetableSlot } from './types';

interface VenueIncidentPanelProps {
  assignments?: TimetableSlot[];
  rooms: RoomEntity[];
  selectedClassroom: string;
  setSelectedClassroom: (val: string) => void;
  selectedGpuLab: string;
  setSelectedGpuLab: (val: string) => void;
  onTriggerScenario: (
    scenarioType: DrillScenarioId,
    targetCode?: string,
    affectedSections?: string[],
    extra?: Record<string, any>
  ) => Promise<void>;
  loading: boolean;
  activeScenarioId: string | null;
}

export function VenueIncidentPanel({
  assignments = [],
  rooms,
  selectedClassroom: _selectedClassroom,
  setSelectedClassroom,
  selectedGpuLab: _selectedGpuLab,
  setSelectedGpuLab,
  onTriggerScenario,
  loading,
  activeScenarioId: _activeScenarioId,
}: VenueIncidentPanelProps) {
  // Global incident parameters (persisted)
  const [scope, setScopeState] = useState<DisruptionScope>(() => getSavedState<DisruptionScope>('vfstr_disrupt_rooms_scope', 'TODAY', 'TODAY'));
  const [policy, setPolicyState] = useState<RelocationPolicy>(() => getSavedState<RelocationPolicy>('vfstr_disrupt_rooms_policy', 'BLOCK_LOCALITY', 'BLOCK_LOCALITY'));
  const [broadcastEdge, setBroadcastEdge] = useState<boolean>(true);
  const setScope = (v: DisruptionScope) => { setScopeState(v); saveState('vfstr_disrupt_rooms_scope', v, 'TODAY'); };
  const setPolicy = (v: RelocationPolicy) => { setPolicyState(v); saveState('vfstr_disrupt_rooms_policy', v, 'BLOCK_LOCALITY'); };

  // Table search & filters (persisted)
  const [searchQuery, setSearchQuery] = useState('');
  const [freeOnly, setFreeOnlyState] = useState(() => getSavedState<string>('vfstr_disrupt_rooms_free', 'false', 'false') === 'true');
  const [availabilityDay, setAvailabilityDayState] = useState(() => getSavedState<string>('vfstr_disrupt_rooms_day', 'MON', 'MON'));
  const [availabilityPeriod, setAvailabilityPeriodState] = useState(() => getSavedState<string>('vfstr_disrupt_rooms_period', '3', '3'));
  const [minimumCapacity, setMinimumCapacity] = useState(0);
  const [buildingFilter, setBuildingFilterState] = useState<string>(() => getSavedState<string>('vfstr_disrupt_rooms_bldg', 'ALL', 'ALL'));
  const [typeFilter, setTypeFilterState] = useState<'ALL' | 'CLASSROOM' | 'LAB' | 'GPU'>(() => getSavedState<'ALL' | 'CLASSROOM' | 'LAB' | 'GPU'>('vfstr_disrupt_rooms_type', 'ALL', 'ALL'));
  const [sortBy, setSortByState] = useState<'code' | 'capacity_desc' | 'capacity_asc' | 'usage_desc' | 'usage_asc' | 'building'>(() =>
    getSavedState<'code' | 'capacity_desc' | 'capacity_asc' | 'usage_desc' | 'usage_asc' | 'building'>('vfstr_disrupt_rooms_sort', 'code', 'code')
  );
  const [viewMode, setViewModeState] = useState<'table' | 'grid'>(() =>
    getSavedState<'table' | 'grid'>('vfstr_disrupt_rooms_view', 'table', 'table')
  );
  const setViewMode = (v: 'table' | 'grid') => { setViewModeState(v); saveState('vfstr_disrupt_rooms_view', v, 'table'); };
  const setFreeOnly = (v: boolean) => { setFreeOnlyState(v); saveState('vfstr_disrupt_rooms_free', v ? 'true' : 'false', 'false'); };
  const setAvailabilityDay = (v: string) => { setAvailabilityDayState(v); saveState('vfstr_disrupt_rooms_day', v, 'MON'); };
  const setAvailabilityPeriod = (v: string) => { setAvailabilityPeriodState(v); saveState('vfstr_disrupt_rooms_period', v, '3'); };
  const setBuildingFilter = (v: string) => { setBuildingFilterState(v); saveState('vfstr_disrupt_rooms_bldg', v, 'ALL'); };
  const setTypeFilter = (v: 'ALL' | 'CLASSROOM' | 'LAB' | 'GPU') => { setTypeFilterState(v); saveState('vfstr_disrupt_rooms_type', v, 'ALL'); };
  const setSortBy = (v: 'code' | 'capacity_desc' | 'capacity_asc' | 'usage_desc' | 'usage_asc' | 'building') => { setSortByState(v); saveState('vfstr_disrupt_rooms_sort', v, 'code'); };

  const activeFiltersCount = Number(Boolean(searchQuery.trim())) + Number(freeOnly) + Number(minimumCapacity > 0) + Number(buildingFilter !== 'ALL') + Number(typeFilter !== 'ALL');
  const resetFilters = () => {
    setSearchQuery('');
    setFreeOnly(false);
    setMinimumCapacity(0);
    setBuildingFilter('ALL');
    setTypeFilter('ALL');
    setSortBy('code');
  };

  const assignmentsByRoom = useMemo(() => {
    const map = new Map<string, TimetableSlot[]>();
    for (const entry of assignments) {
      const key = String(entry.room || '').toUpperCase();
      if (!key) continue;
      const list = map.get(key) || [];
      list.push(entry);
      map.set(key, list);
    }
    return map;
  }, [assignments]);

  const buildingOptions = useMemo(() => {
    const names = Array.from(
      new Set(rooms.map((r) => String(r.building || '').trim()).filter((b) => b && b !== 'Unspecified'))
    ).sort((a, b) => a.localeCompare(b));
    return names;
  }, [rooms]);

  // Active targeted room for in-row actions
  const [surgeStudents] = useState<number>(95);

  // Filter & sort rooms
  const filteredRooms = useMemo(() => {
    return rooms
      .filter((r) => {
        const type = (r.room_type || '').toLowerCase();
        const code = r.code.toUpperCase();
        if ((r.capacity || 0) < minimumCapacity) return false;
        const roomSlots = assignmentsByRoom.get(code) || [];
        if (freeOnly && roomSlots.some(e=>e.day===availabilityDay && Number(e.period)<=Number(availabilityPeriod) && Number(e.period)+Number((e as TimetableSlot & {span_periods?:number}).span_periods || 1)>Number(availabilityPeriod))) return false;

        const isGpu = type.includes('gpu') || Boolean((r as { gpu_capable?: boolean }).gpu_capable);
        if (buildingFilter !== 'ALL' && String(r.building || '').trim() !== buildingFilter) return false;

        if (typeFilter === 'CLASSROOM' && !type.includes('classroom')) return false;
        if (typeFilter === 'GPU' && !isGpu) return false;
        if (typeFilter === 'LAB' && !type.includes('lab') && !isGpu) return false;

        if (searchQuery.trim()) {
          const q = searchQuery.toLowerCase().trim();
          const matchCode = code.toLowerCase().includes(q);
          const matchType = type.includes(q);
          const matchBldg = (r.building || '').toLowerCase().includes(q);
          const matchCap = String(r.capacity || '').includes(q);
          const matchFloor = String((r as any).floor || '').toLowerCase().includes(q);
          if (!matchCode && !matchType && !matchBldg && !matchCap && !matchFloor) return false;
        }

        return true;
      })
      .sort((a, b) => {
        const aCount = (assignmentsByRoom.get(a.code.toUpperCase()) || []).length;
        const bCount = (assignmentsByRoom.get(b.code.toUpperCase()) || []).length;
        if (sortBy === 'capacity_desc') return (b.capacity || 0) - (a.capacity || 0);
        if (sortBy === 'capacity_asc') return (a.capacity || 0) - (b.capacity || 0);
        if (sortBy === 'usage_desc') return bCount - aCount;
        if (sortBy === 'usage_asc') return aCount - bCount;
        if (sortBy === 'building') return String(a.building || '').localeCompare(String(b.building || '')) || a.code.localeCompare(b.code, undefined, { numeric: true });
        return a.code.localeCompare(b.code, undefined, { numeric: true, sensitivity: 'base' });
      });
  }, [rooms, buildingFilter, typeFilter, searchQuery, sortBy, minimumCapacity, freeOnly, assignmentsByRoom, availabilityDay, availabilityPeriod]);

  return (
    <div className="studio-operations font-sans text-xs w-full max-w-full">
      {/* Single unified Venues card: availability + scope + policy + search + filters + sort + view toggle */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-2xs overflow-hidden">
        <div className="p-3 bg-slate-50/70 dark:bg-slate-800/40 border-b border-slate-200/90 dark:border-slate-800 space-y-2.5">
          {/* Row 1: Availability & export */}
          <div className="flex flex-wrap items-end justify-between gap-2.5">
            <div className="flex flex-wrap items-end gap-2.5">
              <EntitySelect label="Day" compact value={availabilityDay} onChange={setAvailabilityDay} options={['MON','TUE','WED','THU','FRI','SAT'].map(d=>({value:d,label:d}))}/>
              <EntitySelect label="Period" compact value={availabilityPeriod} onChange={setAvailabilityPeriod} options={Array.from({length:8},(_,i)=>({value:String(i+1),label:`Period ${i+1}`}))}/>
              <label className="flex flex-col gap-1 text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                <span>Min seats</span>
                <input
                  type="number"
                  min="0"
                  value={minimumCapacity}
                  onChange={e=>setMinimumCapacity(Math.max(0,Number(e.target.value)))}
                  className="w-24 min-h-9 px-2.5 py-1 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-xs font-bold text-slate-900 dark:text-white outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
                />
              </label>
              <label className="flex items-center gap-2 min-h-9 px-2 text-xs font-semibold text-slate-700 dark:text-slate-300 cursor-pointer whitespace-nowrap">
                <input type="checkbox" checked={freeOnly} onChange={e=>setFreeOnly(e.target.checked)} className="w-4 h-4 rounded text-primary focus:ring-primary" />
                <span>Unbooked only</span>
              </label>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-slate-600 dark:text-slate-400 whitespace-nowrap">{filteredRooms.length} / {rooms.length} venues</span>
              <button type="button" className="studio-button" onClick={()=>downloadRows('filtered_venues',filteredRooms,[{key:'code',label:'Room',value:r=>r.code},{key:'type',label:'Type',value:r=>r.room_type || ''},{key:'capacity',label:'Seats',value:r=>r.capacity || 0},{key:'building',label:'Building',value:r=>r.building || ''}])}>Export CSV</button>
            </div>
          </div>

          {/* Row 2: Scope & policy */}
          <div className="pt-2 border-t border-slate-200/70 dark:border-slate-700/70 flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-600 dark:text-slate-400 flex items-center gap-1 shrink-0">
                <Clock className="w-3.5 h-3.5 text-rose-600 dark:text-rose-400" /> Scope:
              </span>
              <div
                role="radiogroup"
                aria-label="Disruption scope"
                className="inline-flex p-0.5 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold gap-0.5"
              >
                {(
                  [
                    { id: 'IMMEDIATE', label: '1 period' },
                    { id: 'TODAY', label: 'Rest of day' },
                    { id: 'REST_OF_WEEK', label: 'Rest of week' },
                    { id: 'FULL_WEEK', label: 'Full week' },
                  ] as const
                ).map(({ id, label }) => (
                  <button
                    key={id}
                    type="button"
                    role="radio"
                    aria-checked={scope === id}
                    onClick={() => setScope(id)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap focus:outline-none focus:ring-2 focus:ring-rose-500 ${
                      scope === id
                        ? 'bg-rose-700 text-white shadow-xs'
                        : 'text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <select
                aria-label="Relocation policy"
                value={policy}
                onChange={(e) => setPolicy(e.target.value as any)}
                className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 text-xs font-bold rounded-xl px-2.5 py-1.5 outline-none focus:ring-2 focus:ring-rose-500 cursor-pointer"
              >
                <option value="BLOCK_LOCALITY">Policy: Same building first</option>
                <option value="CAPACITY_MATCH">Policy: Strict seat fit</option>
                <option value="MINIMAL_MOVES">Policy: Minimal disruption</option>
              </select>

              <label className="flex items-center gap-1.5 text-xs text-slate-700 dark:text-slate-300 font-semibold cursor-pointer whitespace-nowrap">
                <input
                  type="checkbox"
                  checked={broadcastEdge}
                  onChange={(e) => setBroadcastEdge(e.target.checked)}
                  className="rounded text-rose-600 focus:ring-rose-500 w-4 h-4 cursor-pointer"
                />
                <span>Notify campus</span>
              </label>
            </div>
          </div>

          {/* Row 3: Search, filters, sort & view toggle */}
          <div className="pt-2 border-t border-slate-200/70 dark:border-slate-700/70 flex flex-col md:flex-row md:items-center justify-between gap-2.5">
            {/* Search */}
            <div className="relative flex-1 max-w-md">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-500 pointer-events-none" />
            <input
              type="text"
              aria-label="Search venues"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search room, type, building, or floor..."
              className="w-full !pl-9 !pr-3 py-1.5 bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700 text-xs text-slate-900 dark:text-white placeholder:text-slate-500 dark:placeholder:text-slate-400 outline-none focus:ring-2 focus:ring-rose-500"
            />
          </div>

          {/* Filters: Block & Type */}
          <div className="flex flex-wrap items-center gap-2">
            {/* Building Filter (Dynamic from institution data) */}
            {buildingOptions.length > 0 && (
              <select
                aria-label="Filter by campus building"
                value={buildingFilter}
                onChange={(e) => setBuildingFilter(e.target.value)}
                className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-xs font-bold rounded-xl px-2.5 py-1.5 outline-none cursor-pointer max-w-[200px]"
              >
                <option value="ALL">All buildings ({rooms.length})</option>
                {buildingOptions.map((b) => (
                  <option key={b} value={b}>{b}</option>
                ))}
              </select>
            )}

            {/* Apple HIG Segmented Control for Type */}
            <div
              role="radiogroup"
              aria-label="Filter by venue type"
              className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold gap-1"
            >
              {(['ALL', 'CLASSROOM', 'LAB', 'GPU'] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  role="radio"
                  aria-checked={typeFilter === t}
                  onClick={() => setTypeFilter(t)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap focus:outline-none focus:ring-2 focus:ring-indigo-500 ${
                    typeFilter === t
                      ? 'bg-indigo-700 text-white shadow-xs'
                      : 'text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  {t === 'ALL' ? 'All Types' : t === 'CLASSROOM' ? 'Classrooms' : t === 'LAB' ? 'Labs' : 'GPU Labs'}
                </button>
              ))}
            </div>

            <select
              aria-label="Sort venues"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as 'code' | 'capacity_desc' | 'capacity_asc' | 'usage_desc' | 'usage_asc' | 'building')}
              className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-xs font-bold rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
            >
              <option value="code">Sort: Room #</option>
              <option value="capacity_desc">Seats: High → Low</option>
              <option value="capacity_asc">Seats: Low → High</option>
              <option value="usage_desc">Usage: Most booked</option>
              <option value="usage_asc">Usage: Least booked</option>
              <option value="building">Building: A–Z</option>
            </select>

            <div className="inline-flex rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 p-0.5" role="group" aria-label="Venue view mode">
              <button
                type="button"
                aria-label="Grid view"
                aria-pressed={viewMode === 'grid'}
                onClick={() => setViewMode('grid')}
                className={`p-1.5 rounded-lg cursor-pointer ${viewMode === 'grid' ? 'bg-rose-700 text-white' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'}`}
              >
                <LayoutGrid className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                aria-label="Table view"
                aria-pressed={viewMode === 'table'}
                onClick={() => setViewMode('table')}
                className={`p-1.5 rounded-lg cursor-pointer ${viewMode === 'table' ? 'bg-rose-700 text-white' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700'}`}
              >
                <List className="w-3.5 h-3.5" />
              </button>
            </div>

            {activeFiltersCount > 0 && (
              <button
                type="button"
                onClick={resetFilters}
                className="text-xs font-bold text-primary hover:underline cursor-pointer px-1.5 whitespace-nowrap"
              >
                Reset ({activeFiltersCount})
              </button>
            )}
          </div>
          </div>
        </div>

        {/* Venues Grid or Table */}
        {viewMode === 'grid' ? (
          <div className="p-3 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-2.5 max-h-[600px] overflow-y-auto custom-scrollbar">
            {filteredRooms.length === 0 ? (
              <div className="col-span-full py-12 text-center text-slate-600 dark:text-slate-400">
                No physical venues found matching current search/filter.
              </div>
            ) : (
              filteredRooms.map((room) => {
                const isGpu = Boolean(room.is_gpu) || String(room.room_type || '').toLowerCase().includes('gpu');
                const roomSlots = assignmentsByRoom.get(room.code.toUpperCase()) || [];
                return (
                  <div key={room.code} className="p-3 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800/70 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-extrabold font-mono text-xs text-slate-900 dark:text-white">Room {room.code}</div>
                        <div className="text-[10.5px] text-slate-600 dark:text-slate-400 truncate">
                          {room.building && room.building !== 'Unspecified' ? room.building : 'Unassigned building'} · Fl {room.floor ?? 0}
                        </div>
                      </div>
                      <span className={`text-[10px] font-bold px-2 py-0.5 rounded-md whitespace-nowrap ${isGpu ? 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300' : 'bg-slate-100 text-slate-700 dark:bg-slate-700 dark:text-slate-200'}`}>
                        {room.room_type && room.room_type !== 'Unspecified' ? room.room_type : isGpu ? 'GPU Lab' : 'Classroom'}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-[11px] font-semibold">
                      <span className="font-mono text-slate-800 dark:text-slate-200">{room.capacity || 0} seats</span>
                      <span className="text-emerald-700 dark:text-emerald-400">{roomSlots.length} periods/wk</span>
                    </div>
                    <div className="flex items-center gap-1.5 pt-1">
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => {
                          if (isGpu) {
                            setSelectedGpuLab(room.code);
                            onTriggerScenario('gpu_lab_failure', room.code, [], { reason: 'Hardware GPU Thermal Throttling / Outage', day: availabilityDay, period: Number(availabilityPeriod), scope, policy, broadcast: broadcastEdge });
                          } else {
                            setSelectedClassroom(room.code);
                            onTriggerScenario('room_failure', room.code, [], { reason: 'AC & Ventilation Emergency Failure', day: availabilityDay, period: Number(availabilityPeriod), scope, policy, broadcast: broadcastEdge });
                          }
                        }}
                        className={`flex-1 py-1.5 px-2 rounded-lg text-white font-bold text-[10.5px] cursor-pointer disabled:opacity-50 inline-flex items-center justify-center gap-1 whitespace-nowrap ${isGpu ? 'bg-indigo-700 hover:bg-indigo-800' : 'bg-rose-700 hover:bg-rose-800'}`}
                      >
                        <Play className="w-3 h-3" /> {isGpu ? 'Failover GPU' : 'Relocate'}
                      </button>
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => onTriggerScenario('capacity_surge', room.code, [], { new_student_count: surgeStudents, day: availabilityDay, period: Number(availabilityPeriod), scope, policy })}
                        className="py-1.5 px-2.5 rounded-lg border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 font-bold text-[10.5px] cursor-pointer disabled:opacity-50 whitespace-nowrap"
                      >
                        Surge
                      </button>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        ) : (
        <div className="overflow-x-auto max-h-[580px] overflow-y-auto custom-scrollbar">
          <table className="w-full text-left border-collapse">
            <thead className="sticky top-0 z-10 bg-slate-100/90 dark:bg-slate-800/90 backdrop-blur-xs text-[10px] font-black uppercase tracking-wider text-slate-600 border-b border-slate-200 dark:border-slate-700">
              <tr>
                <th className="py-2.5 px-3">Room / Venue</th>
                <th className="py-2.5 px-3">Building &amp; Floor</th>
                <th className="py-2.5 px-3">Type &amp; Hardware</th>
                <th className="py-2.5 px-3">Capacity</th>
                <th className="py-2.5 px-3">Scheduled periods</th>
                <th className="py-2.5 px-3">Assigned classes</th>
                <th className="py-2.5 px-3 text-right">Drill Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {filteredRooms.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-12 text-center text-slate-400">
                    No physical venues found matching current search/filter.
                  </td>
                </tr>
              ) : (
                filteredRooms.map((room) => {
                  const isGpu = Boolean(room.is_gpu) || String(room.room_type || '').toLowerCase().includes('gpu');

                  return (
                    <tr
                      key={room.code}
                      className="hover:bg-slate-50/80 dark:hover:bg-slate-800/50 transition-colors"
                    >
                      {/* Venue Code */}
                      <td className="py-2.5 px-3">
                        <div className="flex items-center gap-2">
                          <div
                            className={`p-1.5 rounded-lg shrink-0 border ${
                              isGpu
                                ? 'bg-indigo-50 dark:bg-indigo-950/60 text-indigo-600 border-indigo-200 dark:border-indigo-800'
                                : 'bg-rose-50 dark:bg-rose-950/60 text-rose-600 border-rose-200 dark:border-rose-800'
                            }`}
                          >
                            {isGpu ? <Cpu className="w-3.5 h-3.5" /> : <DoorClosed className="w-3.5 h-3.5" />}
                          </div>
                          <div>
                            <span className="font-extrabold text-slate-900 dark:text-white font-mono text-xs whitespace-nowrap">
                              Room {room.code}
                            </span>
                            {room.name && room.name.trim() !== room.code.trim() && room.name.trim() !== `Room ${room.code}`.trim() && (
                              <span className="block text-[10px] text-slate-600 dark:text-slate-400">{room.name}</span>
                            )}
                          </div>
                        </div>
                      </td>

                      {/* Building & Floor */}
                      <td className="py-2.5 px-3">
                        <div className="font-bold text-slate-800 dark:text-slate-200">
                          {room.building && room.building !== 'Unspecified' ? room.building : 'Unassigned building'}
                        </div>
                        <span className="text-[10px] text-slate-600 dark:text-slate-400">Floor {room.floor ?? 0}</span>
                      </td>

                      {/* Type & Hardware */}
                      <td className="py-2.5 px-3">
                        <span
                          className={`inline-flex items-center gap-1 font-bold text-[10px] px-2 py-0.5 rounded-md whitespace-nowrap ${
                            isGpu
                              ? 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300'
                              : 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300'
                          }`}
                        >
                          {room.room_type && room.room_type !== 'Unspecified' ? room.room_type : isGpu ? 'GPU Lab' : 'Classroom'}
                        </span>
                      </td>

                      {/* Capacity */}
                      <td className="py-2.5 px-3 font-mono font-bold text-slate-800 dark:text-slate-200 whitespace-nowrap">
                        {room.capacity || 0} Seats
                      </td>

                      {/* Status */}
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        <span className="inline-flex items-center gap-1.5 text-[10.5px] font-bold text-emerald-700 dark:text-emerald-400">
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-600 dark:bg-emerald-400" />
                          {assignments.filter(entry => entry.room === room.code).length} periods / week
                        </span>
                      </td>

                      {/* Booked Cohorts Today */}
                      <td className="py-2.5 px-3">
                        <div className="flex flex-wrap gap-1 max-w-xs">
                          {assignments.filter(entry => entry.room === room.code).slice(0,3).map((entry,index) => (
                            <span key={index} className="inline-flex items-center rounded-md bg-slate-100 dark:bg-slate-800 border border-slate-200/80 dark:border-slate-700 px-1.5 py-0.5 text-[10px] font-semibold text-slate-700 dark:text-slate-300 whitespace-nowrap">
                              {entry.day} P{entry.period} · {entry.section}
                            </span>
                          ))}
                        </div>
                      </td>

                      {/* Actions */}
                      <td className="py-2.5 px-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          {isGpu ? (
                            <button
                              type="button"
                              disabled={loading}
                              onClick={() => {
                                setSelectedGpuLab(room.code);
                                onTriggerScenario('gpu_lab_failure', room.code, [], {
                                  reason: 'Hardware GPU Thermal Throttling / Outage',
                                  day:availabilityDay, period:Number(availabilityPeriod), scope,
                                  policy,
                                  broadcast: broadcastEdge,
                                });
                              }}
                              className="px-2.5 py-1.5 rounded-xl bg-indigo-700 hover:bg-indigo-800 text-white font-bold text-[10.5px] shadow-xs cursor-pointer transition-all disabled:opacity-50 inline-flex items-center gap-1 whitespace-nowrap"
                            >
                              <Play className="w-3 h-3 shrink-0" /> Failover GPU
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={loading}
                              onClick={() => {
                                setSelectedClassroom(room.code);
                                onTriggerScenario('room_failure', room.code, [], {
                                  reason: 'AC & Ventilation Emergency Failure',
                                  day:availabilityDay, period:Number(availabilityPeriod), scope,
                                  policy,
                                  broadcast: broadcastEdge,
                                });
                              }}
                              className="px-2.5 py-1.5 rounded-xl bg-rose-700 hover:bg-rose-800 text-white font-bold text-[10.5px] shadow-xs cursor-pointer transition-all disabled:opacity-50 inline-flex items-center gap-1 whitespace-nowrap"
                            >
                              <Play className="w-3 h-3 shrink-0" /> Relocate
                            </button>
                          )}

                          <button
                            type="button"
                            disabled={loading}
                            onClick={() => {
                              onTriggerScenario('capacity_surge', room.code, [], {
                                new_student_count: surgeStudents,
                                day:availabilityDay, period:Number(availabilityPeriod), scope,
                                policy,
                              });
                            }}
                            className="px-2.5 py-1.5 rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 font-bold text-[10.5px] hover:bg-amber-100 cursor-pointer transition-all disabled:opacity-50 whitespace-nowrap"
                            title="Test cohort surge overflow"
                          >
                            Surge
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
        )}
      </div>
    </div>
  );
}
