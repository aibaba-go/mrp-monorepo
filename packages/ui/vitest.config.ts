import { defineConfig } from "vitest/config";

// The token and font checks read files and run in Node; the rest runs in jsdom.
export default defineConfig({
  test: {
    globals: true,
    testTimeout: 15000, // under `pnpm -r test` all suites share the CPU
    projects: [
      {
        extends: true,
        test: { name: "node", environment: "node", include: ["src/*.test.ts"] },
      },
      {
        extends: true,
        test: {
          name: "dom",
          environment: "jsdom",
          include: ["src/{components,i18n}/*.test.{ts,tsx}"],
          setupFiles: "./src/test/setup.ts",
        },
      },
    ],
  },
});
