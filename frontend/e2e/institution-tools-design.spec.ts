import { test, expect } from '@playwright/test';

async function checkTextContrast(page: import('@playwright/test').Page) {
  const failures = await page.evaluate(() => {
    const rgb = (value: string) => (value.match(/[\d.]+/g) || []).map(Number);
    const luminance = (values: number[]) => values.slice(0, 3).map((channel) => { const c = channel / 255; return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4; }).reduce((sum, channel, index) => sum + channel * [.2126, .7152, .0722][index], 0);
    return Array.from(document.querySelectorAll('.it-workspace .it-description, .it-workspace .it-record-meta, .it-workspace .it-badge, .it-workspace .it-nav-button[aria-pressed="true"], .it-workspace .it-button-primary:not(:disabled)')).filter((element) => element.getBoundingClientRect().height > 0).flatMap((element) => {
      let parent: Element | null = element;
      let background = [255, 255, 255];
      while (parent) { const color = rgb(getComputedStyle(parent).backgroundColor); if (color.length === 3 || color[3] === 1) { background = color; break; } parent = parent.parentElement; }
      const foreground = rgb(getComputedStyle(element).color);
      const a = luminance(foreground), b = luminance(background);
      const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
      return ratio < 4.5 ? [{ text: element.textContent?.slice(0, 60), ratio }] : [];
    });
  });
  expect(failures, 'Operational text must meet 4.5:1 contrast').toEqual([]);
}

test('Institution & Tools desktop, mobile and dark-mode review on live data', async ({ page }) => {
  test.skip(!process.env.INSTITUTION_LIVE_CHECK, 'Read-only live-stack design review');
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('response', (response) => { if (response.url().includes('/api/v1/configure/') && response.status() >= 500) errors.push(`${response.status()} ${response.url()}`); });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/configure?tab=institution');
  const institution = page.locator('section[aria-labelledby="institutional-config-title"]');
  await expect(page.getByRole('button', { name: 'Add department', exact: true })).toBeEnabled();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await institution.screenshot({ path: 'test-results/institution-after-desktop.png' });
  await checkTextContrast(page);
  for (const [category, add] of [['Branches', 'branch'], ['Academic periods', 'academic period'], ['Combined cohorts', 'combined cohort'], ['Protected-time locks', 'protected-time lock'], ['Time slots', 'time slot']]) {
    await page.getByRole('button', { name: new RegExp(`^${category}`) }).click();
    await page.getByRole('button', { name: `Add ${add}`, exact: true }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  }
  await page.getByText('Weekly calendar', { exact: true }).click();
  await institution.screenshot({ path: 'test-results/calendar-after-desktop.png' });
  await page.getByRole('button', { name: /^Departments/ }).click();
  const add = page.getByRole('button', { name: 'Add department', exact: true });
  await add.click();
  const dialog = page.getByRole('dialog');
  await page.keyboard.press('Shift+Tab');
  expect(await dialog.evaluate((element) => element.contains(document.activeElement))).toBe(true);
  await page.getByLabel('Department name', { exact: true }).fill('Unsaved design review');
  await expect(page.getByLabel('Department name', { exact: true })).toBeFocused();
  page.once('dialog', (confirmation) => confirmation.dismiss());
  await page.keyboard.press('Escape');
  await expect(dialog).toBeVisible();
  await dialog.screenshot({ path: 'test-results/institution-editor-after-desktop.png' });
  page.once('dialog', (confirmation) => confirmation.accept());
  await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  await expect(add).toBeFocused();
  await page.getByRole('button', { name: 'Import & Export', exact: true }).click();
  const tools = page.locator('section[aria-labelledby="bulk-master-title"]');
  await tools.screenshot({ path: 'test-results/tools-after-desktop.png' });
  await page.getByRole('button', { name: 'Export snapshot', exact: true }).click();
  await tools.screenshot({ path: 'test-results/export-after-desktop.png' });
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download JSON snapshot', exact: true }).click();
  expect((await download).suggestedFilename()).toBe('vfstr-master-data-snapshot.json');
  await page.getByRole('button', { name: 'Bulk changes', exact: true }).click();
  await expect(page.getByLabel('Search records', { exact: true })).toBeVisible();
  await tools.screenshot({ path: 'test-results/bulk-after-desktop.png' });
  for (const width of [390, 768]) {
    await page.setViewportSize({ width, height: 900 });
    for (const task of ['Import CSV', 'Export snapshot', 'Bulk changes']) {
      await page.getByRole('button', { name: task, exact: true }).click();
      expect(await page.evaluate(() => document.documentElement.scrollWidth), task).toBeLessThanOrEqual(width);
      if (width === 390) { await page.evaluate(() => window.scrollTo(0, 0)); await page.screenshot({ path: `test-results/tools-${task.split(' ')[0].toLowerCase()}-after-mobile.png`, fullPage: true }); }
    }
    await page.getByRole('button', { name: 'Institution & Time', exact: true }).click();
    if (width < 768) await page.getByLabel('Configuration category').selectOption('timeSlots');
    else await page.getByRole('button', { name: /^Time slots/ }).click();
    await page.getByText('Weekly calendar', { exact: true }).click();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    if (width === 390) {
      await page.getByRole('button', { name: 'Wed', exact: true }).click();
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({ path: 'test-results/institution-after-mobile.png', fullPage: true });
    }
    await page.getByRole('button', { name: 'Import & Export', exact: true }).click();
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.evaluate(() => { document.documentElement.classList.add('dark'); document.documentElement.setAttribute('data-theme', 'dark'); });
  await page.getByRole('button', { name: 'Import CSV', exact: true }).click();
  await tools.screenshot({ path: 'test-results/tools-after-dark.png' });
  await checkTextContrast(page);
  await page.getByRole('button', { name: 'Institution & Time', exact: true }).click();
  await institution.screenshot({ path: 'test-results/institution-after-dark.png' });
  await checkTextContrast(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: 'test-results/institution-after-dark-mobile.png', fullPage: true });
  await page.getByRole('button', { name: 'Import & Export', exact: true }).click();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: 'test-results/tools-after-dark-mobile.png', fullPage: true });
  expect(errors).toEqual([]);
});

test('CSV review blocks invalid files and commits only a validated selection', async ({ page }) => {
  let previews = 0;
  let commits = 0;
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url());
    let data: unknown = [];
    if (url.pathname.endsWith('/import-csv/preview')) {
      previews += 1;
      data = { can_commit: previews > 1, total_rows: 2, valid_count: previews > 1 ? 2 : 1, accepted_rows: [2], errors: previews > 1 ? [] : ['Row 3: duplicate employee ID'] };
    } else if (url.pathname.endsWith('/import-csv')) {
      commits += 1;
      data = { success: true, imported_count: 2, message: 'Imported two test records.' };
    }
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify(data) });
  });
  await page.goto('/configure?tab=imports');
  await page.getByLabel('Choose CSV file').setInputFiles({ name: 'faculty.csv', mimeType: 'text/csv', buffer: Buffer.from('name,employee_id\nTest One,T1\nTest Two,T1') });
  await page.getByRole('button', { name: 'Preview import', exact: true }).click();
  await expect(page.getByText('Row 3: duplicate employee ID')).toBeVisible();
  await expect(page.getByRole('button', { name: /Import \d+ records?/, exact: true })).toBeDisabled();
  expect(commits).toBe(0);
  await page.getByLabel('Choose CSV file').setInputFiles({ name: 'faculty-corrected.csv', mimeType: 'text/csv', buffer: Buffer.from('name,employee_id\nTest One,T1\nTest Two,T2') });
  await page.getByRole('button', { name: 'Preview import', exact: true }).click();
  await expect(page.getByRole('button', { name: /Import \d+ records?/, exact: true })).toBeEnabled();
  await page.getByRole('button', { name: /Import \d+ records?/, exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Imported two test records.');
  expect(commits).toBe(1);
});
