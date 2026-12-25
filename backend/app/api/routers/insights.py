"""The signed-in user's insights, computed from their own matches (ADR 0014)."""

from fastapi import APIRouter

from app.api.deps import Container, CurrentUser
from app.api.schemas.insights import InsightsResponse
from app.api.schemas.problem import problem_responses

router = APIRouter(prefix="/insights", tags=["insights"])


@router.get("", response_model=InsightsResponse, responses=problem_responses(401, 403, 429, 503))
async def get_insights(user: CurrentUser, container: Container) -> InsightsResponse:
    """Weekly matches, companies, stages, time to apply and skill gaps. No LLM call, no quota."""
    return InsightsResponse.from_domain(await container.insights.for_user(user.id))
