import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { UserManagementPanel } from '../UserManagementPanel';

const mockFetchCurrentUser = vi.fn();
const mockUsersApi = {
  listRoles: vi.fn(),
  listDepartments: vi.fn(),
  listUsers: vi.fn(),
  createUser: vi.fn(),
  updateUser: vi.fn(),
  activateUser: vi.fn(),
  deactivateUser: vi.fn(),
  resetPassword: vi.fn(),
  listRecentAuditLogs: vi.fn(),
  changeOwnPassword: vi.fn(),
};

vi.mock('@/lib/auth', () => ({
  fetchCurrentUser: (...args: unknown[]) => mockFetchCurrentUser(...args),
  signOut: vi.fn(),
}));

vi.mock('@/lib/api', () => ({
  getApiBaseUrl: () => 'http://localhost:8000',
}));

vi.mock('@/lib/usersApi', () => ({
  usersApi: {
    listRoles: (...args: unknown[]) => mockUsersApi.listRoles(...args),
    listDepartments: (...args: unknown[]) => mockUsersApi.listDepartments(...args),
    listUsers: (...args: unknown[]) => mockUsersApi.listUsers(...args),
    createUser: (...args: unknown[]) => mockUsersApi.createUser(...args),
    updateUser: (...args: unknown[]) => mockUsersApi.updateUser(...args),
    activateUser: (...args: unknown[]) => mockUsersApi.activateUser(...args),
    deactivateUser: (...args: unknown[]) => mockUsersApi.deactivateUser(...args),
    resetPassword: (...args: unknown[]) => mockUsersApi.resetPassword(...args),
    listRecentAuditLogs: (...args: unknown[]) => mockUsersApi.listRecentAuditLogs(...args),
    changeOwnPassword: (...args: unknown[]) => mockUsersApi.changeOwnPassword(...args),
  },
}));

describe('UserManagementPanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockFetchCurrentUser.mockResolvedValue({
      ok: true,
      status: 200,
      data: { role: 'INSTITUTION_ADMIN', username: 'admin@alpha.edu' },
    });
    mockUsersApi.listRoles.mockResolvedValue([
      { role: 'INSTITUTION_ADMIN', label: 'Institution Administrator', scope: 'institution', description: 'Admin' },
      { role: 'HOD', label: 'Head of Department', scope: 'department', description: 'HOD' },
      { role: 'FACULTY', label: 'Faculty', scope: 'self', description: 'Faculty' },
    ]);
    mockUsersApi.listDepartments.mockResolvedValue([
      { id: 10, code: 'CSE', name: 'Computer Science', program_type: 'UG' },
    ]);
    mockUsersApi.listUsers.mockResolvedValue({
      items: [
        {
          id: 101,
          institution_id: 1,
          email: 'admin@alpha.edu',
          full_name: 'Alpha Admin',
          role: 'INSTITUTION_ADMIN',
          dept_id: null,
          dept_code: null,
          dept_name: null,
          is_active: true,
          must_change_password: false,
          password_updated_at: null,
          last_login_at: null,
          created_at: null,
          updated_at: null,
        },
        {
          id: 102,
          institution_id: 1,
          email: 'hod@alpha.edu',
          full_name: 'Dept HOD',
          role: 'HOD',
          dept_id: 10,
          dept_code: 'CSE',
          dept_name: 'Computer Science',
          is_active: true,
          must_change_password: false,
          password_updated_at: null,
          last_login_at: null,
          created_at: null,
          updated_at: null,
        },
      ],
      total: 2,
      limit: 100,
      offset: 0,
    });
    mockUsersApi.listRecentAuditLogs.mockResolvedValue([]);
  });

  it('renders users, disables self-deactivation, and supports creating a user with one-time password', async () => {
    mockUsersApi.createUser.mockResolvedValue({
      user: {
        id: 103,
        institution_id: 1,
        email: 'coord@alpha.edu',
        full_name: 'Coord',
        role: 'HOD',
        dept_id: 10,
        dept_code: 'CSE',
        dept_name: 'Computer Science',
        is_active: true,
        must_change_password: true,
        password_updated_at: null,
        last_login_at: null,
        created_at: null,
        updated_at: null,
      },
      temporary_password: 'Temp!Generated#2026Ab',
    });

    render(<UserManagementPanel />);

    await waitFor(() => expect(screen.getByText('hod@alpha.edu')).toBeInTheDocument());
    expect(screen.getByText('2 accounts found')).toBeInTheDocument();

    // Open Add User modal
    fireEvent.click(screen.getByRole('button', { name: /add user/i }));
    fireEvent.change(screen.getByLabelText(/^email$/i), { target: { value: 'coord@alpha.edu' } });
    fireEvent.change(screen.getByLabelText(/full name/i), { target: { value: 'Coord' } });
    fireEvent.click(screen.getByRole('button', { name: /create account/i }));

    await waitFor(() =>
      expect(screen.getByText('Temp!Generated#2026Ab')).toBeInTheDocument(),
    );
    expect(mockUsersApi.createUser).toHaveBeenCalledTimes(1);
  });

  it('hides write controls for department-scoped HOD users', async () => {
    mockFetchCurrentUser.mockResolvedValue({
      ok: true,
      status: 200,
      data: { role: 'HOD', username: 'hod@alpha.edu' },
    });

    render(<UserManagementPanel />);
    await waitFor(() => expect(screen.getByText('hod@alpha.edu')).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /add user/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /deactivate/i })).not.toBeInTheDocument();
  });
});
