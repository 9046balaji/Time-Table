import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { InstitutionOnboardingWizard } from '../InstitutionOnboardingWizard';

const {
  mockList,
  mockCreate,
  mockBootstrap,
  mockGetReadiness,
  mockGetCertificate,
} = vi.hoisted(() => ({
  mockList: vi.fn(),
  mockCreate: vi.fn(),
  mockBootstrap: vi.fn(),
  mockGetReadiness: vi.fn(),
  mockGetCertificate: vi.fn(),
}));

vi.mock('@/lib/institutionsApi', () => ({
  institutionsApi: {
    list: mockList,
    create: mockCreate,
    bootstrap: mockBootstrap,
    getReadiness: mockGetReadiness,
    getCertificate: mockGetCertificate,
  },
}));

describe('InstitutionOnboardingWizard', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockList.mockResolvedValue({
      data: [
        {
          id: 1,
          name: 'VFSTR University ACSE',
          short_name: 'VFSTR',
          working_days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
          daily_periods: 8,
          period_duration_minutes: 50,
          morning_start: '08:15',
          is_active: true,
        },
      ],
    });
  });

  it('provisions a new non-VFSTR college, runs starter bootstrap, and shows 5-dimension READY score', async () => {
    const collegeB = {
      id: 2,
      name: 'Bharat Engineering College',
      short_name: 'BHARAT-ENG',
      domain: 'bharat.edu',
      working_days: ['SUN', 'MON', 'TUE', 'WED', 'THU'],
      daily_periods: 7,
      period_duration_minutes: 50,
      morning_start: '08:00',
      is_active: true,
    };

    mockCreate.mockResolvedValue({
      data: {
        institution: collegeB,
        timegrid: { teaching_slots_created: 35 },
        constraints_seeded: 6,
      },
    });
    mockBootstrap.mockResolvedValue({
      data: {
        status: 'BOOTSTRAPPED',
        institution_id: 2,
        counts: { rooms: 3, faculty: 3, subjects: 4, sections: 2, elective_baskets_created: 1, assignments_created: 4 },
      },
    });
    mockGetReadiness.mockResolvedValue({
      data: {
        institution_id: 2,
        institution_name: 'Bharat Engineering College',
        short_name: 'BHARAT-ENG',
        readiness_score: 100,
        max_score: 100,
        gate_status: 'READY',
        operating_days: ['SUN', 'MON', 'TUE', 'WED', 'THU'],
        daily_periods: 7,
        usable_weekly_slots: 35,
        counts: { rooms: 3, faculty: 3, sections: 2 },
        dimensions: [
          { key: 'timegrid', label: 'TimeGrid & Intervals', score: 20, max_score: 20, status: 'PASS', detail: '35 usable slots' },
          { key: 'feasibility', label: 'Mathematical Pre-Flight & Clique Gate', score: 20, max_score: 20, status: 'PASS', detail: 'omega(G)=4/35' },
        ],
        preflight_diagnostics: { feasible: true },
        graph_audit: { is_feasible: true },
        blockers: [],
      },
    });
    mockGetCertificate.mockResolvedValue({
      data: {
        institution_id: 2,
        institution_name: 'Bharat Engineering College',
        short_name: 'BHARAT-ENG',
        version_id: 1,
        version_label: 'B-V1',
        publication_status: 'PUBLISHED',
        entries_count: 12,
        operating_days: ['SUN', 'MON', 'TUE', 'WED', 'THU'],
        max_period: 7,
        hard_violations: 0,
        soft_violations: 0,
        is_verified_conflict_free: true,
        conflict_breakdown: { room_clashes: 0, faculty_clashes: 0, section_clashes: 0, span_clashes: 0 },
        certificate_sha256: 'a'.repeat(64),
        verified_at: '2026-11-29T16:00:00Z',
      },
    });

    render(<InstitutionOnboardingWizard />);
    expect(await screen.findByText('VFSTR University ACSE')).toBeInTheDocument();

    // Open provisioning form and create College B
    fireEvent.click(screen.getByRole('button', { name: /Provision New College/i }));
    fireEvent.change(screen.getByLabelText(/Institution Full Name/i), { target: { value: 'Bharat Engineering College' } });
    fireEvent.change(screen.getByLabelText(/Short Code/i), { target: { value: 'BHARAT-ENG' } });
    fireEvent.change(screen.getByLabelText(/TimeGrid Calendar Preset/i), { target: { value: 'MIDDLE_EAST_SUN_THU' } });

    // Switch mockList to return College B too after creation
    mockList.mockResolvedValue({
      data: [
        {
          id: 1,
          name: 'VFSTR University ACSE',
          short_name: 'VFSTR',
          working_days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
          daily_periods: 8,
          period_duration_minutes: 50,
          morning_start: '08:15',
          is_active: true,
        },
        collegeB,
      ],
    });

    fireEvent.click(screen.getByRole('button', { name: /Create & Seed TimeGrid/i }));
    await waitFor(() => expect(mockCreate).toHaveBeenCalledTimes(1));
    expect(mockCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        short_name: 'BHARAT-ENG',
        preset_key: 'MIDDLE_EAST_SUN_THU',
        working_days: ['SUN', 'MON', 'TUE', 'WED', 'THU'],
        daily_periods: 7,
      }),
    );

    // Move to Step 3 Bootstrap and submit starter pack
    fireEvent.click(screen.getByRole('tab', { name: /3\. Campus, Rooms & CBCS/i }));
    fireEvent.click(screen.getByRole('button', { name: /Apply Starter Bootstrap & Run Readiness/i }));
    await waitFor(() => expect(mockBootstrap).toHaveBeenCalledWith(2, expect.objectContaining({ department_code: 'CSE' })));

    // Step 4 Readiness shows 100 / 100 READY + omega(G)=4/35
    expect(await screen.findByText('100 / 100')).toBeInTheDocument();
    expect(screen.getByText('READY')).toBeInTheDocument();
    expect(screen.getByText('omega(G)=4/35')).toBeInTheDocument();

    // Step 5 Verify SHA-256 provenance certificate
    fireEvent.click(screen.getByRole('tab', { name: /5\. Solve & Provenance/i }));
    fireEvent.click(screen.getByRole('button', { name: /Verify Integrity Certificate/i }));
    expect(await screen.findByText('VERIFIED ZERO-CLASH')).toBeInTheDocument();
    expect(screen.getByText('a'.repeat(64))).toBeInTheDocument();
  });

  it('surfaces BLOCKED_UNSAT pre-flight hardware blockers when deficits are returned', async () => {
    mockGetReadiness.mockResolvedValue({
      data: {
        institution_id: 1,
        institution_name: 'VFSTR University ACSE',
        short_name: 'VFSTR',
        readiness_score: 80,
        max_score: 100,
        gate_status: 'BLOCKED_UNSAT',
        operating_days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
        daily_periods: 8,
        usable_weekly_slots: 48,
        counts: { rooms: 2, faculty: 2, sections: 1 },
        dimensions: [
          { key: 'feasibility', label: 'Mathematical Pre-Flight & Clique Gate', score: 0, max_score: 20, status: 'BLOCKED', detail: 'omega(G)=4/48' },
        ],
        preflight_diagnostics: { feasible: false },
        graph_audit: { is_feasible: true },
        blockers: ['No active room satisfies shift/equipment/capacity profile for CSE-A · Q401.'],
      },
    });

    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');

    fireEvent.click(screen.getByRole('tab', { name: /4\. Readiness & Pre-Flight/i }));
    expect(await screen.findByText('BLOCKED_UNSAT')).toBeInTheDocument();
    expect(screen.getByText(/CSE-A · Q401/i)).toBeInTheDocument();
  });
});
