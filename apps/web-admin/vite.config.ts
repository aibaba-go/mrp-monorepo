import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  publicDir: "../../packages/ui/public",
  server: {
    host: "127.0.0.1",
    port: 5185,
    strictPort: true,
    // Same-origin /api in development, like Caddy in deployment.
    proxy: { "/api": "http://127.0.0.1:8020" },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "@mrp/ui/test/setup",
    testTimeout: 15000,
  },
});
