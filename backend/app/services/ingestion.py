"""Ingestion of watcher posting events: validate, de-duplicate, upsert, match.

Per-event results follow the shared contract: ``applied``, ``duplicate`` (the
eventId was already processed; no side effects) or ``rejected`` (permanent
validation failure; the watcher must not retry). One bad event never fails
the batch. Infrastructure failures propagate so the whole request can be
retried by the watcher.
"""

import logging
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Literal, overload

from app.core.clock import Clock, utc_now
from app.domain.postings import Compensation, EventType, Match, Posting
from app.domain.rollups import Metric
from app.domain.watchlist import Platform, RemoteType, WatchlistValidationError
from app.repositories.base import (
    MatchRepository,
    PostingRepository,
    ProcessedEventRepository,
    TargetRepository,
    WatchlistRepository,
)
from app.services.rollups import RollupRecorder

logger = logging.getLogger(__name__)

# Batches up to this size get a child span per event; larger batches record a
# span event per event on the batch span instead (brief §10.5, volume control).
EVENT_SPAN_LIMIT = 10

PROCESSED_EVENT_TTL_SECONDS = 30 * 24 * 60 * 60
MAX_EVENTS_PER_BATCH = 100


@dataclass(frozen=True, slots=True)
class EventResult:
    event_id: str
    status: str  # applied | duplicate | rejected
    error: str | None = None


class _Rejected(Exception):
    """A permanent validation failure for one event."""


class IngestionService:
    def __init__(
        self,
        *,
        postings: PostingRepository,
        matches: MatchRepository,
        targets: TargetRepository,
        watchlists: WatchlistRepository,
        processed_events: ProcessedEventRepository,
        rollups: RollupRecorder | None = None,
        clock: Clock = utc_now,
    ) -> None:
        self._postings = postings
        self._matches = matches
        self._targets = targets
        self._watchlists = watchlists
        self._processed = processed_events
        self._rollups = rollups
        self._clock = clock

    async def ingest_batch(self, events: list[Any]) -> list[EventResult]:
        from app.core.telemetry import get_tracer

        tracer = get_tracer(__name__)
        with tracer.start_as_current_span("ingestion.batch") as span:
            span.set_attribute("ingest.batch_size", len(events))
            results: list[EventResult] = []
            for raw in events:
                if len(events) <= EVENT_SPAN_LIMIT:
                    with tracer.start_as_current_span("ingestion.event") as event_span:
                        result, attributes = await self._ingest_one(raw)
                        event_span.set_attributes(attributes)
                else:
                    result, attributes = await self._ingest_one(raw)
                    span.add_event("ingestion.event", attributes)
                results.append(result)
            for status in ("applied", "duplicate", "rejected"):
                span.set_attribute(f"ingest.{status}_count", sum(1 for r in results if r.status == status))
            if self._rollups is not None:
                await self._rollups.add(
                    {
                        Metric.EVENTS_APPLIED: sum(1 for r in results if r.status == "applied"),
                        Metric.EVENTS_REJECTED: sum(1 for r in results if r.status == "rejected"),
                    }
                )
            return results

    async def _ingest_one(self, raw: Any) -> tuple[EventResult, dict[str, Any]]:
        """Ingest one event; also return its span attributes (ADR 0009)."""
        event_id = raw.get("eventId") if isinstance(raw, dict) else None
        attributes: dict[str, Any] = {"match.user_count": 0}
        if isinstance(event_id, str) and event_id:
            attributes["event.id"] = event_id
        if isinstance(raw, dict) and isinstance(raw.get("type"), str):
            attributes["event.type"] = raw["type"]
        if not isinstance(event_id, str) or not event_id:
            attributes["ingest.result"] = "rejected"
            result = EventResult(event_id=str(event_id or ""), status="rejected", error="eventId is required")
            return result, attributes
        try:
            event_type, occurred_at, posting = _parse_event(raw)
        except _Rejected as exc:
            attributes["ingest.result"] = "rejected"
            return EventResult(event_id=event_id, status="rejected", error=str(exc)), attributes
        attributes["event.type"] = event_type.value
        attributes["posting.key"] = posting.key
        if await self._processed.exists(event_id):
            attributes["ingest.result"] = "duplicate"
            return EventResult(event_id=event_id, status="duplicate"), attributes
        attributes["match.user_count"] = await self._apply(event_type, occurred_at, posting)
        # Recorded after applying: if recording fails the watcher retries and the
        # upserts/match writes are idempotent, so a replay still changes nothing.
        if not await self._processed.record(event_id, ttl_seconds=PROCESSED_EVENT_TTL_SECONDS):
            attributes["ingest.result"] = "duplicate"
            return EventResult(event_id=event_id, status="duplicate"), attributes
        attributes["ingest.result"] = "applied"
        return EventResult(event_id=event_id, status="applied"), attributes

    async def _apply(self, event_type: EventType, occurred_at: datetime, posting: Posting) -> int:
        """Apply one event; return how many users' matches were written."""
        now = self._clock()
        if event_type is EventType.CLOSED:
            existing = await self._postings.get(posting.target_key, posting.key)
            stored = (existing or posting).closed_at(occurred_at)
            await self._postings.upsert(stored)
            count = 0
            for match in await self._matches.list_for_posting(posting.key):
                if not match.posting_closed:
                    await self._matches.upsert(match.marked_closed(now))
                    count += 1
            return count
        stored = replace(posting, closed=False, last_event_at=occurred_at)
        await self._postings.upsert(stored)
        target = await self._targets.get(posting.target_key)
        if target is None:
            return 0
        count = 0
        for user_id in target.user_ids:
            watchlist = await self._watchlists.get(user_id)
            criteria = watchlist.criteria if watchlist is not None else None
            existing_match = await self._matches.get(user_id, posting.key)
            if existing_match is not None:
                # Snapshot refresh happens whether or not it still matches; user
                # history is never deleted by an update.
                await self._matches.upsert(existing_match.refreshed(stored, now))
                count += 1
            elif criteria is not None and criteria.matches(stored):
                await self._matches.upsert(Match.from_posting(user_id, stored, now))
                count += 1
        return count


def _parse_event(raw: Any) -> tuple[EventType, datetime, Posting]:
    if not isinstance(raw, dict):
        raise _Rejected("event must be an object")
    try:
        event_type = EventType(raw["type"])
    except (KeyError, ValueError):
        raise _Rejected("type must be posting.created, posting.updated or posting.closed") from None
    occurred_at = _parse_datetime(raw.get("occurredAt"), "occurredAt", required=True)
    target = raw.get("target")
    posting_raw = raw.get("posting")
    if not isinstance(target, dict) or not isinstance(posting_raw, dict):
        raise _Rejected("target and posting are required")
    try:
        platform = Platform(target["platform"])
        token = str(target["token"])
    except (KeyError, ValueError):
        raise _Rejected("target.platform and target.token are required") from None
    key = posting_raw.get("key")
    external_id = posting_raw.get("externalId")
    if not isinstance(key, str) or not key or not isinstance(external_id, (str, int)):
        raise _Rejected("posting.key and posting.externalId are required")
    external_id = str(external_id)
    if key != f"{platform.value}:{token}:{external_id}":
        raise _Rejected("posting.key does not match target and externalId")
    if posting_raw.get("platform") not in (None, platform.value):
        raise _Rejected("posting.platform does not match target.platform")
    posting = Posting(
        key=key,
        platform=platform,
        token=token,
        external_id=external_id,
        company=_optional_str(posting_raw.get("company")),
        title=_optional_str(posting_raw.get("title")),
        locations=tuple(str(loc) for loc in posting_raw.get("locations") or []),
        remote=_parse_remote(posting_raw.get("remote")),
        department=_optional_str(posting_raw.get("department")),
        employment_type=_optional_str(posting_raw.get("employmentType")),
        compensation=_parse_compensation(posting_raw.get("compensation")),
        url=_optional_str(posting_raw.get("url")),
        apply_url=_optional_str(posting_raw.get("applyUrl")),
        description_text=_optional_str(posting_raw.get("descriptionText")),
        published_at=_parse_datetime(posting_raw.get("publishedAt"), "publishedAt"),
        updated_at=_parse_datetime(posting_raw.get("updatedAt"), "updatedAt"),
        content_hash=_optional_str(posting_raw.get("contentHash")),
    )
    if event_type is not EventType.CLOSED and not posting.title:
        raise _Rejected("posting.title is required for created/updated events")
    try:
        # Reuse board token validation so a malformed token cannot enter storage.
        from app.domain.watchlist import CompanyBoard

        CompanyBoard(platform=platform, token=token)
    except WatchlistValidationError as exc:
        raise _Rejected(str(exc)) from exc
    return event_type, occurred_at, posting


def _optional_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _parse_remote(value: Any) -> RemoteType:
    try:
        return RemoteType(value)
    except ValueError:
        return RemoteType.UNKNOWN


def _parse_compensation(value: Any) -> Compensation | None:
    if not isinstance(value, dict):
        return None
    return Compensation(
        min=_optional_number(value.get("min")),
        max=_optional_number(value.get("max")),
        currency=_optional_str(value.get("currency")),
        interval=_optional_str(value.get("interval")),
    )


def _optional_number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


@overload
def _parse_datetime(value: Any, field: str, *, required: Literal[True]) -> datetime: ...


@overload
def _parse_datetime(value: Any, field: str, *, required: bool = False) -> datetime | None: ...


def _parse_datetime(value: Any, field: str, *, required: bool = False) -> datetime | None:
    if value is None:
        if required:
            raise _Rejected(f"{field} is required")
        return None
    if not isinstance(value, str):
        raise _Rejected(f"{field} must be an ISO-8601 timestamp")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise _Rejected(f"{field} must be an ISO-8601 timestamp") from None
