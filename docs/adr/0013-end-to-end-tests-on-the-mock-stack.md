# 13. End-to-end tests run on the real stack in mock mode

- Status: Accepted
- Date: 2026-12-25

## Context and problem statement

Unit and integration tests cover each side alone. Nothing checked that the built frontend and the
API work together, or that rendered pages meet accessibility rules. Such tests must be free and
repeatable, and must never call real job boards, OpenAI, Azure or Entra.

## Decision

- **Playwright starts the real API and the production frontend build**, with dev sign-in,
  in-memory storage, seeded demo data and mock LLM output. Nothing is mocked in the browser.
- **`BOARD_RESOLVER=stub`** answers board look-ups from inside the process. It runs the real
  resolver code on canned responses, and the API refuses to start with it outside
  `ENVIRONMENT=local`.
- **Isolation is explicit.** The Playwright config sets every outward-facing setting itself, so
  a developer's `.env` cannot leak in; it never reuses a running server and uses its own ports.
  A test also fails if the browser requests a non-local host.
- **axe checks WCAG 2.1 A and AA** on every main page, in both themes. It finds only what can be
  detected automatically, so separate tests cover page titles, keyboard focus and layout at 320
  pixels. Lighthouse must score at least 90 for accessibility and best practices.
- **`@playwright/test` is pinned exactly**, because each version needs its matching browser.

## Consequences

- Good: covers the seams (CORS, routing, serialization, built assets) at no cost.
- Bad: dev sign-in replaces MSAL, so real Entra sign-in still needs a manual check.
- Bad: tests share one in-memory API and run in order. Each test must use its own posting.
- CI runs them on pull requests that change the app (`.github/workflows/e2e.yml`). Deploys do not
  wait for them, because everything reaches `master` through a pull request.
- `npm run screenshots` uses the same setup to redraw the images in the README.
