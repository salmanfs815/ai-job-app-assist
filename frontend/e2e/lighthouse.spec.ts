import { chromium, test as base } from "@playwright/test";
import lighthouse from "lighthouse";

import { expect } from "./fixtures";

const PORT = 9333;
const PAGES = ["/", "/analyze", "/feed", "/watchlist", "/insights", "/resumes", "/settings", "/admin"];

// Lighthouse drives its own tab, so it needs a browser it can reach and a saved sign-in.
base("Lighthouse scores at least 90 for accessibility and best practices", async ({ baseURL }, testInfo) => {
  base.setTimeout(180_000);
  const context = await chromium.launchPersistentContext(testInfo.outputPath("profile"), {
    args: [`--remote-debugging-port=${PORT}`],
  });
  try {
    const page = await context.newPage();
    await page.goto(`${baseURL}/`);
    await page.evaluate(() => localStorage.setItem("jobassist.dev-user", "demo"));

    for (const path of PAGES) {
      const result = await lighthouse(`${baseURL}${path}`, {
        port: PORT,
        onlyCategories: ["accessibility", "best-practices"],
        disableStorageReset: true,
        logLevel: "error",
      });
      for (const category of Object.values(result?.lhr.categories ?? {})) {
        expect.soft(category.score, `${path}: ${category.title}`).toBeGreaterThanOrEqual(0.9);
      }
      expect(result?.lhr.finalDisplayedUrl).toBe(`${baseURL}${path}`);
    }
  } finally {
    await context.close();
  }
});
