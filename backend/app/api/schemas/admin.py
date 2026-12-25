from datetime import date, datetime

from pydantic import BaseModel

from app.domain.rollups import Metric
from app.services.admin import AdminAnalytics, AdminDay


class AdminDayModel(BaseModel):
    date: date
    signups: int
    activeUsers: int
    # Every generation, from the budget guard's records.
    generations: int
    userGenerations: int
    guestGenerations: int
    inputTokens: int
    outputTokens: int
    estimatedCostUsd: float
    userQuotaRefusals: int
    guestQuotaRefusals: int
    budgetRefusals: int
    eventsApplied: int
    eventsRejected: int

    @classmethod
    def from_domain(cls, day: AdminDay) -> "AdminDayModel":
        return cls(
            date=day.day,
            generations=day.llm.generations,
            inputTokens=day.llm.input_tokens,
            outputTokens=day.llm.output_tokens,
            estimatedCostUsd=day.llm.estimated_cost_usd,
            **{metric.value: day.rollup.count(metric) for metric in Metric},
        )


class BudgetModel(BaseModel):
    limitUsd: float
    spentUsd: float
    resetsAt: datetime


class AdminAnalyticsResponse(BaseModel):
    accounts: int
    watchedBoards: int
    budget: BudgetModel
    days: list[AdminDayModel]

    @classmethod
    def from_domain(cls, analytics: AdminAnalytics) -> "AdminAnalyticsResponse":
        budget = analytics.budget
        return cls(
            accounts=analytics.accounts,
            watchedBoards=analytics.watched_boards,
            budget=BudgetModel(limitUsd=budget.limit_usd, spentUsd=budget.spent_usd, resetsAt=budget.resets_at),
            days=[AdminDayModel.from_domain(day) for day in analytics.days],
        )
