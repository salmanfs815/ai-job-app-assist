# 14. Personal insights computed on request

- Status: Accepted
- Date: 2026-12-25

## Context and problem statement

Users want to see what their watchlist turns up, how their applications are going, and which
skills their matched postings ask for that their resume does not mention. The numbers must be
explainable and free: no LLM call (ADR 0007), no new storage, no quota charge.

## Decision

`GET /insights` reads the signed-in user's matches and computes everything in pure functions
(`app/domain/insights.py`, `app/domain/skills.py`). Nothing is stored.

- **Weeks start on Monday in UTC.** The last 12 are always returned, empty ones included, so the
  chart does not hide a quiet week. The API does not know the user's time zone, so a match late
  on a Sunday can fall in the neighbouring week.
- **The funnel is cumulative.** A posting counts in the stage it reached and every stage before
  it, so an interview also counts as applied, and as saved even if that step was skipped.
  Rejected and dismissed are outcomes and do not undo progress.
- **Corrections do not count.** ADR 0012 keeps an "applied" clicked by mistake in the history.
  The latest pipeline status says how far a posting got, and an "applied" that was later taken
  back is ignored. If someone applies again, the later date counts.
- **Days to applied run from the match, not from the board's publication date**, and are
  summarized by the median, so one forgotten posting does not distort the number.
- **Skills come from a fixed dictionary** of 75 names and their aliases, matched as whole
  words. Go, React, Rust, Spring, Swift and REST are also everyday words, so they count only when
  capitalized (REST only in capitals), and not in phrases such as "Go to market" or "Spring 2027".
- **Skill gaps compare the default resume with the newest 100 postings** that are not dismissed.
  Descriptions live on the posting, so each costs one point read; the limit keeps the cost of a
  page view bounded. The page states how many postings were used.
- **Charts use Recharts, and each has the same numbers as a table.** The drawing is hidden from
  assistive technology because the table is the accessible version.

## Alternatives considered

- **Extract skills with the LLM:** better recall, but it costs money, varies between runs, and
  cannot be explained to the user.
- **Store skills on postings at ingestion:** cheaper page views, but every dictionary change
  would need a backfill. Worth revisiting if the read cost shows up.

## Consequences

- Good: free of LLM cost, always up to date, and every number can be traced to a match.
- Bad: a skill missing from the dictionary is invisible, and a sentence that starts with an
  everyday word such as "Swift" or "Spring" can still be miscounted. The page says "matched by keyword".
- Bad: each view reads all of the user's matches and up to 100 postings.
