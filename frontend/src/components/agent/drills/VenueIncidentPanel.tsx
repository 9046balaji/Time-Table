'use client';

import React, { useState, useMemo } from 'react';
import {
  DoorClosed,
  Server,
  Maximize2,
  AlertTriangle,
  Play,
  Building2,
  Search,
  Filter,
  CheckCircle2,
  Clock,
  Cpu,
  Layers,
  ArrowRight,
  ShieldCheck,
  Zap,
} from 'lucide-react';
import { EntitySelect } from '../StudioUI';
import { downloadRows } from '../StudioResultsTable';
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
  selectedClassroom,
  setSelectedClassroom,
  selectedGpuLab,
  setSelectedGpuLab,
  onTriggerScenario,
  loading,
  activeScenarioId,
}: VenueIncidentPanelProps) {
  // Global incident parameters
  const [scope, setScope] = useState<DisruptionScope>('TODAY');
  const [policy, setPolicy] = useState<RelocationPolicy>('BLOCK_LOCALITY');
  const [broadcastEdge, setBroadcastEdge] = useState<boolean>(true);

  // Table search & filters (Full screen data table)
  const [searchQuery, setSearchQuery] = useState('');
  const [freeOnly,setFreeOnly] = useState(false);
  const [availabilityDay,setAvailabilityDay] = useState('MON');
  const [availabilityPeriod,setAvailabilityPeriod] = useState('3');
  const [minimumCapacity,setMinimumCapacity] = useState(0);
  const [buildingFilter, setBuildingFilter] = useState<'ALL' | 'NB' | 'AF'>('ALL');
  const [typeFilter, setTypeFilter] = useState<'ALL' | 'CLASSROOM' | 'LAB' | 'GPU'>('ALL');
  const [sortBy, setSortBy] = useState<'code' | 'capacity_desc' | 'capacity_asc'>('code');

  // Active targeted room for in-row actions
  const [targetRoom, setTargetRoom] = useState<string>('215');
  const [incidentReason, setIncidentReason] = useState<string>('AC & Ventilation Failure');
  const [surgeStudents, setSurgeStudents] = useState<number>(95);

  // Filter & sort all 39 rooms
  const filteredRooms = useMemo(() => {
    return rooms
      .filter((r) => {
        const type = (r.room_type || '').toLowerCase();
        const code = r.code.toUpperCase();
        if ((r.capacity || 0) < minimumCapacity) return false;
        if (freeOnly && assignments.some(e=>e.room.toUpperCase()===code && e.day===availabilityDay && Number(e.period)<=Number(availabilityPeriod) && Number(e.period)+Number((e as TimetableSlot & {span_periods?:number}).span_periods || 1)>Number(availabilityPeriod))) return false;

        if (buildingFilter === 'NB' && (code.includes('AFTF') || r.building === 'Applied Facilities')) return false;
        if (buildingFilter === 'AF' && !code.includes('AFTF') && r.building !== 'Applied Facilities') return false;

        if (typeFilter === 'CLASSROOM' && !type.includes('classroom')) return false;
        if (typeFilter === 'GPU' && !code.includes('AFTF') && !type.includes('gpu')) return false;
        if (typeFilter === 'LAB' && !type.includes('lab') && !code.includes('AFTF')) return false;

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
        if (sortBy === 'capacity_desc') return (b.capacity || 60) - (a.capacity || 60);
        if (sortBy === 'capacity_asc') return (a.capacity || 60) - (b.capacity || 60);
        return a.code.localeCompare(b.code, undefined, { numeric: true, sensitivity: 'base' });
      });
  }, [rooms, buildingFilter, typeFilter, searchQuery, sortBy, minimumCapacity, freeOnly, assignments, availabilityDay, availabilityPeriod]);

  const isSimulatingThis = (id: string) => activeScenarioId === id && loading;

  return (
    <div className="studio-operations space-y-3 font-sans text-xs w-full max-w-full">
      <div className="studio-panel studio-panel-compact studio-stack studio-stack-compact"><div className="studio-workspace-heading studio-workspace-heading-compact"><div><h3>Venue availability</h3><p className="studio-muted">Check the selected timetable version before choosing an incident or replacement venue.</p></div><button className="studio-button" onClick={()=>downloadRows('VFSTR_filtered_venues',filteredRooms,[{key:'code',label:'Room',value:r=>r.code},{key:'type',label:'Type',value:r=>r.room_type || ''},{key:'capacity',label:'Seats',value:r=>r.capacity || 0},{key:'building',label:'Building',value:r=>r.building || ''}])}>Export filtered venues CSV</button></div><div className="studio-toolbar studio-toolbar-compact"><EntitySelect label="Availability day" value={availabilityDay} onChange={setAvailabilityDay} options={['MON','TUE','WED','THU','FRI','SAT'].map(d=>({value:d,label:d}))}/><EntitySelect label="Availability period" value={availabilityPeriod} onChange={setAvailabilityPeriod} options={Array.from({length:8},(_,i)=>({value:String(i+1),label:`Period ${i+1}`}))}/><label className="studio-field">Minimum seats<input type="number" min="0" value={minimumCapacity} onChange={e=>setMinimumCapacity(Math.max(0,Number(e.target.value)))}/></label><label><input type="checkbox" checked={freeOnly} onChange={e=>setFreeOnly(e.target.checked)}/> Show unbooked rooms only</label></div><p className="studio-muted">{filteredRooms.length} matching venues</p></div>
      {/* ── TOP FULL-WIDTH OPERATIONS & DISRUPTION CONTROL BAR ── */}
      <div className="p-2.5 rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xs flex flex-col lg:flex-row lg:items-center justify-between gap-2">
        {/* Left: Disruption Scope */}
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5 shrink-0">
            <Clock className="w-3.5 h-3.5 text-rose-500" /> Disruption Scope:
          </span>
          {/* Apple HIG Segmented Control for Scope */}
          <div
            role="radiogroup"
            aria-label="Disruption scope"
            className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold flex-wrap gap-1"
          >
            {(
              [
                { id: 'IMMEDIATE', label: 'Selected period' },
                { id: 'TODAY', label: "Selected day remainder" },
                { id: 'REST_OF_WEEK', label: 'Rest of Week' },
                { id: 'FULL_WEEK', label: 'Full 6-Day Timetable' },
              ] as const
            ).map(({ id, label }) => (
              <button
                key={id}
                type="button"
                role="radio"
                aria-checked={scope === id}
                onClick={() => setScope(id)}
                className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-rose-500 ${
                  scope === id
                    ? 'bg-rose-600 text-white shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {/* Right: Optimization Policy & IoT Notice Toggle */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5">
            <span className="text-xs font-bold text-slate-500 dark:text-slate-400 shrink-0">
              Relocation Policy:
            </span>
            <select
              aria-label="Relocation policy"
              value={policy}
              onChange={(e) => setPolicy(e.target.value as any)}
              className="bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 text-xs font-bold rounded-xl px-2.5 py-1 outline-none focus:ring-2 focus:ring-rose-500 cursor-pointer shadow-2xs"
            >
              <option value="BLOCK_LOCALITY">Block Locality First (Zero Inter-Building Transit)</option>
              <option value="CAPACITY_MATCH">Strict Seat Fit First (Capacity &ge; Enrollment)</option>
              <option value="MINIMAL_MOVES">Minimal Timetable Disruption</option>
            </select>
          </div>

          <label className="flex items-center gap-1.5 text-xs text-slate-700 dark:text-slate-300 font-bold cursor-pointer">
            <input
              type="checkbox"
              checked={broadcastEdge}
              onChange={(e) => setBroadcastEdge(e.target.checked)}
              className="rounded text-rose-600 focus:ring-rose-500 w-4 h-4 cursor-pointer"
            />
            <span>Broadcast Campus Venue Notice</span>
          </label>
        </div>
      </div>

      {/* ── FULL-PAGE CAMPUS VENUES COMMAND & INCIDENT TABLE (All 39 Rooms) ── */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-2xs overflow-hidden">
        {/* Table Filter Toolbar */}
        <div className="p-3 bg-slate-50/80 dark:bg-slate-800/60 border-b border-slate-200/90 dark:border-slate-800 flex flex-col md:flex-row md:items-center justify-between gap-3">
          {/* Search */}
          <div className="relative flex-1 max-w-md">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by Room # (e.g. 215, 601, AFTF-12) or Building..."
              className="w-full pl-9 pr-3 py-1.5 bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700 text-xs text-slate-900 dark:text-white placeholder:text-slate-400 outline-none focus:ring-2 focus:ring-rose-500"
            />
          </div>

          {/* Filters: Block & Type */}
          <div className="flex flex-wrap items-center gap-2">
            {/* Apple HIG Segmented Control for Block */}
            <div
              role="radiogroup"
              aria-label="Filter by campus block"
              className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-xs font-semibold gap-1"
            >
              {(['ALL', 'NB', 'AF'] as const).map((b) => (
                <button
                  key={b}
                  type="button"
                  role="radio"
                  aria-checked={buildingFilter === b}
                  onClick={() => setBuildingFilter(b)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-rose-500 ${
                    buildingFilter === b
                      ? 'bg-rose-600 text-white shadow-xs'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  {b === 'ALL' ? `All (${rooms.length})` : b === 'NB' ? 'New Block' : 'Applied Facilities'}
                </button>
              ))}
            </div>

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
                  className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-indigo-500 ${
                    typeFilter === t
                      ? 'bg-indigo-600 text-white shadow-xs'
                      : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  {t === 'ALL' ? 'All Types' : t === 'CLASSROOM' ? 'Classrooms' : t === 'LAB' ? 'Labs' : 'GPU Clusters'}
                </button>
              ))}
            </div>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as any)}
              className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-[10.5px] font-bold rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
            >
              <option value="code">Sort: Room #</option>
              <option value="capacity_desc">Capacity: High &rarr; Low</option>
              <option value="capacity_asc">Capacity: Low &rarr; High</option>
            </select>
          </div>
        </div>

        {/* Full-Page Venues Table */}
        <div className="overflow-x-auto max-h-[580px] overflow-y-auto custom-scrollbar">
          <table className="w-full text-left border-collapse">
            <thead className="sticky top-0 z-10 bg-slate-100/90 dark:bg-slate-800/90 backdrop-blur-xs text-[10px] font-black uppercase tracking-wider text-slate-500 border-b border-slate-200 dark:border-slate-700">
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
                  const isGpu = room.is_gpu || room.code.includes('AFTF');
                  const isSimulating = loading && (activeScenarioId === 'room_failure' || activeScenarioId === 'gpu_lab_failure');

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
                            <span className="font-extrabold text-slate-900 dark:text-white font-mono text-xs">
                              Room {room.code}
                            </span>
                            <span className="block text-[9.5px] text-slate-400">{room.name}</span>
                          </div>
                        </div>
                      </td>

                      {/* Building & Floor */}
                      <td className="py-2.5 px-3">
                        <div className="font-bold text-slate-800 dark:text-slate-200">
                          {room.building || (isGpu ? 'Applied Facilities' : 'New Block')}
                        </div>
                        <span className="text-[10px] text-slate-400">Floor {room.floor || 2}</span>
                      </td>

                      {/* Type & Hardware */}
                      <td className="py-2.5 px-3">
                        <span
                          className={`inline-flex items-center gap-1 font-bold text-[10px] px-2 py-0.5 rounded-md ${
                            isGpu
                              ? 'bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300'
                              : 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300'
                          }`}
                        >
                          {isGpu ? 'NVIDIA GPU Cluster' : room.room_type || 'Lecture Hall'}
                        </span>
                      </td>

                      {/* Capacity */}
                      <td className="py-2.5 px-3 font-mono font-bold text-slate-800 dark:text-slate-200">
                        {room.capacity || 70} Seats
                      </td>

                      {/* Status */}
                      <td className="py-2.5 px-3">
                        <span className="inline-flex items-center gap-1 text-[10px] font-bold text-emerald-600 dark:text-emerald-400">
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                          {assignments.filter(entry => entry.room === room.code).length} periods / week
                        </span>
                      </td>

                      {/* Booked Cohorts Today */}
                      <td className="py-2.5 px-3">
                        <div className="flex flex-wrap gap-1 max-w-xs">
                          {assignments.filter(entry => entry.room === room.code).slice(0,3).map((entry,index) => <span key={index} className="text-xs">{entry.day} P{entry.period} · {entry.section}</span>)}
                        </div>
                      </td>

                      {/* Actions */}
                      <td className="py-2.5 px-3 text-right">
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
                              className="px-2.5 py-1 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white font-bold text-[10.5px] shadow-xs cursor-pointer transition-all disabled:opacity-50 flex items-center gap-1"
                            >
                              <Play className="w-3 h-3" /> Failover GPU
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
                              className="px-2.5 py-1 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-bold text-[10.5px] shadow-xs cursor-pointer transition-all disabled:opacity-50 flex items-center gap-1"
                            >
                              <Play className="w-3 h-3" /> Evacuate &amp; Relocate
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
                            className="px-2 py-1 rounded-xl border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 font-bold text-[10.5px] hover:bg-amber-100 cursor-pointer transition-all disabled:opacity-50"
                            title="Test cohort surge overflow"
                          >
                            Surge Test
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
      </div>
    </div>
  );
}
