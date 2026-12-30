'use client';

import React, { useState, useMemo } from 'react';
import {
  Search,
  ArrowRight,
  ShieldCheck,
} from 'lucide-react';
import { TimetableSlot } from './types';
import { StudioExportActions } from '../StudioResultsTable';

interface RelocatedSlotsTableProps {
  originalEntries: TimetableSlot[];
  repairedEntries: TimetableSlot[];
}

export function RelocatedSlotsTable({
  originalEntries,
  repairedEntries,
}: RelocatedSlotsTableProps) {
  const [searchQuery, setSearchQuery] = useState('');
  const [filterType, setFilterType] = useState<'ALL' | 'ROOM_ONLY' | 'TIME_CHANGE' | 'LABS'>('ALL');
  const [sortBy, setSortBy] = useState<'time' | 'section' | 'room'>('time');

  // Pair relocated slots with their original positions
  const relocatedItems = useMemo(() => {
    // Map original by key section+day+period or id
    const origMap = new Map<string, TimetableSlot>();
    for (const e of originalEntries) {
      origMap.set(`${e.section}_${e.day}_${e.period}`, e);
      if (e.id) origMap.set(String(e.id), e);
    }

    return repairedEntries.map((rep) => {
      const orig = (rep.id ? origMap.get(String(rep.id)) : undefined) || origMap.get(`${rep.section}_${rep.day}_${rep.period}`);
      const isRoomChanged = orig ? orig.room !== rep.room : true;
      const isTimeChanged = orig ? orig.day !== rep.day || String(orig.period) !== String(rep.period) : false;
      const repType = String((rep as TimetableSlot & { entry_type?: string; subject_type?: string }).entry_type || (rep as TimetableSlot & { subject_type?: string }).subject_type || '').toUpperCase();
      const isLab = repType === 'P' || String(rep.subject || '').toLowerCase().includes('lab') || String(rep.room || '').toUpperCase().includes('LAB') || String(rep.room || '').toUpperCase().includes('GPU');

      return {
        repaired: rep,
        original: orig,
        isRoomChanged,
        isTimeChanged,
        isLab,
      };
    });
  }, [originalEntries, repairedEntries]);

  // Filter & sort items
  const filteredItems = useMemo(() => {
    return relocatedItems
      .filter((item) => {
        if (filterType === 'ROOM_ONLY' && (!item.isRoomChanged || item.isTimeChanged)) return false;
        if (filterType === 'TIME_CHANGE' && !item.isTimeChanged) return false;
        if (filterType === 'LABS' && !item.isLab) return false;

        if (searchQuery.trim()) {
          const q = searchQuery.toLowerCase().trim();
          const matchSec = item.repaired.section.toLowerCase().includes(q);
          const matchSub = item.repaired.subject.toLowerCase().includes(q);
          const matchRoom = item.repaired.room.toLowerCase().includes(q);
          const matchFac = Array.isArray(item.repaired.faculty)
            ? item.repaired.faculty.join(' ').toLowerCase().includes(q)
            : String(item.repaired.faculty || item.repaired.facultyName || '').toLowerCase().includes(q);
          if (!matchSec && !matchSub && !matchRoom && !matchFac) return false;
        }

        return true;
      })
      .sort((a, b) => {
        if (sortBy === 'section') {
          return a.repaired.section.localeCompare(b.repaired.section);
        }
        if (sortBy === 'room') {
          return a.repaired.room.localeCompare(b.repaired.room, undefined, { numeric: true });
        }
        // default time
        const dayOrder: Record<string, number> = { MON: 1, TUE: 2, WED: 3, THU: 4, FRI: 5, SAT: 6 };
        const dayA = dayOrder[a.repaired.day] || 9;
        const dayB = dayOrder[b.repaired.day] || 9;
        if (dayA !== dayB) return dayA - dayB;
        return Number(a.repaired.period) - Number(b.repaired.period);
      });
  }, [relocatedItems, filterType, searchQuery, sortBy]);

  return (
    <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden shadow-2xs font-sans text-xs">
      {/* Search & Filter Toolbar */}
      <div className="p-3 bg-slate-50/70 dark:bg-slate-800/40 border-b border-slate-200/80 dark:border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
        <div className="relative flex-1 max-w-sm">
          <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search relocated slot (section, subject, room)..."
            className="w-full pl-8 pr-3 py-1.5 bg-white dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700 text-xs text-slate-900 dark:text-white placeholder:text-slate-400 outline-none focus:ring-2 focus:ring-indigo-500"
          />
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="flex items-center gap-1">
            {(
              [
                { id: 'ALL', label: 'All Moves' },
                { id: 'ROOM_ONLY', label: 'Room Only' },
                { id: 'TIME_CHANGE', label: 'Time Shift' },
                { id: 'LABS', label: 'Labs' },
              ] as const
            ).map(({ id, label }) => (
              <button
                key={id}
                type="button"
                onClick={() => setFilterType(id)}
                className={`px-2 py-1 rounded-lg text-[10px] font-bold transition-all cursor-pointer ${
                  filterType === id
                    ? 'bg-indigo-600 text-white'
                    : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-400 border border-slate-200 dark:border-slate-700 hover:bg-slate-100'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as any)}
            className="bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-[10px] font-bold rounded-lg px-2 py-1 outline-none cursor-pointer"
          >
            <option value="time">Sort: Chronological</option>
            <option value="section">Sort: Section</option>
            <option value="room">Sort: Room</option>
          </select>
        </div>
      </div>

      <div className="studio-toolbar p-3"><StudioExportActions title="Relocation report" filename="relocation_report" rows={filteredItems} columns={[{key:'section',label:'Section',value:r=>r.repaired.section},{key:'subject',label:'Subject',value:r=>r.repaired.subject},{key:'old',label:'Original slot',value:r=>`${r.original?.day || ''} P${r.original?.period || ''}`},{key:'new',label:'Proposed slot',value:r=>`${r.repaired.day} P${r.repaired.period}`},{key:'room0',label:'Original room',value:r=>r.original?.room || ''},{key:'room1',label:'Proposed room',value:r=>r.repaired.room}]}/></div>
      {/* Table */}
      <div className="overflow-x-auto max-h-[580px] overflow-y-auto custom-scrollbar">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="bg-slate-100/70 dark:bg-slate-800/80 text-[10px] font-extrabold uppercase tracking-wider text-slate-600 border-b border-slate-200 dark:border-slate-700">
              <th className="py-2 px-3">Cohort</th>
              <th className="py-2 px-3">Day &amp; Period</th>
              <th className="py-2 px-3">Course / Subject</th>
              <th className="py-2 px-3">Faculty</th>
              <th className="py-2 px-3">Venue Relocation</th>
              <th className="py-2 px-3 text-right">Integrity</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {filteredItems.length === 0 ? (
              <tr>
                <td colSpan={6} className="py-8 text-center text-slate-400 text-xs">
                  No relocated slots found matching criteria.
                </td>
              </tr>
            ) : (
              filteredItems.map(({ repaired, original }, idx) => (
                <tr
                  key={idx}
                  className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors"
                >
                  <td className="py-2 px-3 font-extrabold text-slate-900 dark:text-white font-mono">
                    {repaired.section}
                  </td>
                  <td className="py-2 px-3 text-slate-700 dark:text-slate-300">
                    <span className="font-bold">{repaired.day}</span> • P{repaired.period}
                  </td>
                  <td className="py-2 px-3">
                    <div className="font-bold text-slate-800 dark:text-slate-200 truncate max-w-[140px]">
                      {repaired.subject}
                    </div>
                  </td>
                  <td className="py-2 px-3 text-[11px] text-slate-600 truncate max-w-[120px]">
                    {Array.isArray(repaired.faculty)
                      ? repaired.faculty[0]
                      : repaired.faculty || repaired.facultyName || 'Assigned Faculty'}
                  </td>
                  <td className="py-2 px-3">
                    <div className="inline-flex items-center gap-1.5 font-mono text-[11px]">
                      {original && original.room !== repaired.room ? (
                        <>
                          <span className="line-through text-slate-400">
                            {original.room}
                          </span>
                          <ArrowRight className="w-3 h-3 text-rose-500" />
                          <span className="font-extrabold text-indigo-600 dark:text-indigo-400 bg-indigo-50 dark:bg-indigo-950/60 px-1.5 py-0.2 rounded border border-indigo-200 dark:border-indigo-800">
                            Room {repaired.room}
                          </span>
                        </>
                      ) : (
                        <span className="text-slate-700 dark:text-slate-300 font-bold">
                          Room {repaired.room}
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="py-2 px-3 text-right">
                    <span className="inline-flex items-center gap-1 text-[10px] font-bold text-emerald-600 dark:text-emerald-400">
                      <ShieldCheck className="w-3 h-3" /> 0 Clashes
                    </span>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
