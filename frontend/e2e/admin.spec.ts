import { expect, signIn, test } from "./fixtures";

test("an admin sees today's activity", async ({ page }) => {
  await signIn(page);
  await page.goto("/");
  await page.getByRole("button", { name: /Account menu/ }).click();
  await page.getByRole("menuitem", { name: "Admin" }).click();

  // The seeded demo data went through the real sign-up and ingestion code.
  await page.getByText("Show as a table: Posting updates").click();
  const today = page.getByRole("table", { name: "Posting updates" }).getByRole("row").last();
  await expect(today.getByRole("cell").first()).toHaveText(/^[1-9]/);
  await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
});

test("anyone else is turned away by the API", async ({ page }) => {
  await signIn(page, "alice");
  const refused = page.waitForResponse((response) => response.url().includes("/admin/analytics"));
  await page.goto("/admin");
  expect((await refused).status()).toBe(403);
  await expect(page.getByRole("heading", { name: "This page is for administrators" })).toBeVisible();
});
