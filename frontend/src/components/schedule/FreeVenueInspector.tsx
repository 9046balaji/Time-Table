'use client';

import { X, Search, Building2, Users } from 'lucide-react';
import { Faculty } from '@/lib/types';

const DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
const PERIODS_LIST = [1, 2, 3, 4, 5, 6, 7, 8];

interface FreeVenueInspectorProps {
  isOpen: boolean;
  onClose: () => void;
  inspectDay: string;
  setInspectDay: (d: string) => void;
  inspectPeriod: number;
  setInspectPeriod: (p: number) => void;
  inspectorSearchQuery: string;
  setInspectorSearchQuery: (q: string) => void;
  inspectorRoomTypeFilter: 'ALL' | 'CLASSROOM' | 'LAB' | 'GPU';
  setInspectorRoomTypeFilter: (f: 'ALL' | 'CLASSROOM' | 'LAB' | 'GPU') => void;
  vacantRooms: any[];
  availableFaculty: Faculty[];
  occupiedRoomsCount: number;
}

export function FreeVenueInspector({
  isOpen, onClose,
  inspectDay, setInspectDay,
  inspectPeriod, setInspectPeriod,
  inspectorSearchQuery, setInspectorSearchQuery,
  inspectorRoomTypeFilter, setInspectorRoomTypeFilter,
  vacantRooms, availableFaculty, occupiedRoomsCount,
}: FreeVenueInspectorProps) {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-sm flex justify-end animate-in fade-in duration-200">
      <div className="w-full max-w-md bg-white dark:bg-slate-900 h-full p-6 shadow-2xl overflow-y-auto space-y-6 border-l border-slate-200 dark:border-slate-800">
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-4">
          <div className="flex items-center gap-2">
            <Search className="w-5 h-5 text-blue-600" />
            <h3 className="font-extrabold text-base text-slate-900 dark:text-white">Free Venue &amp; Faculty Inspector</h3>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-700 dark:hover:text-white"><X className="w-5 h-5" /></button>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="text-xs font-bold text-slate-500 block mb-1">Select Day:</label>
            <select value={inspectDay} onChange={(e) => setInspectDay(e.target.value)} className="w-full px-3 py-2 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white">
              {DAYS.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          </div>
          <div>
            <label className="text-xs font-bold text-slate-500 block mb-1">Select Period:</label>
            <select value={inspectPeriod} onChange={(e) => setInspectPeriod(Number(e.target.value))} className="w-full px-3 py-2 bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-xs font-bold text-slate-900 dark:text-white">
              {PERIODS_LIST.map((p) => <option key={p} value={p}>Period {p}</option>)}
            </select>
          </div>
        </div>

        <div className="relative">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
          <input type="text" placeholder="Search vacant room or faculty..." value={inspectorSearchQuery} onChange={(e) => setInspectorSearchQuery(e.target.value)} className="w-full pl-8 pr-7 py-1.5 text-xs bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none font-medium" />
          {inspectorSearchQuery && <button onClick={() => setInspectorSearchQuery('')} className="absolute right-2.5 top-2 text-slate-400 hover:text-slate-600 dark:hover:text-white font-bold text-xs">x</button>}
        </div>

        <div className="flex items-center gap-1.5 flex-wrap">
          <span className="text-[11px] font-bold text-slate-400">Type:</span>
          {(['ALL', 'CLASSROOM', 'LAB', 'GPU'] as const).map((f) => (
            <button key={f} onClick={() => setInspectorRoomTypeFilter(f)} className={`px-2.5 py-1 rounded-lg text-[11px] font-bold transition-all cursor-pointer ${inspectorRoomTypeFilter === f ? 'bg-blue-600 text-white shadow-sm' : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-200'}`}>
              {f === 'ALL' ? 'All' : f === 'CLASSROOM' ? 'Classrooms' : f === 'LAB' ? 'Labs' : 'GPU Labs'}
            </button>
          ))}
        </div>

        <div className="space-y-3">
          <h4 className="text-xs font-extrabold uppercase tracking-wider text-emerald-600 dark:text-emerald-400 flex items-center justify-between">
            <span className="flex items-center gap-1.5"><Building2 className="w-3.5 h-3.5" /> Vacant Venues ({vacantRooms.length})</span>
            <span className="text-[10px] font-bold text-slate-400">{inspectDay} P{inspectPeriod} · {occupiedRoomsCount} occupied</span>
          </h4>
          {vacantRooms.length === 0 ? (
            <div className="py-6 text-center text-xs text-slate-400 font-medium bg-slate-50 dark:bg-slate-800/50 rounded-xl border border-dashed border-slate-200 dark:border-slate-700">No vacant rooms for {inspectDay} P{inspectPeriod}.</div>
          ) : (
            <div className="grid grid-cols-2 gap-2 max-h-64 overflow-y-auto pr-1">
              {vacantRooms.map((rm: any) => {
                const code = String(rm.code || rm.room_code || rm);
                const cap = rm.capacity || 60;
                const block = rm.block || 'Block-VI';
                const isGpu = Boolean(rm.gpu_capable) || code.includes('AFTF');
                const isLab = String(rm.room_type || '').toUpperCase().includes('LAB') || isGpu;
                return (
                  <div key={code} className={`p-3 rounded-xl border flex flex-col justify-between ${isGpu ? 'bg-purple-50/60 dark:bg-purple-950/30 border-purple-200 dark:border-purple-800' : isLab ? 'bg-indigo-50/60 dark:bg-indigo-950/30 border-indigo-200 dark:border-indigo-800' : 'bg-emerald-50/60 dark:bg-emerald-950/30 border-emerald-200 dark:border-emerald-800'}`}>
                    <div className="flex items-center justify-between mb-1">
                      <span className="font-black text-xs text-slate-900 dark:text-white">Room {code}</span>
                      <span className={`text-[9px] px-1.5 py-0.5 rounded font-extrabold ${isGpu ? 'bg-purple-200 text-purple-800 dark:bg-purple-900 dark:text-purple-200' : isLab ? 'bg-indigo-200 text-indigo-800 dark:bg-indigo-900 dark:text-indigo-200' : 'bg-emerald-200 text-emerald-800 dark:bg-emerald-900 dark:text-emerald-200'}`}>{isGpu ? 'GPU LAB' : isLab ? 'LAB' : 'CLASS'}</span>
                    </div>
                    <div className="flex items-center justify-between text-[10px] text-slate-500 dark:text-slate-400 font-medium"><span>{cap} Seats</span><span>{block}</span></div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="space-y-3 pt-2">
          <h4 className="text-xs font-extrabold uppercase tracking-wider text-blue-600 dark:text-blue-400 flex items-center justify-between">
            <span className="flex items-center gap-1.5"><Users className="w-3.5 h-3.5" /> Available Faculty ({availableFaculty.length})</span>
            <span className="text-[10px] font-bold text-slate-400">{inspectDay} P{inspectPeriod}</span>
          </h4>
          <div className="space-y-1.5 max-h-60 overflow-y-auto pr-1">
            {availableFaculty.map((fac) => (
              <div key={fac.id} className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 flex items-center justify-between text-xs">
                <span className="font-bold text-slate-800 dark:text-slate-200">{fac.name}</span>
                <span className="text-[10px] text-slate-400">{fac.designation || 'Instructor'}</span>
              </div>
            ))}
          </div>
        </div>

        <button onClick={onClose} className="w-full py-2.5 bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs rounded-xl transition-colors shadow-md">Close Inspector</button>
      </div>
    </div>
  );
}
