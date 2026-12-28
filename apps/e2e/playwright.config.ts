import { defineConfig } from "@playwright/test";

// Runs against a system that is already up: `pnpm dev`, or the container stack in CI.
export default defineConfig({
  testDir: "tests",
  outputDir: "../../temp/e2e",
  reporter: "list",
  forbidOnly: !!process.env.CI,
  use: {
    locale: "en-US",
    ignoreHTTPSErrors: true, // the CI stack uses Caddy's own certificate authority
    trace: "retain-on-failure",
    actionTimeout: 10_000,
  },
});
