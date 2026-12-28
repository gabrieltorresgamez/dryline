import { defineConfig, devices } from "@playwright/test";

const sizes = { phone: { width: 360, height: 740 }, desktop: { width: 1280, height: 800 } };
const browsers = {
  chromium: devices["Desktop Chrome"],
  firefox: devices["Desktop Firefox"],
  webkit: devices["Desktop Safari"], // Safari's engine, but not Safari itself.
};

export default defineConfig({
  testDir: "e2e",
  testMatch: "*.e2e.ts", // Vitest takes all other names.
  outputDir: "node_modules/.playwright",
  workers: 2, // More would only wait for the server, which makes the times below unreliable.
  fullyParallel: true,
  timeout: 90_000,
  expect: { timeout: 20_000 }, // Searches are slow on GitHub's machines.
  reporter: "list",
  use: {
    baseURL: process.env.DRYLINE_URL ?? "http://localhost:8000",
    serviceWorkers: "block", // Their requests would go past the fixed answers.
    contextOptions: { reducedMotion: "reduce" }, // Placeholders would pulse forever.
  },
  projects: Object.entries(browsers).flatMap(([browser, device]) =>
    Object.entries(sizes).map(([size, viewport]) => ({
      name: `${browser} ${size}`,
      use: { ...device, viewport },
    })),
  ),
});
