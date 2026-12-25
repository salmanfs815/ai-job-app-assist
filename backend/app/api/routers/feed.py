"""The signed-in user's feed of matched postings: list, detail, status, score."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import Container, CurrentUser
from app.api.generation import admit_generation
from app.api.schemas.feed import (
    FeedDetailResponse,
    FeedItemResponse,
    FeedResponse,
    MatchStatusName,
    ScoreRequest,
    ScoreResponse,
    StatusUpdateRequest,
)
from app.api.schemas.problem import problem_responses
from app.core.errors import ProblemError
from app.domain.postings import InvalidStatusTransitionError, MatchStatus
from app.domain.usage import user_subject
from app.services.feed import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    FeedFilters,
    MatchNotFoundError,
    NoSavedResumeError,
    PostingDescriptionUnavailableError,
    ScoreUnavailableError,
)
from app.services.resumes import ResumeNotFoundError
from app.services.usage import Reservation

router = APIRouter(prefix="/feed", tags=["feed"])


def _not_found() -> ProblemError:
    # Another user's match looks exactly like a missing one.
    return ProblemError(404, "That posting is not in your feed.", code="match_not_found")


@router.get("", response_model=FeedResponse, responses=problem_responses(401, 403, 422, 429, 503))
async def list_feed(
    user: CurrentUser,
    container: Container,
    status: MatchStatusName | None = None,
    company: Annotated[str | None, Query(max_length=200)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    created_from: Annotated[datetime | None, Query(alias="from")] = None,
    created_to: Annotated[datetime | None, Query(alias="to")] = None,
    cursor: Annotated[str | None, Query(max_length=500)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    mark_visited: Annotated[bool, Query(alias="markVisited")] = True,
) -> FeedResponse:
    """Newest matches first. Dismissed postings are hidden unless ``status=dismissed``.

    ``unreadCount`` and per-item ``unread`` are computed against the previous visit;
    a first-page request then stamps this visit (``markVisited=false`` only peeks,
    which is how the nav badge reads the count without clearing it).
    """
    try:
        page = await container.feed.list_feed(
            user,
            FeedFilters(
                status=MatchStatus(status) if status else None,
                company=company or None,
                text=q or None,
                created_from=created_from,
                created_to=created_to,
            ),
            cursor=cursor,
            limit=limit,
            mark_visited=mark_visited,
        )
    except ValueError as exc:
        raise ProblemError(422, str(exc), code="validation_error") from exc
    return FeedResponse.from_page(page)


@router.get("/{match_id}", response_model=FeedDetailResponse, responses=problem_responses(401, 403, 404, 429, 503))
async def get_feed_item(match_id: str, user: CurrentUser, container: Container) -> FeedDetailResponse:
    try:
        detail = await container.feed.get_detail(user, match_id)
    except MatchNotFoundError as exc:
        raise _not_found() from exc
    return FeedDetailResponse.from_detail(detail)


@router.patch(
    "/{match_id}",
    response_model=FeedItemResponse,
    responses=problem_responses(401, 403, 404, 409, 422, 429, 503),
)
async def update_feed_item(
    match_id: str, payload: StatusUpdateRequest, user: CurrentUser, container: Container
) -> FeedItemResponse:
    """Move a posting along the application pipeline (ADR 0012).

    ``allowedStatuses`` on every feed item lists what is accepted next; anything else is
    a 409. Sending the current status again changes nothing.
    """
    try:
        item = await container.feed.set_status(user, match_id, MatchStatus(payload.status))
    except MatchNotFoundError as exc:
        raise _not_found() from exc
    except InvalidStatusTransitionError as exc:
        raise ProblemError(
            409,
            str(exc),
            code="invalid_status_transition",
            extensions={"allowedStatuses": [status.value for status in exc.allowed]},
        ) from exc
    return FeedItemResponse.from_item(item)


@router.post(
    "/{match_id}/score",
    response_model=ScoreResponse,
    responses=problem_responses(401, 403, 404, 422, 429, 503),
)
async def score_feed_item(
    match_id: str, payload: ScoreRequest, user: CurrentUser, container: Container
) -> ScoreResponse:
    """Score the posting against a saved resume (the default when ``resumeId`` is omitted).

    Counts as one generation against the daily quota and global budget, except when
    the same posting content was already scored against the same resume version:
    then the cached score returns with ``cached: true`` and nothing is charged.
    """

    async def admit() -> Reservation:
        return await admit_generation(container, user_subject(user.id))

    try:
        result = await container.feed.score(user.id, match_id, resume_id=payload.resumeId, admit=admit)
    except MatchNotFoundError as exc:
        raise _not_found() from exc
    except ResumeNotFoundError as exc:
        raise ProblemError(404, "That resume does not exist.", code="resume_not_found") from exc
    except NoSavedResumeError as exc:
        raise ProblemError(
            422,
            "Save a resume first, then score postings against it.",
            code="no_saved_resume",
        ) from exc
    except PostingDescriptionUnavailableError as exc:
        raise ProblemError(
            422,
            "This posting has no description text to score against. Open the posting instead.",
            code="posting_description_unavailable",
        ) from exc
    except ScoreUnavailableError as exc:
        raise ProblemError(503, str(exc), code="score_unavailable") from exc
    return ScoreResponse.from_result(result)


@router.post(
    "/{match_id}/dismiss",
    response_model=FeedItemResponse,
    responses=problem_responses(401, 403, 404, 429, 503),
)
async def dismiss_feed_item(match_id: str, user: CurrentUser, container: Container) -> FeedItemResponse:
    """Dismiss a posting from the feed. Idempotent; the status change is kept in history."""
    try:
        match = await container.feed.dismiss(user.id, match_id)
    except MatchNotFoundError as exc:
        raise _not_found() from exc
    return FeedItemResponse.from_match(match, unread=False)
