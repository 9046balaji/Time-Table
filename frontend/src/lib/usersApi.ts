import { getApiBaseUrl } from '@/lib/api';
import { authenticatedFetch } from '@/lib/auth';

export interface UserSummary {
  id: number;
  institution_id: number;
  email: string;
  full_name: string | null;
  role: string;
  dept_id: number | null;
  dept_code: string | null;
  dept_name: string | null;
  is_active: boolean;
  must_change_password: boolean;
  password_updated_at: string | null;
  last_login_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface UserListResponse {
  items: UserSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface AssignableRole {
  role: string;
  label: string;
  scope: string;
  description: string;
}

export interface DepartmentOption {
  id: number;
  code: string;
  name: string;
  program_type: string | null;
}

export interface UserAuditLogEntry {
  id: number;
  institution_id: number;
  user_id: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  old_values: Record<string, unknown> | null;
  new_values: Record<string, unknown> | null;
  timestamp: string | null;
}

async function parseJsonOrThrow<T>(response: Response, fallbackMessage: string): Promise<T> {
  if (!response.ok) {
    let detail = fallbackMessage;
    try {
      const body = await response.json();
      if (typeof body?.detail === 'string' && body.detail.trim()) {
        detail = body.detail;
      } else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
        detail = String(body.detail[0].msg);
      }
    } catch {
      // Keep fallback message when body is non-JSON.
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

function base(): string {
  return `${getApiBaseUrl()}/api/v1/users`;
}

export const usersApi = {
  async listRoles(): Promise<AssignableRole[]> {
    const res = await authenticatedFetch(`${base()}/assignable-roles`);
    return parseJsonOrThrow<AssignableRole[]>(res, 'Failed to load assignable roles.');
  },

  async listDepartments(): Promise<DepartmentOption[]> {
    const res = await authenticatedFetch(`${base()}/departments`);
    return parseJsonOrThrow<DepartmentOption[]>(res, 'Failed to load departments.');
  },

  async listUsers(params: {
    search?: string;
    role?: string;
    dept_id?: number;
    is_active?: boolean;
    limit?: number;
    offset?: number;
  } = {}): Promise<UserListResponse> {
    const qs = new URLSearchParams();
    if (params.search?.trim()) qs.set('search', params.search.trim());
    if (params.role) qs.set('role', params.role);
    if (params.dept_id) qs.set('dept_id', String(params.dept_id));
    if (typeof params.is_active === 'boolean') qs.set('is_active', String(params.is_active));
    if (params.limit) qs.set('limit', String(params.limit));
    if (params.offset) qs.set('offset', String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    const res = await authenticatedFetch(`${base()}${suffix}`);
    return parseJsonOrThrow<UserListResponse>(res, 'Failed to load user accounts.');
  },

  async createUser(payload: {
    email: string;
    full_name?: string | null;
    role: string;
    dept_id?: number | null;
    password?: string;
    generate_temporary_password?: boolean;
    must_change_password?: boolean;
  }): Promise<{ user: UserSummary; temporary_password: string | null }> {
    const res = await authenticatedFetch(base(), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return parseJsonOrThrow(res, 'Failed to create user account.');
  },

  async updateUser(
    userId: number,
    payload: {
      full_name?: string | null;
      role?: string;
      dept_id?: number | null;
      clear_dept?: boolean;
    },
  ): Promise<UserSummary> {
    const res = await authenticatedFetch(`${base()}/${userId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return parseJsonOrThrow<UserSummary>(res, 'Failed to update user account.');
  },

  async activateUser(userId: number): Promise<UserSummary> {
    const res = await authenticatedFetch(`${base()}/${userId}/activate`, { method: 'POST' });
    return parseJsonOrThrow<UserSummary>(res, 'Failed to activate user account.');
  },

  async deactivateUser(userId: number): Promise<UserSummary> {
    const res = await authenticatedFetch(`${base()}/${userId}/deactivate`, { method: 'POST' });
    return parseJsonOrThrow<UserSummary>(res, 'Failed to deactivate user account.');
  },

  async resetPassword(
    userId: number,
    payload: {
      new_password?: string;
      generate_temporary_password?: boolean;
      must_change_password?: boolean;
    },
  ): Promise<{
    user_id: number;
    email: string;
    must_change_password: boolean;
    sessions_revoked: boolean;
    temporary_password: string | null;
  }> {
    const res = await authenticatedFetch(`${base()}/${userId}/reset-password`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return parseJsonOrThrow(res, 'Failed to reset user password.');
  },

  async listRecentAuditLogs(limit = 30): Promise<UserAuditLogEntry[]> {
    const res = await authenticatedFetch(`${base()}/audit-logs/recent?limit=${limit}`);
    return parseJsonOrThrow<UserAuditLogEntry[]>(res, 'Failed to load user audit logs.');
  },

  async changeOwnPassword(payload: {
    current_password: string;
    new_password: string;
  }): Promise<{ status: string; detail: string }> {
    const res = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/auth/change-password`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return parseJsonOrThrow(res, 'Failed to change password.');
  },
};
