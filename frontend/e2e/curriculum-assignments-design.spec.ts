import { test, expect, Page } from '@playwright/test';
import type { SectionSubjectAssignment, SectionSubjectMapRequest } from '../src/lib/types';

async function checkContrast(page: Page) {
  const failures = await page.evaluate(() => {
    const rgb = (value: string) => (value.match(/[\d.]+/g) || []).map(Number);
    const luminance = (values: number[]) => values.slice(0, 3).map((value) => { const c = value / 255; return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4; }).reduce((sum, channel, index) => sum + channel * [.2126, .7152, .0722][index], 0);
    return Array.from(document.querySelectorAll('.ca-workspace .it-description, .ca-workspace .it-record-meta, .ca-workspace .ca-course-code, .ca-workspace .ca-team, .ca-workspace .it-button-primary:not(:disabled)')).filter((element) => element.getBoundingClientRect().height > 0).flatMap((element) => {
      let parent: Element | null = element;
      let background = [255, 255, 255];
      while (parent) { const color = rgb(getComputedStyle(parent).backgroundColor); if (color.length === 3 || color[3] === 1) { background = color; break; } parent = parent.parentElement; }
      const a = luminance(rgb(getComputedStyle(element).color)), b = luminance(background);
      const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
      return ratio < 4.5 ? [{ text: element.textContent?.slice(0, 50), ratio }] : [];
    });
  });
  expect(failures, 'Operational text contrast below 4.5:1').toEqual([]);
}

test('assignment layout and editor on live data at desktop, tablet and mobile widths', async ({ page }) => {
  test.skip(!process.env.ASSIGNMENTS_LIVE_CHECK, 'Read-only live assignment review');
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('response', (response) => { if (response.url().includes('/api/v1/configure/') && response.status() >= 500) errors.push(`${response.status()} ${response.url()}`); });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/configure?tab=assignments');
  const workspace = page.locator('.ca-workspace');
  await expect(page.getByRole('button', { name: /^Edit .+ assignment$/ }).first()).toBeVisible();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.evaluate(() => scrollTo(0, 0));
  await page.screenshot({ path: 'test-results/assignments-after-desktop.png', fullPage: true, animations: 'disabled' });
  await checkContrast(page);
  await page.getByRole('button', { name: /^Edit .+ assignment$/ }).first().click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  const lecture = dialog.getByLabel(/lecture slots$/);
  const original = Number(await lecture.inputValue());
  await lecture.fill(String(original + 1));
  await expect(lecture).toBeFocused();
  page.once('dialog', (confirmation) => confirmation.dismiss());
  await page.keyboard.press('Escape');
  await expect(dialog).toBeVisible();
  await dialog.screenshot({ path: 'test-results/assignments-editor-after-desktop.png' });
  page.once('dialog', (confirmation) => confirmation.accept());
  await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  await expect(page.getByRole('button', { name: /^Edit .+ assignment$/ }).first()).toBeFocused();
  await page.getByText('Faculty workload review', { exact: true }).click();
  await page.getByRole('combobox', { name: 'Review scope', exact: true }).selectOption('all');
  await page.getByText('Faculty workload review', { exact: true }).click();
  await page.getByLabel('Filter assigned courses').selectOption('lab');
  for (const width of [768, 390]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    await page.evaluate(() => scrollTo(0, 0));
    if (width === 390) await page.screenshot({ path: 'test-results/assignments-after-mobile.png', fullPage: true, animations: 'disabled' });
    await page.getByRole('button', { name: /^Edit .+ assignment$/ }).first().click();
    const bounds = await dialog.boundingBox();
    expect(bounds?.width).toBeLessThanOrEqual(width);
    if (await dialog.locator('.ca-lab-settings').count()) await dialog.locator('.ca-lab-settings > summary').click();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    const saveBounds = await dialog.getByRole('button', { name: 'Save assignment', exact: true }).boundingBox();
    expect((saveBounds?.y || 0) + (saveBounds?.height || 0)).toBeLessThanOrEqual(900);
    if (width === 390) await dialog.screenshot({ path: 'test-results/assignments-editor-after-mobile.png' });
    await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.evaluate(() => { document.documentElement.classList.add('dark'); document.documentElement.setAttribute('data-theme', 'dark'); });
  await page.evaluate(() => scrollTo(0, 0));
  await page.screenshot({ path: 'test-results/assignments-after-dark.png', fullPage: true, animations: 'disabled' });
  await checkContrast(page);
  await page.getByRole('button', { name: 'Add course', exact: true }).click();
  await dialog.screenshot({ path: 'test-results/assignments-add-after-dark.png' });
  await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  expect(errors).toEqual([]);
});

async function mockCurriculum(page: Page) {
  const faculty = [12, 13, 14, 99].map((id) => ({ id, name: id === 99 ? 'Prof. Other' : `Instructor ${id}`, designation: 'Professor', max_hours_per_week: 12, max_daily_classes: 5 }));
  const courses = [{ id: 21, code: 'CS101', full_name: 'Computing foundations', lecture_hours: 3, tutorial_hours: 0, lab_hours: 2, slot_type: 'L' }, { id: 22, code: 'CS102', full_name: 'Systems foundations', lecture_hours: 2, tutorial_hours: 0, lab_hours: 0, slot_type: 'L' }];
  const sections = [7, 8].map((id) => ({ id, name: `II TEST-${id}`, branch_id: 1, year_level: 2, academic_year_id: 1, strength: 30 }));
  const records: SectionSubjectAssignment[] = [{ id: 1, section_id: 7, section_name: 'II TEST-7', subject_id: 21, subject_code: 'CS101', subject_name: 'Computing foundations', lecture_slots_needed: 3, tutorial_slots_needed: 0, lab_slots_needed: 2, lecture_faculty_id: 12, tutorial_faculty_id: null, lab_lead_faculty_id: 13, lab_co_faculty_ids: [14], lab_consecutive_override: 2, total_slots: 5, updated_at: '2026-11-05T09:00:00Z' }];
  const requests: SectionSubjectMapRequest[] = [];
  let failExisting = true;
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url());
    const resource = url.pathname.split('/').pop() || '';
    let data: unknown = [];
    if (resource === 'assignments' && route.request().method() === 'POST') {
      const payload = route.request().postDataJSON() as SectionSubjectMapRequest;
      requests.push(payload);
      if (payload.subject_id === 21 && failExisting) { failExisting = false; await route.fulfill({ status: 503, json: { detail: 'Assignment could not be saved. Try again.' } }); return; }
      const existing = records.find((row) => row.subject_id === payload.subject_id && row.section_id === payload.section_id);
      const course = courses.find((row) => row.id === payload.subject_id)!;
      const row = { ...records[0], ...payload, id: existing?.id || 2, subject_code: course.code, subject_name: course.full_name, lab_co_faculty_ids: payload.lab_co_faculty_ids || [], lab_consecutive_override: payload.lab_consecutive_override ?? 2, updated_at: '2026-11-05T10:00:00Z' };
      if (existing) Object.assign(existing, row); else records.push(row);
      data = row;
    } else if (resource === 'assignments') data = url.searchParams.has('section_id') ? records.filter((row) => row.section_id === Number(url.searchParams.get('section_id'))) : [...records, { ...records[0], id: 9, section_id: 8, lecture_faculty_id: 99, lecture_slots_needed: 30, lab_slots_needed: 0 }];
    else if (resource === 'faculty') data = faculty;
    else if (resource === 'subjects') data = courses;
    else if (resource === 'sections') data = sections;
    else if (resource === 'branches') data = [{ id: 1, code: 'TEST', name: 'Test branch', dept_id: 1 }];
    else if (resource === 'academic-years') data = [{ id: 1, year: 2026, semester: 1 }];
    await route.fulfill({ contentType: 'application/json', body: JSON.stringify(data) });
  });
  return requests;
}

test('failed edits retain demand and lab team before a successful readback', async ({ page }) => {
  const requests = await mockCurriculum(page);
  await page.goto('/configure?tab=assignments');
  await page.getByRole('button', { name: 'Edit CS101 assignment' }).click();
  await page.getByLabel('CS101 lecture slots').fill('4');
  await page.getByRole('button', { name: 'Save assignment', exact: true }).click();
  await expect(page.getByRole('dialog').getByRole('alert')).toHaveText('Assignment could not be saved. Try again.');
  await expect(page.getByRole('dialog').getByRole('alert')).toBeFocused();
  await expect(page.getByLabel('CS101 lecture slots')).toHaveValue('4');
  await page.getByRole('button', { name: 'Save assignment', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(requests[1]).toMatchObject({ lecture_slots_needed: 4, lab_consecutive_override: 2, lab_co_faculty_ids: [14] });
  await expect(page.locator('.ca-table')).toContainText('6 slots / week');
});

test('adding a course uses catalogue demand and exposes instructor filtering', async ({ page }) => {
  const requests = await mockCurriculum(page);
  await page.goto('/configure?tab=assignments');
  await page.getByRole('button', { name: 'Add course', exact: true }).click();
  await page.getByLabel('Search courses', { exact: true }).fill('CS102');
  await page.getByRole('combobox', { name: 'Course', exact: true }).selectOption('22');
  await expect(page.getByLabel('Lecture slots', { exact: true })).toHaveValue('2');
  await page.getByLabel('Lecture faculty for new course', { exact: true }).selectOption('12');
  await page.getByRole('button', { name: 'Add course to section', exact: true }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(requests[0]).toMatchObject({ section_id: 7, subject_id: 22, lecture_slots_needed: 2, lecture_faculty_id: 12 });
  await expect(page.locator('.ca-table')).toContainText('Systems foundations');
  await page.getByLabel('Filter assigned courses').selectOption('lab');
  await expect(page.locator('.ca-table')).not.toContainText('Systems foundations');
  await page.getByText('Faculty workload review', { exact: true }).click();
  await page.getByRole('combobox', { name: 'Review scope', exact: true }).selectOption('all');
  await expect(page.locator('.ca-workload-list')).toContainText('Prof. Other');
});
