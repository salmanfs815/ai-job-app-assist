"""The feed: a user's matches, unread tracking, application status, and on-demand scoring.

Unread semantics: a match is unread when it was created after the user's stored
``last_feed_visit_at`` (never visited = everything unread). ``GET /feed`` computes the
unread count and per-item flags *before* stamping the visit, and only a first-page
request (no cursor) stamps it, so paging through results does not clear the flags
mid-scroll. ``mark_visited=False`` peeks (the nav badge) without stamping.

Scoring counts against the same daily generation quota and global budget as the
analyze flows: the router passes ``admit`` (budget + quota reservation) and it is
only called on a cache miss, so repeat scores for the same (posting content hash,
resume version) are free. A provider failure or unusable output releases the
reservation, matching the streamed generation behaviour.
"""

import base64
import binascii
import hashlib
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import datetime

from app.core.clock import Clock, utc_now
from app.domain.postings import CachedScore, Match, MatchStatus, Posting
from app.domain.prompts import build_score_messages
from app.domain.resumes import Resume
from app.domain.scoring import AlignmentScore, ScoreParseError, mock_score, parse_score
from app.domain.usage import LLMUsage
from app.domain.users import User
from app.integrations.llm import LLMClient, LLMStreamError, TextDelta, estimate_usage
from app.repositories.base import MatchRepository, PostingRepository, UserRepository
from app.services.resumes import ResumeService
from app.services.usage import Reservation, UsageService

logger = logging.getLogger(__name__)

MAX_PAGE_SIZE = 50
DEFAULT_PAGE_SIZE = 20

AdmitGeneration = Callable[[], Awaitable[Reservation]]


class MatchNotFoundError(Exception):
    pass


class NoSavedResumeError(Exception):
    pass


class PostingDescriptionUnavailableError(Exception):
    pass


class ScoreUnavailableError(Exception):
    """The provider failed or returned unusable output; the reservation was released."""


@dataclass(frozen=True, slots=True)
class FeedFilters:
    status: MatchStatus | None = None
    company: str | None = None
    text: str | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None


@dataclass(frozen=True, slots=True)
class FeedItem:
    match: Match
    unread: bool


@dataclass(frozen=True, slots=True)
class FeedPage:
    items: tuple[FeedItem, ...]
    next_cursor: str | None
    unread_count: int
    last_visit_at: datetime | None


@dataclass(frozen=True, slots=True)
class FeedDetail:
    match: Match
    posting: Posting | None
    unread: bool


@dataclass(frozen=True, slots=True)
class ScoreResult:
    match: Match
    resume: Resume
    score: CachedScore
    cached: bool


class FeedService:
    def __init__(
        self,
        *,
        matches: MatchRepository,
        postings: PostingRepository,
        users: UserRepository,
        resumes: ResumeService,
        usage: UsageService,
        llm: LLMClient,
        clock: Clock = utc_now,
    ) -> None:
        self._matches = matches
        self._postings = postings
        self._users = users
        self._resumes = resumes
        self._usage = usage
        self._llm = llm
        self._clock = clock

    async def list_feed(
        self,
        user: User,
        filters: FeedFilters,
        *,
        cursor: str | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
        mark_visited: bool = True,
    ) -> FeedPage:
        limit = max(1, min(limit, MAX_PAGE_SIZE))
        last_visit = user.last_feed_visit_at
        all_matches = await self._matches.list_for_user(user.id)
        unread_count = sum(1 for match in all_matches if _is_unread(match, last_visit))

        visible = sorted(
            (match for match in all_matches if _matches_filters(match, filters)),
            key=lambda match: (match.created_at, match.posting_key),
            reverse=True,
        )
        if cursor:
            after = _decode_cursor(cursor)
            visible = [match for match in visible if (match.created_at, match.posting_key) < after]
        page = visible[:limit]
        next_cursor = _encode_cursor(page[-1]) if len(visible) > limit and page else None

        if mark_visited and not cursor:
            await self._users.upsert(replace(user, last_feed_visit_at=self._clock()))

        return FeedPage(
            items=tuple(FeedItem(match=match, unread=_is_unread(match, last_visit)) for match in page),
            next_cursor=next_cursor,
            unread_count=unread_count,
            last_visit_at=last_visit,
        )

    async def get_detail(self, user: User, match_id: str) -> FeedDetail:
        match = await self._get_match(user.id, match_id)
        posting = await self._postings.get(match.target_key, match.posting_key)
        return FeedDetail(match=match, posting=posting, unread=_is_unread(match, user.last_feed_visit_at))

    async def dismiss(self, user_id: str, match_id: str) -> Match:
        match = await self._get_match(user_id, match_id)
        dismissed = match.dismissed(self._clock())
        if dismissed is not match:
            await self._matches.upsert(dismissed)
        return dismissed

    async def set_status(self, user: User, match_id: str, status: MatchStatus) -> FeedItem:
        match = await self._get_match(user.id, match_id)
        updated = match.with_status(status, self._clock())  # raises InvalidStatusTransitionError
        if updated is not match:
            await self._matches.upsert(updated)
        return FeedItem(match=updated, unread=_is_unread(updated, user.last_feed_visit_at))

    async def score(
        self,
        user_id: str,
        match_id: str,
        *,
        resume_id: str | None,
        admit: AdmitGeneration,
    ) -> ScoreResult:
        match = await self._get_match(user_id, match_id)
        resume = await self._resolve_resume(user_id, resume_id)
        posting = await self._postings.get(match.target_key, match.posting_key)
        description = (posting.description_text or "").strip() if posting is not None else ""
        if len(description) < 20:
            raise PostingDescriptionUnavailableError(match_id)
        content_hash = (posting.content_hash if posting is not None else None) or hashlib.sha256(
            description.encode()
        ).hexdigest()

        cached = match.cached_score(resume_id=resume.id, resume_version=resume.version, content_hash=content_hash)
        if cached is not None:
            return ScoreResult(match=match, resume=resume, score=cached, cached=True)

        reservation = await admit()
        messages = build_score_messages(resume.text, description)
        try:
            alignment, usage = await self._run_scoring(resume.text, description, messages)
        except ScoreUnavailableError:
            await self._usage.release_generation(reservation)
            raise
        await self._usage.record_llm_usage(reservation, usage, billable=not self._llm.mock)

        score = CachedScore(
            resume_id=resume.id,
            resume_version=resume.version,
            content_hash=content_hash,
            score=alignment.score,
            rationale=alignment.rationale,
            strengths=alignment.strengths,
            gaps=alignment.gaps,
            scored_at=self._clock(),
            demo=self._llm.mock,
        )
        updated = match.with_score(score)
        await self._matches.upsert(updated)
        return ScoreResult(match=updated, resume=resume, score=score, cached=False)

    async def _run_scoring(
        self, resume_text: str, description: str, messages: list[dict[str, str]]
    ) -> tuple[AlignmentScore, LLMUsage]:
        if self._llm.mock:
            alignment = mock_score(resume_text, description)
            return alignment, estimate_usage(self._llm.model, messages, alignment.rationale)
        parts: list[str] = []
        reported: LLMUsage | None = None
        try:
            async for event in self._llm.stream_markdown(messages, feature="score", temperature=0.2, mock_text=""):
                if isinstance(event, LLMUsage):
                    reported = event
                elif isinstance(event, TextDelta):
                    parts.append(event.text)
        except LLMStreamError as exc:
            raise ScoreUnavailableError(str(exc)) from exc
        text = "".join(parts)
        try:
            alignment = parse_score(text)
        except ScoreParseError as exc:
            logger.warning("Score output was unusable; releasing the generation.")
            raise ScoreUnavailableError("The scoring service returned an unusable result. Please try again.") from exc
        return alignment, reported or estimate_usage(self._llm.model, messages, text)

    async def _get_match(self, user_id: str, match_id: str) -> Match:
        match = await self._matches.get(user_id, match_id)
        if match is None:
            # Another user's match is indistinguishable from a missing one.
            raise MatchNotFoundError(match_id)
        return match

    async def _resolve_resume(self, user_id: str, resume_id: str | None) -> Resume:
        if resume_id:
            return await self._resumes.get(user_id, resume_id)  # raises ResumeNotFoundError
        resumes = await self._resumes.list_for_user(user_id)
        if not resumes:
            raise NoSavedResumeError(user_id)
        return next((resume for resume in resumes if resume.is_default), resumes[0])


def _is_unread(match: Match, last_visit: datetime | None) -> bool:
    if match.status is MatchStatus.DISMISSED:
        return False
    return last_visit is None or match.created_at > last_visit


def _matches_filters(match: Match, filters: FeedFilters) -> bool:
    if filters.status is not None:
        if match.status is not filters.status:
            return False
    elif match.status is MatchStatus.DISMISSED:
        # The default feed hides dismissed postings; ask for them explicitly.
        return False
    if filters.company and filters.company.lower() not in (match.company or "").lower():
        return False
    if filters.text:
        haystack = " ".join([match.title or "", match.company or "", *match.locations]).lower()
        if filters.text.lower() not in haystack:
            return False
    if filters.created_from is not None and match.created_at < filters.created_from:
        return False
    return not (filters.created_to is not None and match.created_at > filters.created_to)


def _encode_cursor(match: Match) -> str:
    raw = json.dumps({"createdAt": match.created_at.isoformat(), "id": match.posting_key}).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
        return datetime.fromisoformat(data["createdAt"]), str(data["id"])
    except (ValueError, KeyError, TypeError, binascii.Error) as exc:
        raise ValueError("Invalid feed cursor.") from exc
