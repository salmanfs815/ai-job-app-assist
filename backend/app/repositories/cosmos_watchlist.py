"""Cosmos DB repositories for watchlists, targets, postings, matches and processed events.

Partition keys follow the brief: ``watchlists`` /userId, ``targets`` /targetKey,
``postings`` /targetKey (id = posting key), ``matches`` /userId,
``processedEvents`` /eventId with a per-document TTL.
"""

from datetime import datetime
from typing import Any

from azure.cosmos import ContainerProxy
from azure.cosmos.exceptions import CosmosResourceExistsError, CosmosResourceNotFoundError

from app.domain.postings import CachedScore, Compensation, Match, MatchStatus, Posting, StatusChange
from app.domain.watchlist import (
    CompanyBoard,
    MatchCriteria,
    Platform,
    Region,
    RemotePreference,
    RemoteType,
    Watchlist,
    WatchTarget,
)
from app.repositories.base import RepositoryUnavailableError
from app.repositories.cosmos import CosmosContainers, is_missing_container, run_blocking


class _CosmosRepository:
    def __init__(self, containers: CosmosContainers, container_name: str) -> None:
        self._containers = containers
        self._name = container_name

    @property
    def _container(self) -> ContainerProxy:
        return self._containers.container(self._name)

    def _unavailable(self, exc: CosmosResourceNotFoundError) -> RepositoryUnavailableError:
        return RepositoryUnavailableError(f"Cosmos container '{self._name}' does not exist")

    async def _read(self, item: str, partition_key: str) -> dict[str, Any] | None:
        try:
            document: dict[str, Any] = await run_blocking(
                lambda: self._container.read_item(item=item, partition_key=partition_key)
            )
        except CosmosResourceNotFoundError as exc:
            if is_missing_container(exc):
                raise self._unavailable(exc) from exc
            return None
        return document

    async def _upsert(self, document: dict[str, Any]) -> dict[str, Any]:
        try:
            stored: dict[str, Any] = await run_blocking(lambda: self._container.upsert_item(body=document))
        except CosmosResourceNotFoundError as exc:
            raise self._unavailable(exc) from exc
        return stored

    async def _delete(self, item: str, partition_key: str) -> bool:
        try:
            await run_blocking(lambda: self._container.delete_item(item=item, partition_key=partition_key))
        except CosmosResourceNotFoundError as exc:
            if is_missing_container(exc):
                raise self._unavailable(exc) from exc
            return False
        return True

    async def _query(
        self, query: str, parameters: list[dict[str, Any]], partition_key: str | None = None
    ) -> list[dict[str, Any]]:
        def run() -> list[dict[str, Any]]:
            if partition_key is None:
                return list(
                    self._container.query_items(query=query, parameters=parameters, enable_cross_partition_query=True)
                )
            return list(self._container.query_items(query=query, parameters=parameters, partition_key=partition_key))

        try:
            return await run_blocking(run)
        except CosmosResourceNotFoundError as exc:
            raise self._unavailable(exc) from exc


def _board_to_document(board: CompanyBoard) -> dict[str, Any]:
    return {
        "platform": board.platform.value,
        "token": board.token,
        "region": board.region.value,
        "companyName": board.company_name,
    }


def _board_from_document(document: dict[str, Any]) -> CompanyBoard:
    return CompanyBoard(
        platform=Platform(document["platform"]),
        token=document["token"],
        region=Region(document.get("region", "global")),
        company_name=document.get("companyName"),
    )


def _criteria_to_document(criteria: MatchCriteria) -> dict[str, Any]:
    return {
        "includeKeywords": list(criteria.include_keywords),
        "excludeKeywords": list(criteria.exclude_keywords),
        "titleOnly": criteria.title_only,
        "locations": list(criteria.locations),
        "remote": criteria.remote.value,
    }


def _criteria_from_document(document: dict[str, Any]) -> MatchCriteria:
    return MatchCriteria(
        include_keywords=tuple(document.get("includeKeywords", [])),
        exclude_keywords=tuple(document.get("excludeKeywords", [])),
        title_only=bool(document.get("titleOnly", False)),
        locations=tuple(document.get("locations", [])),
        remote=RemotePreference(document.get("remote", "any")),
    )


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _parse(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class CosmosWatchlistRepository(_CosmosRepository):
    async def get(self, user_id: str) -> Watchlist | None:
        document = await self._read(user_id, user_id)
        if document is None:
            return None
        return Watchlist(
            user_id=document["userId"],
            companies=tuple(_board_from_document(c) for c in document.get("companies", [])),
            criteria=_criteria_from_document(document.get("criteria", {})),
            updated_at=_parse(document.get("updatedAt")),
        )

    async def upsert(self, watchlist: Watchlist) -> Watchlist:
        await self._upsert(
            {
                "id": watchlist.user_id,
                "userId": watchlist.user_id,
                "companies": [_board_to_document(c) for c in watchlist.companies],
                "criteria": _criteria_to_document(watchlist.criteria),
                "updatedAt": _iso(watchlist.updated_at),
            }
        )
        return watchlist

    async def delete_for_user(self, user_id: str) -> int:
        return 1 if await self._delete(user_id, user_id) else 0


class CosmosTargetRepository(_CosmosRepository):
    async def get(self, target_key: str) -> WatchTarget | None:
        document = await self._read(target_key, target_key)
        return self._from_document(document) if document is not None else None

    async def upsert(self, target: WatchTarget) -> WatchTarget:
        await self._upsert(
            {
                "id": target.target_key,
                "targetKey": target.target_key,
                "board": _board_to_document(target.board),
                "userIds": list(target.user_ids),
            }
        )
        return target

    async def delete(self, target_key: str) -> bool:
        return await self._delete(target_key, target_key)

    async def list_all(self) -> list[WatchTarget]:
        documents = await self._query("SELECT * FROM c", [])
        return [self._from_document(document) for document in documents]

    @staticmethod
    def _from_document(document: dict[str, Any]) -> WatchTarget:
        return WatchTarget(
            board=_board_from_document(document["board"]),
            user_ids=tuple(document.get("userIds", [])),
        )


class CosmosPostingRepository(_CosmosRepository):
    async def get(self, target_key: str, posting_key: str) -> Posting | None:
        document = await self._read(posting_key, target_key)
        return self._from_document(document) if document is not None else None

    async def list_for_target(self, target_key: str) -> list[Posting]:
        # Postings are partitioned by targetKey, so this stays in one partition.
        documents = await self._query("SELECT * FROM c", [], partition_key=target_key)
        return [self._from_document(document) for document in documents]

    async def upsert(self, posting: Posting) -> Posting:
        compensation = posting.compensation
        await self._upsert(
            {
                "id": posting.key,
                "targetKey": posting.target_key,
                "platform": posting.platform.value,
                "token": posting.token,
                "externalId": posting.external_id,
                "company": posting.company,
                "title": posting.title,
                "locations": list(posting.locations),
                "remote": posting.remote.value,
                "department": posting.department,
                "employmentType": posting.employment_type,
                "compensation": None
                if compensation is None
                else {
                    "min": compensation.min,
                    "max": compensation.max,
                    "currency": compensation.currency,
                    "interval": compensation.interval,
                },
                "url": posting.url,
                "applyUrl": posting.apply_url,
                "descriptionText": posting.description_text,
                "publishedAt": _iso(posting.published_at),
                "updatedAt": _iso(posting.updated_at),
                "contentHash": posting.content_hash,
                "closed": posting.closed,
                "lastEventAt": _iso(posting.last_event_at),
            }
        )
        return posting

    @staticmethod
    def _from_document(document: dict[str, Any]) -> Posting:
        pay = document.get("compensation")
        return Posting(
            key=document["id"],
            platform=Platform(document["platform"]),
            token=document["token"],
            external_id=document["externalId"],
            company=document.get("company"),
            title=document.get("title"),
            locations=tuple(document.get("locations", [])),
            remote=RemoteType(document.get("remote", "unknown")),
            department=document.get("department"),
            employment_type=document.get("employmentType"),
            compensation=None
            if not pay
            else Compensation(
                min=pay.get("min"), max=pay.get("max"), currency=pay.get("currency"), interval=pay.get("interval")
            ),
            url=document.get("url"),
            apply_url=document.get("applyUrl"),
            description_text=document.get("descriptionText"),
            published_at=_parse(document.get("publishedAt")),
            updated_at=_parse(document.get("updatedAt")),
            content_hash=document.get("contentHash"),
            closed=bool(document.get("closed", False)),
            last_event_at=_parse(document.get("lastEventAt")),
        )


def _score_to_document(score: CachedScore) -> dict[str, Any]:
    return {
        "resumeId": score.resume_id,
        "resumeVersion": score.resume_version,
        "contentHash": score.content_hash,
        "score": score.score,
        "rationale": score.rationale,
        "strengths": list(score.strengths),
        "gaps": list(score.gaps),
        "scoredAt": score.scored_at.isoformat(),
        "demo": score.demo,
    }


def _scores_from_document(document: dict[str, Any]) -> tuple[CachedScore, ...]:
    cached = document.get("scoreCache")
    if isinstance(cached, list):
        return tuple(
            CachedScore(
                resume_id=str(entry["resumeId"]),
                resume_version=int(entry.get("resumeVersion", 0)),
                content_hash=str(entry.get("contentHash", "")),
                score=int(entry["score"]),
                rationale=str(entry.get("rationale", "")),
                strengths=tuple(str(point) for point in entry.get("strengths", [])),
                gaps=tuple(str(point) for point in entry.get("gaps", [])),
                scored_at=datetime.fromisoformat(entry["scoredAt"]),
                demo=bool(entry.get("demo", False)),
            )
            for entry in cached
        )
    # Slice 1 wrote a bare {resumeId: score} map that was never populated; tolerate it
    # by keeping the number for display. Version 0 / empty hash never hits the cache.
    legacy = document.get("scores") or {}
    created = datetime.fromisoformat(document["createdAt"])
    return tuple(
        CachedScore(
            resume_id=str(resume_id),
            resume_version=0,
            content_hash="",
            score=round(float(value)),
            rationale="",
            strengths=(),
            gaps=(),
            scored_at=created,
        )
        for resume_id, value in legacy.items()
    )


class CosmosMatchRepository(_CosmosRepository):
    async def get(self, user_id: str, posting_key: str) -> Match | None:
        document = await self._read(posting_key, user_id)
        return self._from_document(document) if document is not None else None

    async def upsert(self, match: Match) -> Match:
        await self._upsert(
            {
                "id": match.id,
                "userId": match.user_id,
                "postingKey": match.posting_key,
                "targetKey": match.target_key,
                "title": match.title,
                "company": match.company,
                "locations": list(match.locations),
                "url": match.url,
                "status": match.status.value,
                "history": [{"status": change.status.value, "at": change.at.isoformat()} for change in match.history],
                "scoreCache": [_score_to_document(score) for score in match.scores],
                "postingClosed": match.posting_closed,
                "createdAt": match.created_at.isoformat(),
                "updatedAt": match.updated_at.isoformat(),
            }
        )
        return match

    async def list_for_posting(self, posting_key: str) -> list[Match]:
        documents = await self._query(
            "SELECT * FROM c WHERE c.postingKey = @key",
            [{"name": "@key", "value": posting_key}],
        )
        return [self._from_document(document) for document in documents]

    async def list_for_user(self, user_id: str) -> list[Match]:
        documents = await self._query(
            "SELECT * FROM c WHERE c.userId = @user",
            [{"name": "@user", "value": user_id}],
            partition_key=user_id,
        )
        return [self._from_document(document) for document in documents]

    async def delete_for_user(self, user_id: str) -> int:
        matches = await self.list_for_user(user_id)
        for match in matches:
            await self._delete(match.id, user_id)
        return len(matches)

    @staticmethod
    def _from_document(document: dict[str, Any]) -> Match:
        return Match(
            user_id=document["userId"],
            posting_key=document["postingKey"],
            target_key=document["targetKey"],
            title=document.get("title"),
            company=document.get("company"),
            locations=tuple(document.get("locations", [])),
            url=document.get("url"),
            status=MatchStatus(document.get("status", "new")),
            history=tuple(
                StatusChange(MatchStatus(change["status"]), datetime.fromisoformat(change["at"]))
                for change in document.get("history", [])
            ),
            scores=_scores_from_document(document),
            posting_closed=bool(document.get("postingClosed", False)),
            created_at=datetime.fromisoformat(document["createdAt"]),
            updated_at=datetime.fromisoformat(document["updatedAt"]),
        )


class CosmosProcessedEventRepository(_CosmosRepository):
    async def exists(self, event_id: str) -> bool:
        return await self._read(event_id, event_id) is not None

    async def record(self, event_id: str, *, ttl_seconds: int) -> bool:
        try:
            await run_blocking(
                lambda: self._container.create_item(body={"id": event_id, "eventId": event_id, "ttl": ttl_seconds})
            )
        except CosmosResourceExistsError:
            return False
        except CosmosResourceNotFoundError as exc:
            raise self._unavailable(exc) from exc
        return True
