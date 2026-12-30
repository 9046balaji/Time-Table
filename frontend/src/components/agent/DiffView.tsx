import React, { useState, useMemo } from 'react';
import { StudioExportActions } from './StudioResultsTable';
import {
  RotateCcw,
  ArrowRight,
  Search,
  CheckCircle2,
  Users,
  ArrowUpDown,
  ArrowUp,
  ArrowDown,
} from 'lucide-react';

interface TimetableSlot {
  id?: string | number;
  section: string;
  day: string;
  period: number | string;
  subject: string;
  room: string;
  faculty?: string[] | string;
  facultyNames?: string[];
  facultyName?: string;
  type?: string;
}

interface DiffViewProps {
  originalEntries: TimetableSlot[];
  repairedEntries: TimetableSlot[];
  stabilityScore?: number;
  movedCount?: number;
  displacedSections?: string[];
  onRollback?: () => Promise<void>;
  loading?: boolean;
}

const PERIOD_TIMES: Record<number, string> = {};

const DAY_ORDER: Record<string, number> = {
  SUN: 0,
  MON: 1,
  TUE: 2,
  WED: 3,
  THU: 4,
  FRI: 5,
  SAT: 6,
};

type SortField = 'section' | 'subject' | 'slot' | 'orig' | 'rep' | 'strategy';

export const DiffView: React.FC<DiffViewProps> = ({
  originalEntries = [],
  repairedEntries = [],
  stabilityScore,
  movedCount,
  displacedSections,
  onRollback,
  loading = false,
}) => {
  const [showOnlyChanges, setShowOnlyChanges] = useState<boolean>(true);
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [filterType, setFilterType] = useState<'ALL' | 'ROOM_ONLY' | 'FACULTY_ONLY'>('ALL');
  const [selectedSectionFilter, setSelectedSectionFilter] = useState<string | null>(null);

  // Sorting state
  const [sortField, setSortField] = useState<SortField>('slot');
  const [sortAsc, setSortAsc] = useState<boolean>(true);

  const origMap = useMemo(() => {
    const map = new Map<string, TimetableSlot>();
    (originalEntries || []).forEach((e) => {
      if (e.id) map.set(String(e.id), e);
      map.set(`${e.section}_${e.day}_${e.period}`, e);
    });
    return map;
  }, [originalEntries]);

  const origSecSubjMap = useMemo(() => {
    const map = new Map<string, TimetableSlot[]>();
    (originalEntries || []).forEach((e) => {
      const subKey = `${e.section}_${e.subject}`;
      if (!map.has(subKey)) {
        map.set(subKey, []);
      }
      map.get(subKey)!.push(e);
    });
    return map;
  }, [originalEntries]);

  const getFacultyStr = (fac: unknown) => {
    if (Array.isArray(fac)) return fac.join(', ');
    return String(fac || '').trim();
  };

  const changedSlots = useMemo(() => {
    if (!repairedEntries || repairedEntries.length === 0) return [];
    const usedOrigSlots = new Set<string>();

    return repairedEntries.filter((rep) => {
      let orig = (rep.id ? origMap.get(String(rep.id)) : null) || origMap.get(`${rep.section}_${rep.day}_${rep.period}`);

      if (!orig) {
        const candidates = origSecSubjMap.get(`${rep.section}_${rep.subject}`) || [];
        orig = candidates.find((c) => !usedOrigSlots.has(String(c.id || `${c.section}_${c.day}_${c.period}`)));
      }

      if (!orig) return false;
      usedOrigSlots.add(String(orig.id || `${orig.section}_${orig.day}_${orig.period}`));

      const roomChanged = String(orig.room || '').trim() !== String(rep.room || '').trim();
      const dayChanged = String(orig.day || '').trim() !== String(rep.day || '').trim();
      const periodChanged = Number(orig.period) !== Number(rep.period);
      const facChanged = getFacultyStr(orig.facultyNames || orig.faculty || orig.facultyName) !== getFacultyStr(rep.facultyNames || rep.faculty || rep.facultyName);
      const hasStage = Boolean((rep as any).repair_stage);
      return roomChanged || dayChanged || periodChanged || facChanged || hasStage;
    });
  }, [repairedEntries, origMap, origSecSubjMap]);

  const effectiveMovedCount = movedCount ?? changedSlots.length;

  const sortedDisplacedSections = useMemo(() => {
    return [...(displacedSections || [])].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  }, [displacedSections]);

  const filteredSlots = useMemo(() => {
    if (!repairedEntries || repairedEntries.length === 0) return [];
    const base = showOnlyChanges
      ? changedSlots
      : repairedEntries;

    return base.filter((rep) => {
      const orig = (rep.id ? origMap.get(String(rep.id)) : null) || origMap.get(`${rep.section}_${rep.day}_${rep.period}`);
      const origFac = getFacultyStr(orig?.facultyNames || orig?.faculty || orig?.facultyName);
      const repFac = getFacultyStr(rep.facultyNames || rep.faculty || rep.facultyName);
      const roomChanged = orig && String(orig.room || '').trim() !== String(rep.room || '').trim();
      const facChanged = orig && origFac !== repFac;

      // Section filter
      if (selectedSectionFilter && rep.section !== selectedSectionFilter) {
        return false;
      }

      // Type filter
      if (filterType === 'ROOM_ONLY' && !roomChanged) return false;
      if (filterType === 'FACULTY_ONLY' && !facChanged) return false;

      // Query filter
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchesSection = (rep.section || '').toLowerCase().includes(q);
        const matchesSubject = (rep.subject || '').toLowerCase().includes(q);
        const matchesRoom = (rep.room || '').toLowerCase().includes(q) || (orig?.room || '').toLowerCase().includes(q);
        const matchesFac = repFac.toLowerCase().includes(q) || origFac.toLowerCase().includes(q);
        if (!matchesSection && !matchesSubject && !matchesRoom && !matchesFac) {
          return false;
        }
      }

      return true;
    });
  }, [showOnlyChanges, changedSlots, repairedEntries, origMap, selectedSectionFilter, filterType, searchQuery]);

  // Sorted list
  const sortedSlots = useMemo(() => {
    return [...filteredSlots].sort((a, b) => {
      let cmp = 0;
      if (sortField === 'section') {
        cmp = (a.section || '').localeCompare(b.section || '', undefined, { numeric: true });
      } else if (sortField === 'subject') {
        cmp = (a.subject || '').localeCompare(b.subject || '');
      } else if (sortField === 'slot') {
        const aVal = (DAY_ORDER[a.day] || 99) * 10 + Number(a.period || 0);
        const bVal = (DAY_ORDER[b.day] || 99) * 10 + Number(b.period || 0);
        cmp = aVal - bVal;
      } else if (sortField === 'orig') {
        const origA = (a.id ? origMap.get(String(a.id)) : null) || origMap.get(`${a.section}_${a.day}_${a.period}`);
        const origB = (b.id ? origMap.get(String(b.id)) : null) || origMap.get(`${b.section}_${b.day}_${b.period}`);
        const strA = `${origA?.room || a.room} ${getFacultyStr(origA?.faculty)}`;
        const strB = `${origB?.room || b.room} ${getFacultyStr(origB?.faculty)}`;
        cmp = strA.localeCompare(strB, undefined, { numeric: true });
      } else if (sortField === 'rep') {
        const strA = `${a.room || ''} ${getFacultyStr(a.faculty)}`;
        const strB = `${b.room || ''} ${getFacultyStr(b.faculty)}`;
        cmp = strA.localeCompare(strB, undefined, { numeric: true });
      } else if (sortField === 'strategy') {
        const stageA = (a as any).repair_stage || '';
        const stageB = (b as any).repair_stage || '';
        cmp = stageA.localeCompare(stageB);
      }
      return sortAsc ? cmp : -cmp;
    });
  }, [filteredSlots, sortField, sortAsc, origMap]);

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortAsc(!sortAsc);
    } else {
      setSortField(field);
      setSortAsc(true);
    }
  };

  const renderSortIndicator = (field: SortField) => {
    if (sortField !== field) {
      return <ArrowUpDown className="w-2.5 h-2.5 opacity-40 ml-1 inline" />;
    }
    return sortAsc ? (
      <ArrowUp className="w-2.5 h-2.5 text-indigo-600 dark:text-indigo-400 ml-1 inline" />
    ) : (
      <ArrowDown className="w-2.5 h-2.5 text-indigo-600 dark:text-indigo-400 ml-1 inline" />
    );
  };

  if (!repairedEntries || repairedEntries.length === 0) {
    return null;
  }

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 shadow-2xs space-y-2.5">
      <div className="studio-toolbar"><StudioExportActions title="Before and after comparison" filename="schedule_comparison" rows={filteredSlots} columns={[{key:'section',label:'Section',value:r=>r.section},{key:'day',label:'Day',value:r=>r.day},{key:'period',label:'Period',value:r=>r.period},{key:'subject',label:'Subject',value:r=>r.subject},{key:'old',label:'Original room',value:r=>((r.id?origMap.get(String(r.id)):undefined)||origMap.get(`${r.section}_${r.day}_${r.period}`))?.room || ''},{key:'new',label:'Proposed room',value:r=>r.room},{key:'faculty',label:'Proposed faculty',value:r=>getFacultyStr(r.faculty)}]}/></div>
      {/* Top Bar: Title & Telemetry in a single compact row */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-100 dark:border-slate-800">
        <div className="flex items-center gap-2">
          <h2 className="text-xs font-bold text-slate-900 dark:text-white">Schedule Diff Inspector</h2>
          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300 font-bold border border-emerald-200 dark:border-emerald-800 flex items-center gap-1">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" /> Candidate comparison
          </span>
          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-semibold border border-slate-200 dark:border-slate-700">
            Stability: <b className="font-bold">{stabilityScore == null ? 'Not measured' : `${stabilityScore}% reported`}</b>
          </span>
          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-semibold border border-slate-200 dark:border-slate-700">
            Relocated: <b className="text-indigo-600 font-bold">{effectiveMovedCount}</b> slots
          </span>
        </div>

        {onRollback && (
          <button
            type="button"
            disabled={loading}
            onClick={onRollback}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-100 text-[11px] font-semibold transition-all cursor-pointer disabled:opacity-50"
          >
            <RotateCcw className="w-3 h-3 text-slate-400" />
            Undo Repair
          </button>
        )}
      </div>

      {/* Impacted Sections Bar if present */}
      {sortedDisplacedSections.length > 0 && (
        <div className="flex flex-wrap items-center gap-1 text-[11px]">
          <span className="text-slate-600 font-medium flex items-center gap-1">
            <Users className="w-3 h-3 text-indigo-500" /> Sections:
          </span>
          {sortedDisplacedSections.map((sec, idx) => (
            <button
              key={idx}
              type="button"
              onClick={() => setSelectedSectionFilter(selectedSectionFilter === sec ? null : sec)}
              className={`px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold transition-all cursor-pointer border ${
                selectedSectionFilter === sec
                  ? 'bg-indigo-600 text-white border-indigo-700'
                  : 'bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:border-indigo-400'
              }`}
            >
              {sec} {selectedSectionFilter === sec && '✓'}
            </button>
          ))}
          {selectedSectionFilter && (
            <button
              type="button"
              onClick={() => setSelectedSectionFilter(null)}
              className="text-[10px] text-slate-400 hover:text-slate-600 font-bold ml-1 cursor-pointer"
            >
              Clear ✕
            </button>
          )}
        </div>
      )}

      {/* Compact Controls: Filter Pills & Search */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-2">
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setShowOnlyChanges(true)}
            className={`px-2 py-0.5 rounded text-[11px] font-bold transition-all cursor-pointer ${
              showOnlyChanges
                ? 'bg-indigo-600 text-white shadow-2xs'
                : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            Changes ({changedSlots.length})
          </button>
          <button
            type="button"
            onClick={() => setShowOnlyChanges(false)}
            className={`px-2 py-0.5 rounded text-[11px] font-bold transition-all cursor-pointer ${
              !showOnlyChanges
                ? 'bg-indigo-600 text-white shadow-2xs'
                : 'text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800'
            }`}
          >
            All ({repairedEntries.length})
          </button>
          <span className="text-slate-300 dark:text-slate-700">|</span>
          <button
            type="button"
            onClick={() => setFilterType('ALL')}
            className={`px-1.5 py-0.5 rounded text-[10px] font-semibold transition-all cursor-pointer ${
              filterType === 'ALL'
                ? 'bg-slate-200 dark:bg-slate-700 text-slate-900 dark:text-white'
                : 'text-slate-600'
            }`}
          >
            All
          </button>
          <button
            type="button"
            onClick={() => setFilterType('ROOM_ONLY')}
            className={`px-1.5 py-0.5 rounded text-[10px] font-semibold transition-all cursor-pointer ${
              filterType === 'ROOM_ONLY'
                ? 'bg-rose-100 dark:bg-rose-900/40 text-rose-700 dark:text-rose-300 font-bold'
                : 'text-slate-600'
            }`}
          >
            Rooms
          </button>
          <button
            type="button"
            onClick={() => setFilterType('FACULTY_ONLY')}
            className={`px-1.5 py-0.5 rounded text-[10px] font-semibold transition-all cursor-pointer ${
              filterType === 'FACULTY_ONLY'
                ? 'bg-amber-100 dark:bg-amber-900/40 text-amber-700 dark:text-amber-300 font-bold'
                : 'text-slate-600'
            }`}
          >
            Faculty
          </button>
        </div>

        {/* Compact Search input */}
        <div className="relative min-w-[170px] max-w-xs">
          <Search className="absolute left-2 top-1/2 -translate-y-1/2 w-3 h-3 text-slate-400" />
          <input
            type="text"
            placeholder="Search cohort, room, teacher..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-7 pr-2 py-0.5 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-[11px] text-slate-900 dark:text-white placeholder-slate-400 outline-none focus:border-indigo-500"
          />
        </div>
      </div>

      {/* Relocation Diff Table with Column Sorting */}
      {changedSlots.length === 0 && repairedEntries.length > 0 ? (
        <div className="p-4 rounded-lg border border-dashed border-emerald-300 dark:border-emerald-800 bg-emerald-50/40 dark:bg-emerald-950/20 text-center space-y-1">
          <CheckCircle2 className="w-5 h-5 text-emerald-500 mx-auto" />
          <p className="text-xs font-bold text-slate-800 dark:text-slate-200">No relocations recorded</p>
          <p className="text-[11px] text-emerald-600 dark:text-emerald-400">
            This comparison contains no changed slots. It does not report whether the candidate passed timetable validation.
          </p>
        </div>
      ) : sortedSlots.length === 0 ? (
        <div className="p-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/50 text-center text-[11px] text-slate-600">
          No slots matched filter criteria.
        </div>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 dark:border-slate-800">
          <table className="w-full text-left text-[11px]">
            <thead className="bg-slate-50 dark:bg-slate-800/70 border-b border-slate-200 dark:border-slate-800 text-[10px] font-bold text-slate-600 uppercase tracking-wider select-none">
              <tr>
                <th
                  onClick={() => handleSort('section')}
                  className="py-1.5 px-2.5 cursor-pointer hover:text-indigo-600 transition-colors"
                >
                  Cohort {renderSortIndicator('section')}
                </th>
                <th
                  onClick={() => handleSort('subject')}
                  className="py-1.5 px-2.5 cursor-pointer hover:text-indigo-600 transition-colors"
                >
                  Subject {renderSortIndicator('subject')}
                </th>
                <th
                  onClick={() => handleSort('slot')}
                  className="py-1.5 px-2.5 cursor-pointer hover:text-indigo-600 transition-colors"
                >
                  Slot Time {renderSortIndicator('slot')}
                </th>
                <th
                  onClick={() => handleSort('orig')}
                  className="py-1.5 px-2.5 cursor-pointer hover:text-indigo-600 transition-colors"
                >
                  Original {renderSortIndicator('orig')}
                </th>
                <th
                  onClick={() => handleSort('rep')}
                  className="py-1.5 px-2.5 cursor-pointer hover:text-indigo-600 transition-colors"
                >
                  Repaired {renderSortIndicator('rep')}
                </th>
                <th
                  onClick={() => handleSort('strategy')}
                  className="py-1.5 px-2.5 text-right cursor-pointer hover:text-indigo-600 transition-colors"
                >
                  Strategy {renderSortIndicator('strategy')}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {sortedSlots.slice(0, 100).map((rep, idx) => {
                const orig = (rep.id ? origMap.get(String(rep.id)) : null) || origMap.get(`${rep.section}_${rep.day}_${rep.period}`);
                const origFac = getFacultyStr(orig?.facultyNames || orig?.faculty || orig?.facultyName);
                const repFac = getFacultyStr(rep.facultyNames || rep.faculty || rep.facultyName);
                const roomChanged = orig && String(orig.room || '').trim() !== String(rep.room || '').trim();
                const facChanged = orig && origFac !== repFac;
                const stage = (rep as any).repair_stage || (roomChanged ? 'STAGE 1 MATCH' : 'RELIEF ALLOC');
                const periodNum = Number(rep.period);
                const repAny = rep as unknown as Record<string, unknown>;
                const repStart = typeof repAny.start_time === 'string' ? repAny.start_time.slice(0, 5) : '';
                const repEnd = typeof repAny.end_time === 'string' ? repAny.end_time.slice(0, 5) : '';
                const slotTime = repStart && repEnd ? `${repStart}–${repEnd}` : (PERIOD_TIMES[periodNum] || `P${rep.period}`);

                return (
                  <tr key={idx} className="hover:bg-indigo-50/40 dark:hover:bg-indigo-950/20 transition-colors font-mono">
                    {/* Section */}
                    <td className="py-1.5 px-2.5 font-bold text-slate-900 dark:text-white">
                      {rep.section}
                    </td>

                    {/* Subject */}
                    <td className="py-1.5 px-2.5 font-sans font-medium text-slate-800 dark:text-slate-200">
                      {rep.subject}
                    </td>

                    {/* Slot */}
                    <td className="py-1.5 px-2.5">
                      <span className="font-bold text-slate-700 dark:text-slate-300">
                        {rep.day} P{rep.period}
                      </span>
                      <span className="text-[10px] text-slate-400 ml-1">({slotTime})</span>
                    </td>

                    {/* Pre-disruption */}
                    <td className="py-1.5 px-2.5">
                      <span className="line-through text-rose-600 dark:text-rose-400">
                        {orig ? orig.room : rep.room}
                      </span>
                      {origFac && (
                        <span className="text-[10px] text-slate-400 line-through ml-1 truncate max-w-[120px] inline-block align-bottom">
                          ({origFac})
                        </span>
                      )}
                    </td>

                    {/* Repaired */}
                    <td className="py-1.5 px-2.5">
                      <span className={`inline-flex items-center gap-1 font-bold ${roomChanged ? 'text-emerald-600 dark:text-emerald-400' : 'text-slate-700 dark:text-slate-300'}`}>
                        <ArrowRight className="w-2.5 h-2.5 text-emerald-500" />
                        {rep.room}
                      </span>
                      {repFac && (
                        <span className={`text-[10px] ml-1 truncate max-w-[120px] inline-block align-bottom ${facChanged ? 'text-indigo-600 dark:text-indigo-400 font-bold' : 'text-slate-400'}`}>
                          ({repFac})
                        </span>
                      )}
                    </td>

                    {/* Strategy */}
                    <td className="py-1.5 px-2.5 text-right">
                      <span className="px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-[10px] text-slate-600">
                        {stage}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
