import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests",
  workers: 1,
  timeout: 180000,
  expect: { timeout: 15000 },
  use: {
    baseURL:
      process.env.HIRESCOPE_ISOLATED_BROWSER === "1"
        ? "http://127.0.0.1:5176"
        : "http://127.0.0.1:5173",
    channel: "chrome",
    viewport: { width: 1440, height: 900 },
    reducedMotion: "reduce",
  },
});
