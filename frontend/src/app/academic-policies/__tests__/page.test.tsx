import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import AcademicPoliciesPage from '../page';

const mocks = vi.hoisted(() => ({
  getAcademicYears: vi.fn(),
  getCalendarShifts: vi.fn(),
  getPeriodConfigs: vi.fn(),
  list: vi.fn(),
  topics: vi.fn(),
  detail: vi.fn(),
  propose: vi.fn(),
  decide: vi.fn(),
  fetchCurrentUser: vi.fn(),
  getApiBaseUrl: vi.fn(() => 'http://local.test'),
}));

vi.mock('@/lib/api', () => ({
  academicPolicyApi: { list: mocks.list, topics: mocks.topics, detail: mocks.detail, propose: mocks.propose, decide: mocks.decide },
  timetableApi: {
    getAcademicYears: mocks.getAcademicYears,
    getCalendarShifts: mocks.getCalendarShifts,
    getPeriodConfigs: mocks.getPeriodConfigs,
  },
  getApiBaseUrl: mocks.getApiBaseUrl,
}));

vi.mock('@/lib/auth', () => ({
  AUTH_STATE_EVENT: 'auth-state-change',
  fetchCurrentUser: mocks.fetchCurrentUser,
}));

const year = { id: 25, year: 2026, semester: 1, label: '2026 Semester 1', is_current: true };

function version(overrides: Record<string, unknown> = {}) {
  return {
    id: 81,
    institution_id: 4,
    academic_year_id: 25,
    topic: 'BELL_TIMES',
    scope: { program_codes: [], cohort_years: [], section_ids: [], components: [] },
    scope_key: 'scope-hash',
    revision: 1,
    rule_version: '2026.1',
    effective_from: '2026-01-01',
    effective_to: '2026-12-31',
    parameters: { shift_calendars: { MORNING: { working_days: ['MON'], daily_periods: 2, periods: [{ day: 'MON', period: 1 }, { day: 'MON', period: 2 }] } } },
    exceptions: [],
    source_authority: 'Academic Council Minute 18',
    proposal_reason: 'Approved term calendar proposal',
    proposer_user_id: 19,
    proposer_email: 'proposer@example.edu',
    supersedes_id: null,
    content_hash: '12345678901234567890',
    status: 'PROPOSED',
    event_sequence: 1,
    solver_effective: false,
    approval_provenance_status: 'RECORDED_EVENT_CHAIN_EXTERNAL_EVIDENCE_NOT_VERIFIED',
    history: [{ sequence: 1, action: 'PROPOSED', actor_user_id: 19, actor_email: 'proposer@example.edu', actor_role: 'HOD', reason: 'Proposed', source_evidence: 'Minute 18' }],
    ...overrides,
  };
}

async function readyPage(role = 'HOD', username = 'editor@example.edu', policyVersions: ReturnType<typeof version>[] = [], emptyCalendar = false, years = [year], emptyShifts = false, saturdayP8Calendars = false) {
  mocks.fetchCurrentUser.mockResolvedValue({ ok: true, data: { username, role } });
  mocks.getAcademicYears.mockResolvedValue({ data: years });
  mocks.getCalendarShifts.mockResolvedValue({ data: emptyShifts ? [] : [
    { code: 'MORNING', name: 'Morning', is_active: true },
    { code: 'EVENING', name: 'Evening', is_active: true },
  ] });
  mocks.getPeriodConfigs.mockImplementation(async (shiftCode: string) => ({
    ...(emptyCalendar ? { data: [] } : {}),
    ...(!emptyCalendar ? { data: shiftCode === 'MORNING'
      ? [
        { day: 'MON', period: 1, is_blocked: false },
        { day: 'MON', period: 2, is_blocked: false },
        { day: 'MON', period: null, is_blocked: true },
        { day: 'WED', period: 1, is_blocked: false },
        ...(saturdayP8Calendars ? Array.from({ length: 8 }, (_, index) => ({ day: 'SAT', period: index + 1, is_blocked: false })) : []),
      ]
      : [
        { day: 'TUE', period: 1, is_blocked: false },
        { day: 'THU', period: 1, is_blocked: false },
        ...(saturdayP8Calendars ? Array.from({ length: 8 }, (_, index) => ({ day: 'SAT', period: index + 1, is_blocked: false })) : []),
      ] } : {}),
  }));
  mocks.list.mockResolvedValue({ data: policyVersions });
  mocks.topics.mockResolvedValue({ data: { parameter_schemas: {
    COUNSELLING: { required_keys: ['day', 'period'], solver_route: 'CP-SAT HC-15', independent_route: 'ConflictChecker HC-15' },
  } } });
  mocks.detail.mockImplementation(async (id: number) => ({ data: policyVersions.find((item) => item.id === id) || version({ id }) }));
  mocks.propose.mockResolvedValue({ data: version() });
  mocks.decide.mockResolvedValue({ data: version({ status: 'REVIEWED', event_sequence: 2 }) });
  render(<AcademicPoliciesPage />);
  await screen.findByRole('heading', { name: 'Academic Policy Approvals' });
  await waitFor(() => expect(mocks.topics).toHaveBeenCalled());
}

async function fillProposalBase() {
  fireEvent.click(screen.getByLabelText('All sections in this institution and academic period'));
  fireEvent.change(screen.getByLabelText('Rule version'), { target: { value: '2026.1' } });
  fireEvent.change(screen.getByLabelText('Effective from'), { target: { value: '2026-01-01' } });
  fireEvent.change(screen.getByLabelText('Effective to'), { target: { value: '2026-12-31' } });
  fireEvent.change(screen.getByLabelText('Source authority'), { target: { value: 'Academic Council Minute 18' } });
  fireEvent.change(screen.getByLabelText('Proposal reason'), { target: { value: 'Record the approved source decision.' } });
}

describe('Academic Policies page', () => {
  beforeEach(() => vi.clearAllMocks());

  it('proposes the exact selected year shift grids from saved configuration', async () => {
    await readyPage();
    fireEvent.click(screen.getByLabelText('All sections in this institution and academic period'));
    fireEvent.change(screen.getByLabelText('Rule version'), { target: { value: '2026-calendar-v2' } });
    fireEvent.change(screen.getByLabelText('Effective from'), { target: { value: '2026-01-01' } });
    fireEvent.change(screen.getByLabelText('Effective to'), { target: { value: '2026-12-31' } });
    fireEvent.change(screen.getByLabelText('Source authority'), { target: { value: 'Academic Calendar Committee Record 7' } });
    fireEvent.change(screen.getByLabelText('Proposal reason'), { target: { value: 'Approve saved shift calendars for the 2026 period.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save proposal for review' }));

    await waitFor(() => expect(mocks.propose).toHaveBeenCalledTimes(1));
    const payload = mocks.propose.mock.calls[0][0];
    expect(payload).toMatchObject({
      academic_year_id: 25,
      topic: 'BELL_TIMES',
      parameters: {
        shift_calendars: {
          MORNING: {
            working_days: ['MON', 'WED'],
            daily_periods: 2,
            periods: [{ day: 'MON', period: 1 }, { day: 'MON', period: 2 }, { day: 'WED', period: 1 }],
          },
          EVENING: {
            working_days: ['TUE', 'THU'],
            daily_periods: 1,
            periods: [{ day: 'TUE', period: 1 }, { day: 'THU', period: 1 }],
          },
        },
      },
      source_authority: 'Academic Calendar Committee Record 7',
    });
    expect(payload.parameters.shift_calendars.MORNING.periods).not.toContainEqual(expect.objectContaining({ period: null }));
    expect(await screen.findByRole('status')).toHaveTextContent('not effective until a different authorized member reviews and approves it');
  });

  it('proposes a P16 Sunday policy coordinate within the shared calendar bound', async () => {
    await readyPage();
    fireEvent.change(screen.getByLabelText('Policy topic'), { target: { value: 'COUNSELLING' } });
    expect((await screen.findByText(/Required fields:/)).parentElement).toHaveTextContent('day, period');
    expect(screen.getByText(/Independent check:/).parentElement).toHaveTextContent('ConflictChecker HC-15');
    fireEvent.click(screen.getByLabelText('All sections in this institution and academic period'));
    expect(screen.getByLabelText('Counselling period')).toHaveAttribute('max', '16');
    fireEvent.change(screen.getByLabelText('Counselling weekday'), { target: { value: 'SUN' } });
    fireEvent.change(screen.getByLabelText('Counselling period'), { target: { value: '16' } });
    fireEvent.change(screen.getByLabelText('Rule version'), { target: { value: '2026.1' } });
    fireEvent.change(screen.getByLabelText('Effective from'), { target: { value: '2026-01-01' } });
    fireEvent.change(screen.getByLabelText('Effective to'), { target: { value: '2026-12-31' } });
    fireEvent.change(screen.getByLabelText('Source authority'), { target: { value: 'Academic Council Minute 18' } });
    fireEvent.change(screen.getByLabelText('Proposal reason'), { target: { value: 'Record the approved counselling period.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save proposal for review' }));

    await waitFor(() => expect(mocks.propose).toHaveBeenCalledTimes(1));
    expect(mocks.propose.mock.calls[0][0]).toMatchObject({
      topic: 'COUNSELLING',
      parameters: { day: 'SUN', period: 16 },
    });
  });

  it('warns that placeholder evidence cannot make an approved row solver authority', async () => {
    await readyPage('ADMIN', 'admin@example.edu', [version({
      status: 'REVIEWED', event_sequence: 2,
      approval_provenance_status: 'AUTOMATED_SEED_PLACEHOLDERS_REQUIRE_OWNER_VERIFICATION',
    })]);
    expect(await screen.findByRole('status')).toHaveTextContent('cannot become solver authority');
  });

  it('shows current policy records first and reveals closed history on request', async () => {
    await readyPage('HOD', 'editor@example.edu', [
      version({ id: 80, status: 'SUPERSEDED' }),
      version({ id: 81, status: 'APPROVED', revision: 2 }),
    ]);
    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'ALL' } });
    expect(screen.getAllByRole('article')).toHaveLength(1);
    fireEvent.click(screen.getByLabelText('Show older and closed revisions'));
    await waitFor(() => expect(mocks.list).toHaveBeenCalledWith(25, false, false));
    expect(screen.getAllByRole('article')).toHaveLength(2);
  });

  it('loads audit details only when requested and provides a review queue', async () => {
    const proposal = version({ id: 82, history: [] });
    await readyPage('ADMIN', 'admin@example.edu', [proposal, version({ id: 83, topic: 'COUNSELLING', status: 'APPROVED' })]);
    expect(mocks.list).toHaveBeenCalledWith(25, false, true);
    expect(mocks.detail).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /Needs review or decision/ }));
    expect(screen.getByRole('heading', { name: 'Approval inbox' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'View audit trail' }));
    await waitFor(() => expect(mocks.detail).toHaveBeenCalledWith(82));
  });

  it('explains how to fix a missing calendar and disables the bell-time proposal', async () => {
    await readyPage('HOD', 'editor@example.edu', [], true);
    const configurationLinks = await screen.findAllByRole('link', { name: 'Open time-grid configuration' });
    expect(configurationLinks).toHaveLength(2);
    expect(configurationLinks[0]).toHaveAttribute('href', '/configure?tab=institution');
    expect(screen.getByRole('button', { name: 'Save proposal for review' })).toBeDisabled();
    expect(screen.getByRole('status')).toHaveTextContent('Complete the selected shift calendar');
  });

  it('does not synthesize a REGULAR shift when the selected academic period has no active shifts', async () => {
    await readyPage('HOD', 'editor@example.edu', [], false, [year], true);

    expect(await screen.findByText(/No active shifts are configured/)).toBeInTheDocument();
    expect(screen.queryByText('REGULAR')).not.toBeInTheDocument();
    expect(mocks.getPeriodConfigs).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Save proposal for review' })).toBeDisabled();
  });

  it('requires Saturday P8 in every active shift before proposing the legacy SAT_P8 topic', async () => {
    await readyPage();
    fireEvent.change(screen.getByLabelText('Policy topic'), { target: { value: 'SAT_P8' } });

    expect(await screen.findByRole('status')).toHaveTextContent('every active shift must include Saturday Period 8');
    expect(screen.getByRole('button', { name: 'Save proposal for review' })).toBeDisabled();
  });

  it('keeps SAT_P8 bound to Saturday P8 when that coordinate exists in every saved shift calendar', async () => {
    await readyPage('HOD', 'editor@example.edu', [], false, [year], false, true);
    fireEvent.change(screen.getByLabelText('Policy topic'), { target: { value: 'SAT_P8' } });
    await fillProposalBase();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Save proposal for review' })).not.toBeDisabled());
    fireEvent.click(screen.getByRole('button', { name: 'Save proposal for review' }));

    await waitFor(() => expect(mocks.propose).toHaveBeenCalledTimes(1));
    expect(mocks.propose.mock.calls[0][0]).toMatchObject({
      topic: 'SAT_P8',
      parameters: { blocked: true, day: 'SAT', period: 8 },
    });
  });

  it('ignores a late policy response from the previously selected academic period', async () => {
    const nextYear = { id: 26, year: 2026, semester: 2, label: '2026-27 Sem II', is_current: false };
    await readyPage('HOD', 'editor@example.edu', [], false, [year, nextYear]);
    let resolvePrevious!: (value: { data: ReturnType<typeof version>[] }) => void;
    const previousRequest = new Promise<{ data: ReturnType<typeof version>[] }>((resolve) => { resolvePrevious = resolve; });
    mocks.list.mockImplementation((yearId: number) => yearId === 25
      ? previousRequest
      : Promise.resolve({ data: [version({ id: 92, academic_year_id: 26, topic: 'SAT_P8' })] }));

    fireEvent.change(screen.getByLabelText('Academic period'), { target: { value: '26' } });
    await waitFor(() => expect(mocks.list).toHaveBeenCalledWith(26, false, true));
    fireEvent.change(screen.getByLabelText('Academic period'), { target: { value: '25' } });
    fireEvent.change(screen.getByLabelText('Academic period'), { target: { value: '26' } });
    expect(await screen.findByRole('heading', { name: 'SAT_P8 · revision 1' })).toBeInTheDocument();
    resolvePrevious({ data: [version({ id: 91, topic: 'COUNSELLING' })] });
    await waitFor(() => expect(screen.getByRole('heading', { name: 'SAT_P8 · revision 1' })).toBeInTheDocument());
    expect(screen.queryByRole('heading', { name: 'COUNSELLING · revision 1' })).not.toBeInTheDocument();
  });

  it('lets an authorized different editor record review with reason and evidence', async () => {
    await readyPage('DEPT_COORDINATOR', 'reviewer@example.edu', [version()]);
    const card = screen.getByRole('article');
    fireEvent.change(within(card).getByLabelText('Decision reason'), { target: { value: 'Calendar rows match committee resolution.' } });
    fireEvent.change(within(card).getByLabelText('Source evidence'), { target: { value: 'Signed calendar record 7.' } });
    fireEvent.click(within(card).getByRole('button', { name: 'Record review' }));

    await waitFor(() => expect(mocks.decide).toHaveBeenCalledWith(81, {
      action: 'REVIEWED', expected_sequence: 1,
      reason: 'Calendar rows match committee resolution.',
      source_evidence: 'Signed calendar record 7.',
    }));
  });

  it('does not offer self-approval or approval to an editor role', async () => {
    await readyPage('ADMIN', 'admin@example.edu', [version({ status: 'REVIEWED', event_sequence: 2, proposer_email: 'admin@example.edu' })]);
    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'ALL' } });
    const card = screen.getByRole('article');
    expect(within(card).queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument();

    cleanup();
    await readyPage('HOD', 'reviewer@example.edu', [version({ status: 'REVIEWED', event_sequence: 2 })]);
    expect(screen.queryByRole('button', { name: 'Approve' })).not.toBeInTheDocument();
  });

  it('builds the CREDITS manifest contract from typed fields', async () => {
    await readyPage();
    fireEvent.change(screen.getByLabelText('Policy topic'), { target: { value: 'CREDITS' } });
    await fillProposalBase();
    fireEvent.change(screen.getByLabelText('Component count'), { target: { value: '4' } });
    fireEvent.change(screen.getByLabelText('Component manifest SHA-256'), { target: { value: 'a'.repeat(64) } });
    fireEvent.change(screen.getByLabelText('Component manifest source reference'), { target: { value: 'manifest://approved-2026' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save proposal for review' }));

    await waitFor(() => expect(mocks.propose).toHaveBeenCalledTimes(1));
    expect(mocks.propose.mock.calls[0][0].parameters).toEqual({
      unit: 'weekly_periods', coverage_scope: 'all_selected_components', component_count: 4,
      component_manifest_sha256: 'A'.repeat(64), source_ref: 'manifest://approved-2026',
    });
  });

  it('builds GPU room mappings from exact course and room codes', async () => {
    await readyPage();
    fireEvent.change(screen.getByLabelText('Policy topic'), { target: { value: 'GPU_ROOMS' } });
    await fillProposalBase();
    fireEvent.change(screen.getByLabelText('GPU course code 1'), { target: { value: 'CS402' } });
    fireEvent.change(screen.getByLabelText('GPU room codes 1'), { target: { value: 'GPU-01, GPU-02' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save proposal for review' }));

    await waitFor(() => expect(mocks.propose).toHaveBeenCalledTimes(1));
    expect(mocks.propose.mock.calls[0][0].parameters).toEqual({ applicable: true, course_room_codes: { CS402: ['GPU-01', 'GPU-02'] } });
  });

  it('builds exact TAS shared-session records from typed fields', async () => {
    await readyPage();
    fireEvent.change(screen.getByLabelText('Policy topic'), { target: { value: 'TAS' } });
    await fillProposalBase();
    fireEvent.change(screen.getByLabelText('TAS group ID 1'), { target: { value: 'G1' } });
    fireEvent.change(screen.getByLabelText('TAS section IDs 1'), { target: { value: '10, 11' } });
    fireEvent.change(screen.getByLabelText('TAS subject code 1'), { target: { value: 'CS402' } });
    fireEvent.change(screen.getByLabelText('TAS periods 1'), { target: { value: '2' } });
    fireEvent.change(screen.getByLabelText('TAS source reference 1'), { target: { value: 'minutes://shared-session-4' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save proposal for review' }));

    await waitFor(() => expect(mocks.propose).toHaveBeenCalledTimes(1));
    expect(mocks.propose.mock.calls[0][0].parameters).toEqual({
      required_joint_sessions: [{ group_id: 'G1', section_ids: [10, 11], subject_code: 'CS402', component_type: 'L', periods: 2, source_ref: 'minutes://shared-session-4', faculty_mode: 'SHARED_LEAD' }],
      not_applicable_reason: '',
    });
  });

  it('builds RELIEF digest and cadre limits from typed fields', async () => {
    await readyPage();
    fireEvent.change(screen.getByLabelText('Policy topic'), { target: { value: 'RELIEF' } });
    await fillProposalBase();
    fireEvent.change(screen.getByLabelText('Eligible faculty count'), { target: { value: '12' } });
    fireEvent.change(screen.getByLabelText('Faculty manifest SHA-256'), { target: { value: 'b'.repeat(64) } });
    fireEvent.change(screen.getByLabelText('Faculty manifest source reference'), { target: { value: 'manifest://faculty-2026' } });
    fireEvent.change(screen.getByLabelText('Relief cadre 1'), { target: { value: 'Professor' } });
    fireEvent.change(screen.getByLabelText('Relief weekly limit 1'), { target: { value: '16' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save proposal for review' }));

    await waitFor(() => expect(mocks.propose).toHaveBeenCalledTimes(1));
    expect(mocks.propose.mock.calls[0][0].parameters).toEqual({
      unit: 'weekly_contact_periods', coverage_scope: 'all_solver_eligible_faculty', faculty_count: 12,
      faculty_manifest_sha256: 'B'.repeat(64), limits_by_cadre: { PROFESSOR: { weekly_limit: 16 } },
      source_ref: 'manifest://faculty-2026',
    });
  });
});
