import AxeBuilder from "@axe-core/playwright";
import { expect, test as base, type Page } from "@playwright/test";

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1"]);

/** Every test fails if the browser tries to reach anything but the local stack. */
export const test = base.extend({
  page: async ({ page }, runTest) => {
    const outside: string[] = [];
    await page.route(
      (url) => !LOCAL_HOSTS.has(url.hostname),
      (route) => {
        outside.push(route.request().url());
        return route.abort();
      },
    );
    await runTest(page);
    expect(outside, "requests outside the local stack").toEqual([]);
  },
});

export async function signIn(page: Page, user = "demo"): Promise<void> {
  await page.addInitScript((name) => localStorage.setItem("jobassist.dev-user", name), user);
}

export async function expectNoAxeViolations(page: Page): Promise<void> {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  const summary = violations.map(({ id, nodes }) => `${id}: ${nodes.map((node) => node.target.join(" ")).join(", ")}`);
  expect(summary).toEqual([]);
}

export { expect };
