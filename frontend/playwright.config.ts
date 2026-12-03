import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests",
  use: {
    baseURL: process.env.BASE_URL || "http://localhost:8080",
    headless: true,
    channel: process.env.PLAYWRIGHT_CHANNEL,
  },
  workers: 1,
});
