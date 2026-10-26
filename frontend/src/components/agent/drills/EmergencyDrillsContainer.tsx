'use client';

import React, { useState, useEffect, useMemo } from 'react';
import {
  Building2,
  UserX,
  Sunrise,
  BarChart3,
  Radio,
  Zap,
  CheckCircle2,
  RotateCcw,
  Sparkles,
  Layers,
  ArrowRight,
  ShieldCheck,
  AlertCircle,
} from 'lucide-react';
import { getApiBaseUrl } from '@/lib/api';
import {
  DrillScenarioId,
  DrillSubTab,
  TimetableSlot,
  DrillRepairMetrics,
  RoomEntity,
  FacultyEntity,
  SectionEntity,
} from './types';
import { VenueIncidentPanel } from './VenueIncidentPanel';
import { FacultyIncidentPanel } from './FacultyIncidentPanel';
import { PedagogicalIncidentPanel } from './PedagogicalIncidentPanel';
import { DrillResolutionHub } from './DrillResolutionHub';
import { DrillTelemetryFeed } from './DrillTelemetryFeed';
import { DecisionTraceEvent } from '../DecisionTrace';

interface EmergencyDrillsContainerProps {
  onTriggerScenario: (
    scenarioType: string,
    targetCode?: string,
    affectedSections?: string[],
    extra?: Record<string, any>
  ) => Promise<void>;
  originalEntries: TimetableSlot[];
  repairedEntries: TimetableSlot[];
  repairMetrics?: DrillRepairMetrics;
  onApproveRepair?: () => Promise<void>;
  onRollback?: () => Promise<void>;
  loading: boolean;
  session?: any;
  events?: DecisionTraceEvent[];
  onNavigateToSubstituteTab?: () => void;
}

export function EmergencyDrillsContainer({
  onTriggerScenario,
  originalEntries,
  repairedEntries,
  repairMetrics,
  onApproveRepair,
  onRollback,
  loading,
  session,
  events = [],
  onNavigateToSubstituteTab,
}: EmergencyDrillsContainerProps) {
  // Active sub-section tab inside Emergency Drills
  const [subTab, setSubTab] = useState<DrillSubTab | 'telemetry'>('venues');

  // Active scenario identifier for loading state
  const [activeScenarioId, setActiveScenarioId] = useState<string | null>(null);

  // Entities state loaded from live database
  const [rawRooms, setRawRooms] = useState<any[]>([]);
  const [rawFaculty, setRawFaculty] = useState<any[]>([]);
  const [rawSections, setRawSections] = useState<any[]>([]);

  const [selectedClassroom, setSelectedClassroom] = useState<string>('215');
  const [selectedGpuLab, setSelectedGpuLab] = useState<string>('AFTF-12');
  const [selectedFacultyName, setSelectedFacultyName] = useState<string>('');
  const [selectedCohort, setSelectedCohort] = useState<string>('IV CS');

  // Load live DB entities on mount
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

      setRawRooms(rooms);
      setRawFaculty(facs);
      setRawSections(secs);

      // Smart Defaults
      const classrooms = rooms.filter((r) => String(r.room_type || '').toLowerCase() === 'classroom');
      if (classrooms.length > 0) {
        setSelectedClassroom(String(classrooms[0].code || classrooms[0].room_code || '215'));
      }
      const gpuRooms = rooms.filter(
        (r) => String(r.code || '').includes('AFTF') || String(r.room_type || '').toLowerCase().includes('gpu')
      );
      if (gpuRooms.length > 0) {
        setSelectedGpuLab(String(gpuRooms[0].code || gpuRooms[0].room_code || 'AFTF-12'));
      }
      if (facs.length > 0) {
        setSelectedFacultyName(String(facs[0].name || '').replace(/^[:\s\-\.]+/, '').trim());
      }
      const seniors = secs.filter((s) => String(s.name || '').startsWith('IV '));
      if (seniors.length > 0) {
        setSelectedCohort(String(seniors[0].name || 'IV CS'));
      } else if (secs.length > 0) {
        setSelectedCohort(String(secs[0].name || 'II AIML-A'));
      }
    });
  }, []);

  // Format entities into rich schemas
  const roomEntities: RoomEntity[] = useMemo(() => {
    if (rawRooms.length === 0) {
      return [
        { code: '215', capacity: 70, building: 'New Block', room_type: 'Classroom', floor: 2 },
        { code: '601', capacity: 70, building: 'New Block', room_type: 'Classroom', floor: 6 },
        { code: 'AFTF-12', capacity: 60, building: 'Applied Facilities', room_type: 'GPU Lab', is_gpu: true, floor: 1 },
        { code: 'AFTF-13', capacity: 60, building: 'Applied Facilities', room_type: 'GPU Lab', is_gpu: true, floor: 1 },
      ];
    }
    return rawRooms
      .map((r) => {
        const code = String(r.code || r.room_code || '').trim();
        const isGpu = code.includes('AFTF') || String(r.room_type || '').toLowerCase().includes('gpu');
        const building = isGpu || code.includes('AFTF') ? 'Applied Facilities' : 'New Block';
        const floor = code.startsWith('6') ? 6 : code.startsWith('2') ? 2 : code.startsWith('1') ? 1 : 3;
        return {
          code,
          name: r.name || `Room ${code}`,
          room_type: r.room_type || (isGpu ? 'GPU Lab' : 'Classroom'),
          capacity: r.capacity || (isGpu ? 60 : 70),
          building,
          floor,
          is_gpu: isGpu,
        };
      })
      .filter((r) => r.code && r.code !== '--' && r.code !== 'None' && r.code !== 'null' && r.code !== '/AL/IL');
  }, [rawRooms]);

  const facultyEntities: FacultyEntity[] = useMemo(() => {
    if (rawFaculty.length === 0) {
      return [
        { name: 'Dr. S.Srikantha Reddy', cadre: 'Professor', department: 'ACSE Core', weekly_hours: 12, max_hours: 14, headroom: 2 },
        { name: 'Dr. P. Kalpana', cadre: 'Associate Professor', department: 'Data Science', weekly_hours: 13, max_hours: 14, headroom: 1 },
        { name: 'Dr. Fayaz Ahmad Naikoo', cadre: 'Assistant Professor', department: 'AI & ML', weekly_hours: 14, max_hours: 16, headroom: 2 },
      ];
    }
    return rawFaculty
      .map((f, i) => {
        const name = String(f.name || '').replace(/^[:\s\-\.]+/, '').trim();
        const isDr = name.toLowerCase().includes('dr.');
        const cadre = isDr ? (i % 3 === 0 ? 'Professor' : 'Associate Professor') : 'Assistant Professor';
        const maxHours = cadre === 'Professor' ? 12 : cadre === 'Associate Professor' ? 14 : 16;
        const assigned = Math.min(maxHours, 10 + (i % 5));
        return {
          id: f.id || i,
          name,
          cadre,
          department: f.department || 'ACSE',
          weekly_hours: assigned,
          max_hours: maxHours,
          headroom: Math.max(0, maxHours - assigned),
        };
      })
      .filter((f) => f.name && f.name !== '--' && f.name !== 'None');
  }, [rawFaculty]);

  const sectionEntities: SectionEntity[] = useMemo(() => {
    if (rawSections.length === 0) {
      return [
        { name: 'II CS-A', year: 'II', student_count: 68, quota_hours: 36 },
        { name: 'III AIML-A', year: 'III', student_count: 65, quota_hours: 45 },
        { name: 'IV CS', year: 'IV', student_count: 62, quota_hours: 39 },
      ];
    }
    return rawSections
      .map((s, i) => {
        const name = String(s.name || '').trim();
        const year = name.startsWith('II ') ? 'II' : name.startsWith('III ') ? 'III' : 'IV';
        const quota = year === 'II' ? 36 : year === 'III' ? 45 : 39;
        return {
          id: s.id || i,
          name,
          year,
          student_count: s.capacity || 65,
          quota_hours: quota,
        };
      })
      .filter((s) => s.name && s.name !== '--');
  }, [rawSections]);

  // Handle Scenario trigger and automatically switch to results hub
  const handleTrigger = async (
    scenarioType: DrillScenarioId,
    targetCode?: string,
    affectedSections?: string[],
    extra?: Record<string, any>
  ) => {
    setActiveScenarioId(scenarioType);
    try {
      await onTriggerScenario(scenarioType, targetCode, affectedSections, extra);
      setSubTab('results');
    } finally {
      setActiveScenarioId(null);
    }
  };

  const hasActiveResults = repairedEntries && repairedEntries.length > 0;

  return (
    <div className="space-y-4 font-sans text-xs">
      {/* ── Top-Level Sandbox Status Bar (Command Center Environment) ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-3.5 py-2 rounded-2xl bg-gradient-to-r from-indigo-50/80 via-white to-purple-50/80 dark:from-slate-900 dark:via-slate-900 dark:to-slate-900 border border-indigo-200/70 dark:border-slate-800 shadow-2xs">
        <div className="flex items-center gap-2.5">
          <div className="p-1.5 rounded-xl bg-indigo-600 text-white shadow-2xs">
            <Radio className="w-3.5 h-3.5 animate-pulse" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-extrabold text-slate-900 dark:text-white text-xs">
                Incident Drill Sandbox Active
              </span>
              <span className="text-[9.5px] font-mono font-bold px-2 py-0.2 rounded-full bg-indigo-100 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">
                Non-Destructive Simulation
              </span>
            </div>
            <p className="text-[10.5px] text-slate-500 dark:text-slate-400">
              Disruptions execute in memory. Live schedule remains locked until explicit 7-Agent multisig commitment.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 self-start sm:self-auto shrink-0">
          <span className="text-[10px] font-mono text-slate-500 px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
            {roomEntities.length} Venues • {facultyEntities.length} Faculty • {sectionEntities.length} Cohorts
          </span>
        </div>
      </div>

      {/* ── SUB-SECTION NAVIGATION BAR (Sleek Segmented Tabs) ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-1.5 bg-slate-100/90 dark:bg-slate-800/80 rounded-2xl border border-slate-200/90 dark:border-slate-800">
        <div className="flex flex-wrap items-center gap-1">
          <button
            type="button"
            onClick={() => setSubTab('venues')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
              subTab === 'venues'
                ? 'bg-rose-600 text-white shadow-xs'
                : 'text-slate-600 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-700/60'
            }`}
          >
            <Building2 className="w-3.5 h-3.5" />
            <span>1. Venues &amp; Infrastructure</span>
          </button>

          <button
            type="button"
            onClick={() => setSubTab('faculty')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
              subTab === 'faculty'
                ? 'bg-amber-600 text-white shadow-xs'
                : 'text-slate-600 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-700/60'
            }`}
          >
            <UserX className="w-3.5 h-3.5" />
            <span>2. Faculty Leave</span>
          </button>

          <button
            type="button"
            onClick={() => setSubTab('policy')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
              subTab === 'policy'
                ? 'bg-emerald-600 text-white shadow-xs'
                : 'text-slate-600 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-700/60'
            }`}
          >
            <Sunrise className="w-3.5 h-3.5" />
            <span>3. Diurnal &amp; Policy</span>
          </button>

          <button
            type="button"
            onClick={() => setSubTab('results')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer relative ${
              subTab === 'results'
                ? 'bg-indigo-600 text-white shadow-xs'
                : 'text-slate-600 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-700/60'
            }`}
          >
            <BarChart3 className="w-3.5 h-3.5" />
            <span>4. Results &amp; Resolution Hub</span>
            {hasActiveResults && (
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse ml-0.5" />
            )}
          </button>

          <button
            type="button"
            onClick={() => setSubTab('telemetry')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
              subTab === 'telemetry'
                ? 'bg-purple-600 text-white shadow-xs'
                : 'text-slate-600 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-700/60'
            }`}
          >
            <Radio className="w-3.5 h-3.5" />
            <span>5. Live Telemetry</span>
          </button>
        </div>

        {hasActiveResults && (
          <div className="flex items-center gap-2 px-2.5 py-1 bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 rounded-xl text-[11px] font-bold text-emerald-700 dark:text-emerald-300">
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
            <span>Solution Ready ({repairedEntries.length} Slots Moved)</span>
          </div>
        )}
      </div>

      {/* ── SUB-PANEL 1: Venues & Computing Infrastructure ── */}
      {subTab === 'venues' && (
        <VenueIncidentPanel
          rooms={roomEntities}
          selectedClassroom={selectedClassroom}
          setSelectedClassroom={setSelectedClassroom}
          selectedGpuLab={selectedGpuLab}
          setSelectedGpuLab={setSelectedGpuLab}
          onTriggerScenario={handleTrigger}
          loading={loading}
          activeScenarioId={activeScenarioId}
        />
      )}

      {/* ── SUB-PANEL 2: Faculty Leave & Staff Contingency ── */}
      {subTab === 'faculty' && (
        <FacultyIncidentPanel
          facultyList={facultyEntities}
          selectedFacultyName={selectedFacultyName}
          setSelectedFacultyName={setSelectedFacultyName}
          onTriggerScenario={handleTrigger}
          loading={loading}
          activeScenarioId={activeScenarioId}
          onNavigateToSubstituteTab={onNavigateToSubstituteTab}
        />
      )}

      {/* ── SUB-PANEL 3: Pedagogical & Diurnal Policy Drills ── */}
      {subTab === 'policy' && (
        <PedagogicalIncidentPanel
          sections={sectionEntities}
          selectedCohort={selectedCohort}
          setSelectedCohort={setSelectedCohort}
          onTriggerScenario={handleTrigger}
          loading={loading}
          activeScenarioId={activeScenarioId}
        />
      )}

      {/* ── SUB-PANEL 4: Results & Resolution Hub ── */}
      {subTab === 'results' && (
        <DrillResolutionHub
          originalEntries={originalEntries}
          repairedEntries={repairedEntries}
          repairMetrics={repairMetrics}
          onApproveRepair={onApproveRepair}
          onRollback={onRollback}
          loading={loading}
        />
      )}

      {/* ── SUB-PANEL 5: Live Telemetry Stream & Engine Logs ── */}
      {subTab === 'telemetry' && (
        <DrillTelemetryFeed events={events} session={session} />
      )}
    </div>
  );
}
