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
} from 'lucide-react';
import { getApiBaseUrl } from '@/lib/api';
import { DrillScenarioId, DrillSubTab, TimetableSlot, DrillRepairMetrics } from './types';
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

  // Active scenario identifier for loading spinner
  const [activeScenarioId, setActiveScenarioId] = useState<string | null>(null);

  // Entities state loaded from live database
  const [data, setData] = useState<{ rooms: any[]; facs: any[]; secs: any[] } | null>(null);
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

      setData({ rooms, facs, secs });

      // Smart Defaults
      const classrooms = rooms.filter((r) => String(r.room_type || '').toLowerCase() === 'classroom');
      if (classrooms.length > 0) {
        setSelectedClassroom(String(classrooms[0].code || classrooms[0].room_code || '215'));
      }
      const gpuRooms = rooms.filter((r) => String(r.code || '').includes('AFTF') || String(r.room_type || '').toLowerCase().includes('gpu'));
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

  // Sorted entity lists
  const sortedClassrooms = useMemo(() => {
    if (!data?.rooms) return ['215', '601', '602', '603', '607', '608'];
    return Array.from(
      new Set(
        data.rooms
          .filter((r) => String(r.room_type || '').toLowerCase() === 'classroom')
          .map((r) => String(r.code || r.room_code || '').trim())
          .filter((code) => code && code !== '--' && code !== 'None' && code !== 'null' && code !== '/AL/IL')
      )
    ).sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }));
  }, [data?.rooms]);

  const sortedLabs = useMemo(() => {
    if (!data?.rooms) return ['AFTF-12', 'AFTF-13', 'AFTF-14', '604', '606', '611'];
    return Array.from(
      new Set(
        data.rooms
          .filter((r) => String(r.room_type || '').toLowerCase().includes('lab') || String(r.code || '').includes('AFTF'))
          .map((r) => String(r.code || r.room_code || '').trim())
          .filter((code) => code && code !== '--' && code !== 'None' && code !== 'null')
      )
    ).sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }));
  }, [data?.rooms]);

  const sortedFaculty = useMemo(() => {
    if (!data?.facs) return ['Dr. S.Srikantha Reddy', 'Dr. P. Kalpana', 'Dr. Fayaz Ahmad Naikoo'];
    return Array.from(
      new Set(
        data.facs
          .map((f) => String(f.name || '').replace(/^[:\s\-\.]+/, '').trim())
          .filter((name) => name && name !== '--' && name !== 'None')
      )
    ).sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' }));
  }, [data?.facs]);

  const sortedSections = useMemo(() => {
    if (!data?.secs) return ['IV CS', 'IV CSBS', 'III AIML-A', 'II CS-A'];
    return Array.from(
      new Set(
        data.secs
          .map((s) => String(s.name || '').trim())
          .filter((name) => name && name !== '--')
      )
    ).sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }));
  }, [data?.secs]);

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
      // Auto-switch to Results & Triage Hub so operator sees the resolution immediately
      setSubTab('results');
    } finally {
      setActiveScenarioId(null);
    }
  };

  const hasActiveResults = repairedEntries && repairedEntries.length > 0;

  return (
    <div className="space-y-4 font-sans">
      
      {/* ── SUB-SECTION NAVIGATION BAR (Sleek Segmented Tabs) ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-1.5 bg-slate-100/90 dark:bg-slate-800/80 rounded-2xl border border-slate-200/90 dark:border-slate-800">
        
        {/* Left: Functional Sub-Section Tabs */}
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
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
              subTab === 'results'
                ? 'bg-indigo-600 text-white shadow-xs'
                : 'text-slate-600 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-700/60'
            }`}
          >
            <BarChart3 className="w-3.5 h-3.5" />
            <span>4. Resolution Hub</span>
            {hasActiveResults && (
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse ml-0.5" />
            )}
          </button>

          <button
            type="button"
            onClick={() => setSubTab('telemetry')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-bold transition-all cursor-pointer ${
              subTab === 'telemetry'
                ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-xs'
                : 'text-slate-600 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-700/60'
            }`}
          >
            <Radio className="w-3.5 h-3.5" />
            <span>5. Live Feed</span>
          </button>
        </div>

        {/* Right: Status Pill */}
        <div className="flex items-center gap-2 px-3 py-1 rounded-xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 text-[11px] font-medium text-slate-500 dark:text-slate-400 shrink-0">
          <span className="flex items-center gap-1.5 font-bold text-slate-800 dark:text-slate-200">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            Bounded LNS Solver
          </span>
          <span className="text-slate-300 dark:text-slate-700">•</span>
          <span className="font-mono text-indigo-600 dark:text-indigo-400 font-bold">
            Zero-Clash Verified
          </span>
        </div>
      </div>

      {/* ── ACTIVE SUB-SECTION VIEW ── */}
      <div className="transition-all duration-200">
        {subTab === 'venues' && (
          <VenueIncidentPanel
            sortedClassrooms={sortedClassrooms}
            sortedLabs={sortedLabs}
            selectedClassroom={selectedClassroom}
            setSelectedClassroom={setSelectedClassroom}
            selectedGpuLab={selectedGpuLab}
            setSelectedGpuLab={setSelectedGpuLab}
            onTriggerScenario={handleTrigger}
            loading={loading}
            activeScenarioId={activeScenarioId}
          />
        )}

        {subTab === 'faculty' && (
          <FacultyIncidentPanel
            sortedFaculty={sortedFaculty}
            selectedFacultyName={selectedFacultyName}
            setSelectedFacultyName={setSelectedFacultyName}
            onTriggerScenario={handleTrigger}
            loading={loading}
            activeScenarioId={activeScenarioId}
            onNavigateToSubstituteTab={onNavigateToSubstituteTab}
          />
        )}

        {subTab === 'policy' && (
          <PedagogicalIncidentPanel
            sortedSections={sortedSections}
            selectedCohort={selectedCohort}
            setSelectedCohort={setSelectedCohort}
            onTriggerScenario={handleTrigger}
            loading={loading}
            activeScenarioId={activeScenarioId}
          />
        )}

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

        {subTab === 'telemetry' && (
          <DrillTelemetryFeed
            events={events}
            currentStep={session?.current_step || 'idle'}
            status={session?.status || 'active'}
            sessionId={session?.id}
          />
        )}
      </div>

    </div>
  );
}
