# 15. Admin analytics from daily rollups

- Status: Accepted
- Date: 2026-12-25

## Context and problem statement

The owner needs to see whether the service is used, what the AI calls cost and whether limits turn
people away. ADR 0009 put these product questions in Cosmos rollups rather than in telemetry. The
API scales to zero, so nothing inside it can run a nightly job, and the per-user usage records that
such a job would read expire after 90 days.

## Decision

**Counts are written as things happen**, into one document per UTC day.

- **They live in the existing `usage` container**, partition `rollup`, id = date, kept 400 days. The
  container already holds daily documents with their own expiry, so there is no new container and no
  Terraform change. User IDs are GUIDs, so the partition name cannot clash.
- **Counted:** new accounts, active users, generations by users and guests, refusals by user limit,
  guest limit and budget, and watcher events applied or rejected.
- **Tokens, cost and total generations are not counted again.** The budget guard has stored them per
  day since Phase 1, so that history is available immediately. The new counts start at zero on the
  day this is released.
- **Increments use a Cosmos patch (`incr`)**, which the server applies atomically, so requests cannot
  overwrite each other's counts.
- **Recording is best effort.** A failure is logged and never fails the request it describes.
- **A person is counted as active once per UTC day**, using the `lastSeenAt` date already on the
  account plus an in-process check, because the app sends several requests at once after sign-in.
- **Only totals are stored and returned.** No user IDs, emails, IP hashes or content. Deleting an
  account does not change past totals.

**Access:** `GET /admin/analytics` requires the `Admin` app role from a validated user token. The
check is on the whole `/admin` router, so a route added later cannot miss it. Application tokens are
refused whatever roles they hold. The menu item in the app is only a shortcut.

**An outage is shown as an error.** The quota counters fall back to memory when Cosmos is down; the
admin page does not use that fallback, because the days would look unused.

## Alternatives considered

- **A new `rollups` container:** cleaner separation, but an infrastructure change for one small
  document a day.
- **Compute on the first admin view:** no write on each event, but refusals are not stored anywhere,
  and user records expire.
- **A scheduled job:** needs something outside the API to run and pay for.

## Consequences

- Good: a page view is two single-partition queries, one small count and one list of watched boards.
- Bad: each sign-in, generation, refusal and watcher batch costs one extra small write.
- Bad: the numbers are statistics, not an audit. Counts are lost if Cosmos fails at that moment, and
  someone who deletes their account and returns the same day counts twice.
- Bad: "once per day" relies on a single API replica, as the rate limiter does (ADR 0003).
