'use client';

import React, { useState, useEffect, useMemo } from 'react';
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
      const response = await fetch(`${getApiBaseUrl()}/api/v1/agent/multi-agent/audit`, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({entries:Array.from(candidate.values())})});
      if (!response.ok) throw new Error('Could not validate the proposed repair. Retry before applying.');
      const result: {unanimous: boolean; votes: AgentVoteRecord[]} = await response.json();
      setValidation({fingerprint:repairFingerprint, ...result});
      if (!result.unanimous) setValidationError('The proposed repair has unresolved agent findings. Live application remains blocked.');
    } catch(error) {setValidationError(error instanceof Error ? error.message : 'Validation failed.');} finally {setChecking(false);}
  }

  return <div className="studio-stack">
    <section className="studio-panel studio-stack">
      <WorkspaceHeading title="Manage disruptions" description="Choose a room, faculty member or policy scenario, then preview its repair." />
      <div className="studio-toolbar"><div className="studio-segments" aria-label="Incident category">
        {([{id:'venues',label:'Rooms & equipment'},{id:'faculty',label:'Faculty absence'},{id:'policy',label:'Academic policies'}] as const).map(category => <button type="button" key={category.id} aria-pressed={presetDomain === category.id} onClick={() => setPresetDomain(category.id)}>{category.label}</button>)}
      </div><span className="studio-toolbar-spacer" /><span className="studio-badge">Simulation · Apply requires approval</span></div>
      {presetDomain === 'venues' && <VenueIncidentPanel rooms={roomEntities} selectedClassroom={selectedClassroom} setSelectedClassroom={setSelectedClassroom} selectedGpuLab={selectedGpuLab} setSelectedGpuLab={setSelectedGpuLab} onTriggerScenario={handleTrigger} loading={loading} activeScenarioId={activeScenarioId} assignments={originalEntries} />}
      {presetDomain === 'faculty' && <FacultyIncidentPanel facultyList={facultyEntities} selectedFacultyName={selectedFacultyName} setSelectedFacultyName={setSelectedFacultyName} onTriggerScenario={handleTrigger} loading={loading} activeScenarioId={activeScenarioId} onNavigateToSubstituteTab={onNavigateToSubstituteTab} assignments={originalEntries} />}
      {presetDomain === 'policy' && <PedagogicalIncidentPanel versionId={versionId} sections={sectionEntities} selectedCohort={selectedCohort} setSelectedCohort={setSelectedCohort} onTriggerScenario={handleTrigger} loading={loading} activeScenarioId={activeScenarioId} />}
    </section>
    {loading && <div className="studio-panel" role="status">Preparing the repair preview. Your live timetable has not been changed.</div>}
    {hasActiveResults && !loading && <section className="studio-panel studio-stack">
      <WorkspaceHeading title="Repair preview" description="Review affected classes and compare the proposed assignments before applying." />
      <div className="studio-segments" aria-label="Repair display"><button aria-pressed={repairView === 'table'} onClick={()=>setRepairView('table')}>Relocation table</button><button aria-pressed={repairView === 'comparison'} onClick={()=>setRepairView('comparison')}>Before / after comparison</button></div>
      {repairView === 'table' ? <RelocatedSlotsTable originalEntries={originalEntries} repairedEntries={repairedEntries} /> : <DiffView originalEntries={originalEntries} repairedEntries={repairedEntries} stabilityScore={repairMetrics?.stability_score} movedCount={repairMetrics?.moved_count} displacedSections={repairMetrics?.displaced_sections} />}
      {validationError && <div className="studio-error" role="alert">{validationError}</div>}
      <div className="studio-toolbar"><button className="studio-button" disabled={checking} onClick={onRollback}>Discard repair</button><span className="studio-toolbar-spacer" /><button className="studio-button" disabled={checking} onClick={checkRepair}>{checking ? 'Validating…' : 'Validate repair'}</button><button className="studio-button studio-button-primary" disabled={checking || !repairValidated} onClick={() => {if (window.confirm('Apply this validated repair to the live timetable?')) onApproveRepair?.();}}>Approve & apply</button></div>
      {validation && <AdvancedDiagnostics title="Repair validation details"><div className="studio-stack">{validation.votes.map(vote=><article key={vote.agent}><strong>{vote.label || vote.agent} · {vote.vote}</strong><p>{vote.rationale}</p></article>)}</div></AdvancedDiagnostics>}
    </section>}
    <AdvancedDiagnostics title="Solver trace & diagnostics"><DrillTelemetryFeed events={events} session={session} /></AdvancedDiagnostics>
  </div>;
}
