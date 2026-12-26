// Builds and serves the dashboard, and runs its tests.
//
// Locally the dashboard runs on port 3000 (FRONTEND_URL in the API's
// settings, where sign-in links point) and the API on 8001, not uvicorn's
// default 8000, which other local projects often hold. Vite forwards
// /api/... to the API, so the browser only ever talks to one site: the
// sign-in cookie works as is, and the API needs no CORS.
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://localhost:8001",
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
  },
});
