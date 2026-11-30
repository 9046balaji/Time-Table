import { expect, test } from '@playwright/test';

async function useAuthenticatedSession(page: import('@playwright/test').Page) {
  await page.addInitScript(() => window.localStorage.setItem('token', 'observatory-e2e-session'));
}

test('scheduled report sends the selected one-based monthly date and activates explicitly', async ({ page }) => {
  await useAuthenticatedSession(page);
  let submittedSchedule: Record<string, unknown> | null = null;
  const savedSchedule = {
    id: 41, version_id: null, follow_current_version: true, frequency: 'monthly',
    day_of_week: null, day_of_month: 1, local_time: '09:00:00', timezone: 'Asia/Kolkata',
    recipient_user_ids: [7], status: 'ACTIVE', deliveries: [],
  };

  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith('/auth/me')) {
      await route.fulfill({ json: { id: 7, institution_id: 4, role: 'ADMIN' } });
    } else if (path.endsWith('/analytics/reports/recipients')) {
      await route.fulfill({ json: [{ id: 7, email: 'admin@example.edu', role: 'ADMIN' }] });
    } else if (path.endsWith('/analytics/reports/schedules') && request.method() === 'POST') {
      const body: unknown = request.postDataJSON();
      if (typeof body === 'object' && body !== null) submittedSchedule = body as Record<string, unknown>;
      await route.fulfill({ status: 201, json: { ...savedSchedule, status: 'PAUSED' } });
    } else if (path.endsWith('/analytics/reports/schedules/41') && request.method() === 'PATCH') {
      await route.fulfill({ json: savedSchedule });
    } else if (path.endsWith('/analytics/reports/schedules')) {
      await route.fulfill({ json: submittedSchedule ? [savedSchedule] : [] });
    } else {
      await route.fulfill({ json: [] });
    }
  });

  await page.goto('/analytics/reports');
  await expect(page.getByRole('heading', { name: 'Scheduled evidence reports' })).toBeVisible();
  await page.getByLabel('Frequency').selectOption('monthly');
  await page.getByLabel('Day of month (1–28)').selectOption('1');
  await page.getByRole('checkbox').first().check();
  await page.getByRole('checkbox').last().check();
  await page.getByRole('button', { name: 'Create and activate schedule' }).click();

  await expect(page.getByRole('status')).toContainText('Schedule active');
  await expect(page.getByText(/Monthly · day 1/)).toBeVisible();
  expect(submittedSchedule).toMatchObject({
    follow_current_version: true,
    version_id: null,
    frequency: 'monthly',
    day_of_month: 1,
    day_of_week: null,
    recipient_user_ids: [7],
    consent_confirmed: true,
  });
});

test('scenario runs display only server-returned non-publishing evidence', async ({ page }) => {
  await useAuthenticatedSession(page);
  let submittedScenario: Record<string, unknown> | null = null;

  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith('/auth/me')) {
      await route.fulfill({ json: { id: 7, institution_id: 4, role: 'ADMIN' } });
    } else if (path.endsWith('/timetable/versions')) {
      await route.fulfill({ json: [{ id: 9, version_label: 'V9', is_current: true }] });
    } else if (path.endsWith('/configure/rooms')) {
      await route.fulfill({ json: [{ id: 5, code: 'NB605', room_type: 'classroom', capacity: 60, is_available: true }] });
    } else if (path.endsWith('/scenario/simulate')) {
      const body: unknown = request.postDataJSON();
      if (typeof body === 'object' && body !== null) submittedScenario = body as Record<string, unknown>;
      expect(request.headers()['idempotency-key']).toBeTruthy();
      await route.fulfill({ status: 202, json: { run_id: 'scenario-e2e-1', status: 'queued', publishable: false } });
    } else if (path.endsWith('/scenario/jobs/scenario-e2e-1')) {
      await route.fulfill({ json: {
        run_id: 'scenario-e2e-1', status: 'what_if_complete', publishable: false,
        evidence: {
          candidate_status: 'VALIDATED', validation_status: 'PASS', persistence_status: 'NOT_ATTEMPTED',
          publishable: false, baseline_version_id: 9,
          validation: { baseline_hard_violations: 0, candidate_hard_violations: 0, unresolved_target_entries: 0 },
          baseline_metrics: { entry_count: 1, hard_violations: 0 }, candidate_metrics: { entry_count: 1, hard_violations: 0 },
          diff: { target_entries: 1, relocated_entries: 1, unresolved_entries: 0, moves: [] },
          solver: { algorithm: 'CPSATSolver.solve_local_repair', runtime_seconds: 0.02, reported_status: 'OPTIMAL' },
        },
      } });
    } else {
      await route.fulfill({ json: [] });
    }
  });

  await page.goto('/analytics/scenarios');
  await page.getByLabel('Baseline timetable').selectOption('9');
  await page.getByLabel('Room to mark unavailable').selectOption('5');
  await page.getByRole('button', { name: 'Run room outage analysis' }).click();

  await expect(page.getByText('Candidate passed ConflictChecker validation')).toBeVisible();
  await expect(page.getByText(/unpublished.*persistence not attempted/)).toBeVisible();
  expect(submittedScenario).toMatchObject({
    baseline_version_id: 9,
    disruption: { kind: 'room_unavailable', target_id: 5 },
  });
});
