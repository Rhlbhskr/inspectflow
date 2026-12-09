import { defineConfig } from '@playwright/test'

const external = process.env.INSPECTFLOW_BASE_URL
const configuredApi = process.env.INSPECTFLOW_TEST_API
const api = configuredApi ?? 'http://127.0.0.1:8010'
export default defineConfig({
  testDir: './tests/e2e',
  timeout: 75_000,
  workers: 1,
  use: {
    baseURL: external ?? 'http://127.0.0.1:4173',
    trace: 'retain-on-failure',
    launchOptions: process.env.INSPECTFLOW_CHROMIUM ? { executablePath: process.env.INSPECTFLOW_CHROMIUM } : {},
  },
  webServer: external ? undefined : [
    ...(configuredApi ? [] : [{
      command: 'python -m uvicorn app.main:app --host 127.0.0.1 --port 8010',
      url: api + '/api/status',
      env: { INSPECTFLOW_DATA_DIR: 'outputs/playwright-' + process.pid, INSPECTFLOW_OCR_ENGINE: process.env.INSPECTFLOW_OCR_ENGINE ?? 'tesseract', ENABLE_LIVE_AI: 'false' },
    }]),
    { command: 'npm run preview -- --host 127.0.0.1 --port 4173 --strictPort', url: 'http://127.0.0.1:4173',
      env: { INSPECTFLOW_API_TARGET: api } },
  ],
})

