'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  History,
  KeyRound,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Shield,
  UserCheck,
  UserX,
  Users,
  X,
} from 'lucide-react';
import { fetchCurrentUser } from '@/lib/auth';
import { getApiBaseUrl } from '@/lib/api';
import {
  type AssignableRole,
  type DepartmentOption,
  type UserAuditLogEntry,
  type UserSummary,
  usersApi,
} from '@/lib/usersApi';

const ADMIN_ROLES = new Set(['SUPER_ADMIN', 'ADMIN', 'INSTITUTION_ADMIN']);
const DEPT_REQUIRED_ROLES = new Set(['HOD', 'DEPT_COORDINATOR']);

function formatTimestamp(ts: string | null): string {
  if (!ts) return '—';
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? ts : d.toLocaleString();
}

function roleBadgeClass(role: string): string {
  const r = role.toUpperCase();
  if (r === 'SUPER_ADMIN') return 'bg-purple-100 text-purple-800 border-purple-200';
  if (r === 'ADMIN' || r === 'INSTITUTION_ADMIN') return 'bg-blue-100 text-blue-800 border-blue-200';
  if (r === 'HOD' || r === 'DEPT_COORDINATOR') return 'bg-teal-100 text-teal-800 border-teal-200';
  if (r === 'RESOURCE_MANAGER') return 'bg-amber-100 text-amber-800 border-amber-200';
  return 'bg-slate-100 text-slate-700 border-slate-200';
}

export function UserManagementPanel() {
  const [actorRole, setActorRole] = useState<string>('');
  const [actorEmail, setActorEmail] = useState<string>('');
  const [roles, setRoles] = useState<AssignableRole[]>([]);
  const [departments, setDepartments] = useState<DepartmentOption[]>([]);
  const [users, setUsers] = useState<UserSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [auditLogs, setAuditLogs] = useState<UserAuditLogEntry[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [deptFilter, setDeptFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');

  // Create modal state
  const [createOpen, setCreateOpen] = useState(false);
  const [createEmail, setCreateEmail] = useState('');
  const [createFullName, setCreateFullName] = useState('');
  const [createRole, setCreateRole] = useState('FACULTY');
  const [createDeptId, setCreateDeptId] = useState('');
  const [createGenTemp, setCreateGenTemp] = useState(true);
  const [createPassword, setCreatePassword] = useState('');
  const [createMustChange, setCreateMustChange] = useState(true);
  const [createSubmitting, setCreateSubmitting] = useState(false);

  // Edit modal state
  const [editTarget, setEditTarget] = useState<UserSummary | null>(null);
  const [editFullName, setEditFullName] = useState('');
  const [editRole, setEditRole] = useState('');
  const [editDeptId, setEditDeptId] = useState('');
  const [editSubmitting, setEditSubmitting] = useState(false);

  // Reset password modal state
  const [resetTarget, setResetTarget] = useState<UserSummary | null>(null);
  const [resetGenTemp, setResetGenTemp] = useState(true);
  const [resetNewPw, setResetNewPw] = useState('');
  const [resetMustChange, setResetMustChange] = useState(true);
  const [resetSubmitting, setResetSubmitting] = useState(false);

  // One-time temporary password reveal modal
  const [revealedCredential, setRevealedCredential] = useState<{
    email: string;
    password: string;
    title: string;
  } | null>(null);
  const [copied, setCopied] = useState(false);

  const [showAudit, setShowAudit] = useState(false);

  const isAdmin = ADMIN_ROLES.has(actorRole.toUpperCase());

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const me = await fetchCurrentUser(getApiBaseUrl());
      const currentRole = String(me.data?.role || '');
      const currentEmail = String(me.data?.username || '').toLowerCase();
      setActorRole(currentRole);
      setActorEmail(currentEmail);

      const [roleRows, deptRows, listResp] = await Promise.all([
        usersApi.listRoles(),
        usersApi.listDepartments(),
        usersApi.listUsers({
          search: search || undefined,
          role: roleFilter || undefined,
          dept_id: deptFilter ? Number(deptFilter) : undefined,
          is_active:
            statusFilter === 'all' ? undefined : statusFilter === 'active',
          limit: 100,
          offset: 0,
        }),
      ]);
      setRoles(roleRows);
      setDepartments(deptRows);
      setUsers(listResp.items);
      setTotal(listResp.total);

      if (ADMIN_ROLES.has(currentRole.toUpperCase())) {
        try {
          setAuditLogs(await usersApi.listRecentAuditLogs(40));
        } catch {
          setAuditLogs([]);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load users.');
    } finally {
      setLoading(false);
    }
  }, [search, roleFilter, deptFilter, statusFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCopy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreateSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await usersApi.createUser({
        email: createEmail.trim(),
        full_name: createFullName.trim() || null,
        role: createRole,
        dept_id: createDeptId ? Number(createDeptId) : null,
        password: createGenTemp ? undefined : createPassword,
        generate_temporary_password: createGenTemp,
        must_change_password: createMustChange,
      });
      setCreateOpen(false);
      setCreateEmail('');
      setCreateFullName('');
      setCreatePassword('');
      setCreateDeptId('');
      setNotice(`Account created for ${res.user.email} (${res.user.role}).`);
      if (res.temporary_password) {
        setRevealedCredential({
          email: res.user.email,
          password: res.temporary_password,
          title: 'Temporary Password Generated (Shown Once)',
        });
      }
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create account.');
    } finally {
      setCreateSubmitting(false);
    }
  };

  const openEdit = (user: UserSummary) => {
    setEditTarget(user);
    setEditFullName(user.full_name || '');
    setEditRole(user.role);
    setEditDeptId(user.dept_id ? String(user.dept_id) : '');
  };

  const handleUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editTarget) return;
    setEditSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      await usersApi.updateUser(editTarget.id, {
        full_name: editFullName.trim(),
        role: editRole,
        dept_id: editDeptId ? Number(editDeptId) : null,
        clear_dept: !editDeptId,
      });
      setEditTarget(null);
      setNotice(`Updated ${editTarget.email}. Any role change immediately revoked active sessions.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update account.');
    } finally {
      setEditSubmitting(false);
    }
  };

  const handleToggleActive = async (user: UserSummary) => {
    setError(null);
    setNotice(null);
    try {
      if (user.is_active) {
        await usersApi.deactivateUser(user.id);
        setNotice(`Deactivated ${user.email} and revoked all active sessions.`);
      } else {
        await usersApi.activateUser(user.id);
        setNotice(`Reactivated ${user.email}.`);
      }
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update account status.');
    }
  };

  const handleResetPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resetTarget) return;
    setResetSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await usersApi.resetPassword(resetTarget.id, {
        new_password: resetGenTemp ? undefined : resetNewPw,
        generate_temporary_password: resetGenTemp,
        must_change_password: resetMustChange,
      });
      setResetTarget(null);
      setResetNewPw('');
      setNotice(`Password reset for ${res.email}. All active sessions have been revoked.`);
      if (res.temporary_password) {
        setRevealedCredential({
          email: res.email,
          password: res.temporary_password,
          title: 'Temporary Password Reset (Shown Once)',
        });
      }
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reset password.');
    } finally {
      setResetSubmitting(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900">
            <Users className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-slate-900 dark:text-slate-100">
              Users &amp; Role-Based Access
            </h2>
            <p className="text-xs text-slate-600 dark:text-slate-400">
              {isAdmin
                ? 'Manage institution accounts, department bindings, activation state, password resets, and audit history.'
                : 'Read-only view of accounts assigned to your department.'}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {isAdmin && (
            <button
              type="button"
              onClick={() => setShowAudit((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800"
            >
              <History className="w-3.5 h-3.5" />
              {showAudit ? 'Hide Audit Log' : 'Audit Log'}
            </button>
          )}
          <button
            type="button"
            onClick={() => void loadData()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
          {isAdmin && (
            <button
              type="button"
              onClick={() => {
                setCreateRole(roles.some((r) => r.role === 'FACULTY') ? 'FACULTY' : (roles[0]?.role || 'STUDENT'));
                setCreateOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white px-3.5 py-2 text-xs font-bold shadow-xs"
            >
              <Plus className="w-3.5 h-3.5" />
              Add User
            </button>
          )}
        </div>
      </div>

      {error && (
        <div role="alert" className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
          <span className="flex-1">{error}</span>
          <button type="button" onClick={() => setError(null)} aria-label="Dismiss error">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}
      {notice && (
        <div role="status" className="flex items-start gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-800">
          <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
          <span className="flex-1">{notice}</span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss message">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Filters */}
      <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="relative">
          <label htmlFor="users-search" className="sr-only">Search users by email or name</label>
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            id="users-search"
            type="search"
            placeholder="Search email or name..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 pl-8 pr-3 py-2 text-xs text-slate-900 dark:text-slate-100"
          />
        </div>
        <div>
          <label htmlFor="users-role-filter" className="sr-only">Filter by role</label>
          <select
            id="users-role-filter"
            aria-label="Filter by role"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-xs text-slate-900 dark:text-slate-100"
          >
            <option value="">All roles</option>
            {roles.map((r) => (
              <option key={r.role} value={r.role}>{r.label} ({r.role})</option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="users-dept-filter" className="sr-only">Filter by department</label>
          <select
            id="users-dept-filter"
            aria-label="Filter by department"
            value={deptFilter}
            onChange={(e) => setDeptFilter(e.target.value)}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-xs text-slate-900 dark:text-slate-100"
          >
            <option value="">All departments</option>
            {departments.map((d) => (
              <option key={d.id} value={String(d.id)}>{d.code} — {d.name}</option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="users-status-filter" className="sr-only">Filter by status</label>
          <select
            id="users-status-filter"
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as 'all' | 'active' | 'inactive')}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-xs text-slate-900 dark:text-slate-100"
          >
            <option value="all">All statuses</option>
            <option value="active">Active only</option>
            <option value="inactive">Inactive only</option>
          </select>
        </div>
      </div>

      {/* Table */}
      <div className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-xs overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-100 dark:border-slate-800 flex items-center justify-between text-xs text-slate-600 dark:text-slate-400">
          <span>{loading ? 'Loading accounts...' : `${total} account${total === 1 ? '' : 's'} found`}</span>
          <span className="inline-flex items-center gap-1">
            <Shield className="w-3.5 h-3.5" /> Tenant-isolated via RLS
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="min-w-full text-xs text-left">
            <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-700 dark:text-slate-300 uppercase tracking-wider text-[11px]">
              <tr>
                <th className="px-4 py-3 font-semibold">User</th>
                <th className="px-4 py-3 font-semibold">Role</th>
                <th className="px-4 py-3 font-semibold">Department</th>
                <th className="px-4 py-3 font-semibold">Status</th>
                <th className="px-4 py-3 font-semibold">Last Login</th>
                {isAdmin && <th className="px-4 py-3 font-semibold text-right">Actions</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {!loading && users.length === 0 && (
                <tr>
                  <td colSpan={isAdmin ? 6 : 5} className="px-4 py-8 text-center text-slate-500">
                    No matching accounts found.
                  </td>
                </tr>
              )}
              {users.map((u) => {
                const isSelf = u.email.toLowerCase() === actorEmail;
                const lockedSuper = u.role.toUpperCase() === 'SUPER_ADMIN' && actorRole.toUpperCase() !== 'SUPER_ADMIN';
                return (
                  <tr key={u.id} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/30">
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-900 dark:text-slate-100">
                        {u.full_name || u.email}
                        {isSelf && <span className="ml-1.5 text-[10px] font-bold text-blue-700">(you)</span>}
                      </div>
                      <div className="text-slate-600 dark:text-slate-400">{u.email}</div>
                    </td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${roleBadgeClass(u.role)}`}>
                        {u.role}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-slate-700 dark:text-slate-300">
                      {u.dept_code ? `${u.dept_code} — ${u.dept_name || ''}` : 'Institution-wide'}
                    </td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ${u.is_active ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-800'}`}>
                        {u.is_active ? 'Active' : 'Inactive'}
                      </span>
                      {u.must_change_password && (
                        <span className="ml-1.5 inline-flex items-center rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                          Reset required
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-600 dark:text-slate-400">
                      {formatTimestamp(u.last_login_at)}
                    </td>
                    {isAdmin && (
                      <td className="px-4 py-3">
                        <div className="flex items-center justify-end gap-1.5">
                          <button
                            type="button"
                            disabled={lockedSuper}
                            onClick={() => openEdit(u)}
                            title={lockedSuper ? 'Only SUPER_ADMIN may edit a SUPER_ADMIN' : 'Edit role or department'}
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2 py-1 text-[11px] font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-100 disabled:opacity-40"
                          >
                            <Pencil className="w-3 h-3" /> Edit
                          </button>
                          <button
                            type="button"
                            disabled={lockedSuper}
                            onClick={() => {
                              setResetTarget(u);
                              setResetGenTemp(true);
                              setResetNewPw('');
                              setResetMustChange(true);
                            }}
                            title="Reset password"
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 dark:border-slate-700 px-2 py-1 text-[11px] font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-100 disabled:opacity-40"
                          >
                            <KeyRound className="w-3 h-3" /> Reset PW
                          </button>
                          <button
                            type="button"
                            disabled={lockedSuper || (isSelf && u.is_active)}
                            onClick={() => void handleToggleActive(u)}
                            title={isSelf && u.is_active ? 'Cannot deactivate your own account' : u.is_active ? 'Deactivate user' : 'Activate user'}
                            className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-semibold disabled:opacity-40 ${u.is_active ? 'border-rose-200 text-rose-700 hover:bg-rose-50' : 'border-emerald-200 text-emerald-700 hover:bg-emerald-50'}`}
                          >
                            {u.is_active ? <UserX className="w-3 h-3" /> : <UserCheck className="w-3 h-3" />}
                            {u.is_active ? 'Deactivate' : 'Activate'}
                          </button>
                        </div>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Audit Log Panel */}
      {isAdmin && showAudit && (
        <section className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-4 space-y-3">
          <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <History className="w-4 h-4" /> Recent User Management Audit Events
          </h3>
          <div className="overflow-x-auto max-h-80">
            <table className="min-w-full text-[11px] text-left">
              <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-600 uppercase">
                <tr>
                  <th className="px-3 py-2">Time</th>
                  <th className="px-3 py-2">Action</th>
                  <th className="px-3 py-2">Actor</th>
                  <th className="px-3 py-2">Target User ID</th>
                  <th className="px-3 py-2">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {auditLogs.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-3 py-6 text-center text-slate-500">No user audit events recorded yet.</td>
                  </tr>
                )}
                {auditLogs.map((log) => (
                  <tr key={log.id}>
                    <td className="px-3 py-2 whitespace-nowrap">{formatTimestamp(log.timestamp)}</td>
                    <td className="px-3 py-2 font-bold text-slate-800 dark:text-slate-200">{log.action}</td>
                    <td className="px-3 py-2">{String(log.new_values?.actor_email || log.user_id || '—')}</td>
                    <td className="px-3 py-2">{log.entity_id || '—'}</td>
                    <td className="px-3 py-2 text-slate-600 dark:text-slate-400">
                      {log.new_values ? JSON.stringify(log.new_values) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Create User Modal */}
      {createOpen && (
        <div role="dialog" aria-modal="true" aria-labelledby="create-user-title" className="fixed inset-0 z-50 bg-slate-950/60 flex items-center justify-center p-4">
          <form onSubmit={handleCreate} className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 w-full max-w-lg p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 id="create-user-title" className="text-base font-bold text-slate-900 dark:text-slate-100">Create User Account</h3>
              <button type="button" onClick={() => setCreateOpen(false)} aria-label="Close modal">
                <X className="w-4 h-4 text-slate-500" />
              </button>
            </div>
            <div className="space-y-3">
              <div>
                <label htmlFor="cu-email" className="block text-xs font-semibold mb-1">Email</label>
                <input id="cu-email" type="email" required value={createEmail} onChange={(e) => setCreateEmail(e.target.value)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-950" />
              </div>
              <div>
                <label htmlFor="cu-name" className="block text-xs font-semibold mb-1">Full name</label>
                <input id="cu-name" type="text" value={createFullName} onChange={(e) => setCreateFullName(e.target.value)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-950" />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="cu-role" className="block text-xs font-semibold mb-1">Role</label>
                  <select id="cu-role" value={createRole} onChange={(e) => setCreateRole(e.target.value)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-950">
                    {roles.map((r) => (
                      <option key={r.role} value={r.role}>{r.label}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="cu-dept" className="block text-xs font-semibold mb-1">
                    Department {DEPT_REQUIRED_ROLES.has(createRole) ? '(required)' : '(optional)'}
                  </label>
                  <select id="cu-dept" required={DEPT_REQUIRED_ROLES.has(createRole)} value={createDeptId} onChange={(e) => setCreateDeptId(e.target.value)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-950">
                    <option value="">None / Institution-wide</option>
                    {departments.map((d) => (
                      <option key={d.id} value={String(d.id)}>{d.code} — {d.name}</option>
                    ))}
                  </select>
                </div>
              </div>
              <label className="flex items-center gap-2 text-xs">
                <input type="checkbox" checked={createGenTemp} onChange={(e) => setCreateGenTemp(e.target.checked)} />
                Generate strong temporary password (shown once after creation)
              </label>
              {!createGenTemp && (
                <div>
                  <label htmlFor="cu-pw" className="block text-xs font-semibold mb-1">Initial password (12+ chars, mixed case, digit, symbol)</label>
                  <input id="cu-pw" type="password" minLength={12} required value={createPassword} onChange={(e) => setCreatePassword(e.target.value)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-950" />
                </div>
              )}
              <label className="flex items-center gap-2 text-xs">
                <input type="checkbox" checked={createMustChange} onChange={(e) => setCreateMustChange(e.target.checked)} />
                Require password change on next login
              </label>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setCreateOpen(false)} className="rounded-xl border border-slate-300 px-3.5 py-2 text-xs font-semibold">Cancel</button>
              <button type="submit" disabled={createSubmitting} className="rounded-xl bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 text-xs font-bold disabled:opacity-50">
                {createSubmitting ? 'Creating...' : 'Create Account'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Edit User Modal */}
      {editTarget && (
        <div role="dialog" aria-modal="true" aria-labelledby="edit-user-title" className="fixed inset-0 z-50 bg-slate-950/60 flex items-center justify-center p-4">
          <form onSubmit={handleUpdate} className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 w-full max-w-lg p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 id="edit-user-title" className="text-base font-bold text-slate-900 dark:text-slate-100">Edit Account: {editTarget.email}</h3>
              <button type="button" onClick={() => setEditTarget(null)} aria-label="Close modal">
                <X className="w-4 h-4 text-slate-500" />
              </button>
            </div>
            <p className="text-[11px] rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-amber-800">
              Changing a user&apos;s role immediately revokes all active sessions for that account.
            </p>
            <div className="space-y-3">
              <div>
                <label htmlFor="eu-name" className="block text-xs font-semibold mb-1">Full name</label>
                <input id="eu-name" type="text" value={editFullName} onChange={(e) => setEditFullName(e.target.value)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-950" />
              </div>
              <div>
                <label htmlFor="eu-role" className="block text-xs font-semibold mb-1">Role</label>
                <select id="eu-role" value={editRole} onChange={(e) => setEditRole(e.target.value)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-950">
                  {roles.map((r) => (
                    <option key={r.role} value={r.role}>{r.label} ({r.role})</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="eu-dept" className="block text-xs font-semibold mb-1">
                  Department {DEPT_REQUIRED_ROLES.has(editRole) ? '(required)' : '(optional)'}
                </label>
                <select id="eu-dept" required={DEPT_REQUIRED_ROLES.has(editRole)} value={editDeptId} onChange={(e) => setEditDeptId(e.target.value)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-950">
                  <option value="">None / Institution-wide</option>
                  {departments.map((d) => (
                    <option key={d.id} value={String(d.id)}>{d.code} — {d.name}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setEditTarget(null)} className="rounded-xl border border-slate-300 px-3.5 py-2 text-xs font-semibold">Cancel</button>
              <button type="submit" disabled={editSubmitting} className="rounded-xl bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 text-xs font-bold disabled:opacity-50">
                {editSubmitting ? 'Saving...' : 'Save Changes'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Reset Password Modal */}
      {resetTarget && (
        <div role="dialog" aria-modal="true" aria-labelledby="reset-pw-title" className="fixed inset-0 z-50 bg-slate-950/60 flex items-center justify-center p-4">
          <form onSubmit={handleResetPassword} className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-700 w-full max-w-md p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 id="reset-pw-title" className="text-base font-bold text-slate-900 dark:text-slate-100">Reset Password</h3>
              <button type="button" onClick={() => setResetTarget(null)} aria-label="Close modal">
                <X className="w-4 h-4 text-slate-500" />
              </button>
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-400">
              Resetting password for <strong>{resetTarget.email}</strong> immediately revokes all active sessions.
            </p>
            <label className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={resetGenTemp} onChange={(e) => setResetGenTemp(e.target.checked)} />
              Generate CSPRNG temporary password (shown once)
            </label>
            {!resetGenTemp && (
              <div>
                <label htmlFor="rp-new" className="block text-xs font-semibold mb-1">New password (12+ chars)</label>
                <input id="rp-new" type="password" minLength={12} required value={resetNewPw} onChange={(e) => setResetNewPw(e.target.value)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs bg-white dark:bg-slate-950" />
              </div>
            )}
            <label className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={resetMustChange} onChange={(e) => setResetMustChange(e.target.checked)} />
              Require password change on next login
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setResetTarget(null)} className="rounded-xl border border-slate-300 px-3.5 py-2 text-xs font-semibold">Cancel</button>
              <button type="submit" disabled={resetSubmitting} className="rounded-xl bg-amber-600 hover:bg-amber-700 text-white px-4 py-2 text-xs font-bold disabled:opacity-50">
                {resetSubmitting ? 'Resetting...' : 'Reset Password'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* One-Time Temporary Password Display */}
      {revealedCredential && (
        <div role="dialog" aria-modal="true" aria-labelledby="temp-pw-title" className="fixed inset-0 z-50 bg-slate-950/60 flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 rounded-2xl border border-amber-300 w-full max-w-md p-6 space-y-4 shadow-2xl">
            <h3 id="temp-pw-title" className="text-base font-bold text-slate-900 dark:text-slate-100">{revealedCredential.title}</h3>
            <p className="text-xs text-slate-600 dark:text-slate-400">
              Share this password securely with <strong>{revealedCredential.email}</strong>. It is never stored in plaintext or audit logs and will not be shown again.
            </p>
            <div className="flex items-center gap-2 rounded-xl bg-slate-100 dark:bg-slate-800 px-3 py-2.5 font-mono text-xs break-all">
              <span className="flex-1">{revealedCredential.password}</span>
              <button type="button" onClick={() => void handleCopy(revealedCredential.password)} className="inline-flex items-center gap-1 rounded-lg bg-slate-900 text-white px-2.5 py-1 text-[11px] font-sans font-bold">
                <Copy className="w-3 h-3" /> {copied ? 'Copied' : 'Copy'}
              </button>
            </div>
            <div className="flex justify-end">
              <button type="button" onClick={() => setRevealedCredential(null)} className="rounded-xl bg-slate-900 text-white px-4 py-2 text-xs font-bold">
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
