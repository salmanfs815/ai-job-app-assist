import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import type { AdminAnalytics, AdminDay } from "@/lib/api";
import { jsonResponse, mockApi, renderApp, signInAsDevUser, userQuota } from "@/test/utils";

const quiet: AdminDay = {
  date: "2026-12-24",
  signups: 0,
  activeUsers: 0,
  generations: 0,
  userGenerations: 0,
  guestGenerations: 0,
  inputTokens: 0,
  outputTokens: 0,
  estimatedCostUsd: 0,
  userQuotaRefusals: 0,
  guestQuotaRefusals: 0,
  budgetRefusals: 0,
  eventsApplied: 0,
  eventsRejected: 0,
};
const ANALYTICS: AdminAnalytics = {
  accounts: 12,
  watchedBoards: 3,
  budget: { limitUsd: 1, spentUsd: 0.0123, resetsAt: "2026-12-26T00:00:00Z" },
  days: [
    quiet,
    {
      ...quiet,
      date: "2026-12-25",
      signups: 2,
      activeUsers: 4,
      generations: 5,
      userGenerations: 3,
      guestGenerations: 2,
      inputTokens: 12000,
      estimatedCostUsd: 0.0123,
      guestQuotaRefusals: 7,
    },
  ],
};
const me = (roles: string[]) => ({
  id: "dev-demo",
  email: null,
  displayName: "Demo",
  roles,
  createdAt: "2026-12-01T00:00:00Z",
  quota: userQuota,
});
const feed = { items: [], nextCursor: null, unreadCount: 0, lastVisitAt: null };

function lastRow(caption: string): (string | null)[] {
  const rows = within(screen.getByRole("table", { name: caption, hidden: true })).getAllByRole("row", { hidden: true });
  return [...rows.at(-1)!.children].map((cell) => cell.textContent);
}

describe("admin page", () => {
  it("is reached from the account menu and shows the daily numbers", async () => {
    signInAsDevUser();
    const periods: (string | null)[] = [];
    mockApi({
      "GET /me": me(["Admin"]),
      "GET /feed": feed,
      "GET /admin/analytics": ({ url }: { url: URL }) => {
        periods.push(url.searchParams.get("days"));
        return jsonResponse(ANALYTICS);
      },
    });
    renderApp("/");
    await userEvent.click(await screen.findByRole("button", { name: /Account menu/ }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "Admin" }));

    expect(await screen.findByText("2 new in the last 2 days")).toBeInTheDocument();
    expect(screen.getByText("Of $1.00 per UTC day")).toBeInTheDocument();
    expect(lastRow("Active users")).toEqual(["Dec 25", "4", "2"]);
    expect(lastRow("Estimated AI cost")).toEqual(["Dec 25", "$0.0123", "12,000", "0"]);
    expect(lastRow("Generations refused")).toEqual(["Dec 25", "0", "7", "0"]);

    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Period" }), "Last 7 days");
    expect(periods).toEqual(["30", "7"]);
  });

  it("is not offered to other users, and says so when they open the address", async () => {
    signInAsDevUser();
    mockApi({
      "GET /me": me([]),
      "GET /feed": feed,
      "GET /admin/analytics": () => jsonResponse({ code: "forbidden", detail: "No access." }, 403),
    });
    renderApp("/admin");

    expect(await screen.findByRole("heading", { name: "This page is for administrators" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Account menu/ }));
    expect(await screen.findByRole("menuitem", { name: "Settings" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "Admin" })).not.toBeInTheDocument();
  });
});
