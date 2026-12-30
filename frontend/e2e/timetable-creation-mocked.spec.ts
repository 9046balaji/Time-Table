import { test, expect, type Page } from '@playwright/test';

const createdAt = '2026-11-17T10:00:00Z';

function makeSectionRecords(sections: string[]) {
  return sections.map((name, index) => ({
    id: 92000 + index,
    name,
    label: name,
    branch_id: 9200,
    branch_code: 'CSE',
    branch_name: 'Computer Science and Engineering',
    year: 2,
    year_level: 2,
    academic_year_id: 91001,
    academic_year_label: '2026–27',
    strength: 40,
  }));
}

function makeQueuedJob(runId = 'p10-synthetic-run-001') {
  return {
    run_id: runId,
    institution_id: 91001,
    request_kind: 'wizard',
    status: 'queued',
    input_sha256: 'a'.repeat(64),
    policy_sha256: 'b'.repeat(64),
    source_sha256: 'c'.repeat(64),
    policy_snapshot_status: 'APPROVED',
    event_sequence: 1,
    attempt_count: 0,
    max_attempts: 3,
    cancel_requested: false,
    solver_run_id: null,
    committed_version_id: null,
    outcome: null,
    error_code: null,
    error_message: null,
    created_at: createdAt,
    started_at: null,
    completed_at: null,
  };
}

function makeTerminalJob(
  queued: ReturnType<typeof makeQueuedJob>,
  status: 'draft' | 'failed',
  sections: string[] = ['II P10-A'],
) {
  if (status === 'draft') {
    return {
      ...queued,
      status,
      event_sequence: 2,
      attempt_count: 1,
      solver_run_id: 881,
      committed_version_id: 901,
      outcome: {
        status: 'PROVISIONAL_CLASS_COVERAGE_ONLY',
        message: 'All required selected-source class periods are saved as a provisional draft.',
        runtime_seconds: 4.2,
        entries_count: sections.length,
        persisted_entry_count: sections.length,
        version_id: 901,
        version_label: 'V1',
        newly_scheduled_sections: sections,
        hard_violations: 0,
        unscheduled_demand: 0,
        completion_rate: 100,
        is_complete: true,
        class_coverage_status: 'COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND',
        room_assignment_status: 'OUT_OF_SCOPE',
        academic_policy_status: 'UNVERIFIED',
        staffing_status: 'UNVERIFIED',
        solver_status: 'FEASIBLE',
        validation_status: 'CLASS_COVERAGE_ONLY',
        persistence_status: 'COMMITTED',
        publication_status: 'DRAFT',
        entries: sections.map((section, index) => ({
          section_id: section, subject_id: 'P10-101', room_id: null,
          time_slot_id: `MON-${index + 1}`, section, subject: 'P10-101',
          room: null, faculty: null, day: 'MON', period: (index % 8) + 1,
        })),
      },
      completed_at: createdAt,
    };
  }

  return {
    ...queued,
    status,
    event_sequence: 2,
    attempt_count: 1,
    solver_run_id: 881,
    committed_version_id: null,
    outcome: {
      solver_status: 'INFEASIBLE',
      validation_status: 'REJECTED',
      persistence_status: 'NOT_COMMITTED',
      publication_status: 'NONE',
    },
    error_code: 'CANDIDATE_REJECTED',
    error_message: 'Synthetic candidate failed the hard-rule acceptance gate.',
    completed_at: createdAt,
  };
}

type MockOptions = {
  terminalStatus?: 'draft' | 'failed';
  sections?: string[];
  generationErrorStatus?: 422 | 500;
  generationErrorDetail?: string;
  onGenerationAttempt?: (attempt: number) => 'timeout' | 'accepted';
};

async function installWizardApiMocks(page: Page, options: MockOptions = {}) {
  const queued = makeQueuedJob();
  const sections = options.sections ?? ['II P10-A'];
  const terminal = makeTerminalJob(queued, options.terminalStatus ?? 'draft', sections);
  const generationRequests: Array<{ body: Record<string, unknown>; idempotencyKey: string | undefined }> = [];
  const generationPaths: string[] = [];
  let generationAttempts = 0;

  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());

    if (url.pathname.endsWith('/auth/me')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: 91001, institution_id: 91001 }) });
      return;
    }

    if (url.pathname.endsWith('/configure/wizard-defaults')) {
      await route.fulfill({
        contentType: 'application/json',
        body: JSON.stringify({
          faculty: [{ id: 94001, name: 'Synthetic Faculty' }],
          sections: makeSectionRecords(sections),
          rooms: [{ id: 95001, room_code: 'R101', name: 'Synthetic Classroom', capacity: 40, room_type: 'CLASSROOM', is_lab: false }],
          curricula: { 'II Year': [] },
          section_curricula: Object.fromEntries(sections.map((section) => [section, [{
              subject_code: 'P10-101',
              subject_name: 'Synthetic Timetable Systems',
              subject_type: 'L',
              faculty_name: 'Synthetic Faculty',
              weekly_hours: 3,
            }]])),
          section_core_counts: Object.fromEntries(sections.map((section) => [section, 1])),
          section_curricula_by_id: Object.fromEntries(sections.map((section, index) => [
            String(92000 + index),
            [{ section_name: section, subject_code: 'P10-101', subject_name: 'Synthetic Timetable Systems', subject_type: 'L', faculty_name: 'Synthetic Faculty', weekly_hours: 3 }],
          ])),
          section_core_counts_by_id: Object.fromEntries(sections.map((_, index) => [String(92000 + index), 1])),
        }),
      });
      return;
    }

    if (url.pathname.endsWith('/timetable/versions')) {
      await route.fulfill({ contentType: 'application/json', body: '[]' });
      return;
    }

    if (url.pathname.endsWith('/solve/working-version-summary')) {
      await route.fulfill({
        contentType: 'application/json',
        body: JSON.stringify({
          version_id: null,
          version_label: null,
          total_sections: sections.length,
          scheduled_sections: [],
          available_sections: sections,
          pending_sections: sections,
          total_entries: 0,
        }),
      });
      return;
    }

    if (url.pathname.endsWith('/solve/generate-from-wizard') && request.method() === 'POST') {
      generationAttempts += 1;
      generationPaths.push(url.pathname);
      const body = request.postDataJSON() as Record<string, unknown>;
      generationRequests.push({
        body,
        idempotencyKey: request.headers()['idempotency-key'],
      });
      if (options.generationErrorStatus) {
        await route.fulfill({
          contentType: 'application/json',
          body: JSON.stringify({ detail: options.generationErrorDetail ?? 'Synthetic generation request rejected.' }),
          status: options.generationErrorStatus,
        });
        return;
      }
      if (options.onGenerationAttempt?.(generationAttempts) === 'timeout') {
        await route.fulfill({ status: 504, contentType: 'application/json', body: JSON.stringify({ detail: 'Synthetic gateway timeout.' }) });
        return;
      }
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify(queued), status: 202 });
      return;
    }

    if (url.pathname.endsWith(`/solve/jobs/${queued.run_id}`)) {
      await route.fulfill({
        contentType: 'application/json',
        body: JSON.stringify({
          ...terminal,
          events: [
            { sequence: 1, type: 'queued', status: 'queued', payload: {}, created_at: createdAt },
            {
              sequence: 2,
              type: options.terminalStatus === 'failed' ? 'failed' : 'draft_saved',
              status: terminal.status,
              payload: {},
              created_at: createdAt,
            },
          ],
          next_sequence: 2,
        }),
      });
      return;
    }

    // All API requests in this test remain intercepted; unknown endpoints get
    // empty synthetic data and can never reach the running institutional DB.
    await route.fulfill({ contentType: 'application/json', body: '[]' });
  });

  return { queued, terminal, generationRequests, generationPaths };
}

async function startWizardGeneration(page: Page, sections: string[] = ['II P10-A']) {
  await page.addInitScript(() => window.localStorage.setItem('token', 'p10-synthetic-session-token'));
  await page.goto('/ai-scheduler');
  await expect(page.getByRole('heading', { name: 'AI Timetable Generator' })).toBeVisible();
  for (const section of sections) {
    await page.getByRole('checkbox', { name: new RegExp(section.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')) }).click();
  }
  await page.getByRole('button', { name: `Generate (${sections.length} Sections)` }).click();
}

test('wizard renders persisted class-coverage outcome returned by the solve job', async ({ page }) => {
  const { generationRequests } = await installWizardApiMocks(page);
  await startWizardGeneration(page);
  await expect(page.getByRole('heading', { name: 'Draft saved' })).toBeVisible();
  await expect(page.getByRole('status').filter({ hasText: 'Every required class period is scheduled against the selected source demand.' }))
    .toContainText('Room assignment is out of scope; policy and staffing remain unverified.');
  await expect(page.getByText('Required class periods complete')).toBeVisible();
  await expect(page.getByText('100% of recorded demand · 0 periods unscheduled')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Export Excel (.xlsx)' })).toHaveCount(0);
  expect(generationRequests).toHaveLength(1);
  expect(generationRequests[0].idempotencyKey).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i);
  expect(generationRequests[0].body.sections).toEqual(['II P10-A']);
  expect(generationRequests[0].body.generation_mode).toBe('incremental');
  expect(generationRequests[0].body.is_incremental).toBe(true);
  expect(generationRequests[0].body.target_version_id).toBeNull();
  expect(generationRequests[0].body.defer_room_assignment).toBe(false);
  expect(generationRequests[0].body.provisional_class_coverage).toBe(false);
  expect(generationRequests[0].body.assignments).toEqual([]);
});

test('all selected sections remain reviewable as roomless class-complete tabs', async ({ page }) => {
  const sections = Array.from({ length: 44 }, (_, index) => `II P10-${String(index + 1).padStart(2, '0')}`);
  await installWizardApiMocks(page, { sections });
  await startWizardGeneration(page, sections);

  await expect(page.getByText('Required class periods complete')).toBeVisible();
  const previewBar = page.getByText('Preview:', { exact: true }).locator('..');
  await expect(previewBar.getByRole('button')).toHaveCount(44);
  for (const section of sections) {
    await expect(previewBar.getByRole('button', { name: section, exact: true })).toHaveCount(1);
  }
});

test('failed solve stays uncommitted and does not open or read a timetable version', async ({ page }) => {
  const { generationRequests, generationPaths, terminal } = await installWizardApiMocks(page, {
    terminalStatus: 'failed',
  });
  const versionReadPaths: string[] = [];
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname;
    if (/\/timetable\/version\/\d+/.test(path)) versionReadPaths.push(path);
  });

  await startWizardGeneration(page);

  await expect(page.getByRole('heading', { name: 'Failed', exact: true })).toBeVisible();
  const failedJobPanel = page.getByRole('region', { name: 'Failed' });
  await expect(failedJobPanel.getByRole('alert')).toContainText('CANDIDATE_REJECTED');
  await expect(failedJobPanel.getByRole('alert')).toContainText('Synthetic candidate failed the hard-rule acceptance gate.');
  await expect(page.getByRole('heading', { name: 'Draft saved' })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Published', exact: true })).toHaveCount(0);
  await expect(page.getByText('Timetable Matrix', { exact: false })).toHaveCount(0);
  expect(terminal.committed_version_id).toBeNull();
  expect(generationRequests).toHaveLength(1);
  expect(generationPaths).toEqual(['/api/v1/solve/generate-from-wizard']);
  expect(versionReadPaths).toEqual([]);
  await expect(page).toHaveURL(/\/ai-scheduler$/);
});

test('generation API 4xx and 5xx responses are shown without creating a solve job', async ({ page }) => {
  const { generationRequests } = await installWizardApiMocks(page, {
    generationErrorStatus: 422,
    generationErrorDetail: 'Synthetic request has invalid section data.',
  });

  await startWizardGeneration(page);
  await expect(page.getByText('Synthetic request has invalid section data.', { exact: true })).toBeVisible();
  expect(generationRequests).toHaveLength(1);
  await expect(page.getByRole('heading', { name: 'Queued', exact: true })).toHaveCount(0);

  await page.reload();
  await page.addInitScript(() => window.localStorage.setItem('token', 'p10-synthetic-session-token'));
  // A second page load gets a separately configured 5xx response while every
  // API request remains intercepted by the same synthetic route.
  await page.unroute('**/api/v1/**');
  const serverErrorRequests: string[] = [];
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname.endsWith('/auth/me')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: 91001, institution_id: 91001 }) });
      return;
    }
    if (url.pathname.endsWith('/configure/wizard-defaults')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({
        faculty: [{ id: 94001, name: 'Synthetic Faculty' }], sections: makeSectionRecords(['II P10-A']),
        rooms: [{ id: 95001, room_code: 'R101', name: 'Synthetic Classroom', capacity: 40, room_type: 'CLASSROOM', is_lab: false }],
        curricula: { 'II Year': [] },
        section_curricula: { 'II P10-A': [{ subject_code: 'P10-101', subject_name: 'Synthetic Timetable Systems',
          subject_type: 'L', faculty_name: 'Synthetic Faculty', weekly_hours: 3 }] },
        section_core_counts: { 'II P10-A': 1 },
        section_curricula_by_id: { '92000': [{ section_name: 'II P10-A', subject_code: 'P10-101', subject_name: 'Synthetic Timetable Systems', subject_type: 'L', faculty_name: 'Synthetic Faculty', weekly_hours: 3 }] },
        section_core_counts_by_id: { '92000': 1 },
      }) });
      return;
    }
    if (url.pathname.endsWith('/timetable/versions')) {
      await route.fulfill({ contentType: 'application/json', body: '[]' });
      return;
    }
    if (url.pathname.endsWith('/solve/working-version-summary')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({
        version_id: null, version_label: null, total_sections: 1, scheduled_sections: [],
        available_sections: ['II P10-A'], pending_sections: ['II P10-A'], total_entries: 0,
      }) });
      return;
    }
    if (url.pathname.endsWith('/solve/generate-from-wizard') && request.method() === 'POST') {
      serverErrorRequests.push(request.headers()['idempotency-key'] ?? '');
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ detail: 'Synthetic server error.' }), status: 500 });
      return;
    }
    await route.fulfill({ contentType: 'application/json', body: '[]' });
  });
  await page.goto('/ai-scheduler');
  await expect(page.getByRole('heading', { name: 'AI Timetable Generator' })).toBeVisible();
  await page.getByRole('checkbox', { name: /II P10-A/ }).click();
  await page.getByRole('button', { name: 'Generate (1 Sections)' }).click();
  await expect(page.getByText('Synthetic server error.', { exact: true })).toBeVisible();
  expect(serverErrorRequests).toHaveLength(1);
  expect(serverErrorRequests[0]).toMatch(/\S+/);
  await expect(page.getByRole('heading', { name: 'Queued', exact: true })).toHaveCount(0);
});

test('a transport retry reuses the original idempotency key', async ({ page }) => {
  const { generationRequests } = await installWizardApiMocks(page, {
    onGenerationAttempt: (attempt) => attempt === 1 ? 'timeout' : 'accepted',
  });

  await startWizardGeneration(page);
  await expect(page.getByRole('heading', { name: 'Draft saved' })).toBeVisible();
  expect(generationRequests).toHaveLength(2);
  expect(generationRequests[0].idempotencyKey).toMatch(/\S+/);
  expect(generationRequests[1].idempotencyKey).toBe(generationRequests[0].idempotencyKey);
});
