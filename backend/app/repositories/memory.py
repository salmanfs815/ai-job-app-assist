"""In-memory repositories used by tests, local development and as a degraded fallback."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from itertools import count
from typing import Any

from app.domain.postings import Match, Posting
from app.domain.resumes import Resume
from app.domain.rollups import DailyRollup, Metric
from app.domain.usage import UsageRecord
from app.domain.users import User
from app.domain.watchlist import Watchlist, WatchTarget
from app.repositories.base import ConcurrencyError


class InMemoryUsageRepository:
    """Mimics Cosmos optimistic concurrency with a monotonically increasing ETag."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, date], UsageRecord] = {}
        self._etags = count(1)

    def _next_etag(self) -> str:
        return f"etag-{next(self._etags)}"

    async def get(self, owner_id: str, day: date) -> UsageRecord | None:
        return self._records.get((owner_id, day))

    async def create(self, record: UsageRecord) -> UsageRecord:
        key = (record.owner_id, record.day)
        if key in self._records:
            raise ConcurrencyError("usage record already exists")
        stored = replace(record, etag=self._next_etag())
        self._records[key] = stored
        return stored

    async def replace(self, record: UsageRecord) -> UsageRecord:
        key = (record.owner_id, record.day)
        current = self._records.get(key)
        if current is None or current.etag != record.etag:
            raise ConcurrencyError("usage record was modified concurrently")
        stored = replace(record, etag=self._next_etag())
        self._records[key] = stored
        return stored

    async def list_days(self, owner_id: str, first: date, last: date) -> list[UsageRecord]:
        return [record for (owner, day), record in self._records.items() if owner == owner_id and first <= day <= last]

    async def delete_for_owner(self, owner_id: str) -> int:
        keys = [key for key in self._records if key[0] == owner_id]
        for key in keys:
            del self._records[key]
        return len(keys)


class InMemoryRollupRepository:
    def __init__(self) -> None:
        self._days: dict[date, Counter[Metric]] = {}

    async def increment(self, day: date, counts: Mapping[Metric, int]) -> None:
        self._days.setdefault(day, Counter()).update(counts)

    async def list_days(self, first: date, last: date) -> list[DailyRollup]:
        return [DailyRollup(day, dict(counts)) for day, counts in self._days.items() if first <= day <= last]


class InMemoryResultsRepository:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []

    async def save_resume_suggestions(
        self,
        *,
        user_id: str | None,
        resume_text: str,
        job_description_text: str,
        tone: str,
        generated_markdown: str,
    ) -> None:
        self.items.append(
            {
                "type": "resume_suggestions",
                "userId": user_id,
                "resume_text": resume_text,
                "job_description_text": job_description_text,
                "tone": tone,
                "generated_markdown": generated_markdown,
            }
        )

    async def save_cover_letter(
        self,
        *,
        user_id: str | None,
        company_name: str,
        role_title: str,
        tone: str,
        generated_text: str,
    ) -> None:
        self.items.append(
            {
                "type": "cover_letter",
                "userId": user_id,
                "company_name": company_name,
                "role_title": role_title,
                "tone": tone,
                "generated_text": generated_text,
            }
        )

    async def delete_for_user(self, user_id: str) -> int:
        before = len(self.items)
        self.items = [item for item in self.items if item.get("userId") != user_id]
        return before - len(self.items)


class NoopResultsRepository:
    """Used when persistence is disabled: results are streamed to the client and forgotten."""

    async def save_resume_suggestions(self, **_: Any) -> None:
        return None

    async def save_cover_letter(self, **_: Any) -> None:
        return None

    async def delete_for_user(self, user_id: str) -> int:
        return 0


class InMemoryUserRepository:
    def __init__(self) -> None:
        self._users: dict[str, User] = {}

    async def get(self, user_id: str) -> User | None:
        return self._users.get(user_id)

    async def upsert(self, user: User) -> User:
        self._users[user.id] = user
        return user

    async def delete(self, user_id: str) -> bool:
        return self._users.pop(user_id, None) is not None

    async def count(self) -> int:
        return len(self._users)


class InMemoryResumeRepository:
    def __init__(self) -> None:
        self._resumes: dict[tuple[str, str], Resume] = {}

    async def list_for_user(self, user_id: str) -> list[Resume]:
        return [resume for (owner, _), resume in self._resumes.items() if owner == user_id]

    async def get(self, user_id: str, resume_id: str) -> Resume | None:
        return self._resumes.get((user_id, resume_id))

    async def upsert(self, resume: Resume) -> Resume:
        self._resumes[(resume.user_id, resume.id)] = resume
        return resume

    async def delete(self, user_id: str, resume_id: str) -> bool:
        return self._resumes.pop((user_id, resume_id), None) is not None

    async def delete_for_user(self, user_id: str) -> int:
        keys = [key for key in self._resumes if key[0] == user_id]
        for key in keys:
            del self._resumes[key]
        return len(keys)


class InMemoryWatchlistRepository:
    def __init__(self) -> None:
        self._watchlists: dict[str, Watchlist] = {}

    async def get(self, user_id: str) -> Watchlist | None:
        return self._watchlists.get(user_id)

    async def upsert(self, watchlist: Watchlist) -> Watchlist:
        self._watchlists[watchlist.user_id] = watchlist
        return watchlist

    async def delete_for_user(self, user_id: str) -> int:
        return 1 if self._watchlists.pop(user_id, None) is not None else 0


class InMemoryTargetRepository:
    def __init__(self) -> None:
        self._targets: dict[str, WatchTarget] = {}

    async def get(self, target_key: str) -> WatchTarget | None:
        return self._targets.get(target_key)

    async def upsert(self, target: WatchTarget) -> WatchTarget:
        self._targets[target.target_key] = target
        return target

    async def delete(self, target_key: str) -> bool:
        return self._targets.pop(target_key, None) is not None

    async def list_all(self) -> list[WatchTarget]:
        return list(self._targets.values())


class InMemoryPostingRepository:
    def __init__(self) -> None:
        self._postings: dict[str, Posting] = {}

    async def get(self, target_key: str, posting_key: str) -> Posting | None:
        posting = self._postings.get(posting_key)
        return posting if posting is not None and posting.target_key == target_key else None

    async def upsert(self, posting: Posting) -> Posting:
        self._postings[posting.key] = posting
        return posting

    async def list_for_target(self, target_key: str) -> list[Posting]:
        return [posting for posting in self._postings.values() if posting.target_key == target_key]


class InMemoryMatchRepository:
    def __init__(self) -> None:
        self._matches: dict[tuple[str, str], Match] = {}

    async def get(self, user_id: str, posting_key: str) -> Match | None:
        return self._matches.get((user_id, posting_key))

    async def upsert(self, match: Match) -> Match:
        self._matches[(match.user_id, match.posting_key)] = match
        return match

    async def list_for_posting(self, posting_key: str) -> list[Match]:
        return [match for (_, key), match in self._matches.items() if key == posting_key]

    async def list_for_user(self, user_id: str) -> list[Match]:
        return [match for (owner, _), match in self._matches.items() if owner == user_id]

    async def delete_for_user(self, user_id: str) -> int:
        keys = [key for key in self._matches if key[0] == user_id]
        for key in keys:
            del self._matches[key]
        return len(keys)


class InMemoryProcessedEventRepository:
    def __init__(self) -> None:
        self._event_ids: set[str] = set()

    async def exists(self, event_id: str) -> bool:
        return event_id in self._event_ids

    async def record(self, event_id: str, *, ttl_seconds: int) -> bool:
        if event_id in self._event_ids:
            return False
        self._event_ids.add(event_id)
        return True
