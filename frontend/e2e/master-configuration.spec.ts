import { test, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';
import path from 'node:path';

test('master data navigation and modal lifecycles with the exported dataset', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const table = (name: string): unknown => JSON.parse(readFileSync(path.resolve(__dirname, '../../database/tables_json', `${name}.json`), 'utf8'));
  const resources: Record<string, string> = {
    faculty: 'faculty', rooms: 'rooms', subjects: 'subjects', sections: 'sections',
    departments: 'departments', branches: 'branches', 'academic-years': 'academic_years',
    'combined-cohorts': 'combined_cohorts', 'slot-locks': 'institutional_slot_locks', 'time-slots': 'time_slots',
  };
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url());
    const resource = url.pathname.split('/').pop() || '';
    let data: unknown = resources[resource] ? table(resources[resource]) : [];
    if (resource === 'assignments') data = [];
    if (resource === 'versions') data = table('timetable_versions');
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify(data) });
  });
  await page.goto('/configure?tab=subjects&search=%25');
  await expect(page.getByRole('button', { name: 'Add Course', exact: true })).toBeVisible();
  for (let index = 0; index < 2; index += 1) {
    await page.getByRole('button', { name: 'Add Course', exact: true }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.getByRole('dialog').getByRole('button', { name: 'Close modal', exact: true }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
  }
  await page.getByRole('button', { name: /Student Sections/ }).click();
  await page.getByRole('button', { name: 'Add Section', exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.getByRole('dialog').getByRole('button', { name: 'Close modal', exact: true }).click();
  await page.getByRole('button', { name: /Institution & Tools/ }).click();
  await page.getByRole('button', { name: /Time slots/ }).click();
  await expect(page.getByRole('caption')).toContainText('Weekly teaching periods');
  await page.screenshot({ path: 'test-results/master-configuration-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: 'test-results/master-configuration-mobile.png', fullPage: true });
  for (const [workspace, tab] of [['People & Places', 'Faculty Instructors'], ['People & Places', 'Venues & Labs'], ['Curriculum & Cohorts', 'Curriculum Courses'], ['Curriculum & Cohorts', 'Student Sections'], ['Curriculum & Cohorts', 'Curriculum Assignments']]) {
    await page.getByRole('button', { name: workspace, exact: true }).click();
    await page.getByRole('button', { name: new RegExp(tab) }).click();
    const layout = await page.evaluate(() => ({ width: document.documentElement.scrollWidth, overflow: Array.from(document.querySelectorAll('main *')).filter((element) => element.getBoundingClientRect().right > 395).slice(0, 6).map((element) => ({ tag: element.tagName, className: element.className, text: element.textContent?.slice(0, 40) })) }));
    expect(layout.width, `${tab} mobile width: ${JSON.stringify(layout.overflow)}`).toBeLessThanOrEqual(390);
  }
  expect(errors).toEqual([]);
});
