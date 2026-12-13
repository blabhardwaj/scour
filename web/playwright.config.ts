import { defineConfig } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const port = Number(process.env.E2E_PORT ?? 8517);
const python = process.env.PYTHON ?? resolve("..", process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const data = process.env.E2E_DATA_DIR ?? mkdtempSync(join(tmpdir(), "scour-e2e-"));

export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: process.env.CI ? "github" : "list",
  use: { baseURL: `http://127.0.0.1:${port}`, trace: "retain-on-failure" },
  webServer: {
    command: `"${python}" -m uvicorn scour.api.main:app --host 127.0.0.1 --port ${port}`,
    url: `http://127.0.0.1:${port}/openapi.json`,
    cwd: "..",
    env: { SCOUR_FAKE_SOURCES: "1", SCOUR_DATA_DIR: data, GROQ_API_KEY: "", SERPAPI_API_KEY: "", KEEPSAKE_URL: "", KEEPSAKE_HOOK_TOKEN: "" },
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
