import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./packaged",
  timeout: 30_000,
  workers: 1,
  fullyParallel: false,
  reporter: "line",
  use: { trace: "retain-on-failure" },
});
