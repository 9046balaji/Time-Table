import { authenticatedFetch } from '@/lib/auth';
import React, { useState, useEffect, useMemo } from 'react';
import {
  DoorClosed,
  Server,
  UserX,
  Maximize2,
  Sunrise,
  Scale,
  Play,
  RefreshCw,
  ChevronDown,
  ShieldCheck,
  Zap
} from 'lucide-react';
import { getApiBaseUrl } from '@/lib/api';

interface MissionSimulatorProps {
  onTriggerScenario: (scenarioType: string, targetCode?: string, affectedSections?: string[]) => Promise<void>;
  loading: boolean;
}

export const MissionSimulator: React.FC<MissionSimulatorProps> = ({ onTriggerScenario, loading }) => {
  const [data, setData] = useState<{ rooms: any[]; facs: any[]; secs: any[] } | null>(null);
  const [activeScenarioId, setActiveScenarioId] = useState<string | null>(null);

  const [entities, setEntities] = useState<{
    classroom: string;
    gpuLab: string;
    facultyName: string;
    yr2Sec: string;
    yr3Secs: string[];
    yr4Sec: string;
  } | null>(null);

  useEffect(() => {
    const apiBase = getApiBaseUrl();
    Promise.all([
      authenticatedFetch(`${apiBase}/api/v1/rooms`).then((r) => {
        if (!r.ok) throw new Error(`Rooms HTTP ${r.status}`);
        return r.json();
      }),
      authenticatedFetch(`${apiBase}/api/v1/faculty`).then((r) => {
        if (!r.ok) throw new Error(`Faculty HTTP ${r.status}`);
        return r.json();
      }),
      authenticatedFetch(`${apiBase}/api/v1/sections`).then((r) => {
        if (!r.ok) throw new Error(`Sections HTTP ${r.status}`);
        return r.json();
      }),
    ]).then(([roomsData, facData, secData]) => {
      const rooms: any[] = Array.isArray(roomsData) ? roomsData : roomsData?.items || [];
      const facs: any[] = Array.isArray(facData) ? facData : facData?.items || [];
      const secs: any[] = Array.isArray(secData) ? secData : secData?.items || [];

      if (!rooms.length || !facs.length || !secs.length) return;
      setData({ rooms, facs, secs });

      const classroomRooms = rooms.filter((r) => String(r.room_type || r.type || '').toLowerCase() === 'classroom');
      const normalRoom = classroomRooms[0] || rooms[0];
      const gpuRooms = rooms.filter((r) => Boolean(r.gpu_capable) || String(r.room_type || '').toLowerCase().includes('gpu') || String(r.room_type || '').toLowerCase().includes('lab'));
      const gpuRoom = gpuRooms[0] || rooms[1] || rooms[0];
      const firstFac = facs[0];
      const y2 = secs.find((s) => Number(s.year_level) === 2) || secs[0];
      const y3Sections = secs.filter((s) => Number(s.year_level) === 3);
      const y3A = y3Sections[0] || secs[0];
      const y3B = y3Sections[1] || y3A;
      const y4 = secs.find((s) => Number(s.year_level) === 4) || secs[0];

      if (normalRoom && firstFac && y2 && y3A && y4) {
        setEntities({
          classroom: normalRoom.code || normalRoom.room_code,
          gpuLab: gpuRoom?.code || gpuRoom?.room_code || normalRoom.code,
          facultyName: (firstFac.name || '').replace(/^[:\s.-]+/, '').trim(),
          yr2Sec: y2.name,
          yr3Secs: [y3A.name, y3B.name],
          yr4Sec: y4.name,
        });
      }
    }).catch((err) => {
      console.error('Failed to load mission simulator entities:', err);
    });
  }, []);

  // Sorted options lists
  const rooms = data?.rooms;
  const facs = data?.facs;
  const secs = data?.secs;

  const sortedClassrooms = useMemo(() => {
    if (!rooms) return [];
    return Array.from(
      new Set(
        rooms
          .filter((r) => String(r.room_type || '').toLowerCase() === 'classroom')
          .map((r) => String(r.code || r.room_code || '').trim())
          .filter((code) => code && code !== '--' && code !== 'None' && code !== 'null')
      )
    ).sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }));
  }, [rooms]);

  const sortedLabs = useMemo(() => {
    if (!rooms) return [];
    return Array.from(
      new Set(
        rooms
          .filter((r) => String(r.room_type || '').toLowerCase().includes('lab') || Boolean(r.gpu_capable))
          .map((r) => String(r.code || r.room_code || '').trim())
          .filter((code) => code && code !== '--' && code !== 'None' && code !== 'null')
      )
    ).sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }));
  }, [rooms]);

  const sortedFaculty = useMemo(() => {
    if (!facs) return [];
    return Array.from(
      new Set(
        facs
          .map((f) => String(f.name || '').replace(/^[:\s.-]+/, '').trim())
          .filter((name) => name && name !== '--' && name !== 'None')
      )
    ).sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' }));
  }, [facs]);

  const sortedSections = useMemo(() => {
    if (!secs) return [];
    return Array.from(
      new Set(
        secs
          .map((s) => String(s.name || '').trim())
          .filter((name) => name && name !== '--')
      )
    ).sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }));
  }, [secs]);

  const handleSimulate = async (scId: string, target?: string, sections?: string[]) => {
    setActiveScenarioId(scId);
    try {
      await onTriggerScenario(scId, target, sections);
    } finally {
      setActiveScenarioId(null);
    }
  };

  if (!entities || !data) {
    return (
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 shadow-2xs">
        <div className="flex items-center justify-between pb-2 mb-2 border-b border-slate-100 dark:border-slate-800">
          <div className="h-4 w-40 bg-slate-200 dark:bg-slate-800 rounded animate-pulse" />
          <div className="h-4 w-28 bg-slate-200 dark:bg-slate-800 rounded animate-pulse" />
        </div>
        <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-2">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div key={i} className="h-28 rounded-lg bg-slate-100 dark:bg-slate-800/50 animate-pulse" />
          ))}
        </div>
      </div>
    );
  }

  const scenarios = [
    {
      id: 'room_failure',
      name: 'Classroom Closed',
      target: entities.classroom,
      sections: entities.yr3Secs,
      Icon: DoorClosed,
      themeColor: 'rose',
      options: sortedClassrooms,
      onSelect: (val: string) => setEntities((prev) => ({ ...prev!, classroom: val })),
    },
    {
      id: 'gpu_lab_failure',
      name: 'Lab Outage',
      target: entities.gpuLab,
      sections: [entities.yr4Sec],
      Icon: Server,
      themeColor: 'indigo',
      options: sortedLabs,
      onSelect: (val: string) => setEntities((prev) => ({ ...prev!, gpuLab: val })),
    },
    {
      id: 'faculty_absence',
      name: 'Teacher Leave',
      target: entities.facultyName,
      sections: [entities.yr2Sec],
      Icon: UserX,
      themeColor: 'amber',
      options: sortedFaculty,
      onSelect: (val: string) => setEntities((prev) => ({ ...prev!, facultyName: val })),
    },
    {
      id: 'capacity_surge',
      name: 'Capacity Surge',
      target: entities.classroom,
      sections: [entities.yr2Sec],
      Icon: Maximize2,
      themeColor: 'sky',
      options: sortedClassrooms,
      onSelect: (val: string) => setEntities((prev) => ({ ...prev!, classroom: val })),
    },
    {
      id: 'priority_reroute',
      name: 'Morning Priority',
      target: entities.yr4Sec,
      sections: [entities.yr4Sec],
      Icon: Sunrise,
      themeColor: 'emerald',
      options: sortedSections,
      onSelect: (val: string) => setEntities((prev) => ({ ...prev!, yr4Sec: val })),
    },
    {
      id: 'constraint_adjustment',
      name: 'Lab Continuity',
      target: 'ALL',
      sections: ['ALL'],
      Icon: Scale,
      themeColor: 'purple',
      options: [],
      onSelect: () => {},
    },
  ];

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 shadow-2xs">
      {/* Compact Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 pb-2 mb-2.5 border-b border-slate-100 dark:border-slate-800">
        <div className="flex items-center gap-1.5">
          <Zap className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" />
          <h2 className="text-xs font-bold text-slate-900 dark:text-white">Incident Drills & Stress Testing</h2>
          <span className="text-[11px] text-slate-400 hidden md:inline">— Run a bounded repair drill and review its reported validation outcome.</span>
        </div>
        <div className="flex items-center gap-1.5 text-[10px] font-mono text-emerald-600 dark:text-emerald-400 font-semibold">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
          <span>Local Repair Mode</span>
        </div>
      </div>

      {/* 6 Compact Tiles Grid */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-2">
        {scenarios.map((sc) => {
          const isThisLoading = loading && activeScenarioId === sc.id;
          const { Icon } = sc;

          return (
            <div
              key={sc.id}
              className={`p-2.5 rounded-lg border border-slate-200/90 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/60 flex flex-col justify-between gap-2 transition-colors hover:border-slate-300 dark:hover:border-slate-700 ${
                loading && !isThisLoading ? 'opacity-50 pointer-events-none' : ''
              }`}
            >
              {/* Header inside tile */}
              <div className="flex items-center gap-1.5">
                <div className="w-5 h-5 rounded-md bg-white dark:bg-slate-800 border border-slate-200/60 dark:border-slate-700 flex items-center justify-center shrink-0">
                  <Icon className="w-3 h-3 text-slate-700 dark:text-slate-300" />
                </div>
                <span className="text-[11px] font-bold text-slate-900 dark:text-white truncate">
                  {sc.name}
                </span>
              </div>

              {/* Sorted Option Selector */}
              <div>
                {sc.options && sc.options.length > 0 ? (
                  <div className="relative">
                    <select
                      value={sc.target}
                      onChange={(e) => sc.onSelect(e.target.value)}
                      disabled={loading}
                      className="w-full text-[11px] h-6 py-0.5 pl-1.5 pr-5 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-800 dark:text-slate-200 font-medium outline-none focus:border-indigo-500 appearance-none cursor-pointer truncate"
                    >
                      {sc.options.map((opt) => (
                        <option key={opt} value={opt}>
                          {opt}
                        </option>
                      ))}
                    </select>
                    <ChevronDown className="pointer-events-none absolute right-1.5 top-1/2 -translate-y-1/2 w-3 h-3 text-slate-400" />
                  </div>
                ) : (
                  <div className="h-6 px-1.5 rounded-md bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-[10px] text-slate-600 font-medium flex items-center justify-between">
                    <span>Institutional</span>
                    <ShieldCheck className="w-3 h-3 text-purple-500" />
                  </div>
                )}
              </div>

              {/* Compact Run Button */}
              <button
                type="button"
                disabled={loading}
                onClick={() =>
                  handleSimulate(
                    sc.id,
                    sc.target,
                    sc.id === 'priority_reroute' ? [sc.target] : sc.sections
                  )
                }
                className="w-full h-6 rounded-md text-[11px] font-bold bg-indigo-600 hover:bg-indigo-700 text-white transition-all flex items-center justify-center gap-1 cursor-pointer active:scale-95 disabled:opacity-50"
              >
                {isThisLoading ? (
                  <>
                    <RefreshCw className="w-2.5 h-2.5 animate-spin" />
                    <span>Running...</span>
                  </>
                ) : (
                  <>
                    <Play className="w-2.5 h-2.5 fill-current" />
                    <span>Simulate</span>
                  </>
                )}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
};
