'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { motion, useReducedMotion } from 'motion/react';
import {
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
} from 'recharts';
import {
  ArrowRight,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ClipboardCheck,
  Clock,
  Cpu,
  Download,
  FileJson,
  LayoutGrid,
  List,
  Lock,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Unlock,
  UserCheck,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import { getApiBaseUrl } from '@/lib/api';
import { AUTH_STATE_EVENT, authenticatedFetch, getAuthToken } from '@/lib/auth';
import { getActiveInstitutionMeta, INSTITUTION_CHANGE_EVENT } from '@/lib/institutionsApi';
import { useSelfServiceUiStore } from '@/lib/governanceUiStore';
import { getSavedState, saveState } from '@/lib/persistence';
import {
  UI_CARD,
  UI_GHOST_BTN,
  UI_INPUT,
  UI_PRIMARY_BTN,
  UI_SECONDARY_BTN,
  UI_SURFACE,
  UI_TAB_BAR,
} from '@/components/onboarding/onboardingPresets';
import {
  ChartFrame,
  ConfirmDialog,
  downloadFile,
  GOV_CONTROL,
  KpiTile,
  StatusPill,
  toCsv,
} from '@/components/governance/GovernancePrimitives';
import { WeeklyAvailabilityMatrix } from '@/components/governance/WeeklyAvailabilityMatrix';

function readRoleFromToken(): string {
  const token = getAuthToken();
  if (!token) return '';
  try {
    const parts = token.split('.');
    if (parts.length < 2) return '';
    const json = atob(parts[1].replace(/-/g, '+').replace(/_/g, '/'));
    const payload = JSON.parse(json) as { role?: unknown };
    return String(payload.role || '').toUpperCase();
  } catch {
    return '';
  }
}

function formatTs(iso?: string | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function prettyAction(action: string): string {
  return action.replace(/^SELF_SERVICE_/, '').replaceAll('_', ' ');
}

type Submission = {
  id: number;
  entity_type: string;
  entity_id: number;
  owner_email: string;
  status: string;
  revision: number;
  approved_revision?: number | null;
  has_approved_snapshot?: boolean;
  payload_snapshot?: Record<string, unknown> | null;
  unlock_reason?: string | null;
  unlock_requested_at?: string | null;
  review_note?: string | null;
  reviewed_by_email?: string | null;
  reviewed_at?: string | null;
  submitted_at?: string | null;
  confirmed_at?: string | null;
  locked_at?: string | null;
  locked_by_email?: string | null;
  updated_at?: string | null;
};

type AuditItem = {
  id: number;
  action: string;
  entity_type: string;
  entity_id: string;
  user_id?: string | null;
  old_values?: Record<string, unknown> | null;
  new_values?: Record<string, unknown> | null;
  timestamp?: string | null;
};

type FacultyState = {
  profile: {
    faculty_id: number;
    employee_id?: string | null;
    name: string;
    email: string;
    dept_id?: number | null;
    designation: string;
    max_hours_per_week: number;
    max_daily_classes: number;
    relief_hours: number;
    availability: Record<string, number[]> | null;
    subject_preferences: string[];
  };
  submission: Submission | null;
  is_locked: boolean;
  available_subjects: { code: string; name: string }[];
  history: AuditItem[];
};

type RoomItem = {
  room: {
    room_id: number;
    code: string;
    room_type: string;
    capacity: number;
    block: string;
    floor?: string | number | null;
    gpu_capable?: boolean;
    is_available: boolean;
    dept_id?: number | null;
  };
  owners: string[];
  submission: Submission | null;
  is_locked: boolean;
};

const QUEUE_STATUS_OPTIONS = [
  'ALL',
  'UNLOCK_REQUESTED',
  'SUBMITTED',
  'DRAFT',
  'LOCKED',
  'APPROVED_FOR_EDIT',
  'REJECTED',
] as const;

const CHART_COLORS: Record<string, string> = {
  LOCKED: '#10b981',
  SUBMITTED: '#0ea5e9',
  UNLOCK_REQUESTED: '#f59e0b',
  APPROVED_FOR_EDIT: '#533afd',
  REJECTED: '#f43f5e',
  DRAFT: '#94a3b8',
  ASSIGNED: '#533afd',
  UNASSIGNED: '#94a3b8',
  UNAVAILABLE: '#f43f5e',
};

type PendingConfirm =
  | {
      kind: 'faculty_lock';
      title: string;
      description: string;
      confirmLabel: string;
      tone: 'success';
    }
  | {
      kind: 'room_lock';
      roomId: number;
      roomCode: string;
      title: string;
      description: string;
      confirmLabel: string;
      tone: 'success';
    }
  | {
      kind: 'review';
      submissionId: number;
      decision: 'APPROVE_UNLOCK' | 'REJECT_UNLOCK' | 'FORCE_LOCK';
      title: string;
      description: string;
      confirmLabel: string;
      tone: 'primary' | 'danger' | 'success';
    }
  | {
      kind: 'remove_owner';
      roomId: number;
      roomCode: string;
      email: string;
      title: string;
      description: string;
      confirmLabel: string;
      tone: 'danger';
    };

export default function SelfServicePage() {
  const prefersReduced = useReducedMotion();
  const [role, setRole] = useState('');
  const [roleReady, setRoleReady] = useState(false);
  const [tab, setTabState] = useState<'admin' | 'rooms' | 'faculty'>('faculty');
  const setTab = useCallback((next: 'admin' | 'rooms' | 'faculty') => {
    setTabState(next);
    saveState('vfstr_self_service_tab', next);
  }, []);

  const ui = useSelfServiceUiStore();
  const lastInstIdRef = useRef<number | null>(null);

  useEffect(() => {
    lastInstIdRef.current = getActiveInstitutionMeta()?.id ?? null;
    const syncRole = () => {
      const resolved = readRoleFromToken();
      setRole(resolved);
      const canAdmin = ['ADMIN', 'INSTITUTION_ADMIN', 'SUPER_ADMIN', 'HOD'].includes(resolved);
      const canRooms = ['ADMIN', 'INSTITUTION_ADMIN', 'SUPER_ADMIN', 'RESOURCE_MANAGER'].includes(resolved);
      const defaultTab: 'admin' | 'rooms' | 'faculty' =
        resolved === 'RESOURCE_MANAGER' ? 'rooms' : canAdmin ? 'admin' : 'faculty';
      const saved = getSavedState<string>('vfstr_self_service_tab', undefined, '');
      const allowed =
        saved === 'faculty' ||
        (saved === 'admin' && canAdmin) ||
        (saved === 'rooms' && canRooms);
      setTabState(allowed ? (saved as 'admin' | 'rooms' | 'faculty') : defaultTab);
      setRoleReady(true);
    };
    syncRole();
    const onTenantChange = (ev: Event) => {
      const nextId = (ev as CustomEvent<{ id?: number } | null>).detail?.id ?? null;
      const prevId = lastInstIdRef.current;
      lastInstIdRef.current = nextId;
      if (prevId === null || nextId === prevId) {
        syncRole();
        return;
      }
      useSelfServiceUiStore.getState().resetAll();
      saveState('vfstr_self_service_tab', '');
      syncRole();
    };
    window.addEventListener(AUTH_STATE_EVENT, syncRole);
    window.addEventListener(INSTITUTION_CHANGE_EVENT, onTenantChange);
    return () => {
      window.removeEventListener(AUTH_STATE_EVENT, syncRole);
      window.removeEventListener(INSTITUTION_CHANGE_EVENT, onTenantChange);
    };
  }, []);

  const isAdmin = ['ADMIN', 'INSTITUTION_ADMIN', 'SUPER_ADMIN'].includes(role);
  const canReviewRead = isAdmin || role === 'HOD';
  const isRoomRole = isAdmin || role === 'RESOURCE_MANAGER';

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmState, setConfirmState] = useState<PendingConfirm | null>(null);

  // Faculty state
  const [facultyState, setFacultyState] = useState<FacultyState | null>(null);
  const [facultyLoaded, setFacultyLoaded] = useState(false);
  const [maxWeekly, setMaxWeekly] = useState<number>(16);
  const [maxDaily, setMaxDaily] = useState<number>(5);
  const [reliefHours, setReliefHours] = useState<number>(0);
  const [availability, setAvailability] = useState<Record<string, number[]>>({});
  const [selectedPrefs, setSelectedPrefs] = useState<string[]>([]);
  const [prefSearch, setPrefSearch] = useState('');
  const [unlockReason, setUnlockReason] = useState('');

  // Rooms state
  const [rooms, setRooms] = useState<RoomItem[]>([]);
  const [roomReasons, setRoomReasons] = useState<Record<number, string>>({});
  const [expandedRooms, setExpandedRooms] = useState<Set<number>>(new Set());
  const [roomHistory, setRoomHistory] = useState<Record<number, AuditItem[]>>({});
  const [roomHistoryLoading, setRoomHistoryLoading] = useState<Set<number>>(new Set());
  const [inlineOwnerEmails, setInlineOwnerEmails] = useState<Record<number, string>>({});
  const [selectedRoomIds, setSelectedRoomIds] = useState<Set<number>>(new Set());
  const [unlockOpenRoom, setUnlockOpenRoom] = useState<number | null>(null);
  const [ownerRoomId, setOwnerRoomId] = useState<string>('');
  const [ownerEmail, setOwnerEmail] = useState<string>('');
  const [ownerSearch, setOwnerSearch] = useState('');

  // Admin review queue state
  const [queue, setQueue] = useState<Submission[]>([]);
  const [history, setHistory] = useState<AuditItem[]>([]);
  const [reviewNotes, setReviewNotes] = useState<Record<number, string>>({});
  const [expandedSubmissions, setExpandedSubmissions] = useState<Set<number>>(new Set());

  const apiBase = getApiBaseUrl();

  const loadFaculty = useCallback(async () => {
    const res = await authenticatedFetch(`${apiBase}/api/v1/self-service/faculty/me`);
    if (res.status === 404) {
      setFacultyState(null);
      setFacultyLoaded(true);
      return;
    }
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail || 'Failed to load faculty profile');
    }
    const data: FacultyState = await res.json();
    setFacultyState(data);
    setFacultyLoaded(true);
    setMaxWeekly(data.profile.max_hours_per_week);
    setMaxDaily(data.profile.max_daily_classes);
    setReliefHours(data.profile.relief_hours);
    setAvailability(data.profile.availability || {});
    setSelectedPrefs(data.profile.subject_preferences || []);
  }, [apiBase]);

  const loadRooms = useCallback(async () => {
    const res = await authenticatedFetch(`${apiBase}/api/v1/self-service/rooms/me`);
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail || 'Failed to load managed rooms');
    }
    setRooms(await res.json());
  }, [apiBase]);

  const loadAdmin = useCallback(async () => {
    const [qRes, hRes] = await Promise.all([
      authenticatedFetch(`${apiBase}/api/v1/self-service/admin/submissions`),
      authenticatedFetch(`${apiBase}/api/v1/self-service/history?limit=150`),
    ]);
    if (!qRes.ok) {
      const body = await qRes.json().catch(() => ({}));
      throw new Error(body.detail || 'Failed to load review queue');
    }
    setQueue(await qRes.json());
    if (hRes.ok) setHistory(await hRes.json());
  }, [apiBase]);

  const refresh = useCallback(async () => {
    if (!roleReady) return;
    setLoading(true);
    setError(null);
    try {
      if (tab === 'faculty') await loadFaculty();
      if (tab === 'rooms' && isRoomRole) await loadRooms();
      if (tab === 'admin' && canReviewRead) {
        await Promise.all([loadAdmin(), isRoomRole ? loadRooms() : Promise.resolve()]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load self-service data');
    } finally {
      setLoading(false);
    }
  }, [roleReady, tab, isRoomRole, canReviewRead, loadFaculty, loadRooms, loadAdmin]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Faculty dirty check
  const facultyDirty = useMemo(() => {
    if (!facultyState) return false;
    const p = facultyState.profile;
    const normAvail = (obj: Record<string, number[]> | null) =>
      JSON.stringify(
        Object.keys(obj || {})
          .sort()
          .reduce<Record<string, number[]>>((acc, k) => {
            const vals = [...((obj || {})[k] || [])].sort((a, b) => a - b);
            if (vals.length) acc[k] = vals;
            return acc;
          }, {}),
      );
    return (
      Number(maxWeekly) !== p.max_hours_per_week ||
      Number(maxDaily) !== p.max_daily_classes ||
      Number(reliefHours) !== p.relief_hours ||
      JSON.stringify([...selectedPrefs].sort()) !== JSON.stringify([...(p.subject_preferences || [])].sort()) ||
      normAvail(availability) !== normAvail(p.availability)
    );
  }, [facultyState, maxWeekly, maxDaily, reliefHours, selectedPrefs, availability]);

  const handleSaveFaculty = async (): Promise<boolean> => {
    setError(null);
    setNotice(null);
    if (reliefHours > maxWeekly) {
      setError('Relief hours cannot exceed max hours per week.');
      return false;
    }
    setSaving(true);
    try {
      const res = await authenticatedFetch(`${apiBase}/api/v1/self-service/faculty/me`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          max_hours_per_week: Number(maxWeekly),
          max_daily_classes: Number(maxDaily),
          relief_hours: Number(reliefHours),
          availability: Object.keys(availability).length ? availability : null,
          subject_preferences: selectedPrefs,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        setError(body.detail || 'Save failed');
        return false;
      }
      setNotice('Draft saved with workload, subject preferences, and weekly availability.');
      await loadFaculty();
      return true;
    } finally {
      setSaving(false);
    }
  };

  const handleFacultyAction = async (
    path: 'submit' | 'confirm' | 'request-unlock',
    body?: object,
  ) => {
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      if (path === 'confirm' && facultyDirty) {
        const ok = await handleSaveFaculty();
        if (!ok) return;
      }
      const res = await authenticatedFetch(`${apiBase}/api/v1/self-service/faculty/me/${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body || {}),
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        setError(errBody.detail || 'Action failed');
        return;
      }
      setUnlockReason('');
      setNotice(
        path === 'confirm'
          ? 'Profile confirmed and locked for solver authority.'
          : path === 'submit'
          ? 'Profile submitted for coordinator review.'
          : 'Unlock request submitted to institution administrator.',
      );
      await loadFaculty();
    } finally {
      setSaving(false);
    }
  };

  const handleRoomAction = async (
    roomId: number,
    path: 'submit' | 'confirm' | 'request-unlock',
    body?: object,
  ) => {
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const res = await authenticatedFetch(`${apiBase}/api/v1/self-service/rooms/${roomId}/${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body || {}),
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        setError(errBody.detail || 'Room action failed');
        return;
      }
      setRoomReasons((prev) => ({ ...prev, [roomId]: '' }));
      setUnlockOpenRoom(null);
      setNotice(
        path === 'confirm'
          ? `Room #${roomId} confirmed and locked.`
          : path === 'submit'
          ? `Room #${roomId} submitted.`
          : `Unlock requested for Room #${roomId}.`,
      );
      await loadRooms();
      if (canReviewRead) void loadAdmin();
    } finally {
      setSaving(false);
    }
  };

  const handleReview = async (
    submissionId: number,
    decision: 'APPROVE_UNLOCK' | 'REJECT_UNLOCK' | 'FORCE_LOCK',
  ) => {
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const res = await authenticatedFetch(
        `${apiBase}/api/v1/self-service/admin/submissions/${submissionId}/review`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ decision, note: reviewNotes[submissionId] || '' }),
        },
      );
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        setError(errBody.detail || 'Review action failed');
        return;
      }
      setReviewNotes((prev) => ({ ...prev, [submissionId]: '' }));
      setNotice(`Submission #${submissionId} updated (${decision.replaceAll('_', ' ')}).`);
      await Promise.all([loadAdmin(), isRoomRole ? loadRooms() : Promise.resolve()]);
    } finally {
      setSaving(false);
    }
  };

  const handleAssignOwner = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ownerRoomId || !ownerEmail.trim()) return;
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const res = await authenticatedFetch(`${apiBase}/api/v1/self-service/rooms/${ownerRoomId}/owners`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_email: ownerEmail.trim() }),
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        setError(errBody.detail || 'Owner assignment failed');
        return;
      }
      setOwnerEmail('');
      setNotice('Resource manager assigned to room.');
      await Promise.all([loadRooms(), canReviewRead ? loadAdmin() : Promise.resolve()]);
    } finally {
      setSaving(false);
    }
  };

  const handleRemoveOwner = async (roomId: number, email: string) => {
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const res = await authenticatedFetch(
        `${apiBase}/api/v1/self-service/rooms/${roomId}/owners/${encodeURIComponent(email)}`,
        { method: 'DELETE' },
      );
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        setError(errBody.detail || 'Could not remove room owner');
        return;
      }
      setNotice(`Removed ${email} from Room #${roomId}.`);
      await Promise.all([loadRooms(), canReviewRead ? loadAdmin() : Promise.resolve()]);
    } finally {
      setSaving(false);
    }
  };

  const executeConfirm = async () => {
    if (!confirmState) return;
    const current = confirmState;
    setConfirmState(null);
    if (current.kind === 'faculty_lock') await handleFacultyAction('confirm');
    else if (current.kind === 'room_lock') await handleRoomAction(current.roomId, 'confirm');
    else if (current.kind === 'review') await handleReview(current.submissionId, current.decision);
    else if (current.kind === 'remove_owner') await handleRemoveOwner(current.roomId, current.email);
  };

  // Derived analytics & filters
  const roomTypes = useMemo(
    () => [...new Set(rooms.map((r) => r.room.room_type).filter(Boolean))].sort(),
    [rooms],
  );
  const roomBlocks = useMemo(
    () => [...new Set(rooms.map((r) => r.room.block).filter(Boolean))].sort(),
    [rooms],
  );
  const roomCodeMap = useMemo(() => {
    const m = new Map<number, string>();
    rooms.forEach((r) => m.set(r.room.room_id, r.room.code));
    return m;
  }, [rooms]);

  const ownerAssignments = useMemo(() => {
    const list: Array<{ room_id: number; code: string; block: string; email: string }> = [];
    const q = ownerSearch.trim().toLowerCase();
    for (const r of rooms) {
      for (const email of r.owners) {
        if (!q || r.room.code.toLowerCase().includes(q) || email.toLowerCase().includes(q)) {
          list.push({ room_id: r.room.room_id, code: r.room.code, block: r.room.block, email });
        }
      }
    }
    return list;
  }, [rooms, ownerSearch]);

  const filteredRooms = useMemo(() => {
    const q = ui.roomSearch.trim().toLowerCase();
    return rooms.filter((item) => {
      const st = item.submission?.status || 'DRAFT';
      if (ui.roomTypeFilter !== 'ALL' && item.room.room_type !== ui.roomTypeFilter) return false;
      if (ui.roomBlockFilter !== 'ALL' && item.room.block !== ui.roomBlockFilter) return false;
      if (ui.roomStatusFilter !== 'ALL' && st !== ui.roomStatusFilter) return false;
      if (ui.roomOwnerFilter === 'ASSIGNED' && item.owners.length === 0) return false;
      if (ui.roomOwnerFilter === 'UNASSIGNED' && item.owners.length > 0) return false;
      if (
        q &&
        !item.room.code.toLowerCase().includes(q) &&
        !item.room.block.toLowerCase().includes(q) &&
        !item.room.room_type.toLowerCase().includes(q) &&
        !item.owners.some((o) => o.toLowerCase().includes(q))
      ) {
        return false;
      }
      return true;
    });
  }, [rooms, ui.roomSearch, ui.roomTypeFilter, ui.roomBlockFilter, ui.roomStatusFilter, ui.roomOwnerFilter]);

  const filteredQueue = useMemo(() => {
    const q = ui.queueSearch.trim().toLowerCase();
    return queue.filter((s) => {
      if (ui.queueStatusFilter !== 'ALL' && s.status !== ui.queueStatusFilter) return false;
      if (ui.queueEntityFilter !== 'ALL' && s.entity_type !== ui.queueEntityFilter) return false;
      if (
        q &&
        !s.owner_email.toLowerCase().includes(q) &&
        !String(s.entity_id).includes(q) &&
        !(roomCodeMap.get(s.entity_id) || '').toLowerCase().includes(q) &&
        !String(s.unlock_reason || '').toLowerCase().includes(q) &&
        !String(s.review_note || '').toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [queue, ui.queueSearch, ui.queueStatusFilter, ui.queueEntityFilter, roomCodeMap]);

  const historyActions = useMemo(
    () => [...new Set(history.map((h) => h.action).filter(Boolean))].sort(),
    [history],
  );
  const filteredHistory = useMemo(() => {
    const q = ui.historySearch.trim().toLowerCase();
    return history.filter((h) => {
      if (ui.historyActionFilter !== 'ALL' && h.action !== ui.historyActionFilter) return false;
      if (
        q &&
        !h.action.toLowerCase().includes(q) &&
        !h.entity_type.toLowerCase().includes(q) &&
        !String(h.entity_id).toLowerCase().includes(q) &&
        !String(h.user_id || '').toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [history, ui.historySearch, ui.historyActionFilter]);

  // KPI metrics
  const unlockCount = queue.filter((s) => s.status === 'UNLOCK_REQUESTED').length;
  const lockedQueueCount = queue.filter((s) => s.status === 'LOCKED').length;
  const assignedRoomsCount = rooms.filter((r) => r.owners.length > 0).length;
  const lockedRoomsCount = rooms.filter((r) => r.is_locked).length;
  const totalOwnersCount = rooms.reduce((sum, r) => sum + r.owners.length, 0);
  const availableRoomsCount = rooms.filter((r) => r.room.is_available).length;

  const statusChartData = useMemo(() => {
    if (queue.length > 0) {
      const counts = new Map<string, number>();
      queue.forEach((s) => counts.set(s.status, (counts.get(s.status) || 0) + 1));
      return [...counts.entries()].map(([name, value]) => ({
        name: name.replaceAll('_', ' '),
        key: name,
        value,
      }));
    }
    if (rooms.length > 0) {
      return [
        { name: 'Assigned', key: 'ASSIGNED', value: assignedRoomsCount },
        { name: 'Unassigned', key: 'UNASSIGNED', value: rooms.length - assignedRoomsCount },
      ].filter((d) => d.value > 0);
    }
    return [];
  }, [queue, rooms, assignedRoomsCount]);

  const filteredSubjects = useMemo(() => {
    if (!facultyState) return [];
    const q = prefSearch.trim().toLowerCase();
    return facultyState.available_subjects.filter(
      (s) => !q || s.code.toLowerCase().includes(q) || s.name.toLowerCase().includes(q),
    );
  }, [facultyState, prefSearch]);

  const exportQueueCsv = () => {
    const csv = toCsv(
      ['ID', 'Entity', 'Entity ID', 'Owner', 'Status', 'Revision', 'Unlock Reason', 'Review Note', 'Reviewed By', 'Updated At'],
      filteredQueue.map((s) => [
        s.id,
        s.entity_type,
        s.entity_id,
        s.owner_email,
        s.status,
        s.revision,
        s.unlock_reason || '',
        s.review_note || '',
        s.reviewed_by_email || '',
        s.updated_at || '',
      ]),
    );
    downloadFile('self-service-submissions.csv', csv, 'text/csv;charset=utf-8');
  };

  const exportRoomsCsv = () => {
    const csv = toCsv(
      ['Room ID', 'Code', 'Type', 'Capacity', 'Block', 'Floor', 'GPU', 'Available', 'Owners', 'Status', 'Locked'],
      filteredRooms.map((r) => [
        r.room.room_id,
        r.room.code,
        r.room.room_type,
        r.room.capacity,
        r.room.block,
        r.room.floor ?? '',
        r.room.gpu_capable ? 'Yes' : 'No',
        r.room.is_available ? 'Yes' : 'No',
        r.owners.join('; '),
        r.submission?.status || 'DRAFT',
        r.is_locked ? 'Yes' : 'No',
      ]),
    );
    downloadFile('managed-rooms-governance.csv', csv, 'text/csv;charset=utf-8');
  };

  const exportHistoryCsv = () => {
    const csv = toCsv(
      ['ID', 'Action', 'Entity', 'Entity ID', 'User', 'Timestamp'],
      filteredHistory.map((h) => [h.id, h.action, h.entity_type, h.entity_id, h.user_id || '', h.timestamp || '']),
    );
    downloadFile('self-service-audit-history.csv', csv, 'text/csv;charset=utf-8');
  };

  const toggleExpandRoom = async (roomId: number) => {
    const willOpen = !expandedRooms.has(roomId);
    toggleExpand(setExpandedRooms, roomId);
    if (willOpen && !roomHistory[roomId]) {
      setRoomHistoryLoading((prev) => new Set(prev).add(roomId));
      try {
        const res = await authenticatedFetch(
          `${apiBase}/api/v1/self-service/history?entity_type=ROOM&entity_id=${roomId}&limit=8`,
        );
        if (res.ok) {
          const rows: AuditItem[] = await res.json();
          setRoomHistory((prev) => ({ ...prev, [roomId]: rows }));
        }
      } finally {
        setRoomHistoryLoading((prev) => {
          const next = new Set(prev);
          next.delete(roomId);
          return next;
        });
      }
    }
  };

  const handleInlineAssignOwner = async (roomId: number) => {
    const email = (inlineOwnerEmails[roomId] || '').trim();
    if (!email) return;
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const res = await authenticatedFetch(`${apiBase}/api/v1/self-service/rooms/${roomId}/owners`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_email: email }),
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        setError(errBody.detail || 'Owner assignment failed');
        return;
      }
      setInlineOwnerEmails((prev) => ({ ...prev, [roomId]: '' }));
      setRoomHistory((prev) => {
        const next = { ...prev };
        delete next[roomId];
        return next;
      });
      setNotice(`Assigned ${email} to room #${roomId}.`);
      await Promise.all([loadRooms(), canReviewRead ? loadAdmin() : Promise.resolve()]);
    } finally {
      setSaving(false);
    }
  };

  const handleBulkRoomAction = async (action: 'submit' | 'confirm') => {
    const ids = [...selectedRoomIds].filter((id) => {
      const r = rooms.find((item) => item.room.room_id === id);
      return r && !r.is_locked;
    });
    if (!ids.length) return;
    setError(null);
    setNotice(null);
    setSaving(true);
    let okCount = 0;
    let failCount = 0;
    try {
      for (const roomId of ids) {
        const res = await authenticatedFetch(`${apiBase}/api/v1/self-service/rooms/${roomId}/${action}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({}),
        });
        if (res.ok) okCount += 1;
        else failCount += 1;
      }
      setSelectedRoomIds(new Set());
      setNotice(
        `${okCount} room(s) ${action === 'confirm' ? 'confirmed & locked' : 'submitted'}${failCount ? ` (${failCount} failed)` : ''}.`,
      );
      await Promise.all([loadRooms(), canReviewRead ? loadAdmin() : Promise.resolve()]);
    } finally {
      setSaving(false);
    }
  };

  const toggleExpand = (setFn: React.Dispatch<React.SetStateAction<Set<number>>>, id: number) => {
    setFn((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const facultyStatus = facultyState?.submission?.status || 'DRAFT';
  const netWeeklyTeaching = Math.max(0, Number(maxWeekly || 0) - Number(reliefHours || 0));

  const tabs: Array<{ id: 'admin' | 'rooms' | 'faculty'; label: string; icon: React.ReactNode; count?: number; visible: boolean }> = [
    {
      id: 'admin',
      label: 'Approval Queue',
      icon: <ClipboardCheck className="h-3.5 w-3.5" />,
      count: unlockCount > 0 ? unlockCount : queue.length || undefined,
      visible: canReviewRead,
    },
    {
      id: 'rooms',
      label: 'My Managed Rooms',
      icon: <Building2 className="h-3.5 w-3.5" />,
      count: rooms.length || undefined,
      visible: isRoomRole,
    },
    {
      id: 'faculty',
      label: 'My Faculty Profile',
      icon: <UserCheck className="h-3.5 w-3.5" />,
      visible: true,
    },
  ];

  return (
    <main className="mx-auto max-w-[1400px] space-y-5 p-6 text-slate-900 dark:text-slate-100">
      {/* Header */}
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-[22px] font-semibold tracking-tight text-slate-900 dark:text-white">
              Self-Service &amp; Approvals
            </h1>
            {role && (
              <span className="inline-flex items-center gap-1 rounded-full border border-[#533afd]/25 bg-[#533afd]/10 px-2.5 py-0.5 text-[11px] font-medium text-[#4328e0] dark:border-[#7865ff]/35 dark:bg-[#533afd]/20 dark:text-[#b4a8ff]">
                <ShieldCheck className="h-3 w-3" />
                {role.replaceAll('_', ' ')}
              </span>
            )}
          </div>
          <p className="mt-1 text-[13px] text-slate-600 dark:text-slate-400">
            Lock verified faculty preferences and room ownership so unconfirmed edits never alter solver inputs.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {tab === 'admin' && canReviewRead && queue.length > 0 && (
            <button type="button" onClick={exportQueueCsv} className={UI_SECONDARY_BTN}>
              <Download className="h-3.5 w-3.5" />
              Export CSV
            </button>
          )}
          {tab === 'rooms' && isRoomRole && rooms.length > 0 && (
            <button type="button" onClick={exportRoomsCsv} className={UI_SECONDARY_BTN}>
              <Download className="h-3.5 w-3.5" />
              Export CSV
            </button>
          )}
          <button type="button" onClick={() => void refresh()} disabled={loading} className={UI_SECONDARY_BTN}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </header>

      {/* Tab switcher with Motion layoutId */}
      <nav role="tablist" aria-label="Self-service sections" className={UI_TAB_BAR}>
        {tabs
          .filter((t) => t.visible)
          .map((t) => {
            const active = tab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setTab(t.id)}
                className={`relative inline-flex items-center gap-2 rounded-md px-3.5 py-1.5 text-[13px] font-medium transition-colors cursor-pointer ${
                  active
                    ? 'text-slate-900 dark:text-white'
                    : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="ss-active-tab"
                    transition={prefersReduced ? { duration: 0 } : { type: 'spring', stiffness: 420, damping: 34 }}
                    className="absolute inset-0 rounded-md border border-slate-200/90 bg-white shadow-sm dark:border-[#2e323c] dark:bg-[#0e1014]"
                  />
                )}
                <span className="relative z-10 inline-flex items-center gap-1.5">
                  {t.icon}
                  {t.label}
                  {t.count !== undefined && (
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums leading-none ${
                        t.id === 'admin' && unlockCount > 0
                          ? 'bg-amber-100 text-amber-800 dark:bg-amber-500/20 dark:text-amber-200'
                          : 'bg-slate-200/80 text-slate-700 dark:bg-[#232730] dark:text-slate-300'
                      }`}
                    >
                      {t.count}
                    </span>
                  )}
                </span>
              </button>
            );
          })}
      </nav>

      {/* Banners */}
      {error && (
        <div
          role="alert"
          className="flex items-start justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-[13px] text-rose-900 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200"
        >
          <span className="flex items-start gap-2">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
            {error}
          </span>
          <button type="button" onClick={() => setError(null)} aria-label="Dismiss error" className="opacity-70 hover:opacity-100">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}
      {notice && (
        <div
          role="status"
          className="flex items-start justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-[13px] text-emerald-900 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-200"
        >
          <span className="flex items-start gap-2">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
            {notice}
          </span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss notice" className="opacity-70 hover:opacity-100">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* ─── TAB 1: APPROVAL QUEUE (ADMIN / HOD) ─── */}
      {tab === 'admin' && canReviewRead && (
        <motion.section
          key="ss-tab-admin"
          initial={prefersReduced ? false : { opacity: 0.72, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.18 }}
          className="space-y-5"
        >
          {/* KPI Strip */}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <KpiTile
              label="Total Submissions"
              value={queue.length}
              hint={queue.length === 0 ? 'Awaiting self-service' : `${lockedQueueCount} locked`}
              icon={<ClipboardCheck className="h-4 w-4" />}
              tone="indigo"
              active={ui.queueStatusFilter === 'ALL'}
              onClick={() => ui.setQueueStatusFilter('ALL')}
            />
            <KpiTile
              label="Unlock Requested"
              value={unlockCount}
              hint={unlockCount > 0 ? 'Needs admin decision' : 'No pending unlocks'}
              icon={<Unlock className="h-4 w-4" />}
              tone={unlockCount > 0 ? 'warning' : 'neutral'}
              active={ui.queueStatusFilter === 'UNLOCK_REQUESTED'}
              onClick={() => ui.setQueueStatusFilter(ui.queueStatusFilter === 'UNLOCK_REQUESTED' ? 'ALL' : 'UNLOCK_REQUESTED')}
            />
            <KpiTile
              label="Locked Records"
              value={lockedQueueCount}
              hint="Protected from edits"
              icon={<Lock className="h-4 w-4" />}
              tone="success"
              active={ui.queueStatusFilter === 'LOCKED'}
              onClick={() => ui.setQueueStatusFilter(ui.queueStatusFilter === 'LOCKED' ? 'ALL' : 'LOCKED')}
            />
            <KpiTile
              label="Managed Rooms"
              value={rooms.length}
              hint={`${availableRoomsCount} available · ${lockedRoomsCount} locked`}
              icon={<Building2 className="h-4 w-4" />}
              tone="info"
              onClick={() => isRoomRole && setTab('rooms')}
            />
            <KpiTile
              label="Assigned Owners"
              value={totalOwnersCount}
              hint={`${assignedRoomsCount} / ${rooms.length} rooms delegated`}
              icon={<Users className="h-4 w-4" />}
              tone={totalOwnersCount > 0 ? 'indigo' : 'neutral'}
            />
          </div>

          {/* Analytics + Room Owner Delegation Row */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            {/* Recharts Governance Donut */}
            <div className={`${UI_CARD} p-5 lg:col-span-4 flex flex-col`}>
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-[14px] font-semibold text-slate-900 dark:text-slate-50">
                  {queue.length > 0 ? 'Submission status' : 'Room delegation coverage'}
                </h2>
                <span className="text-[11px] font-medium text-slate-600 dark:text-slate-400">
                  {queue.length > 0 ? `${queue.length} records` : `${rooms.length} rooms`}
                </span>
              </div>
              {statusChartData.length === 0 ? (
                <div className="flex flex-1 flex-col items-center justify-center py-8 text-center">
                  <ClipboardCheck className="h-6 w-6 text-slate-400" />
                  <p className="mt-2 text-[12px] text-slate-600 dark:text-slate-400">
                    No rooms or submissions yet.
                  </p>
                </div>
              ) : (
                <div className="mt-3 flex flex-1 items-center gap-4">
                  <ChartFrame className="h-[140px] w-[140px] shrink-0">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart accessibilityLayer={false}>
                        <Pie
                          data={statusChartData}
                          dataKey="value"
                          nameKey="name"
                          innerRadius={42}
                          outerRadius={62}
                          paddingAngle={2}
                          strokeWidth={0}
                        >
                          {statusChartData.map((d) => (
                            <Cell key={d.key} fill={CHART_COLORS[d.key] || '#94a3b8'} />
                          ))}
                        </Pie>
                        <RechartsTooltip
                          contentStyle={{
                            borderRadius: '8px',
                            border: '1px solid rgba(148,163,184,0.35)',
                            fontSize: '12px',
                          }}
                        />
                      </PieChart>
                    </ResponsiveContainer>
                  </ChartFrame>
                  <div className="min-w-0 flex-1 space-y-2">
                    {statusChartData.map((d) => {
                      const total = statusChartData.reduce((s, x) => s + x.value, 0) || 1;
                      const pct = Math.round((d.value / total) * 100);
                      return (
                        <div key={d.key} className="flex items-center justify-between gap-2 text-[12px]">
                          <span className="flex min-w-0 items-center gap-2 truncate text-slate-700 dark:text-slate-300">
                            <span
                              className="h-2.5 w-2.5 shrink-0 rounded-full"
                              style={{ backgroundColor: CHART_COLORS[d.key] || '#94a3b8' }}
                            />
                            <span className="truncate capitalize">{d.name.toLowerCase()}</span>
                          </span>
                          <span className="shrink-0 font-semibold tabular-nums text-slate-900 dark:text-slate-100">
                            {d.value} <span className="font-normal text-slate-600 dark:text-slate-400">({pct}%)</span>
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>

            {/* Room Owner Delegation Panel */}
            <div className={`${UI_CARD} p-5 lg:col-span-8 flex flex-col gap-4`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-[14px] font-semibold text-slate-900 dark:text-slate-50">
                    Delegate room ownership
                  </h2>
                  <p className="mt-0.5 text-[12px] text-slate-600 dark:text-slate-400">
                    Assign a resource manager to maintain and lock specific rooms.
                  </p>
                </div>
                {ownerAssignments.length > 0 && (
                  <div className="relative">
                    <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-500" />
                    <input
                      type="search"
                      aria-label="Filter assigned room owners"
                      placeholder="Filter owners…"
                      value={ownerSearch}
                      onChange={(e) => setOwnerSearch(e.target.value)}
                      className={`${GOV_CONTROL} h-8 pl-8 w-44`}
                    />
                  </div>
                )}
              </div>

              {isAdmin && (
                <form onSubmit={handleAssignOwner} className="grid grid-cols-1 gap-3 sm:grid-cols-[180px_1fr_auto] items-end">
                  <div>
                    <label htmlFor="ss-owner-room" className="mb-1 block text-[12px] font-medium text-slate-700 dark:text-slate-300">
                      Room
                    </label>
                    <select
                      id="ss-owner-room"
                      value={ownerRoomId}
                      onChange={(e) => setOwnerRoomId(e.target.value)}
                      className={UI_INPUT}
                    >
                      <option value="">Select room…</option>
                      {rooms.map((r) => (
                        <option key={r.room.room_id} value={r.room.room_id}>
                          {r.room.code} · {r.room.room_type}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label htmlFor="ss-owner-email" className="mb-1 block text-[12px] font-medium text-slate-700 dark:text-slate-300">
                      Resource Manager Email
                    </label>
                    <input
                      id="ss-owner-email"
                      type="email"
                      value={ownerEmail}
                      onChange={(e) => setOwnerEmail(e.target.value)}
                      placeholder="manager@institution.edu"
                      className={UI_INPUT}
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={saving || !ownerRoomId || !ownerEmail.trim()}
                    className={UI_PRIMARY_BTN}
                  >
                    <UserPlus className="h-3.5 w-3.5" />
                    Assign Owner
                  </button>
                </form>
              )}

              {/* Current Owners Chip Directory */}
              <div className={`${UI_SURFACE} p-3`}>
                {ownerAssignments.length === 0 ? (
                  <p className="text-[12px] text-slate-600 dark:text-slate-400">
                    No room owners assigned yet. Admins can edit and lock all {rooms.length} rooms directly from the{' '}
                    <button
                      type="button"
                      onClick={() => setTab('rooms')}
                      className="font-medium text-[#533afd] hover:underline dark:text-[#a89aff] cursor-pointer"
                    >
                      My Managed Rooms
                    </button>{' '}
                    tab, or assign department managers above.
                  </p>
                ) : (
                  <div className="flex flex-wrap gap-2 max-h-28 overflow-y-auto">
                    {ownerAssignments.map((a) => (
                      <span
                        key={`${a.room_id}-${a.email}`}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[12px] dark:border-[#2c303a] dark:bg-[#0e1014]"
                      >
                        <span className="font-semibold text-slate-900 dark:text-slate-100">{a.code}</span>
                        <span className="text-slate-600 dark:text-slate-400">· {a.email}</span>
                        {isAdmin && (
                          <button
                            type="button"
                            aria-label={`Remove ${a.email} from room ${a.code}`}
                            onClick={() =>
                              setConfirmState({
                                kind: 'remove_owner',
                                roomId: a.room_id,
                                roomCode: a.code,
                                email: a.email,
                                title: `Remove owner from ${a.code}?`,
                                description: `${a.email} will no longer be able to submit or lock ${a.code} through Self-Service.`,
                                confirmLabel: 'Remove Owner',
                                tone: 'danger',
                              })
                            }
                            className="ml-0.5 rounded p-0.5 text-slate-500 hover:bg-rose-50 hover:text-rose-700 dark:hover:bg-rose-500/20 dark:hover:text-rose-300 cursor-pointer"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        )}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Submissions Queue Card */}
          <div className={`${UI_CARD} overflow-hidden`}>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/90 px-5 py-3.5 dark:border-[#24272e]">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-[14px] font-semibold text-slate-900 dark:text-slate-50">
                  Submissions queue
                </h2>
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium tabular-nums text-slate-700 dark:bg-[#1a1d24] dark:text-slate-300">
                  {filteredQueue.length} of {queue.length}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                  <input
                    type="search"
                    aria-label="Search submissions"
                    placeholder="Search email, room, reason…"
                    value={ui.queueSearch}
                    onChange={(e) => ui.setQueueSearch(e.target.value)}
                    className={`${GOV_CONTROL} h-8 pl-8 w-56`}
                  />
                </div>
                <select
                  aria-label="Filter submissions by entity type"
                  value={ui.queueEntityFilter}
                  onChange={(e) => ui.setQueueEntityFilter(e.target.value)}
                  className={`${GOV_CONTROL} h-8 w-32`}
                >
                  <option value="ALL">All entities</option>
                  <option value="FACULTY">Faculty</option>
                  <option value="ROOM">Rooms</option>
                </select>
                <button
                  type="button"
                  onClick={() => downloadFile('self-service-submissions.json', JSON.stringify(filteredQueue, null, 2), 'application/json')}
                  disabled={filteredQueue.length === 0}
                  className={`${UI_SECONDARY_BTN} h-8 px-2.5 text-[12px]`}
                >
                  <FileJson className="h-3.5 w-3.5" />
                  JSON
                </button>
              </div>
            </div>

            {/* Status Filter Pills */}
            <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-200/70 bg-slate-50/50 px-5 py-2.5 dark:border-[#1e2128] dark:bg-[#12151b]">
              {QUEUE_STATUS_OPTIONS.map((st) => {
                const active = ui.queueStatusFilter === st;
                const count = st === 'ALL' ? queue.length : queue.filter((s) => s.status === st).length;
                return (
                  <button
                    key={st}
                    type="button"
                    onClick={() => ui.setQueueStatusFilter(st)}
                    aria-pressed={active}
                    className={`relative rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors cursor-pointer ${
                      active
                        ? 'bg-[#533afd] text-white'
                        : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-100 dark:border-[#2a2e38] dark:bg-[#0e1014] dark:text-slate-300 dark:hover:bg-[#1a1d24]'
                    }`}
                  >
                    {st === 'ALL' ? 'All statuses' : st.replaceAll('_', ' ')} ({count})
                  </button>
                );
              })}
              {(ui.queueSearch || ui.queueStatusFilter !== 'ALL' || ui.queueEntityFilter !== 'ALL') && (
                <button type="button" onClick={ui.resetQueueFilters} className={UI_GHOST_BTN}>
                  Clear
                </button>
              )}
            </div>

            {filteredQueue.length === 0 ? (
              <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-[#533afd]/10 text-[#533afd] dark:bg-[#533afd]/20 dark:text-[#a89aff]">
                  <ShieldCheck className="h-5 w-5" />
                </div>
                <h3 className="mt-3 text-[14px] font-semibold text-slate-900 dark:text-slate-100">
                  {queue.length === 0 ? 'No submissions in the approval queue yet' : 'No submissions match these filters'}
                </h3>
                <p className="mt-1 max-w-md text-[12px] text-slate-600 dark:text-slate-400">
                  {queue.length === 0
                    ? 'When faculty members confirm workload preferences or room managers lock room profiles, their submissions and unlock requests appear here for auditable review.'
                    : 'Try clearing your search or switching status filters to view all submissions.'}
                </p>
                {queue.length === 0 && (
                  <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
                    <button type="button" onClick={() => setTab('rooms')} className={UI_PRIMARY_BTN}>
                      Review {rooms.length} Managed Rooms
                      <ArrowRight className="h-3.5 w-3.5" />
                    </button>
                    <Link href="/configure?tab=faculty" className={UI_SECONDARY_BTN}>
                      Manage Faculty Directory
                    </Link>
                  </div>
                )}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[13px]">
                  <thead className="border-b border-slate-200/80 bg-slate-50/70 text-[11px] font-medium uppercase tracking-wide text-slate-600 dark:border-[#24272e] dark:bg-[#12151b] dark:text-slate-400">
                    <tr>
                      <th className="w-8 px-4 py-2.5" aria-label="Expand details" />
                      <th className="px-4 py-2.5">Entity</th>
                      <th className="px-4 py-2.5">Owner</th>
                      <th className="px-4 py-2.5">Status</th>
                      <th className="px-4 py-2.5">Updated</th>
                      <th className="px-4 py-2.5">Unlock / Review Note</th>
                      <th className="px-4 py-2.5 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200/70 dark:divide-[#1f232b]">
                    {filteredQueue.map((s) => {
                      const isExpanded = expandedSubmissions.has(s.id);
                      const entityLabel =
                        s.entity_type === 'ROOM' && roomCodeMap.get(s.entity_id)
                          ? `Room ${roomCodeMap.get(s.entity_id)}`
                          : `${s.entity_type} #${s.entity_id}`;
                      return (
                        <React.Fragment key={s.id}>
                          <tr className="hover:bg-slate-50/70 dark:hover:bg-[#14181f]">
                            <td className="px-4 py-3">
                              <button
                                type="button"
                                aria-expanded={isExpanded}
                                aria-label={`Inspect submission ${s.id}`}
                                onClick={() => toggleExpand(setExpandedSubmissions, s.id)}
                                className="rounded p-1 text-slate-600 hover:bg-slate-200/60 dark:text-slate-400 dark:hover:bg-[#1f232b] cursor-pointer"
                              >
                                {isExpanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                              </button>
                            </td>
                            <td className="px-4 py-3 font-medium text-slate-900 dark:text-slate-100">
                              {entityLabel}
                              <span className="ml-1.5 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium tabular-nums text-slate-600 dark:bg-[#1d2129] dark:text-slate-400">
                                r{s.revision}
                              </span>
                              {s.has_approved_snapshot && (
                                <span className="ml-1 rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300">
                                  approved r{s.approved_revision}
                                </span>
                              )}
                            </td>
                            <td className="px-4 py-3 text-slate-700 dark:text-slate-300">{s.owner_email}</td>
                            <td className="px-4 py-3">
                              <StatusPill label={s.status} />
                            </td>
                            <td className="px-4 py-3 text-[12px] text-slate-600 dark:text-slate-400">
                              {formatTs(s.updated_at)}
                            </td>
                            <td className="px-4 py-3 text-[12px] text-slate-700 dark:text-slate-300 max-w-[240px]">
                              {s.unlock_reason ? (
                                <span className="block truncate" title={s.unlock_reason}>
                                  <strong className="font-medium">Unlock:</strong> {s.unlock_reason}
                                </span>
                              ) : s.review_note ? (
                                <span className="block truncate text-slate-600 dark:text-slate-400" title={s.review_note}>
                                  {s.review_note}
                                </span>
                              ) : (
                                <span className="text-slate-500">—</span>
                              )}
                            </td>
                            <td className="px-4 py-3 text-right">
                              {isAdmin ? (
                                <div className="flex flex-wrap items-center justify-end gap-1.5">
                                  <input
                                    type="text"
                                    aria-label={`Review note for submission ${s.id}`}
                                    placeholder="Review note…"
                                    value={reviewNotes[s.id] || ''}
                                    onChange={(e) => setReviewNotes((prev) => ({ ...prev, [s.id]: e.target.value }))}
                                    className={`${GOV_CONTROL} h-7 w-32 px-2 text-[12px]`}
                                  />
                                  {s.status === 'UNLOCK_REQUESTED' && (
                                    <>
                                      <button
                                        type="button"
                                        disabled={saving}
                                        onClick={() => void handleReview(s.id, 'APPROVE_UNLOCK')}
                                        className="h-7 rounded-md bg-emerald-700 px-2.5 text-[11px] font-medium text-white hover:bg-emerald-800 disabled:opacity-45 cursor-pointer"
                                      >
                                        Approve
                                      </button>
                                      <button
                                        type="button"
                                        disabled={saving}
                                        onClick={() =>
                                          setConfirmState({
                                            kind: 'review',
                                            submissionId: s.id,
                                            decision: 'REJECT_UNLOCK',
                                            title: `Reject unlock for ${entityLabel}?`,
                                            description: 'The locked snapshot stays authoritative and the owner must submit a new unlock request if edits are still required.',
                                            confirmLabel: 'Reject Unlock',
                                            tone: 'danger',
                                          })
                                        }
                                        className="h-7 rounded-md bg-rose-600 px-2.5 text-[11px] font-medium text-white hover:bg-rose-700 disabled:opacity-45 cursor-pointer"
                                      >
                                        Reject
                                      </button>
                                    </>
                                  )}
                                  {s.status !== 'LOCKED' && (
                                    <button
                                      type="button"
                                      disabled={saving}
                                      onClick={() =>
                                        setConfirmState({
                                          kind: 'review',
                                          submissionId: s.id,
                                          decision: 'FORCE_LOCK',
                                          title: `Force lock ${entityLabel}?`,
                                          description: 'This locks the current snapshot immediately as approved solver authority until an unlock request is granted.',
                                          confirmLabel: 'Force Lock',
                                          tone: 'primary',
                                        })
                                      }
                                      className="h-7 rounded-md border border-slate-300 bg-white px-2.5 text-[11px] font-medium text-slate-800 hover:bg-slate-100 dark:border-[#343944] dark:bg-[#1a1d24] dark:text-slate-200 dark:hover:bg-[#232730] cursor-pointer"
                                    >
                                      Lock
                                    </button>
                                  )}
                                </div>
                              ) : (
                                <span className="text-[11px] text-slate-500">Read-only (HOD)</span>
                              )}
                            </td>
                          </tr>
                          {isExpanded && (
                            <tr className="bg-slate-50/60 dark:bg-[#11141a]">
                              <td colSpan={7} className="px-6 py-4">
                                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                                  <div className="space-y-1.5 text-[12px]">
                                    <p className="font-semibold text-slate-900 dark:text-slate-100">Lifecycle metadata</p>
                                    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-slate-600 dark:text-slate-400">
                                      <dt>Submitted</dt><dd className="text-slate-800 dark:text-slate-200">{formatTs(s.submitted_at)}</dd>
                                      <dt>Confirmed</dt><dd className="text-slate-800 dark:text-slate-200">{formatTs(s.confirmed_at)}</dd>
                                      <dt>Locked by</dt><dd className="text-slate-800 dark:text-slate-200">{s.locked_by_email || '—'}</dd>
                                      <dt>Reviewed by</dt><dd className="text-slate-800 dark:text-slate-200">{s.reviewed_by_email || '—'}</dd>
                                      <dt>Reviewed at</dt><dd className="text-slate-800 dark:text-slate-200">{formatTs(s.reviewed_at)}</dd>
                                    </dl>
                                  </div>
                                  <div>
                                    <p className="mb-1.5 text-[12px] font-semibold text-slate-900 dark:text-slate-100">
                                      Persisted snapshot payload
                                    </p>
                                    <pre className="max-h-40 overflow-auto rounded-lg border border-slate-200 bg-white p-2.5 text-[11px] text-slate-800 dark:border-[#24272e] dark:bg-[#0a0c0f] dark:text-slate-300">
                                      {JSON.stringify(s.payload_snapshot || {}, null, 2)}
                                    </pre>
                                  </div>
                                </div>
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Audit History Card */}
          <div className={`${UI_CARD} overflow-hidden`}>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200/90 px-5 py-3.5 dark:border-[#24272e]">
              <div className="flex items-center gap-2">
                <Clock className="h-4 w-4 text-slate-600 dark:text-slate-400" />
                <h2 className="text-[14px] font-semibold text-slate-900 dark:text-slate-50">
                  Audit history
                </h2>
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium tabular-nums text-slate-700 dark:bg-[#1a1d24] dark:text-slate-300">
                  {filteredHistory.length}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                  <input
                    type="search"
                    aria-label="Search audit history"
                    placeholder="Filter events…"
                    value={ui.historySearch}
                    onChange={(e) => ui.setHistorySearch(e.target.value)}
                    className={`${GOV_CONTROL} h-8 pl-8 w-44`}
                  />
                </div>
                <select
                  aria-label="Filter audit action"
                  value={ui.historyActionFilter}
                  onChange={(e) => ui.setHistoryActionFilter(e.target.value)}
                  className={`${GOV_CONTROL} h-8 w-44`}
                >
                  <option value="ALL">All actions</option>
                  {historyActions.map((a) => (
                    <option key={a} value={a}>{prettyAction(a)}</option>
                  ))}
                </select>
                {filteredHistory.length > 0 && (
                  <button type="button" onClick={exportHistoryCsv} className={`${UI_SECONDARY_BTN} h-8 px-2.5 text-[12px]`}>
                    <Download className="h-3.5 w-3.5" />
                    CSV
                  </button>
                )}
              </div>
            </div>
            <div className="p-5">
              {filteredHistory.length === 0 ? (
                <p className="text-[12px] text-slate-600 dark:text-slate-400">
                  No self-service lifecycle events recorded yet. Owner assignments, draft saves, locks, and unlock reviews are automatically logged here.
                </p>
              ) : (
                <ul className="divide-y divide-slate-200/70 dark:divide-[#1f232b]">
                  {filteredHistory.slice(0, 40).map((h) => (
                    <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-[12px]">
                      <div className="flex flex-wrap items-center gap-2 min-w-0">
                        <StatusPill label={prettyAction(h.action)} tone="info" />
                        <span className="font-medium text-slate-900 dark:text-slate-100">
                          {h.entity_type} #{h.entity_id}
                        </span>
                        <span className="text-slate-600 dark:text-slate-400">
                          by {h.user_id || 'system'}
                        </span>
                      </div>
                      <span className="shrink-0 tabular-nums text-slate-600 dark:text-slate-400">
                        {formatTs(h.timestamp)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </motion.section>
      )}

      {/* ─── TAB 2: MY MANAGED ROOMS ─── */}
      {tab === 'rooms' && isRoomRole && (
        <motion.section
          key="ss-tab-rooms"
          initial={prefersReduced ? false : { opacity: 0.72, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.18 }}
          className="space-y-4"
        >
          {/* Compact Room KPIs */}
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <KpiTile
              label="Total Rooms"
              value={rooms.length}
              hint={`${availableRoomsCount} active in solver`}
              icon={<Building2 className="h-4 w-4" />}
              tone="indigo"
            />
            <KpiTile
              label="Locked & Verified"
              value={lockedRoomsCount}
              hint={`${rooms.length - lockedRoomsCount} editable`}
              icon={<Lock className="h-4 w-4" />}
              tone="success"
            />
            <KpiTile
              label="Owner Assigned"
              value={assignedRoomsCount}
              hint={`${rooms.length - assignedRoomsCount} unassigned`}
              icon={<Users className="h-4 w-4" />}
              tone="info"
            />
            <KpiTile
              label="GPU Capable"
              value={rooms.filter((r) => r.room.gpu_capable).length}
              hint="Specialized lab rooms"
              icon={<Cpu className="h-4 w-4" />}
              tone="warning"
            />
          </div>

          {/* Filter Toolbar */}
          <div className={`${UI_CARD} flex flex-wrap items-center justify-between gap-2.5 p-3.5`}>
            <div className="flex flex-wrap items-center gap-2 flex-1">
              <div className="relative min-w-[200px] flex-1 max-w-[260px]">
                <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-500" />
                <input
                  type="search"
                  aria-label="Search rooms"
                  placeholder="Search code, block, owner…"
                  value={ui.roomSearch}
                  onChange={(e) => ui.setRoomSearch(e.target.value)}
                  className={`${UI_INPUT} pl-8`}
                />
              </div>
              <select
                aria-label="Filter rooms by type"
                value={ui.roomTypeFilter}
                onChange={(e) => ui.setRoomTypeFilter(e.target.value)}
                className={`${GOV_CONTROL} w-36`}
              >
                <option value="ALL">All types</option>
                {roomTypes.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
              <select
                aria-label="Filter rooms by block"
                value={ui.roomBlockFilter}
                onChange={(e) => ui.setRoomBlockFilter(e.target.value)}
                className={`${GOV_CONTROL} w-48`}
              >
                <option value="ALL">All blocks</option>
                {roomBlocks.map((b) => <option key={b} value={b}>{b}</option>)}
              </select>
              <select
                aria-label="Filter rooms by status"
                value={ui.roomStatusFilter}
                onChange={(e) => ui.setRoomStatusFilter(e.target.value)}
                className={`${GOV_CONTROL} w-36`}
              >
                <option value="ALL">All statuses</option>
                {QUEUE_STATUS_OPTIONS.filter((s) => s !== 'ALL').map((s) => (
                  <option key={s} value={s}>{s.replaceAll('_', ' ')}</option>
                ))}
              </select>
              <select
                aria-label="Filter rooms by ownership"
                value={ui.roomOwnerFilter}
                onChange={(e) => ui.setRoomOwnerFilter(e.target.value as 'ALL' | 'ASSIGNED' | 'UNASSIGNED')}
                className={`${GOV_CONTROL} w-32`}
              >
                <option value="ALL">Any owner</option>
                <option value="ASSIGNED">Assigned</option>
                <option value="UNASSIGNED">Unassigned</option>
              </select>
              {(ui.roomSearch || ui.roomTypeFilter !== 'ALL' || ui.roomBlockFilter !== 'ALL' || ui.roomStatusFilter !== 'ALL' || ui.roomOwnerFilter !== 'ALL') && (
                <button type="button" onClick={ui.resetRoomFilters} className={UI_GHOST_BTN}>
                  Clear
                </button>
              )}
            </div>
            <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-100 p-0.5 dark:border-[#2a2e38] dark:bg-[#16191f]">
              <button
                type="button"
                aria-label="Table view"
                aria-pressed={ui.roomView === 'table'}
                onClick={() => ui.setRoomView('table')}
                className={`rounded-md p-1.5 cursor-pointer ${
                  ui.roomView === 'table'
                    ? 'bg-white text-slate-900 shadow-sm dark:bg-[#0e1014] dark:text-white'
                    : 'text-slate-600 dark:text-slate-400'
                }`}
              >
                <List className="h-4 w-4" />
              </button>
              <button
                type="button"
                aria-label="Card view"
                aria-pressed={ui.roomView === 'cards'}
                onClick={() => ui.setRoomView('cards')}
                className={`rounded-md p-1.5 cursor-pointer ${
                  ui.roomView === 'cards'
                    ? 'bg-white text-slate-900 shadow-sm dark:bg-[#0e1014] dark:text-white'
                    : 'text-slate-600 dark:text-slate-400'
                }`}
              >
                <LayoutGrid className="h-4 w-4" />
              </button>
            </div>
          </div>

          {filteredRooms.length === 0 ? (
            <div className={`${UI_CARD} p-10 text-center`}>
              <Building2 className="mx-auto h-6 w-6 text-slate-400" />
              <p className="mt-2 text-[13px] font-medium text-slate-800 dark:text-slate-200">
                {rooms.length === 0 ? 'No rooms are currently assigned to your account.' : 'No rooms match your filters.'}
              </p>
              <p className="mt-1 text-[12px] text-slate-600 dark:text-slate-400">
                {rooms.length === 0
                  ? 'Ask an institution administrator to delegate room ownership from the Approval Queue.'
                  : 'Clear filters to view all rooms.'}
              </p>
            </div>
          ) : ui.roomView === 'table' ? (
            <div className={`${UI_CARD} overflow-hidden`}>
              {/* Sticky Bulk Action Bar when rooms selected */}
              {selectedRoomIds.size > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#533afd]/20 bg-[#533afd]/5 px-5 py-2.5 text-[12px] dark:border-[#7865ff]/30 dark:bg-[#533afd]/15">
                  <span className="font-semibold text-slate-900 dark:text-white">
                    {selectedRoomIds.size} room(s) selected
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void handleBulkRoomAction('submit')}
                      className={`${UI_SECONDARY_BTN} h-7 px-2.5 text-[12px]`}
                    >
                      Bulk Submit
                    </button>
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => void handleBulkRoomAction('confirm')}
                      className="inline-flex h-7 items-center gap-1 rounded-md bg-emerald-700 px-2.5 text-[12px] font-medium text-white hover:bg-emerald-800 disabled:opacity-45 cursor-pointer"
                    >
                      <Lock className="h-3 w-3" />
                      Bulk Lock
                    </button>
                    <button
                      type="button"
                      onClick={() => setSelectedRoomIds(new Set())}
                      className={`${UI_GHOST_BTN} h-7 px-2 text-[12px]`}
                    >
                      Clear
                    </button>
                  </div>
                </div>
              )}
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[13px]">
                  <thead className="border-b border-slate-200/80 bg-slate-50/70 text-[11px] font-medium uppercase tracking-wide text-slate-600 dark:border-[#24272e] dark:bg-[#12151b] dark:text-slate-400">
                    <tr>
                      <th className="w-9 px-4 py-2.5">
                        <input
                          type="checkbox"
                          aria-label="Select all visible unlocked rooms"
                          checked={
                            filteredRooms.some((r) => !r.is_locked) &&
                            filteredRooms.filter((r) => !r.is_locked).every((r) => selectedRoomIds.has(r.room.room_id))
                          }
                          onChange={(e) => {
                            const unlocked = filteredRooms.filter((r) => !r.is_locked).map((r) => r.room.room_id);
                            setSelectedRoomIds(e.target.checked ? new Set(unlocked) : new Set());
                          }}
                          className="rounded border-slate-300"
                        />
                      </th>
                      <th className="w-8 px-2 py-2.5" aria-label="Expand room details" />
                      <th className="px-4 py-2.5">Room</th>
                      <th className="px-4 py-2.5">Type &amp; Spec</th>
                      <th className="px-4 py-2.5">Block</th>
                      <th className="px-4 py-2.5">Owners</th>
                      <th className="px-4 py-2.5">Status</th>
                      <th className="px-4 py-2.5 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200/70 dark:divide-[#1f232b]">
                    {filteredRooms.map((item) => {
                      const rStatus = item.submission?.status || 'DRAFT';
                      const expanded = expandedRooms.has(item.room.room_id);
                      const unlockOpen = unlockOpenRoom === item.room.room_id;
                      const historyList = roomHistory[item.room.room_id] || [];
                      const historyBusy = roomHistoryLoading.has(item.room.room_id);
                      return (
                        <React.Fragment key={item.room.room_id}>
                          <tr className="hover:bg-slate-50/70 dark:hover:bg-[#14181f]">
                            <td className="px-4 py-2.5">
                              <input
                                type="checkbox"
                                disabled={item.is_locked}
                                aria-label={`Select room ${item.room.code}`}
                                checked={selectedRoomIds.has(item.room.room_id)}
                                onChange={(e) => {
                                  setSelectedRoomIds((prev) => {
                                    const next = new Set(prev);
                                    if (e.target.checked) next.add(item.room.room_id);
                                    else next.delete(item.room.room_id);
                                    return next;
                                  });
                                }}
                                className="rounded border-slate-300 disabled:opacity-30"
                              />
                            </td>
                            <td className="px-2 py-2.5">
                              <button
                                type="button"
                                aria-expanded={expanded}
                                aria-label={`Inspect room ${item.room.code}`}
                                onClick={() => void toggleExpandRoom(item.room.room_id)}
                                className="rounded p-1 text-slate-600 hover:bg-slate-200/60 dark:text-slate-400 dark:hover:bg-[#1f232b] cursor-pointer"
                              >
                                {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                              </button>
                            </td>
                            <td className="px-4 py-2.5">
                              <div className="flex items-center gap-2">
                                <span
                                  className={`h-2 w-2 rounded-full ${item.room.is_available ? 'bg-emerald-500' : 'bg-rose-500'}`}
                                  title={item.room.is_available ? 'Available' : 'Unavailable'}
                                />
                                <span className="font-semibold text-slate-900 dark:text-slate-100">{item.room.code}</span>
                                {item.room.gpu_capable && (
                                  <span className="rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-medium text-violet-800 dark:bg-violet-500/20 dark:text-violet-200">
                                    GPU
                                  </span>
                                )}
                              </div>
                            </td>
                            <td className="px-4 py-2.5 text-[12px] text-slate-700 dark:text-slate-300">
                              <span className="capitalize">{item.room.room_type.replaceAll('_', ' ')}</span>
                              <span className="text-slate-500"> · </span>
                              <span className="tabular-nums font-medium">{item.room.capacity} seats</span>
                            </td>
                            <td className="px-4 py-2.5 text-[12px] text-slate-600 dark:text-slate-400 max-w-[220px] truncate">
                              {item.room.block}
                            </td>
                            <td className="px-4 py-2.5">
                              {item.owners.length === 0 ? (
                                <span className="text-[12px] text-slate-500">Unassigned</span>
                              ) : (
                                <div className="flex flex-wrap gap-1">
                                  {item.owners.map((email) => (
                                    <span
                                      key={email}
                                      className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-700 dark:bg-[#1e222b] dark:text-slate-300"
                                    >
                                      {email}
                                      {isAdmin && (
                                        <button
                                          type="button"
                                          aria-label={`Remove ${email} from ${item.room.code}`}
                                          onClick={() =>
                                            setConfirmState({
                                              kind: 'remove_owner',
                                              roomId: item.room.room_id,
                                              roomCode: item.room.code,
                                              email,
                                              title: `Remove owner from ${item.room.code}?`,
                                              description: `${email} will lose self-service ownership of ${item.room.code}.`,
                                              confirmLabel: 'Remove Owner',
                                              tone: 'danger',
                                            })
                                          }
                                          className="text-slate-500 hover:text-rose-600 cursor-pointer"
                                        >
                                          <X className="h-3 w-3" />
                                        </button>
                                      )}
                                    </span>
                                  ))}
                                </div>
                              )}
                            </td>
                            <td className="px-4 py-2.5">
                              <StatusPill label={rStatus} icon={item.is_locked ? <Lock className="h-3 w-3" /> : undefined} />
                            </td>
                            <td className="px-4 py-2.5 text-right">
                              {!item.is_locked ? (
                                <div className="inline-flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    disabled={saving}
                                    onClick={() => void handleRoomAction(item.room.room_id, 'submit')}
                                    className={`${UI_SECONDARY_BTN} h-7 px-2.5 text-[12px]`}
                                  >
                                    Submit
                                  </button>
                                  <button
                                    type="button"
                                    disabled={saving}
                                    onClick={() =>
                                      setConfirmState({
                                        kind: 'room_lock',
                                        roomId: item.room.room_id,
                                        roomCode: item.room.code,
                                        title: `Confirm & lock ${item.room.code}?`,
                                        description: 'Once locked, room edits via Data Management or bulk import require an approved unlock request.',
                                        confirmLabel: 'Confirm & Lock',
                                        tone: 'success',
                                      })
                                    }
                                    className="inline-flex h-7 items-center gap-1 rounded-md bg-emerald-700 px-2.5 text-[12px] font-medium text-white hover:bg-emerald-800 disabled:opacity-45 cursor-pointer"
                                  >
                                    <Lock className="h-3 w-3" />
                                    Lock
                                  </button>
                                </div>
                              ) : (
                                <button
                                  type="button"
                                  disabled={rStatus === 'UNLOCK_REQUESTED'}
                                  onClick={() => setUnlockOpenRoom(unlockOpen ? null : item.room.room_id)}
                                  className="inline-flex h-7 items-center gap-1 rounded-md bg-amber-600 px-2.5 text-[12px] font-medium text-white hover:bg-amber-700 disabled:opacity-45 cursor-pointer"
                                >
                                  <Unlock className="h-3 w-3" />
                                  {rStatus === 'UNLOCK_REQUESTED' ? 'Pending' : 'Unlock'}
                                </button>
                              )}
                            </td>
                          </tr>
                          {unlockOpen && (
                            <tr className="bg-amber-50/50 dark:bg-amber-500/5">
                              <td colSpan={8} className="px-6 py-3">
                                <div className="flex flex-wrap items-center gap-2">
                                  <input
                                    type="text"
                                    aria-label={`Unlock reason for ${item.room.code}`}
                                    placeholder="Explain why this locked room needs correction (min 3 chars)…"
                                    value={roomReasons[item.room.room_id] || ''}
                                    onChange={(e) => setRoomReasons((prev) => ({ ...prev, [item.room.room_id]: e.target.value }))}
                                    className={`${UI_INPUT} flex-1 min-w-[260px]`}
                                  />
                                  <button
                                    type="button"
                                    disabled={saving || (roomReasons[item.room.room_id] || '').trim().length < 3}
                                    onClick={() => void handleRoomAction(item.room.room_id, 'request-unlock', { reason: roomReasons[item.room.room_id] })}
                                    className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-amber-600 px-3.5 text-[13px] font-medium text-white hover:bg-amber-700 disabled:opacity-45 cursor-pointer"
                                  >
                                    Send Request
                                  </button>
                                </div>
                              </td>
                            </tr>
                          )}
                          {expanded && (
                            <tr className="bg-slate-50/70 dark:bg-[#11141a]">
                              <td colSpan={8} className="px-6 py-4">
                                <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
                                  {/* Col 1: Room Specifications & Snapshot State */}
                                  <div className={`${UI_CARD} p-3.5 space-y-2`}>
                                    <div className="flex items-center justify-between gap-2">
                                      <h4 className="text-[12px] font-semibold text-slate-900 dark:text-white">
                                        Room governance summary
                                      </h4>
                                      <Link
                                        href="/configure?tab=rooms"
                                        className="text-[11px] font-medium text-[#533afd] hover:underline dark:text-[#a89aff]"
                                      >
                                        Edit specs →
                                      </Link>
                                    </div>
                                    <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-[12px]">
                                      <div><dt className="text-slate-600 dark:text-slate-400">Room ID</dt><dd className="font-medium tabular-nums">#{item.room.room_id}</dd></div>
                                      <div><dt className="text-slate-600 dark:text-slate-400">Floor</dt><dd className="font-medium">{item.room.floor ?? '—'}</dd></div>
                                      <div><dt className="text-slate-600 dark:text-slate-400">Solver active</dt><dd className="font-medium">{item.room.is_available ? 'Yes' : 'Offline'}</dd></div>
                                      <div><dt className="text-slate-600 dark:text-slate-400">GPU ready</dt><dd className="font-medium">{item.room.gpu_capable ? 'Yes' : 'No'}</dd></div>
                                      <div><dt className="text-slate-600 dark:text-slate-400">Revision</dt><dd className="font-medium tabular-nums">{item.submission ? `r${item.submission.revision}` : 'Not submitted'}</dd></div>
                                      <div><dt className="text-slate-600 dark:text-slate-400">Locked by</dt><dd className="truncate font-medium">{item.submission?.locked_by_email || '—'}</dd></div>
                                    </dl>
                                    {item.submission?.review_note && (
                                      <p className="rounded bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900 dark:bg-amber-500/10 dark:text-amber-200">
                                        <strong>Review note:</strong> {item.submission.review_note}
                                      </p>
                                    )}
                                  </div>

                                  {/* Col 2: Inline Owner Delegation */}
                                  <div className={`${UI_CARD} p-3.5 space-y-2.5`}>
                                    <h4 className="text-[12px] font-semibold text-slate-900 dark:text-white">
                                      Room owners ({item.owners.length})
                                    </h4>
                                    {item.owners.length === 0 ? (
                                      <p className="text-[11px] text-slate-600 dark:text-slate-400">
                                        Unassigned. Delegate this room to a resource manager so they can verify and lock capacity and availability.
                                      </p>
                                    ) : (
                                      <div className="flex flex-wrap gap-1.5">
                                        {item.owners.map((email) => (
                                          <span
                                            key={email}
                                            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] dark:border-[#2c303a] dark:bg-[#161920]"
                                          >
                                            {email}
                                            {isAdmin && (
                                              <button
                                                type="button"
                                                aria-label={`Remove owner ${email} from ${item.room.code}`}
                                                onClick={() =>
                                                  setConfirmState({
                                                    kind: 'remove_owner',
                                                    roomId: item.room.room_id,
                                                    roomCode: item.room.code,
                                                    email,
                                                    title: `Remove owner from ${item.room.code}?`,
                                                    description: `${email} will lose self-service ownership of ${item.room.code}.`,
                                                    confirmLabel: 'Remove Owner',
                                                    tone: 'danger',
                                                  })
                                                }
                                                className="text-slate-500 hover:text-rose-600 cursor-pointer"
                                              >
                                                <X className="h-3 w-3" />
                                              </button>
                                            )}
                                          </span>
                                        ))}
                                      </div>
                                    )}
                                    {isAdmin && (
                                      <div className="flex items-center gap-1.5 pt-1">
                                        <input
                                          type="email"
                                          aria-label={`Assign owner email for room ${item.room.code}`}
                                          placeholder="manager@institution.edu"
                                          value={inlineOwnerEmails[item.room.room_id] || ''}
                                          onChange={(e) => setInlineOwnerEmails((prev) => ({ ...prev, [item.room.room_id]: e.target.value }))}
                                          className={`${UI_INPUT} h-8 flex-1 text-[12px]`}
                                        />
                                        <button
                                          type="button"
                                          disabled={saving || !(inlineOwnerEmails[item.room.room_id] || '').trim()}
                                          onClick={() => void handleInlineAssignOwner(item.room.room_id)}
                                          className={`${UI_PRIMARY_BTN} h-8 px-2.5 text-[12px]`}
                                        >
                                          Assign
                                        </button>
                                      </div>
                                    )}
                                  </div>

                                  {/* Col 3: Room Audit Trail */}
                                  <div className={`${UI_CARD} p-3.5 space-y-2`}>
                                    <h4 className="text-[12px] font-semibold text-slate-900 dark:text-white">
                                      Recent room activity
                                    </h4>
                                    {historyBusy ? (
                                      <p className="text-[11px] text-slate-600 dark:text-slate-400">Loading history…</p>
                                    ) : historyList.length === 0 ? (
                                      <p className="text-[11px] text-slate-600 dark:text-slate-400">
                                        No lifecycle events recorded for {item.room.code} yet. Submit, lock, or assign an owner to create an audit entry.
                                      </p>
                                    ) : (
                                      <ul className="space-y-1.5 max-h-32 overflow-y-auto text-[11px]">
                                        {historyList.map((h) => (
                                          <li key={h.id} className="flex items-center justify-between gap-2">
                                            <span className="truncate text-slate-700 dark:text-slate-300">
                                              <strong className="font-medium">{prettyAction(h.action)}</strong> · {h.user_id || 'system'}
                                            </span>
                                            <span className="shrink-0 tabular-nums text-slate-500">{formatTs(h.timestamp)}</span>
                                          </li>
                                        ))}
                                      </ul>
                                    )}
                                  </div>
                                </div>
                              </td>
                            </tr>
                          )}
                        </React.Fragment>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div className="flex items-center justify-between border-t border-slate-200/80 px-5 py-2.5 text-[12px] text-slate-600 dark:border-[#24272e] dark:text-slate-400">
                <span>Showing {filteredRooms.length} of {rooms.length} rooms</span>
                <Link href="/configure?tab=rooms" className="font-medium text-[#533afd] hover:underline dark:text-[#a89aff]">
                  Edit room specs in Data Management
                </Link>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
              {filteredRooms.map((item) => {
                const rStatus = item.submission?.status || 'DRAFT';
                return (
                  <article key={item.room.room_id} className={`${UI_CARD} flex flex-col justify-between gap-4 p-4`}>
                    <div>
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <h3 className="flex items-center gap-2 text-[14px] font-semibold text-slate-900 dark:text-white">
                            <span className={`h-2 w-2 rounded-full ${item.room.is_available ? 'bg-emerald-500' : 'bg-rose-500'}`} />
                            {item.room.code}
                            {item.room.gpu_capable && (
                              <span className="rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-medium text-violet-800 dark:bg-violet-500/20 dark:text-violet-200">
                                GPU
                              </span>
                            )}
                          </h3>
                          <p className="mt-0.5 text-[12px] text-slate-600 dark:text-slate-400 capitalize">
                            {item.room.room_type.replaceAll('_', ' ')} · {item.room.capacity} seats
                          </p>
                        </div>
                        <StatusPill label={rStatus} />
                      </div>
                      <p className="mt-2 truncate text-[12px] text-slate-600 dark:text-slate-400">{item.room.block}</p>
                      <p className="mt-1 text-[11px] text-slate-600 dark:text-slate-400">
                        Owners: {item.owners.join(', ') || 'Unassigned'}
                      </p>
                    </div>
                    {!item.is_locked ? (
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() => void handleRoomAction(item.room.room_id, 'submit')}
                          className={`${UI_SECONDARY_BTN} h-8 flex-1 text-[12px]`}
                        >
                          Submit
                        </button>
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() =>
                            setConfirmState({
                              kind: 'room_lock',
                              roomId: item.room.room_id,
                              roomCode: item.room.code,
                              title: `Confirm & lock ${item.room.code}?`,
                              description: 'Once locked, edits require an approved unlock request.',
                              confirmLabel: 'Confirm & Lock',
                              tone: 'success',
                            })
                          }
                          className="inline-flex h-8 flex-1 items-center justify-center gap-1 rounded-lg bg-emerald-700 text-[12px] font-medium text-white hover:bg-emerald-800 disabled:opacity-45 cursor-pointer"
                        >
                          <Lock className="h-3 w-3" />
                          Lock
                        </button>
                      </div>
                    ) : (
                      <div className="flex items-center gap-2">
                        <input
                          type="text"
                          aria-label={`Unlock reason for ${item.room.code}`}
                          placeholder="Unlock reason…"
                          value={roomReasons[item.room.room_id] || ''}
                          onChange={(e) => setRoomReasons((prev) => ({ ...prev, [item.room.room_id]: e.target.value }))}
                          className={`${UI_INPUT} h-8 flex-1 text-[12px]`}
                        />
                        <button
                          type="button"
                          disabled={rStatus === 'UNLOCK_REQUESTED' || (roomReasons[item.room.room_id] || '').trim().length < 3}
                          onClick={() => void handleRoomAction(item.room.room_id, 'request-unlock', { reason: roomReasons[item.room.room_id] })}
                          className="h-8 rounded-lg bg-amber-600 px-3 text-[12px] font-medium text-white hover:bg-amber-700 disabled:opacity-45 cursor-pointer"
                        >
                          Request
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </motion.section>
      )}

      {/* ─── TAB 3: MY FACULTY PROFILE ─── */}
      {tab === 'faculty' && (
        <motion.section
          key="ss-tab-faculty"
          initial={prefersReduced ? false : { opacity: 0.72, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.18 }}
          className="space-y-4"
        >
          {!facultyLoaded && loading ? (
            <div className={`${UI_CARD} p-8 text-center text-[13px] text-slate-600 dark:text-slate-400`}>
              Loading faculty profile…
            </div>
          ) : !facultyState ? (
            <div className={`${UI_CARD} p-8`}>
              <div className="mx-auto flex max-w-lg flex-col items-center text-center">
                <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-[#533afd]/10 text-[#533afd] dark:bg-[#533afd]/20 dark:text-[#a89aff]">
                  <UserCheck className="h-6 w-6" />
                </div>
                <h2 className="mt-4 text-[16px] font-semibold text-slate-900 dark:text-white">
                  No faculty profile linked to this account
                </h2>
                <p className="mt-1.5 text-[13px] leading-5 text-slate-600 dark:text-slate-400">
                  Self-service links automatically when a signed-in email matches a faculty record in the active institution. Faculty use this view to submit workload caps, subject preferences, and weekly availability before locking.
                </p>
                <div className="mt-5 grid w-full grid-cols-1 gap-2.5 text-left sm:grid-cols-3">
                  <div className={`${UI_SURFACE} p-3`}>
                    <p className="text-[12px] font-semibold text-slate-900 dark:text-slate-100">1. Match email</p>
                    <p className="mt-0.5 text-[11px] text-slate-600 dark:text-slate-400">Ensure faculty email matches login email.</p>
                  </div>
                  <div className={`${UI_SURFACE} p-3`}>
                    <p className="text-[12px] font-semibold text-slate-900 dark:text-slate-100">2. Submit prefs</p>
                    <p className="mt-0.5 text-[11px] text-slate-600 dark:text-slate-400">Set caps, subjects, and availability grid.</p>
                  </div>
                  <div className={`${UI_SURFACE} p-3`}>
                    <p className="text-[12px] font-semibold text-slate-900 dark:text-slate-100">3. Lock inputs</p>
                    <p className="mt-0.5 text-[11px] text-slate-600 dark:text-slate-400">Freezes record against silent bulk overwrites.</p>
                  </div>
                </div>
                <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
                  <Link href="/configure?tab=faculty" className={UI_PRIMARY_BTN}>
                    Open Faculty Directory
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                  {canReviewRead && (
                    <button type="button" onClick={() => setTab('admin')} className={UI_SECONDARY_BTN}>
                      Back to Approval Queue
                    </button>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              {/* Profile Header Banner */}
              <div className={`${UI_CARD} p-5`}>
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div>
                    <div className="flex flex-wrap items-center gap-2.5">
                      <h2 className="text-[18px] font-semibold text-slate-900 dark:text-white">
                        {facultyState.profile.name}
                      </h2>
                      <StatusPill
                        label={facultyStatus}
                        icon={facultyState.is_locked ? <Lock className="h-3 w-3" /> : <Clock className="h-3 w-3" />}
                      />
                      {facultyDirty && <StatusPill label="Unsaved changes" tone="warning" />}
                    </div>
                    <p className="mt-1 text-[12px] text-slate-600 dark:text-slate-400">
                      {facultyState.profile.email} · {facultyState.profile.designation}
                      {facultyState.profile.employee_id ? ` · ID ${facultyState.profile.employee_id}` : ''}
                      {facultyState.submission ? ` · Revision r${facultyState.submission.revision}` : ''}
                    </p>
                    {facultyState.submission?.has_approved_snapshot && !facultyState.is_locked && (
                      <p className="mt-1.5 text-[12px] text-indigo-700 dark:text-indigo-300">
                        Approved snapshot r{facultyState.submission.approved_revision} remains active for generation until you re-confirm and lock your draft.
                      </p>
                    )}
                    {facultyState.submission?.review_note && (
                      <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-[12px] text-amber-900 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200">
                        <strong>Reviewer note:</strong> {facultyState.submission.review_note}
                      </p>
                    )}
                  </div>

                  {!facultyState.is_locked ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() => void handleSaveFaculty()}
                        className={UI_SECONDARY_BTN}
                      >
                        Save Draft
                      </button>
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() => void handleFacultyAction('submit', { confirm_and_lock: false })}
                        className={UI_PRIMARY_BTN}
                      >
                        Submit
                      </button>
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() =>
                          setConfirmState({
                            kind: 'faculty_lock',
                            title: 'Confirm & lock your profile?',
                            description: 'Your workload caps, subject preferences, and availability will become authoritative solver inputs. Subsequent changes require an admin unlock.',
                            confirmLabel: 'Confirm & Lock',
                            tone: 'success',
                          })
                        }
                        className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-emerald-700 px-3.5 text-[13px] font-medium text-white hover:bg-emerald-800 disabled:opacity-45 cursor-pointer"
                      >
                        <Lock className="h-3.5 w-3.5" />
                        Confirm &amp; Lock
                      </button>
                    </div>
                  ) : null}
                </div>

                {/* Workload Caps + Live Capacity Bar */}
                <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-4">
                  <label className="block text-[12px] font-medium text-slate-700 dark:text-slate-300">
                    Max Hours / Week
                    <input
                      type="number"
                      min={1}
                      max={168}
                      disabled={facultyState.is_locked}
                      value={maxWeekly}
                      onChange={(e) => setMaxWeekly(Number(e.target.value))}
                      className={`${UI_INPUT} mt-1 tabular-nums`}
                    />
                  </label>
                  <label className="block text-[12px] font-medium text-slate-700 dark:text-slate-300">
                    Max Daily Classes
                    <input
                      type="number"
                      min={1}
                      max={24}
                      disabled={facultyState.is_locked}
                      value={maxDaily}
                      onChange={(e) => setMaxDaily(Number(e.target.value))}
                      className={`${UI_INPUT} mt-1 tabular-nums`}
                    />
                  </label>
                  <label className="block text-[12px] font-medium text-slate-700 dark:text-slate-300">
                    Relief Hours
                    <input
                      type="number"
                      min={0}
                      max={maxWeekly}
                      disabled={facultyState.is_locked}
                      value={reliefHours}
                      onChange={(e) => setReliefHours(Number(e.target.value))}
                      className={`${UI_INPUT} mt-1 tabular-nums`}
                    />
                  </label>
                  <div className={`${UI_SURFACE} p-3 flex flex-col justify-center`}>
                    <span className="text-[11px] font-medium text-slate-600 dark:text-slate-400">
                      Net teaching capacity
                    </span>
                    <strong className="mt-0.5 text-[18px] font-semibold tabular-nums text-slate-900 dark:text-white">
                      {netWeeklyTeaching} hrs / wk
                    </strong>
                    <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-[#252a34]">
                      <div
                        className="h-full rounded-full bg-[#533afd]"
                        style={{ width: `${Math.min(100, (netWeeklyTeaching / Math.max(1, maxWeekly)) * 100)}%` }}
                      />
                    </div>
                  </div>
                </div>

                {/* Unlock Request when Locked */}
                {facultyState.is_locked && (
                  <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50/70 p-4 dark:border-amber-500/30 dark:bg-amber-500/10">
                    <p className="text-[13px] font-semibold text-amber-900 dark:text-amber-200">
                      {facultyStatus === 'UNLOCK_REQUESTED'
                        ? 'Unlock request pending administrator review'
                        : 'Profile is locked — request an unlock to edit'}
                    </p>
                    <div className="mt-2.5 flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        aria-label="Request unlock reason"
                        disabled={facultyStatus === 'UNLOCK_REQUESTED'}
                        value={unlockReason}
                        onChange={(e) => setUnlockReason(e.target.value)}
                        placeholder="Explain why the locked submission needs correction…"
                        className={`${UI_INPUT} flex-1 min-w-[260px]`}
                      />
                      <button
                        type="button"
                        disabled={saving || facultyStatus === 'UNLOCK_REQUESTED' || unlockReason.trim().length < 3}
                        onClick={() => void handleFacultyAction('request-unlock', { reason: unlockReason })}
                        className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-amber-600 px-3.5 text-[13px] font-medium text-white hover:bg-amber-700 disabled:opacity-45 cursor-pointer"
                      >
                        <Unlock className="h-3.5 w-3.5" />
                        Request Unlock
                      </button>
                    </div>
                  </div>
                )}
              </div>

              {/* Weekly Availability Matrix */}
              <div className={`${UI_CARD} p-5`}>
                <WeeklyAvailabilityMatrix
                  value={availability}
                  onChange={setAvailability}
                  disabled={facultyState.is_locked}
                />
              </div>

              {/* Subject Preferences */}
              <div className={`${UI_CARD} p-5 space-y-3`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-[14px] font-semibold text-slate-900 dark:text-white">
                      Subject preferences
                    </h3>
                    <p className="text-[12px] text-slate-600 dark:text-slate-400">
                      {selectedPrefs.length} selected of {facultyState.available_subjects.length} subjects
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="relative">
                      <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
                      <input
                        type="search"
                        aria-label="Search subjects"
                        placeholder="Search code or title…"
                        value={prefSearch}
                        onChange={(e) => setPrefSearch(e.target.value)}
                        className={`${GOV_CONTROL} h-8 pl-8 w-52`}
                      />
                    </div>
                    {!facultyState.is_locked && selectedPrefs.length > 0 && (
                      <button type="button" onClick={() => setSelectedPrefs([])} className={UI_GHOST_BTN}>
                        Clear all
                      </button>
                    )}
                  </div>
                </div>
                <fieldset disabled={facultyState.is_locked} className="max-h-64 overflow-y-auto pr-1">
                  <legend className="sr-only">Subject Preferences</legend>
                  <div className="flex flex-wrap gap-2">
                    {filteredSubjects.map((sub) => {
                      const active = selectedPrefs.includes(sub.code);
                      return (
                        <button
                          key={sub.code}
                          type="button"
                          aria-pressed={active}
                          onClick={() =>
                            setSelectedPrefs((prev) =>
                              prev.includes(sub.code) ? prev.filter((c) => c !== sub.code) : [...prev, sub.code],
                            )
                          }
                          className={`rounded-lg border px-2.5 py-1.5 text-[12px] font-medium transition-colors cursor-pointer disabled:cursor-not-allowed disabled:opacity-60 ${
                            active
                              ? 'border-[#533afd] bg-[#533afd] text-white'
                              : 'border-slate-200 bg-white text-slate-700 hover:border-[#533afd]/50 dark:border-[#2a2e38] dark:bg-[#14171c] dark:text-slate-200'
                          }`}
                        >
                          <span className="font-semibold">{sub.code}</span>
                          <span className={active ? 'text-white/85' : 'text-slate-500'}> — {sub.name}</span>
                        </button>
                      );
                    })}
                  </div>
                </fieldset>
              </div>

              {/* Personal Audit History */}
              <div className={`${UI_CARD} p-5`}>
                <h3 className="text-[14px] font-semibold text-slate-900 dark:text-white mb-3">
                  Personal lifecycle history
                </h3>
                {facultyState.history.length === 0 ? (
                  <p className="text-[12px] text-slate-600 dark:text-slate-400">No lifecycle events yet.</p>
                ) : (
                  <ul className="divide-y divide-slate-200/70 dark:divide-[#1f232b]">
                    {facultyState.history.map((h) => (
                      <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-[12px]">
                        <span className="flex items-center gap-2">
                          <StatusPill label={prettyAction(h.action)} tone="info" />
                          <span className="text-slate-600 dark:text-slate-400">{h.user_id || 'system'}</span>
                        </span>
                        <span className="tabular-nums text-slate-600 dark:text-slate-400">{formatTs(h.timestamp)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </motion.section>
      )}

      <ConfirmDialog
        open={Boolean(confirmState)}
        title={confirmState?.title || ''}
        description={confirmState?.description || ''}
        confirmLabel={confirmState?.confirmLabel || 'Confirm'}
        confirmTone={confirmState?.tone || 'primary'}
        busy={saving}
        onConfirm={() => void executeConfirm()}
        onCancel={() => setConfirmState(null)}
      />
    </main>
  );
}
