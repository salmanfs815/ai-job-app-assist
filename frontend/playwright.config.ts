import { defineConfig, devices } from "@playwright/test";

const API_PORT = 8010;
const WEB_PORT = 5183;
const API_URL = `http://localhost:${API_PORT}`;
const WEB_URL = `http://localhost:${WEB_PORT}`;

/**
 * Runs the real API and the production frontend build together (ADR 0013). Everything that
 * could reach an outside service is switched off explicitly, so a developer's `.env` with
 * an OpenAI key or Cosmos settings cannot leak into a run. Servers are never reused for the
 * same reason, and the ports differ from the development ones.
 */
export default defineConfig({
  testDir: "./e2e",
  // One in-memory API holds all state, so tests run in order.
  workers: 1,
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL: WEB_URL, trace: "retain-on-failure" },
  projects: [
    { name: "chromium", testIgnore: "**/screenshots.spec.ts", use: { ...devices["Desktop Chrome"] } },
    // Not a test: `npm run screenshots` redraws the images in the README.
    { name: "screenshots", testMatch: "**/screenshots.spec.ts" },
  ],
  webServer: [
    {
      // E2E_PYTHON: path to the backend virtual environment's python, when it is not active.
      command: `"${process.env.E2E_PYTHON ?? "python"}" -m uvicorn app.main:app --port ${API_PORT}`,
      cwd: "../backend",
      url: `${API_URL}/health`,
      reuseExistingServer: false,
      env: {
        ENVIRONMENT: "local",
        AUTH_MODE: "dev",
        SEED_DEMO_DATA: "true",
        PERSISTENCE_ENABLED: "false",
        OPENAI_API_KEY: "",
        BOARD_RESOLVER: "stub",
        OTEL_TRACES_EXPORTER: "none",
        RATE_LIMIT_ENABLED: "false",
        FRONTEND_ORIGIN: WEB_URL,
      },
    },
    {
      command: `npx vite build --outDir dist-e2e && npx vite preview --outDir dist-e2e --port ${WEB_PORT} --strictPort`,
      url: WEB_URL,
      reuseExistingServer: false,
      env: { VITE_API_BASE_URL: API_URL, VITE_AUTH_MODE: "dev" },
    },
  ],
});
