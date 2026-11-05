import { test, expect } from '@playwright/test';

test('read-only Master Data smoke test against the running VFSTR stack', async ({ page }) => {
  test.skip(!process.env.MASTER_LIVE_CHECK, 'Explicit live-stack read-only check required');
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('response', (response) => { if (response.url().includes('/api/v1/configure/') && response.status() >= 500) errors.push(`HTTP ${response.status()} ${new URL(response.url()).pathname}`); });
  await page.goto('/configure?tab=faculty');
  await expect(page.getByRole('button', { name: /People & Places/ })).toBeVisible();
  await page.getByRole('button', { name: /Venues & Labs/ }).click();
  await expect(page.getByPlaceholder('Search venue code, block, floor...')).toBeVisible();
  await page.getByRole('button', { name: /Curriculum & Cohorts/ }).click();
  await page.getByRole('button', { name: 'Add Course', exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.getByRole('dialog').getByRole('button', { name: 'Close modal', exact: true }).click();
  await page.getByRole('button', { name: /Student Sections/ }).click();
  await page.getByRole('button', { name: 'Add Section', exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.getByRole('dialog').getByRole('button', { name: 'Close modal', exact: true }).click();
  await page.getByRole('button', { name: /Curriculum Assignments/ }).click();
  await expect(page.getByRole('combobox', { name: 'Student section', exact: true })).toBeVisible();
  await page.getByRole('button', { name: /Institution & Tools/ }).click();
  await page.getByRole('button', { name: /Time slots/ }).click();
  await page.getByText('Weekly calendar', { exact: true }).click();
  await expect(page.getByRole('caption')).toContainText('Weekly teaching periods');
  await page.getByText('Data readiness checks', { exact: true }).click();
  await page.getByRole('button', { name: 'Check master data', exact: true }).click();
  await expect(page.getByText(/issues found ·/)).toBeVisible();
  await page.getByRole('button', { name: 'Hide checks', exact: true }).click();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: 'test-results/master-configuration-live-desktop.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: 'test-results/master-configuration-live-mobile.png', fullPage: true });
  for (const [workspace, tab] of [['People & Places', 'Faculty Instructors'], ['People & Places', 'Venues & Labs'], ['Curriculum & Cohorts', 'Curriculum Courses'], ['Curriculum & Cohorts', 'Student Sections'], ['Curriculum & Cohorts', 'Curriculum Assignments']]) {
    await page.getByRole('button', { name: workspace, exact: true }).click();
    await page.getByRole('button', { name: new RegExp(tab) }).click();
    expect(await page.evaluate(() => document.documentElement.scrollWidth), `${tab} mobile width`).toBeLessThanOrEqual(390);
  }
  expect(errors).toEqual([]);
});
