import { defineConfig } from '@playwright/test'

const WEB = 'http://localhost:5174'
const BACKEND = 'http://127.0.0.1:8010'

const windows = process.platform === 'win32'
const python = windows ? '.venv\\Scripts\\python' : '.venv/bin/python'

/**
 * Starts its own frontend and backend, on other ports than the ones for
 * development. So the test can never reach the real Gemini or your data.
 */
export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  forbidOnly: !!process.env.CI,
  use: {
    baseURL: WEB,
    // Edge is part of Windows. Elsewhere: npx playwright install chromium
    channel: windows ? 'msedge' : undefined,
    screenshot: 'only-on-failure',
  },
  webServer: [
    {
      command: `${python} -m tests.e2e_server`,
      cwd: '../backend',
      url: `${BACKEND}/api/health`,
      env: { ALLOWED_ORIGINS: WEB },
    },
    {
      command: 'npm run dev -- --port 5174',
      url: WEB,
      env: { BACKEND_URL: BACKEND },
    },
  ],
})
