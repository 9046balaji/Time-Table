import React, { useState, useEffect } from 'react';
import { getApiBaseUrl } from '@/lib/api';

interface MissionSimulatorProps {
  onTriggerScenario: (scenarioType: string, targetCode?: string, affectedSections?: string[]) => Promise<void>;
  loading: boolean;
}

export const MissionSimulator: React.FC<MissionSimulatorProps> = ({ onTriggerScenario, loading }) => {
  const [data, setData] = useState<{rooms: any[], facs: any[], secs: any[]} | null>(null);
  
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
      fetch(`${apiBase}/api/v1/rooms`).then((r) => r.json()).catch(() => []),
      fetch(`${apiBase}/api/v1/faculty`).then((r) => r.json()).catch(() => []),
      fetch(`${apiBase}/api/v1/sections`).then((r) => r.json()).catch(() => []),
    ]).then(([roomsData, facData, secData]) => {
      const rooms: any[] = Array.isArray(roomsData) ? roomsData : roomsData?.items || [];
      const facs: any[] = Array.isArray(facData) ? facData : facData?.items || [];
      const secs: any[] = Array.isArray(secData) ? secData : secData?.items || [];

      if (!rooms.length || !facs.length || !secs.length) return;
      setData({ rooms, facs, secs });

      const classroomRooms = rooms.filter((r) => String(r.room_type || r.type || '').toLowerCase() === 'classroom');
      const normalRoom = classroomRooms.find((r) => String(r.code || '').includes('604')) || classroomRooms[0] || rooms[0];
      const gpuRooms = rooms.filter((r) => String(r.code || '').includes('AFTF') || String(r.room_type || '').toLowerCase().includes('gpu'));
      const gpuRoom = gpuRooms[0] || rooms[1] || rooms[0];
      const firstFac = facs.find((f: any) => (f.name || '').toLowerCase().includes('srikantha')) || facs[0];
      const y2 = secs.find((s) => (s.name || '').startsWith('II ')) || secs[0];
      const y3Sections = secs.filter((s) => (s.name || '').startsWith('III '));
      const y3A = y3Sections[0] || secs[0];
      const y3B = y3Sections[1] || y3A;
      const y4 = secs.find((s) => (s.name || '').startsWith('IV ')) || secs[0];

      if (normalRoom && firstFac && y2 && y3A && y4) {
        setEntities({
          classroom: normalRoom.code || normalRoom.room_code,
          gpuLab: gpuRoom?.code || gpuRoom?.room_code || normalRoom.code,
          facultyName: firstFac.name,
          yr2Sec: y2.name,
          yr3Secs: [y3A.name, y3B.name],
          yr4Sec: y4.name,
        });
      }
    });
  }, []);

  if (!entities || !data) {
    return (
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-sm font-sans">
        <div className="mb-4">
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">Campus Disruption Simulator</h2>
          <p className="text-xs text-slate-500 dark:text-slate-400">Loading campus venues, faculty, and student sections from live database...</p>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-3">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <div key={i} className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40 animate-pulse h-28 flex flex-col justify-between">
              <div className="h-4 bg-slate-200 dark:bg-slate-700 rounded w-2/3" />
              <div className="h-3 bg-slate-200 dark:bg-slate-700 rounded w-full" />
              <div className="h-2 bg-slate-200 dark:bg-slate-700 rounded w-1/2" />
            </div>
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
      desc: `Test what happens when a Classroom is closed for emergency repairs.`,
      icon: '🚪',
      color: 'bg-red-50 hover:bg-red-100 text-red-700 border-red-200 dark:bg-red-950/40 dark:text-red-300 dark:border-red-800',
      options: data.rooms.filter(r => String(r.room_type || '').toLowerCase() === 'classroom').map(r => r.code || r.room_code),
      onSelect: (val: string) => setEntities(prev => ({...prev!, classroom: val}))
    },
    {
      id: 'gpu_lab_failure',
      name: 'Computer Lab Outage',
      target: entities.gpuLab,
      sections: [entities.yr4Sec],
      desc: `Test relocating practical lab sessions when a Lab is temporarily unavailable.`,
      icon: '💻',
      color: 'bg-rose-50 hover:bg-rose-100 text-rose-700 border-rose-200 dark:bg-rose-950/40 dark:text-rose-300 dark:border-rose-800',
      options: data.rooms.filter(r => String(r.room_type || '').toLowerCase().includes('lab') || String(r.code).includes('AFTF')).map(r => r.code || r.room_code),
      onSelect: (val: string) => setEntities(prev => ({...prev!, gpuLab: val}))
    },
    {
      id: 'faculty_absence',
      name: 'Teacher on Leave',
      target: entities.facultyName,
      sections: [entities.yr2Sec],
      desc: `Test finding an instant qualified replacement when a faculty member takes leave.`,
      icon: '👤',
      color: 'bg-amber-50 hover:bg-amber-100 text-amber-700 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800',
      options: data.facs.map(f => f.name),
      onSelect: (val: string) => setEntities(prev => ({...prev!, facultyName: val}))
    },
    {
      id: 'capacity_surge',
      name: 'Room Capacity Limit',
      target: entities.classroom,
      sections: [entities.yr2Sec],
      desc: `Test moving classes to a larger lecture hall when class size exceeds room seats.`,
      icon: '📈',
      color: 'bg-purple-50 hover:bg-purple-100 text-purple-700 border-purple-200 dark:bg-purple-950/40 dark:text-purple-300 dark:border-purple-800',
      options: data.rooms.filter(r => String(r.room_type || '').toLowerCase() === 'classroom').map(r => r.code || r.room_code),
      onSelect: (val: string) => setEntities(prev => ({...prev!, classroom: val}))
    },
    {
      id: 'priority_reroute',
      name: 'Morning Priority',
      target: entities.yr4Sec,
      sections: [entities.yr4Sec],
      desc: `Test assigning priority morning lecture slots to a specific student section.`,
      icon: '⭐',
      color: 'bg-blue-50 hover:bg-blue-100 text-blue-700 border-blue-200 dark:bg-blue-950/40 dark:text-blue-300 dark:border-blue-800',
      options: data.secs.map(s => s.name),
      onSelect: (val: string) => setEntities(prev => ({...prev!, yr4Sec: val}))
    },
    {
      id: 'constraint_adjustment',
      name: 'Lab Session Rules',
      target: 'ALL',
      sections: ['ALL'],
      desc: 'Verify that 3-hour practical labs remain continuous and never split across lunch hour.',
      icon: '⚖️',
      color: 'bg-emerald-50 hover:bg-emerald-100 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800',
      options: [],
      onSelect: () => {}
    }
  ];

  return (
    <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-sm font-sans">
      <div className="mb-4">
        <h2 className="text-lg font-bold text-slate-900 dark:text-white">Emergency Situation Drills</h2>
        <p className="text-xs text-slate-500 dark:text-slate-400">Test how the system automatically resolves room repairs, teacher absences, or lab changes in seconds.</p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-3">
        {scenarios.map((sc) => (
          <div
            key={sc.id}
            className={`p-3.5 rounded-xl border text-left flex flex-col justify-between transition-all ${sc.color} ${loading ? 'opacity-50' : ''}`}
          >
            <div>
              <div className="flex items-center gap-2 mb-1.5">
                <span className="text-base">{sc.icon}</span>
                <span className="font-bold text-xs">{sc.name}</span>
              </div>
              <p className="text-[11px] opacity-80 leading-snug mb-3">{sc.desc}</p>
              
              {sc.options && sc.options.length > 0 && (
                <div className="mb-3">
                  <select 
                    value={sc.target}
                    onChange={(e) => sc.onSelect(e.target.value)}
                    disabled={loading}
                    className="w-full bg-white/50 dark:bg-black/20 border border-current/20 rounded-md text-[10px] p-1 cursor-pointer outline-none focus:ring-1 focus:ring-current/50"
                  >
                    {sc.options.map(opt => (
                      <option key={opt} value={opt}>{opt}</option>
                    ))}
                  </select>
                </div>
              )}
            </div>
            
            <button
              type="button"
              disabled={loading}
              onClick={() => onTriggerScenario(sc.id, sc.target, sc.id === 'priority_reroute' ? [sc.target] : sc.sections)}
              className="mt-1 pt-2 border-t border-current/10 flex items-center justify-between text-[10px] font-mono font-semibold hover:opacity-70 transition-opacity cursor-pointer w-full text-left"
            >
              <span className="truncate max-w-[120px]">{sc.target === 'ALL' ? 'Global Rules' : sc.target}</span>
              <span className="shrink-0">Test Now &rarr;</span>
            </button>
          </div>
        ))}
      </div>
    </div>
  );
};
