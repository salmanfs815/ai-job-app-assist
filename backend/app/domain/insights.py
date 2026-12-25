"""Personal insights computed from a user's matches (ADR 0014). Pure functions, UTC weeks."""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from statistics import median

from app.domain.postings import Match, MatchStatus

WEEKS = 12
TOP_COMPANIES = 10
TOP_SKILLS = 10

# Rejected and dismissed are outcomes, not stages: they never change how far a posting got.
FUNNEL_STAGES = (
    MatchStatus.NEW,
    MatchStatus.SAVED,
    MatchStatus.APPLIED,
    MatchStatus.INTERVIEWING,
    MatchStatus.OFFER,
)
_RANK = {stage: rank for rank, stage in enumerate(FUNNEL_STAGES)}


@dataclass(frozen=True, slots=True)
class WeekCount:
    week_start: date  # a Monday
    matches: int


@dataclass(frozen=True, slots=True)
class CompanyCount:
    company: str
    matches: int
    applied: int


@dataclass(frozen=True, slots=True)
class StageCount:
    stage: MatchStatus
    count: int


@dataclass(frozen=True, slots=True)
class TimeToApply:
    median_days: float | None
    applications: int


@dataclass(frozen=True, slots=True)
class SkillDemand:
    skill: str
    postings: int


@dataclass(frozen=True, slots=True)
class SkillComparison:
    missing: tuple[SkillDemand, ...]
    covered: tuple[SkillDemand, ...]


def furthest_stage(match: Match) -> MatchStatus:
    """How far the application got.

    The latest pipeline status, not the highest ever: moving back a step is a correction
    (ADR 0012), so an "applied" clicked by mistake must not count.
    """
    stages = (change.status for change in reversed(match.history) if change.status in _RANK)
    return next(stages, MatchStatus.NEW)


def applied_at(match: Match) -> datetime | None:
    """When the user applied, ignoring an "applied" they later took back."""
    if _RANK[furthest_stage(match)] < _RANK[MatchStatus.APPLIED]:
        return None
    first: datetime | None = None
    for change in match.history:
        rank = _RANK.get(change.status)
        if rank is None:
            continue
        if rank < _RANK[MatchStatus.APPLIED]:
            first = None
        elif first is None:
            first = change.at
    return first


def weekly_matches(matches: Iterable[Match], now: datetime) -> tuple[WeekCount, ...]:
    """The last ``WEEKS`` weeks, oldest first, including empty weeks and the current one."""
    current = _week_start(now)
    counts = Counter(_week_start(match.created_at) for match in matches)
    weeks = (current - timedelta(weeks=ago) for ago in reversed(range(WEEKS)))
    return tuple(WeekCount(week, counts[week]) for week in weeks)


def top_companies(matches: Iterable[Match]) -> tuple[CompanyCount, ...]:
    totals: Counter[str] = Counter()
    applied: Counter[str] = Counter()
    for match in matches:
        # Lever and Ashby do not always name the company; the board token still identifies it.
        company = match.company or match.target_key.partition(":")[2]
        totals[company] += 1
        applied[company] += applied_at(match) is not None
    ranked = sorted(totals, key=lambda company: (-totals[company], company.lower()))
    return tuple(CompanyCount(company, totals[company], applied[company]) for company in ranked[:TOP_COMPANIES])


def status_funnel(matches: Iterable[Match]) -> tuple[StageCount, ...]:
    """How many postings reached each stage or went further."""
    reached = Counter(_RANK[furthest_stage(match)] for match in matches)
    return tuple(
        StageCount(stage, sum(count for rank, count in reached.items() if rank >= _RANK[stage]))
        for stage in FUNNEL_STAGES
    )


def time_to_apply(matches: Iterable[Match]) -> TimeToApply:
    days = [
        (applied - match.created_at).total_seconds() / 86_400
        for match in matches
        if (applied := applied_at(match)) is not None
    ]
    return TimeToApply(round(median(days), 1) if days else None, len(days))


def compare_skills(posting_skills: Sequence[frozenset[str]], resume_skills: frozenset[str]) -> SkillComparison:
    """The skills postings ask for most, split by whether the resume mentions them."""
    demand = Counter(skill for skills in posting_skills for skill in skills)
    ranked = [SkillDemand(skill, demand[skill]) for skill in sorted(demand, key=lambda s: (-demand[s], s.lower()))]
    return SkillComparison(
        missing=tuple(entry for entry in ranked if entry.skill not in resume_skills)[:TOP_SKILLS],
        covered=tuple(entry for entry in ranked if entry.skill in resume_skills)[:TOP_SKILLS],
    )


def _week_start(moment: datetime) -> date:
    day = moment.astimezone(UTC).date()
    return day - timedelta(days=day.weekday())
