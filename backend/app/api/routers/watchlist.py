"""The signed-in user's watchlist: company boards and match criteria."""

from fastapi import APIRouter, Response, status

from app.api.deps import Container, CurrentUser
from app.api.schemas.problem import problem_responses
from app.api.schemas.watchlist import (
    AddCompanyRequest,
    CriteriaModel,
    ResolveCompanyRequest,
    ResolveCompanyResponse,
    WatchlistResponse,
)
from app.core.errors import ProblemError
from app.domain.watchlist import WatchlistValidationError
from app.integrations.boards import BoardResolutionError

router = APIRouter(prefix="/watchlist", tags=["watchlist"])


@router.get("", response_model=WatchlistResponse, responses=problem_responses(401, 403, 429, 503))
async def get_watchlist(user: CurrentUser, container: Container) -> WatchlistResponse:
    return WatchlistResponse.from_domain(await container.watchlist.get(user.id))


@router.post(
    "/companies:resolve",
    response_model=ResolveCompanyResponse,
    responses=problem_responses(401, 403, 422, 429, 503),
)
async def resolve_company(
    payload: ResolveCompanyRequest, user: CurrentUser, container: Container
) -> ResolveCompanyResponse:
    """Validate a careers URL or board token against the platform's public API."""
    try:
        resolved = await container.board_resolver.resolve(payload.input)
    except BoardResolutionError as exc:
        raise ProblemError(422, str(exc), code="board_not_found") from exc
    return ResolveCompanyResponse(
        platform=resolved.board.platform.value,
        token=resolved.board.token,
        region=resolved.board.region.value,
        companyName=resolved.company_name,
        openRoles=resolved.open_roles,
    )


@router.post(
    "/companies",
    response_model=WatchlistResponse,
    status_code=status.HTTP_201_CREATED,
    responses=problem_responses(401, 403, 422, 429, 503),
)
async def add_company(payload: AddCompanyRequest, user: CurrentUser, container: Container) -> WatchlistResponse:
    try:
        watchlist = await container.watchlist.add_company(user.id, payload.to_domain())
    except WatchlistValidationError as exc:
        raise ProblemError(422, str(exc), code="validation_error") from exc
    return WatchlistResponse.from_domain(watchlist)


@router.delete(
    "/companies/{platform}/{token}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=problem_responses(401, 403, 429, 503),
)
async def remove_company(platform: str, token: str, user: CurrentUser, container: Container) -> Response:
    await container.watchlist.remove_company(user.id, f"{platform}:{token}")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/criteria", response_model=WatchlistResponse, responses=problem_responses(401, 403, 422, 429, 503))
async def set_criteria(payload: CriteriaModel, user: CurrentUser, container: Container) -> WatchlistResponse:
    criteria = payload
    try:
        watchlist = await container.watchlist.set_criteria(user.id, criteria.to_domain())
    except WatchlistValidationError as exc:
        raise ProblemError(422, str(exc), code="validation_error") from exc
    return WatchlistResponse.from_domain(watchlist)
