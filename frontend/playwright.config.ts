import fs from "node:fs";
import path from "node:path";

import { defineConfig, devices } from "@playwright/test";

// Load ADMIN_BOOTSTRAP_TOKEN from root .env during local verification without hardcoding secrets.
const rootEnv = path.resolve(__dirname, "..", ".env");
if (!process.env.ADMIN_BOOTSTRAP_TOKEN && fs.existsSync(rootEnv)) {
  for (const raw of fs.readFileSync(rootEnv, "utf-8").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const idx = line.indexOf("=");
    const key = line.slice(0, idx).trim();
    const val = line.slice(idx + 1).trim();
    if (key === "ADMIN_BOOTSTRAP_TOKEN" && val) {
      process.env.ADMIN_BOOTSTRAP_TOKEN = val;
    }
  }
}

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: {
    timeout: 15_000,
  },
  fullyParallel: false,
  retries: 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "chrome",
      use: {
        ...devices["Desktop Chrome"],
        channel: process.env.CI ? undefined : "chrome",
      },
    },
  ],
});
