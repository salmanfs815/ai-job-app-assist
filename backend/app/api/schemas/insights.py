from datetime import date

from pydantic import BaseModel

from app.api.schemas.feed import MatchStatusName
from app.domain.insights import SkillDemand, StageCount
from app.services.insights import Insights


class WeekCountResponse(BaseModel):
    weekStart: date
    matches: int


class CompanyCountResponse(BaseModel):
    company: str
    matches: int
    applied: int


class StageCountResponse(BaseModel):
    status: MatchStatusName
    count: int


class SkillDemandResponse(BaseModel):
    skill: str
    postings: int


class SkillInsightResponse(BaseModel):
    # Null when the user has no saved resume to compare with.
    resumeName: str | None
    postingsAnalyzed: int
    missing: list[SkillDemandResponse]
    covered: list[SkillDemandResponse]


class InsightsResponse(BaseModel):
    totalMatches: int
    weekly: list[WeekCountResponse]
    companies: list[CompanyCountResponse]
    # Postings that reached each stage or went further.
    funnel: list[StageCountResponse]
    # Postings in each status right now.
    statuses: list[StageCountResponse]
    # Null until something has been applied to.
    medianDaysToApplied: float | None
    applications: int
    skills: SkillInsightResponse

    @classmethod
    def from_domain(cls, insights: Insights) -> "InsightsResponse":
        skills = insights.skills
        return cls(
            totalMatches=insights.total_matches,
            weekly=[WeekCountResponse(weekStart=week.week_start, matches=week.matches) for week in insights.weekly],
            companies=[
                CompanyCountResponse(company=entry.company, matches=entry.matches, applied=entry.applied)
                for entry in insights.companies
            ],
            funnel=_stages(insights.funnel),
            statuses=_stages(insights.statuses),
            medianDaysToApplied=insights.time_to_apply.median_days,
            applications=insights.time_to_apply.applications,
            skills=SkillInsightResponse(
                resumeName=skills.resume_name,
                postingsAnalyzed=skills.postings_analyzed,
                missing=_demand(skills.comparison.missing),
                covered=_demand(skills.comparison.covered),
            ),
        )


def _stages(counts: tuple[StageCount, ...]) -> list[StageCountResponse]:
    return [StageCountResponse(status=entry.stage.value, count=entry.count) for entry in counts]


def _demand(entries: tuple[SkillDemand, ...]) -> list[SkillDemandResponse]:
    return [SkillDemandResponse(skill=entry.skill, postings=entry.postings) for entry in entries]
