'use client';
import { authenticatedFetch, getAuthToken } from '@/lib/auth';

import { useState, useEffect, useMemo } from 'react';
import Link from 'next/link';
import { AdvancedDiagnostics, EntitySelect } from './StudioUI';
import { TimetableExport, TimetableReportPackage, TimetableResults } from './TimetableResults';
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
  Sparkles,
  ArrowRight,
  Sliders,
  HeartHandshake,
  Server,
  Layers,
  Grid,
  Search,
  Check,
  ChevronDown,
  ChevronUp,
  Info,
  Zap,
  Filter,
  CheckCircle,
  Wand2,
  Printer,
} from 'lucide-react';
import { getApiBaseUrl, getWsBaseUrl, timetableApi } from '@/lib/api';
import { sortVersionsByOrder, pickDefaultVersion } from '@/lib/versionSort';
import { getActiveVersion } from '@/lib/persistence';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';
import { SlotEditorModal } from '@/components/timetable/SlotEditorModal';
import type { TimetableSlot } from './drills/types';
import { Faculty, Room, Subject } from '@/lib/types';

export type AgentVoteInfo = {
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

export function MultiAgentSynthesisWorkspace({
  versionId,
  sessionId,
  initialDirective,
  onSynthesisComplete,
  onVersionChange,
  initialEntries,
}: {
  versionId?: number;
  sessionId?: number;
  initialDirective?: string;
  initialEntries?: TimetableSlot[];
  onVersionChange?: (versionId: number) => void;
  onSynthesisComplete?: (entries: any[]) => void;
}) {
  const [validatedDraft, setValidatedDraft] = useState<{fingerprint: string; votes: AgentVoteInfo[]; unanimous: boolean} | null>(null);
  const [presentation, setPresentation] = useState<'grid'|'list'>('grid');
  const [viewMode, setViewMode] = useState<'Class' | 'Faculty' | 'Room'>('Class');
  const [entity, setEntity] = useState('');
  const [isDraft, setIsDraft] = useState(false);
  const [reviewed, setReviewed] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [loading, setLoading] = useState(false);
  const [auditLoading, setAuditLoading] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [scope, setScope] = useState<string>('ALL');
  const [availableSections, setAvailableSections] = useState<{
    all_sections: string[];
    by_year: Record<string, string[]>;
  }>({ all_sections: [], by_year: {} });
  const [selectedSections, setSelectedSections] = useState<string[]>([]);
  const [sectionSearch, setSectionSearch] = useState<string>('');
  const [userDirective, setUserDirective] = useState<string>(initialDirective || '');
  const [activePreviewSection, setActivePreviewSection] = useState<string>('');
  const [showValidationDetails, setShowValidationDetails] = useState(false);
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [showLogFeed, setShowLogFeed] = useState<boolean>(false);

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
  const [synthesisProgress, setSynthesisProgress] = useState<string>('');

  const apiBase = getApiBaseUrl();

  useEffect(() => { if (versionId) setActiveVersionId(versionId); }, [versionId]);

  useEffect(() => {
    if (!sessionId) return;
    let socket: WebSocket | null = null;
    const token = getAuthToken();
    if (!token) return;
    try {
      socket = new WebSocket(`${getWsBaseUrl()}/api/v1/agent/stream/${sessionId}`, ['vfstr-auth', token]);
      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);
          if (message.type === 'SYNTHESIS_PROGRESS') {
            setSynthesisProgress(String(message.message || message.stage || 'Agents are coordinating…'));
          }
        } catch { /* Ignore unrelated or malformed stream events. */ }
      };
    } catch { /* The synthesis request still works if live progress is unavailable. */ }
    return () => socket?.close();
  }, [sessionId]);

  const filteredSections = useMemo(() => availableSections.all_sections.filter((section) =>
    section.toLowerCase().includes(sectionSearch.trim().toLowerCase())
  ), [availableSections.all_sections, sectionSearch]);

  // Load available versions on mount
  useEffect(() => {
    async function loadVersions() {
      try {
        const res = await authenticatedFetch(`${apiBase}/api/v1/timetable/versions`);
        if (res.ok) {
          const data = await res.json();
          if (Array.isArray(data) && data.length > 0) {
            const sorted = sortVersionsByOrder(data);
            setAvailableVersions(sorted);
            const saved = getActiveVersion('');
            const matched = saved ? sorted.find((v: any) => String(v.id) === String(saved)) : undefined;
            const active = matched || pickDefaultVersion(sorted) || sorted[0];
            if (!versionId || !sorted.some((v: any) => v.id === activeVersionId)) {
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
        const res = await authenticatedFetch(`${apiBase}/api/v1/agent/multi-agent/sections?version_id=${activeVersionId}`);
        if (res.ok) {
          const data = await res.json();
          setAvailableSections(data);
          if (data.all_sections?.length > 0) {
            setActivePreviewSection((prev) => prev && data.all_sections.includes(prev) ? prev : data.all_sections[0]);
          }
        }
      } catch {}
    }
    if (activeVersionId) {
      loadSections();
    }
  }, [activeVersionId, apiBase]);

  // Keep baseline requests independent of draft validation, and ignore stale version responses.
  useEffect(() => {
    if (!activeVersionId) return;
    const controller = new AbortController();
    setAuditLoading(true); setAuditData(null); setValidatedDraft(null); setSynthesisResult(null);
    setIsDraft(false); setDirty(false); setReviewed(false); setPreviewEntries([]);
    Promise.all([
      authenticatedFetch(`${apiBase}/api/v1/timetable?version_id=${activeVersionId}&section_name=ALL`, {signal:controller.signal}),
      authenticatedFetch(`${apiBase}/api/v1/agent/multi-agent/audit?version_id=${activeVersionId}`, {signal:controller.signal}),
    ]).then(async ([timetable, audit]) => {
      if (!timetable.ok || !audit.ok) throw new Error('Could not load this timetable and its validation. Select a version or retry.');
      const [data, report] = await Promise.all([timetable.json(), audit.json()]);
      if (!controller.signal.aborted) {setPreviewEntries(initialEntries?.length ? initialEntries : data.entries || []);setIsDraft(Boolean(initialEntries?.length));setAuditData(report);}
    }).catch(error => {if (!controller.signal.aborted) setError(error instanceof Error ? error.message : 'Could not load timetable.');}).finally(() => {if (!controller.signal.aborted) setAuditLoading(false);});
    return () => controller.abort();
  }, [activeVersionId, apiBase, initialEntries]);

  const runAudit = async (verId?: number) => {
    const targetVer = verId || activeVersionId;
    if (!targetVer) return;
    setAuditLoading(true);
    setShowValidationDetails(true);
    setError(null);
    try {
      const scopeParam = scope ? `&scope=${encodeURIComponent(scope)}` : '';
      const fingerprint = JSON.stringify(previewEntries);
      const res = await authenticatedFetch(`${apiBase}/api/v1/agent/multi-agent/audit?version_id=${targetVer}${scopeParam}`, isDraft ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({entries:previewEntries})} : undefined);
      if (!res.ok) throw new Error('Multi-Agent audit failed');
      const data = await res.json();
      if (isDraft) { setValidatedDraft({fingerprint, votes:data.votes, unanimous:data.unanimous}); setReviewed(false); }
      else setAuditData(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Audit error');
    } finally {
      setAuditLoading(false);
    }
  };

  const runSynthesis = async (overrideDirective?: string) => {
    setLoading(true);
    setError(null);
    setSynthesisProgress('Starting agent review…');
    setPublishSuccess(null);
    const directiveToSend = overrideDirective ?? userDirective;
    try {
      const res = await authenticatedFetch(`${apiBase}/api/v1/agent/multi-agent/synthesize`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          version_id: activeVersionId,
          source_version_id: activeVersionId,
          session_id: sessionId,
          max_rounds: rounds,
          scope,
          target_sections: scope === 'CUSTOM' ? selectedSections : [],
          user_directive: directiveToSend || undefined,
        }),
      });
      if (!res.ok) {
        const payload = await res.json().catch(() => ({}));
        const detail = payload.detail;
        throw new Error(typeof detail === 'string' ? detail : detail?.message || 'Collaborative multi-agent synthesis failed');
      }
      const data = await res.json();
      setSynthesisResult(data);
      setSynthesisProgress(data.summary || 'Synthesis complete.');
      setIsDraft(true); setDirty(false); setReviewed(false);
      if (data.entries && data.entries.length > 0) {
        setPreviewEntries(data.entries);
        if (onSynthesisComplete) {
          onSynthesisComplete(data.entries);
        }
      }
      setToastMessage('Schedule synthesis completed across all 7 agents!');
      setTimeout(() => setToastMessage(null), 4000);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Synthesis error');
      setSynthesisProgress('');
    } finally {
      setLoading(false);
    }
  };

  const publishTimetable = async () => {
    if (!previewEntries.length || !isDraft || !reviewed || !draftIsValid) return;
    setPublishing(true);
    setError(null);
    try {
      const res = await authenticatedFetch(`${apiBase}/api/v1/agent/multi-agent/publish`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          version_label: `MULTI-AGENT-V${Math.floor(Date.now() / 1000).toString().slice(-4)}`,
          source_version_id: activeVersionId,
          session_id: sessionId,
          entries: previewEntries,
        }),
      });
      if (!res.ok) {
        const payload = await res.json().catch(() => ({}));
        const detail = payload.detail;
        throw new Error(typeof detail === 'string' ? detail : detail?.message || 'Publishing multi-agent timetable failed');
      }
      const data = await res.json();
      setPublishSuccess({
        text: `Successfully published as Master Version #${data.version_id} (${data.version_label || 'V-AUTO'})!`,
        versionId: data.version_id,
      });
      setIsDraft(false); setReviewed(false);
      setActiveVersionId(data.version_id);
      onVersionChange?.(data.version_id);
      runAudit(data.version_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Publish error');
    } finally {
      setPublishing(false);
    }
  };

  function str(val: any): string {
    return val ? String(val).trim() : '';
  }

  // Filter and map preview entries for the active section grid
  const mappedEntries = useMemo((): SlotEntry[] => {

    const validTypes = new Set(['L', 'P', 'T', 'LIBRARY', 'IDP', 'MINORS_HONORS', 'SL_EL', 'OE', 'CRT', 'QALR', 'BREAK', 'LUNCH', 'COUNSELLING']);
    return previewEntries
      .filter((e) => {
        const sec = str(e.section || e.sectionName).toUpperCase();
        if (viewMode === 'Class') return sec === activePreviewSection.toUpperCase();
        if (viewMode === 'Room') return str(e.room || e.roomCode) === entity;
        const names = Array.isArray(e.facultyNames) ? e.facultyNames : Array.isArray(e.faculty) ? e.faculty : [e.faculty || e.facultyName];
        return names.some((name: unknown) => str(name) === entity);
      })
      .map((e, idx) => {
        const subj = str(e.subjectCode || e.subject_code || e.subject);
        const rawType = str(e.entry_type || e.type || e.subjectType || (subj.includes('(P)') ? 'P' : 'L')).toUpperCase();
        const stype = validTypes.has(rawType) ? rawType : 'L';
        const d = str(e.day).toUpperCase();
        const validDays = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'] as const;
        const safeDay = (validDays.includes(d as any) ? d : 'MON') as SlotEntry['day'];
        return {
          id: String(e.id || `${safeDay}_${e.period}_${idx}`),
          day: safeDay,
          period: Number(e.period || 1),
          subjectCode: subj,
          subjectName: str(e.subjectName || e.subject_name || e.subject),
          roomCode: str(e.room || e.roomCode),
          facultyName: str(e.faculty || e.facultyName),
          facultyNames: Array.isArray(e.facultyNames) ? e.facultyNames : Array.isArray(e.faculty) ? e.faculty : (e.faculty ? [str(e.faculty)] : []),
          sectionName: str(e.section || e.sectionName || activePreviewSection),
          subjectType: stype as SlotEntry['subjectType'],
          spanPeriods: Number(e.spanPeriods || e.span_periods || 1),
          hasClash: Boolean(e.hasClash),
          clashReason: e.clashReason || '',
        };
      });
  }, [activePreviewSection, previewEntries, viewMode, entity]);

  // Interactive Grid Editing Handlers
  const handleCellClick = (slot: SlotEntry) => {
    setEditingSlot(slot);
    setIsSlotEditorOpen(true);
  };

  const handleSaveSlotModal = (updatedData: any) => {
    setIsDraft(true); setDirty(true); setReviewed(false);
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

    setToastMessage(`Updated slot for ${updatedData.section_name || activePreviewSection}`);
    setTimeout(() => setToastMessage(null), 4000);
    setIsSlotEditorOpen(false);
    setEditingSlot(null);
  };

  const handleDeleteSlotModal = (entryId: string) => {
    setIsDraft(true); setDirty(true); setReviewed(false);
    setPreviewEntries((prev) => prev.filter((e) => String(e.id) !== String(entryId)));
    setToastMessage('Slot removed from schedule preview.');
    setTimeout(() => setToastMessage(null), 4000);
    setIsSlotEditorOpen(false);
    setEditingSlot(null);
  };

  const handleSlotSwap = (draggedEntryId: string, targetDay: string, targetPeriod: number) => {
    setIsDraft(true); setDirty(true); setReviewed(false);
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

  // 7 Canonical Specialized Agents Configuration
  const agentCards = [
    {
      id: 'SectionCurriculumAgent',
      name: 'Curriculum & Hours',
      role: 'Section quotas & credits',
      ruleCode: 'HC-12 / HC-14',
      rulesSummary: 'Yr 2: 36h, Yr 3: 45h, Yr 4: 39h/wk. Wed/Thu Minors.',
      icon: BookOpen,
      hasVeto: true,
      color: 'blue',
      accentBg: 'bg-blue-50 dark:bg-blue-950/40',
      accentText: 'text-blue-700 dark:text-blue-300',
      accentBorder: 'border-blue-200 dark:border-blue-800',
    },
    {
      id: 'FacultyWorkloadAgent',
      name: 'Faculty Workload',
      role: 'AICTE rank caps & fatigue',
      ruleCode: 'HC-02 / SC-01',
      rulesSummary: '14-16h weekly caps, max 5h daily, zero double-booking.',
      icon: Users,
      hasVeto: true,
      color: 'amber',
      accentBg: 'bg-amber-50 dark:bg-amber-950/40',
      accentText: 'text-amber-700 dark:text-amber-300',
      accentBorder: 'border-amber-200 dark:border-amber-800',
    },
    {
      id: 'VenueBlockAgent',
      name: 'Rooms & GPU Labs',
      role: 'Venues, capacity & transit',
      ruleCode: 'HC-01 / HC-05',
      rulesSummary: 'Zero room clashes, GPU labs for AI, seating capacity.',
      icon: Building2,
      hasVeto: true,
      color: 'purple',
      accentBg: 'bg-purple-50 dark:bg-purple-950/40',
      accentText: 'text-purple-700 dark:text-purple-300',
      accentBorder: 'border-purple-200 dark:border-purple-800',
    },
    {
      id: 'TemporalFlowAgent',
      name: 'Daily Schedule Pacing',
      role: 'Breaks & class rhythm',
      ruleCode: 'HC-07 / HC-08',
      rulesSummary: '12:40 lunch protected, 09:55 morning break, 2-3h labs.',
      icon: Clock,
      hasVeto: false,
      color: 'rose',
      accentBg: 'bg-rose-50 dark:bg-rose-950/40',
      accentText: 'text-rose-700 dark:text-rose-300',
      accentBorder: 'border-rose-200 dark:border-rose-800',
    },
    {
      id: 'StudentWelfareAgent',
      name: 'Student Welfare',
      role: 'Fatigue & zero gaps',
      ruleCode: 'SC-11 / Fatigue',
      rulesSummary: 'Max 7 classes/day, zero Swiss-cheese gaps, lunch spacing.',
      icon: HeartHandshake,
      hasVeto: false,
      color: 'emerald',
      accentBg: 'bg-emerald-50 dark:bg-emerald-950/40',
      accentText: 'text-emerald-700 dark:text-emerald-300',
      accentBorder: 'border-emerald-200 dark:border-emerald-800',
    },
    {
      id: 'LabTechInfraAgent',
      name: 'Lab Tech & Systems',
      role: 'Hardware & maintenance',
      ruleCode: 'SC-06 / Infra',
      rulesSummary: 'Saturday P7-P8 GPU maintenance rest, turnaround buffers.',
      icon: Server,
      hasVeto: false,
      color: 'cyan',
      accentBg: 'bg-cyan-50 dark:bg-cyan-950/40',
      accentText: 'text-cyan-700 dark:text-cyan-300',
      accentBorder: 'border-cyan-200 dark:border-cyan-800',
    },
    {
      id: 'ValidatorAgent',
      name: 'Zero-Clash Gatekeeper',
      role: 'Mathematical clash gate',
      ruleCode: 'HC-01..03 (0 Clashes)',
      rulesSummary: '1,000 slots evaluated: exactly 0 room or teacher overlaps.',
      icon: ShieldCheck,
      hasVeto: true,
      color: 'indigo',
      accentBg: 'bg-indigo-50 dark:bg-indigo-950/40',
      accentText: 'text-indigo-700 dark:text-indigo-300',
      accentBorder: 'border-indigo-200 dark:border-indigo-800',
    },
  ];

  // Active votes source
  const draftIsValid = Boolean(validatedDraft?.unanimous && validatedDraft.fingerprint === JSON.stringify(previewEntries));
  const currentVotes = useMemo(() => isDraft ? (validatedDraft?.fingerprint === JSON.stringify(previewEntries) ? validatedDraft.votes : synthesisResult?.votes || []) : auditData?.votes || [], [isDraft, validatedDraft, previewEntries, synthesisResult, auditData]);
  const votesByAgent = useMemo(() => {
    const map: Record<string, AgentVoteInfo> = {};
    for (const v of currentVotes) {
      map[v.agent] = v;
    }
    return map;
  }, [currentVotes]);

  const totalViolations = useMemo(() => {
    return currentVotes.reduce((sum, v) => sum + (v.violations || 0), 0);
  }, [currentVotes]);

  const isUnanimous = currentVotes.length === 7 && currentVotes.every((v) => v.vote === 'APPROVE');
  const activeAgentInfo = selectedAgentId ? agentCards.find((a) => a.id === selectedAgentId) : null;
  const activeAgentVote = selectedAgentId ? votesByAgent[selectedAgentId] : null;

  return (
    <div className="space-y-3 font-sans">
      {/* ── Error Banner ── */}
      {error && (
        <div className="p-3.5 rounded-2xl bg-red-50 dark:bg-red-950/50 border border-red-200 dark:border-red-900 text-xs font-semibold text-red-700 dark:text-red-300 flex items-center justify-between shadow-2xs">
          <span>{error}</span>
          <button onClick={() => setError(null)} className="text-red-500 hover:text-red-700 font-bold ml-2">
            ✕
          </button>
        </div>
      )}

      {/* ── Success Banner ── */}
      {publishSuccess && (
        <div className="p-4 rounded-2xl bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800 text-xs font-bold text-emerald-800 dark:text-emerald-200 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-2xs">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0" />
            <span>{publishSuccess.text}</span>
          </div>
          <Link
            href={`/schedule?version_id=${publishSuccess.versionId}`}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-emerald-600 text-white font-bold text-xs hover:bg-emerald-700 transition-colors shrink-0"
          >
            Open in Schedule Workbench &rarr;
          </Link>
        </div>
      )}

      <div className="bg-card border border-border rounded-2xl p-3 sm:p-4 shadow-sm space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-border">
          <div>
            <h2 className="text-base sm:text-lg font-black text-foreground tracking-tight flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-primary" />
              Timetable Builder
            </h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              Your weekly schedule, with protected breaks and academic rules.
            </p>
          </div>
          <span
            className={`text-[11px] font-extrabold uppercase tracking-wider px-3 py-1 rounded-full border ${
              publishSuccess
                ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30'
                : isDraft
                ? 'bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/30'
                : 'bg-primary/10 text-primary border-primary/20'
            }`}
          >
            {publishSuccess ? 'Published' : isDraft ? 'Draft · Review required' : 'Source version'}
          </span>
        </div>

        <div className="flex flex-wrap items-end gap-2 p-2.5 bg-muted/30 rounded-2xl border border-border">
          <div className="flex flex-col gap-1">
            <span className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">View Mode</span>
            <div className="flex items-center gap-1 p-1 bg-card rounded-xl border border-border shadow-2xs">
              {(['Class', 'Faculty', 'Room'] as const).map((mode) => (
                <button
                  type="button"
                  key={mode}
                  aria-pressed={viewMode === mode}
                  onClick={() => {
                    setViewMode(mode);
                    setEntity('');
                  }}
                  className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                    viewMode === mode
                      ? 'bg-primary text-primary-foreground shadow-xs font-black'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  {mode}
                </button>
              ))}
            </div>
          </div>

          {viewMode === 'Class' ? (
            <EntitySelect
              label="Section / class"
              compact
              value={activePreviewSection}
              onChange={setActivePreviewSection}
              options={availableSections.all_sections.map((section) => ({ value: section, label: section }))}
            />
          ) : (
            <EntitySelect
              label={viewMode}
              compact
              value={entity}
              onChange={setEntity}
              options={[
                { value: '', label: `Select a ${viewMode.toLowerCase()}` },
                ...Array.from(
                  new Set(
                    previewEntries.flatMap((entry) =>
                      viewMode === 'Room'
                        ? [str(entry.room || entry.roomCode)]
                        : Array.isArray(entry.facultyNames)
                        ? entry.facultyNames
                        : Array.isArray(entry.faculty)
                        ? entry.faculty
                        : [str(entry.faculty || entry.facultyName)]
                    )
                  )
                )
                  .filter(Boolean)
                  .sort()
                  .map((name) => ({ value: str(name), label: str(name) })),
              ]}
            />
          )}

          <EntitySelect
            label="Version history"
            compact
            value={String(activeVersionId)}
            onChange={(value) => {
              if (!isDraft || window.confirm('Discard this draft and inspect the selected version?')) {
                setActiveVersionId(Number(value));
                onVersionChange?.(Number(value));
              }
            }}
            options={availableVersions.map((version) => ({
              value: String(version.id),
              label: `${version.version_label || `V${version.id}`}${version.is_active ? ' · Active' : ''}`,
            }))}
          />

          <div className="flex items-center gap-1.5 ml-auto">
            <button
              disabled={auditLoading || loading || !activeVersionId}
              onClick={() => runAudit()}
              className="px-3 py-1.5 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50"
            >
              <ShieldCheck className="w-4 h-4 text-primary" />
              <span>{auditLoading ? 'Validating…' : isDraft ? 'Validate draft' : 'Validate source'}</span>
            </button>
            <button
              disabled={!activeVersionId || loading || auditLoading || (scope === 'CUSTOM' && selectedSections.length === 0)}
              onClick={() => {
                if (!dirty || window.confirm('Generate from the saved source version and replace local edits?'))
                  runSynthesis();
              }}
              className="px-3.5 py-1.5 rounded-xl bg-gradient-to-r from-primary to-indigo-600 hover:from-primary-hover hover:to-indigo-700 text-white text-xs font-extrabold shadow-md shadow-primary/20 transition-all flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <Wand2 className="w-4 h-4" />
              <span>{loading ? 'Generating draft…' : isDraft ? 'Auto-repair from source' : 'Generate timetable'}</span>
            </button>
          </div>
        </div>

        <AdvancedDiagnostics title="Generation preferences" compact>
          <div className="flex flex-wrap items-end gap-3">
            <EntitySelect
              label="Cohort scope"
              compact
              value={scope}
              onChange={setScope}
              options={[
                { value: 'ALL', label: 'All sections' },
                { value: 'II_YEAR', label: '2nd year' },
                { value: 'III_YEAR', label: '3rd year' },
                { value: 'IV_YEAR', label: '4th year' },
                { value: 'CUSTOM', label: 'Choose sections…' },
              ]}
            />
            <label className="flex flex-col gap-1 min-w-[120px]">
              <span className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">Negotiation rounds</span>
              <select
                aria-label="Negotiation rounds"
                value={rounds}
                onChange={(event) => setRounds(Number(event.target.value))}
                className="bg-card border border-border text-foreground rounded-xl h-9 px-2.5 text-xs font-semibold"
              >
                {[1, 2, 3, 4, 5].map((count) => <option key={count} value={count}>{count} {count === 1 ? 'round' : 'rounds'}</option>)}
              </select>
            </label>
            <div className="flex flex-col gap-1 flex-1 min-w-[240px]">
              <label className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
                Operator note (run history only)
              </label>
              <input
                value={userDirective}
                onChange={(event) => setUserDirective(event.target.value)}
                placeholder="Optional context for the run record"
                className="bg-card border border-border text-foreground rounded-xl min-h-9 px-2.5 py-1 text-xs font-semibold shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
              />
            </div>
          </div>
          {scope === 'CUSTOM' && (
            <div className="mt-3 rounded-xl border border-border bg-card p-3">
              <label className="block text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground" htmlFor="custom-section-search">
                Sections to include
              </label>
              <input
                id="custom-section-search"
                type="search"
                value={sectionSearch}
                onChange={(event) => setSectionSearch(event.target.value)}
                placeholder="Filter sections"
                className="mt-2 w-full max-w-sm bg-background border border-border text-foreground rounded-lg h-9 px-3 text-xs"
              />
              <div className="mt-2 grid max-h-36 grid-cols-2 gap-x-4 gap-y-1 overflow-y-auto sm:grid-cols-3 lg:grid-cols-4">
                {filteredSections.map((section) => (
                  <label key={section} className="flex items-center gap-2 py-1 text-xs font-semibold text-foreground">
                    <input
                      type="checkbox"
                      checked={selectedSections.includes(section)}
                      onChange={(event) => setSelectedSections((current) => event.target.checked
                        ? [...current, section]
                        : current.filter((item) => item !== section))}
                    />
                    {section}
                  </label>
                ))}
                {filteredSections.length === 0 && <span className="text-xs text-muted-foreground">No matching sections.</span>}
              </div>
              <p className="mt-2 text-[11px] text-muted-foreground">{selectedSections.length} selected</p>
            </div>
          )}
          {loading && synthesisProgress && <p role="status" className="mt-2 text-xs font-semibold text-primary">{synthesisProgress}</p>}
          {dirty && (
            <p className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-800 dark:text-amber-200 text-xs font-semibold mt-2">
              Validate your local edits before review and publication. Auto-repair generates a new candidate from the saved source version.
            </p>
          )}
        </AdvancedDiagnostics>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-border">
          <div className="flex items-center gap-1 p-1 bg-muted rounded-xl border border-border">
            <button
              aria-pressed={presentation === 'grid'}
              onClick={() => setPresentation('grid')}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                presentation === 'grid'
                  ? 'bg-card text-foreground shadow-2xs font-black'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              Weekly timetable
            </button>
            <button
              aria-pressed={presentation === 'list'}
              onClick={() => setPresentation('list')}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                presentation === 'list'
                  ? 'bg-card text-foreground shadow-2xs font-black'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              Assignment list
            </button>
          </div>

          <div className="flex items-center gap-1.5">
            <TimetableExport entries={previewEntries} label="Export all sections CSV" />
            <TimetableReportPackage entries={previewEntries} />
          </div>
        </div>

        {presentation === 'grid' ? (
          <TimetableGrid
            sectionName={viewMode === 'Class' ? activePreviewSection : entity || `Select a ${viewMode.toLowerCase()}`}
            entries={mappedEntries}
            mode={viewMode === 'Class' ? 'section' : viewMode === 'Faculty' ? 'faculty' : 'room'}
            onSlotSwap={handleSlotSwap}
            onCellClick={handleCellClick}
            subjectList={subjectList}
            hideHeader={true}
            responsiveDayView={true}
            hideRoster={viewMode !== 'Class'}
          />
        ) : (
          <TimetableResults
            entries={previewEntries.filter((entry) =>
              viewMode === 'Class'
                ? entry.section === activePreviewSection
                : viewMode === 'Room'
                ? str(entry.room || entry.roomCode) === entity
                : (Array.isArray(entry.facultyNames)
                    ? entry.facultyNames
                    : Array.isArray(entry.faculty)
                    ? entry.faculty
                    : [str(entry.faculty)]
                  ).includes(entity)
            )}
          />
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-border">
          <button
            onClick={() => window.print()}
            className="px-3.5 py-2 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer"
          >
            <Printer className="w-3.5 h-3.5" />
            <span>Print timetable / Save PDF</span>
          </button>
          <button
            aria-expanded={showValidationDetails}
            onClick={() => setShowValidationDetails((previous) => !previous)}
            className="px-3.5 py-2 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer ml-auto"
          >
            <Zap className="w-3.5 h-3.5 text-primary" />
            <span>{showValidationDetails ? 'Hide Validation details' : 'Validation details'}</span>
            <ChevronDown
              className={`w-3.5 h-3.5 text-muted-foreground transition-transform duration-200 ${
                showValidationDetails ? 'rotate-180' : ''
              }`}
            />
          </button>
        </div>

        {isDraft && (
          <div className="p-4 rounded-2xl bg-amber-500/10 border border-amber-500/30 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <strong className="text-xs font-black text-amber-900 dark:text-amber-100 block">
                Review draft before publishing
              </strong>
              <p className="text-xs text-amber-800 dark:text-amber-200 mt-0.5">
                {!draftIsValid
                  ? 'Validate this draft and resolve any findings before publication.'
                  : draftIsValid
                  ? 'All agents approved this generated candidate. Inspect the weekly timetable before publishing.'
                  : 'This draft has unresolved findings. Repair and validate before publication.'}
              </p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <button
                disabled={!draftIsValid || auditLoading}
                onClick={() => setReviewed(true)}
                className="px-3.5 py-2 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all cursor-pointer disabled:opacity-50"
              >
                {reviewed ? 'Draft reviewed' : 'Mark draft reviewed'}
              </button>
              <button
                disabled={!reviewed || !draftIsValid || publishing}
                onClick={() => {
                  if (window.confirm('Publish this reviewed draft as a new timetable version?')) publishTimetable();
                }}
                className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-extrabold shadow-sm transition-all cursor-pointer disabled:opacity-50 flex items-center gap-1.5"
              >
                <CheckCircle className="w-4 h-4" />
                <span>{publishing ? 'Publishing…' : 'Publish timetable'}</span>
              </button>
            </div>
          </div>
        )}
      </div>

      {/* ══════════════════════════════════════════════════════════════════
          2. THE 7 AGENT CARDS GRID (Prominent, High Craft, Click to Inspect)
      ══════════════════════════════════════════════════════════════════ */}
      {showValidationDetails && <section className="studio-panel" aria-label="Validation details">
        <div className="flex items-center justify-between pb-3">
          <div className="flex items-center gap-2">
            <Zap className="w-4 h-4 text-indigo-600" />
            <h3 className="text-sm font-bold text-slate-900 dark:text-white">
              Domain Agent Consensus Board (7 Agents)
            </h3>
          </div>
          <span className="text-[11px] text-slate-500">
            Click any agent card to inspect its exact findings &amp; rule metrics
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-7 gap-3">
          {agentCards.map((agent) => {
            const Icon = agent.icon;
            const vote = votesByAgent[agent.id];
            const isApproved = vote?.vote === 'APPROVE';
            const isRejected = vote?.vote === 'REJECT';
            const violationCount = vote?.violations || 0;
            const isSelected = selectedAgentId === agent.id;

            return (
              <button
                type="button"
                aria-expanded={isSelected}
                key={agent.id}
                onClick={() => setSelectedAgentId(isSelected ? null : agent.id)}
                className={`p-3.5 rounded-2xl border transition-all cursor-pointer flex flex-col justify-between gap-3 text-left ${
                  isSelected
                    ? 'ring-2 ring-indigo-500 bg-white dark:bg-slate-900 shadow-md border-indigo-400'
                    : 'bg-white dark:bg-slate-900 hover:border-slate-300 dark:hover:border-slate-700 shadow-2xs border-slate-200/80 dark:border-slate-800'
                }`}
              >
                {/* Agent Icon & Veto Badge */}
                <div className="flex items-start justify-between">
                  <div className={`p-2 rounded-xl ${agent.accentBg} ${agent.accentText} border ${agent.accentBorder}`}>
                    <Icon className="w-4 h-4" />
                  </div>
                  {agent.hasVeto ? (
                    <span className="text-[9px] font-extrabold uppercase tracking-wider px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400">
                      Veto Gate
                    </span>
                  ) : (
                    <span className="text-[9px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-500">
                      Advisory
                    </span>
                  )}
                </div>

                {/* Agent Name & Description */}
                <div>
                  <h4 className="font-bold text-xs text-slate-900 dark:text-white leading-tight">
                    {agent.name}
                  </h4>
                  <p className="text-[10.5px] text-slate-500 dark:text-slate-400 mt-0.5 line-clamp-1">
                    {agent.role}
                  </p>
                </div>

                {/* Status Chip */}
                <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between">
                  <span className="text-[10px] font-mono text-slate-400">{agent.ruleCode}</span>
                  {auditLoading ? (
                    <span className="text-[10px] text-slate-400 animate-pulse font-medium">Checking...</span>
                  ) : isApproved ? (
                    <span className="inline-flex items-center gap-1 text-[10px] font-bold text-emerald-600 dark:text-emerald-400">
                      <CheckCircle2 className="w-3 h-3" />
                      Approved
                    </span>
                  ) : isRejected ? (
                    <span className="inline-flex items-center gap-1 text-[10px] font-bold text-rose-600 dark:text-rose-400">
                      <AlertTriangle className="w-3 h-3" />
                      {violationCount} Issue{violationCount !== 1 ? 's' : ''}
                    </span>
                  ) : (
                    <span className="text-[10px] font-medium text-slate-400">Ready</span>
                  )}
                </div>
              </button>
            );
          })}
        </div>

        {/* Agent Detail Drawer (Opens when an agent card is clicked) */}
        {activeAgentInfo && (
          <div className="mt-3 p-4 rounded-2xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 animate-in fade-in-50 duration-200 space-y-2">
            <div className="flex items-center justify-between border-b border-slate-200/80 dark:border-slate-700/80 pb-2">
              <div className="flex items-center gap-2">
                <activeAgentInfo.icon className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
                <h4 className="font-bold text-xs text-slate-900 dark:text-white">
                  {activeAgentInfo.name} &bull; Detailed Verdict
                </h4>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-200 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                  Rule {activeAgentInfo.ruleCode}
                </span>
              </div>
              <button
                type="button"
                onClick={() => setSelectedAgentId(null)}
                className="text-xs text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 font-bold px-2 py-0.5 rounded cursor-pointer"
              >
                Close ✕
              </button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs pt-1">
              <div className="md:col-span-2 space-y-1">
                <span className="font-bold text-slate-700 dark:text-slate-300">Agent Rationale:</span>
                <p className="text-slate-600 dark:text-slate-300 leading-relaxed bg-white dark:bg-slate-900 p-3 rounded-xl border border-slate-200/60 dark:border-slate-800">
                  {activeAgentVote?.rationale || `${activeAgentInfo.name} checks: ${activeAgentInfo.rulesSummary}`}
                </p>
              </div>

              <div className="space-y-1">
                <span className="font-bold text-slate-700 dark:text-slate-300">Rules Governed:</span>
                <div className="p-3 rounded-xl bg-white dark:bg-slate-900 border border-slate-200/60 dark:border-slate-800 space-y-1 text-[11px]">
                  <p className="text-slate-600 dark:text-slate-400">{activeAgentInfo.rulesSummary}</p>
                  <div className="pt-2 flex items-center justify-between text-slate-500">
                    <span>Veto Authority:</span>
                    <span className="font-bold text-slate-800 dark:text-slate-200">
                      {activeAgentInfo.hasVeto ? 'YES (Hard Constraint)' : 'NO (Soft Recommendation)'}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </section>}

      {/* ══════════════════════════════════════════════════════════════════
          4. COLLAPSIBLE ACTIVITY & DIALOGUE LOG (Tucked Away, 0 Clutter)
      ══════════════════════════════════════════════════════════════════ */}
      {synthesisResult && synthesisResult.dialogue_history?.length > 0 && (
        <div className="rounded-2xl border border-slate-200/80 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3">
          <button
            type="button"
            onClick={() => setShowLogFeed((prev) => !prev)}
            className="w-full flex items-center justify-between text-xs font-bold text-slate-700 dark:text-slate-300 cursor-pointer"
          >
            <div className="flex items-center gap-2">
              <Info className="w-4 h-4 text-indigo-600" />
              <span>Multi-Agent Negotiation History ({synthesisResult.dialogue_history.length} Events)</span>
            </div>
            <div className="flex items-center gap-1 text-slate-400 text-[11px]">
              <span>{showLogFeed ? 'Hide Log' : 'Show Details'}</span>
              {showLogFeed ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </div>
          </button>

          {showLogFeed && (
            <div className="max-h-72 overflow-y-auto space-y-2 pt-2 border-t border-slate-100 dark:border-slate-800 font-mono text-[11px]">
              {synthesisResult.dialogue_history.map((d, i) => (
                <div
                  key={i}
                  className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-100 dark:border-slate-800 space-y-0.5"
                >
                  <div className="flex items-center justify-between text-[10px]">
                    <span className="font-bold text-indigo-600 dark:text-indigo-400">
                      {d.from_agent} &rarr; {d.to_agent}
                    </span>
                    <span className="px-1.5 py-0.2 rounded bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300">
                      {d.message_type}
                    </span>
                  </div>
                  <p className="text-slate-700 dark:text-slate-200 font-sans text-xs">{d.content}</p>
                </div>
              ))}
            </div>
          )}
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
        cohortAllSlots={previewEntries}
        onSaveSlot={handleSaveSlotModal}
        onDeleteSlot={handleDeleteSlotModal}
      />
    </div>
  );
}
