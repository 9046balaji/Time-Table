import { defineConfig, devices } from '@playwright/test';

// Dedicated local-browser lane for API-intercepted journeys. It uses a private
// host port so it cannot attach to the running Docker/WhatsApp endpoints.
const baseURL = 'http://127.0.0.1:3137';

export default defineConfig({
  testDir: './e2e',
  testMatch: ['timetable-creation-mocked.spec.ts', 'onboarding-multi-college.spec.ts', 'analytics-observatory-mocked.spec.ts', 'import-calendar-warning.spec.ts'],
  fullyParallel: false,
  forbidOnly: true,
  reporter: 'line',
  use: {
    ...devices['Desktop Chrome'],
    channel: 'chrome',
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  webServer: {
    command: 'npm run dev -- --port 3137',
    url: baseURL,
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
