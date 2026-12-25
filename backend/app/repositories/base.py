"""Repository interfaces.

Services depend on these protocols only. Each has an in-memory implementation
(tests, local mode) and a Cosmos DB implementation.
"""

from collections.abc import Mapping
from datetime import date
from typing import Protocol

from app.domain.postings import Match, Posting
from app.domain.resumes import Resume
from app.domain.rollups import DailyRollup, Metric
from app.domain.usage import UsageRecord
from app.domain.users import User
from app.domain.watchlist import Watchlist, WatchTarget


class RepositoryError(Exception):
    """Base class for persistence failures."""


class ConcurrencyError(RepositoryError):
    """The document changed (or appeared) since it was read; re-read and retry."""


class RepositoryUnavailableError(RepositoryError):
    """The backing store could not be reached or is not provisioned."""


class UsageRepository(Protocol):
    async def get(self, owner_id: str, day: date) -> UsageRecord | None: ...

    async def create(self, record: UsageRecord) -> UsageRecord:
        """Insert a new record. Raises ``ConcurrencyError`` if one already exists."""
        ...

    async def replace(self, record: UsageRecord) -> UsageRecord:
        """Replace using ``record.etag``. Raises ``ConcurrencyError`` on a mismatch."""
        ...

    async def list_days(self, owner_id: str, first: date, last: date) -> list[UsageRecord]:
        """The owner's records from ``first`` to ``last`` inclusive; days without one are absent."""
        ...

    async def delete_for_owner(self, owner_id: str) -> int: ...


class RollupRepository(Protocol):
    async def increment(self, day: date, counts: Mapping[Metric, int]) -> None:
        """Add to a day's counts, atomically, creating the day if needed."""
        ...

    async def list_days(self, first: date, last: date) -> list[DailyRollup]: ...


class ResultsRepository(Protocol):
    async def save_resume_suggestions(
        self,
        *,
        user_id: str | None,
        resume_text: str,
        job_description_text: str,
        tone: str,
        generated_markdown: str,
    ) -> None: ...

    async def save_cover_letter(
        self,
        *,
        user_id: str | None,
        company_name: str,
        role_title: str,
        tone: str,
        generated_text: str,
    ) -> None: ...

    async def delete_for_user(self, user_id: str) -> int: ...


class UserRepository(Protocol):
    async def get(self, user_id: str) -> User | None: ...

    async def upsert(self, user: User) -> User: ...

    async def count(self) -> int: ...

    async def delete(self, user_id: str) -> bool: ...


class ResumeRepository(Protocol):
    async def list_for_user(self, user_id: str) -> list[Resume]: ...

    async def get(self, user_id: str, resume_id: str) -> Resume | None: ...

    async def upsert(self, resume: Resume) -> Resume: ...

    async def delete(self, user_id: str, resume_id: str) -> bool: ...

    async def delete_for_user(self, user_id: str) -> int: ...


class WatchlistRepository(Protocol):
    async def get(self, user_id: str) -> Watchlist | None: ...

    async def upsert(self, watchlist: Watchlist) -> Watchlist: ...

    async def delete_for_user(self, user_id: str) -> int: ...


class TargetRepository(Protocol):
    """Boards and their subscribers; the source for GET /internal/watch-targets."""

    async def get(self, target_key: str) -> WatchTarget | None: ...

    async def upsert(self, target: WatchTarget) -> WatchTarget: ...

    async def delete(self, target_key: str) -> bool: ...

    async def list_all(self) -> list[WatchTarget]: ...


class PostingRepository(Protocol):
    async def get(self, target_key: str, posting_key: str) -> Posting | None: ...

    async def upsert(self, posting: Posting) -> Posting: ...

    async def list_for_target(self, target_key: str) -> list[Posting]:
        """Every stored posting for one board (one partition; re-matching only)."""
        ...


class MatchRepository(Protocol):
    async def get(self, user_id: str, posting_key: str) -> Match | None: ...

    async def upsert(self, match: Match) -> Match: ...

    async def list_for_posting(self, posting_key: str) -> list[Match]:
        """Every user's match for one posting (cross-partition; ingestion only)."""
        ...

    async def list_for_user(self, user_id: str) -> list[Match]: ...

    async def delete_for_user(self, user_id: str) -> int: ...


class ProcessedEventRepository(Protocol):
    """Idempotency keys for ingested events, kept with a 30-day TTL."""

    async def exists(self, event_id: str) -> bool: ...

    async def record(self, event_id: str, *, ttl_seconds: int) -> bool:
        """Insert the key; False when it was already recorded (a concurrent replay)."""
        ...
