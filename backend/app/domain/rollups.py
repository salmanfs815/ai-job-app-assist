"""Daily product counts for the admin page (ADR 0015). Counts only: no user IDs, no content."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum

ROLLUP_OWNER_ID = "rollup"  # partition in the usage container; user IDs are GUIDs, so it cannot clash


class Metric(StrEnum):
    """What is counted. The values are stored field names: renaming one orphans its history.

    One Cosmos patch takes at most ten operations, so an eleventh metric must not be
    recorded together with all the others.
    """

    SIGNUPS = "signups"
    ACTIVE_USERS = "activeUsers"
    USER_GENERATIONS = "userGenerations"
    GUEST_GENERATIONS = "guestGenerations"
    USER_QUOTA_REFUSALS = "userQuotaRefusals"
    GUEST_QUOTA_REFUSALS = "guestQuotaRefusals"
    BUDGET_REFUSALS = "budgetRefusals"
    EVENTS_APPLIED = "eventsApplied"
    EVENTS_REJECTED = "eventsRejected"


@dataclass(frozen=True, slots=True)
class DailyRollup:
    day: date
    counts: Mapping[Metric, int] = field(default_factory=dict)

    def count(self, metric: Metric) -> int:
        return self.counts.get(metric, 0)


def last_days(today: date, days: int) -> list[date]:
    """``days`` dates ending today, oldest first."""
    return [today - timedelta(days=ago) for ago in reversed(range(days))]
