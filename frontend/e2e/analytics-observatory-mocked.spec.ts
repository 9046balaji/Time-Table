import { expect, test } from '@playwright/test';

function analyticsPayload(versionId: number, studentCount: number, versionLabel: string) {
  return {
    version_id: versionId,
    generated_at: '2026-11-29T10:00:00Z',
    source_as_of: '2026-11-29T09:55:00Z',
    metric_definition_version: 'analytics-metrics-2026-11-29-v1',
    domain_status: { overview: 'MEASURED', space: 'MEASURED', faculty: 'PARTIAL', curriculum: 'PARTIAL', welfare: 'PARTIAL', solver: 'PARTIAL' },
    overview: {
      version_id: versionId,
      version_label: versionLabel,
      total_students: studentCount,
      total_sections: 44,
      total_faculty: 80,
      total_rooms: 39,
      available_rooms: 38,
      total_subjects: 120,
      scheduled_slots: 980,
      scheduled_periods: versionId === 101 ? 1000 : 600,
      occupancy_rate: versionId === 101 ? 72.5 : 55,
      total_clashes: null,
      room_clashes: null,
      faculty_clashes: null,
      zero_clash_gate: null,
      clash_audit_status: 'NOT_RECORDED',
      aicte_compliance_rate: null,
      aicte_compliance_status: 'NOT_EVALUATED_NO_APPROVED_POLICY',
      key_ratios: { student_faculty_ratio: '29.5:1', avg_seat_utilization: '72.5%', weekly_total_periods: versionId === 101 ? 1000 : 600, sl_el_protected_hours: null },
    },
    space: {
      total_venues: 39,
      available_venues: 38,
      unavailable_venues: 1,
      room_assignment_coverage: {
        scheduled_entries: versionId === 101 ? 1000 : 600,
        room_assigned_entries: versionId === 101 ? 950 : 300,
        roomless_entries: versionId === 101 ? 50 : 300,
        coverage_rate: versionId === 101 ? 95 : 50,
        status: 'PARTIAL',
      },
      scatter_fit: [],
      scatter_fit_total: 0,
      occupancy_heatmap: [],
      room_types: [],
      blocks: [],
      building_blocks: [],
      gpu_cluster_load: [],
    },
    faculty: {
      aicte_cap_compliance: [], daily_fatigue_histogram: [], diurnal_teaching_curve: [], top_faculty_leaderboard: [], faculty_radar_scores: [],
      faculty_assignment_coverage: { normalized_assignment_entries: 950, legacy_assignment_entries: 30, unassigned_teaching_entries: 2, unassigned_teaching_rows: [], status: 'PARTIAL' },
    },
    curriculum: { ltp_composition: [], ltp_source: 'TENANT_MASTER_SUBJECT_DEMAND', section_quota_tracker: [], protected_locks: [], spaced_repetition: [] },
    welfare: { cognitive_flow: [], idle_gaps_comparison: [], campus_transit_burden: [] },
    solver: { revision_trajectory: [], constraint_radar: [], solver_convergence: [], solver_run_events: [], agent_decisions: [], solver_convergence_status: 'NOT_RECORDED_PER_ITERATION', agent_decisions_status: 'NOT_VERSION_LINKED', solver_run: null },
  };
}

test('analytics observatory loads the selected version and shows measured data', async ({ page }) => {
  await page.addInitScript(() => window.localStorage.setItem('token', 'analytics-e2e-session-token'));
  await page.route('**/api/v1/**', async (route) => {
    const requestUrl = new URL(route.request().url());
    if (requestUrl.pathname.endsWith('/auth/me')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ id: 91001, institution_id: 91001 }) });
      return;
    }
    if (requestUrl.pathname.endsWith('/timetable/versions')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify([
        { id: 101, version_label: 'V101', slots_count: 980, is_active: true },
        { id: 102, version_label: 'V102', slots_count: 600, is_active: false },
      ]) });
      return;
    }
    if (requestUrl.pathname.endsWith('/analytics/full')) {
      const versionId = Number(requestUrl.searchParams.get('version_id') || 101);
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify(analyticsPayload(versionId, versionId === 101 ? 2360 : 1200, `V${versionId}`)) });
      return;
    }
    if (requestUrl.pathname.includes('/analytics/audit-runs/')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ latest: null, runs: [] }) });
      return;
    }
    if (requestUrl.pathname.endsWith('/telemetry/metrics')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ analytics_requests: { routes: {} } }) });
      return;
    }
    if (requestUrl.pathname.includes('/validate/report/')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ status: 'VALID', clash_distribution: [], details: [] }) });
      return;
    }
    await route.fulfill({ contentType: 'application/json', body: '[]' });
  });

  await page.goto('/analytics');
  await expect(page.getByRole('heading', { name: 'Institutional Analytics & Optimization Observatory' })).toBeVisible();
  await expect(page.getByText('2,360', { exact: true })).toBeVisible();
  await expect(page.getByText('1000', { exact: true })).toBeVisible();
  await expect(page.getByText('Independent validation not measured')).toBeVisible();
  await page.getByRole('button', { name: 'Space & Venues', exact: true }).click();
  await expect(page.getByText(/50 entries still need room assignments/)).toBeVisible();
  await page.getByRole('button', { name: 'Executive Overview', exact: true }).click();

  await page.getByLabel('Select Timetable Version').selectOption('102');
  await expect(page.getByText('1,200', { exact: true })).toBeVisible();
  await expect(page.getByText('600', { exact: true })).toBeVisible();
  await expect(page.getByText('55%', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Space & Venues', exact: true }).click();
  await expect(page.getByText(/300 entries still need room assignments/)).toBeVisible();
});
