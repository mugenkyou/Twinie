import { resolve } from "node:path";
import { defineConfig } from "@playwright/test";

// Full-stack E2E: the real FastAPI backend + the Vite dev server, driven in the installed Chrome.
// Ports can be overridden (TWINIE_E2E_API_PORT / TWINIE_E2E_WEB_PORT) when the defaults belong to another process.
const api = process.env.TWINIE_E2E_API_PORT ?? "8000";
const web = process.env.TWINIE_E2E_WEB_PORT ?? "5173";
const py = process.platform === "win32" ? ".venv\\Scripts\\python.exe" : ".venv/bin/python";
export default defineConfig({
  testDir: "e2e",
  timeout: 240_000,
  expect: { timeout: 60_000 },
  workers: 1,
  use: { baseURL: `http://127.0.0.1:${web}`, channel: process.env.TWINIE_E2E_CHANNEL ?? "chrome", viewport: { width: 1480, height: 960 } },
  webServer: [
    {
      command: `${py} -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port ${api}`,
      cwd: "../..",
      url: `http://127.0.0.1:${api}/api/health`,
      reuseExistingServer: true,
      timeout: 120_000,
      env: { TWINIE_DATA_DIR: process.env.TWINIE_E2E_DATA_DIR ?? resolve("test-results/e2e-data") },
    },
    { command: `npx vite --strictPort --port ${web}`, url: `http://127.0.0.1:${web}`, reuseExistingServer: true, timeout: 120_000 },
  ],
});
