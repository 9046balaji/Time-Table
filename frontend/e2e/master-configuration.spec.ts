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
    if (resource === 'login') data = { access_token: 'e2e-readonly-token' };
    if (resource === 'me') data = { id: 1, username: 'test-user', role: 'ADMIN' };
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify(data) });
  });
  await page.goto('/configure?tab=subjects&search=%25');
  await page.getByRole('button', { name: 'Reset', exact: true }).click();
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Curriculum Courses' })).toBeVisible();
  const metricsVersion = page.getByLabel('Timetable metrics version');
  const activeVersion = metricsVersion.locator('optgroup[label="Active schedule"] option');
  await expect(activeVersion).toHaveCount(1);
  await expect(activeVersion).toContainText('Active');
  const historicalVersion = metricsVersion.locator('optgroup[label^="Historical schedules"] option').first();
  const historicalVersionId = await historicalVersion.getAttribute('value');
  if (historicalVersionId) {
    await metricsVersion.selectOption(historicalVersionId);
    const restoreActive = page.getByRole('button', { name: /Use active/ });
    await expect(restoreActive).toBeVisible();
    await restoreActive.click();
    await expect(metricsVersion).toHaveValue(await activeVersion.getAttribute('value') || '');
  }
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
  await expect(page.getByText(/Weekly calendar.*teaching periods/)).toBeVisible();
  await page.screenshot({ path: 'test-results/master-configuration-desktop.png', fullPage: true });
  for (const width of [1366, 1024, 768, 390]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    const layout = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      overflow: Array.from(document.querySelectorAll('body *')).map((element) => ({ element, rect: element.getBoundingClientRect() })).filter(({ rect }) => rect.right > window.innerWidth + 1).sort((a, b) => b.rect.right - a.rect.right).slice(0, 8).map(({ element, rect }) => ({ tag: element.tagName, className: (element as HTMLElement).className, text: element.textContent?.slice(0, 50), right: Math.round(rect.right) })),
    }));
    expect(layout.scrollWidth, `Page horizontal overflow at ${width}px: ${JSON.stringify(layout.overflow)}`).toBeLessThanOrEqual(width);
    if (width === 390) await page.screenshot({ path: 'test-results/master-configuration-mobile.png', fullPage: true });
  }
  for (const [workspace, tab] of [['People & Places', 'Faculty Instructors'], ['People & Places', 'Venues & Labs'], ['Curriculum & Cohorts', 'Curriculum Courses'], ['Curriculum & Cohorts', 'Student Sections'], ['Curriculum & Cohorts', 'Curriculum Assignments']]) {
    await page.getByRole('button', { name: workspace, exact: true }).click();
    await page.getByRole('button', { name: new RegExp(tab) }).click();
    const layout = await page.evaluate(() => ({ width: document.documentElement.scrollWidth, overflow: Array.from(document.querySelectorAll('main *')).filter((element) => element.getBoundingClientRect().right > 395).slice(0, 6).map((element) => ({ tag: element.tagName, className: element.className, text: element.textContent?.slice(0, 40) })) }));
    expect(layout.width, `${tab} mobile width: ${JSON.stringify(layout.overflow)}`).toBeLessThanOrEqual(390);
  }

  await page.getByRole('button', { name: 'People & Places', exact: true }).click();
  await page.getByRole('button', { name: /Faculty Instructors/ }).click();
  const scope = page.getByLabel('Filter faculty by selected schedule workload');
  await expect(scope).toHaveValue('ALL');
  for (const width of [1366, 1024, 768, 390]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth), `Faculty overflow at ${width}px`).toBeLessThanOrEqual(width);
  }
  await scope.focus();
  expect(await scope.evaluate((element) => getComputedStyle(element).outlineWidth)).toBe('2px');
  await page.getByRole('button', { name: 'Switch to Dark Mode' }).click();
  await expect(page.locator('html')).toHaveClass(/dark/);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const filterTransition = await page.getByRole('button', { name: /All/ }).evaluate((element) => getComputedStyle(element).transitionDuration);
  expect(Number.parseFloat(filterTransition)).toBeLessThan(0.001);
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
  await page.getByRole('button', { name: 'Switch to Light Mode' }).click();
  await expect(page.locator('html')).not.toHaveClass(/dark/);
  expect(errors).toEqual([]);
});
