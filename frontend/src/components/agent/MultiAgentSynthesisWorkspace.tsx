'use client';
import { authenticatedFetch, getAuthToken } from '@/lib/auth';

import { useState, useEffect, useMemo, useRef } from 'react';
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
  AlertTriangle,
  Sparkles,
  HeartHandshake,
  Server,
  ChevronDown,
  ChevronUp,
  Info,
  Zap,
  CheckCircle,
  Wand2,
  Printer,
} from 'lucide-react';
import { getApiBaseUrl, getWsBaseUrl, timetableApi } from '@/lib/api';
import { sortVersionsByOrder, pickDefaultVersion } from '@/lib/versionSort';
import { getActiveVersion, getSavedEnum, getSavedPositiveInt, getSavedState, saveState } from '@/lib/persistence';
import { periodConfigsFromHistoricalSnapshot, type PeriodCalendarSnapshot } from '@/lib/historicalCalendar';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';
import { SlotEditorModal } from '@/components/timetable/SlotEditorModal';
import type { TimetableSlot } from './drills/types';
import { Faculty, Room, Section, Subject } from '@/lib/types';
import { referenceRecords } from './referenceRecords';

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
  const [builderPrefsReady, setBuilderPrefsReady] = useState(false);
  const agentDetailRef = useRef<HTMLDivElement>(null);
  const validationSectionRef = useRef<HTMLElement>(null);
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
  const [slotEditorSections, setSlotEditorSections] = useState<Array<Section & { shift_code?: string }>>([]);
  const [slotEditorCalendar, setSlotEditorCalendar] = useState<{
    state: 'loading' | 'verified' | 'unavailable';
    academicYearId?: number;
    snapshot?: PeriodCalendarSnapshot;
  }>({ state: 'loading' });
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

  useEffect(() => {
    setPresentation(getSavedEnum<'grid' | 'list'>('vfstr_builder_presentation', ['grid', 'list'] as const, 'grid'));
    setViewMode(getSavedEnum<'Class' | 'Faculty' | 'Room'>('vfstr_builder_view_mode', ['Class', 'Faculty', 'Room'] as const, 'Class'));
    setScope(getSavedEnum('vfstr_builder_scope', ['ALL', 'II_YEAR', 'III_YEAR', 'IV_YEAR', 'CUSTOM'] as const, 'ALL'));
    const savedSec = getSavedState('vfstr_builder_section', undefined, '');
    if (savedSec) setActivePreviewSection(savedSec);
    const savedEntity = getSavedState('vfstr_builder_entity', undefined, '');
    if (savedEntity) setEntity(savedEntity);
    const savedRounds = getSavedPositiveInt('vfstr_builder_rounds');
    if (savedRounds && savedRounds >= 1 && savedRounds <= 5) setRounds(savedRounds);
    setBuilderPrefsReady(true);
  }, []);

  useEffect(() => {
    if (!builderPrefsReady) return;
    saveState('vfstr_builder_presentation', presentation);
    saveState('vfstr_builder_view_mode', viewMode);
    saveState('vfstr_builder_scope', scope);
    saveState('vfstr_builder_rounds', rounds);
    if (activePreviewSection) saveState('vfstr_builder_section', activePreviewSection);
    if (entity) saveState('vfstr_builder_entity', entity);
  }, [builderPrefsReady, presentation, viewMode, scope, rounds, activePreviewSection, entity]);
  const [publishSuccess, setPublishSuccess] = useState<{ text: string; versionId: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dataLoadErrors, setDataLoadErrors] = useState<Record<string, string>>({});
  const [dataLoadRetryKey, setDataLoadRetryKey] = useState(0);
  const [synthesisProgress, setSynthesisProgress] = useState<string>('');

  const apiBase = getApiBaseUrl();

  useEffect(() => { if (versionId) setActiveVersionId(versionId); }, [versionId]);

  useEffect(() => {
    if (!sessionId) return;
    // Reuse the single WebSocket managed by /agent/page.tsx instead of opening a duplicate socket.
    const onStreamMessage = (event: Event) => {
      const detail = (event as CustomEvent<{ sessionId?: number; message?: { type?: string; message?: unknown; stage?: unknown } }>).detail;
      if (!detail || detail.sessionId !== sessionId || !detail.message) return;
      if (detail.message.type === 'SYNTHESIS_PROGRESS') {
        setSynthesisProgress(String(detail.message.message || detail.message.stage || 'Agents are coordinating…'));
      }
    };
    window.addEventListener('vfstr-agent-stream-message', onStreamMessage);
    return () => window.removeEventListener('vfstr-agent-stream-message', onStreamMessage);
  }, [sessionId]);

  const filteredSections = useMemo(() => availableSections.all_sections.filter((section) =>
    section.toLowerCase().includes(sectionSearch.trim().toLowerCase())
  ), [availableSections.all_sections, sectionSearch]);

  // Load available versions on mount
  useEffect(() => {
    let cancelled = false;
    async function loadVersions() {
      try {
        const res = await timetableApi.getVersions();
        const data: unknown = res.data;
        if (!Array.isArray(data) || data.some((item) => !item || typeof item !== 'object' || typeof (item as { id?: unknown }).id !== 'number' || !Number.isSafeInteger((item as { id: number }).id) || (item as { id: number }).id < 1)) {
          throw new Error('The timetable versions response has an unexpected format.');
        }
        if (cancelled) return;
        if (data.length === 0) {
          setAvailableVersions([]);
          setActiveVersionId(0);
          setDataLoadErrors((current) => ({ ...current, versions: 'No timetable versions are saved for this institution yet.' }));
          return;
        }
        const sorted = sortVersionsByOrder(data as any[]);
        setAvailableVersions(sorted);
        const requested = versionId ? sorted.find((version: any) => Number(version.id) === Number(versionId)) : undefined;
        const saved = getActiveVersion('');
        const matched = saved ? sorted.find((version: any) => String(version.id) === String(saved)) : undefined;
        const active = requested || matched || pickDefaultVersion(sorted) || sorted[0];
        setActiveVersionId(Number(active.id));
        setDataLoadErrors((current) => { const next = { ...current }; delete next.versions; return next; });
      } catch (loadError) {
        if (cancelled) return;
        setAvailableVersions([]);
        setActiveVersionId(0);
        setDataLoadErrors((current) => ({ ...current, versions: loadError instanceof Error ? loadError.message : 'Timetable versions could not be loaded.' }));
      }
    }
    void loadVersions();
    return () => { cancelled = true; };
  }, [apiBase, versionId, dataLoadRetryKey]);

  // Load rooms, subjects, faculty for interactive slot editing
  useEffect(() => {
    let cancelled = false;
    const loadResources = async () => {
      const results = await Promise.allSettled([
        timetableApi.getFaculty(),
        timetableApi.getRooms(),
        timetableApi.getSubjects(),
      ]);
      if (cancelled) return;
      const apply = <T,>(key: string, result: PromiseSettledResult<{ data: unknown }>, setRows: (rows: T[]) => void, label: string) => {
        if (result.status === 'rejected') {
          setRows([]);
          setDataLoadErrors((current) => ({ ...current, [key]: `${label} could not be loaded. Check access or connectivity, then retry.` }));
          return;
        }
        try {
          setRows(referenceRecords(result.value.data, label) as T[]);
          setDataLoadErrors((current) => { const next = { ...current }; delete next[key]; return next; });
        } catch (loadError) {
          setRows([]);
          setDataLoadErrors((current) => ({ ...current, [key]: loadError instanceof Error ? loadError.message : `${label} could not be loaded.` }));
        }
      };
      const [facultyResult, roomResult, subjectResult] = results;
      apply('faculty', facultyResult as PromiseSettledResult<{ data: unknown }>, setFacultyList, 'Faculty');
      apply('rooms', roomResult as PromiseSettledResult<{ data: unknown }>, setRoomList, 'Rooms');
      apply('subjects', subjectResult as PromiseSettledResult<{ data: unknown }>, setSubjectList, 'Subjects');
    };
    void loadResources();
    return () => { cancelled = true; };
  }, [dataLoadRetryKey]);

  // Load available sections when activeVersionId changes
  useEffect(() => {
    let cancelled = false;
    async function loadSections() {
      try {
        const res = await authenticatedFetch(`${apiBase}/api/v1/agent/multi-agent/sections?version_id=${activeVersionId}`);
        if (!res.ok) throw new Error('Schedule sections could not be loaded. Check access or connectivity, then retry.');
        const data = await res.json();
        if (!data || typeof data !== 'object' || !Array.isArray(data.all_sections) || !data.all_sections.every((section: unknown) => typeof section === 'string')) {
          throw new Error('The available sections response has an unexpected format.');
        }
        if (cancelled) return;
        setAvailableSections({ all_sections: data.all_sections, by_year: data.by_year && typeof data.by_year === 'object' ? data.by_year : {} });
        if (data.all_sections.length > 0) {
          setActivePreviewSection((prev) => prev && data.all_sections.includes(prev) ? prev : data.all_sections[0]);
        }
        setDataLoadErrors((current) => { const next = { ...current }; delete next.sections; return next; });
      } catch (loadError) {
        if (cancelled) return;
        setAvailableSections({ all_sections: [], by_year: {} });
        setDataLoadErrors((current) => ({ ...current, sections: loadError instanceof Error ? loadError.message : 'Schedule sections could not be loaded.' }));
      }
    }
    if (activeVersionId) {
      void loadSections();
    } else {
      setAvailableSections({ all_sections: [], by_year: {} });
    }
    return () => { cancelled = true; };
  }, [activeVersionId, apiBase, dataLoadRetryKey]);

  // The name-only multi-agent section list cannot safely supply a calendar or
  // section identity. Enrich it from tenant-backed section/profile data and
  // the selected version's saved calendar before enabling slot edits.
  useEffect(() => {
    let cancelled = false;
    setSlotEditorSections([]);
    setSlotEditorCalendar({ state: activeVersionId ? 'loading' : 'unavailable' });
    if (!activeVersionId) {
      setDataLoadErrors((current) => { const next = { ...current }; delete next.slotEditor; return next; });
      return () => { cancelled = true; };
    }

    Promise.all([
      timetableApi.getSections(),
      timetableApi.getSectionProfiles(),
      timetableApi.getVersionCalendar(activeVersionId),
    ]).then(([sectionResponse, profileResponse, calendarResponse]) => {
      if (cancelled) return;
      const rawSections = referenceRecords(sectionResponse.data, 'Section master data') as Section[];
      const profiles = referenceRecords(profileResponse.data, 'Section shift profiles') as Record<string, unknown>[];
      const calendarData = calendarResponse.data;
      if (!calendarData || typeof calendarData !== 'object' || typeof calendarData.status !== 'string') {
        throw new Error('The selected version calendar response has an unexpected format.');
      }
      const profilesBySectionId = new Map(
        profiles
          .filter((profile) => profile?.section_id !== null && profile?.section_id !== undefined)
          .map((profile) => [String(profile.section_id), profile]),
      );
      const enriched = rawSections.map((section) => ({
        ...section,
        shift_code: String(profilesBySectionId.get(String(section.id))?.shift_code || section.shift_code || '').trim().toUpperCase() || undefined,
      }));
      setSlotEditorSections(enriched);
      setSlotEditorCalendar({
        state: calendarData.status === 'VERIFIED' && calendarData.snapshot ? 'verified' : 'unavailable',
        academicYearId: Number(calendarData.academic_year_id) || undefined,
        snapshot: calendarData.snapshot || undefined,
      });
      setDataLoadErrors((current) => { const next = { ...current }; delete next.slotEditor; return next; });
    }).catch(() => {
      if (cancelled) return;
      setSlotEditorSections([]);
      setSlotEditorCalendar({ state: 'unavailable' });
      setDataLoadErrors((current) => ({ ...current, slotEditor: 'Section identity or the saved shift calendar could not be loaded. Slot editing needs these records; retry after checking access and calendar approval.' }));
    });
    return () => { cancelled = true; };
  }, [activeVersionId, dataLoadRetryKey]);

  const activeSlotEditorSection = useMemo(() => {
    const targetName = activePreviewSection.trim().toLocaleLowerCase();
    if (!targetName) return undefined;
    const matches = slotEditorSections.filter((section) => section.name.trim().toLocaleLowerCase() === targetName);
    return matches.length === 1 ? matches[0] : undefined;
  }, [activePreviewSection, slotEditorSections]);
  const slotEditorCalendarForSection = useMemo(() => {
    if (slotEditorCalendar.state !== 'verified'
      || !slotEditorCalendar.snapshot
      || !activeSlotEditorSection?.shift_code
      || !Number.isInteger(slotEditorCalendar.academicYearId)
      || Number(activeSlotEditorSection.academic_year_id) !== slotEditorCalendar.academicYearId) return null;
    return periodConfigsFromHistoricalSnapshot(
      slotEditorCalendar.snapshot,
      activeSlotEditorSection.shift_code,
      slotEditorCalendar.academicYearId,
    );
  }, [activeSlotEditorSection, slotEditorCalendar]);
  const slotEditorVersionSections = useMemo(() => {
    if (!slotEditorCalendarForSection || !activeSlotEditorSection) return [];
    const versionNames = new Set(availableSections.all_sections.map((name) => name.trim().toLocaleLowerCase()));
    return slotEditorSections.filter((section) =>
      versionNames.has(section.name.trim().toLocaleLowerCase())
      && Number(section.academic_year_id) === Number(activeSlotEditorSection.academic_year_id)
      && String(section.shift_code || '').trim().toUpperCase() === activeSlotEditorSection.shift_code,
    );
  }, [activeSlotEditorSection, availableSections.all_sections, slotEditorCalendarForSection, slotEditorSections]);

  // Keep baseline requests independent of draft validation, and ignore stale version responses.
  useEffect(() => {
    if (!activeVersionId) return;
    const controller = new AbortController();
    setAuditLoading(true); setAuditData(null); setValidatedDraft(null); setSynthesisResult(null);
    setIsDraft(false); setDirty(false); setReviewed(false); setPreviewEntries([]);
    Promise.all([
      timetableApi.getTimetable(activeVersionId, 'ALL'),
      authenticatedFetch(`${apiBase}/api/v1/agent/multi-agent/audit?version_id=${activeVersionId}`, {signal:controller.signal}),
    ]).then(async ([timetable, audit]) => {
      if (!audit.ok) throw new Error('Could not load this timetable and its validation. Select a version or retry.');
      const data = timetable.data;
      const report = await audit.json();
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
        const validDays = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'] as const;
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
      const cleanSection = (updatedData.section_name || activePreviewSection || '').replace(/[\s-]/g, '').toUpperCase();
      let matched = false;
      const updated = prev.map((entry) => {
        const entrySec = (entry.section || entry.sectionName || '').replace(/[\s-]/g, '').toUpperCase();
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

  // 7 Canonical Specialized Agents Configuration (institution-agnostic copy)
  const agentCards = [
    {
      id: 'SectionCurriculumAgent',
      name: 'Curriculum & Hours',
      role: 'Section quotas & credits',
      ruleCode: 'HC-12 / HC-14',
      rulesSummary: 'Checks configured weekly section quotas and protected institutional slots.',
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
      role: 'Workload caps & fatigue',
      ruleCode: 'HC-02 / SC-01',
      rulesSummary: 'Audits configured weekly rank caps, daily limits, and double-bookings.',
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
      rulesSummary: 'Checks room clashes, equipment suitability, and seating capacity.',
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
      rulesSummary: 'Protects configured breaks and consecutive practical block rules.',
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
      role: 'Fatigue & idle gaps',
      ruleCode: 'SC-11 / Fatigue',
      rulesSummary: 'Monitors daily class density, idle gaps, and lunch spacing.',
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
      rulesSummary: 'Checks configured maintenance windows and turnaround buffers.',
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
      ruleCode: 'HC-01..03',
      rulesSummary: 'Evaluates all loaded schedule entries for room, faculty, and cohort overlaps.',
      icon: ShieldCheck,
      hasVeto: true,
      color: 'indigo',
      accentBg: 'bg-indigo-50 dark:bg-indigo-950/40',
      accentText: 'text-indigo-700 dark:text-indigo-300',
      accentBorder: 'border-indigo-200 dark:border-indigo-800',
    },
  ];

  // Distinct entity lists for Faculty / Room mode (auto-select first valid entry)
  const entityOptions = useMemo(() => {
    if (viewMode === 'Class') return [] as string[];
    return Array.from(
      new Set(
        previewEntries.flatMap((entry) =>
          viewMode === 'Room'
            ? [str(entry.room || entry.roomCode)]
            : Array.isArray(entry.facultyNames)
              ? entry.facultyNames
              : Array.isArray(entry.faculty)
                ? entry.faculty
                : [str(entry.faculty || entry.facultyName)],
        ),
      ),
    )
      .filter(Boolean)
      .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  }, [previewEntries, viewMode]);

  useEffect(() => {
    if (viewMode === 'Class' || entityOptions.length === 0) return;
    if (!entity || !entityOptions.includes(entity)) {
      setEntity(entityOptions[0]);
    }
  }, [viewMode, entityOptions, entity]);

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
  const rejectingVotes = currentVotes.filter((v) => v.vote === 'REJECT');
  const totalAgentViolations = rejectingVotes.reduce((sum, v) => sum + (v.violations || 0), 0);

  const activeAgentInfo = selectedAgentId ? agentCards.find((a) => a.id === selectedAgentId) : null;
  const activeAgentVote = selectedAgentId ? votesByAgent[selectedAgentId] : null;

  return (
    <div className="space-y-3 font-sans">
      {/* ── Error Banner ── */}
      {Object.keys(dataLoadErrors).length > 0 && (
        <div role="alert" className="p-3.5 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-900 text-xs text-amber-900 dark:text-amber-100 shadow-2xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <strong>Some timetable data did not load.</strong>
            <button type="button" onClick={() => setDataLoadRetryKey((current) => current + 1)} className="rounded-md border border-amber-300 px-2.5 py-1 font-semibold hover:bg-amber-100 dark:hover:bg-amber-900/50">Retry loading</button>
          </div>
          <ul className="mt-2 list-disc space-y-1 pl-5">{Object.entries(dataLoadErrors).map(([resource, message]) => <li key={resource}>{message}</li>)}</ul>
        </div>
      )}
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

      {/* Flat Builder header (no outer wrapper box) */}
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
        <div className="flex flex-wrap items-center gap-2">
          {currentVotes.length > 0 && (
            <button
              type="button"
              onClick={() => {
                setShowValidationDetails(true);
                window.setTimeout(() => validationSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
              }}
              className={`inline-flex items-center gap-1.5 text-[11px] font-bold px-3 py-1 rounded-full border cursor-pointer transition-colors ${
                rejectingVotes.length > 0
                  ? 'bg-rose-50 text-rose-800 border-rose-300 hover:bg-rose-100 dark:bg-rose-950/40 dark:text-rose-200 dark:border-rose-800'
                  : 'bg-emerald-50 text-emerald-800 border-emerald-300 hover:bg-emerald-100 dark:bg-emerald-950/40 dark:text-emerald-200 dark:border-emerald-800'
              }`}
            >
              {rejectingVotes.length > 0 ? <AlertTriangle className="w-3.5 h-3.5" /> : <CheckCircle2 className="w-3.5 h-3.5" />}
              <span>
                {rejectingVotes.length > 0
                  ? `${rejectingVotes.length}/${currentVotes.length} rejecting · ${totalAgentViolations} issues`
                  : `${currentVotes.length}/${currentVotes.length} agents approved`}
              </span>
            </button>
          )}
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
      </div>

      {/* Single visible flat controls card (no hidden accordion, no nested second box) */}
      <div className="bg-card border border-border rounded-2xl p-3 shadow-2xs space-y-2.5">
        {/* Row 1: Scope & selection controls (including Cohort scope & Rounds) */}
        <div className="flex flex-wrap items-end gap-2.5">
          <div className="flex flex-col gap-1">
            <span className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">View Mode</span>
            <div className="flex items-center gap-0.5 p-0.5 bg-muted rounded-xl border border-border">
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
              options={
                entityOptions.length
                  ? entityOptions.map((name) => ({ value: name, label: name }))
                  : [{ value: '', label: `No ${viewMode.toLowerCase()} entries` }]
              }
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

          <label className="flex flex-col gap-1 w-auto min-w-[120px]">
            <span className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground whitespace-nowrap">Rounds</span>
            <select
              aria-label="Negotiation rounds"
              value={rounds}
              onChange={(event) => setRounds(Number(event.target.value))}
              className="bg-card border border-border text-foreground rounded-xl h-9 px-2.5 text-xs font-semibold"
            >
              {[1, 2, 3, 4, 5].map((count) => <option key={count} value={count}>{count} {count === 1 ? 'round' : 'rounds'}</option>)}
            </select>
          </label>
        </div>

        {/* Row 2: Operator note + Validate & Generate actions */}
        <div className="pt-2.5 border-t border-border flex flex-wrap items-end gap-2.5">
          <div className="flex flex-col gap-1 flex-1 min-w-[220px]">
            <label htmlFor="builder-operator-note" className="text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground">
              Operator note (optional)
            </label>
            <input
              id="builder-operator-note"
              value={userDirective}
              onChange={(event) => setUserDirective(event.target.value)}
              placeholder="Optional context for run history"
              className="bg-card border border-border text-foreground rounded-xl min-h-9 px-2.5 py-1 text-xs font-semibold shadow-2xs outline-none focus:ring-2 focus:ring-primary/20 focus:border-primary"
            />
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              disabled={auditLoading || loading || !activeVersionId}
              onClick={() => runAudit()}
              className="px-3 py-1.5 min-h-9 rounded-xl border border-border bg-card hover:bg-muted text-xs font-bold text-foreground transition-all flex items-center gap-1.5 shadow-2xs cursor-pointer disabled:opacity-50 whitespace-nowrap"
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
              className="px-3.5 py-1.5 min-h-9 rounded-xl bg-gradient-to-r from-primary to-indigo-600 hover:from-primary-hover hover:to-indigo-700 text-white text-xs font-extrabold shadow-md shadow-primary/20 transition-all flex items-center gap-1.5 cursor-pointer disabled:opacity-50 whitespace-nowrap"
            >
              <Wand2 className="w-4 h-4" />
              <span>{loading ? 'Generating draft…' : isDraft ? 'Auto-repair from source' : 'Generate timetable'}</span>
            </button>
          </div>
        </div>

        {/* Presentation toggle & exports bar */}
        <div className="pt-2 border-t border-border flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1 p-0.5 bg-muted rounded-xl border border-border">
            <button
              aria-pressed={presentation === 'grid'}
              onClick={() => setPresentation('grid')}
              className={`px-2.5 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
                presentation === 'grid'
                  ? 'bg-primary text-primary-foreground shadow-xs font-extrabold'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              Weekly grid
            </button>
            <button
              aria-pressed={presentation === 'list'}
              onClick={() => setPresentation('list')}
              className={`px-2.5 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer whitespace-nowrap ${
                presentation === 'list'
                  ? 'bg-primary text-primary-foreground shadow-xs font-extrabold'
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

        {scope === 'CUSTOM' && (
          <div className="pt-2.5 border-t border-border">
            <label className="block text-[11px] font-extrabold uppercase tracking-wider text-muted-foreground" htmlFor="custom-section-search">
              Sections to include ({selectedSections.length} selected)
            </label>
            <input
              id="custom-section-search"
              type="search"
              value={sectionSearch}
              onChange={(event) => setSectionSearch(event.target.value)}
              placeholder="Filter sections"
              className="mt-1.5 w-full max-w-sm bg-background border border-border text-foreground rounded-lg h-9 px-3 text-xs"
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
          </div>
        )}
        {loading && synthesisProgress && <p role="status" className="text-xs font-semibold text-primary">{synthesisProgress}</p>}
        {dirty && (
          <p className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-800 dark:text-amber-200 text-xs font-semibold">
            Validate your local edits before review and publication. Auto-repair generates a new candidate from the saved source version.
          </p>
        )}
      </div>

      {/* Flat schedule presentation container */}
      <div className="space-y-3">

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
            entries={previewEntries.filter((entry) => {
              if (viewMode === 'Class') {
                return str(entry.section || entry.sectionName).toUpperCase() === activePreviewSection.trim().toUpperCase();
              }
              if (viewMode === 'Room') return Boolean(entity) && str(entry.room || entry.roomCode) === entity;
              const names = Array.isArray(entry.facultyNames)
                ? entry.facultyNames
                : Array.isArray(entry.faculty)
                  ? entry.faculty
                  : [str(entry.faculty || entry.facultyName)];
              return Boolean(entity) && names.some((n: unknown) => str(n) === entity);
            })}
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
                {draftIsValid
                  ? 'All agents approved this generated candidate. Inspect the weekly timetable before publishing.'
                  : 'Validate this draft and resolve any unresolved findings before publication.'}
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
      {showValidationDetails && <section ref={validationSectionRef} className="studio-panel" aria-label="Validation details">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
          <div className="flex items-center gap-2">
            <Zap className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
            <h3 className="text-sm font-bold text-slate-900 dark:text-white">
              Domain Agent Consensus Board (7 Agents)
            </h3>
          </div>
          <span className="text-[11px] text-slate-600 dark:text-slate-400">
            Click any agent card to inspect its exact findings &amp; rule metrics
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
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
                onClick={() => {
                  const next = isSelected ? null : agent.id;
                  setSelectedAgentId(next);
                  if (next) window.setTimeout(() => agentDetailRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 60);
                }}
                className={`p-3.5 rounded-2xl border transition-all cursor-pointer flex flex-col justify-between gap-3 text-left ${
                  isSelected
                    ? 'ring-2 ring-indigo-500 bg-white dark:bg-slate-900 shadow-md border-indigo-400'
                    : 'bg-white dark:bg-slate-900 hover:border-slate-300 dark:hover:border-slate-700 shadow-2xs border-slate-200/80 dark:border-slate-800'
                }`}
              >
                {/* Agent Icon & Veto Badge */}
                <div className="flex items-start justify-between gap-2">
                  <div className={`p-2 rounded-xl ${agent.accentBg} ${agent.accentText} border ${agent.accentBorder}`}>
                    <Icon className="w-4 h-4" />
                  </div>
                  {agent.hasVeto ? (
                    <span className="text-[10px] font-extrabold uppercase tracking-wider px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 whitespace-nowrap">
                      Veto Gate
                    </span>
                  ) : (
                    <span className="text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 whitespace-nowrap">
                      Advisory
                    </span>
                  )}
                </div>

                {/* Agent Name & Description */}
                <div>
                  <h4 className="font-bold text-xs text-slate-900 dark:text-white leading-tight">
                    {agent.name}
                  </h4>
                  <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-1">
                    {agent.role}
                  </p>
                </div>

                {/* Status Chip */}
                <div className="pt-2 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between gap-2">
                  <span className="text-[10.5px] font-mono text-slate-600 dark:text-slate-400 whitespace-nowrap">{agent.ruleCode}</span>
                  {auditLoading ? (
                    <span className="text-[10.5px] text-slate-600 dark:text-slate-400 animate-pulse font-medium">Checking…</span>
                  ) : isApproved ? (
                    <span className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-700 dark:text-emerald-400 whitespace-nowrap">
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Approved
                    </span>
                  ) : isRejected ? (
                    <span className="inline-flex items-center gap-1 text-[11px] font-bold text-rose-700 dark:text-rose-400 whitespace-nowrap">
                      <AlertTriangle className="w-3.5 h-3.5" />
                      {violationCount} Issue{violationCount !== 1 ? 's' : ''}
                    </span>
                  ) : (
                    <span className="text-[10.5px] font-medium text-slate-600 dark:text-slate-400">Ready</span>
                  )}
                </div>
              </button>
            );
          })}
        </div>

        {/* Agent Detail Drawer (Opens when an agent card is clicked) */}
        {activeAgentInfo && (
          <div ref={agentDetailRef} className="mt-3 p-4 rounded-2xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 animate-in fade-in-50 duration-200 space-y-2">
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
                className="text-xs text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white font-bold px-2 py-0.5 rounded cursor-pointer"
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
                  <div className="pt-2 flex items-center justify-between text-slate-600">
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
        calendarState={slotEditorCalendar.state === 'loading' ? 'loading' : slotEditorCalendarForSection ? 'verified' : 'unavailable'}
        calendarShiftCode={slotEditorCalendarForSection?.shiftId}
        calendarAcademicYearId={slotEditorCalendar.academicYearId}
        calendarCoordinates={slotEditorCalendarForSection?.rows || []}
        sectionsList={slotEditorVersionSections}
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
