import { expect, test } from '@playwright/test';
import { writeFileSync } from 'node:fs';

const optedIn = process.env.P10_TEST_ONLY === '1';
const apiBaseUrl = process.env.P10_API_BASE_URL;
const resultPath = process.env.P10_RESULT_PATH;
const username = process.env.P10_USERNAME;
const password = process.env.P10_PASSWORD;
const sectionNames = JSON.parse(process.env.P10_SYNTHETIC_SECTIONS_JSON || "[]") as string[];
const expectedComponentCount = Number(process.env.P10_EXPECTED_COMPONENT_COUNT);
const expectedPeriods = Number(process.env.P10_EXPECTED_PERIODS);
const expectedSourceSha256 = process.env.P10_EXPECTED_SOURCE_SHA256;
const expectedPeriodsByComponent = JSON.parse(
  process.env.P10_EXPECTED_PERIODS_BY_COMPONENT_JSON || "{}",
) as Record<string, number>;
const terminalTimeoutMs = Number(process.env.P10_TERMINAL_TIMEOUT_MS || 900_000);

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '[::1]']);
const TERMINAL_STATUSES = new Set(['draft', 'published', 'failed', 'cancelled']);

function normalizeOrigin(value: string): string {
  const parsed = new URL(value);
  return parsed.origin.toLowerCase();
}

function sameLoopbackOrigin(left: string, right: string): boolean {
  const a = new URL(left);
  const b = new URL(right);
  const loopbackNames = new Set(['127.0.0.1', 'localhost', '[::1]']);
  const sameHost = a.hostname.toLowerCase() === b.hostname.toLowerCase()
    || (loopbackNames.has(a.hostname.toLowerCase()) && loopbackNames.has(b.hostname.toLowerCase()));
  return sameHost && a.port === b.port && a.protocol === b.protocol;
}

function assertDisposableApiTarget(value: string): URL {
  const target = new URL(value);
  if (target.username || target.password || (target.pathname !== '/' && target.pathname !== '')) {
    throw new Error('P10_API_BASE_URL must be a plain API origin without credentials or a path.');
  }
  const isLoopback = LOOPBACK_HOSTS.has(target.hostname.toLowerCase()) && target.port !== '8080';
  const runId = process.env.P10_RUN_ID || '';
  const isIsolatedNetworkAlias = target.protocol === 'http:'
    && target.hostname.toLowerCase() === 'p10-api'
    && target.port === '8000'
    && process.env.P10_INTERNAL_NETWORK === '1'
    && /^\d{8}T\d{6}-[0-9a-f]{10}$/.test(runId);
  if (target.protocol !== 'http:' || (!isLoopback && !isIsolatedNetworkAlias)) {
    throw new Error('P10 requires a guarded loopback API or the exact p10-api:8000 alias inside a marked isolated network.');
  }

  const forbiddenLiveBase = process.env.P10_LIVE_API_BASE_URL || process.env.P10_LIVE_BASE_URL;
  if (forbiddenLiveBase && (normalizeOrigin(value) === normalizeOrigin(forbiddenLiveBase)
    || sameLoopbackOrigin(value, forbiddenLiveBase))) {
    throw new Error('P10 refuses the explicitly configured live API origin.');
  }
  return target;
}

function asObject(value: unknown, label: string): Record<string, unknown> {
  expect(value, `${label} must be an object`).toBeTruthy();
  expect(typeof value, `${label} must be an object`).toBe('object');
  expect(Array.isArray(value), `${label} must not be an array`).toBe(false);
  return value as Record<string, unknown>;
}

function entriesFrom(payload: Record<string, unknown>): Array<Record<string, unknown>> {
  const entries = payload.entries;
  expect(Array.isArray(entries), 'persisted version readback must include entries').toBe(true);
  return (entries as unknown[]).map((entry, index) => asObject(entry, `entry ${index}`));
}

test.skip(!optedIn, 'Real API timetable acceptance is opt-in; set P10_TEST_ONLY=1 for a disposable environment.');

test('synthetic authenticated browser generates exact roomless class coverage for 44 sections', async ({ page, request }) => {
  test.setTimeout(terminalTimeoutMs);
  expect(process.env.P10_TEST_ONLY).toBe('1');
  expect(apiBaseUrl, 'orchestrator must provide the isolated API origin').toBeTruthy();
  expect(resultPath, 'orchestrator must provide a unique result artifact path').toBeTruthy();
  expect(username, 'orchestrator must provide an ephemeral synthetic login').toBeTruthy();
  expect(password, 'orchestrator must provide an ephemeral synthetic password').toBeTruthy();
  expect(sectionNames, 'orchestrator must provide the synthetic P08 sections').toHaveLength(44);
  expect(new Set(sectionNames).size, 'all synthetic section names must be unique').toBe(44);
  expect(expectedComponentCount, 'the fixture must contain every source component').toBe(680);
  expect(expectedPeriods, 'the fixture must retain exact raw source demand').toBe(1618);
  expect(expectedSourceSha256, 'the fixture source hash must be recorded').toMatch(/^[A-F0-9]{64}$/);
  expect(expectedPeriodsByComponent).toEqual({ L: 973, T: 201, P: 444 });
  expect(terminalTimeoutMs, 'P10 terminal timeout must be a finite positive number').toBeGreaterThan(0);
  expect(Number.isFinite(terminalTimeoutMs)).toBe(true);

  const target = assertDisposableApiTarget(apiBaseUrl!);
  const apiOrigin = target.origin;
  const internalApiAlias = target.hostname.toLowerCase() === 'p10-api'
    && process.env.P10_INTERNAL_NETWORK === '1';
  const apiRequests: string[] = [];
  const blockedApiRequests: string[] = [];
  const generationRequests: Array<{ body: Record<string, unknown>; idempotencyKey: string | undefined }> = [];
  const pageErrors: string[] = [];
  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url());
    const isAllowedInternalApi = internalApiAlias && url.origin === apiOrigin;
    if (['http:', 'https:'].includes(url.protocol)
      && !LOOPBACK_HOSTS.has(url.hostname.toLowerCase()) && !isAllowedInternalApi) {
      await route.abort('blockedbyclient');
      return;
    }
    if (url.pathname.startsWith('/api/v1/') && url.origin !== apiOrigin) {
      blockedApiRequests.push(url.origin);
      await route.abort('blockedbyclient');
      return;
    }
    await route.continue();
  });
  page.on('pageerror', (error) => pageErrors.push(error.message));
  page.on('request', (requestEvent) => {
    const requestUrl = new URL(requestEvent.url());
    if (requestUrl.pathname.startsWith('/api/v1/')) {
      apiRequests.push(requestEvent.url());
      expect(requestUrl.origin, 'browser API traffic must stay on the disposable API').toBe(apiOrigin);
    }
    if (requestUrl.pathname.endsWith('/solve/generate-from-wizard') && requestEvent.method() === 'POST') {
      generationRequests.push({
        body: requestEvent.postDataJSON() as Record<string, unknown>,
        idempotencyKey: requestEvent.headers()['idempotency-key'],
      });
    }
  });

  await page.goto('/ai-scheduler');
  await expect(page.getByRole('heading', { name: 'Sign in to continue' })).toBeVisible();
  await page.getByLabel('Username or email').fill(username!);
  await page.getByLabel('Password').fill(password!);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'AI Timetable Generator' })).toBeVisible();

  const token = await page.evaluate(() => window.localStorage.getItem('token'));
  expect(token).toBeTruthy();

  async function fetchWithRetry(url: string, options?: { headers?: Record<string, string> }, retries = 3) {
    for (let attempt = 1; attempt <= retries; attempt++) {
      try {
        return await request.get(url, {
          ...options,
          headers: {
            ...options?.headers,
            Connection: 'close',
          },
        });
      } catch (err) {
        if (attempt === retries) throw err;
        await new Promise((resolve) => setTimeout(resolve, 500 * attempt));
      }
    }
    throw new Error(`fetchWithRetry failed after ${retries} attempts`);
  }

  // This endpoint reports the API process's in-process provider state. Refuse
  // to enqueue any work if the isolated API has initialized the live Laya model.
  const runtimeResponse = await fetchWithRetry(`${apiOrigin}/api/v1/telemetry/live-full`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(runtimeResponse.status(), 'isolated API runtime status must be readable').toBe(200);
  const runtime = asObject(await runtimeResponse.json(), 'API runtime status');
  const society = asObject(runtime.agent_society, 'runtime agent_society');
  const laya = asObject(society.laya_system_1, 'runtime Laya status');
  expect(laya.status, 'test API must use the deterministic heuristic fallback, never Laya').toBe('HEURISTIC_MODE');

  for (const sectionName of sectionNames) {
    const sectionCheckbox = page.getByRole('checkbox', { name: sectionName, exact: false });
    await expect(sectionCheckbox, `synthetic section ${sectionName} must be selectable`).toBeVisible();
    await sectionCheckbox.click();
  }
  await page.getByRole('radio', { name: /Fresh Timetable \(New Version\)/ }).click();
  const classOnly = page.getByRole('checkbox', { name: /Class coverage only/ });
  await expect(classOnly).not.toBeChecked();
  await classOnly.check();
  await expect(classOnly).toBeChecked();
  await page.getByRole('button', { name: 'Generate (44 Sections)' }).click();

  const statusPanel = page.locator('section[aria-labelledby="solve-job-heading"]');
  await expect(statusPanel.getByRole('heading', { name: /Queued|Running|Candidate received|Validating|Draft saved|Published/ }))
    .toBeVisible({ timeout: 30_000 });
  const panelText = await statusPanel.innerText();
  const runId = panelText.match(/Run ID:\s*([a-f0-9-]+)/i)?.[1];
  expect(runId).toBeTruthy();
  expect(generationRequests).toHaveLength(1);
  expect(generationRequests[0].idempotencyKey).toMatch(/\S+/);
  // The wizard submits canonical database section IDs. Names are kept in the
  // fixture for labeling and exact persisted-demand verification only.
  expect(generationRequests[0].body.sections).toEqual([]);
  const selectedSectionIds = generationRequests[0].body.section_ids;
  expect(Array.isArray(selectedSectionIds)).toBe(true);
  expect(selectedSectionIds).toHaveLength(sectionNames.length);
  expect(new Set(selectedSectionIds as number[]).size).toBe(sectionNames.length);
  expect((selectedSectionIds as unknown[]).every((id) => Number.isInteger(id) && Number(id) > 0)).toBe(true);
  expect(generationRequests[0].body.generation_mode).toBe('fresh');
  expect(generationRequests[0].body.is_incremental).toBe(false);
  expect(generationRequests[0].body.target_version_id).toBeNull();
  expect(generationRequests[0].body.defer_room_assignment).toBe(true);
  expect(generationRequests[0].body.provisional_class_coverage).toBe(true);
  expect(generationRequests[0].body.publish_if_complete).toBe(false);
  expect(generationRequests[0].body.assignments).toEqual([]);

  let persistedJob: Record<string, unknown> | undefined;
  const deadline = Date.now() + terminalTimeoutMs;
  while (Date.now() < deadline) {
    const response = await fetchWithRetry(`${apiOrigin}/api/v1/solve/jobs/${runId}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(response.status(), 'solve job must remain readable from the isolated API').toBe(200);
    persistedJob = asObject(await response.json(), 'solve job snapshot');
    const status = persistedJob.status;
    expect(['queued', 'running', 'candidate', 'validating', 'draft', 'published', 'failed', 'cancelled'])
      .toContain(status);
    if (typeof status === 'string' && TERMINAL_STATUSES.has(status)) break;
    await page.waitForTimeout(1_000);
  }

  expect(persistedJob, 'worker must produce a durable job snapshot').toBeTruthy();
  expect(TERMINAL_STATUSES.has(String(persistedJob!.status)), 'worker must reach a terminal job state').toBe(true);
  expect(persistedJob!.status, JSON.stringify(persistedJob)).toBe('draft');
  const outcome = asObject(persistedJob!.outcome, 'terminal solve outcome');
  expect(['OPTIMAL', 'FEASIBLE', 'PARTIAL']).toContain(outcome.solver_status);
  expect(outcome.validation_status).toBe('CLASS_COVERAGE_ONLY');
  expect(outcome.persistence_status).toBe('COMMITTED');
  expect(outcome.publication_status).toBe('DRAFT');
  expect(outcome.class_coverage_status).toBe('COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND');
  expect(outcome.room_assignment_status).toBe('OUT_OF_SCOPE');
  expect(outcome.academic_policy_status).toBe('UNVERIFIED');
  expect(outcome.staffing_status).toBe('UNVERIFIED');
  expect(outcome.is_complete).toBe(true);
  expect(outcome.unscheduled_demand).toBe(0);
  expect(outcome.hard_violations).toBe(0);
  expect(outcome.valid_demand_covered_periods).toBe(expectedPeriods);
  expect(outcome.excess_assignment_periods).toBe(0);
  expect(outcome.unmapped_assignment_periods).toBe(0);
  expect(outcome.duplicate_assignment_periods).toBe(0);
  const matrix = asObject(outcome.constraint_matrix, 'independent hard-rule validation matrix');
  expect(matrix.operational_validation_status).toBe('NOT_EVALUATED');
  const classCoverage = asObject(matrix.class_coverage_acceptance, 'independent class coverage acceptance');
  expect(classCoverage.accepted).toBe(true);
  expect(classCoverage.publishable).toBe(false);

  const demandReport = asObject(outcome.demand_report, 'per-section/component demand report');
  expect(demandReport.is_complete).toBe(true);
  expect(demandReport.total_normalized_demand).toBe(expectedPeriods);
  expect(demandReport.total_valid_covered_periods).toBe(expectedPeriods);
  expect(demandReport.total_unscheduled_periods).toBe(0);
  expect(demandReport.total_excess_periods).toBe(0);
  expect(demandReport.total_unmapped_periods).toBe(0);
  expect(demandReport.total_duplicate_periods).toBe(0);
  const sectionDetails = demandReport.section_details;
  expect(Array.isArray(sectionDetails)).toBe(true);
  expect((sectionDetails as unknown[]).length).toBe(44);
  const reportSections = new Set<string>();
  const reportedPeriodsByComponent: Record<string, number> = { L: 0, T: 0, P: 0 };
  let observedComponentCount = 0;
  for (const [sectionIndex, rawSection] of (sectionDetails as unknown[]).entries()) {
    const sectionDetail = asObject(rawSection, `demand section ${sectionIndex}`);
    const name = String(sectionDetail.section_name);
    reportSections.add(name);
    expect(sectionDetail.is_complete, name).toBe(true);
    expect(sectionDetail.missing_periods, name).toBe(0);
    expect(Array.isArray(sectionDetail.items), `${name} must report component details`).toBe(true);
    let sectionRequired = 0;
    let sectionCovered = 0;
    for (const [itemIndex, rawItem] of (sectionDetail.items as unknown[]).entries()) {
      const item = asObject(rawItem, `${name} demand component ${itemIndex}`);
      expect(Number(item.normalized_required_periods)).toBe(Number(item.valid_covered_periods));
      expect(Number(item.missing_periods)).toBe(0);
      expect(Number(item.excess_periods)).toBe(0);
      expect(Number(item.duplicate_periods)).toBe(0);
      const component = String(item.activity_type).toUpperCase();
      const sourceComponent = ['L', 'T', 'P'].includes(component) ? component : 'L';
      reportedPeriodsByComponent[sourceComponent] += Number(item.normalized_required_periods);
      sectionRequired += Number(item.normalized_required_periods);
      sectionCovered += Number(item.valid_covered_periods);
      observedComponentCount += 1;
    }
    expect(sectionCovered).toBe(sectionRequired);
    expect(sectionRequired).toBe(Number(sectionDetail.normalized_required_periods));
  }
  expect(reportSections).toEqual(new Set(sectionNames));
  expect(observedComponentCount).toBe(expectedComponentCount);
  expect(reportedPeriodsByComponent).toEqual(expectedPeriodsByComponent);

  const versionId = persistedJob!.committed_version_id;
  expect(typeof versionId).toBe('number');
  expect(versionId).toBeGreaterThan(0);
  const outcomeEntryCount = Number(outcome.persisted_entry_count);
  expect(outcomeEntryCount).toBe(expectedPeriods);

  const readbackResponse = await fetchWithRetry(`${apiOrigin}/api/v1/timetable?version_id=${versionId}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(readbackResponse.status(), 'committed version must be readable from the same tenant').toBe(200);
  const readback = asObject(await readbackResponse.json(), 'committed timetable version readback');
  expect(readback.version_id).toBe(versionId);
  const entries = entriesFrom(readback);
  expect(entries).toHaveLength(expectedPeriods);
  expect(new Set(entries.map((entry) => String(entry.section))).size).toBe(44);
  expect(new Set(entries.map((entry) => `${entry.section}|${entry.day}|${entry.period}`)).size)
    .toBe(expectedPeriods);
  expect(entries.every((entry) => sectionNames.includes(String(entry.section)))).toBe(true);
  expect(entries.every((entry) => typeof entry.subjectCode === 'string' && entry.subjectCode.length > 0)).toBe(true);
  expect(entries.every((entry) => entry.room_id === null && (entry.room === null || entry.room === ''))).toBe(true);
  expect(entries.every((entry) => Array.isArray(entry.faculty) && entry.faculty.length === 0
    && Array.isArray(entry.faculty_ids) && entry.faculty_ids.length === 0)).toBe(true);

  const versionListResponse = await fetchWithRetry(`${apiOrigin}/api/v1/timetable/versions?nocache=true`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(versionListResponse.status()).toBe(200);
  const versionList = await versionListResponse.json() as unknown[];
  const committedVersion = versionList.map((item, index) => asObject(item, `version ${index}`))
    .find((version) => version.id === versionId);
  expect(committedVersion, 'the committed class-only draft must remain listed').toBeTruthy();
  expect(committedVersion!.is_current).toBe(false);

  const uiStatus = statusPanel.getByRole('heading', { name: 'Draft saved' });
  await expect(uiStatus).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText('Required class periods complete')).toBeVisible();
  await expect(page.getByText(/policy and staffing remain unverified/).first()).toBeVisible();
  await expect(page.getByRole('button', { name: 'Export Excel (.xlsx)' })).toHaveCount(0);
  const previewBar = page.getByText('Preview:', { exact: true }).locator('..');
  await expect(previewBar.getByRole('button')).toHaveCount(44);
  for (const sectionName of sectionNames) {
    await expect(previewBar.getByRole('button', { name: sectionName, exact: true })).toHaveCount(1);
  }
  await page.goto(`/schedule?version_id=${versionId}&section=${encodeURIComponent(sectionNames[0])}`);
  await expect(page.getByRole('heading', { name: sectionNames[0], exact: true })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(`Timetable Matrix — ${sectionNames[0]}`, { exact: true })).toBeVisible({ timeout: 60_000 });
  const firstSubjectCode = String(entries[0].subjectCode);
  await expect(page.getByText(firstSubjectCode, { exact: true }).first()).toBeVisible({ timeout: 60_000 });

  expect(apiRequests.some((url) => url.endsWith('/api/v1/auth/login'))).toBe(true);
  expect(apiRequests.some((url) => url.endsWith('/api/v1/configure/wizard-defaults'))).toBe(true);
  expect(apiRequests.some((url) => new URL(url).pathname === `/api/v1/solve/jobs/${runId}`)).toBe(true);
  expect(blockedApiRequests).toEqual([]);
  expect(pageErrors).toEqual([]);

  writeFileSync(resultPath!, JSON.stringify({
    run_id: runId,
    institution_id: persistedJob!.institution_id,
    request_kind: persistedJob!.request_kind,
    status: persistedJob!.status,
    committed_version_id: versionId,
    persisted_entry_count: entries.length,
    section_count: reportSections.size,
    source_component_count: expectedComponentCount,
    source_period_count: expectedPeriods,
    source_periods_by_component: expectedPeriodsByComponent,
    source_sha256: expectedSourceSha256,
    class_coverage_status: outcome.class_coverage_status,
    room_assignment_status: outcome.room_assignment_status,
    publishable: classCoverage.publishable,
    input_sha256: persistedJob!.input_sha256,
    policy_sha256: persistedJob!.policy_sha256,
    idempotency_key: generationRequests[0].idempotencyKey,
  }, null, 2), { encoding: 'utf8', flag: 'wx' });
});
