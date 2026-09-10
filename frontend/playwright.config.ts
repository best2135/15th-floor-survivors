import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  workers: 1,
  use: { baseURL: "http://localhost:5174", trace: "retain-on-failure" },
  webServer: [
    {
      command: "uv run python tests/browser_server.py",
      cwd: "..",
      url: "http://localhost:8001/api/setup",
      reuseExistingServer: false,
    },
    {
      command: "npm run dev -- --port 5174 --strictPort",
      url: "http://localhost:5174",
      env: { API_TARGET: "http://127.0.0.1:8001" },
      reuseExistingServer: false,
    },
  ],
});
