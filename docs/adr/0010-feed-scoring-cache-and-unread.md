# 10. Feed scoring cache, quota charging and unread semantics

- Status: Accepted
- Date: 2026-12-21

## Context and problem statement

Phase 2 slice 2 adds on-demand alignment scoring (`POST /feed/{matchId}/score`)
and an unread indicator. Scoring is an LLM call, so it must respect the same
daily generation quota (20 per signed-in user) and global budget ($1/day) as
the analyze flows (ADR 0003) without charging twice for the same question.
Unread state needs a per-user "last visit" with semantics that do not clear
themselves while the user is looking at the feed.

## Decision

- **Cache on the match document.** Each cached score is stored on the user's
  match, keyed by (posting `contentHash`, resume id, resume version). A hit
  returns `cached: true` and reserves nothing, so it works even when the
  daily quota or budget is exhausted. A posting edit (new content hash) or a
  resume edit (version bump) misses and is charged again. Only the latest
  score per resume is kept.
- **Charge like a generation.** A cache miss reserves one generation through
  the same admission path as resume suggestions/cover letters (budget first,
  then quota; 503/429 with `Retry-After`), records token usage, and releases
  the reservation if the provider fails or returns unusable JSON — the user
  never pays for output they did not get.
- **Structured output, validated.** The model must return one JSON object
  (`score`, `rationale`, `strengths`, `gaps`); it is parsed and clamped in
  the domain layer. Mock mode returns a deterministic keyword-overlap score
  flagged `demo: true`, so the full flow works with no API key.
- **Unread = created after last visit.** `lastFeedVisitAt` lives on the user
  document. `GET /feed` computes `unreadCount` and per-item `unread` against
  the previous visit, then stamps the visit — first page only, so paging does
  not clear flags mid-scroll. `markVisited=false` peeks without stamping
  (the nav badge). Dismissed matches never count as unread, and the default
  feed hides dismissed postings unless `status=dismissed` is requested.
- **Dismiss is the only user transition for now.** `POST /feed/{matchId}/dismiss`
  is idempotent and appends to status history. The saved/applied/…
  pipeline and its transition validation are Phase 3 (§10.1), not built here.
  (Extended by ADR 0012.)

## Consequences

- Good: repeat scoring is free and instant; spend protection is identical
  across every LLM feature; unread behaviour is explainable in one sentence.
- Bad: a cached score can go stale if the model or prompt improves (the
  posting or resume must change to refresh it); the visit stamp is a write
  on every first-page feed load, acceptable at this scale on the shared
  Cosmos throughput.
