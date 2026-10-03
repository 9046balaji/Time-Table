'use client';

import { useState, useEffect, useMemo } from 'react';
import Link from 'next/link';
import {
  Users,
  Building2,
  Clock,
  BookOpen,
  ShieldCheck,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Play,
  RotateCw,
  Send,
  Sparkles,
  ArrowRight,
  Sliders,
  Cpu,
  Coffee,
  Check,
  HeartHandshake,
  Server,
  Layers,
  Calendar,
  Grid,
  Search,
  Filter,
  Eye,
  Info,
  UserCheck,
  Compass,
  Radio,
  Download,
  ChevronDown,
  ChevronUp
} from 'lucide-react';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';
import { SlotEditorModal } from '@/components/timetable/SlotEditorModal';
import { Faculty, Room, Subject } from '@/lib/types';


type AgentVoteInfo = {
  agent: string;
  vote: 'APPROVE' | 'REJECT';
  violations: number;
  has_veto_power?: boolean;
  rationale: string;
  metrics?: Record<string, any>;
};

type DialogueEvent = {
  timestamp: number;
  from_agent: string;
  to_agent: string;
  message_type: string;
  content: string;
  payload?: Record<string, any>;
};

const PERIOD_TIMES: Record<number, string> = {
  1: '08:15 – 09:05',
  2: '09:05 – 09:55',
  3: '10:10 – 11:00',
  4: '11:00 – 11:50',
  5: '11:50 – 12:40',
  6: '13:40 – 14:30',
  7: '14:30 – 15:20',
  8: '15:20 – 16:05',
};

const DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];

export function MultiAgentSynthesisWorkspace({
  versionId,
  initialDirective,
  onSynthesisComplete,
}: {
  versionId?: number;
  initialDirective?: string;
  onSynthesisComplete?: (entries: any[]) => void;
}) {
  const [loading, setLoading] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [scope, setScope] = useState<string>('ALL');
  const [availableSections, setAvailableSections] = useState<{
    all_sections: string[];
    by_year: Record<string, string[]>;
  }>({ all_sections: [], by_year: {} });
  const [selectedSections, setSelectedSections] = useState<string[]>([]);
  const [userDirective, setUserDirective] = useState<string>(initialDirective || '');
  const [activePreviewSection, setActivePreviewSection] = useState<string>('');
  const [showAgentRules, setShowAgentRules] = useState<boolean>(false);

  useEffect(() => {
    if (initialDirective) {
      setUserDirective(initialDirective);
    }
  }, [initialDirective]);

  const [editingSlot, setEditingSlot] = useState<SlotEntry | null>(null);
  const [isSlotEditorOpen, setIsSlotEditorOpen] = useState(false);
  const [facultyList, setFacultyList] = useState<Faculty[]>([]);
  const [roomList, setRoomList] = useState<Room[]>([]);
  const [subjectList, setSubjectList] = useState<Subject[]>([]);
  const [toastMessage, setToastMessage] = useState<string | null>(null);


  const [auditData, setAuditData] = useState<{
    status: string;
    unanimous: boolean;
    total_slots: number;
    votes: AgentVoteInfo[];
  } | null>(null);

  const [synthesisResult, setSynthesisResult] = useState<{
    status: string;
    unanimous_consensus: boolean;
    runtime_seconds: number;
    total_slots: number;
    summary: string;
    votes: AgentVoteInfo[];
    dialogue_history: DialogueEvent[];
    entries: any[];
  } | null>(null);

  const [activeVersionId, setActiveVersionId] = useState<number>(versionId || 0);
  const [availableVersions, setAvailableVersions] = useState<any[]>([]);
  const [previewEntries, setPreviewEntries] = useState<any[]>([]);
  const [rounds, setRounds] = useState(3);
  const [publishSuccess, setPublishSuccess] = useState<{ text: string; versionId: number } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const apiBase = getApiBaseUrl();

  // Load available versions on mount
  useEffect(() => {
    async function loadVersions() {
      try {
        const res = await fetch(`${apiBase}/api/v1/timetable/versions`);
        if (res.ok) {
          const data = await res.json();
          if (Array.isArray(data) && data.length > 0) {
            setAvailableVersions(data);
            const active = data.find((v: any) => v.is_active) || data[0];
            if (!versionId || !data.some((v: any) => v.id === activeVersionId)) {
              setActiveVersionId(active.id);
            }
          }
        }
      } catch {}
    }
    loadVersions();
  }, [apiBase, versionId, activeVersionId]);

  // Load rooms, subjects, faculty for interactive slot editing
  useEffect(() => {
    timetableApi.getFaculty().then((res) => {
      const facs = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setFacultyList(facs);
    }).catch(() => setFacultyList([]));

    timetableApi.getRooms().then((res) => {
      const rms = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setRoomList(rms);
    }).catch(() => setRoomList([]));

    timetableApi.getSubjects().then((res) => {
      const subs = Array.isArray(res.data) ? res.data : ((res.data as any)?.items || []);
      setSubjectList(subs);
    }).catch(() => setSubjectList([]));
  }, []);


  // Load available sections when activeVersionId changes
  useEffect(() => {
    async function loadSections() {
      try {
        const res = await fetch(`${apiBase}/api/v1/agent/multi-agent/sections?version_id=${activeVersionId}`);
        if (res.ok) {
          const data = await res.json();
          setAvailableSections(data);
          if (data.all_sections?.length > 0) {
            setActivePreviewSection(data.all_sections[0]);
          }
        }
      } catch {}
    }
    loadSections();
  }, [activeVersionId, apiBase]);

  // Load baseline preview entries when activeVersionId changes
  useEffect(() => {
    async function loadBaseline() {
      try {
        const res = await fetch(`${apiBase}/api/v1/timetable?version_id=${activeVersionId}&section_name=ALL`);
        if (res.ok) {
          const data = await res.json();
          setPreviewEntries(data.entries || []);
        }
      } catch {}
    }
    loadBaseline();
  }, [activeVersionId, apiBase]);

  const runAudit = async () => {
    setLoading(true);
    setError(null);
    try {
      const scopeParam = scope ? `&scope=${encodeURIComponent(scope)}` : '';
      const res = await fetch(`${apiBase}/api/v1/agent/multi-agent/audit?version_id=${activeVersionId}${scopeParam}`);
      if (!res.ok) throw new Error('Multi-Agent audit failed');
      const data = await res.json();
      setAuditData(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Audit error');
    } finally {
      setLoading(false);
    }
  };

  const runSynthesis = async (overrideDirective?: string) => {
    setLoading(true);
    setError(null);
    setPublishSuccess(null);
    const directiveToSend = overrideDirective ?? userDirective;
    try {
      const res = await fetch(`${apiBase}/api/v1/agent/multi-agent/synthesize`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          version_id: activeVersionId,
          max_rounds: rounds,
          scope,
          target_sections: scope === 'CUSTOM' ? selectedSections : [],
          user_directive: directiveToSend || undefined,
        }),
      });
      if (!res.ok) throw new Error('Collaborative multi-agent synthesis failed');
      const data = await res.json();
      setSynthesisResult(data);
      if (data.entries && data.entries.length > 0) {
        setPreviewEntries(data.entries);
        if (onSynthesisComplete) {
          onSynthesisComplete(data.entries);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Synthesis error');
    } finally {
      setLoading(false);
    }
  };

  const publishTimetable = async () => {
    if (!previewEntries.length) return;
    setPublishing(true);
    setError(null);
    try {
      const res = await fetch(`${apiBase}/api/v1/agent/multi-agent/publish`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          version_label: `MULTI-AGENT-V${Math.floor(Date.now() / 1000).toString().slice(-4)}`,
          entries: previewEntries,
        }),
      });
      if (!res.ok) throw new Error('Publishing multi-agent timetable failed');
      const data = await res.json();
      setPublishSuccess({
        text: `Successfully published as Master Version #${data.version_id} (${data.version_label || 'V-AUTO'})!`,
        versionId: data.version_id,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Publish error');
    } finally {
      setPublishing(false);
    }
  };

  // Keep activeVersionId synchronized if parent updates versionId
  useEffect(() => {
    if (versionId && versionId !== activeVersionId) {
      setActiveVersionId(versionId);
    }
  }, [versionId, activeVersionId]);

  function str(val: any): string {
    return val ? String(val).trim() : '';
  }

  // Filter and map preview entries for the active section grid
  const mappedEntries = useMemo((): SlotEntry[] => {
    if (!activePreviewSection) return [];
    const validTypes = new Set(['L', 'P', 'T', 'LIBRARY', 'IDP', 'MINORS_HONORS', 'SL_EL', 'OE', 'CRT', 'QALR', 'BREAK', 'LUNCH', 'COUNSELLING']);
    return previewEntries
      .filter((e) => {
        const sec = str(e.section || e.sectionName).toUpperCase();
        return sec === activePreviewSection.toUpperCase();
      })
      .map((e, idx) => {
        const subj = str(e.subject || e.subjectCode);
        const rawType = str(e.type || e.subjectType || (subj.includes('(P)') ? 'P' : 'L')).toUpperCase();
        const stype = validTypes.has(rawType) ? rawType : 'L';
        const d = str(e.day).toUpperCase();
        const validDays = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'] as const;
        const safeDay = (validDays.includes(d as any) ? d : 'MON') as SlotEntry['day'];
        return {
          id: String(e.id || `${safeDay}_${e.period}_${idx}`),
          day: safeDay,
          period: Number(e.period || 1),
          subjectCode: subj,
          roomCode: str(e.room || e.roomCode),
          facultyName: str(e.faculty || e.facultyName),
          facultyNames: Array.isArray(e.facultyNames) ? e.facultyNames : (e.faculty ? [e.faculty] : []),
          sectionName: str(e.section || e.sectionName || activePreviewSection),
          subjectType: stype as SlotEntry['subjectType'],
          spanPeriods: Number(e.spanPeriods || e.span_periods || (stype === 'P' || subj.includes('(P)') ? 2 : 1)),
          hasClash: Boolean(e.hasClash),
          clashReason: e.clashReason || '',
        };
      });
  }, [activePreviewSection, previewEntries]);

  // Interactive Grid Editing Handlers
  const handleCellClick = (slot: SlotEntry) => {
    setEditingSlot(slot);
    setIsSlotEditorOpen(true);
  };

  const handleSaveSlotModal = (updatedData: any) => {
    setPreviewEntries((prev) => {
      const cleanSection = (updatedData.section_name || activePreviewSection || '').replace(/[\s\-]/g, '').toUpperCase();
      let matched = false;
      const updated = prev.map((entry) => {
        const entrySec = (entry.section || entry.sectionName || '').replace(/[\s\-]/g, '').toUpperCase();
        const matchesId = entry.id && updatedData.entry_id && String(entry.id) === String(updatedData.entry_id);
        const matchesCoord = (entrySec === cleanSection) && 
          (String(entry.day).toUpperCase().slice(0, 3) === String(updatedData.day).toUpperCase().slice(0, 3)) && 
          (Number(entry.period) === Number(updatedData.period));
        if (matchesId || matchesCoord) {
          matched = true;
          return {
            ...entry,
            id: entry.id || `custom_${Date.now()}`,
            section: updatedData.section_name || activePreviewSection,
            day: updatedData.day,
            period: updatedData.period,
            subject: updatedData.subject_code,
            subjectCode: updatedData.subject_code,
            room: updatedData.room_code,
            roomCode: updatedData.room_code,
            faculty: updatedData.faculty_names,
            facultyNames: updatedData.faculty_names,
            facultyName: updatedData.faculty_names?.[0] || '',
            entry_type: updatedData.entry_type || entry.entry_type || 'L',
          };
        }
        return entry;
      });

      if (!matched) {
        updated.push({
          id: `custom_${Date.now()}`,
          section: updatedData.section_name || activePreviewSection,
          day: updatedData.day,
          period: updatedData.period,
          subject: updatedData.subject_code,
          subjectCode: updatedData.subject_code,
          room: updatedData.room_code,
          roomCode: updatedData.room_code,
          faculty: updatedData.faculty_names,
          facultyNames: updatedData.faculty_names,
          facultyName: updatedData.faculty_names?.[0] || '',
          entry_type: updatedData.entry_type || 'L',
        });
      }
      return updated;
    });

    setToastMessage(`Updated slot for ${updatedData.section_name || activePreviewSection} on ${updatedData.day} Period ${updatedData.period}`);
    setTimeout(() => setToastMessage(null), 4000);
    setIsSlotEditorOpen(false);
    setEditingSlot(null);
  };

  const handleDeleteSlotModal = (entryId: string) => {
    setPreviewEntries((prev) => prev.filter((e) => String(e.id) !== String(entryId)));
    setToastMessage("Slot removed from synthesis preview.");
    setTimeout(() => setToastMessage(null), 4000);
    setIsSlotEditorOpen(false);
    setEditingSlot(null);
  };

  const handleSlotSwap = (draggedEntryId: string, targetDay: string, targetPeriod: number) => {
    setPreviewEntries((prev) => {
      const idx = prev.findIndex((e) => String(e.id) === String(draggedEntryId));
      if (idx === -1) return prev;
      const updated = [...prev];
      updated[idx] = {
        ...updated[idx],
        day: targetDay,
        period: targetPeriod,
      };
      return updated;
    });
    setToastMessage(`Moved slot to ${targetDay} Period ${targetPeriod}`);
    setTimeout(() => setToastMessage(null), 4000);
  };

  // 7 Specialized Agent Definitions
  const agentCards = [
    {
      id: 'SectionCurriculumAgent',
      name: 'Curriculum & Hours',
      role: 'Class hours, credits & section quotas',
      rules: ['2nd Yr: 36h/wk', '3rd Yr: 45h/wk', '4th Yr: 39h/wk', 'Minors: Wed/Thu afternoon'],
      icon: BookOpen,
      badge: 'Curriculum',
    },
    {
      id: 'FacultyWorkloadAgent',
      name: 'Teacher Workload',
      role: 'Teaching hours & daily fatigue limits',
      rules: ['Max 12-16h / week', 'Daily cap: <= 4 classes', 'Max 3 periods in a row', 'Zero double-booking'],
      icon: Users,
      badge: 'Faculty Limits',
    },
    {
      id: 'VenueBlockAgent',
      name: 'Rooms & Labs',
      role: 'Classroom capacity & lab equipment',
      rules: ['Zero room clashes', 'Practical labs in lab venues', 'AI/ML courses in GPU labs', 'Minimal campus walking'],
      icon: Building2,
      badge: 'Venues & Labs',
    },
    {
      id: 'TemporalFlowAgent',
      name: 'Daily Schedule Pacing',
      role: 'Break timings & class distribution',
      rules: ['Morning break protected', 'Lunch break protected', 'Labs 2-3 hours continuous', 'Even afternoon spread'],
      icon: Clock,
      badge: 'Time Pacing',
    },
    {
      id: 'StudentWelfareAgent',
      name: 'Student Experience',
      role: 'Balanced learning & no empty gaps',
      rules: ['Max 7 classes per day', 'Spaced core subjects', 'Adequate lunch time', 'Zero isolated free periods'],
      icon: HeartHandshake,
      badge: 'Student Welfare',
    },
    {
      id: 'LabTechInfraAgent',
      name: 'Lab Facilities',
      role: 'Computer systems & maintenance',
      rules: ['High-performance GPU labs', 'Saturday maintenance rest', 'Adequate turnaround buffer', 'System capacity fit'],
      icon: Server,
      badge: 'Lab Equipment',
    },
    {
      id: 'ValidatorAgent',
      name: 'Conflict Gate',
      role: 'Zero clash verification & final approval',
      rules: ['15 University rules enforced', 'Veto power over clashes', 'Zero teacher clashes', 'Zero room clashes'],
      icon: ShieldCheck,
      badge: 'Final Safety Gate',
    },
  ];

  const currentVotes = synthesisResult?.votes || auditData?.votes || [];

  return (
    <div className="rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-sm space-y-6">
      {error && (
        <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-xs font-semibold text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {publishSuccess && (
        <div className="p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-900 text-xs font-bold text-emerald-700 dark:text-emerald-300 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
            <span>{publishSuccess.text}</span>
          </div>
          <Link
            href={`/schedule?version_id=${publishSuccess.versionId}`}
            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-emerald-600 text-white font-bold text-xs hover:bg-emerald-700 shrink-0"
          >
            Open in Schedule Workbench &rarr;
          </Link>
        </div>
      )}

      {/* ── Compact Directive & Generation Control Bar ── */}
      <div className="rounded-2xl border border-indigo-100 dark:border-indigo-900/50 bg-gradient-to-r from-indigo-50/40 via-white to-purple-50/30 dark:from-indigo-950/20 dark:via-slate-900 dark:to-purple-950/20 p-3.5 space-y-2.5 shadow-2xs">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-2">
          {/* Scope Selector Tabs */}
          <div className="flex flex-wrap items-center gap-1">
            <span className="text-[11px] font-bold text-slate-500 mr-1 flex items-center gap-1">
              <Sparkles className="w-3.5 h-3.5 text-indigo-600" /> Target:
            </span>
            {[
              { id: 'ALL', label: 'All 44 Sections' },
              { id: 'II_YEAR', label: '2nd Year' },
              { id: 'III_YEAR', label: '3rd Year' },
              { id: 'IV_YEAR', label: '4th Year' },
              { id: 'CUSTOM', label: 'Pick Sections' },
            ].map((sc) => (
              <button
                key={sc.id}
                type="button"
                onClick={() => setScope(sc.id)}
                className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  scope === sc.id
                    ? 'bg-indigo-600 text-white shadow-xs'
                    : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 hover:bg-slate-100'
                }`}
              >
                {sc.label}
              </button>
            ))}
          </div>

          {/* Version Selector & Check Conflicts */}
          <div className="flex items-center gap-2 shrink-0">
            <div className="flex items-center gap-1.5 bg-white dark:bg-slate-800 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-200">
              <Layers className="w-3 h-3 text-slate-400" />
              <span className="text-[11px] text-slate-400">Ver:</span>
              <select
                value={activeVersionId}
                onChange={(e) => setActiveVersionId(Number(e.target.value))}
                className="bg-transparent font-bold outline-none cursor-pointer max-w-[110px] truncate text-xs"
              >
                {availableVersions.length > 0 ? (
                  availableVersions.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.version_label || `V#${v.id}`}
                    </option>
                  ))
                ) : (
                  <option value={activeVersionId}>V#{activeVersionId}</option>
                )}
              </select>
            </div>

            <button
              type="button"
              disabled={loading}
              onClick={runAudit}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 font-bold text-xs hover:bg-slate-50 transition-all cursor-pointer"
            >
              <RotateCw className={`w-3 h-3 ${loading ? 'animate-spin' : ''}`} />
              Check Conflicts
            </button>
          </div>
        </div>

        {/* Custom Section Multi-Select if scope === 'CUSTOM' */}
        {scope === 'CUSTOM' && (
          <div className="p-2.5 rounded-xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 space-y-1.5">
            <div className="flex items-center justify-between text-xs font-bold text-slate-700 dark:text-slate-300">
              <span>Select Target Sections:</span>
              <span className="text-[11px] text-indigo-600 font-mono font-normal">
                {selectedSections.length} of {availableSections.all_sections?.length || 0} selected
              </span>
            </div>
            <div className="flex flex-wrap gap-1 max-h-28 overflow-y-auto pt-0.5">
              {(availableSections.all_sections || []).map((sec) => {
                const isSelected = selectedSections.includes(sec);
                return (
                  <button
                    key={sec}
                    type="button"
                    onClick={() => {
                      setSelectedSections((prev) =>
                        isSelected ? prev.filter((s) => s !== sec) : [...prev, sec]
                      );
                    }}
                    className={`px-2 py-0.5 rounded text-[11px] font-semibold transition-all border cursor-pointer ${
                      isSelected
                        ? 'bg-indigo-600 text-white border-indigo-700 shadow-xs'
                        : 'bg-slate-50 dark:bg-slate-900 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:border-indigo-400'
                    }`}
                  >
                    {sec}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Input Bar with Optimization & Generate Button */}
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
          <div className="relative flex-1">
            <input
              type="text"
              value={userDirective}
              onChange={(e) => setUserDirective(e.target.value)}
              placeholder="Type instructions (e.g. 'Schedule 2nd Year with morning labs', 'Limit faculty to 14h')..."
              className="w-full pl-3.5 pr-9 py-2 rounded-xl border border-indigo-200 dark:border-indigo-800 bg-white dark:bg-slate-900 text-xs text-slate-900 dark:text-white placeholder-slate-400 outline-none focus:ring-2 focus:ring-indigo-500 shadow-2xs"
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  runSynthesis();
                }
              }}
            />
            <Send className="w-3.5 h-3.5 text-indigo-500 absolute right-3 top-2.5 pointer-events-none" />
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <div className="flex items-center gap-1 bg-white dark:bg-slate-800 px-2.5 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 text-xs font-semibold text-slate-700 dark:text-slate-200">
              <Sliders className="w-3 h-3 text-slate-400" />
              <select
                value={rounds}
                onChange={(e) => setRounds(Number(e.target.value))}
                className="bg-transparent font-bold outline-none cursor-pointer text-xs"
              >
                <option value={1}>Fast (1 Pass)</option>
                <option value={3}>Balanced (3 Passes)</option>
                <option value={5}>Deep (5 Passes)</option>
              </select>
            </div>

            <button
              type="button"
              disabled={loading}
              onClick={() => runSynthesis()}
              className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold transition-all shadow-sm shadow-indigo-600/20 flex items-center justify-center gap-1.5 cursor-pointer whitespace-nowrap"
            >
              <Play className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              Generate Timetable
            </button>
          </div>
        </div>

        {/* Quick Suggestion Chips (compact 1 row) */}
        <div className="flex flex-wrap items-center gap-1 pt-0.5 text-[11px]">
          <span className="text-slate-400 font-semibold mr-1">Shortcuts:</span>
          {[
            '2nd Year: Morning Labs',
            '3rd Year: AI & GPU Labs',
            'Limit Teachers to 14h Weekly',
            'Remove Free Gaps for Students',
            'Keep Saturday Afternoon Free',
          ].map((chip, idx) => (
            <button
              key={idx}
              type="button"
              onClick={() => {
                setUserDirective(chip);
                runSynthesis(chip);
              }}
              className="px-2 py-0.5 rounded-md bg-white/90 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 font-medium hover:border-indigo-400 hover:text-indigo-600 transition-all text-[11px] cursor-pointer"
            >
              {chip}
            </button>
          ))}
        </div>
      </div>

      {/* ── 7-Agent Policy Verification Status Bar (Ultra Compact) ── */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-850 p-2.5 space-y-2">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="text-xs font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-indigo-600" />
              7 Policy Verification Agents
            </span>
            <span className="text-[10px] font-mono text-emerald-600 bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800 px-1.5 py-0.2 rounded font-semibold">
              {currentVotes.length > 0
                ? `${currentVotes.filter((v) => v.vote === 'APPROVE').length}/7 Approved`
                : 'All 7 Online'}
            </span>
          </div>

          <button
            type="button"
            onClick={() => setShowAgentRules((prev) => !prev)}
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-600 hover:text-indigo-800 dark:text-indigo-400 cursor-pointer"
          >
            {showAgentRules ? (
              <>Hide Rules <ChevronUp className="w-3 h-3" /></>
            ) : (
              <>View Rules & Criteria <ChevronDown className="w-3 h-3" /></>
            )}
          </button>
        </div>

        {/* Single-line Compact Chips for the 7 Agents */}
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-1.5 text-xs">
          {agentCards.map((ag) => {
            const voteInfo = currentVotes.find((v) => v.agent === ag.id);
            const isApprove = voteInfo?.vote === 'APPROVE';
            const Icon = ag.icon;

            return (
              <div
                key={ag.id}
                className="px-2 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 flex items-center justify-between gap-1 shadow-2xs"
                title={voteInfo?.rationale || ag.role}
              >
                <div className="flex items-center gap-1.5 min-w-0">
                  <Icon className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
                  <span className="font-semibold text-slate-800 dark:text-slate-200 text-[11px] truncate">
                    {ag.name.split(' ')[0]}
                  </span>
                </div>
                {voteInfo ? (
                  <span
                    className={`px-1.5 py-0.2 rounded text-[9px] font-bold shrink-0 ${
                      isApprove
                        ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                        : 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300'
                    }`}
                  >
                    {isApprove ? '✓' : `✗ ${voteInfo.violations}`}
                  </span>
                ) : (
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0" />
                )}
              </div>
            );
          })}
        </div>

        {/* Collapsible Detailed Agent Cards (only shown if user clicks "View Rules") */}
        {showAgentRules && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-2 pt-2 border-t border-slate-200 dark:border-slate-700">
            {agentCards.map((ag) => {
              const voteInfo = currentVotes.find((v) => v.agent === ag.id);
              const isApprove = voteInfo?.vote === 'APPROVE';
              const Icon = ag.icon;

              return (
                <div
                  key={ag.id}
                  className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-2.5 flex flex-col justify-between"
                >
                  <div>
                    <div className="flex items-center gap-1.5 mb-1 text-[11px] font-bold text-slate-900 dark:text-white">
                      <Icon className="w-3 h-3 text-indigo-600" />
                      <span className="truncate">{ag.name}</span>
                    </div>
                    <div className="space-y-0.5 mt-1.5">
                      {ag.rules.map((r, i) => (
                        <div key={i} className="text-[9px] text-slate-500 leading-tight">
                          • {r}
                        </div>
                      ))}
                    </div>
                  </div>
                  {voteInfo && (
                    <div className="mt-2 pt-1 border-t border-slate-100 dark:border-slate-800 text-[9px]">
                      <span className={voteInfo.violations > 0 ? 'text-red-600 font-bold' : 'text-emerald-600 font-bold'}>
                        {voteInfo.violations > 0 ? `${voteInfo.violations} violations` : 'Zero violations'}
                      </span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* LIVE WORKING TIMETABLE GRID SECTION */}
      <div className="rounded-3xl border border-indigo-200/80 dark:border-indigo-900/60 bg-gradient-to-b from-white via-slate-50/50 to-white dark:from-slate-900 dark:via-slate-950 dark:to-slate-900 p-5 sm:p-6 space-y-4 shadow-xl">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-slate-200 dark:border-slate-800 pb-4">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-2xl bg-gradient-to-br from-indigo-600 to-purple-600 text-white shadow-md shadow-indigo-500/20">
              <Grid className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-lg font-black text-slate-900 dark:text-white tracking-tight">
                  Interactive Timetable View
                </h3>
                <span className="text-[10px] font-black px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950/80 dark:text-emerald-300 font-mono flex items-center gap-1.5 border border-emerald-300 dark:border-emerald-800">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse"></span>
                  LIVE SCHEDULE • {mappedEntries.length} SLOTS
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Interactive schedule grid with merged lab blocks, room allocations, and teacher assignments.
              </p>
            </div>
          </div>

          {/* Section Picker & Quick Switcher for Grid View */}
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="text-xs font-black text-slate-700 dark:text-slate-300 uppercase tracking-wider">
              Select Section:
            </span>
            <select
              value={activePreviewSection}
              onChange={(e) => setActivePreviewSection(e.target.value)}
              className="px-3.5 py-1.5 rounded-xl border border-indigo-200 dark:border-indigo-800 bg-white dark:bg-slate-800 text-xs font-black text-indigo-950 dark:text-indigo-200 shadow-sm outline-none focus:ring-2 focus:ring-indigo-500 cursor-pointer"
            >
              {(availableSections.all_sections || []).map((sec) => (
                <option key={sec} value={sec}>
                  {sec}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Embedded Canonical High-Visibility TimetableGrid */}
        <TimetableGrid
          sectionName={activePreviewSection || 'II AIML A'}
          entries={mappedEntries}
          onSlotSwap={handleSlotSwap}
          onCellClick={handleCellClick}
          showDownloadBtn={true}
          hideHeader={true}
        />
      </div>

      {/* Synthesis Results & Negotiation Dialogue Feed */}
      {synthesisResult && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 pt-2">
          {/* Dialogue Log Feed */}
          <div className="lg:col-span-2 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2">
                <Send className="w-4 h-4 text-indigo-600" />
                Schedule Generation Activity Log
              </h3>
              <span className="text-xs font-mono text-slate-400">
                {synthesisResult.dialogue_history.length} logged events
              </span>
            </div>

            <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-950/40 p-4 max-h-96 overflow-y-auto space-y-2.5 font-mono text-xs">
              {synthesisResult.dialogue_history.map((d, i) => (
                <div
                  key={i}
                  className="p-3 rounded-xl bg-white dark:bg-slate-900 border border-slate-100 dark:border-slate-800 shadow-sm space-y-1"
                >
                  <div className="flex items-center justify-between text-[11px]">
                    <div className="flex items-center gap-1.5 font-bold">
                      <span className="text-indigo-600 dark:text-indigo-400">{d.from_agent}</span>
                      <ArrowRight className="w-3 h-3 text-slate-400" />
                      <span className="text-slate-700 dark:text-slate-300">{d.to_agent}</span>
                    </div>
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-500 font-semibold">
                      {d.message_type}
                    </span>
                  </div>
                  <p className="text-slate-700 dark:text-slate-200 font-sans text-xs leading-relaxed">{d.content}</p>
                </div>
              ))}
            </div>
          </div>

          {/* Synthesis Telemetry & Publish Gate */}
          <div className="space-y-4">
            <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-4 shadow-sm">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-bold text-slate-900 dark:text-white uppercase tracking-wider">
                  Verification Status
                </h4>
                <span
                  className={`px-2.5 py-1 rounded-full text-xs font-bold ${
                    synthesisResult.unanimous_consensus
                      ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300'
                      : 'bg-amber-50 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300'
                  }`}
                >
                  {synthesisResult.status}
                </span>
              </div>

              <div className="space-y-2 text-xs">
                <div className="flex justify-between p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800">
                  <span className="text-slate-500">All Checks Passed:</span>
                  <span className="font-bold text-slate-900 dark:text-white">
                    {synthesisResult.unanimous_consensus ? 'YES (All 7 Checks Passed)' : 'NEEDS REVIEW'}
                  </span>
                </div>
                <div className="flex justify-between p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800">
                  <span className="text-slate-500">Generation Time:</span>
                  <span className="font-bold text-indigo-600 dark:text-indigo-400 font-mono">
                    {synthesisResult.runtime_seconds}s
                  </span>
                </div>
                <div className="flex justify-between p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800">
                  <span className="text-slate-500">Total Timetable Slots:</span>
                  <span className="font-bold text-slate-900 dark:text-white font-mono">
                    {synthesisResult.total_slots}
                  </span>
                </div>
              </div>

              <button
                type="button"
                disabled={publishing}
                onClick={publishTimetable}
                className="w-full py-3 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs transition-all shadow-md shadow-emerald-600/20 flex items-center justify-center gap-2 cursor-pointer"
              >
                <Check className={`w-4 h-4 ${publishing ? 'animate-spin' : ''}`} />
                Save as Active Timetable
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Floating Toast Notification */}
      {toastMessage && (
        <div className="fixed bottom-6 right-6 z-50 bg-slate-900 text-white px-4 py-3 rounded-xl shadow-2xl border border-slate-700 flex items-center gap-3 animate-in slide-in-from-bottom-5 duration-300">
          <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
          <span className="text-xs font-semibold">{toastMessage}</span>
          <button onClick={() => setToastMessage(null)} className="text-slate-400 hover:text-white text-xs font-bold ml-1">
            ✕
          </button>
        </div>
      )}

      {/* Interactive Slot Editor Modal */}
      <SlotEditorModal
        isOpen={isSlotEditorOpen}
        onClose={() => {
          setIsSlotEditorOpen(false);
          setEditingSlot(null);
        }}
        slot={editingSlot}
        versionId={activeVersionId}
        sectionsList={availableSections.all_sections}
        roomList={roomList}
        subjectList={subjectList}
        facultyList={facultyList}
        onSaveSlot={handleSaveSlotModal}
        onDeleteSlot={handleDeleteSlotModal}
      />
    </div>
  );
}
