import { expect, signIn, test } from "./fixtures";

test("add a company, answered by the stub instead of a real job board", async ({ page }) => {
  await signIn(page);
  await page.goto("/watchlist");
  const input = page.getByLabel("Careers URL or board name");

  await input.fill("https://boards.greenhouse.io/missing");
  await input.press("Enter");
  await expect(page.getByText("No greenhouse board named 'missing' was found.")).toBeVisible();

  await input.fill("https://boards.greenhouse.io/stub-co");
  await input.press("Enter");
  // The name exists only in the stub, so this also proves no real board was asked.
  await page.getByRole("button", { name: /^(Watch|Add)/ }).click();
  await expect(page.getByText("Now watching Stub Company.")).toBeVisible();
});
