import { expect, test, type Page } from '@playwright/test';

const ROUTES: ReadonlyArray<{ path: string; expectedPathname?: string }> = [
  { path: '/' },
  { path: '/academic-policies' },
  { path: '/agent' },
  { path: '/ai-scheduler' },
  { path: '/analytics' },
  { path: '/analytics/reports' },
  { path: '/analytics/scenarios' },
  { path: '/configure' },
  { path: '/constraints' },
  { path: '/export' },
  { path: '/import' },
  { path: '/onboarding' },
  { path: '/schedule' },
  { path: '/settings' },
  { path: '/substitute', expectedPathname: '/agent' },
  { path: '/telemetry' },
];

const configuredBaseUrl = process.env.PLAYWRIGHT_BASE_URL?.trim();
const authUsername = process.env.PLAYWRIGHT_USERNAME || process.env.P10_USERNAME;
const authPassword = process.env.PLAYWRIGHT_PASSWORD || process.env.P10_PASSWORD;
const authToken = process.env.PLAYWRIGHT_AUTH_TOKEN;

function resolveUrl(baseUrl: string, routePath: string): string {
  return new URL(routePath, baseUrl.endsWith('/') ? baseUrl : `${baseUrl}/`).toString();
}

async function ensureAuthenticated(page: Page, baseUrl: string): Promise<void> {
  if (authToken) {
    await page.addInitScript((token: string) => {
      window.localStorage.setItem('token', token);
    }, authToken);
    return;
  }

  await page.goto(resolveUrl(baseUrl, '/'), { waitUntil: 'domcontentloaded' });
  const signInHeading = page.getByRole('heading', { name: 'Sign in to continue' });
  const needsLogin = await signInHeading.isVisible({ timeout: 5_000 }).catch(() => false);
  if (!needsLogin) return;

  if (!authUsername || !authPassword) {
    throw new Error(
      'Authenticated session required. Provide PLAYWRIGHT_AUTH_TOKEN or PLAYWRIGHT_USERNAME/PLAYWRIGHT_PASSWORD (or P10_USERNAME/P10_PASSWORD).',
    );
  }

  await page.getByLabel('Username or email').fill(authUsername);
  await page.getByLabel('Password').fill(authPassword);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(signInHeading).toBeHidden({ timeout: 20_000 });
}

test.skip(
  !configuredBaseUrl,
  'Multi-institution 16-route smoke spec requires PLAYWRIGHT_BASE_URL pointing to a disposable P10/staging URL.',
);

test('authenticated session renders all 16 routes without page errors or 5xx API responses', async ({ page }) => {
  test.setTimeout(180_000);

  const baseUrl = configuredBaseUrl!;
  const pageErrors: string[] = [];
  const api5xx: string[] = [];
  let currentRoute = '<auth>';

  page.on('pageerror', (error) => {
    pageErrors.push(`[${currentRoute}] ${error.message}`);
  });

  page.on('response', (response) => {
    const url = response.url();
    if (url.includes('/api/v1/') && response.status() >= 500) {
      let pathname = url;
      try {
        pathname = new URL(url).pathname;
      } catch {
        // Keep raw URL if unparseable
      }
      api5xx.push(`[${currentRoute}] HTTP ${response.status()} ${pathname}`);
    }
  });

  await ensureAuthenticated(page, baseUrl);

  for (const route of ROUTES) {
    currentRoute = route.path;
    await test.step(`Route ${route.path}`, async () => {
      const response = await page.goto(resolveUrl(baseUrl, route.path), {
        waitUntil: 'domcontentloaded',
        timeout: 30_000,
      });

      expect(response, `${route.path} should return a navigation response`).not.toBeNull();
      expect(response!.status(), `${route.path} document HTTP status`).toBeLessThan(500);
      expect(response!.status(), `${route.path} document HTTP status should not be 404`).not.toBe(404);

      if (route.expectedPathname) {
        const landed = new URL(page.url());
        expect(landed.pathname, `${route.path} redirect target`).toBe(route.expectedPathname);
      }

      // Allow initial client hydration/effects to settle briefly without hanging on polling routes.
      await page.waitForLoadState('networkidle', { timeout: 5_000 }).catch(() => undefined);

      const signInVisible = await page
        .getByRole('heading', { name: 'Sign in to continue' })
        .isVisible()
        .catch(() => false);
      expect(signInVisible, `${route.path} should remain authenticated`).toBe(false);

      const hasNextError = await page.locator('#__next_error__').count();
      expect(hasNextError, `${route.path} should not render Next.js error boundary`).toBe(0);

      const bodyText = await page.evaluate(() => document.body.innerText.trim());
      expect(bodyText.length, `${route.path} should render non-empty content`).toBeGreaterThan(0);
      expect(bodyText, `${route.path} should not display a client-side exception`).not.toContain(
        'Application error: a client-side exception has occurred',
      );
    });
  }

  expect(pageErrors, 'Expected zero uncaught page errors across all 16 routes').toEqual([]);
  expect(api5xx, 'Expected zero 5xx API responses across all 16 routes').toEqual([]);
});
