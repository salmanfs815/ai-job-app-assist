# 7. Deterministic matching (no LLM cost)

- Status: Accepted
- Date: 2026-12-20

## Context and problem statement

Every ingested posting must be matched against each subscriber's criteria.
Using the LLM for this would cost money per posting per user, be
non-deterministic, and make the feed impossible to explain. The watcher already
has proven matching semantics for its standalone email digest.

## Decision

Matching is a pure, deterministic domain function with the same semantics as the
watcher's `MatchCriteria`:

- Include keywords: at least one must appear as a whole word (title only, or
  title or description). Empty means "everything".
- Exclude keywords: none may appear as a whole word in the title (descriptions
  would reject nearly every posting that mentions "our staff").
- Locations: at least one posting location must contain a wanted location,
  ignoring case and punctuation. Empty means "anywhere".
- Remote: `any`, or the exact workplace type required.

Whole-word matching means `java` does not match "JavaScript" and `intern` does
not match "internal". The rule is covered by a table of unit tests.

LLM scoring stays an on-demand, per-user action against a chosen resume
(Phase 2 feed slice), counted against the existing quotas — never part of
ingestion. Skill extraction, when it lands in Phase 3, follows the same
deterministic-first rule.

## Consequences

- Good: ingestion is free, fast, replayable and explainable; identical criteria
  behave identically in the watcher digest and the assistant feed.
- Bad: keyword matching cannot judge relevance beyond the words chosen; that is
  what the on-demand score is for.
