import { expect, expectNoAxeViolations, signIn, test } from "./fixtures";

const PAGES = ["/", "/analyze", "/feed", "/watchlist", "/insights", "/resumes", "/settings", "/admin", "/nowhere"];

for (const colorScheme of ["light", "dark"] as const) {
  test.describe(`${colorScheme} theme`, () => {
    test.use({ colorScheme });

    for (const path of PAGES) {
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
      await page.getByRole("link", { name: "Senior Integration Engineer", exact: true }).click();
      await expect(page.getByRole("list", { name: "Status history" })).toBeVisible();
      await expectNoAxeViolations(page);
      await page.getByRole("button", { name: /^Status:/ }).click();
      await expect(page.getByRole("menu")).toBeVisible();
      await expectNoAxeViolations(page);
    });
  });
}

test("no page scrolls sideways at 320 pixels wide", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await signIn(page);
  for (const path of PAGES) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("status", { name: /^Loading/ })).toHaveCount(0);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, path).toBeLessThanOrEqual(0);
  }
});

test("keyboard focus follows the user", async ({ page }) => {
  await signIn(page);
  await page.goto("/feed");
  await expect(page).toHaveTitle("Your feed · Job Application Assistant");

  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to main content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();

  await page.getByRole("link", { name: "Resumes" }).press("Enter");
  await expect(page.getByRole("main", { name: "Saved resumes" })).toBeFocused();
  await expect(page).toHaveTitle("Saved resumes · Job Application Assistant");

  // From a menu: the page gets focus, not the button that opened the menu.
  await page.getByRole("button", { name: /Account menu/ }).press("Enter");
  await page.getByRole("menuitem", { name: "Settings" }).press("Enter");
  await expect(page.getByRole("menu")).toHaveCount(0);
  await expect(page.getByRole("main", { name: "Settings" })).toBeFocused();

  // The file input itself is invisible, so its button has to show the focus.
  await page.goto("/analyze");
  // It loads after the page and sits just before the button, so Tab could land on it instead.
  await expect(page.getByLabel("Saved resume")).toBeVisible();
  await page.getByLabel("Upload resume (PDF/DOCX)").focus();
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Tab");
  await expect(page.locator("label", { hasText: "Upload resume" })).toHaveCSS("outline-style", "solid");
});
