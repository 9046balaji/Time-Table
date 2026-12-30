import { expect, test, type Page } from '@playwright/test';

const baseUrl = process.env.PLAYWRIGHT_BASE_URL?.trim();
const facultyToken = process.env.PLAYWRIGHT_TOKEN_FAC_A?.trim();
const rmToken = process.env.PLAYWRIGHT_TOKEN_RM1?.trim();
const adminToken = process.env.PLAYWRIGHT_TOKEN_A?.trim();
const rmEmail = process.env.PLAYWRIGHT_RM1_EMAIL?.trim() || 'rm1@alpha.local';
const ownedRoomCode = process.env.PLAYWRIGHT_OWNED_ROOM_CODE?.trim() || 'A-101';
const unownedRoomId = process.env.PLAYWRIGHT_UNOWNED_ROOM_ID?.trim() || '2';

function url(path: string): string {
  return new URL(path, baseUrl!.endsWith('/') ? baseUrl! : `${baseUrl!}/`).toString();
}

async function loginWithToken(page: Page, token: string): Promise<void> {
  await page.goto(url('/'), { waitUntil: 'domcontentloaded', timeout: 30_000 });
  await page.evaluate((t) => {
    window.localStorage.clear();
    window.localStorage.setItem('token', t);
    window.sessionStorage.clear();
  }, token);
}

test('role-specific /self-service full interactive UI lifecycle (Faculty, Resource Manager, Admin)', async ({ page, request }) => {
  test.skip(!baseUrl || !facultyToken || !rmToken || !adminToken, 'Requires isolated self-service role tokens');
  test.setTimeout(180_000);

  // 1. ADMIN assigns room ownership in UI (ensures A-101 is owned by rm1@alpha.local)
  await loginWithToken(page, adminToken!);
  await page.goto(url('/self-service'), { waitUntil: 'domcontentloaded', timeout: 30_000 });
  await expect(page.getByRole('heading', { name: /Self-Service & Approval Lifecycle/i })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole('tab', { name: /Approval Queue/i })).toBeVisible();
  await expect(page.getByText(/Institution Self-Service Audit History/i)).toBeVisible();
  const roomSelect = page.locator('form select').first();
  await expect(roomSelect).toBeVisible({ timeout: 15_000 });
  await expect(roomSelect.locator('option', { hasText: ownedRoomCode })).toBeAttached({ timeout: 15_000 });
  await roomSelect.selectOption({ label: ownedRoomCode });
  await page.locator('form input[type="email"]').first().fill(rmEmail);
  await page.getByRole('button', { name: /Assign Owner/i }).click();
  await expect(page.getByRole('status')).toContainText(/Resource manager assigned/i, { timeout: 15_000 });

  // 2. FACULTY full UI lifecycle: edit draft -> Save Draft -> Submit -> Confirm & Lock -> verify locked -> Request Unlock
  await loginWithToken(page, facultyToken!);
  await page.goto(url('/self-service'), { waitUntil: 'domcontentloaded', timeout: 30_000 });
  await expect(page.getByRole('tab', { name: /My Faculty Profile/i })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole('tab', { name: /Approval Queue/i })).toHaveCount(0);
  await expect(page.getByRole('tab', { name: /My Managed Rooms/i })).toHaveCount(0);

  const weeklyInput = page.getByLabel(/Max Hours \/ Week/i);
  await expect(weeklyInput).toBeVisible({ timeout: 15_000 });

  // If faculty starts locked from an earlier test step, unlock via admin API first so UI exercises full flow cleanly
  if (await weeklyInput.isDisabled()) {
    const reqRes = await request.post(url('/api/v1/self-service/faculty/me/request-unlock'), {
      headers: { Authorization: `Bearer ${facultyToken}` },
      data: { reason: 'Reset for interactive UI test' },
    });
    if (reqRes.status() === 200) {
      const subId = (await reqRes.json()).submission.id;
      await request.post(url(`/api/v1/self-service/admin/submissions/${subId}/review`), {
        headers: { Authorization: `Bearer ${adminToken}` },
        data: { decision: 'APPROVE_UNLOCK', note: 'UI reset' },
      });
    } else if (reqRes.status() === 409) {
      const listRes = await request.get(url('/api/v1/self-service/admin/submissions?entity_type=FACULTY'), {
        headers: { Authorization: `Bearer ${adminToken}` },
      });
      const rows = await listRes.json();
      if (rows[0]?.status === 'UNLOCK_REQUESTED') {
        await request.post(url(`/api/v1/self-service/admin/submissions/${rows[0].id}/review`), {
          headers: { Authorization: `Bearer ${adminToken}` },
          data: { decision: 'APPROVE_UNLOCK', note: 'UI reset' },
        });
      }
    }
    await page.reload({ waitUntil: 'domcontentloaded' });
    await expect(weeklyInput).toBeEnabled({ timeout: 15_000 });
  }

  await weeklyInput.fill('17');
  await page.getByRole('button', { name: /^Save Draft$/i }).click();
  await expect(page.getByRole('status')).toContainText(/Draft saved/i, { timeout: 15_000 });

  await page.getByRole('button', { name: /^Submit$/i }).click();
  await expect(page.getByRole('status')).toContainText(/Submitted/i, { timeout: 15_000 });
  await expect(page.getByText('SUBMITTED').first()).toBeVisible({ timeout: 10_000 });

  await page.getByRole('button', { name: /Confirm & Lock/i }).click();
  await expect(page.getByRole('status')).toContainText(/Confirmed and locked/i, { timeout: 15_000 });
  await expect(weeklyInput).toBeDisabled({ timeout: 10_000 });

  // API refusal while locked
  const lockedEdit = await request.put(url('/api/v1/self-service/faculty/me'), {
    headers: { Authorization: `Bearer ${facultyToken}` },
    data: { max_hours_per_week: 12 },
  });
  expect(lockedEdit.status(), 'Editing locked faculty profile must return 409').toBe(409);

  // Request Unlock in UI
  await page.getByLabel(/Request Unlock Reason/i).fill('UI unlock test - committee duty');
  await page.getByRole('button', { name: /Request Unlock/i }).click();
  await expect(page.getByRole('status')).toContainText(/Unlock requested/i, { timeout: 15_000 });
  await expect(page.getByText('UNLOCK_REQUESTED').first()).toBeVisible({ timeout: 10_000 });

  // 3. ADMIN rejects unlock in UI -> verifies faculty stays LOCKED
  await loginWithToken(page, adminToken!);
  await page.goto(url('/self-service'), { waitUntil: 'domcontentloaded', timeout: 30_000 });
  const unlockRow = page.locator('tr', { hasText: 'UNLOCK_REQUESTED' }).filter({ hasText: 'FACULTY' }).first();
  await expect(unlockRow).toBeVisible({ timeout: 15_000 });
  await unlockRow.getByRole('button', { name: /^Reject$/i }).click();
  await expect(page.getByRole('status')).toContainText(/REJECT_UNLOCK/i, { timeout: 15_000 });

  // 4. FACULTY requests unlock again -> ADMIN approves in UI -> FACULTY input re-enabled
  await loginWithToken(page, facultyToken!);
  await page.goto(url('/self-service'), { waitUntil: 'domcontentloaded', timeout: 30_000 });
  await expect(weeklyInput).toBeDisabled({ timeout: 15_000 });
  await page.getByLabel(/Request Unlock Reason/i).fill('UI unlock test - dean approved');
  await page.getByRole('button', { name: /Request Unlock/i }).click();
  await expect(page.getByRole('status')).toContainText(/Unlock requested/i, { timeout: 15_000 });

  await loginWithToken(page, adminToken!);
  await page.goto(url('/self-service'), { waitUntil: 'domcontentloaded', timeout: 30_000 });
  const unlockRow2 = page.locator('tr', { hasText: 'UNLOCK_REQUESTED' }).filter({ hasText: 'FACULTY' }).first();
  await expect(unlockRow2).toBeVisible({ timeout: 15_000 });
  await unlockRow2.getByRole('button', { name: /^Approve$/i }).click();
  await expect(page.getByRole('status')).toContainText(/APPROVE_UNLOCK/i, { timeout: 15_000 });

  await loginWithToken(page, facultyToken!);
  await page.goto(url('/self-service'), { waitUntil: 'domcontentloaded', timeout: 30_000 });
  await expect(weeklyInput).toBeEnabled({ timeout: 15_000 });

  // 5. RESOURCE_MANAGER UI flow: sees owned room, confirms & locks if unlocked, foreign room edit refused (403)
  await loginWithToken(page, rmToken!);
  await page.goto(url('/self-service'), { waitUntil: 'domcontentloaded', timeout: 30_000 });
  await expect(page.getByRole('tab', { name: /My Managed Rooms/i })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole('tab', { name: /Approval Queue/i })).toHaveCount(0);
  const ownedCard = page.locator('article', { hasText: ownedRoomCode }).first();
  await expect(ownedCard).toBeVisible({ timeout: 15_000 });
  const confirmRoomBtn = ownedCard.getByRole('button', { name: /Confirm & Lock/i });
  if (await confirmRoomBtn.isVisible().catch(() => false)) {
    await confirmRoomBtn.click();
    await expect(ownedCard.getByText('LOCKED')).toBeVisible({ timeout: 15_000 });
  } else {
    await expect(ownedCard.getByText(/LOCKED|UNLOCK_REQUESTED/)).toBeVisible({ timeout: 10_000 });
  }
  const foreignEdit = await request.put(url(`/api/v1/rooms/${unownedRoomId}`), {
    headers: { Authorization: `Bearer ${rmToken}` },
    data: { capacity: 99 },
  });
  expect([403, 404], 'Resource manager modifying unowned room must be denied').toContain(foreignEdit.status());
});
