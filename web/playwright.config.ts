import { defineConfig, devices } from "@playwright/test";

// Local: runs against the production build (`npm run build` then `vite preview`).
// Deployed: E2E_BASE_URL=https://shirinalapati.github.io/Music_Explorer_Lab/ npx playwright test
const deployed = process.env.E2E_BASE_URL;
const baseURL = deployed ?? "http://localhost:4173/";

export default defineConfig({
  testDir: "tests/e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 2,
  retries: deployed ? 1 : 0,
  reporter: [["list"], ["json", { outputFile: "test-results/e2e-results.json" }]],
  use: { baseURL, channel: "chrome", trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: [
    { name: "desktop", use: { viewport: { width: 1366, height: 860 } } },
    { name: "mobile", use: { ...devices["iPhone 13"], channel: "chrome", defaultBrowserType: "chromium" }, grep: /@mobile/ },
    { name: "projector", use: { viewport: { width: 1024, height: 768 } }, grep: /@projector/ },
  ],
  webServer: deployed ? undefined : { command: "npx vite preview --port 4173 --strictPort", url: "http://localhost:4173/", reuseExistingServer: true, timeout: 60_000 },
});
