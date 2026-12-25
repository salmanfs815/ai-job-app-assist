import { expect, signIn, test } from "./fixtures";

test("an application shows up in the insights", async ({ page }) => {
  await signIn(page);
  await page.goto("/insights");
  const applications = page.locator("dt", { hasText: "Applications" }).locator("xpath=following-sibling::dd");
  await expect(applications).toContainText(/^\d+/);
  const before = Number.parseInt(await applications.innerText());

  await page.goto("/feed");
  const card = page.getByRole("listitem").filter({ hasText: "Senior Software Engineer, Integration" });
  await card.getByRole("button", { name: "Status: New." }).click();
  await page.getByRole("menuitem", { name: "Applied" }).click();
  await expect(card.getByRole("button", { name: "Status: Applied." })).toBeVisible();

  await page.getByRole("link", { name: "Insights" }).click();
  await expect(applications).toContainText(new RegExp(`^${before + 1}`));

  // Charts are drawn, and the table behind one opens.
  await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
  await page.getByText("Show as a table: Skill gaps").click();
  await expect(page.getByRole("table", { name: "Skill gaps" })).toBeVisible();
});
