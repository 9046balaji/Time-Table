'use client';

import React, { useState, useMemo } from 'react';
import {
  Search,
  Building2,
  SlidersHorizontal,
  ChevronDown,
  Layers,
  Cpu,
  Users,
  Check,
} from 'lucide-react';
import { RoomEntity } from './types';

interface RoomSearchSelectProps {
  rooms: RoomEntity[];
  selectedRoomCode: string;
  onSelectRoom: (code: string) => void;
  filterType?: 'all' | 'classroom' | 'lab' | 'gpu';
  label: string;
  disabled?: boolean;
}

export function RoomSearchSelect({
  rooms,
  selectedRoomCode,
  onSelectRoom,
  filterType = 'all',
  label,
  disabled = false,
}: RoomSearchSelectProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [buildingFilter, setBuildingFilter] = useState<'ALL' | 'NB' | 'AF'>('ALL');
  const [sortBy, setSortBy] = useState<'code' | 'capacity_desc' | 'capacity_asc'>('code');

  // Filter & sort rooms
  const filteredRooms = useMemo(() => {
    return rooms
      .filter((r) => {
        // Type filter
        const type = (r.room_type || '').toLowerCase();
        const code = r.code.toUpperCase();
        if (filterType === 'classroom' && !type.includes('classroom')) return false;
        if (filterType === 'gpu' && !code.includes('AFTF') && !type.includes('gpu')) return false;
        if (filterType === 'lab' && !type.includes('lab') && !code.includes('AFTF')) return false;

        // Building filter
        if (buildingFilter === 'NB' && code.includes('AFTF')) return false;
        if (buildingFilter === 'AF' && !code.includes('AFTF')) return false;

        // Search Query
        if (searchQuery.trim()) {
          const q = searchQuery.toLowerCase().trim();
          const matchCode = code.toLowerCase().includes(q);
          const matchBuilding = (r.building || '').toLowerCase().includes(q);
          const matchType = type.includes(q);
          if (!matchCode && !matchBuilding && !matchType) return false;
        }

        return true;
      })
      .sort((a, b) => {
        if (sortBy === 'capacity_desc') {
          return (b.capacity || 60) - (a.capacity || 60);
        }
        if (sortBy === 'capacity_asc') {
          return (a.capacity || 60) - (b.capacity || 60);
        }
        return a.code.localeCompare(b.code, undefined, { numeric: true, sensitivity: 'base' });
      });
  }, [rooms, filterType, buildingFilter, searchQuery, sortBy]);

  const selectedRoom = useMemo(() => {
    return rooms.find((r) => r.code === selectedRoomCode) || {
      code: selectedRoomCode,
      capacity: 70,
      building: selectedRoomCode.includes('AFTF') ? 'Applied Facilities' : 'New Block',
      room_type: selectedRoomCode.includes('AFTF') ? 'GPU Lab' : 'Classroom',
    };
  }, [rooms, selectedRoomCode]);

  return (
    <div className="relative font-sans text-xs">
      <label className="text-[10.5px] font-extrabold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
        {label}
      </label>

      {/* Trigger Button: Shows selected room with rich badges */}
      <button
        type="button"
        disabled={disabled}
        onClick={() => setIsOpen(!isOpen)}
        className="w-full flex items-center justify-between p-2 rounded-xl bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 hover:border-indigo-400 dark:hover:border-indigo-500 transition-all text-left cursor-pointer focus:ring-2 focus:ring-indigo-500/30"
      >
        <div className="flex items-center gap-2 min-w-0">
          <div className="p-1.5 rounded-lg bg-indigo-50 dark:bg-indigo-950/60 text-indigo-600 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800 shrink-0">
            {selectedRoom.code.includes('AFTF') ? (
              <Cpu className="w-3.5 h-3.5" />
            ) : (
              <Building2 className="w-3.5 h-3.5" />
            )}
          </div>
          <div className="truncate">
            <div className="font-extrabold text-slate-900 dark:text-white flex items-center gap-1.5">
              <span>Room {selectedRoom.code}</span>
              <span className="text-[9px] font-mono px-1.5 py-0.2 rounded bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-300">
                {selectedRoom.capacity || 70} seats
              </span>
            </div>
            <div className="text-[10px] text-slate-400 truncate">
              {selectedRoom.building || (selectedRoom.code.includes('AFTF') ? 'Applied Facilities' : 'New Block')} • {selectedRoom.room_type || 'Hall'}
            </div>
          </div>
        </div>
        <ChevronDown className={`w-4 h-4 text-slate-400 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
      </button>

      {/* Popover / Dropdown Menu */}
      {isOpen && (
        <div className="absolute z-40 mt-1.5 w-full min-w-[280px] bg-white dark:bg-slate-900 rounded-2xl shadow-xl border border-slate-200 dark:border-slate-800 p-2.5 space-y-2 animate-in fade-in-50 zoom-in-95">
          {/* Search Input */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search room (e.g. 215, AFTF-12)..."
              className="w-full pl-8 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700 text-xs text-slate-900 dark:text-white placeholder:text-slate-400 outline-none focus:ring-2 focus:ring-indigo-500"
              autoFocus
            />
          </div>

          {/* Filter Pills & Sorting */}
          <div className="flex items-center justify-between gap-1 text-[10px] pt-1 border-t border-slate-100 dark:border-slate-800">
            <div className="flex items-center gap-1">
              <span className="text-slate-400 font-bold">Block:</span>
              {(['ALL', 'NB', 'AF'] as const).map((b) => (
                <button
                  key={b}
                  type="button"
                  onClick={() => setBuildingFilter(b)}
                  className={`px-1.5 py-0.5 rounded-md font-bold transition-all cursor-pointer ${
                    buildingFilter === b
                      ? 'bg-indigo-600 text-white'
                      : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-200'
                  }`}
                >
                  {b === 'ALL' ? 'All' : b === 'NB' ? 'New Block' : 'Applied Fac'}
                </button>
              ))}
            </div>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as any)}
              className="bg-transparent text-[10px] font-bold text-slate-500 dark:text-slate-400 outline-none cursor-pointer"
            >
              <option value="code">Sort: Room #</option>
              <option value="capacity_desc">Capacity ↓</option>
              <option value="capacity_asc">Capacity ↑</option>
            </select>
          </div>

          {/* Room Items List */}
          <div className="max-h-48 overflow-y-auto space-y-1 pr-1 custom-scrollbar">
            {filteredRooms.length === 0 ? (
              <div className="p-3 text-center text-slate-400 text-[11px]">
                No venues match current search/filter.
              </div>
            ) : (
              filteredRooms.map((room) => {
                const isSelected = room.code === selectedRoomCode;
                return (
                  <button
                    key={room.code}
                    type="button"
                    onClick={() => {
                      onSelectRoom(room.code);
                      setIsOpen(false);
                    }}
                    className={`w-full flex items-center justify-between p-2 rounded-xl text-left transition-all cursor-pointer ${
                      isSelected
                        ? 'bg-indigo-50 dark:bg-indigo-950/60 border border-indigo-200 dark:border-indigo-800'
                        : 'hover:bg-slate-50 dark:hover:bg-slate-800/60 border border-transparent'
                    }`}
                  >
                    <div>
                      <div className="font-extrabold text-slate-900 dark:text-white flex items-center gap-1.5">
                        <span>Room {room.code}</span>
                        <span className="text-[9px] font-mono px-1.5 py-0.2 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400">
                          {room.capacity || 70} seats
                        </span>
                      </div>
                      <div className="text-[9.5px] text-slate-400">
                        {room.code.includes('AFTF') ? 'Applied Facilities' : 'New Block'} • {room.room_type || 'Lecture Hall'}
                      </div>
                    </div>
                    {isSelected && <Check className="w-4 h-4 text-indigo-600 dark:text-indigo-400 shrink-0" />}
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
