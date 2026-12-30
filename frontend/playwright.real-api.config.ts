import { defineConfig, devices } from '@playwright/test';

const frontendPort = process.env.P10_FRONTEND_PORT || '3138';
const baseURL = `http://127.0.0.1:${frontendPort}`;
const apiBaseURL = process.env.P10_API_BASE_URL;
const artifactDir = process.env.P10_PLAYWRIGHT_ARTIFACT_DIR;

export default defineConfig({
  timeout: 900_000,
  testDir: './e2e',
  testMatch: 'timetable-creation-real-api.spec.ts',
  fullyParallel: false,
  forbidOnly: true,
  reporter: 'line',
  ...(artifactDir ? { outputDir: artifactDir } : {}),
  use: {
    ...devices['Desktop Chrome'],
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  webServer: {
    command: `npm run dev -- --port ${frontendPort}`,
    url: baseURL,
    reuseExistingServer: process.env.P10_KEEP_RUNTIME === '1',
    timeout: 120_000,
    // Keep the application API origin explicit for the real test. There is no
    // production URL fallback; the spec refuses to run without P10 opt-in and
    // a disposable loopback API target.
    env: apiBaseURL ? { ...process.env, NEXT_PUBLIC_API_URL: apiBaseURL } : process.env,
  },
});
