"""Service-wide analytics for people with the Admin app role (ADR 0015)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import Container, require_role
from app.api.schemas.admin import AdminAnalyticsResponse
from app.api.schemas.problem import problem_responses
from app.auth.principal import ADMIN_ROLE

# On the router, not each endpoint, so a new admin route cannot forget the check.
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_role(ADMIN_ROLE))])


@router.get("/analytics", response_model=AdminAnalyticsResponse, responses=problem_responses(401, 403, 422, 429, 503))
async def get_analytics(container: Container, days: Annotated[int, Query(ge=1, le=90)] = 30) -> AdminAnalyticsResponse:
    """Daily counts for the last ``days`` UTC days, today included. Totals only, nothing per person."""
    return AdminAnalyticsResponse.from_domain(await container.admin.analytics(days))
