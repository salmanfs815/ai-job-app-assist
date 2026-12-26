import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";

import { guestQuota, mockApi, renderApp } from "@/test/utils";

it("names each page and moves focus to its content", async () => {
  mockApi({ "GET /quota": guestQuota });
  renderApp("/");
  expect(document.title).toBe("Job Application Assistant");
  expect(document.body).toHaveFocus();

  await userEvent.click(screen.getByRole("link", { name: "Analyze a resume" }));

  await waitFor(() => expect(screen.getByRole("main", { name: "Analyze a resume" })).toHaveFocus());
  expect(document.title).toBe("Analyze a resume · Job Application Assistant");
});

it("gives the page-not-found message a page heading", () => {
  mockApi({});
  renderApp("/nowhere");
  expect(screen.getByRole("heading", { level: 1, name: "Page not found" })).toBeInTheDocument();
  expect(document.title).toBe("Page not found · Job Application Assistant");
});
