import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { jsonResponse, mockApi, renderApp, signInAsDevUser } from "@/test/utils";

const EMPTY = {
  companies: [],
  criteria: { includeKeywords: [], excludeKeywords: [], titleOnly: false, locations: [], remote: "any" },
  updatedAt: null,
};

describe("watchlist page", () => {
  it("validates a careers URL, adds the company, and saves criteria", async () => {
    signInAsDevUser();
    let watchlist: Record<string, unknown> = { ...EMPTY };
    let criteriaBody: unknown = null;
    mockApi({
      "GET /feed": { items: [], nextCursor: null, unreadCount: 0, lastVisitAt: null },
      "GET /watchlist": () => jsonResponse(watchlist),
      "POST /watchlist/companies:resolve": {
        platform: "greenhouse",
        token: "acme",
        region: "global",
        companyName: "Acme",
        openRoles: 12,
      },
      "POST /watchlist/companies": ({ body }: { body: Record<string, unknown> }) => {
        watchlist = {
          ...watchlist,
          companies: [{ ...body, targetKey: "greenhouse:acme" }],
        };
        return jsonResponse(watchlist, 201);
      },
      "PUT /watchlist/criteria": ({ body }: { body: Record<string, unknown> }) => {
        criteriaBody = body;
        watchlist = { ...watchlist, criteria: body };
        return jsonResponse(watchlist);
      },
    });
    renderApp("/watchlist");

    expect(await screen.findByRole("heading", { name: "No companies yet" })).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Careers URL/), "https://boards.greenhouse.io/acme");
    await userEvent.click(screen.getByRole("button", { name: /Check board/ }));

    expect(await screen.findByText(/12 open roles/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Watch Acme" }));
    expect(await screen.findByRole("heading", { name: /Companies you watch \(1\)/ })).toBeInTheDocument();
    expect(screen.getByText("Now watching Acme.")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Include keywords"), "backend, python");
    await userEvent.type(screen.getByLabelText("Exclude keywords"), "intern");
    await userEvent.click(screen.getByLabelText(/title only/));
    await userEvent.type(screen.getByLabelText("Locations"), "Vancouver");
    await userEvent.selectOptions(screen.getByLabelText("Workplace"), "hybrid");
    await userEvent.click(screen.getByRole("button", { name: "Save criteria" }));

    expect(await screen.findByText(/Match criteria saved/)).toBeInTheDocument();
    expect(criteriaBody).toEqual({
      includeKeywords: ["backend", "python"],
      excludeKeywords: ["intern"],
      titleOnly: true,
      locations: ["Vancouver"],
      remote: "hybrid",
    });
  });

  it("shows resolver errors and can remove a company", async () => {
    signInAsDevUser();
    let removed = false;
    mockApi({
      "GET /feed": { items: [], nextCursor: null, unreadCount: 0, lastVisitAt: null },
      "GET /watchlist": () =>
        jsonResponse(
          removed
            ? EMPTY
            : {
                ...EMPTY,
                companies: [
                  {
                    platform: "lever",
                    token: "globex",
                    region: "eu",
                    companyName: "Globex",
                    targetKey: "lever:globex",
                  },
                ],
              },
        ),
      "POST /watchlist/companies:resolve": () =>
        jsonResponse({ code: "board_not_found", detail: "No board found for that input." }, 422),
      "DELETE /watchlist/companies/lever/globex": () => {
        removed = true;
        return new Response(null, { status: 204 });
      },
    });
    renderApp("/watchlist");

    expect(await screen.findByRole("heading", { name: "Globex" })).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Careers URL/), "https://example.com/jobs");
    await userEvent.click(screen.getByRole("button", { name: /Check board/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No board found for that input.");

    await userEvent.click(screen.getByRole("button", { name: "Remove Globex from your watchlist" }));
    expect(await screen.findByText("Stopped watching Globex.")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "No companies yet" })).toBeInTheDocument();
  });
});
