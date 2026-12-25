import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Insights } from "@/lib/api";
import { mockApi, renderApp, signInAsDevUser } from "@/test/utils";

const INSIGHTS: Insights = {
  totalMatches: 7,
  weekly: [
    { weekStart: "2026-12-14", matches: 2 },
    { weekStart: "2026-12-21", matches: 5 },
  ],
  companies: [{ company: "Acme", matches: 7, applied: 2 }],
  funnel: [
    { status: "new", count: 7 },
    { status: "saved", count: 3 },
    { status: "applied", count: 2 },
    { status: "interviewing", count: 1 },
    { status: "offer", count: 0 },
  ],
  statuses: [
    { status: "interviewing", count: 1 },
    { status: "rejected", count: 1 },
  ],
  medianDaysToApplied: 1.5,
  applications: 2,
  skills: {
    resumeName: "Backend resume",
    postingsAnalyzed: 6,
    missing: [{ skill: "Kafka", postings: 4 }],
    covered: [{ skill: "Python", postings: 6 }],
  },
};

const empty = { items: [], nextCursor: null, unreadCount: 0, lastVisitAt: null };

/** Table contents as text, one array per row. */
function rowsOf(caption: string): (string | null)[][] {
  const table = screen.getByRole("table", { name: caption, hidden: true });
  return within(table)
    .getAllByRole("row", { hidden: true })
    .map((row) => [...row.children].map((cell) => cell.textContent));
}

describe("insights page", () => {
  it("gives every chart's numbers as a table", async () => {
    signInAsDevUser();
    mockApi({ "GET /insights": INSIGHTS, "GET /feed": empty });
    renderApp("/insights");

    expect(await screen.findByText("1.5")).toBeInTheDocument();
    // A Monday in UTC stays that Monday in every time zone.
    expect(rowsOf("Matches per week")[1]).toEqual(["Dec 14", "2"]);
    expect(rowsOf("How far applications got")).toContainEqual(["Interviewing", "1", "1"]);
    expect(rowsOf("How far applications got")).toContainEqual(["Rejected", "–", "1"]);
    expect(rowsOf("Companies")[1]).toEqual(["Acme", "7", "2"]);
    expect(rowsOf("Skill gaps").slice(1)).toEqual([
      ["Kafka", "4", "No"],
      ["Python", "6", "Yes"],
    ]);
  });

  it("asks for a resume when there is none, and explains an empty page", async () => {
    signInAsDevUser();
    mockApi({
      "GET /insights": {
        ...INSIGHTS,
        medianDaysToApplied: null,
        skills: { resumeName: null, postingsAnalyzed: 0, missing: [], covered: [] },
      },
      "GET /feed": empty,
    });
    const { unmount } = renderApp("/insights");
    expect(await screen.findByRole("link", { name: "Save a resume" })).toHaveAttribute("href", "/resumes");
    expect(screen.getByText("Mark a posting as applied to see this")).toBeInTheDocument();
    unmount();

    mockApi({ "GET /insights": { ...INSIGHTS, totalMatches: 0 }, "GET /feed": empty });
    renderApp("/insights");
    expect(await screen.findByRole("heading", { name: "Nothing to show yet" })).toBeInTheDocument();
  });
});
