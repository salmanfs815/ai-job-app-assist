"""Service-wide daily numbers for the admin page."""

import asyncio
from dataclasses import dataclass
from datetime import date

from app.core.clock import Clock, utc_now
from app.domain.rollups import DailyRollup, last_days
from app.domain.usage import GLOBAL_OWNER_ID, BudgetStatus, UsageKind, UsageRecord, utc_day
from app.repositories.base import RollupRepository, TargetRepository, UsageRepository, UserRepository
from app.services.usage import UsageService


@dataclass(frozen=True, slots=True)
class AdminDay:
    day: date
    rollup: DailyRollup
    llm: UsageRecord


@dataclass(frozen=True, slots=True)
class AdminAnalytics:
    accounts: int
    watched_boards: int
    budget: BudgetStatus
    days: tuple[AdminDay, ...]


class AdminService:
    def __init__(
        self,
        *,
        rollups: RollupRepository,
        usage_records: UsageRepository,
        usage: UsageService,
        users: UserRepository,
        targets: TargetRepository,
        clock: Clock = utc_now,
    ) -> None:
        self._rollups = rollups
        self._usage_records = usage_records
        self._usage = usage
        self._users = users
        self._targets = targets
        self._clock = clock

    async def analytics(self, days: int) -> AdminAnalytics:
        wanted = last_days(utc_day(self._clock()), days)
        first, last = wanted[0], wanted[-1]
        rollups, spend, accounts, targets, budget = await asyncio.gather(
            self._rollups.list_days(first, last),
            # The budget guard already keeps tokens and cost per day, so they are not counted twice.
            self._usage_records.list_days(GLOBAL_OWNER_ID, first, last),
            self._users.count(),
            self._targets.list_all(),
            self._usage.budget_status(),
        )
        rollup_on = {rollup.day: rollup for rollup in rollups}
        spend_on = {record.day: record for record in spend}
        return AdminAnalytics(
            accounts=accounts,
            watched_boards=len(targets),
            budget=budget,
            days=tuple(
                AdminDay(
                    day=day,
                    rollup=rollup_on.get(day, DailyRollup(day)),
                    llm=spend_on.get(day, UsageRecord(GLOBAL_OWNER_ID, day, UsageKind.GLOBAL)),
                )
                for day in wanted
            ),
        )
