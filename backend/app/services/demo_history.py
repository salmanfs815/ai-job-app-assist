"""Twelve weeks of fictional history behind the seeded demo account.

``demo_seed`` delivers today's postings through the real ingestion path. That path stamps
everything "now", so insights and admin charts would show a single bar. This module writes
older records straight to the repositories instead, using the same domain rules for status
changes. The same opt-in applies: local, dev sign-in and in-memory storage only.
"""

from dataclasses import dataclass
from datetime import timedelta

from app.core.clock import Clock, utc_now
from app.domain.postings import Match, MatchStatus, Posting
from app.domain.rollups import Metric
from app.domain.usage import GLOBAL_OWNER_ID, UsageKind, UsageRecord, utc_day
from app.domain.users import User
from app.domain.watchlist import CompanyBoard, Platform
from app.repositories.base import (
    MatchRepository,
    PostingRepository,
    RollupRepository,
    UsageRepository,
    UserRepository,
)

_ACTIVITY_DAYS = 45
_OTHER_ACCOUNTS = 11

_SAVED, _APPLIED, _INTERVIEWING, _OFFER, _REJECTED = (
    MatchStatus.SAVED,
    MatchStatus.APPLIED,
    MatchStatus.INTERVIEWING,
    MatchStatus.OFFER,
    MatchStatus.REJECTED,
)


@dataclass(frozen=True, slots=True)
class _PastPosting:
    days_ago: int
    title: str
    location: str
    skills: str
    # Each status with the number of days after the match it was set.
    steps: tuple[tuple[MatchStatus, int], ...] = ()
    closed: bool = False


# Listed per board, in the order the boards are passed in.
_PAST_POSTINGS: tuple[tuple[_PastPosting, ...], ...] = (
    (
        _PastPosting(
            74,
            "Backend Engineer, Billing",
            "Vancouver, BC",
            "Python, PostgreSQL, Kafka and Docker",
            ((_SAVED, 1), (_APPLIED, 3), (_INTERVIEWING, 12), (_REJECTED, 24)),
            closed=True,
        ),
        _PastPosting(61, "Platform Engineer", "Remote (Canada)", "Kubernetes, Terraform, Python and Azure"),
        _PastPosting(
            47,
            "Integration Engineer, Partner APIs",
            "Vancouver, BC",
            "REST APIs, webhooks, OAuth and Python",
            ((_APPLIED, 2), (_INTERVIEWING, 9), (_OFFER, 25)),
        ),
        _PastPosting(33, "Senior Backend Engineer", "Remote (Canada)", "Python, Kafka, Redis and Kubernetes"),
        _PastPosting(
            12,
            "Platform Engineer, Developer Tools",
            "Vancouver, BC",
            "Kubernetes, CI/CD, Docker and Terraform",
            ((_SAVED, 1), (_APPLIED, 4)),
        ),
    ),
    (
        _PastPosting(68, "Integration Developer", "Burnaby, BC, Canada", "PostgreSQL, REST APIs and Kafka"),
        _PastPosting(
            40,
            "Backend Engineer, Data Platform",
            "Vancouver, BC",
            "Python, Kafka, Docker and Terraform",
            ((_SAVED, 2), (_APPLIED, 7)),
            closed=True,
        ),
        _PastPosting(
            26,
            "Senior Integration Engineer, CRM",
            "Remote (Canada)",
            "webhooks, OAuth, Python and Docker",
            ((_APPLIED, 1), (_INTERVIEWING, 10)),
        ),
        _PastPosting(
            19,
            "Backend Engineer, Notifications",
            "Vancouver, BC",
            "Redis, Kafka, Python and Kubernetes",
            ((_SAVED, 1),),
        ),
    ),
)


async def seed_demo_history(
    user_id: str,
    boards: tuple[CompanyBoard, ...],
    *,
    matches: MatchRepository,
    postings: PostingRepository,
    users: UserRepository,
    rollups: RollupRepository,
    usage_records: UsageRepository,
    clock: Clock = utc_now,
) -> None:
    """Call once per empty store: daily counts are added to, not replaced."""
    now = clock()
    for board, past in zip(boards, _PAST_POSTINGS, strict=True):
        for number, item in enumerate(past, start=1):
            matched = now - timedelta(days=item.days_ago)
            posting = Posting(
                key=f"{board.target_key}:past-{number}",
                platform=Platform(board.platform),
                token=board.token,
                external_id=f"past-{number}",
                company=board.company_name,
                title=item.title,
                locations=(item.location,),
                url=f"https://example.test/jobs/past-{number}",
                description_text=f"Demo posting from a fictional company. You will work with {item.skills}.",
                published_at=matched - timedelta(days=1),
                closed=item.closed,
                last_event_at=matched,
            )
            match = Match.from_posting(user_id, posting, matched)
            for status, days_later in item.steps:
                match = match.with_status(status, matched + timedelta(days=days_later))
            await postings.upsert(posting)
            await matches.upsert(match)

    today = utc_day(now)
    signed_up = {(number * 7) % _ACTIVITY_DAYS + 1: number for number in range(1, _OTHER_ACCOUNTS + 1)}
    for ago in range(_ACTIVITY_DAYS, 0, -1):
        day = today - timedelta(days=ago)
        # A repeating pattern, quieter at weekends and growing over time.
        busy = 1 if day.weekday() >= 5 else 3 + (_ACTIVITY_DAYS - ago) // 12 + ago % 3
        if ago in signed_up:
            joined = now - timedelta(days=ago)
            await users.upsert(
                User(id=f"dev-demo-other-{signed_up[ago]}", created_at=joined, last_seen_at=joined),
            )
        generations = busy * 2
        await rollups.increment(
            day,
            {
                Metric.SIGNUPS: int(ago in signed_up),
                Metric.ACTIVE_USERS: busy,
                Metric.USER_GENERATIONS: generations,
                Metric.GUEST_GENERATIONS: busy + ago % 2,
                Metric.GUEST_QUOTA_REFUSALS: int(ago % 6 == 0) * 2,
                Metric.USER_QUOTA_REFUSALS: int(ago % 17 == 0),
                Metric.EVENTS_APPLIED: busy * 3,
            },
        )
        total = generations + busy + ago % 2
        tokens_in, tokens_out = total * 2100, total * 900
        await usage_records.create(
            UsageRecord(
                GLOBAL_OWNER_ID,
                day,
                UsageKind.GLOBAL,
                generations=total,
                input_tokens=tokens_in,
                output_tokens=tokens_out,
                estimated_cost_usd=round(tokens_in * 0.4e-6 + tokens_out * 1.6e-6, 6),
            )
        )
