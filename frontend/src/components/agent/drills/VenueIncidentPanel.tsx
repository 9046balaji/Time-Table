'use client';

import React, { useState } from 'react';
import {
  DoorClosed,
  Server,
  Maximize2,
  AlertTriangle,
  Play,
  Building2,
  Sparkles,
  Layers,
  CheckCircle2,
  Info,
} from 'lucide-react';
import { DrillScenarioId } from './types';

interface VenueIncidentPanelProps {
  sortedClassrooms: string[];
  sortedLabs: string[];
  selectedClassroom: string;
  setSelectedClassroom: (val: string) => void;
  selectedGpuLab: string;
  setSelectedGpuLab: (val: string) => void;
  onTriggerScenario: (
    scenarioType: DrillScenarioId,
    targetCode?: string,
    affectedSections?: string[],
    extra?: Record<string, any>
  ) => Promise<void>;
  loading: boolean;
  activeScenarioId: string | null;
}

export function VenueIncidentPanel({
  sortedClassrooms,
  sortedLabs,
  selectedClassroom,
  setSelectedClassroom,
  selectedGpuLab,
  setSelectedGpuLab,
  onTriggerScenario,
  loading,
  activeScenarioId,
}: VenueIncidentPanelProps) {
  // Scenario 1: Classroom Failure options
  const [classroomReason, setClassroomReason] = useState<string>('AC & Ventilation Failure');

  // Scenario 2: GPU Lab Failure options
  const [gpuReason, setGpuReason] = useState<string>('NVIDIA Driver & Hardware Thermal Outage');

  // Scenario 3: Capacity Surge options
  const [surgeRoom, setSurgeRoom] = useState<string>(selectedClassroom || '215');
  const [surgeStudentCount, setSurgeStudentCount] = useState<number>(95);

  const isSimulatingThis = (id: string) => activeScenarioId === id && loading;

  return (
    <div className="space-y-4">
      {/* Informational Sub-header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 rounded-2xl bg-gradient-to-r from-rose-50/70 via-amber-50/40 to-indigo-50/50 dark:from-rose-950/20 dark:via-amber-950/10 dark:to-indigo-950/20 border border-rose-200/60 dark:border-rose-900/40 text-xs">
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded-xl bg-rose-500/10 text-rose-600 dark:text-rose-400 border border-rose-500/20 shrink-0">
            <Building2 className="w-4 h-4" />
          </div>
          <div>
            <h3 className="font-extrabold text-slate-900 dark:text-white">Physical Venues &amp; Computing Infrastructure Drills</h3>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Stress-test the solver by closing facilities or overflowing room capacities. Relocations preserve block locality and 0 room clashes.
            </p>
          </div>
        </div>
        <span className="text-[10px] font-mono font-bold px-2.5 py-1 rounded-full bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-800 shrink-0 self-start sm:self-auto shadow-2xs">
          Audited by: VenueBlockAgent &amp; LabTechInfraAgent
        </span>
      </div>

      {/* Grid of 3 Venue Incidents */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
        
        {/* Incident 1: Classroom Emergency Closure */}
        <div className="rounded-2xl border-2 border-rose-200/80 dark:border-rose-900/60 bg-white dark:bg-slate-900 p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between gap-3 relative overflow-hidden">
          <div className="space-y-2.5">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-xl bg-rose-50 dark:bg-rose-950/60 text-rose-600 dark:text-rose-400 border border-rose-200 dark:border-rose-800 shrink-0">
                  <DoorClosed className="w-4 h-4" />
                </div>
                <div>
                  <h4 className="font-black text-sm text-slate-900 dark:text-white">Classroom Closed</h4>
                  <span className="text-[10px] font-semibold text-rose-600 dark:text-rose-400 uppercase tracking-wider block">
                    Room Evacuation Drill
                  </span>
                </div>
              </div>
              <span className="text-[9.5px] font-mono font-bold px-1.5 py-0.5 rounded bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300">
                HC-01 Veto
              </span>
            </div>

            <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-snug">
              Simulates immediate venue shutdown. Relocates all booked cohorts to empty rooms in the same academic block.
            </p>

            <div className="space-y-2 pt-1 border-t border-slate-100 dark:border-slate-800 text-xs">
              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Target Classroom:
                </label>
                <select
                  value={selectedClassroom}
                  onChange={(e) => setSelectedClassroom(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white font-bold text-xs rounded-xl px-2.5 py-1.5 outline-none cursor-pointer focus:ring-2 focus:ring-rose-500"
                >
                  {sortedClassrooms.map((c) => (
                    <option key={c} value={c}>
                      Room {c} (Standard Lecture Hall)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Incident Reason:
                </label>
                <select
                  value={classroomReason}
                  onChange={(e) => setClassroomReason(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 font-medium text-xs rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
                >
                  <option value="AC & Ventilation Failure">AC &amp; Ventilation Failure</option>
                  <option value="Roof Water Seepage & Maintenance">Roof Water Seepage &amp; Maintenance</option>
                  <option value="Electrical Short Circuit">Electrical Short Circuit</option>
                  <option value="Urgent University Exam Sealing">Urgent University Exam Sealing</option>
                </select>
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled={loading}
            onClick={() =>
              onTriggerScenario('room_failure', selectedClassroom, [], { reason: classroomReason })
            }
            className="w-full mt-2 py-2 px-3 rounded-xl bg-gradient-to-r from-rose-600 to-rose-700 hover:from-rose-700 hover:to-rose-800 text-white font-bold text-xs shadow-md shadow-rose-600/20 flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50 transition-all"
          >
            <Play className={`w-3.5 h-3.5 ${isSimulatingThis('room_failure') ? 'animate-spin' : ''}`} />
            <span>{isSimulatingThis('room_failure') ? 'Evacuating & Relocating...' : 'Simulate Closure & Relocate'}</span>
          </button>
        </div>

        {/* Incident 2: GPU High-Performance Lab Outage */}
        <div className="rounded-2xl border-2 border-indigo-200/80 dark:border-indigo-900/60 bg-white dark:bg-slate-900 p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between gap-3 relative overflow-hidden">
          <div className="space-y-2.5">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-xl bg-indigo-50 dark:bg-indigo-950/60 text-indigo-600 dark:text-indigo-400 border border-indigo-200 dark:border-indigo-800 shrink-0">
                  <Server className="w-4 h-4" />
                </div>
                <div>
                  <h4 className="font-black text-sm text-slate-900 dark:text-white">GPU Lab Outage</h4>
                  <span className="text-[10px] font-semibold text-indigo-600 dark:text-indigo-400 uppercase tracking-wider block">
                    High-Density Cluster Down
                  </span>
                </div>
              </div>
              <span className="text-[9.5px] font-mono font-bold px-1.5 py-0.5 rounded bg-indigo-100 text-indigo-800 dark:bg-indigo-950 dark:text-indigo-300">
                SC-06 Priority
              </span>
            </div>

            <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-snug">
              Simulates server crash in high-performance labs. Reroutes AI/ML practicals to alternate GPU venues while preserving 3h lab continuity.
            </p>

            <div className="space-y-2 pt-1 border-t border-slate-100 dark:border-slate-800 text-xs">
              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Target Lab Cluster:
                </label>
                <select
                  value={selectedGpuLab}
                  onChange={(e) => setSelectedGpuLab(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white font-bold text-xs rounded-xl px-2.5 py-1.5 outline-none cursor-pointer focus:ring-2 focus:ring-indigo-500"
                >
                  {sortedLabs.map((l) => (
                    <option key={l} value={l}>
                      {l} {l.includes('AFTF') ? '(GPU Computing Cluster)' : '(Computer Lab)'}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Failure Diagnostic:
                </label>
                <select
                  value={gpuReason}
                  onChange={(e) => setGpuReason(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 font-medium text-xs rounded-xl px-2.5 py-1.5 outline-none cursor-pointer"
                >
                  <option value="NVIDIA Driver & Hardware Thermal Outage">NVIDIA Driver &amp; Thermal Shutdown</option>
                  <option value="UPS Power Supply Trip in AFTF Block">UPS Power Supply Trip in AFTF Block</option>
                  <option value="Campus Network Core Switch Disconnect">Campus Network Core Switch Disconnect</option>
                  <option value="CUDA/PyTorch Environment Corruption">CUDA/PyTorch Environment Corruption</option>
                </select>
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled={loading}
            onClick={() =>
              onTriggerScenario('gpu_lab_failure', selectedGpuLab, [], { reason: gpuReason })
            }
            className="w-full mt-2 py-2 px-3 rounded-xl bg-gradient-to-r from-indigo-600 to-indigo-700 hover:from-indigo-700 hover:to-indigo-800 text-white font-bold text-xs shadow-md shadow-indigo-600/20 flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50 transition-all"
          >
            <Play className={`w-3.5 h-3.5 ${isSimulatingThis('gpu_lab_failure') ? 'animate-spin' : ''}`} />
            <span>{isSimulatingThis('gpu_lab_failure') ? 'Re-routing AI Clusters...' : 'Simulate Outage & Reroute'}</span>
          </button>
        </div>

        {/* Incident 3: Enrollment & Capacity Surge */}
        <div className="rounded-2xl border-2 border-sky-200/80 dark:border-sky-900/60 bg-white dark:bg-slate-900 p-4 shadow-sm hover:shadow-md transition-all flex flex-col justify-between gap-3 relative overflow-hidden">
          <div className="space-y-2.5">
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-xl bg-sky-50 dark:bg-sky-950/60 text-sky-600 dark:text-sky-400 border border-sky-200 dark:border-sky-800 shrink-0">
                  <Maximize2 className="w-4 h-4" />
                </div>
                <div>
                  <h4 className="font-black text-sm text-slate-900 dark:text-white">Capacity Surge</h4>
                  <span className="text-[10px] font-semibold text-sky-600 dark:text-sky-400 uppercase tracking-wider block">
                    Overcrowding Guard
                  </span>
                </div>
              </div>
              <span className="text-[9.5px] font-mono font-bold px-1.5 py-0.5 rounded bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300">
                HC-05 Capacity
              </span>
            </div>

            <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-snug">
              Tests venue capacity overflow (e.g. combined cohorts or elective merger). Solver upgrades section to larger lecture halls or auditoriums.
            </p>

            <div className="space-y-2 pt-1 border-t border-slate-100 dark:border-slate-800 text-xs">
              <div>
                <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 block mb-1">
                  Surge Location:
                </label>
                <select
                  value={surgeRoom}
                  onChange={(e) => setSurgeRoom(e.target.value)}
                  className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-white font-bold text-xs rounded-xl px-2.5 py-1.5 outline-none cursor-pointer focus:ring-2 focus:ring-sky-500"
                >
                  {sortedClassrooms.map((c) => (
                    <option key={c} value={c}>
                      Room {c} (Standard Capacity: 60)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                    New Student Enrollment:
                  </label>
                  <span className="font-mono font-bold text-sky-600 dark:text-sky-400 text-xs">
                    {surgeStudentCount} Students
                  </span>
                </div>
                <input
                  type="range"
                  min={70}
                  max={130}
                  step={5}
                  value={surgeStudentCount}
                  onChange={(e) => setSurgeStudentCount(Number(e.target.value))}
                  className="w-full accent-sky-600 cursor-pointer"
                />
                <div className="flex justify-between text-[9px] text-slate-400">
                  <span>70 (Minor)</span>
                  <span>95 (Standard Combined)</span>
                  <span>130 (Auditorium Fit)</span>
                </div>
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled={loading}
            onClick={() =>
              onTriggerScenario('capacity_surge', surgeRoom, [], {
                new_student_count: surgeStudentCount,
              })
            }
            className="w-full mt-2 py-2 px-3 rounded-xl bg-gradient-to-r from-sky-600 to-sky-700 hover:from-sky-700 hover:to-sky-800 text-white font-bold text-xs shadow-md shadow-sky-600/20 flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50 transition-all"
          >
            <Play className={`w-3.5 h-3.5 ${isSimulatingThis('capacity_surge') ? 'animate-spin' : ''}`} />
            <span>{isSimulatingThis('capacity_surge') ? 'Auditing Capacity Fit...' : 'Simulate Surge & Upgrade Venue'}</span>
          </button>
        </div>

      </div>
    </div>
  );
}
