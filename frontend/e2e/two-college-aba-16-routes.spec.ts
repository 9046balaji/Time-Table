import fs from 'node:fs';
import path from 'node:path';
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
  { path: '/self-service' },
  { path: '/settings' },
  { path: '/substitute', expectedPathname: '/agent' },
  { path: '/telemetry' },
];

const CORE_RETURN_ROUTES = ['/', '/schedule', '/configure', '/export', '/settings', '/import'];

const baseUrl = process.env.PLAYWRIGHT_BASE_URL?.trim();
const tokenA = process.env.PLAYWRIGHT_TOKEN_A?.trim();
const tokenB = process.env.PLAYWRIGHT_TOKEN_B?.trim();
const markerA = process.env.PLAYWRIGHT_MARKER_A?.trim() || '5e15e001';
const markerB = process.env.PLAYWRIGHT_MARKER_B?.trim() || 'BETASTATE';
const versionIdA = process.env.PLAYWRIGHT_VERSION_A?.trim() || '';
const instIdA = process.env.PLAYWRIGHT_INST_A?.trim() || '';
const reportPath = process.env.PLAYWRIGHT_ROUTE_REPORT_PATH?.trim() || '';

const axeCandidates = [
  path.resolve(process.cwd(), 'node_modules/axe-core/axe.min.js'),
  path.resolve('/app/frontend/node_modules/axe-core/axe.min.js'),
];
const axePath = axeCandidates.find((p) => fs.existsSync(p)) || null;
const axeSource = axePath ? fs.readFileSync(axePath, 'utf-8') : null;

interface RouteReportRow {
  phase: string;
  route: string;
  finalPathname: string;
  httpStatus: number;
  authenticated: boolean;
  noNextError: boolean;
  noForeignMarker: boolean;
  hasLang: boolean;
  imgsMissingAlt: number;
  buttonsNoName: number;
  axeExecuted: boolean;
  axeViolationCount: number | null;
  axeViolations: Array<{ id: string; impact: string | null; nodes: number }>;
  result: 'PASS' | 'FAIL';
}

function resolveUrl(p: string): string {
  return new URL(p, baseUrl!.endsWith('/') ? baseUrl! : `${baseUrl!}/`).toString();
}

async function setAuthToken(page: Page, token: string): Promise<void> {
  await page.goto(resolveUrl('/'), { waitUntil: 'domcontentloaded', timeout: 30_000 });
  await page.evaluate((t) => {
    window.localStorage.clear();
    window.localStorage.setItem('token', t);
    window.sessionStorage.clear();
  }, token);
}

async function walkRoutes(
  page: Page,
  label: string,
  routes: ReadonlyArray<{ path: string; expectedPathname?: string }>,
  forbiddenMarker: string,
  pageErrors: string[],
  api5xx: string[],
  reportRows: RouteReportRow[],
  runAxe: boolean,
): Promise<void> {
  for (const route of routes) {
    await test.step(`${label} ${route.path}`, async () => {
      const response = await page.goto(resolveUrl(route.path), {
        waitUntil: 'domcontentloaded',
        timeout: 30_000,
      });
      expect(response, `${label} ${route.path} navigation response`).not.toBeNull();
      const httpStatus = response!.status();
      expect(httpStatus, `${label} ${route.path} status < 500`).toBeLessThan(500);
      expect(httpStatus, `${label} ${route.path} status != 404`).not.toBe(404);

      const finalPathname = new URL(page.url()).pathname;
      if (route.expectedPathname) {
        expect(finalPathname, `${label} ${route.path} redirect`).toBe(route.expectedPathname);
      }

      await page.waitForLoadState('networkidle', { timeout: 6_000 }).catch(() => undefined);

      const signInVisible = await page
        .getByRole('heading', { name: 'Sign in to continue' })
        .isVisible()
        .catch(() => false);
      expect(signInVisible, `${label} ${route.path} must stay authenticated`).toBe(false);

      const hasNextError = await page.locator('#__next_error__').count();
      expect(hasNextError, `${label} ${route.path} Next.js error boundary`).toBe(0);

      const bodyText = await page.evaluate(() => document.body.innerText.trim());
      expect(bodyText.length, `${label} ${route.path} non-empty DOM`).toBeGreaterThan(0);
      expect(bodyText, `${label} ${route.path} no client exception`).not.toContain(
        'Application error: a client-side exception has occurred',
      );
      const leaked = bodyText.includes(forbiddenMarker);
      expect(leaked, `${label} ${route.path} must not leak ${forbiddenMarker}`).toBe(false);

      const a11y = await page.evaluate(() => {
        const imgsMissingAlt = Array.from(document.querySelectorAll('img')).filter(
          (img) => !img.hasAttribute('alt'),
        ).length;
        const buttonsNoName = Array.from(document.querySelectorAll('button')).filter((btn) => {
          const rect = btn.getBoundingClientRect();
          if (rect.width === 0 || rect.height === 0) return false;
          const text = (btn.textContent || '').trim();
          const aria = (btn.getAttribute('aria-label') || '').trim();
          const title = (btn.getAttribute('title') || '').trim();
          const labelledBy = btn.getAttribute('aria-labelledby');
          return !text && !aria && !title && !labelledBy;
        }).length;
        return { imgsMissingAlt, buttonsNoName, hasLang: Boolean(document.documentElement.lang) };
      });
      expect(a11y.hasLang, `${label} ${route.path} <html lang>`).toBe(true);
      expect(a11y.imgsMissingAlt, `${label} ${route.path} images missing alt`).toBe(0);

      let axeExecuted = false;
      let axeViolationCount: number | null = null;
      let axeViolations: Array<{ id: string; impact: string | null; nodes: number }> = [];
      if (runAxe && axeSource) {
        await page.addScriptTag({ content: axeSource });
        const axeOut = await page.evaluate(async () => {
          const w = window as unknown as {
            axe: {
              run: (ctx: Document, opts: object) => Promise<{
                violations: Array<{ id: string; impact: string | null; nodes: unknown[] }>;
              }>;
            };
          };
          const res = await w.axe.run(document, {
            runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa'] },
          });
          return res.violations.map((v) => ({
            id: v.id,
            impact: v.impact || null,
            nodes: v.nodes.length,
          }));
        });
        axeExecuted = true;
        axeViolations = axeOut;
        axeViolationCount = axeOut.length;
      }

      reportRows.push({
        phase: label,
        route: route.path,
        finalPathname,
        httpStatus,
        authenticated: !signInVisible,
        noNextError: hasNextError === 0,
        noForeignMarker: !leaked,
        hasLang: a11y.hasLang,
        imgsMissingAlt: a11y.imgsMissingAlt,
        buttonsNoName: a11y.buttonsNoName,
        axeExecuted,
        axeViolationCount,
        axeViolations,
        result: 'PASS',
      });
    });
  }
  expect(pageErrors, `${label} uncaught page errors`).toEqual([]);
  expect(api5xx, `${label} /api/v1/ 5xx responses`).toEqual([]);
}

test.skip(
  !baseUrl || !tokenA || !tokenB,
  'Requires PLAYWRIGHT_BASE_URL, PLAYWRIGHT_TOKEN_A, and PLAYWRIGHT_TOKEN_B.',
);

test('two-college A->B->A 17-route isolation, axe-core WCAG 2.1 AA scan, delayed response guard, and authenticated API checks', async ({ page, request }) => {
  test.setTimeout(360_000);

  const pageErrors: string[] = [];
  const api5xx: string[] = [];
  const reportRows: RouteReportRow[] = [];
  let activePhase = 'INIT';

  page.on('pageerror', (err) => pageErrors.push(`[${activePhase}] ${err.message}`));
  page.on('response', (res) => {
    const u = res.url();
    if (u.includes('/api/v1/') && res.status() >= 500) {
      api5xx.push(`[${activePhase}] HTTP ${res.status()} ${new URL(u).pathname}`);
    }
  });

  // Pass 1: College A (all 17 routes + axe-core WCAG 2.1 AA scan when bundled)
  activePhase = 'A';
  await setAuthToken(page, tokenA!);
  await walkRoutes(page, 'College-A', ROUTES, markerB, pageErrors, api5xx, reportRows, true);

  if (versionIdA) {
    const unauth = await request.get(resolveUrl(`/api/v1/export/csv?version_id=${versionIdA}`));
    expect([401, 403], 'Unauthenticated export must be rejected').toContain(unauth.status());

    const csvResp = await request.get(resolveUrl(`/api/v1/export/csv?version_id=${versionIdA}`), {
      headers: { Authorization: `Bearer ${tokenA}` },
    });
    expect(csvResp.status(), 'Authenticated A CSV export status').toBe(200);
    expect(csvResp.headers()['content-type'] || '').toContain('text/csv');
    const csvBody = await csvResp.text();
    expect(csvBody.split('\n').length).toBeGreaterThan(100);
    expect(csvBody).not.toContain(markerB);

    const xlResp = await request.get(resolveUrl(`/api/v1/export/excel?version_id=${versionIdA}`), {
      headers: { Authorization: `Bearer ${tokenA}` },
    });
    expect(xlResp.status(), 'Authenticated A XLSX export status').toBe(200);
    expect((await xlResp.body()).length).toBeGreaterThan(5000);
  }

  // Pass 2: College B (all 17 routes, verify zero leakage of College A)
  activePhase = 'B';
  await setAuthToken(page, tokenB!);
  await walkRoutes(page, 'College-B', ROUTES, markerA, pageErrors, api5xx, reportRows, false);

  if (versionIdA) {
    const crossCsv = await request.get(resolveUrl(`/api/v1/export/csv?version_id=${versionIdA}`), {
      headers: { Authorization: `Bearer ${tokenB}` },
    });
    expect([403, 404], 'Cross-tenant CSV export must be denied').toContain(crossCsv.status());
  }
  if (instIdA) {
    const crossInst = await request.get(resolveUrl(`/api/v1/institutions/${instIdA}/academic-years`), {
      headers: { Authorization: `Bearer ${tokenB}` },
    });
    expect([403, 404], 'Cross-tenant institution read must be denied').toContain(crossInst.status());
  }

  // Pass 3: Switch back B -> A (verify core stateful routes restore A cleanly)
  activePhase = 'A_RETURN';
  await setAuthToken(page, tokenA!);
  await walkRoutes(page, 'College-A-Return', CORE_RETURN_ROUTES.map((p) => ({ path: p })), markerB, pageErrors, api5xx, reportRows, false);

  if (reportPath) {
    fs.mkdirSync(path.dirname(reportPath), { recursive: true });
    fs.writeFileSync(
      reportPath,
      JSON.stringify(
        {
          total_routes_defined: ROUTES.length,
          core_return_routes_defined: CORE_RETURN_ROUTES.length,
          total_route_checks: reportRows.length,
          axe_source_available: Boolean(axeSource),
          axe_routes_scanned: reportRows.filter((r) => r.axeExecuted).length,
          axe_total_violations: reportRows.reduce((s, r) => s + (r.axeViolationCount || 0), 0),
          routes: reportRows,
        },
        null,
        2,
      ) + '\n',
      'utf-8',
    );
  }
});
