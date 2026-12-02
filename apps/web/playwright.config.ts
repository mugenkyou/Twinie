import { resolve } from "node:path";
import { defineConfig } from "@playwright/test";

// Full-stack E2E: the real FastAPI backend + the Vite dev server, driven in the installed Chrome.
const py = process.platform === "win32" ? ".venv\\Scripts\\python.exe" : ".venv/bin/python";
export default defineConfig({
  testDir: "e2e",
  timeout: 240_000,
  expect: { timeout: 60_000 },
  workers: 1,
  use: { baseURL: "http://127.0.0.1:5173", channel: "chrome", viewport: { width: 1480, height: 960 } },
  webServer: [
    {
      command: `${py} -m uvicorn twinie_api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000`,
      cwd: "../..",
      url: "http://127.0.0.1:8000/api/health",
      reuseExistingServer: true,
      timeout: 120_000,
      env: { TWINIE_DATA_DIR: process.env.TWINIE_E2E_DATA_DIR ?? resolve("test-results/e2e-data") },
    },
    { command: "npx vite --strictPort", url: "http://127.0.0.1:5173", reuseExistingServer: true, timeout: 120_000 },
  ],
});
