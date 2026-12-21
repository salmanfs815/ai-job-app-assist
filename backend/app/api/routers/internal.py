"""Internal watcher endpoints (shared contract: contracts/watcher-assistant.openapi.yaml).

Authenticated by HMAC request signing only (ADR 0006). User bearer tokens are
not accepted, and the endpoints fail closed when no secret is configured.
"""

import json
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.api.deps import Container
from app.api.schemas.problem import problem_responses
from app.auth.watcher import WatcherAuthError, verify_watcher_request
from app.core.clock import utc_now
from app.core.errors import ProblemError
from app.services.ingestion import MAX_EVENTS_PER_BATCH

router = APIRouter(prefix="/internal", tags=["internal"])


class CompanyBoardModel(BaseModel):
    platform: str
    token: str
    region: str = "global"


class WatchTargetsResponse(BaseModel):
    companyBoards: list[CompanyBoardModel]


class EventResultModel(BaseModel):
    eventId: str
    status: str
    error: str | None = None


class BatchResultsResponse(BaseModel):
    results: list[EventResultModel]


class PostingsBatchRequest(BaseModel):
    events: list[Any] = Field(max_length=MAX_EVENTS_PER_BATCH)


async def _verify(request: Request, container: Container) -> bytes:
    body = await request.body()
    settings = container.settings
    try:
        verify_watcher_request(
            headers=request.headers,
            method=request.method,
            path=request.url.path,
            body=body,
            secrets=(settings.watcher_hmac_secret, settings.watcher_hmac_secret_previous),
            now=utc_now(),
        )
    except WatcherAuthError as exc:
        raise ProblemError(401, str(exc), code="watcher_unauthorized") from exc
    return body


@router.get("/watch-targets", response_model=WatchTargetsResponse, responses=problem_responses(401, 429, 503))
async def watch_targets(request: Request, container: Container) -> WatchTargetsResponse:
    await _verify(request, container)
    boards = await container.watchlist.watch_targets()
    return WatchTargetsResponse(
        companyBoards=[
            CompanyBoardModel(platform=b.platform.value, token=b.token, region=b.region.value) for b in boards
        ]
    )


@router.post("/postings:batch", response_model=BatchResultsResponse, responses=problem_responses(401, 422, 429, 503))
async def ingest_batch(request: Request, container: Container) -> BatchResultsResponse:
    body = await _verify(request, container)
    try:
        payload = PostingsBatchRequest.model_validate(json.loads(body or b"{}"))
    except (ValueError, TypeError) as exc:
        raise ProblemError(
            422, "The batch must be an object with an events array of at most 100.", code="validation_error"
        ) from exc
    results = await container.ingestion.ingest_batch(payload.events)
    return BatchResultsResponse(
        results=[EventResultModel(eventId=r.event_id, status=r.status, error=r.error) for r in results]
    )
