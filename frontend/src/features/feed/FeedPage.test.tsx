import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { jsonResponse, mockApi, renderApp, signInAsDevUser, userQuota } from "@/test/utils";

const ITEM = {
  id: "greenhouse:acme:1",
  title: "Senior Backend Engineer",
  company: "Acme",
  locations: ["Vancouver, BC"],
  url: "https://boards.greenhouse.io/acme/jobs/1",
  status: "new",
  allowedStatuses: ["saved", "applied", "dismissed"],
  postingClosed: false,
  unread: true,
  createdAt: "2026-12-20T12:00:00Z",
  updatedAt: "2026-12-20T12:00:00Z",
  latestScore: null,
};

const WATCHLIST = {
  companies: [
    { platform: "greenhouse", token: "acme", region: "global", companyName: "Acme", targetKey: "greenhouse:acme" },
  ],
  criteria: { includeKeywords: ["backend"], excludeKeywords: [], titleOnly: false, locations: [], remote: "any" },
  updatedAt: "2026-12-20T12:00:00Z",
};

const RESUME = {
  id: "r1",
  name: "Backend resume",
  isDefault: true,
  charCount: 1200,
  sourceFilename: null,
  ocrStatus: "not_used",
  version: 1,
  createdAt: "2026-12-01T10:00:00Z",
  updatedAt: "2026-12-02T10:00:00Z",
};

describe("feed page", () => {
  it("lists matches with unread state, a nav badge, and working filters", async () => {
    signInAsDevUser();
    const seen: string[] = [];
    mockApi({
      "GET /feed": ({ url }: { url: URL }) => {
        seen.push(url.search);
        const filtered = url.searchParams.get("q") === "frontend";
        return jsonResponse({
          items: filtered ? [] : [ITEM],
          nextCursor: null,
          unreadCount: 1,
          lastVisitAt: null,
        });
      },
      "GET /watchlist": WATCHLIST,
    });
    renderApp("/feed");

    expect(await screen.findByRole("link", { name: "Senior Backend Engineer" })).toBeInTheDocument();
    expect(screen.getByText("1 new since your last visit")).toBeInTheDocument();
    expect(screen.getByText("Unread")).toBeInTheDocument();
    const nav = screen.getAllByRole("navigation", { name: "Main" })[0]!;
    expect(within(nav).getByRole("link", { name: "Feed, 1 unread" })).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(/Search title/), "frontend");
    await userEvent.click(screen.getByRole("button", { name: "Apply filters" }));
    expect(await screen.findByRole("heading", { name: "Nothing matches those filters" })).toBeInTheDocument();
    expect(seen.some((search) => search.includes("q=frontend"))).toBe(true);

    await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(await screen.findByRole("link", { name: "Senior Backend Engineer" })).toBeInTheDocument();
  });

  it("guides users with no companies to the watchlist", async () => {
    signInAsDevUser();
    mockApi({
      "GET /feed": { items: [], nextCursor: null, unreadCount: 0, lastVisitAt: null },
      "GET /watchlist": { ...WATCHLIST, companies: [] },
    });
    renderApp("/feed");

    expect(await screen.findByRole("heading", { name: "Add companies to start your feed" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add a company" })).toHaveAttribute("href", "/watchlist");
  });

  it("dismisses a posting from the list", async () => {
    signInAsDevUser();
    let dismissed = false;
    const mock = mockApi({
      "GET /feed": () =>
        jsonResponse({ items: dismissed ? [] : [ITEM], nextCursor: null, unreadCount: 0, lastVisitAt: null }),
      "GET /watchlist": WATCHLIST,
      "POST /feed/greenhouse%3Aacme%3A1/dismiss": () => {
        dismissed = true;
        return jsonResponse({ ...ITEM, status: "dismissed", unread: false });
      },
    });
    renderApp("/feed");

    await userEvent.click(await screen.findByRole("button", { name: "Dismiss Senior Backend Engineer" }));
    expect(await screen.findByText(/Dismissed\. Find it again/)).toBeInTheDocument();
    expect(mock.calls).toContain("POST /feed/greenhouse%3Aacme%3A1/dismiss");
  });
});

describe("application status", () => {
  it("offers only the statuses the API allows and sends the choice", async () => {
    signInAsDevUser();
    let item = ITEM;
    let sent: unknown = null;
    mockApi({
      "GET /feed": () => jsonResponse({ items: [item], nextCursor: null, unreadCount: 0, lastVisitAt: null }),
      "GET /watchlist": WATCHLIST,
      "PATCH /feed/greenhouse%3Aacme%3A1": ({ body }: { body: unknown }) => {
        sent = body;
        item = { ...ITEM, status: "applied", allowedStatuses: ["saved", "interviewing", "dismissed"] };
        return jsonResponse(item);
      },
    });
    renderApp("/feed");

    await userEvent.click(await screen.findByRole("button", { name: /^Status: New\. Change status/ }));
    expect(screen.getAllByRole("menuitem").map((option) => option.textContent)).toEqual(["Saved", "Applied"]);
    await userEvent.click(screen.getByRole("menuitem", { name: "Applied" }));

    expect(await screen.findByRole("button", { name: /^Status: Applied\./ })).toBeInTheDocument();
    expect(sent).toEqual({ status: "applied" });
  });

  it("still lists postings when the API does not send allowed statuses yet", async () => {
    signInAsDevUser();
    mockApi({
      "GET /feed": {
        items: [{ ...ITEM, allowedStatuses: undefined }],
        nextCursor: null,
        unreadCount: 0,
        lastVisitAt: null,
      },
      "GET /watchlist": WATCHLIST,
    });
    renderApp("/feed");

    expect(await screen.findByRole("button", { name: /^Status: New\./ })).toBeDisabled();
  });

  it("restores a dismissed posting to its earlier status and explains a refusal", async () => {
    signInAsDevUser();
    let sent: unknown = null;
    mockApi({
      "GET /feed": {
        items: [{ ...ITEM, status: "dismissed", allowedStatuses: ["applied"] }],
        nextCursor: null,
        unreadCount: 0,
        lastVisitAt: null,
      },
      "GET /watchlist": WATCHLIST,
      "PATCH /feed/greenhouse%3Aacme%3A1": ({ body }: { body: unknown }) => {
        sent = body;
        return jsonResponse({ code: "invalid_status_transition", detail: "That change is not possible." }, 409);
      },
    });
    renderApp("/feed");

    await userEvent.click(await screen.findByRole("button", { name: "Restore Senior Backend Engineer" }));
    expect(await screen.findByText("That change is not possible.")).toBeInTheDocument();
    expect(sent).toEqual({ status: "applied" });
  });
});

describe("feed detail page", () => {
  it("scores against the default resume and opens Analyze prefilled", async () => {
    signInAsDevUser();
    const detail = {
      ...ITEM,
      descriptionText: "Build Python APIs with FastAPI and PostgreSQL for Acme customers in Vancouver.",
      applyUrl: "https://boards.greenhouse.io/acme/jobs/1",
      department: "Engineering",
      employmentType: "FullTime",
      remote: "hybrid",
      compensation: null,
      publishedAt: "2026-12-19T12:00:00Z",
      history: [{ status: "new", at: ITEM.createdAt }],
      scores: [],
    };
    let scoreBody: unknown = null;
    mockApi({
      "GET /feed": { items: [ITEM], nextCursor: null, unreadCount: 1, lastVisitAt: null },
      "GET /feed/greenhouse%3Aacme%3A1": detail,
      "GET /resumes": { items: [RESUME], nextCursor: null },
      "GET /resumes/r1": { ...RESUME, text: "Backend engineer with Python and FastAPI experience." },
      "GET /quota": userQuota,
      "POST /feed/greenhouse%3Aacme%3A1/score": ({ body }: { body: unknown }) => {
        scoreBody = body;
        return jsonResponse({
          matchId: ITEM.id,
          resumeId: "r1",
          resumeName: "Backend resume",
          score: 82,
          rationale: "Strong overlap on Python APIs.",
          strengths: ["Python and FastAPI experience."],
          gaps: ["PostgreSQL depth is unclear."],
          scoredAt: "2026-12-20T13:00:00Z",
          cached: false,
          demo: true,
        });
      },
    });
    renderApp("/feed/greenhouse%3Aacme%3A1");

    expect(await screen.findByRole("heading", { level: 1, name: "Senior Backend Engineer" })).toBeInTheDocument();
    expect(screen.getByLabelText("Score against my resume")).toHaveValue("r1");
    expect(screen.getByRole("link", { name: /Open posting/ })).toHaveAttribute(
      "href",
      "https://boards.greenhouse.io/acme/jobs/1",
    );

    await userEvent.click(screen.getByRole("button", { name: /Score against my resume/ }));
    expect(await screen.findByText("Match score: 82/100")).toBeInTheDocument();
    expect(screen.getByText("Demo score")).toBeInTheDocument();
    expect(screen.getByText("Python and FastAPI experience.")).toBeInTheDocument();
    expect(scoreBody).toEqual({ resumeId: "r1" });

    await userEvent.click(screen.getByRole("button", { name: /Tailor my resume/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Analyze a resume" })).toBeInTheDocument();
    expect(screen.getByLabelText("Job description")).toHaveValue(detail.descriptionText);
    expect(screen.getByLabelText(/Company/)).toHaveValue("Acme");
    expect(screen.getByLabelText(/Role/)).toHaveValue("Senior Backend Engineer");
  });
});
