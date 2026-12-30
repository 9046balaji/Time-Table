import { test, expect } from '@playwright/test';

test.describe('Phase 7 Multi-College Onboarding & Provenance E2E Journey', () => {
  test('administrator provisions a SUN-THU college, bootstraps CBCS resources, passes Readiness 100/100, and verifies SHA-256 certificate', async ({ page }) => {
    const collegeA = {
      id: 1,
      name: 'VFSTR University ACSE',
      short_name: 'VFSTR',
      working_days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'],
      daily_periods: 8,
      period_duration_minutes: 50,
      morning_start: '08:15',
      is_active: true,
    };
    const collegeB = {
      id: 2,
      name: 'Gulf Horizon University',
      short_name: 'GHU',
      domain: 'ghu.edu',
      working_days: ['SUN', 'MON', 'TUE', 'WED', 'THU'],
      daily_periods: 7,
      period_duration_minutes: 50,
      morning_start: '08:00',
      is_active: true,
    };

    let created = false;
    await page.route('**/api/v1/**', async (route) => {
      const req = route.request();
      const url = new URL(req.url());

      if (url.pathname === '/api/v1/institutions/presets' && req.method() === 'GET') {
        await route.fulfill({
          contentType: 'application/json',
          body: JSON.stringify([
            { key: 'INDIAN_AICTE_6X8', label: 'India · 6 days × 8 periods', working_days: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'], daily_periods: 8, period_duration_minutes: 50, morning_start: '08:15', shift_codes: ['REGULAR'], breaks: [] },
            { key: 'MIDDLE_EAST_SUN_THU', label: 'Middle East · SUN–THU', working_days: ['SUN', 'MON', 'TUE', 'WED', 'THU'], daily_periods: 7, period_duration_minutes: 50, morning_start: '08:00', shift_codes: ['REGULAR'], breaks: [] },
          ]),
        });
        return;
      }

      if (url.pathname === '/api/v1/institutions' && req.method() === 'GET') {
        await route.fulfill({
          contentType: 'application/json',
          body: JSON.stringify(created ? [collegeA, collegeB] : [collegeA]),
        });
        return;
      }

      if (url.pathname === '/api/v1/institutions' && req.method() === 'POST') {
        created = true;
        await route.fulfill({
          status: 201,
          contentType: 'application/json',
          body: JSON.stringify({
            institution: collegeB,
            timegrid: { teaching_slots_created: 35 },
            constraints_seeded: 6,
          }),
        });
        return;
      }

      if (url.pathname.includes('/bootstrap/preview') || (url.pathname === '/api/v1/institutions/2/bootstrap' && req.method() === 'POST' && (req.postDataJSON() || {}).dry_run)) {
        await route.fulfill({
          contentType: 'application/json',
          body: JSON.stringify({
            status: 'PREVIEW',
            institution_id: 2,
            academic_year: 2026,
            semester: 1,
            source_revision: 0,
            payload_digest: 'e2e-digest-ghu',
            preview_token: 'ghu-preview-token-e2e',
            expires_in_seconds: 600,
            operations: [
              { entity: 'rooms', action: 'create', key: 'GHU-R101', row_id: null, fields: { capacity: { before: null, after: 60 } } },
            ],
            summary: { create: 1, update: 0, unchanged: 0, retained: 0, rejected: 0 },
          }),
        });
        return;
      }

      if (url.pathname === '/api/v1/institutions/2/bootstrap' && req.method() === 'POST') {
        await route.fulfill({
          contentType: 'application/json',
          body: JSON.stringify({
            status: 'BOOTSTRAPPED',
            institution_id: 2,
            counts: { rooms: 3, faculty: 3, subjects: 4, sections: 2, elective_baskets_created: 1 },
            readback: { verified: true, persisted: ['rooms', 'faculty', 'subjects', 'sections'], unresolved: [] },
          }),
        });
        return;
      }

      if (url.pathname === '/api/v1/institutions/2/readiness') {
        await route.fulfill({
          contentType: 'application/json',
          body: JSON.stringify({
            institution_id: 2,
            institution_name: collegeB.name,
            short_name: collegeB.short_name,
            readiness_score: 100,
            max_score: 100,
            gate_status: 'READY',
            operating_days: collegeB.working_days,
            daily_periods: 7,
            usable_weekly_slots: 35,
            counts: { rooms: 3, faculty: 3, sections: 2 },
            dimensions: [
              { key: 'timegrid', label: 'TimeGrid & Intervals', score: 20, max_score: 20, status: 'PASS', detail: '35 usable slots across SUN..THU' },
              { key: 'feasibility', label: 'Mathematical Pre-Flight & Clique Gate', score: 20, max_score: 20, status: 'PASS', detail: 'omega(G)=4/35' },
            ],
            preflight_diagnostics: { feasible: true },
            graph_audit: { is_feasible: true },
            blockers: [],
          }),
        });
        return;
      }

      if (url.pathname === '/api/v1/institutions/2/versions/1/certificate') {
        await route.fulfill({
          contentType: 'application/json',
          body: JSON.stringify({
            institution_id: 2,
            institution_name: collegeB.name,
            short_name: collegeB.short_name,
            version_id: 1,
            version_label: 'GHU-V1',
            publication_status: 'PUBLISHED',
            entries_count: 14,
            operating_days: collegeB.working_days,
            max_period: 7,
            hard_violations: 0,
            soft_violations: 0,
            is_verified_conflict_free: true,
            conflict_breakdown: { room_clashes: 0, faculty_clashes: 0, section_clashes: 0, span_clashes: 0 },
            certificate_sha256: 'e'.repeat(64),
            verified_at: '2026-11-29T16:30:00Z',
          }),
        });
        return;
      }

      await route.fulfill({ contentType: 'application/json', body: '[]' });
    });

    await page.addInitScript(() => window.localStorage.setItem('token', 'phase7-e2e-super-admin-token'));
    await page.goto('/onboarding');

    await expect(page.getByRole('heading', { name: /Institution Onboarding & Readiness Gate/i })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'VFSTR University ACSE', level: 3 })).toBeVisible();

    await page.getByRole('button', { name: /Provision New College/i }).click();
    await page.getByLabel(/Institution Full Name/i).fill('Gulf Horizon University');
    await page.getByLabel(/Short Code/i).fill('GHU');
    await page.getByLabel(/TimeGrid Calendar Preset/i).selectOption('MIDDLE_EAST_SUN_THU');
    await page.getByRole('button', { name: /Create & Seed TimeGrid/i }).click();

    await expect(page.getByRole('heading', { name: /Dynamic Calendar & Period Grid/i })).toBeVisible();
    await page.getByRole('button', { name: /Next: Bootstrap Campus & Curriculum/i }).click();

    await expect(page.getByRole('heading', { name: /Structured Bootstrap & CBCS Mapping/i })).toBeVisible();
    await expect(page.getByRole('img', { name: 'Gulf Horizon University Emblem' })).toBeVisible();
    await page.getByRole('button', { name: /Load Demo Starter Pack/i }).click();
    await page.getByRole('button', { name: /Load sample data/i }).click();
    await page.getByRole('button', { name: /Preview bootstrap changes/i }).click();
    await expect(page.getByRole('region', { name: /Review server bootstrap preview/i })).toBeVisible();
    await page.getByRole('button', { name: /Confirm reviewed changes and save/i }).click();

    await expect(page.getByText('100 / 100')).toBeVisible();
    await expect(page.getByText('READY', { exact: true })).toBeVisible();
    await expect(page.getByText('omega(G)=4/35')).toBeVisible();

    await page.getByRole('button', { name: /Continue to Solve & Certificate/i }).click();
    await page.getByLabel(/Timetable Version ID/i).fill('1');
    await page.getByRole('button', { name: /Verify Integrity Certificate/i }).click();
    await expect(page.getByText('VERIFIED ZERO-CLASH')).toBeVisible();
    await expect(page.getByText('e'.repeat(64))).toBeVisible();
  });
});
