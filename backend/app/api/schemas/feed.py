from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.postings import CachedScore, Match, Posting
from app.services.feed import FeedDetail, FeedItem, FeedPage, ScoreResult

MatchStatusName = Literal["new", "saved", "applied", "interviewing", "offer", "rejected", "dismissed"]


class ScoreSummary(BaseModel):
    resumeId: str
    score: int
    scoredAt: datetime
    demo: bool

    @classmethod
    def from_domain(cls, score: CachedScore) -> "ScoreSummary":
        return cls(resumeId=score.resume_id, score=score.score, scoredAt=score.scored_at, demo=score.demo)


class FeedItemResponse(BaseModel):
    id: str
    title: str | None
    company: str | None
    locations: list[str]
    url: str | None
    status: MatchStatusName
    # What PATCH /feed/{matchId} accepts next, so clients never repeat the rules.
    allowedStatuses: list[MatchStatusName]
    postingClosed: bool
    unread: bool
    createdAt: datetime
    updatedAt: datetime
    latestScore: ScoreSummary | None

    @classmethod
    def from_item(cls, item: FeedItem) -> "FeedItemResponse":
        return cls(**_item_fields(item.match), unread=item.unread)

    @classmethod
    def from_match(cls, match: Match, *, unread: bool) -> "FeedItemResponse":
        return cls(**_item_fields(match), unread=unread)


def _item_fields(match: Match) -> dict[str, object]:
    latest = match.latest_score
    return {
        "id": match.id,
        "title": match.title,
        "company": match.company,
        "locations": list(match.locations),
        "url": match.url,
        "status": match.status.value,
        "allowedStatuses": [status.value for status in match.allowed_statuses],
        "postingClosed": match.posting_closed,
        "createdAt": match.created_at,
        "updatedAt": match.updated_at,
        "latestScore": ScoreSummary.from_domain(latest) if latest is not None else None,
    }


class FeedResponse(BaseModel):
    items: list[FeedItemResponse]
    nextCursor: str | None
    # Matches created since the previous visit, computed before this visit is stamped.
    unreadCount: int
    lastVisitAt: datetime | None

    @classmethod
    def from_page(cls, page: FeedPage) -> "FeedResponse":
        return cls(
            items=[FeedItemResponse.from_item(item) for item in page.items],
            nextCursor=page.next_cursor,
            unreadCount=page.unread_count,
            lastVisitAt=page.last_visit_at,
        )


class StatusChangeResponse(BaseModel):
    status: MatchStatusName
    at: datetime


class CachedScoreResponse(ScoreSummary):
    rationale: str
    strengths: list[str]
    gaps: list[str]

    @classmethod
    def from_domain(cls, score: CachedScore) -> "CachedScoreResponse":
        return cls(
            resumeId=score.resume_id,
            score=score.score,
            scoredAt=score.scored_at,
            demo=score.demo,
            rationale=score.rationale,
            strengths=list(score.strengths),
            gaps=list(score.gaps),
        )


class CompensationResponse(BaseModel):
    min: float | None
    max: float | None
    currency: str | None
    interval: str | None


class FeedDetailResponse(FeedItemResponse):
    descriptionText: str | None
    applyUrl: str | None
    department: str | None
    employmentType: str | None
    remote: str | None
    compensation: CompensationResponse | None
    publishedAt: datetime | None
    history: list[StatusChangeResponse]
    scores: list[CachedScoreResponse]

    @classmethod
    def from_detail(cls, detail: FeedDetail) -> "FeedDetailResponse":
        posting: Posting | None = detail.posting
        pay = posting.compensation if posting is not None else None
        return cls(
            **_item_fields(detail.match),
            unread=detail.unread,
            descriptionText=posting.description_text if posting is not None else None,
            applyUrl=posting.apply_url if posting is not None else None,
            department=posting.department if posting is not None else None,
            employmentType=posting.employment_type if posting is not None else None,
            remote=posting.remote.value if posting is not None else None,
            compensation=(
                CompensationResponse(min=pay.min, max=pay.max, currency=pay.currency, interval=pay.interval)
                if pay is not None
                else None
            ),
            publishedAt=posting.published_at if posting is not None else None,
            history=[StatusChangeResponse(status=change.status.value, at=change.at) for change in detail.match.history],
            scores=[CachedScoreResponse.from_domain(score) for score in detail.match.scores],
        )


class StatusUpdateRequest(BaseModel):
    status: MatchStatusName


class ScoreRequest(BaseModel):
    # Omitted means "my default resume" (or the only/first saved resume).
    resumeId: str | None = Field(default=None, max_length=200)


class ScoreResponse(BaseModel):
    matchId: str
    resumeId: str
    resumeName: str
    score: int
    rationale: str
    strengths: list[str]
    gaps: list[str]
    scoredAt: datetime
    # True when served from the cache: no generation was charged.
    cached: bool
    # True for deterministic mock-mode scores.
    demo: bool

    @classmethod
    def from_result(cls, result: ScoreResult) -> "ScoreResponse":
        return cls(
            matchId=result.match.id,
            resumeId=result.resume.id,
            resumeName=result.resume.name,
            score=result.score.score,
            rationale=result.score.rationale,
            strengths=list(result.score.strengths),
            gaps=list(result.score.gaps),
            scoredAt=result.score.scored_at,
            cached=result.cached,
            demo=result.score.demo,
        )
