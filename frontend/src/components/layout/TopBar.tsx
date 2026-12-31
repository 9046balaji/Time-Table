'use client';
import { authenticatedFetch } from '@/lib/auth';

import React, { useState, useEffect, useRef } from 'react';
import {
  Sparkles,
  PanelLeftClose,
  PanelLeftOpen,
  Sun,
  Moon,
  Search,
  HelpCircle,
  Menu,
  Bell,
  ChevronDown,
  UserCheck,
  GraduationCap,
  Briefcase,
  Crown,
  Layers,
  LogOut,
  Building2,
} from 'lucide-react';
import { useTheme } from '@/hooks/useTheme';
import { NotificationDrawer } from '@/components/ui/NotificationDrawer';
import { toast } from '@/hooks/useToast';
import { getApiBaseUrl, timetableApi } from '@/lib/api';
import { AUTH_STATE_EVENT, fetchCurrentUser, getAuthToken, signOut } from '@/lib/auth';
import {
  GLOBAL_VERSION_STORAGE_KEY,
  GLOBAL_VERSION_LABEL_KEY,
  GLOBAL_VERSION_TS_KEY,
  getActiveVersion,
  getActiveVersionMeta,
  saveActiveVersion,
} from '@/lib/persistence';
import { pickDefaultVersion, sortVersionsByOrder } from '@/lib/versionSort';
import type { TimetableVersionInfo } from '@/lib/types';
import { getReadNotificationIds, NOTIFICATIONS_READ_EVENT } from '@/lib/notifications';
import {
  getActiveInstitutionMeta,
  INSTITUTION_CHANGE_EVENT,
  institutionsApi,
  InstitutionSummary,
  setActiveInstitutionMeta,
} from '@/lib/institutionsApi';

interface TopBarProps {
  isSidebarCollapsed?: boolean;
  onToggleSidebar?: () => void;
  onOpenCommandPalette?: () => void;
  onOpenHelp?: () => void;
  onToggleMobileMenu?: () => void;
}

export type StakeholderRole = 'coordinator' | 'hod' | 'faculty' | 'student';

interface RoleOption {
  id: StakeholderRole;
  label: string;
  badge: string;
  sub: string;
  icon: React.ReactNode;
}

const AUTH_ROLE_META: Record<string, { label: string; badge: string; sub: string; icon: React.ReactNode }> = {
  SUPER_ADMIN: {
    label: 'Platform Super Admin',
    badge: 'SA',
    sub: 'Cross-Institution Administration',
    icon: <Crown className="w-3.5 h-3.5 text-amber-500" />,
  },
  ADMIN: {
    label: 'Institution Admin',
    badge: 'AD',
    sub: 'Institution Configuration & Policy',
    icon: <Crown className="w-3.5 h-3.5 text-indigo-500" />,
  },
  INSTITUTION_ADMIN: {
    label: 'Institution Admin',
    badge: 'IA',
    sub: 'Institution Configuration & Policy',
    icon: <Crown className="w-3.5 h-3.5 text-indigo-500" />,
  },
  HOD: {
    label: 'Head of Department',
    badge: 'HD',
    sub: 'Department Oversight & Approvals',
    icon: <Briefcase className="w-3.5 h-3.5 text-blue-500" />,
  },
  DEPT_COORDINATOR: {
    label: 'Dept Coordinator',
    badge: 'DC',
    sub: 'Demand & Timetable Generation',
    icon: <Briefcase className="w-3.5 h-3.5 text-cyan-500" />,
  },
  RESOURCE_MANAGER: {
    label: 'Resource Manager',
    badge: 'RM',
    sub: 'Assigned Rooms & Labs',
    icon: <Building2 className="w-3.5 h-3.5 text-teal-500" />,
  },
  FACULTY: {
    label: 'Faculty Member',
    badge: 'FA',
    sub: 'Availability & Teaching Schedule',
    icon: <UserCheck className="w-3.5 h-3.5 text-purple-500" />,
  },
  STUDENT: {
    label: 'Student',
    badge: 'ST',
    sub: 'Read-Only Published Schedule',
    icon: <GraduationCap className="w-3.5 h-3.5 text-emerald-500" />,
  },
};

const ROLES: RoleOption[] = [
  {
    id: 'coordinator',
    label: 'Timetable Coordinator',
    badge: 'Admin',
    sub: 'Full Solver & Edit Access',
    icon: <Crown className="w-3.5 h-3.5 text-amber-500" />,
  },
  {
    id: 'hod',
    label: 'Head of Department (HoD)',
    badge: 'Executive',
    sub: 'Workload & Quota Audit',
    icon: <Briefcase className="w-3.5 h-3.5 text-blue-500" />,
  },
  {
    id: 'faculty',
    label: 'Faculty Instructor',
    badge: 'Faculty',
    sub: 'Personal Schedule & Leave',
    icon: <UserCheck className="w-3.5 h-3.5 text-purple-500" />,
  },
  {
    id: 'student',
    label: 'Student Representative',
    badge: 'Student',
    sub: 'Read-Only Section View',
    icon: <GraduationCap className="w-3.5 h-3.5 text-emerald-500" />,
  },
];

export function TopBar({
  isSidebarCollapsed = false,
  onToggleSidebar,
  onOpenCommandPalette,
  onOpenHelp,
  onToggleMobileMenu,
}: TopBarProps) {
  const { resolvedTheme, toggleTheme } = useTheme();
  const [isNotificationOpen, setIsNotificationOpen] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);
  const [activeRole, setActiveRole] = useState<StakeholderRole>('coordinator');
  const [isRoleDropdownOpen, setIsRoleDropdownOpen] = useState(false);
  const [institutions, setInstitutions] = useState<InstitutionSummary[]>([]);
  const [activeInst, setActiveInst] = useState<InstitutionSummary | null>(null);
  const [authRole, setAuthRole] = useState<string>('');
  const [isTenantDropdownOpen, setIsTenantDropdownOpen] = useState(false);
  const [switchingTenant, setSwitchingTenant] = useState(false);

  // Global version badge — reads localStorage and refreshes whenever any page changes version
  const [versionMeta, setVersionMeta] = useState<{ id: string; label: string; ts: string }>({ id: '', label: '', ts: '' });
  const [availableVersions, setAvailableVersions] = useState<TimetableVersionInfo[]>([]);
  const [isVersionDropdownOpen, setIsVersionDropdownOpen] = useState(false);
  const unreadRequestGeneration = useRef(0);
  const tenantLoadGeneration = useRef(0);

  const refreshUnreadCount = () => {
    const requestGeneration = ++unreadRequestGeneration.current;
    const requestToken = getAuthToken();
    if (!requestToken) {
      setUnreadCount(0);
      return Promise.resolve();
    }
    return authenticatedFetch(`${getApiBaseUrl()}/api/v1/notifications`)
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (requestGeneration !== unreadRequestGeneration.current || getAuthToken() !== requestToken) return;
        if (Array.isArray(data)) {
          const readIds = getReadNotificationIds();
          setUnreadCount(data.filter((notification: any) => !notification.read && !readIds.has(notification.id)).length);
        }
      })
      .catch(() => {
        // Keep the last count when telemetry is unavailable; failed reads are not empty notification lists.
      });
  };

  useEffect(() => {
    const readMeta = () => {
      const id = getActiveVersion();
      const { label, ts } = getActiveVersionMeta();
      setVersionMeta({ id, label, ts });
    };
    readMeta();

    // Listen for cross-tab version changes
    const onStorage = (e: StorageEvent) => {
      if (
        e.key === GLOBAL_VERSION_STORAGE_KEY ||
        e.key === GLOBAL_VERSION_LABEL_KEY ||
        e.key === GLOBAL_VERSION_TS_KEY ||
        e.key === 'vfstr_active_version'
      ) {
        readMeta();
      }
    };
    // Listen for same-tab version changes dispatched by saveActiveVersion()
    const onVersionChange = (e: Event) => {
      const detail = (e as CustomEvent).detail;
      if (detail && typeof detail === 'object') {
        setVersionMeta({
          id: String(detail.id || ''),
          label: String(detail.label || ''),
          ts: String(detail.ts || ''),
        });
      } else {
        readMeta();
      }
    };

    window.addEventListener('storage', onStorage);
    window.addEventListener('vfstr-version-change', onVersionChange);
    return () => {
      window.removeEventListener('storage', onStorage);
      window.removeEventListener('vfstr-version-change', onVersionChange);
    };
  }, []);

  useEffect(() => {
    try {
      const storedRole = localStorage.getItem('vfstr_active_role') as StakeholderRole;
      if (storedRole && ROLES.some((r) => r.id === storedRole)) {
        setActiveRole(storedRole);
      }
    } catch {}

    // Fetch initial unread telemetry events from API taking into account persisted read IDs.
    void refreshUnreadCount();

    // Listen for notification read state updates across components
    const onNotificationsRead = (e: Event) => {
      const detail = (e as CustomEvent).detail;
      if (typeof detail?.unreadCount === 'number') {
        setUnreadCount(detail.unreadCount);
      }
    };
    window.addEventListener(NOTIFICATIONS_READ_EVENT, onNotificationsRead);
    return () => {
      window.removeEventListener(NOTIFICATIONS_READ_EVENT, onNotificationsRead);
    };
  }, []);

  useEffect(() => {
    let active = true;
    const loadTenantState = async () => {
      const requestGeneration = ++tenantLoadGeneration.current;
      const isCurrentRequest = () => active && tenantLoadGeneration.current === requestGeneration;
      try {
        const stored = getActiveInstitutionMeta();
        if (stored && isCurrentRequest()) setActiveInst(stored);
        const meRes = await fetchCurrentUser(getApiBaseUrl());
        if (!meRes.ok || !isCurrentRequest()) return;
        const meData = meRes.data;
        if (!isCurrentRequest()) return;
        setAuthRole(String(meData?.role || '').toUpperCase());
        const listRes = await institutionsApi.list();
        if (!isCurrentRequest() || !Array.isArray(listRes.data)) return;
        setInstitutions(listRes.data);
        const match = listRes.data.find((item) => item.id === Number(meData?.institution_id)) || listRes.data[0] || null;
        if (match) {
          setActiveInst(match);
          setActiveInstitutionMeta(match);
        }
        // Reconcile active timetable version metadata against backend DB list without overriding user choice
        try {
          const verRes = await timetableApi.getVersions();
          if (isCurrentRequest()) {
            const rawVersions = verRes.data;
            if (!isCurrentRequest()) return;
            if (Array.isArray(rawVersions) && rawVersions.length > 0 && typeof rawVersions[0]?.id === 'number') {
              const sorted = sortVersionsByOrder(rawVersions as TimetableVersionInfo[]);
              setAvailableVersions(sorted);
              const savedId = getActiveVersion('');
              const savedMatch = savedId ? sorted.find((v) => String(v.id) === String(savedId)) : undefined;
              const target = savedMatch || pickDefaultVersion(sorted) || sorted[0];
              if (target) {
                const targetLabel = target.version_label || `V#${target.id}`;
                const targetTs = target.created_at_ist || '';
                const curMeta = getActiveVersionMeta();
                if (!savedMatch || curMeta.label !== targetLabel || curMeta.ts !== targetTs) {
                  saveActiveVersion(target.id, 'version_id', targetLabel, targetTs || undefined);
                }
              }
            }
          }
        } catch {
          // Ignore version list errors cleanly
        }
      } catch {
        // Ignore gracefully in isolated tests or unauthenticated state.
      }
    };
    loadTenantState();

    const onInstChange = (e: Event) => {
      const detail = (e as CustomEvent).detail as InstitutionSummary | null | undefined;
      if (detail && detail.id) {
        setActiveInst(detail);
      } else {
        setActiveInst(null);
        setInstitutions([]);
        setAvailableVersions([]);
        loadTenantState();
      }
    };
    const onAuthChange = () => {
      tenantLoadGeneration.current += 1;
      unreadRequestGeneration.current += 1;
      setActiveInst(null);
      setInstitutions([]);
      setAvailableVersions([]);
      setVersionMeta({ id: '', label: '', ts: '' });
      setAuthRole('');
      setUnreadCount(0);
      void refreshUnreadCount();
      loadTenantState();
    };
    window.addEventListener(INSTITUTION_CHANGE_EVENT, onInstChange);
    window.addEventListener(AUTH_STATE_EVENT, onAuthChange);
    return () => {
      active = false;
      window.removeEventListener(INSTITUTION_CHANGE_EVENT, onInstChange);
      window.removeEventListener(AUTH_STATE_EVENT, onAuthChange);
    };
  }, []);

  const handleTenantSwitch = async (inst: InstitutionSummary) => {
    if (switchingTenant || activeInst?.id === inst.id) {
      setIsTenantDropdownOpen(false);
      return;
    }
    setSwitchingTenant(true);
    try {
      const res = await institutionsApi.switchSession(inst.id);
      setActiveInst(res.data.institution);
      setIsTenantDropdownOpen(false);
      toast.success(`Active tenant switched to ${inst.short_name}`);
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Could not switch institution session.');
    } finally {
      setSwitchingTenant(false);
    }
  };

  const handleRoleSelect = (role: StakeholderRole) => {
    setActiveRole(role);
    setIsRoleDropdownOpen(false);
    try {
      localStorage.setItem('vfstr_active_role', role);
    } catch {}
    const roleObj = ROLES.find((r) => r.id === role);
    toast.info(`Switched view persona to: ${roleObj?.label}`);
  };

  const canSwitchPersona = ['SUPER_ADMIN', 'ADMIN', 'INSTITUTION_ADMIN'].includes(authRole);
  const currentRole =
    (authRole && AUTH_ROLE_META[authRole]) ||
    (ROLES.find((r) => r.id === activeRole) || ROLES[0]);

  return (
    <>
      <header className="sticky top-0 z-20 h-16 bg-white/85 dark:bg-slate-900/85 backdrop-blur-md border-b border-slate-200/80 dark:border-slate-800/80 px-4 sm:px-6 flex items-center justify-between transition-colors print:hidden shadow-xs">
        <div className="flex items-center gap-2 sm:gap-3 min-w-0">
          {/* Mobile drawer toggle */}
          <button
            onClick={onToggleMobileMenu}
            className="p-2 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-xl md:hidden cursor-pointer"
            title="Toggle Navigation Menu"
          >
            <Menu className="w-5 h-5" />
          </button>

          {/* Desktop Sidebar toggle */}
          {onToggleSidebar && (
            <button
              onClick={onToggleSidebar}
              className="hidden md:flex p-2 text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-xl transition-colors cursor-pointer"
              title={isSidebarCollapsed ? 'Expand Navigation Sidebar' : 'Collapse Navigation Sidebar'}
            >
              {isSidebarCollapsed ? (
                <PanelLeftOpen className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <PanelLeftClose className="w-5 h-5 text-blue-600 dark:text-blue-400" />
              )}
            </button>
          )}

          <h2 className="text-sm sm:text-base font-bold text-slate-900 dark:text-white tracking-tight truncate">
            {activeInst ? activeInst.name : 'Academic Timetable Management'}
          </h2>
          {activeInst && (
            <div className="relative">
              <button
                type="button"
                onClick={() => authRole === 'SUPER_ADMIN' && institutions.length > 0 && setIsTenantDropdownOpen((p) => !p)}
                disabled={switchingTenant || authRole !== 'SUPER_ADMIN'}
                className="inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 px-2.5 py-1 bg-slate-100 dark:bg-slate-800/80 text-slate-800 dark:text-slate-100 text-xs font-semibold rounded-lg border border-slate-200 dark:border-slate-700 hover:border-[#533afd]/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] disabled:cursor-default cursor-pointer"
                title={authRole === 'SUPER_ADMIN' ? 'Switch Active Institution Session' : `Active Institution: ${activeInst.name}`}
              >
                <Building2 className="w-3.5 h-3.5 text-[#533afd] dark:text-[#7c66ff]" />
                <span>{activeInst.short_name}</span>
                {authRole === 'SUPER_ADMIN' && <ChevronDown className="w-3 h-3 text-slate-500" />}
              </button>
              {isTenantDropdownOpen && authRole === 'SUPER_ADMIN' && (
                <div className="absolute left-0 mt-2 w-72 bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-xl shadow-lg p-1.5 z-40">
                  <div className="px-2.5 py-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                    Switch Active Institution ({institutions.length})
                  </div>
                  <div className="max-h-64 overflow-y-auto space-y-0.5">
                    {institutions.map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => handleTenantSwitch(item)}
                        className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-left text-xs transition-colors cursor-pointer ${
                          activeInst?.id === item.id
                            ? 'bg-[#533afd]/10 text-[#533afd] dark:text-[#8b7aff] font-bold'
                            : 'text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800'
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="truncate font-semibold">{item.name}</div>
                          <div className="text-[10px] text-slate-500 dark:text-slate-400 tabular-nums">
                            {item.short_name} • {(item.working_days || []).length}d × {item.daily_periods}p
                          </div>
                        </div>
                        {activeInst?.id === item.id && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#533afd] text-white font-bold shrink-0">
                            ACTIVE
                          </span>
                        )}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
          {/* Global Active Version Badge — label + IST timestamp, visible on every page */}
          {versionMeta.id && (
            <div className="relative hidden md:inline-flex">
              <span
                role={availableVersions.length > 0 ? 'button' : undefined}
                tabIndex={availableVersions.length > 0 ? 0 : undefined}
                onClick={() => availableVersions.length > 0 && setIsVersionDropdownOpen((p) => !p)}
                onKeyDown={(e) => {
                  if (availableVersions.length > 0 && (e.key === 'Enter' || e.key === ' ')) {
                    e.preventDefault();
                    setIsVersionDropdownOpen((p) => !p);
                  }
                }}
                className={`hidden md:inline-flex items-center gap-1.5 px-2.5 py-1 bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 text-xs font-bold rounded-full border border-indigo-200 dark:border-indigo-800/60 max-w-[180px] lg:max-w-[260px] xl:max-w-[320px] truncate shrink-0 ${availableVersions.length > 0 ? 'cursor-pointer hover:border-[#533afd]' : ''}`}
                title={versionMeta.ts ? `Version ${versionMeta.label || versionMeta.id} • Created: ${versionMeta.ts} IST` : `Version ${versionMeta.label || versionMeta.id}`}
              >
                <Layers className="w-3 h-3 text-indigo-500 shrink-0" />
                <span className="truncate">
                  {versionMeta.label || `V#${versionMeta.id}`}
                  {versionMeta.ts ? (
                    <span className="hidden lg:inline">
                      {' '}&bull; <span className="font-normal opacity-80">{versionMeta.ts}</span>
                    </span>
                  ) : null}
                </span>
              </span>
              {isVersionDropdownOpen && availableVersions.length > 0 && (
                <div className="absolute left-0 mt-2 w-72 bg-white dark:bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-xl shadow-lg p-1.5 z-40">
                  <div className="px-2.5 py-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                    Select Active Version ({availableVersions.length})
                  </div>
                  <div className="max-h-64 overflow-y-auto space-y-0.5">
                    {availableVersions.map((ver) => {
                      const selected = String(ver.id) === String(versionMeta.id);
                      return (
                        <button
                          key={ver.id}
                          type="button"
                          onClick={() => {
                            saveActiveVersion(
                              ver.id,
                              'version_id',
                              ver.version_label || `V#${ver.id}`,
                              ver.created_at_ist || undefined,
                            );
                            setIsVersionDropdownOpen(false);
                            toast.success(`Selected ${ver.version_label || `V#${ver.id}`}`);
                          }}
                          className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg text-left text-xs transition-colors cursor-pointer ${
                            selected
                              ? 'bg-[#533afd]/10 text-[#533afd] dark:text-[#8b7aff] font-bold'
                              : 'text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800'
                          }`}
                        >
                          <div className="min-w-0">
                            <div className="truncate font-semibold">
                              {ver.version_label || `V#${ver.id}`}{ver.is_current ? ' ★ Active' : ''}
                            </div>
                            {ver.created_at_ist && (
                              <div className="text-[10px] text-slate-500 dark:text-slate-400 tabular-nums">
                                {ver.created_at_ist}
                              </div>
                            )}
                          </div>
                          {selected && (
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#533afd] text-white font-bold shrink-0">
                              SELECTED
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
          {/* Command Palette Trigger */}
          <button
            onClick={onOpenCommandPalette}
            className="hidden sm:flex items-center gap-2 whitespace-nowrap shrink-0 text-xs text-slate-600 dark:text-slate-300 bg-slate-100/90 dark:bg-slate-800/90 hover:bg-slate-200/90 dark:hover:bg-slate-700/90 px-2.5 lg:px-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 transition-colors cursor-pointer"
            title="Search & Quick Actions (Ctrl + K)"
            aria-label="Search and quick actions, Ctrl+K"
          >
            <Search className="w-3.5 h-3.5 text-slate-600 dark:text-slate-300 shrink-0" />
            <span className="hidden lg:inline font-medium">Quick Search…</span>
            <kbd className="hidden lg:inline px-1.5 py-0.5 font-mono text-[10px] bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-600 rounded text-slate-600 dark:text-slate-300 font-semibold">
              Ctrl+K
            </kbd>
          </button>

          {/* Engine Ready Badge */}
          <div className="hidden 2xl:flex items-center gap-1.5 whitespace-nowrap shrink-0 text-xs text-slate-600 dark:text-slate-300 bg-purple-50 dark:bg-purple-950/40 px-2.5 py-1.5 rounded-xl border border-purple-200/80 dark:border-purple-800/60 font-semibold">
            <Sparkles className="w-3.5 h-3.5 text-purple-600 dark:text-purple-400 shrink-0" />
            <span>CP-SAT Ready</span>
          </div>

          {/* Notification Bell with Badge */}
          <button
            onClick={() => setIsNotificationOpen(true)}
            className="relative p-2 text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-xl transition-colors cursor-pointer"
            title="Activity & Notifications"
          >
            <Bell className="w-4 h-4" />
            {unreadCount > 0 && (
              <span className="absolute top-1 right-1 min-w-[16px] h-4 px-1 bg-red-600 text-white font-extrabold text-[9px] rounded-full flex items-center justify-center border-2 border-white dark:border-slate-900">
                {unreadCount}
              </span>
            )}
          </button>

          {/* Theme Switcher */}
          <button
            onClick={toggleTheme}
            className="p-2 text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-xl transition-colors cursor-pointer"
            title={`Switch to ${resolvedTheme === 'dark' ? 'Light' : 'Dark'} Mode`}
          >
            {resolvedTheme === 'dark' ? (
              <Sun className="w-4 h-4 text-amber-400" />
            ) : (
              <Moon className="w-4 h-4 text-slate-600" />
            )}
          </button>

          {/* Help Modal Trigger */}
          <button
            onClick={onOpenHelp}
            className="p-2 text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-xl transition-colors cursor-pointer"
            title="Help & Hotkeys (?)"
          >
            <HelpCircle className="w-4 h-4" />
          </button>

          <button
            onClick={signOut}
            className="p-2 text-slate-500 dark:text-slate-400 hover:text-rose-700 dark:hover:text-rose-300 hover:bg-rose-50 dark:hover:bg-rose-950/40 rounded-xl transition-colors cursor-pointer"
            title="Sign out"
            aria-label="Sign out"
          >
            <LogOut aria-hidden="true" className="w-4 h-4" />
          </button>

          {/* Stakeholder Persona / Authenticated Role Badge */}
          <div className="relative border-l border-slate-200 dark:border-slate-800 pl-2 sm:pl-3">
            <button
              onClick={() => canSwitchPersona && setIsRoleDropdownOpen((prev) => !prev)}
              className={`flex items-center gap-2 p-1 rounded-xl transition-colors text-left ${canSwitchPersona ? 'hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer' : 'cursor-default'}`}
              title={canSwitchPersona ? 'Authenticated Role & Persona View' : `Signed in as ${currentRole.label}`}
              aria-label={`Signed in as ${currentRole.label}`}
            >
              <div className="w-8 h-8 rounded-xl bg-gradient-to-tr from-blue-600 to-indigo-600 text-white flex items-center justify-center font-black text-xs shadow-xs shrink-0">
                {currentRole.badge.substring(0, 2).toUpperCase()}
              </div>
              <div className="text-xs hidden xl:block whitespace-nowrap">
                <div className="flex items-center gap-1 font-bold text-slate-900 dark:text-slate-100 leading-tight">
                  <span className="truncate max-w-[160px]">{currentRole.label}</span>
                  {canSwitchPersona && <ChevronDown className="w-3 h-3 text-slate-500 dark:text-slate-400 shrink-0" />}
                </div>
                <div className="text-slate-600 dark:text-slate-300 text-[10px] font-medium">
                  {currentRole.sub}
                </div>
              </div>
            </button>

            {/* Role Dropdown Menu (admin preview only; never grants backend privileges) */}
            {canSwitchPersona && isRoleDropdownOpen && (
              <div className="absolute right-0 mt-2 w-64 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-xl p-2 z-30 animate-in fade-in zoom-in-95 duration-100">
                <div className="px-3 py-1.5 text-[10px] font-bold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                  Switch Stakeholder Persona
                </div>
                {ROLES.map((role) => (
                  <button
                    key={role.id}
                    onClick={() => handleRoleSelect(role.id)}
                    className={`w-full flex items-center gap-2.5 p-2 rounded-xl text-left text-xs transition-colors cursor-pointer ${
                      activeRole === role.id
                        ? 'bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 font-bold'
                        : 'text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800'
                    }`}
                  >
                    <div className="p-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 shrink-0">
                      {role.icon}
                    </div>
                    <div className="min-w-0">
                      <div className="truncate font-semibold">{role.label}</div>
                      <div className="text-[10px] text-slate-500 dark:text-slate-400 truncate">{role.sub}</div>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Slide-Out Notification Drawer */}
      <NotificationDrawer
        isOpen={isNotificationOpen}
        onClose={() => setIsNotificationOpen(false)}
        onUnreadCountChange={setUnreadCount}
      />
    </>
  );
}
