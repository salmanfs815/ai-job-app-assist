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
    # Cached alignment score per resume id; populated by the feed scoring slice.
    scores: tuple[tuple[str, float], ...] = ()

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
