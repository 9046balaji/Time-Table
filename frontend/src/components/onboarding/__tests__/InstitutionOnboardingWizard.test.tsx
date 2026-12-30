import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import { InstitutionOnboardingWizard } from '../InstitutionOnboardingWizard';

const {
  mockList,
  mockCreate,
  mockBootstrap,
  mockPreviewBootstrap,
  mockGetReadiness,
  mockGetCertificate,
  mockSwitchSession,
  mockListTimeGrid,
  mockListAcademicYears,
  mockListConstraints,
  mockUpdateConstraint,
  mockListVersions,
  mockGetPresets,
} = vi.hoisted(() => ({
  mockList: vi.fn(),
  mockCreate: vi.fn(),
  mockBootstrap: vi.fn(),
  mockPreviewBootstrap: vi.fn(),
  mockGetReadiness: vi.fn(),
  mockGetCertificate: vi.fn(),
  mockSwitchSession: vi.fn(),
  mockListTimeGrid: vi.fn(),
  mockListAcademicYears: vi.fn(),
  mockListConstraints: vi.fn(),
  mockUpdateConstraint: vi.fn(),
  mockListVersions: vi.fn(),
  mockGetPresets: vi.fn(),
}));

const backendPresetCatalog = [
  {
    key: 'INTERNATIONAL_5X7_MWF',
    label: 'Server International Calendar',
    working_days: ['MON', 'TUE', 'WED', 'THU', 'FRI'],
    daily_periods: 7,
    period_duration_minutes: 55,
    morning_start: '09:00',
    shift_codes: ['REGULAR'],
    breaks: [{ label: 'Server Lunch', interval_type: 'MEAL_INTERVAL', after_period: 4, duration_minutes: 50 }],
  },
  {
    key: 'MIDDLE_EAST_SUN_THU',
    label: 'Server Sun–Thu Calendar',
    working_days: ['SUN', 'MON', 'TUE', 'WED', 'THU'],
    daily_periods: 7,
    period_duration_minutes: 50,
    morning_start: '08:00',
    shift_codes: ['REGULAR'],
    breaks: [{ label: 'Server Prayer', interval_type: 'PRAYER_INTERVAL', after_period: 4, duration_minutes: 45 }],
  },
];

vi.mock('@/lib/institutionsApi', () => ({
  institutionsApi: {
    list: mockList,
    create: mockCreate,
    bootstrap: mockBootstrap,
    previewBootstrap: mockPreviewBootstrap,
    getReadiness: mockGetReadiness,
    getCertificate: mockGetCertificate,
    switchSession: mockSwitchSession,
    listTimeGrid: mockListTimeGrid,
    listAcademicYears: mockListAcademicYears,
    listConstraints: mockListConstraints,
    updateConstraint: mockUpdateConstraint,
    listVersions: mockListVersions,
    getPresets: mockGetPresets,
  },
}));

describe('InstitutionOnboardingWizard', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockListTimeGrid.mockReset().mockResolvedValue({ data: [] });
    mockListAcademicYears.mockReset();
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
    mockPreviewBootstrap.mockResolvedValue({
      data: {
        status: 'PREVIEW',
        institution_id: 2,
        academic_year: 2026,
        semester: 1,
        source_revision: 0,
        payload_digest: 'digest',
        preview_token: 'preview-token-1234567890',
        expires_in_seconds: 600,
        operations: [{ entity: 'rooms', action: 'create', key: 'R-101', row_id: null, fields: { capacity: { before: null, after: 60 } } }],
        summary: { create: 1, update: 0, unchanged: 0, retained: 0, rejected: 0 },
      },
    });
    mockGetPresets.mockResolvedValue({ data: backendPresetCatalog });
    mockListAcademicYears.mockResolvedValue({ data: [] });
  });

  it('opens provisioning from a later step and identifies the active campus section', async () => {
    render(<InstitutionOnboardingWizard />);
    const institution = await screen.findByRole('button', { name: 'VFSTR University ACSE' });
    expect(institution).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', { name: /4\. Rooms and faculty/i }));
    const rooms = screen.getByRole('button', { name: /^Rooms \(/ });
    fireEvent.click(rooms);
    expect(rooms).toHaveAttribute('aria-pressed', 'true');
    const provision = screen.getByRole('button', { name: /Provision New College/i });
    fireEvent.click(provision);
    expect(provision).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('heading', { name: /Provision New Institution Tenant/i })).toBeVisible();
    expect(mockBootstrap).not.toHaveBeenCalled();
  });

  it('keeps bootstrap blank for a selected institution until the user explicitly loads sample data', async () => {
    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    expect(screen.getByRole('button', { name: /1\. Select or Create College/i })).toHaveAttribute('aria-current', 'step');
    expect(screen.queryByRole('tablist')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /2\. Academic structure/i }));

    expect(screen.getByLabelText(/^Department Code/)).toHaveValue('');
    expect(screen.getByLabelText(/^Department Name/)).toHaveValue('');
    expect(mockBootstrap).not.toHaveBeenCalled();

    fireEvent.click(screen.getByText(/Sample data & bulk tools/i));
    fireEvent.click(screen.getByRole('button', { name: /Load Demo Starter Pack/i }));
    expect(screen.getByRole('alertdialog')).toHaveTextContent('fictional demo data');
    fireEvent.click(screen.getByRole('button', { name: /Load sample data/i }));
    expect(screen.getByLabelText(/^Department Code/)).toHaveValue('CSE');
    expect(mockBootstrap).not.toHaveBeenCalled();
  });

  it('blocks Verify while bootstrap persistence is pending or read-back is unverified', async () => {
    mockGetReadiness.mockResolvedValue({
      data: {
        institution_id: 1,
        institution_name: 'VFSTR University ACSE',
        short_name: 'VFSTR',
        readiness_score: 100,
        max_score: 100,
        gate_status: 'READY',
        operating_days: ['MON'],
        daily_periods: 1,
        usable_weekly_slots: 1,
        counts: { rooms: 1, faculty: 1, sections: 1, constraints_enabled: 1 },
        dimensions: [],
        preflight_diagnostics: { feasible: true },
        graph_audit: { is_feasible: true },
        blockers: [],
      },
    });
    let resolveBootstrap: ((response: { data: Record<string, unknown> }) => void) | undefined;
    mockBootstrap.mockImplementationOnce(() => new Promise((resolve) => {
      resolveBootstrap = resolve;
    }));

    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    fireEvent.click(screen.getByRole('button', { name: /7\. Readiness review/i }));
    expect(await screen.findByText('100 / 100')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /2\. Academic structure/i }));
    fireEvent.click(screen.getByText(/Sample data & bulk tools/i));
    fireEvent.click(screen.getByRole('button', { name: /Load Demo Starter Pack/i }));
    fireEvent.click(screen.getByRole('button', { name: /Load sample data/i }));
    fireEvent.click(screen.getByRole('button', { name: /Preview bootstrap changes/i }));
    await screen.findByRole('region', { name: /Review server bootstrap preview/i });
    fireEvent.click(screen.getByRole('button', { name: /Confirm reviewed changes and save/i }));
    await waitFor(() => expect(mockBootstrap).toHaveBeenCalledTimes(1));

    const verifyStep = screen.getByRole('button', { name: /8\. Generate and verify/i });
    expect(verifyStep).toHaveAttribute('aria-disabled', 'true');
    fireEvent.click(verifyStep);
    expect(screen.queryByText(/Verify saved timetable/i)).not.toBeInTheDocument();

    await act(async () => {
      resolveBootstrap?.({
        data: {
          status: 'BOOTSTRAPPED',
          institution_id: 1,
          counts: { rooms: 1 },
          readback: { verified: false, persisted: [], unresolved: [{ entity: 'rooms', key: 'VFSTR-R101' }] },
        },
      });
    });
    expect(await screen.findByText(/refresh is required before continuing/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /8\. Generate and verify/i })).toHaveAttribute('aria-disabled', 'true');
  });

  it('creates a tenant without a default calendar when calendar setup is deferred', async () => {
    mockGetPresets.mockRejectedValue(new Error('preset service unavailable'));
    mockCreate.mockResolvedValue({
      data: {
        institution: {
          id: 2,
          name: 'College B',
          short_name: 'COLLEGE-B',
          working_days: ['MON', 'TUE', 'WED', 'THU', 'FRI'],
          daily_periods: 7,
          period_duration_minutes: 55,
          morning_start: '09:00',
          is_active: true,
        },
        timegrid: { status: 'DEFERRED' },
        constraints_seeded: 6,
      },
    });

    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    fireEvent.click(screen.getByRole('button', { name: /Provision New College/i }));
    await screen.findByRole('alert');
    fireEvent.change(screen.getByLabelText(/Institution Full Name/i), { target: { value: 'College B' } });
    fireEvent.change(screen.getByLabelText(/Short Code/i), { target: { value: 'COLLEGE-B' } });
    fireEvent.change(screen.getByLabelText(/Timezone \(IANA\)/i), { target: { value: 'Europe/Oslo' } });
    fireEvent.change(screen.getByLabelText(/Academic Year Start Month/i), { target: { value: '8' } });
    fireEvent.click(screen.getByLabelText(/Configure calendars after creating the tenant/i));
    fireEvent.click(screen.getByRole('button', { name: 'MON' }));
    fireEvent.change(screen.getByLabelText('Daily Periods'), { target: { value: '3' } });
    fireEvent.change(screen.getByLabelText(/Period Duration/i), { target: { value: '40' } });
    fireEvent.change(screen.getByLabelText(/Morning Start Time/i), { target: { value: '08:00' } });

    const createButton = screen.getByRole('button', { name: /Create College \(Calendar Later\) & Continue/i });
    expect(createButton).toBeEnabled();
    fireEvent.click(createButton);

    await waitFor(() => expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({
      short_name: 'COLLEGE-B',
      defer_timegrid: true,
      country: undefined, timezone: 'Europe/Oslo', academic_year_start_month: 8,
      working_days: ['MON'], daily_periods: 3, period_duration_minutes: 40,
    })));
    expect(await screen.findByText(/without a calendar/i)).toBeInTheDocument();
  });

  it('shows academic-period read failures and retries without pretending the default grid loaded', async () => {
    mockListAcademicYears.mockRejectedValueOnce(new Error('period service unavailable'));
    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    fireEvent.click(screen.getByRole('button', { name: /3\. Calendar and shifts/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('period service unavailable');
    expect(mockListTimeGrid).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Retry calendar load/i }));
    await waitFor(() => expect(mockListTimeGrid).toHaveBeenCalledWith(1, undefined, undefined));
  });

  it('prevents manual readiness checks while period selection is unresolved', async () => {
    mockListAcademicYears.mockRejectedValueOnce(new Error('period service unavailable'));
    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    fireEvent.click(screen.getByRole('button', { name: /3\. Calendar and shifts/i }));
    await screen.findByRole('alert');
    fireEvent.click(screen.getByRole('button', { name: /7\. Readiness review/i }));
    expect(screen.queryByRole('button', { name: /Re-Evaluate Readiness/i })).not.toBeInTheDocument();
    expect(mockGetReadiness).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /Review calendar and shifts/i }));
    await waitFor(() => expect(mockListTimeGrid).toHaveBeenCalledWith(1, undefined, undefined));
  });

  it('ignores an older calendar response after the selected academic year changes', async () => {
    mockListAcademicYears.mockResolvedValue({
      data: [
        { id: 101, year: 2026, semester: 1, label: '2026 Semester 1', is_current: true },
        { id: 102, year: 2027, semester: 1, label: '2027 Semester 1', is_current: false },
      ],
    });
    let resolveFirst: ((response: { data: Array<Record<string, unknown>> }) => void) | undefined;
    let resolveSecond: ((response: { data: Array<Record<string, unknown>> }) => void) | undefined;
    mockListTimeGrid.mockImplementation((_institutionId, _shiftCode, yearId) => new Promise((resolve) => {
      if (yearId === 101) resolveFirst = resolve;
      if (yearId === 102) resolveSecond = resolve;
    }));

    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    fireEvent.click(screen.getByRole('button', { name: /3\. Calendar and shifts/i }));
    await waitFor(() => expect(resolveFirst).toBeDefined());
    fireEvent.change(screen.getByLabelText(/Academic period calendar/i), { target: { value: '102' } });
    await waitFor(() => expect(resolveSecond).toBeDefined());

    const slot = (id: number, period: number, label: string) => ({
      id,
      shift_id: 'REGULAR',
      day: 'MON',
      period,
      slot_label: label,
      start_time: '08:00:00',
      end_time: '08:50:00',
      duration_minutes: 50,
      is_blocked: false,
      interval_type: 'TEACHING_PERIOD',
    });
    await act(async () => {
      resolveSecond?.({ data: [slot(2, 2, 'NEW-YEAR-P2')] });
    });
    await act(async () => {
      resolveFirst?.({ data: [slot(1, 1, 'OLD-YEAR-P1')] });
    });

    expect(mockListTimeGrid.mock.calls.map((call) => call[2])).toEqual([101, 102]);
    expect(screen.getByText('1 teaching • 0 break')).toBeInTheDocument();
    expect(await screen.findByText('NEW-YEAR-P2')).toBeInTheDocument();
    expect(screen.queryByText('OLD-YEAR-P1')).not.toBeInTheDocument();
  });

  it('evaluates readiness for the selected academic year and shift', async () => {
    mockListAcademicYears.mockResolvedValue({
      data: [
        { id: 101, year: 2026, semester: 1, label: '2026 Semester 1', is_current: true },
        { id: 102, year: 2027, semester: 1, label: '2027 Semester 1', is_current: false },
      ],
    });
    const slot = (id: number, shift_id: string) => ({
      id,
      shift_id,
      day: 'MON',
      period: 1,
      slot_label: `${shift_id} P1`,
      start_time: '08:00:00',
      end_time: '08:50:00',
      duration_minutes: 50,
      is_blocked: false,
      interval_type: 'TEACHING_PERIOD',
      academic_year_id: 102,
    });
    mockListTimeGrid.mockResolvedValue({ data: [slot(1, 'MORNING'), slot(2, 'EVENING')] });
    mockGetReadiness.mockResolvedValue({
      data: {
        institution_id: 1,
        institution_name: 'VFSTR University ACSE',
        short_name: 'VFSTR',
        academic_year_id: 102,
        shift_code: 'EVENING',
        aggregate_active_shifts: false,
        readiness_score: 100,
        max_score: 100,
        gate_status: 'READY',
        operating_days: ['MON'],
        daily_periods: 1,
        usable_weekly_slots: 1,
        counts: { rooms: 1, faculty: 1, sections: 1, constraints_enabled: 1 },
        dimensions: [],
        preflight_diagnostics: {},
        graph_audit: {},
        blockers: [],
        warnings: [],
      },
    });

    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    fireEvent.click(screen.getByRole('button', { name: /3\. Calendar and shifts/i }));
    await screen.findByText('MORNING P1');
    fireEvent.change(screen.getByLabelText(/Academic period calendar/i), { target: { value: '102' } });
    await waitFor(() => expect(mockListTimeGrid).toHaveBeenCalledWith(1, undefined, 102));
    const leave = new Event('beforeunload', { cancelable: true });
    window.dispatchEvent(leave);
    expect(leave.defaultPrevented).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'EVENING' }));
    expect(screen.getByText('EVENING P1')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /7\. Readiness review/i }));
    expect(await screen.findByText('100 / 100')).toBeInTheDocument();
    expect(mockGetReadiness).toHaveBeenCalledWith(1, 102, 'EVENING', false, false);
    expect(screen.getByText(/Academic year 102 · Shift EVENING/i)).toBeInTheDocument();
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
        readback: { verified: true, persisted: [{ entity: 'rooms', key: 'R-101', row_id: 1 }], unresolved: [] },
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
        aggregate_active_shifts: true,
        shift_codes: ['REGULAR'],
        readiness_by_shift: [{
          shift_code: 'REGULAR',
          gate_status: 'READY',
          readiness_score: 100,
          usable_weekly_slots: 35,
          blockers: [],
          warnings: [],
        }],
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
    mockListVersions.mockResolvedValue({
      data: [{ id: 1, version_label: 'B-V1', source: 'SOLVER', is_current: true }],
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
    const presetSelect = screen.getByLabelText(/TimeGrid Calendar Preset/i);
    await screen.findByRole('option', { name: 'Server Sun–Thu Calendar' });
    expect(Array.from(presetSelect.querySelectorAll('option')).map((option) => option.textContent)).toEqual(
      backendPresetCatalog.map((preset) => preset.label),
    );
    fireEvent.change(screen.getByLabelText(/Institution Full Name/i), { target: { value: 'Bharat Engineering College' } });
    fireEvent.change(screen.getByLabelText(/Short Code/i), { target: { value: 'BHARAT-ENG' } });
    fireEvent.change(screen.getByLabelText(/Country \(optional\)/), { target: { value: 'AE' } });
    fireEvent.change(presetSelect, { target: { value: 'MIDDLE_EAST_SUN_THU' } });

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

    fireEvent.click(screen.getByRole('button', { name: /Create & Continue to Structure/i }));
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
    fireEvent.click(screen.getByRole('button', { name: /2\. Academic structure/i }));
    fireEvent.click(screen.getByText(/Sample data & bulk tools/i));
    fireEvent.click(screen.getByRole('button', { name: /Load Demo Starter Pack/i }));
    fireEvent.click(screen.getByRole('button', { name: /Load sample data/i }));
    fireEvent.click(screen.getByRole('button', { name: /Preview bootstrap changes/i }));
    expect(await screen.findByRole('region', { name: /Review server bootstrap preview/i })).toBeInTheDocument();
    expect(screen.getByText(/No data has been saved/)).toBeInTheDocument();
    expect(screen.getByText(/Review all 1 entity operations/)).toBeInTheDocument();
    expect(screen.getAllByText('create')).toHaveLength(2);
    expect(mockBootstrap).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /Confirm reviewed changes and save/i }));
    await waitFor(() => expect(mockBootstrap).toHaveBeenCalledWith(
      2,
      expect.objectContaining({ department_code: 'CSE' }),
      'preview-token-1234567890',
    ));

    // Stage 7 Readiness shows 100 / 100 Ready to generate + omega(G)=4/35
    expect(await screen.findByText('100 / 100')).toBeInTheDocument();
    expect(screen.getAllByText('Ready to generate')).toHaveLength(2);
    fireEvent.click(screen.getByText(/Technical diagnostics & data audit/i));
    expect(screen.getByText('omega(G)=4/35')).toBeInTheDocument();
    expect(screen.getByText('Readiness by shift')).toBeInTheDocument();
    expect(mockGetReadiness).toHaveBeenCalledWith(2, undefined, undefined, true, true);

    // Stage 8 Generate & Verify SHA-256 provenance certificate
    fireEvent.click(screen.getByRole('button', { name: /8\. Generate and verify/i }));
    expect(await screen.findByText(/#1 — B-V1/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Verify Integrity Certificate/i }));
    expect(await screen.findByText('VERIFIED ZERO-CLASH')).toBeInTheDocument();
    expect(screen.getByText(/Setup complete & timetable verified/i)).toBeInTheDocument();
    fireEvent.click(screen.getByText(/Technical provenance details/i));
    expect(screen.getByText('a'.repeat(64))).toBeInTheDocument();
  });

  it('preserves manual calendar overrides including a break after the final teaching period', async () => {
    mockCreate.mockResolvedValue({
      data: {
        institution: {
          id: 4,
          name: 'Custom Calendar College',
          short_name: 'CUSTOM-CAL',
          working_days: ['MON', 'TUE', 'WED', 'THU', 'FRI'],
          daily_periods: 8,
          period_duration_minutes: 45,
          morning_start: '07:45',
          is_active: true,
        },
        timegrid: { teaching_slots_created: 40 },
      },
    });

    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    fireEvent.click(screen.getByRole('button', { name: /Provision New College/i }));
    await screen.findByRole('option', { name: 'Server International Calendar' });
    fireEvent.change(screen.getByLabelText(/Institution Full Name/i), { target: { value: 'Custom Calendar College' } });
    fireEvent.change(screen.getByLabelText(/Short Code/i), { target: { value: 'CUSTOM-CAL' } });
    fireEvent.change(screen.getByLabelText(/Country \(optional\)/), { target: { value: 'GB' } });
    fireEvent.change(screen.getByLabelText('Daily Periods'), { target: { value: '8' } });
    fireEvent.change(screen.getByLabelText(/Period Duration/i), { target: { value: '45' } });
    fireEvent.change(screen.getByLabelText(/Morning Start Time/i), { target: { value: '07:45' } });
    fireEvent.change(screen.getByLabelText(/After Period/i), { target: { value: '8' } });
    fireEvent.change(screen.getByLabelText(/Minutes/i), { target: { value: '35' } });

    fireEvent.click(screen.getByRole('button', { name: /Create & Continue to Structure/i }));
    await waitFor(() => expect(mockCreate).toHaveBeenCalledTimes(1));
    expect(mockCreate).toHaveBeenCalledWith(expect.objectContaining({
      daily_periods: 8,
      period_duration_minutes: 45,
      morning_start: '07:45',
      breaks: [expect.objectContaining({ after_period: 8, duration_minutes: 35 })],
    }));
  });

  it('blocks invalid day caps instead of silently dropping them from the create payload', async () => {
    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    fireEvent.click(screen.getByRole('button', { name: /Provision New College/i }));
    await screen.findByRole('option', { name: 'Server International Calendar' });
    fireEvent.change(screen.getByLabelText(/Institution Full Name/i), { target: { value: 'Invalid Cap College' } });
    fireEvent.change(screen.getByLabelText(/Short Code/i), { target: { value: 'INVALID-CAP' } });
    fireEvent.change(screen.getByLabelText(/Country \(optional\)/), { target: { value: 'AU' } });
    const fridayCap = screen.getByLabelText('FRI:');
    fireEvent.change(fridayCap, { target: { value: '9' } });
    expect(fridayCap).toBeInvalid();

    fireEvent.click(screen.getByRole('button', { name: /Create & Continue to Structure/i }));

    expect(mockCreate).not.toHaveBeenCalled();
  });

  it('gates institution creation when the backend preset catalog fails and retries from the server', async () => {
    mockGetPresets
      .mockRejectedValueOnce(new Error('preset service unavailable'))
      .mockResolvedValueOnce({ data: backendPresetCatalog });

    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    fireEvent.click(screen.getByRole('button', { name: /Provision New College/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/preset service unavailable/i);
    const createButton = screen.getByRole('button', { name: /Create & Continue to Structure/i });
    expect(createButton).toBeDisabled();
    expect(mockCreate).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Retry preset loading/i }));
    await screen.findByRole('option', { name: 'Server International Calendar' });
    expect(createButton).toBeEnabled();
    expect(mockGetPresets).toHaveBeenCalledTimes(2);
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

    fireEvent.click(screen.getByRole('button', { name: /7\. Readiness review/i }));
    expect(await screen.findByText('Schedule conflict detected')).toBeInTheDocument();
    expect(screen.getByText(/CSE-A · Q401/i)).toBeInTheDocument();
  });

  it('supports tenant switchSession, live TimeGrid preview, constraint policy toggle, and dynamic version selection', async () => {
    mockSwitchSession.mockResolvedValue({
      data: {
        access_token: 'switched-jwt',
        institution_id: 1,
        institution: {
          id: 1,
          name: 'VFSTR University ACSE',
          short_name: 'VFSTR',
          working_days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
          daily_periods: 8,
          period_duration_minutes: 50,
          morning_start: '08:15',
          is_active: true,
        },
      },
    });
    mockListTimeGrid.mockResolvedValue({
      data: [
        {
          id: 10,
          shift_id: 'REGULAR',
          day: 'MON',
          period: 1,
          slot_label: 'P1',
          start_time: '08:15:00',
          end_time: '09:05:00',
          duration_minutes: 50,
          is_blocked: false,
          interval_type: 'TEACHING_PERIOD',
        },
        {
          id: 11,
          shift_id: 'REGULAR',
          day: 'MON',
          period: 2,
          slot_label: 'LUNCH',
          start_time: '12:00:00',
          end_time: '13:00:00',
          duration_minutes: 60,
          is_blocked: true,
          interval_type: 'MEAL_INTERVAL',
        },
      ],
    });
    mockGetReadiness.mockResolvedValue({
      data: {
        institution_id: 1,
        institution_name: 'VFSTR University ACSE',
        short_name: 'VFSTR',
        readiness_score: 100,
        max_score: 100,
        gate_status: 'READY',
        operating_days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
        daily_periods: 8,
        usable_weekly_slots: 48,
        counts: { rooms: 5, faculty: 5, sections: 2, constraints_enabled: 1 },
        dimensions: [],
        preflight_diagnostics: { feasible: true },
        graph_audit: { is_feasible: true },
        blockers: [],
      },
    });
    mockListConstraints.mockResolvedValue({
      data: [
        {
          id: 1,
          institution_id: 1,
          constraint_code: 'NO_CLASH_ROOM',
          constraint_name: 'No Room Double Booking',
          category: 'ROOM_EXCLUSIVITY',
          enforcement: 'HARD',
          weight: 1000,
          is_enabled: true,
          params_json: {},
        },
      ],
    });
    mockUpdateConstraint.mockResolvedValue({
      data: {
        id: 1,
        institution_id: 1,
        constraint_code: 'NO_CLASH_ROOM',
        constraint_name: 'No Room Double Booking',
        category: 'ROOM_EXCLUSIVITY',
        enforcement: 'HARD',
        weight: 1000,
        is_enabled: false,
        params_json: {},
      },
    });
    mockListVersions.mockResolvedValue({
      data: [
        { id: 7, version_label: 'SOLVER-V7', source: 'SOLVER', is_current: true },
      ],
    });
    mockGetCertificate.mockResolvedValue({
      data: {
        institution_id: 1,
        institution_name: 'VFSTR University ACSE',
        short_name: 'VFSTR',
        version_id: 7,
        version_label: 'SOLVER-V7',
        publication_status: 'PUBLISHED',
        entries_count: 42,
        operating_days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
        max_period: 8,
        hard_violations: 0,
        soft_violations: 0,
        is_verified_conflict_free: true,
        conflict_breakdown: { room_clashes: 0, faculty_clashes: 0, section_clashes: 0, span_clashes: 0 },
        certificate_sha256: 'c'.repeat(64),
        verified_at: '2026-11-30T10:00:00Z',
      },
    });

    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');

    // Switch session directly from directory card
    fireEvent.click(screen.getByRole('button', { name: /Switch Session/i }));
    await waitFor(() => expect(mockSwitchSession).toHaveBeenCalledWith(1));

    // Step 2 live TimeGrid preview
    fireEvent.click(screen.getByRole('button', { name: /3\. Calendar and shifts/i }));
    expect(await screen.findByText('1 teaching • 1 break')).toBeInTheDocument();

    // Stage 6 Academic policies toggle
    fireEvent.click(screen.getByRole('button', { name: /6\. Academic policies/i }));
    expect(await screen.findByText(/No Room Double Booking/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Enabled' }));
    await waitFor(() =>
      expect(mockUpdateConstraint).toHaveBeenCalledWith(1, 'NO_CLASH_ROOM', { is_enabled: false }),
    );

    // Stage 7 Readiness review unlocks Stage 8
    fireEvent.click(screen.getByRole('button', { name: /7\. Readiness review/i }));
    await screen.findByText('100 / 100');

    // Stage 8 Dynamic Version Picker picks #7 automatically
    fireEvent.click(screen.getByRole('button', { name: /8\. Generate and verify/i }));
    await screen.findByText(/#7 — SOLVER-V7/i);
    fireEvent.click(screen.getByRole('button', { name: /Verify Integrity Certificate/i }));
    await waitFor(() => expect(mockGetCertificate).toHaveBeenCalledWith(1, 7));
    expect(await screen.findByText('VERIFIED ZERO-CLASH')).toBeInTheDocument();
  });

  it('invalidates READY after a constraint change and keeps Verify gated until readiness is rechecked', async () => {
    const ready = {
      institution_id: 1,
      institution_name: 'VFSTR University ACSE',
      short_name: 'VFSTR',
      readiness_score: 100,
      max_score: 100,
      gate_status: 'READY',
      operating_days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
      daily_periods: 8,
      usable_weekly_slots: 48,
      counts: { rooms: 5, faculty: 5, sections: 2, constraints_enabled: 1 },
      dimensions: [],
      preflight_diagnostics: { feasible: true },
      graph_audit: { is_feasible: true },
      blockers: [],
    };
    mockGetReadiness.mockResolvedValueOnce({ data: ready });
    let resolveFreshReadiness: ((response: { data: typeof ready }) => void) | undefined;
    mockGetReadiness.mockImplementationOnce(() => new Promise((resolve) => {
      resolveFreshReadiness = resolve;
    }));
    mockListConstraints.mockResolvedValue({
      data: [{
        id: 1,
        institution_id: 1,
        constraint_code: 'NO_CLASH_ROOM',
        constraint_name: 'No Room Double Booking',
        category: 'ROOM_EXCLUSIVITY',
        enforcement: 'HARD',
        weight: 1000,
        is_enabled: true,
        params_json: {},
      }],
    });
    mockUpdateConstraint.mockResolvedValue({
      data: {
        id: 1,
        institution_id: 1,
        constraint_code: 'NO_CLASH_ROOM',
        constraint_name: 'No Room Double Booking',
        category: 'ROOM_EXCLUSIVITY',
        enforcement: 'HARD',
        weight: 1000,
        is_enabled: false,
        params_json: {},
      },
    });

    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    fireEvent.click(screen.getByRole('button', { name: /7\. Readiness review/i }));
    expect(await screen.findByText('100 / 100')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /6\. Academic policies/i }));
    expect(await screen.findByText(/No Room Double Booking/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Enabled' }));
    await waitFor(() => expect(mockUpdateConstraint).toHaveBeenCalledWith(
      1,
      'NO_CLASH_ROOM',
      { is_enabled: false },
    ));
    await waitFor(() => expect(mockGetReadiness).toHaveBeenCalledTimes(2));

    expect(screen.getByRole('button', { name: /8\. Generate and verify/i })).toHaveAttribute('aria-disabled', 'true');

    await act(async () => {
      resolveFreshReadiness?.({ data: ready });
    });

    await waitFor(() => expect(screen.getByRole('button', { name: /8\. Generate and verify/i })).toHaveAttribute('aria-disabled', 'false'));
  });

  it('discards a certificate response when the selected institution changes', async () => {
    mockList.mockResolvedValue({
      data: [
        {
          id: 1,
          name: 'VFSTR University ACSE',
          short_name: 'VFSTR',
          working_days: ['MON'],
          daily_periods: 1,
          period_duration_minutes: 50,
          morning_start: '08:00',
          is_active: true,
        },
        {
          id: 2,
          name: 'College B',
          short_name: 'COLLEGE-B',
          working_days: ['MON'],
          daily_periods: 1,
          period_duration_minutes: 50,
          morning_start: '08:00',
          is_active: true,
        },
      ],
    });
    mockGetReadiness.mockResolvedValue({
      data: {
        institution_id: 1,
        institution_name: 'VFSTR University ACSE',
        short_name: 'VFSTR',
        readiness_score: 100,
        max_score: 100,
        gate_status: 'READY',
        operating_days: ['MON'],
        daily_periods: 1,
        usable_weekly_slots: 1,
        counts: { rooms: 1, faculty: 1, sections: 1, constraints_enabled: 1 },
        dimensions: [],
        preflight_diagnostics: {},
        graph_audit: {},
        blockers: [],
        warnings: [],
      },
    });
    mockListVersions.mockImplementation(async (institutionId: number) => ({
      data: [{ id: institutionId * 11, version_label: `V-${institutionId}`, source: 'SOLVER', is_current: true }],
    }));

    let resolveCertificate: ((response: { data: Record<string, unknown> }) => void) | undefined;
    mockGetCertificate.mockImplementation(() => new Promise((resolve) => {
      resolveCertificate = resolve;
    }));

    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    fireEvent.click(screen.getByRole('button', { name: /7\. Readiness review/i }));
    await screen.findByText('100 / 100');
    fireEvent.click(screen.getByRole('button', { name: /8\. Generate and verify/i }));
    await screen.findByText(/#11 — V-1/i);
    fireEvent.click(screen.getByRole('button', { name: /Verify Integrity Certificate/i }));
    await waitFor(() => expect(mockGetCertificate).toHaveBeenCalledWith(1, 11));
    await waitFor(() => expect(resolveCertificate).toBeDefined());

    fireEvent.click(screen.getByRole('button', { name: /1\. Select or Create College/i }));
    fireEvent.click(screen.getByText('College B'));
    expect(screen.queryByText('VERIFIED ZERO-CLASH')).not.toBeInTheDocument();

    await act(async () => {
      resolveCertificate?.({
        data: {
          institution_id: 1,
          institution_name: 'VFSTR University ACSE',
          short_name: 'VFSTR',
          version_id: 11,
          version_label: 'V-1',
          publication_status: 'PUBLISHED',
          entries_count: 1,
          operating_days: ['MON'],
          max_period: 1,
          hard_violations: 0,
          soft_violations: 0,
          is_verified_conflict_free: true,
          conflict_breakdown: { room_clashes: 0, faculty_clashes: 0, section_clashes: 0, span_clashes: 0 },
          certificate_sha256: 'a'.repeat(64),
          verified_at: '2026-12-03T00:00:00Z',
        },
      });
    });

    fireEvent.click(screen.getByRole('button', { name: /7\. Readiness review/i }));
    await screen.findByText(/Readiness does not match the selected institution/i);
    expect(screen.queryByText('100 / 100')).not.toBeInTheDocument();
    const firstResponse = await mockGetReadiness.mock.results.at(-1)?.value;
    mockGetReadiness.mockResolvedValue({
      data: { ...firstResponse.data, institution_id: 2, institution_name: 'College B', short_name: 'COLLEGE-B' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Re-Evaluate Readiness/i }));
    await screen.findByText('100 / 100');
    fireEvent.click(screen.getByRole('button', { name: /8\. Generate and verify/i }));
    await screen.findByText(/#22 — V-2/i);
    expect(screen.queryByRole('link', { name: /Open AI Scheduler/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /View Schedule Workbench/i })).not.toBeInTheDocument();
    expect(screen.queryByText('VERIFIED ZERO-CLASH')).not.toBeInTheDocument();
  });

  it('separates Stage 1 entry journeys cleanly (continue, create, import)', async () => {
    render(<InstitutionOnboardingWizard />);
    await screen.findByText('VFSTR University ACSE');
    const continueBtn = screen.getByRole('button', { name: /Continue existing college/i });
    const createBtn = screen.getByRole('button', { name: /Create a new college/i });
    const importBtn = screen.getByRole('button', { name: /Import existing college/i });
    expect(continueBtn).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('Existing colleges (1)')).toBeVisible();

    fireEvent.click(importBtn);
    expect(importBtn).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('heading', { name: /Import an existing college/i })).toBeVisible();
    expect(screen.getByText(/Excel \/ CSV workbook import/i)).toBeVisible();
    expect(screen.getByText('Portable configuration package', { exact: true })).toBeVisible();

    fireEvent.click(createBtn);
    expect(createBtn).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('heading', { name: /Provision New Institution Tenant/i })).toBeVisible();
    expect(screen.getByText(/1\. College identity & location/i)).toBeVisible();
    expect(screen.getByText(/2\. Teaching schedule & operating hours/i)).toBeVisible();
  });
});
