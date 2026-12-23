"""Cosmos watchlist/posting/match repositories against a fake SDK container."""

from datetime import UTC, datetime
from typing import Any

import pytest
from azure.cosmos.exceptions import CosmosResourceExistsError, CosmosResourceNotFoundError

from app.domain.postings import Match, Posting
from app.domain.watchlist import CompanyBoard, MatchCriteria, Platform, Region, Watchlist, WatchTarget
from app.repositories.base import RepositoryUnavailableError
from app.repositories.cosmos_watchlist import (
    CosmosMatchRepository,
    CosmosPostingRepository,
    CosmosProcessedEventRepository,
    CosmosTargetRepository,
    CosmosWatchlistRepository,
)

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
BOARD = CompanyBoard(platform=Platform.LEVER, token="acme", region=Region.EU, company_name="Acme")


class FakeContainer:
    def __init__(self, partition_key: str) -> None:
        self.partition_key = partition_key
        self.items: dict[tuple[str, str], dict[str, Any]] = {}
        self.missing = False

    def _check(self) -> None:
        if self.missing:
            error = CosmosResourceNotFoundError(message="Owner resource does not exist")
            error.sub_status = 1003
            raise error

    def read_item(self, item: str, partition_key: str) -> dict[str, Any]:
        self._check()
        try:
            return dict(self.items[(partition_key, item)])
        except KeyError:
            raise CosmosResourceNotFoundError(message="Entity does not exist") from None

    def create_item(self, body: dict[str, Any]) -> dict[str, Any]:
        self._check()
        if (body[self.partition_key], body["id"]) in self.items:
            raise CosmosResourceExistsError(message="Conflict")
        self.items[(body[self.partition_key], body["id"])] = dict(body)
        return dict(body)

    def upsert_item(self, body: dict[str, Any]) -> dict[str, Any]:
        self._check()
        self.items[(body[self.partition_key], body["id"])] = dict(body)
        return dict(body)

    def delete_item(self, item: str, partition_key: str) -> None:
        self._check()
        if self.items.pop((partition_key, item), None) is None:
            raise CosmosResourceNotFoundError(message="Entity does not exist")

    def query_items(self, query: str, parameters: list[dict[str, Any]], **options: Any) -> list[dict[str, Any]]:
        self._check()
        if not parameters:
            return [dict(item) for item in self.items.values()]
        value = parameters[0]["value"]
        field = "postingKey" if "postingKey" in query else "userId"
        return [dict(item) for item in self.items.values() if item.get(field) == value]


class FakeContainers:
    def __init__(self, **containers: FakeContainer) -> None:
        self._containers = containers

    def container(self, name: str) -> FakeContainer:
        return self._containers[name]


def repo(cls: Any, name: str, partition_key: str) -> tuple[Any, FakeContainer]:
    container = FakeContainer(partition_key)
    return cls(FakeContainers(**{name: container}), name), container


async def test_watchlist_round_trip() -> None:
    repository, _ = repo(CosmosWatchlistRepository, "watchlists", "userId")
    watchlist = Watchlist(
        user_id="alice",
        companies=(BOARD,),
        criteria=MatchCriteria(include_keywords=("backend",), locations=("Vancouver",)),
        updated_at=NOW,
    )
    await repository.upsert(watchlist)
    assert await repository.get("alice") == watchlist
    assert await repository.get("bob") is None
    assert await repository.delete_for_user("alice") == 1


async def test_target_round_trip_and_list() -> None:
    repository, _ = repo(CosmosTargetRepository, "targets", "targetKey")
    target = WatchTarget(board=BOARD, user_ids=("alice", "bob"))
    await repository.upsert(target)
    assert await repository.get("lever:acme") == target
    assert await repository.list_all() == [target]
    assert await repository.delete("lever:acme") is True
    assert await repository.list_all() == []


async def test_posting_and_match_round_trip() -> None:
    postings, _ = repo(CosmosPostingRepository, "postings", "targetKey")
    matches, _ = repo(CosmosMatchRepository, "matches", "userId")
    posting = Posting(
        key="lever:acme:1",
        platform=Platform.LEVER,
        token="acme",
        external_id="1",
        company="Acme",
        title="Backend Engineer",
        locations=("Remote - Canada",),
        url="https://jobs.lever.co/acme/1",
        published_at=NOW,
    )
    await postings.upsert(posting)
    assert await postings.get("lever:acme", "lever:acme:1") == posting
    assert await postings.list_for_target("lever:acme") == [posting]

    match = Match.from_posting("alice", posting, NOW)
    await matches.upsert(match)
    assert await matches.get("alice", "lever:acme:1") == match
    assert await matches.list_for_posting("lever:acme:1") == [match]
    assert await matches.list_for_user("alice") == [match]
    assert await matches.delete_for_user("alice") == 1


async def test_processed_events_are_insert_once_with_ttl() -> None:
    repository, container = repo(CosmosProcessedEventRepository, "processedEvents", "eventId")
    assert await repository.exists("evt-1") is False
    assert await repository.record("evt-1", ttl_seconds=123) is True
    assert container.items[("evt-1", "evt-1")]["ttl"] == 123
    assert await repository.exists("evt-1") is True
    assert await repository.record("evt-1", ttl_seconds=123) is False


async def test_missing_container_is_unavailable_not_empty() -> None:
    repository, container = repo(CosmosWatchlistRepository, "watchlists", "userId")
    container.missing = True
    with pytest.raises(RepositoryUnavailableError):
        await repository.get("alice")


async def test_match_cached_score_round_trip_and_legacy_scores() -> None:
    from app.domain.postings import CachedScore

    matches, container = repo(CosmosMatchRepository, "matches", "userId")
    posting = Posting(
        key="lever:acme:2",
        platform=Platform.LEVER,
        token="acme",
        external_id="2",
        title="Backend Engineer",
    )
    score = CachedScore(
        resume_id="r1",
        resume_version=2,
        content_hash="abc",
        score=82,
        rationale="Strong overlap.",
        strengths=("Python",),
        gaps=("Kubernetes",),
        scored_at=NOW,
        demo=True,
    )
    match = Match.from_posting("alice", posting, NOW).with_score(score)
    await matches.upsert(match)
    assert await matches.get("alice", "lever:acme:2") == match

    # Slice-1 documents carried a bare {resumeId: score} map; they still load.
    document = container.items[("alice", "lever:acme:2")]
    document.pop("scoreCache")
    document["scores"] = {"r1": 71.0}
    loaded = await matches.get("alice", "lever:acme:2")
    assert loaded is not None
    assert loaded.scores[0].score == 71
    assert loaded.cached_score(resume_id="r1", resume_version=2, content_hash="abc") is None
