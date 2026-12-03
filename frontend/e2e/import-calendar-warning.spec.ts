import { test, expect } from '@playwright/test';

test.describe('Import calendar warning & column mapper', () => {
  test('renders NOT_IMPORTED calendar warning distinctly from VALID clash status and opens column mapper', async ({ page }) => {
    await page.addInitScript(() => {
      window.localStorage.setItem('auth_token', 'mock-jwt-token');
      window.localStorage.setItem('user_role', 'ADMIN');
      window.localStorage.setItem('institution_id', '1');
    });

    await page.route('**/api/v1/auth/login', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          access_token: 'mock-jwt-token',
          token_type: 'bearer',
          user: { sub: 'admin@vfstr.ac.in', role: 'ADMIN', institution_id: 1 },
        }),
      });
    });

    await page.route('**/api/v1/auth/me', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ sub: 'admin@vfstr.ac.in', role: 'ADMIN', institution_id: 1 }),
      });
    });

    await page.route('**/api/v1/import/excel**', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          filename: 'mock_timetable.xlsx',
          total_sections: 1,
          total_slots: 2,
          total_faculty: 1,
          total_rooms: 1,
          total_subjects: 1,
          faculty_mappings: 1,
          import_fidelity: {
            status: 'LEGACY_DISPLAY_ONLY',
            roundtrip_metadata_present: false,
            warnings: ['Legacy workbook without hidden session metadata.'],
          },
          calendar_configuration: {
            status: 'NOT_IMPORTED',
            warnings: ['Break and lunch headers are not imported as year/shift period-calendar configuration.'],
          },
          hard_violations: 0,
          room_clashes: 0,
          physical_room_clashes: 0,
          joint_section_slots: 0,
          faculty_clashes: 0,
          status: 'VALID',
          clash_details: [],
          sections_report: [],
          faculty_report: [],
          rooms_report: [],
          subjects_report: [],
        }),
      });
    });

    await page.goto('/import');

    const signInHeading = page.getByRole('heading', { name: 'Sign in to continue' });
    if (await signInHeading.isVisible().catch(() => false)) {
      await page.getByLabel(/Email/i).fill('admin@vfstr.ac.in');
      await page.getByLabel(/Password/i).fill('Password123!');
      await page.getByRole('button', { name: /Sign in/i }).click();
    }

    // Open Custom Spreadsheet Column Mapper
    await page.getByRole('button', { name: 'Open Column Mapper' }).click();
    await expect(page.getByText('All required fields mapped')).toBeVisible();

    // Upload a dummy .xlsx file to trigger the mocked import response
    const fileInput = page.getByLabel('Upload Excel Timetable File');
    await fileInput.setInputFiles({
      name: 'mock_timetable.xlsx',
      mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      buffer: Buffer.from('PK\x03\x04mock'),
    });

    await expect(page.getByText('Break & Period Calendar Not Imported')).toBeVisible();
    await expect(page.getByText('NOT_IMPORTED', { exact: true })).toBeVisible();
    await expect(page.getByRole('link', { name: /Configure Year & Shift Calendars/i })).toHaveAttribute(
      'href',
      '/configure?tab=institution'
    );
  });
});
