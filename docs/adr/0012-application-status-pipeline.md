# 12. Application status pipeline

- Status: Accepted
- Date: 2026-12-25

## Context and problem statement

ADR 0010 left dismiss as the only status a user could set and deferred the rest of the
pipeline. Users now need to track an application from first look to outcome, and Phase 3
insights (time to applied, status funnel) will be computed from that history, so the history
has to mean something.

## Decision

`PATCH /feed/{matchId}` with `{"status": ...}` moves a posting. The rules live in
`app/domain/postings.py`:

| From | To |
| --- | --- |
| new | saved, applied, dismissed |
| saved | applied, dismissed |
| applied | saved, interviewing, offer, rejected, dismissed |
| interviewing | applied, offer, rejected, dismissed |
| offer | interviewing, rejected, dismissed |
| rejected | applied, interviewing, dismissed |
| dismissed | only the status it was dismissed from |

- **Corrections are allowed, one step back.** People click the wrong thing, and companies reopen
  rejected applications. Nothing returns to `new`, which means "not acted on yet".
- **Stages after `applied` need `applied` first**, so the date someone applied is always recorded.
- **Dismiss is reversible.** Undo restores the earlier status, so an application dismissed by
  accident does not lose its place. `POST /feed/{matchId}/dismiss` still works and follows the
  same rules.
- **Repeating the current status is a no-op.** Any other move is a 409
  (`invalid_status_transition`).
- **The API tells clients what is allowed.** Every feed item carries `allowedStatuses`; the
  frontend renders that list and holds no copy of the rules.
- **Closed postings keep their status and history, and can still move.** Interviews continue
  after a listing is taken down.

No stored data changes: match documents have carried `status` and `history` since Phase 2.

## Consequences

- Good: one set of rules, tested for every pair of statuses, and a history that insights can use.
- Bad: corrections stay in the history. A consumer must decide which `applied` entry counts.
- Bad: match writes are last-write-wins, as they were for dismiss. A watcher update that lands
  within the same few milliseconds as a status change could overwrite it. Accepted at this
  scale; an ETag check on match documents would close the gap.
