# 5. The watcher pushes postings to the API instead of sharing a database

- Status: Accepted
- Date: 2026-12-20

## Context and problem statement

Phase 2 connects the job-posting watcher (which polls Greenhouse, Lever and Ashby
boards, deduplicates and detects closures) with this API (which owns users,
watchlists and per-user matching). The two services need a boundary: shared
database, the assistant polling the watcher, or the watcher pushing change
events to the assistant.

## Decision

The watcher pushes posting change events to `POST /internal/postings:batch` and
pulls the union of watched boards from `GET /internal/watch-targets`, exactly as
specified in the shared contract (`contracts/watcher-assistant.openapi.yaml`,
kept identical in both repositories and validated by contract tests).

- Events are `posting.created` / `posting.updated` / `posting.closed`, at most
  100 per batch, with per-event `applied` / `duplicate` / `rejected` results.
- Ingestion is idempotent by `eventId` (`processedEvents` container, 30-day TTL),
  so the watcher's at-least-once outbox delivery is safe to replay.
- Authentication is HMAC request signing (ADR 0006); user tokens are not accepted
  on internal endpoints.
- The watcher knows nothing about users. Matching happens here, against each
  subscriber's criteria, writing one match per user per posting (deterministic
  match id, so replays cannot duplicate matches). `posting.closed` marks matches
  as no longer listed and never deletes user history.

## Consequences

- Good: each service owns its data and can deploy independently; the contract is
  small, versioned in both repos, and testable without the other service running.
- Good: closure detection stays in the watcher, which is the only side that knows
  whether a board fetch was complete.
- Bad: two copies of posting state (watcher's Postgres, this API's `postings`
  container) that converge through events rather than transactions.
- Bad: the board identity (`platform:token`) excludes the Lever region, matching
  the watcher's target key; the same Lever slug in both regions would collide.
  Accepted for now and recorded here so it is a decision, not an accident.
