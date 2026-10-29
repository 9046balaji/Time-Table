'use client';

import React, { useState, useMemo } from 'react';
import {
  Search,
  User,
  ChevronDown,
  Award,
  Clock,
  Check,
  ShieldCheck,
} from 'lucide-react';
import { FacultyEntity } from './types';

interface FacultySearchSelectProps {
  facultyList: FacultyEntity[];
  selectedFacultyName: string;
  onSelectFaculty: (name: string) => void;
  label: string;
  disabled?: boolean;
}

export function FacultySearchSelect({
  facultyList,
  selectedFacultyName,
  onSelectFaculty,
  label,
  disabled = false,
}: FacultySearchSelectProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [cadreFilter, setCadreFilter] = useState<'ALL' | 'PROF' | 'ASSOC' | 'ASST'>('ALL');
  const [sortBy, setSortBy] = useState<'name' | 'headroom_desc' | 'workload_desc'>('name');

  // Filter & sort faculty
  const filteredFaculty = useMemo(() => {
    return facultyList
      .filter((f) => {
        const cadre = (f.cadre || '').toLowerCase();
        if (cadreFilter === 'PROF' && !cadre.includes('prof') && !f.name.toLowerCase().includes('dr.')) return false;
        if (cadreFilter === 'ASSOC' && !cadre.includes('assoc')) return false;
        if (cadreFilter === 'ASST' && !cadre.includes('asst')) return false;

        if (searchQuery.trim()) {
          const q = searchQuery.toLowerCase().trim();
          const matchName = f.name.toLowerCase().includes(q);
          const matchDept = (f.department || '').toLowerCase().includes(q);
          const matchCadre = cadre.includes(q);
          if (!matchName && !matchDept && !matchCadre) return false;
        }

        return true;
      })
      .sort((a, b) => {
        if (sortBy === 'headroom_desc') {
          return (b.headroom || 4) - (a.headroom || 4);
        }
        if (sortBy === 'workload_desc') {
          return (b.weekly_hours || 12) - (a.weekly_hours || 12);
        }
        return a.name.localeCompare(b.name, undefined, { sensitivity: 'base' });
      });
  }, [facultyList, cadreFilter, searchQuery, sortBy]);

  const selectedFaculty = useMemo(() => {
    return facultyList.find((f) => f.name === selectedFacultyName) || (facultyList.length > 0 ? facultyList[0] : {
      name: selectedFacultyName || 'Select Faculty...',
      cadre: 'Faculty Member',
      department: 'ACSE Department',
      weekly_hours: 0,
      max_hours: 16,
      headroom: 16,
    });
  }, [facultyList, selectedFacultyName]);

  return (
    <div className="relative font-sans text-xs">
      <label className="text-[10.5px] font-extrabold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
        {label}
      </label>

      {/* Trigger Button */}
      <button
        type="button"
        disabled={disabled}
        onClick={() => setIsOpen(!isOpen)}
        className="w-full flex items-center justify-between p-2 rounded-xl bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 hover:border-amber-400 dark:hover:border-amber-500 transition-all text-left cursor-pointer focus:ring-2 focus:ring-amber-500/30"
      >
        <div className="flex items-center gap-2 min-w-0">
          <div className="p-1.5 rounded-lg bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400 border border-amber-200 dark:border-amber-800 shrink-0">
            <User className="w-3.5 h-3.5" />
          </div>
          <div className="truncate">
            <div className="font-extrabold text-slate-900 dark:text-white flex items-center gap-1.5">
              <span className="truncate">{selectedFaculty.name}</span>
              <span className="text-[9px] font-mono px-1.5 py-0.2 rounded bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-300 shrink-0">
                {selectedFaculty.cadre || 'Faculty'}
              </span>
            </div>
            <div className="text-[10px] text-slate-400 truncate flex items-center gap-1.5">
              <span>{selectedFaculty.department || 'ACSE'}</span>
              <span>•</span>
              <span className="font-mono text-emerald-600 dark:text-emerald-400 font-bold">
                {selectedFaculty.weekly_hours || 12}h assigned ({selectedFaculty.headroom || 2}h headroom)
              </span>
            </div>
          </div>
        </div>
        <ChevronDown className={`w-4 h-4 text-slate-400 transition-transform ${isOpen ? 'rotate-180' : ''}`} />
      </button>

      {/* Popover / Dropdown Menu */}
      {isOpen && (
        <div className="absolute z-40 mt-1.5 w-full min-w-[290px] bg-white dark:bg-slate-900 rounded-2xl shadow-xl border border-slate-200 dark:border-slate-800 p-2.5 space-y-2 animate-in fade-in-50 zoom-in-95">
          {/* Search Input */}
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search faculty name or dept..."
              className="w-full pl-8 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800 rounded-xl border border-slate-200 dark:border-slate-700 text-xs text-slate-900 dark:text-white placeholder:text-slate-400 outline-none focus:ring-2 focus:ring-amber-500"
              autoFocus
            />
          </div>

          {/* Filter Pills & Sorting */}
          <div className="flex items-center justify-between gap-1 text-[10px] pt-1 border-t border-slate-100 dark:border-slate-800">
            <div className="flex items-center gap-1">
              <span className="text-slate-400 font-bold">Cadre:</span>
              {(['ALL', 'PROF', 'ASSOC', 'ASST'] as const).map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setCadreFilter(c)}
                  className={`px-1.5 py-0.5 rounded-md font-bold transition-all cursor-pointer ${
                    cadreFilter === c
                      ? 'bg-amber-600 text-white'
                      : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:bg-slate-200'
                  }`}
                >
                  {c === 'ALL' ? 'All' : c === 'PROF' ? 'Prof' : c === 'ASSOC' ? 'Assoc' : 'Asst'}
                </button>
              ))}
            </div>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as any)}
              className="bg-transparent text-[10px] font-bold text-slate-500 dark:text-slate-400 outline-none cursor-pointer"
            >
              <option value="name">Sort: Name</option>
              <option value="headroom_desc">Headroom ↓</option>
              <option value="workload_desc">Workload ↓</option>
            </select>
          </div>

          {/* Faculty Items List */}
          <div className="max-h-48 overflow-y-auto space-y-1 pr-1 custom-scrollbar">
            {filteredFaculty.length === 0 ? (
              <div className="p-3 text-center text-slate-400 text-[11px]">
                No faculty found matching criteria.
              </div>
            ) : (
              filteredFaculty.map((fac) => {
                const isSelected = fac.name === selectedFacultyName;
                return (
                  <button
                    key={fac.name}
                    type="button"
                    onClick={() => {
                      onSelectFaculty(fac.name);
                      setIsOpen(false);
                    }}
                    className={`w-full flex items-center justify-between p-2 rounded-xl text-left transition-all cursor-pointer ${
                      isSelected
                        ? 'bg-amber-50 dark:bg-amber-950/60 border border-amber-200 dark:border-amber-800'
                        : 'hover:bg-slate-50 dark:hover:bg-slate-800/60 border border-transparent'
                    }`}
                  >
                    <div className="truncate">
                      <div className="font-extrabold text-slate-900 dark:text-white flex items-center gap-1.5">
                        <span className="truncate">{fac.name}</span>
                        <span className="text-[9px] font-mono px-1 py-0.1 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 shrink-0">
                          {fac.cadre || 'Faculty'}
                        </span>
                      </div>
                      <div className="text-[9.5px] text-slate-400 flex items-center gap-1 mt-0.5">
                        <span>{fac.department || 'ACSE'}</span>
                        <span>•</span>
                        <span className="font-mono text-emerald-600 dark:text-emerald-400">
                          {fac.weekly_hours || 12}h assigned
                        </span>
                      </div>
                    </div>
                    {isSelected && <Check className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 ml-1" />}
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
