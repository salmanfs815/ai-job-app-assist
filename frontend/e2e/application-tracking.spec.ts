import { expect, signIn, test } from "./fixtures";

const TITLE = "Backend Platform Engineer";

test("track an application from new to interviewing, then dismiss and restore it", async ({ page }) => {
  await signIn(page);
  await page.goto("/feed");
  const card = page.getByRole("listitem").filter({ hasText: TITLE });

  for (const [current, next] of [
    ["New", "Applied"],
    ["Applied", "Interviewing"],
  ]) {
    await card.getByRole("button", { name: `Status: ${current}.` }).click();
    await page.getByRole("menuitem", { name: next }).click();
    await expect(card.getByRole("button", { name: `Status: ${next}.` })).toBeVisible();
    // The menu fades out; a click during the fade would only close it.
    await expect(page.getByRole("menu")).toHaveCount(0);
  }

  await page.getByLabel("Search title, company or location").fill(TITLE);
  await page.getByLabel("Status", { exact: true }).selectOption("interviewing");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page.getByRole("list", { name: "Matched postings" }).getByRole("listitem")).toHaveCount(1);

  await card.getByRole("button", { name: `Dismiss ${TITLE}` }).click();
  await expect(page.getByRole("heading", { name: "Nothing matches those filters" })).toBeVisible();
  await page.getByLabel("Status", { exact: true }).selectOption("dismissed");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await card.getByRole("button", { name: `Restore ${TITLE}` }).click();

  await page.getByRole("button", { name: "Clear", exact: true }).click();
  await card.getByRole("link", { name: TITLE }).click();
  await expect(page.getByRole("list", { name: "Status history" }).getByRole("listitem")).toContainText([
    "New",
    "Applied",
    "Interviewing",
    "Dismissed",
    "Interviewing",
  ]);
});

test("a posting that was taken down can still be tracked", async ({ page }) => {
  await signIn(page);
  await page.goto("/feed");
  const card = page.getByRole("listitem").filter({ hasText: "Platform Integration Engineer" });

  await expect(card.getByText("No longer listed")).toBeVisible();
  await card.getByRole("button", { name: "Status: New." }).click();
  await page.getByRole("menuitem", { name: "Applied" }).click();
  await expect(card.getByRole("button", { name: "Status: Applied." })).toBeVisible();
  await expect(card.getByText("No longer listed")).toBeVisible();
});
