"""Personal insights: read a user's matches, postings and default resume, then compute."""

import asyncio
from collections import Counter
from dataclasses import dataclass

from app.core.clock import Clock, utc_now
from app.domain.insights import (
    CompanyCount,
    SkillComparison,
    StageCount,
    TimeToApply,
    WeekCount,
    compare_skills,
    status_funnel,
    time_to_apply,
    top_companies,
    weekly_matches,
)
from app.domain.postings import Match, MatchStatus
from app.domain.skills import extract_skills
from app.repositories.base import MatchRepository, PostingRepository
from app.services.resumes import ResumeService

# Descriptions live on the posting, not the match, so each one is a point read. The newest
# postings are the best picture of what is being asked for now.
SKILL_SAMPLE_SIZE = 100
_CONCURRENT_READS = 10


@dataclass(frozen=True, slots=True)
class SkillInsight:
    resume_name: str | None
    postings_analyzed: int
    comparison: SkillComparison


@dataclass(frozen=True, slots=True)
class Insights:
    total_matches: int
    weekly: tuple[WeekCount, ...]
    companies: tuple[CompanyCount, ...]
    funnel: tuple[StageCount, ...]
    statuses: tuple[StageCount, ...]
    time_to_apply: TimeToApply
    skills: SkillInsight


class InsightsService:
    def __init__(
        self,
        *,
        matches: MatchRepository,
        postings: PostingRepository,
        resumes: ResumeService,
        clock: Clock = utc_now,
    ) -> None:
        self._matches = matches
        self._postings = postings
        self._resumes = resumes
        self._clock = clock

    async def for_user(self, user_id: str) -> Insights:
        matches = await self._matches.list_for_user(user_id)
        current = Counter(match.status for match in matches)
        return Insights(
            total_matches=len(matches),
            weekly=weekly_matches(matches, self._clock()),
            companies=top_companies(matches),
            funnel=status_funnel(matches),
            statuses=tuple(StageCount(status, current[status]) for status in MatchStatus),
            time_to_apply=time_to_apply(matches),
            skills=await self._skills(user_id, matches),
        )

    async def _skills(self, user_id: str, matches: list[Match]) -> SkillInsight:
        resumes = await self._resumes.list_for_user(user_id)
        if not resumes:
            return SkillInsight(None, 0, SkillComparison((), ()))
        resume = next((resume for resume in resumes if resume.is_default), resumes[0])

        wanted = [match for match in matches if match.status is not MatchStatus.DISMISSED]
        newest = sorted(wanted, key=lambda match: match.created_at, reverse=True)[:SKILL_SAMPLE_SIZE]
        gate = asyncio.Semaphore(_CONCURRENT_READS)

        async def posting_skills(match: Match) -> frozenset[str] | None:
            async with gate:
                posting = await self._postings.get(match.target_key, match.posting_key)
            # Extracted per read, so a long feed does not hold the event loop in one stretch.
            return extract_skills(posting.description_text) if posting and posting.description_text else None

        found = [skills for skills in await asyncio.gather(*map(posting_skills, newest)) if skills is not None]
        return SkillInsight(resume.name, len(found), compare_skills(found, extract_skills(resume.text)))
