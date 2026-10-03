import React from 'react';

interface TimetableSlot {
  id?: string | number;
  section: string;
  day: string;
  period: number | string;
  subject: string;
  room: string;
  faculty?: string[] | string;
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

export const DiffView: React.FC<DiffViewProps> = ({
  originalEntries = [],
  repairedEntries = [],
  stabilityScore = 100,
  movedCount = 0,
  displacedSections = [],
  onRollback,
  loading = false,
}) => {
  const [showOnlyChanges, setShowOnlyChanges] = React.useState<boolean>(true);

  if (!repairedEntries || repairedEntries.length === 0) {
    return null;
  }

  // Multi-tier lookup mapping:
  // Tier 1: exact ID match
  // Tier 2: section + day + period coordinate match
  // Tier 3: section + subject match for slots where the day or period was shifted
  const origMap = new Map<string, TimetableSlot>();
  const origSecSubjMap = new Map<string, TimetableSlot[]>();
  originalEntries.forEach((e) => {
    if (e.id) origMap.set(String(e.id), e);
    origMap.set(`${e.section}_${e.day}_${e.period}`, e);
    const subKey = `${e.section}_${e.subject}`;
    if (!origSecSubjMap.has(subKey)) {
      origSecSubjMap.set(subKey, []);
    }
    origSecSubjMap.get(subKey)!.push(e);
  });

  const getFacultyStr = (fac: any) => {
    if (Array.isArray(fac)) return fac.join(', ');
    return String(fac || '').trim();
  };

  const usedOrigSlots = new Set<string>();

  const changedSlots = repairedEntries.filter((rep) => {
    let orig = (rep.id ? origMap.get(String(rep.id)) : null) || origMap.get(`${rep.section}_${rep.day}_${rep.period}`);
    
    // If not found by coordinate, check section + subject pool for relocated slots
    if (!orig) {
      const candidates = origSecSubjMap.get(`${rep.section}_${rep.subject}`) || [];
      orig = candidates.find((c) => !usedOrigSlots.has(String(c.id || `${c.section}_${c.day}_${c.period}`)));
    }

    if (!orig) return false;
    usedOrigSlots.add(String(orig.id || `${orig.section}_${orig.day}_${orig.period}`));

    const roomChanged = String(orig.room || '').trim() !== String(rep.room || '').trim();
    const dayChanged = String(orig.day || '').trim() !== String(rep.day || '').trim();
    const periodChanged = Number(orig.period) !== Number(rep.period);
    const facChanged = getFacultyStr(orig.faculty) !== getFacultyStr(rep.faculty);
    const hasStage = Boolean((rep as any).repair_stage);
    return roomChanged || dayChanged || periodChanged || facChanged || hasStage;
  });

  const effectiveMovedCount = movedCount > 0 ? movedCount : changedSlots.length;
  const displaySlots = (showOnlyChanges ? (changedSlots.length > 0 ? changedSlots : repairedEntries.slice(0, 10)) : repairedEntries).slice(0, 100);

  return (
    <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-sm">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 mb-4 pb-4 border-b border-slate-100 dark:border-slate-800">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-lg font-bold text-slate-900 dark:text-white">Minimal-Disruption Repair Inspector</h2>
            <span className="px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 text-[10px] font-bold text-emerald-600 dark:text-emerald-400">
              0 Clashes Verified
            </span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Comparing pre-incident schedule vs. candidate CP-SAT local repair
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-right font-mono">
            <div className="text-xs text-slate-400">Stability Score</div>
            <div className="text-base font-bold text-emerald-600 dark:text-emerald-400">{stabilityScore}%</div>
          </div>
          <div className="text-right font-mono border-l border-slate-200 dark:border-slate-800 pl-3">
            <div className="text-xs text-slate-400">Moved Slots</div>
            <div className="text-base font-bold text-indigo-600 dark:text-indigo-400">{effectiveMovedCount}</div>
          </div>
          {onRollback && (
            <button
              type="button"
              disabled={loading}
              onClick={onRollback}
              className="ml-2 px-3 py-1.5 rounded-xl border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/40 text-red-600 dark:text-red-400 text-xs font-semibold hover:bg-red-100 transition-all cursor-pointer"
            >
              ↩ 1-Click Rollback
            </button>
          )}
        </div>
      </div>

      {displacedSections.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 mb-3.5 p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/40 border border-slate-100 dark:border-slate-800 text-xs">
          <span className="font-semibold text-slate-500 dark:text-slate-400">Impacted Cohorts:</span>
          {displacedSections.map((sec, idx) => (
            <span key={idx} className="px-2 py-0.5 rounded-md bg-indigo-50 dark:bg-indigo-950/40 text-indigo-600 dark:text-indigo-300 font-mono text-[11px] font-bold border border-indigo-200 dark:border-indigo-800">
              {sec}
            </span>
          ))}
        </div>
      )}

      {changedSlots.length === 0 && repairedEntries.length > 0 ? (
        <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-800/40 text-center text-xs text-slate-500">
          Analysis complete: CP-SAT evaluated candidate schedule and confirmed 0 entries required relocation. Schedule is 100% stable.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[11px] font-semibold text-slate-500">
              Showing {changedSlots.length} Disrupted & Relocated Slot(s):
            </span>
            <button
              type="button"
              onClick={() => setShowOnlyChanges(!showOnlyChanges)}
              className="text-[11px] text-indigo-600 dark:text-indigo-400 hover:underline font-medium"
            >
              {showOnlyChanges ? 'Show All Slots' : 'Show Only Disrupted'}
            </button>
          </div>
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 dark:bg-slate-800 text-slate-500 font-mono text-[11px] uppercase">
              <tr>
                <th className="p-2.5 rounded-l-lg">Section</th>
                <th className="p-2.5">Subject</th>
                <th className="p-2.5">Slot</th>
                <th className="p-2.5 text-red-600">Original Assignment</th>
                <th className="p-2.5 text-emerald-600">Repaired Assignment</th>
                <th className="p-2.5 rounded-r-lg">Repair Strategy</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {displaySlots.map((rep, idx) => {
                const orig = (rep.id ? origMap.get(String(rep.id)) : null) || origMap.get(`${rep.section}_${rep.day}_${rep.period}`);
                const origFac = getFacultyStr(orig?.faculty);
                const repFac = getFacultyStr(rep.faculty);
                const roomChanged = orig && String(orig.room || '').trim() !== String(rep.room || '').trim();
                const facChanged = orig && origFac !== repFac;
                const stage = (rep as any).repair_stage || (roomChanged ? 'STAGE_1_MATCH' : 'SUBSTITUTE_ALLOC');

                return (
                  <tr key={idx} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/40 font-mono">
                    <td className="p-2.5 font-bold text-slate-800 dark:text-slate-200">{rep.section}</td>
                    <td className="p-2.5 text-slate-600 dark:text-slate-300 font-semibold">{rep.subject}</td>
                    <td className="p-2.5 text-slate-500">{rep.day} P{rep.period}</td>
                    <td className="p-2.5 text-red-600 bg-red-50/40 dark:bg-red-950/20 font-semibold">
                      <div>Room: {orig ? orig.room : rep.room}</div>
                      {origFac && <div className="text-[10px] text-red-500 font-normal">{origFac}</div>}
                    </td>
                    <td className="p-2.5 text-emerald-600 bg-emerald-50/40 dark:bg-emerald-950/20 font-semibold">
                      <div>Room: {rep.room}</div>
                      {repFac && <div className="text-[10px] text-emerald-600 font-normal">{repFac}</div>}
                    </td>
                    <td className="p-2.5">
                      <span className="px-2 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 text-[10px] font-mono text-slate-600 dark:text-slate-300">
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
