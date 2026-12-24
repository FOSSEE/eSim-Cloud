const { defineConfig } = require('@playwright/test')

// Opt-in groups. run.sh sets these from --slow, --chaos and --all.
const excluded = []
if (!process.env.E2E_SLOW) excluded.push('@slow')
if (!process.env.E2E_CHAOS) excluded.push('@chaos')

module.exports = defineConfig({
  testDir: './tests',
  outputDir: './test-results',
  // The dev stack has one worker container that runs two jobs at a time, and
  // some tests fill it on purpose. Tests in parallel would starve each other.
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 90 * 1000,
  expect: { timeout: 20 * 1000 },
  forbidOnly: !!process.env.CI,
  grepInvert: excluded.length ? new RegExp(excluded.join('|')) : undefined,
  reporter: [['list'], ['json', { outputFile: 'test-results/results.json' }]],
  use: {
    baseURL: process.env.E2E_URL || 'http://localhost:8390',
    browserName: 'chromium',
    headless: true,
    viewport: { width: 1500, height: 850 },
    actionTimeout: 15 * 1000,
    navigationTimeout: 45 * 1000,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure'
  }
})
