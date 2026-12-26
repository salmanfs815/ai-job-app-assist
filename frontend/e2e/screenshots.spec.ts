import type { Page } from "@playwright/test";

import { expect, signIn, test } from "./fixtures";

test.use({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2, contextOptions: { reducedMotion: "reduce" } });

async function save(page: Page, name: string): Promise<void> {
  await expect(page.getByRole("status", { name: /^Loading/ })).toHaveCount(0);
  await page.mouse.move(0, 0);
  await page.screenshot({ path: `../docs/images/${name}.png` });
}

test("README images", async ({ page }) => {
  await signIn(page);

  await page.goto("/feed");
  await expect(page.getByRole("list", { name: "Matched postings" })).toBeVisible();
  await save(page, "feed");

  await page.getByRole("link", { name: "Backend Platform Engineer" }).click();
  await page.getByRole("button", { name: /^Score/ }).click();
  await expect(page.getByText(/^Scored/)).toBeVisible();
  await page.getByRole("button", { name: "Close toast" }).click();
  await save(page, "posting");

  await page.goto("/insights");
  await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
  await save(page, "insights");

  await page.goto("/admin");
  await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
  await save(page, "admin");
});
