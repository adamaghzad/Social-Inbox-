import { defineConfig } from "@playwright/test";
const python = process.env.PYTHON || (process.platform === "win32" ? "backend/.venv/Scripts/python.exe" : "backend/.venv/bin/python");
export default defineConfig({
  testDir: "tests/integration", timeout: 120000, workers: 1, expect: { timeout: 15000 },
  use: { baseURL: "http://127.0.0.1:3100", viewport: { width: 1440, height: 900 }, trace: "retain-on-failure" },
  webServer: [
    { command: `"${python}" tests/run_api_fixture.py`, url: "http://127.0.0.1:8765/health/ready", reuseExistingServer: false, timeout: 120000 },
    { command: "npm run dev -- -p 3100 -H 127.0.0.1", url: "http://127.0.0.1:3100/login", reuseExistingServer: false, timeout: 120000,
      env: { API_INTERNAL_URL: "http://127.0.0.1:8765" } },
  ],
});
