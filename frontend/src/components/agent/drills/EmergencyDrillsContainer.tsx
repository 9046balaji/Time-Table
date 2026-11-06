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
  const [repairView, setRepairView] = useState<'table' | 'comparison'>('table');
  const [checking, setChecking] = useState(false);
  const [validationError, setValidationError] = useState('');
  // Active preset domain in Left Column: Venues, Faculty, or Policy
  const [presetDomain, setPresetDomain] = useState<'venues' | 'faculty' | 'policy'>('venues');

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
      authenticatedFetch(`${apiBase}/api/v1/rooms`).then((r) => r.json()).catch(() => []),
      authenticatedFetch(`${apiBase}/api/v1/faculty`).then((r) => r.json()).catch(() => []),
      authenticatedFetch(`${apiBase}/api/v1/sections`).then((r) => r.json()).catch(() => []),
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
    return rawRooms
      .filter(r=>r.is_available !== false && !String(r.room_type || '').includes('virtual'))
      .map((r) => {
        const code = String(r.code || r.room_code || '').trim();
        const isGpu = Boolean(r.gpu_capable) || String(r.room_type || '').toLowerCase().includes('gpu');
        const building = String(r.block || r.building_block || (code.includes('AFTF') ? 'Applied Facilities' : 'New Block'));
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
      return [];
    }
    return rawFaculty
      .map((f, i) => {
        const name = String(f.name || '').replace(/^[:\s\-\.]+/, '').trim();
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
          department: f.department || 'ACSE',
          weekly_hours: assigned,
          max_hours: maxHours,
          headroom: Math.max(0, maxHours - assigned),
        };
      })
      .filter((f) => f.name && f.name !== '--' && f.name !== 'None');
  }, [rawFaculty, originalEntries]);

  const sectionEntities: SectionEntity[] = useMemo(() => {
    return rawSections
      .map((s, i) => {
        const name = String(s.name || '').trim();
        const year = name.startsWith('II ') ? 'II' : name.startsWith('III ') ? 'III' : 'IV';
        const quota = year === 'II' ? 36 : year === 'III' ? 45 : 39;
        return {
          id: s.id || i,
          name,
          year,
          student_count: s.strength || s.capacity || 0,
          quota_hours: quota,
        };
      })
      .filter((s) => s.name && s.name !== '--');
  }, [rawSections]);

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
      <section className="bg-card border border-border rounded-2xl p-3 sm:p-4 shadow-sm space-y-3">
        <WorkspaceHeading
          title="Manage disruptions"
          description="Choose a room, faculty member or policy scenario, then preview its repair."
          compact
        />

        <div className="flex flex-wrap items-center justify-between gap-2 p-1 bg-muted/40 rounded-2xl border border-border">
          <div className="flex items-center gap-1 p-1 bg-card rounded-xl border border-border shadow-2xs">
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
                className={`px-3 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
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

          <span className="text-[11px] font-extrabold uppercase tracking-wider px-3 py-1 rounded-full bg-amber-500/10 text-amber-700 dark:text-amber-300 border border-amber-500/30 flex items-center gap-1.5">
            <span className="w-1.5 h-1.5 rounded-full bg-amber-500"></span>
            Simulation · Live Timetable Protected
          </span>
        </div>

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
      </section>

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
                    ? 'bg-card text-foreground shadow-2xs font-extrabold'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Table className="w-3.5 h-3.5 text-primary" />
                <span>Relocation table</span>
              </button>
              <button
                type="button"
                aria-pressed={repairView === 'comparison'}
                onClick={() => setRepairView('comparison')}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                  repairView === 'comparison'
                    ? 'bg-card text-foreground shadow-2xs font-extrabold'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                <Columns className="w-3.5 h-3.5 text-primary" />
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
