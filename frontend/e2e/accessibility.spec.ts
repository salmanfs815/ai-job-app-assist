import { expect, expectNoAxeViolations, signIn, test } from "./fixtures";

for (const path of ["/", "/analyze", "/feed", "/watchlist", "/insights", "/resumes", "/settings", "/admin"]) {
  test(`${path} has no detectable WCAG 2.1 A or AA violations`, async ({ page }) => {
    await signIn(page);
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("status", { name: /^Loading/ })).toHaveCount(0);
    await expectNoAxeViolations(page);
  });
}

test("the status menu and posting page have no detectable violations", async ({ page }) => {
  await signIn(page);
  await page.goto("/feed");
  await page.getByRole("link", { name: "Senior Integration Engineer" }).click();
  await expect(page.getByRole("list", { name: "Status history" })).toBeVisible();
  await expectNoAxeViolations(page);
  await page.getByRole("button", { name: /^Status:/ }).click();
  await expect(page.getByRole("menu")).toBeVisible();
  await expectNoAxeViolations(page);
});
