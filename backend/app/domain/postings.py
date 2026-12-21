"""Postings ingested from the watcher and per-user matches against them."""

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from app.domain.watchlist import Platform, RemoteType


class EventType(StrEnum):
    CREATED = "posting.created"
    UPDATED = "posting.updated"
    CLOSED = "posting.closed"


class MatchStatus(StrEnum):
    NEW = "new"
    SAVED = "saved"
    APPLIED = "applied"
    INTERVIEWING = "interviewing"
    OFFER = "offer"
    REJECTED = "rejected"
    DISMISSED = "dismissed"


@dataclass(frozen=True, slots=True)
class Compensation:
    min: float | None = None
    max: float | None = None
    currency: str | None = None
    interval: str | None = None


@dataclass(frozen=True, slots=True)
class Posting:
    """Latest known state of one posting. ``key`` is ``platform:token:externalId``."""

    key: str
    platform: Platform
    token: str
    external_id: str
    company: str | None = None
    title: str | None = None
    locations: tuple[str, ...] = ()
    remote: RemoteType = RemoteType.UNKNOWN
    department: str | None = None
    employment_type: str | None = None
    compensation: Compensation | None = None
    url: str | None = None
    apply_url: str | None = None
    description_text: str | None = None
    published_at: datetime | None = None
    updated_at: datetime | None = None
    content_hash: str | None = None
    closed: bool = False
    last_event_at: datetime | None = None

    @property
    def target_key(self) -> str:
        return f"{self.platform.value}:{self.token}"

    def closed_at(self, occurred_at: datetime) -> "Posting":
        return replace(self, closed=True, last_event_at=occurred_at)


@dataclass(frozen=True, slots=True)
class StatusChange:
    status: MatchStatus
    at: datetime


@dataclass(frozen=True, slots=True)
class CachedScore:
    """One alignment score, cached on the match.

    The cache key is (``content_hash``, ``resume_id``, ``resume_version``): a posting
    edit that changes its content hash, or a resume edit that bumps its version,
    misses the cache and is scored (and charged) again; anything else is free.
    ``demo`` marks deterministic mock-mode scores so the UI can label them.
    """

    resume_id: str
    resume_version: int
    content_hash: str
    score: int
    rationale: str
    strengths: tuple[str, ...]
    gaps: tuple[str, ...]
    scored_at: datetime
    demo: bool = False


@dataclass(frozen=True, slots=True)
class Match:
    """One user's match against one posting, with a denormalized snapshot for the feed.

    ``id`` is deterministic (``userId`` partition, posting key as id) so re-ingesting
    the same posting can never create a second match for the same user.
    """

    user_id: str
    posting_key: str
    target_key: str
    title: str | None
    company: str | None
    locations: tuple[str, ...]
    url: str | None
    status: MatchStatus
    history: tuple[StatusChange, ...]
    created_at: datetime
    updated_at: datetime
    posting_closed: bool = False
    scores: tuple[CachedScore, ...] = ()

    @property
    def id(self) -> str:
        return self.posting_key

    @classmethod
    def from_posting(cls, user_id: str, posting: Posting, now: datetime) -> "Match":
        return cls(
            user_id=user_id,
            posting_key=posting.key,
            target_key=posting.target_key,
            title=posting.title,
            company=posting.company,
            locations=posting.locations,
            url=posting.url,
            status=MatchStatus.NEW,
            history=(StatusChange(MatchStatus.NEW, now),),
            created_at=now,
            updated_at=now,
            posting_closed=posting.closed,
        )

    def refreshed(self, posting: Posting, now: datetime) -> "Match":
        """Refresh the snapshot from an updated posting; status and history are kept."""
        return replace(
            self,
            title=posting.title,
            company=posting.company,
            locations=posting.locations,
            url=posting.url,
            posting_closed=posting.closed,
            updated_at=now,
        )

    def marked_closed(self, now: datetime) -> "Match":
        return replace(self, posting_closed=True, updated_at=now)

    def dismissed(self, now: datetime) -> "Match":
        """Dismiss from the feed. Idempotent: a second dismiss adds no history.

        The full application-status pipeline (saved/applied/…) is Phase 3; for now
        dismiss is the only user-driven transition and is allowed from any status.
        """
        if self.status is MatchStatus.DISMISSED:
            return self
        return replace(
            self,
            status=MatchStatus.DISMISSED,
            history=(*self.history, StatusChange(MatchStatus.DISMISSED, now)),
            updated_at=now,
        )

    def cached_score(self, *, resume_id: str, resume_version: int, content_hash: str) -> CachedScore | None:
        for cached in self.scores:
            if (
                cached.resume_id == resume_id
                and cached.resume_version == resume_version
                and cached.content_hash == content_hash
            ):
                return cached
        return None

    def with_score(self, score: CachedScore) -> "Match":
        """Store a score, replacing any older entry for the same resume."""
        kept = tuple(cached for cached in self.scores if cached.resume_id != score.resume_id)
        return replace(self, scores=(*kept, score), updated_at=score.scored_at)

    @property
    def latest_score(self) -> CachedScore | None:
        return max(self.scores, key=lambda cached: cached.scored_at, default=None)
