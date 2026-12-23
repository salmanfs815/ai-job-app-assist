# 11. Re-match stored postings when the watchlist changes

- Status: Accepted
- Date: 2026-12-23

## Context and problem statement

Matching originally ran only at ingestion (ADR 0007). A posting filtered out
by a user's criteria at ingestion time never reached their feed, even after
they loosened or cleared those criteria: the watcher only sends
created/updated/closed events, so an unchanged posting is never re-sent.
The same gap hit a user adding a board another user already watched — its
existing postings were stored but produced no matches for the new subscriber.
Observed live on 2026-12-23: criteria cleared, feed stayed empty.

The owner asked for the next watcher run to re-evaluate the whole board
against new criteria. That would need a contract change (a resend/backfill
signal) and watcher work, even though the assistant already stores every
ingested posting.

## Decision

Re-match in the assistant, at the moment the watchlist changes — sooner than
the next watcher run and with no contract change:

- Saving criteria re-evaluates stored postings for every watched board;
  adding a company re-evaluates that board. Both run synchronously in the
  watchlist request, against the user's current criteria.
- Additions only. An existing match in any status (dismissed included) is
  left untouched, so dismissed postings never resurface and no duplicates
  are created (match ids are deterministic per user + posting).
- Tightening criteria never removes or hides existing matches, consistent
  with ingestion refreshing snapshots without deleting user history.
- Closed postings never create new matches; joining a board does not surface
  dead jobs. Existing matches for since-closed postings are unaffected.
- New matches are stamped at re-match time, so they arrive unread at the top
  of the feed (ADR 0010 unread semantics).
- Idempotent: re-saving unchanged criteria is a no-op, and if a re-match
  fails part-way (the watchlist itself is already saved), saving again heals
  it. Work is bounded by the 50-company cap — one partition query per
  affected board (postings are partitioned by targetKey) plus the user's
  existing matches loaded once.

## Consequences

- Good: loosening criteria or joining a known board fills the feed
  immediately; no watcher change, no resend traffic, deterministic matching
  semantics unchanged.
- Bad: a criteria save over many large boards does that scanning work inside
  the request. Acceptable at current scale (≤50 boards, one partition each);
  revisit with a background job if board sizes or user counts grow.
- Bad: matches created by re-match look "new" even if the posting is old.
  That is deliberate — they are new to this user — but feed date filters use
  match creation time, so an old posting can appear under "matched today".
