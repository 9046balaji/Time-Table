import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import SelfServicePage from '../page';

const mocks = vi.hoisted(() => ({
  authenticatedFetch: vi.fn(),
  getAuthToken: vi.fn(),
  getApiBaseUrl: vi.fn(() => 'http://local.test'),
}));

vi.mock('@/lib/api', () => ({
  getApiBaseUrl: mocks.getApiBaseUrl,
}));

vi.mock('@/lib/auth', () => ({
  AUTH_STATE_EVENT: 'auth-state-change',
  authenticatedFetch: mocks.authenticatedFetch,
  getAuthToken: mocks.getAuthToken,
}));

vi.mock('recharts', () => ({
  ResponsiveContainer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  PieChart: ({ children }: { children: React.ReactNode }) => <svg>{children}</svg>,
  Pie: ({ children }: { children: React.ReactNode }) => <g>{children}</g>,
  Cell: () => null,
  Tooltip: () => null,
}));

function makeToken(role: string) {
  const payload = btoa(JSON.stringify({ sub: `${role.toLowerCase()}@test.edu`, role }));
  return `hdr.${payload}.sig`;
}

const sampleRooms = [
  {
    room: { room_id: 1, code: 'H-215', room_type: 'classroom', capacity: 60, block: 'H-Block', gpu_capable: false, is_available: true },
    owners: ['rm@test.edu'],
    submission: { id: 10, entity_type: 'ROOM', entity_id: 1, owner_email: 'rm@test.edu', status: 'LOCKED', revision: 2 },
    is_locked: true,
  },
  {
    room: { room_id: 2, code: 'GPU-101', room_type: 'computer_lab', capacity: 40, block: 'A-Block', gpu_capable: true, is_available: true },
    owners: [],
    submission: null,
    is_locked: false,
  },
];

const sampleQueue = [
  {
    id: 21,
    entity_type: 'ROOM',
    entity_id: 1,
    owner_email: 'rm@test.edu',
    status: 'UNLOCK_REQUESTED',
    revision: 3,
    unlock_reason: 'Projector maintenance',
    updated_at: '2026-12-26T10:00:00Z',
  },
];

const sampleFaculty = {
  profile: {
    faculty_id: 7,
    employee_id: 'EMP-07',
    name: 'Dr. Kavya Rao',
    email: 'faculty@test.edu',
    designation: 'Associate Professor',
    max_hours_per_week: 16,
    max_daily_classes: 4,
    relief_hours: 2,
    availability: { MON: [1, 2] },
    subject_preferences: ['CS201'],
  },
  submission: {
    id: 30,
    entity_type: 'FACULTY',
    entity_id: 7,
    owner_email: 'faculty@test.edu',
    status: 'DRAFT',
    revision: 1,
    has_approved_snapshot: false,
  },
  is_locked: false,
  available_subjects: [
    { code: 'CS201', name: 'Data Structures' },
    { code: 'CS301', name: 'Operating Systems' },
  ],
  history: [{ id: 1, action: 'SELF_SERVICE_DRAFT_SAVED', entity_type: 'FACULTY', entity_id: '7', user_id: 'faculty@test.edu', timestamp: '2026-12-26T09:00:00Z' }],
};

describe('Self-Service & Approvals page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders admin approval queue, owner removal confirmation, and room filters', async () => {
    mocks.getAuthToken.mockReturnValue(makeToken('ADMIN'));
    mocks.authenticatedFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.endsWith('/admin/submissions')) return { ok: true, json: async () => sampleQueue };
      if (url.includes('/history')) return { ok: true, json: async () => [] };
      if (url.endsWith('/rooms/me')) return { ok: true, json: async () => sampleRooms };
      if (url.includes('/owners/') && init?.method === 'DELETE') return { ok: true, json: async () => ({}) };
      if (url.endsWith('/review') && init?.method === 'POST') return { ok: true, json: async () => ({}) };
      return { ok: true, json: async () => ({}) };
    });

    render(<SelfServicePage />);
    expect(await screen.findByText('Submissions queue')).toBeInTheDocument();
    expect(screen.getByText(/Projector maintenance/)).toBeInTheDocument();

    // Remove owner opens confirmation dialog and sends DELETE
    fireEvent.click(screen.getByRole('button', { name: 'Remove rm@test.edu from room H-215' }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove Owner' }));
    await waitFor(() =>
      expect(mocks.authenticatedFetch).toHaveBeenCalledWith(
        'http://local.test/api/v1/self-service/rooms/1/owners/rm%40test.edu',
        expect.objectContaining({ method: 'DELETE' }),
      ),
    );

    // Switch to My Managed Rooms tab and filter GPU room
    fireEvent.click(screen.getByRole('tab', { name: /My Managed Rooms/ }));
    expect(await screen.findByText('H-215')).toBeInTheDocument();
    expect(screen.getByText('GPU-101')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Search rooms'), { target: { value: 'GPU' } });
    expect(screen.queryByText('H-215')).not.toBeInTheDocument();
    expect(screen.getByText('GPU-101')).toBeInTheDocument();
  });

  it('edits and persists faculty weekly availability matrix and subject preferences', async () => {
    mocks.getAuthToken.mockReturnValue(makeToken('FACULTY'));
    mocks.authenticatedFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.endsWith('/faculty/me') && (!init?.method || init.method === 'GET')) {
        return { ok: true, json: async () => sampleFaculty };
      }
      if (url.endsWith('/faculty/me') && init?.method === 'PUT') {
        return { ok: true, json: async () => ({ profile: sampleFaculty.profile, submission: sampleFaculty.submission, is_locked: false }) };
      }
      return { ok: true, json: async () => ({}) };
    });

    render(<SelfServicePage />);
    expect(await screen.findByText('Dr. Kavya Rao')).toBeInTheDocument();
    // Toggle TUE period 3 on the availability matrix
    fireEvent.click(screen.getByRole('button', { name: 'TUE period 3 not marked' }));
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument();
    // Select CS301
    fireEvent.click(screen.getByRole('button', { name: /CS301/ }));
    // Save draft
    fireEvent.click(screen.getByRole('button', { name: 'Save Draft' }));
    await waitFor(() =>
      expect(mocks.authenticatedFetch).toHaveBeenCalledWith(
        'http://local.test/api/v1/self-service/faculty/me',
        expect.objectContaining({
          method: 'PUT',
          body: JSON.stringify({
            max_hours_per_week: 16,
            max_daily_classes: 4,
            relief_hours: 2,
            availability: { MON: [1, 2], TUE: [3] },
            subject_preferences: ['CS201', 'CS301'],
          }),
        }),
      ),
    );
  });

  it('shows helpful guidance when no faculty profile is linked', async () => {
    mocks.getAuthToken.mockReturnValue(makeToken('FACULTY'));
    mocks.authenticatedFetch.mockResolvedValue({ ok: false, status: 404, json: async () => ({ detail: 'Not found' }) });

    render(<SelfServicePage />);
    expect(await screen.findByText('No faculty profile linked to this account')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Open Faculty Directory/ })).toHaveAttribute('href', '/configure?tab=faculty');
  });
});
