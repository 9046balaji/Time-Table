'use client';
import { authenticatedFetch } from '@/lib/auth';

import React, { useState, useEffect, useMemo } from 'react';
import {
  Building2,
  UserX,
  BookOpen,
  Table,
  Columns,
  RotateCcw,
  ShieldCheck,
  CheckCircle2,
  RefreshCw,
  AlertTriangle,
} from 'lucide-react';
import { AdvancedDiagnostics, WorkspaceHeading } from '../StudioUI';
import { DiffView } from '../DiffView';
import { RelocatedSlotsTable } from './RelocatedSlotsTable';
import { getApiBaseUrl } from '@/lib/api';
import { getSavedState, saveState } from '@/lib/persistence';
import {
  DrillScenarioId,
  TimetableSlot,
  DrillRepairMetrics,
  RoomEntity,
  FacultyEntity,
  SectionEntity,
  AgentVoteRecord,
} from './types';
import { VenueIncidentPanel } from './VenueIncidentPanel';
import { FacultyIncidentPanel } from './FacultyIncidentPanel';
import { PedagogicalIncidentPanel } from './PedagogicalIncidentPanel';
import { DrillTelemetryFeed } from './DrillTelemetryFeed';
import { DecisionTraceEvent } from '../DecisionTrace';

interface EmergencyDrillsContainerProps {
  versionId?:number;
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
  versionId,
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
  const [validation, setValidation] = useState<{fingerprint: string; unanimous: boolean; votes: AgentVoteRecord[]} | null>(null);
  const [repairView, setRepairViewState] = useState<'table' | 'comparison'>(() => getSavedState<'table' | 'comparison'>('vfstr_disrupt_repair_view', 'table', 'table'));
  const setRepairView = (v: 'table' | 'comparison') => { setRepairViewState(v); saveState('vfstr_disrupt_repair_view', v, 'table'); };
  const [checking, setChecking] = useState(false);
  const [validationError, setValidationError] = useState('');
  // Active preset domain (persisted)
  const [presetDomain, setPresetDomainState] = useState<'venues' | 'faculty' | 'policy'>(() => getSavedState<'venues' | 'faculty' | 'policy'>('vfstr_disrupt_domain', 'venues', 'venues'));
  const setPresetDomain = (v: 'venues' | 'faculty' | 'policy') => { setPresetDomainState(v); saveState('vfstr_disrupt_domain', v, 'venues'); };
  const [dataError, setDataError] = useState('');

  // Active scenario identifier for loading state
  const [activeScenarioId, setActiveScenarioId] = useState<string | null>(null);

  // Entities state loaded from live database
  const [rawRooms, setRawRooms] = useState<any[]>([]);
  const [rawFaculty, setRawFaculty] = useState<any[]>([]);
  const [rawSections, setRawSections] = useState<any[]>([]);

  const [selectedClassroom, setSelectedClassroom] = useState<string>('');
  const [selectedGpuLab, setSelectedGpuLab] = useState<string>('');
  const [selectedFacultyName, setSelectedFacultyName] = useState<string>('');
  const [selectedCohort, setSelectedCohort] = useState<string>('');

  // Load live DB entities on mount
  useEffect(() => {
    const apiBase = getApiBaseUrl();
    Promise.allSettled([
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
    ]).then(([roomsRes, facRes, secRes]) => {
      const errs: string[] = [];
      if (roomsRes.status === 'rejected') errs.push(String(roomsRes.reason?.message || 'Rooms failed to load'));
      if (facRes.status === 'rejected') errs.push(String(facRes.reason?.message || 'Faculty failed to load'));
      if (secRes.status === 'rejected') errs.push(String(secRes.reason?.message || 'Sections failed to load'));
      setDataError(errs.join(' · '));
      const roomsData = roomsRes.status === 'fulfilled' ? roomsRes.value : [];
      const facData = facRes.status === 'fulfilled' ? facRes.value : [];
      const secData = secRes.status === 'fulfilled' ? secRes.value : [];
      const rooms: any[] = Array.isArray(roomsData) ? roomsData : roomsData?.items || [];
      const facs: any[] = Array.isArray(facData) ? facData : facData?.items || [];
      const secs: any[] = Array.isArray(secData) ? secData : secData?.items || [];

      setRawRooms(rooms);
      setRawFaculty(facs);
      setRawSections(secs);

      // Dynamic Defaults from live institution data
      const classrooms = rooms.filter((r) => String(r.room_type || '').toLowerCase() === 'classroom');
      if (classrooms.length > 0) {
        setSelectedClassroom(String(classrooms[0].code || classrooms[0].room_code || ''));
      } else if (rooms.length > 0) {
        setSelectedClassroom(String(rooms[0].code || rooms[0].room_code || ''));
      }
      const gpuRooms = rooms.filter(
        (r) => Boolean(r.gpu_capable) || String(r.room_type || '').toLowerCase().includes('gpu') || String(r.room_type || '').toLowerCase().includes('lab')
      );
      if (gpuRooms.length > 0) {
        setSelectedGpuLab(String(gpuRooms[0].code || gpuRooms[0].room_code || ''));
      }
      if (facs.length > 0) {
        setSelectedFacultyName(String(facs[0].name || '').replace(/^[:\s.-]+/, '').trim());
      }
      const seniors = secs.filter((s) => Number(s.year_level) === 4);
      if (seniors.length > 0) {
        setSelectedCohort(String(seniors[0].name || ''));
      } else if (secs.length > 0) {
        setSelectedCohort(String(secs[0].name || ''));
      }
    });
  }, []);

  // Format entities into rich schemas
  const roomEntities: RoomEntity[] = useMemo(() => {
    return rawRooms
      .filter(r=>r.is_available !== false && !String(r.room_type || '').includes('virtual'))
      .map((r) => {
        const code = String(r.code || r.room_code || '').trim();
        const isGpu = Boolean(r.gpu_capable) || String(r.room_type || '').toLowerCase().includes('gpu');
        const building = String(r.block || r.building_block || 'Unspecified');
        const floor = Number(r.floor ?? 0);
        return {
          code,
          name: r.name || `Room ${code}`,
          room_type: r.room_type || (isGpu ? 'GPU Lab' : 'Unspecified'),
          capacity: Number(r.capacity ?? 0),
          building,
          floor,
          is_gpu: isGpu,
        };
      })
      .filter((r) => r.code && r.code !== '--' && r.code !== 'None' && r.code !== 'null');
  }, [rawRooms]);

  const facultyEntities: FacultyEntity[] = useMemo(() => {
    if (rawFaculty.length === 0) {
      return [];
    }
    return rawFaculty
      .map((f, i) => {
        const name = String(f.name || '').replace(/^[:\s.-]+/, '').trim();
        const cadre = String(f.designation || f.cadre || 'Faculty');
        const maxHours = Number(f.max_hours_per_week || f.max_weekly_hours || f.max_hours || (cadre.toLowerCase().includes('assistant') ? 16 : cadre.toLowerCase().includes('associate') ? 14 : 12));
        const assigned = new Set(originalEntries.filter(entry => {
          const faculty = Array.isArray(entry.facultyNames) ? entry.facultyNames : Array.isArray(entry.faculty) ? entry.faculty : [entry.faculty || entry.facultyName || ''];
          return faculty.includes(name);
        }).map(entry=>`${entry.day}:${entry.period}`)).size;
        return {
          id: f.id || i,
          name,
          cadre,
          department: f.department || 'General',
          weekly_hours: assigned,
          max_hours: maxHours,
          headroom: Math.max(0, maxHours - assigned),
        };
      })
      .filter((f) => f.name && f.name !== '--' && f.name !== 'None');
  }, [rawFaculty, originalEntries]);

  const sectionEntities: SectionEntity[] = useMemo(() => {
    const romanByLevel: Record<number, string> = { 1: 'I', 2: 'II', 3: 'III', 4: 'IV', 5: 'V' };
    return rawSections
      .map((s, i) => {
        const name = String(s.name || '').trim();
        const levelNum = Number(s.year_level ?? s.year);
        const year = Number.isFinite(levelNum) && levelNum > 0
          ? romanByLevel[levelNum] || String(levelNum)
          : name.startsWith('I ') ? 'I'
          : name.startsWith('II ') ? 'II'
          : name.startsWith('III ') ? 'III'
          : name.startsWith('IV ') ? 'IV'
          : name.startsWith('V ') ? 'V'
          : '—';
        const scheduledCount = originalEntries.filter(
          (e) => String(e.section || '').trim().toUpperCase() === name.toUpperCase()
        ).length;
        const quota = Number(s.weekly_quota || s.quota_hours || scheduledCount || 0);
        return {
          id: s.id || i,
          name,
          year,
          student_count: Number(s.strength || s.capacity || 0),
          quota_hours: quota,
        };
      })
      .filter((s) => s.name && s.name !== '--');
  }, [rawSections, originalEntries]);

  // Handle Scenario trigger and update right view without disorienting left panel tabs
  const handleTrigger = async (
    scenarioType: DrillScenarioId,
    targetCode?: string,
    affectedSections?: string[],
    extra?: Record<string, any>
  ) => {
    setActiveScenarioId(scenarioType);
    try {
      await onTriggerScenario(scenarioType, targetCode, affectedSections, extra);
    } finally {
      setActiveScenarioId(null);
    }
  };

  const hasActiveResults = Boolean(repairedEntries && repairedEntries.length > 0);

  const repairFingerprint = JSON.stringify(repairedEntries);
  const repairValidated = validation?.fingerprint === repairFingerprint && validation.unanimous;
  async function checkRepair() {
    setChecking(true); setValidation(null); setValidationError('');
    try {
      const key = (slot: TimetableSlot) => String(slot.id || `${slot.section}|${slot.day}|${slot.period}`);
      const candidate = new Map(originalEntries.map(slot => [key(slot), slot]));
      repairedEntries.forEach(slot => candidate.set(key(slot), slot));
      const response = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/agent/multi-agent/audit`, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({entries:Array.from(candidate.values())})});
      if (!response.ok) throw new Error('Could not validate the proposed repair. Retry before applying.');
      const result: {unanimous: boolean; votes: AgentVoteRecord[]} = await response.json();
      setValidation({fingerprint:repairFingerprint, ...result});
      if (!result.unanimous) setValidationError('The proposed repair has unresolved agent findings. Live application remains blocked.');
    } catch(error) {setValidationError(error instanceof Error ? error.message : 'Validation failed.');} finally {setChecking(false);}
  }

  return (
    <div className="space-y-3 font-sans">
      <div className="flex flex-wrap items-end justify-between gap-2 pb-2 border-b border-border">
        <div>
          <h2 className="text-base sm:text-lg font-black text-foreground tracking-tight">Manage disruptions</h2>
          <p className="text-xs text-muted-foreground mt-0.5">Choose a room, faculty member, or policy scenario to preview its repair.</p>
        </div>
        <span className="text-[11px] font-extrabold uppercase tracking-wider px-3 py-1 rounded-full bg-amber-500/10 text-amber-800 dark:text-amber-300 border border-amber-500/30 flex items-center gap-1.5">
          <span className="w-1.5 h-1.5 rounded-full bg-amber-600 dark:bg-amber-400"></span>
          Simulation · Live Timetable Protected
        </span>
      </div>

      <div className="flex items-center gap-1 p-1 bg-card rounded-xl border border-border shadow-2xs w-fit">
        {([
          { id: 'venues', label: 'Rooms & equipment', Icon: Building2 },
          { id: 'faculty', label: 'Faculty absence', Icon: UserX },
          { id: 'policy', label: 'Academic policies', Icon: BookOpen },
        ] as const).map(({ id, label, Icon }) => (
          <button
            type="button"
            key={id}
            aria-pressed={presetDomain === id}
            onClick={() => setPresetDomain(id)}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 whitespace-nowrap ${
              presetDomain === id
                ? 'bg-primary text-primary-foreground shadow-xs font-extrabold'
                : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            <Icon className="w-3.5 h-3.5" />
            <span>{label}</span>
          </button>
        ))}
      </div>

      {dataError && (
        <div role="alert" className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs font-semibold text-red-800 dark:text-red-200 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>Some disruption data failed to load: {dataError}</span>
        </div>
      )}

      {presetDomain === 'venues' && (
          <VenueIncidentPanel
            rooms={roomEntities}
            selectedClassroom={selectedClassroom}
            setSelectedClassroom={setSelectedClassroom}
            selectedGpuLab={selectedGpuLab}
            setSelectedGpuLab={setSelectedGpuLab}
            onTriggerScenario={handleTrigger}
            loading={loading}
            activeScenarioId={activeScenarioId}
            assignments={originalEntries}
          />
        )}
        {presetDomain === 'faculty' && (
          <FacultyIncidentPanel
            facultyList={facultyEntities}
            selectedFacultyName={selectedFacultyName}
            setSelectedFacultyName={setSelectedFacultyName}
            onTriggerScenario={handleTrigger}
            loading={loading}
            activeScenarioId={activeScenarioId}
            onNavigateToSubstituteTab={onNavigateToSubstituteTab}
            assignments={originalEntries}
          />
        )}
        {presetDomain === 'policy' && (
          <PedagogicalIncidentPanel
            versionId={versionId}
            sections={sectionEntities}
            selectedCohort={selectedCohort}
            setSelectedCohort={setSelectedCohort}
            onTriggerScenario={handleTrigger}
            loading={loading}
            activeScenarioId={activeScenarioId}
          />
        )}

      {loading && (
        <div
          className="p-8 rounded-2xl bg-card border border-border shadow-sm flex flex-col items-center justify-center gap-3 text-center"
          role="status"
        >
          <RefreshCw className="w-6 h-6 animate-spin text-primary" />
          <div className="space-y-1">
            <h4 className="text-sm font-bold text-foreground">Preparing Repair Simulation</h4>
            <p className="text-xs text-muted-foreground">
              Evaluating CP-SAT local repair alternatives. Your live timetable has not been modified.
            </p>
          </div>
        </div>
      )}

      {hasActiveResults && !loading && (
        <section className="bg-card border border-border rounded-2xl p-4 sm:p-6 shadow-sm space-y-5 animate-in fade-in duration-200">
          <WorkspaceHeading
            title="Repair preview"
            description="Review affected classes and compare the proposed assignments before applying."
          />

          <div className="flex flex-wrap items-center justify-between gap-3 pb-2 border-b border-border">
            <div className="flex items-center gap-1 p-1 bg-muted rounded-xl border border-border">
              <button
                type="button"
                aria-pressed={repairView === 'table'}
                onClick={() => setRepairView('table')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                  repairView === 'table'
                    ? 'bg-primary text-primary-foreground shadow-xs font-extrabold'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Table className={`w-3.5 h-3.5 ${repairView === 'table' ? 'text-primary-foreground' : 'text-primary'}`} />
                <span>Relocation table</span>
              </button>
              <button
                type="button"
                aria-pressed={repairView === 'comparison'}
                onClick={() => setRepairView('comparison')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                  repairView === 'comparison'
                    ? 'bg-primary text-primary-foreground shadow-xs font-extrabold'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Columns className={`w-3.5 h-3.5 ${repairView === 'comparison' ? 'text-primary-foreground' : 'text-primary'}`} />
                <span>Before / after comparison</span>
              </button>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={checking}
                onClick={onRollback}
                className="px-3.5 py-2 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50"
              >
                <RotateCcw className="w-3.5 h-3.5 text-muted-foreground" />
                <span>Discard repair</span>
              </button>
              <button
                type="button"
                disabled={checking}
                onClick={checkRepair}
                className="px-3.5 py-2 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50"
              >
                <ShieldCheck className="w-3.5 h-3.5 text-primary" />
                <span>{checking ? 'Validating…' : 'Validate repair'}</span>
              </button>
              <button
                type="button"
                disabled={checking || !repairValidated}
                onClick={() => {
                  if (window.confirm('Apply this validated repair to the live timetable?')) onApproveRepair?.();
                }}
                className="px-4 py-2 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-700 hover:to-teal-700 text-white text-xs font-extrabold shadow-md shadow-emerald-600/20 transition-all flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Approve & apply</span>
              </button>
            </div>
          </div>

          {repairView === 'table' ? (
            <RelocatedSlotsTable originalEntries={originalEntries} repairedEntries={repairedEntries} />
          ) : (
            <DiffView
              originalEntries={originalEntries}
              repairedEntries={repairedEntries}
              stabilityScore={repairMetrics?.stability_score}
              movedCount={repairMetrics?.moved_count}
              displacedSections={repairMetrics?.displaced_sections}
            />
          )}

          {validationError && (
            <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/30 text-xs font-semibold text-red-700 dark:text-red-300 flex items-center gap-2" role="alert">
              <AlertTriangle className="w-4 h-4 shrink-0 text-red-600" />
              <span>{validationError}</span>
            </div>
          )}

          {validation && (
            <AdvancedDiagnostics title="Repair validation details">
              <div className="space-y-2">
                {validation.votes.map((vote) => (
                  <article key={vote.agent} className="p-3 rounded-xl border border-border bg-muted/30">
                    <strong className="text-xs font-bold text-foreground block">
                      {vote.label || vote.agent} · {vote.vote}
                    </strong>
                    <p className="text-xs text-muted-foreground mt-0.5">{vote.rationale}</p>
                  </article>
                ))}
              </div>
            </AdvancedDiagnostics>
          )}
        </section>
      )}

      <AdvancedDiagnostics title="Solver trace & diagnostics">
        <DrillTelemetryFeed events={events} session={session} />
      </AdvancedDiagnostics>
    </div>
  );
}
