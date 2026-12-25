"""Seeded demo data for local runs (Phase 2 slice 4).

Opt-in only: ``SEED_DEMO_DATA=true``, and the settings refuse that flag outside
``ENVIRONMENT=local`` + ``AUTH_MODE=dev`` with in-memory storage, so it cannot
run in production or write fictional rows into Cosmos. Seeding goes through the
same services a real request uses — watchlist, resumes and, for postings, the
watcher ingestion path with deterministic event IDs — so matching, feed states
and idempotency behave exactly as they do for watcher-delivered postings, and
re-seeding (or a restart against the same in-memory store) changes nothing.

Everything seeded is fictional and labelled as such: "(Demo)" companies on
``example.test`` URLs and a demo resume. The board tokens are fictional too, so
the watcher cannot fetch them; for the integrated two-repo run, turn seeding
off and watch a real board instead (docs/setup/local-development.md).
"""

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app.auth.principal import Principal, PrincipalKind
from app.core.clock import Clock, utc_now
from app.domain.watchlist import CompanyBoard, MatchCriteria, Platform, RemotePreference
from app.services.feed import FeedFilters, FeedService
from app.services.ingestion import IngestionService
from app.services.resumes import ResumeService
from app.services.users import UserService
from app.services.watchlist import WatchlistService

logger = logging.getLogger(__name__)

# Matches the frontend dev sign-in (DevAuthProvider sends X-Dev-User: demo).
DEMO_USER_ID = "dev-demo"
DEMO_RESUME_NAME = "Demo resume (fictional)"

# Board tokens are public board identifiers from careers URLs, not secrets.
DEMO_BOARDS = (
    CompanyBoard(
        platform=Platform.GREENHOUSE,
        token="demo-northwind",  # noqa: S106
        company_name="Northwind Labs (Demo)",
    ),
    CompanyBoard(
        platform=Platform.ASHBY,
        token="demo-harbourlight",  # noqa: S106
        company_name="Harbourlight Systems (Demo)",
    ),
)
_CRITERIA = MatchCriteria(
    include_keywords=("backend", "integration", "platform"),
    exclude_keywords=("intern",),
    locations=("Vancouver", "Canada"),
    remote=RemotePreference.ANY,
)

_RESUME_TEXT = """Demo Candidate (fictional demo resume)
Vancouver, BC - demo@example.test

Senior integration and backend engineer with six years building APIs and
event-driven integrations between SaaS systems. Python and FastAPI services,
PostgreSQL, REST and webhook design, message queues, and CI/CD on Azure.
Led a platform migration that cut integration incidents and mentored two
junior engineers. Interested in backend platform and integration roles.
"""


@dataclass(frozen=True, slots=True)
class _DemoPosting:
    board: CompanyBoard
    external_id: str
    title: str
    locations: tuple[str, ...]
    remote: str
    description: str
    published_days_ago: int
    department: str = "Engineering"
    employment_type: str = "FullTime"
    compensation: dict[str, Any] | None = None

    @property
    def key(self) -> str:
        return f"{self.board.platform.value}:{self.board.token}:{self.external_id}"

    def event(self, event_type: str, occurred_at: datetime) -> dict[str, Any]:
        return {
            "eventId": f"demo-seed-{event_type.removeprefix('posting.')}-{self.key}",
            "type": event_type,
            "occurredAt": occurred_at.isoformat(),
            "target": {
                "platform": self.board.platform.value,
                "token": self.board.token,
                "region": self.board.region.value,
            },
            "posting": {
                "key": self.key,
                "platform": self.board.platform.value,
                "externalId": self.external_id,
                "company": self.board.company_name,
                "title": self.title,
                "locations": list(self.locations),
                "remote": self.remote,
                "department": self.department,
                "employmentType": self.employment_type,
                "compensation": self.compensation,
                "url": f"https://example.test/jobs/{self.key}",
                "applyUrl": f"https://example.test/jobs/{self.key}/apply",
                "descriptionText": self.description,
                "publishedAt": (occurred_at - timedelta(days=self.published_days_ago)).isoformat(),
                "updatedAt": occurred_at.isoformat(),
                "contentHash": hashlib.sha256(self.description.encode()).hexdigest(),
            },
        }


_GREENHOUSE, _ASHBY = DEMO_BOARDS

# Ingested before the demo user's seeded feed visit, so these arrive "read".
_READ_POSTINGS = (
    _DemoPosting(
        board=_ASHBY,
        external_id="demo-3",
        title="Senior Software Engineer, Integration",
        locations=("Burnaby, BC, Canada",),
        remote="hybrid",
        description=(
            "Demo posting from a fictional company. Build integration services connecting "
            "customer systems over REST APIs and webhooks. Python backend work with "
            "PostgreSQL, queues and observability; mentor engineers on the platform team."
        ),
        published_days_ago=6,
    ),
    _DemoPosting(
        board=_ASHBY,
        external_id="demo-4",
        title="Backend Engineer, Contract",
        locations=("Vancouver, BC",),
        remote="onsite",
        description=(
            "Demo posting from a fictional company. Six-month backend contract building "
            "internal APIs and data pipelines for a platform team in Vancouver."
        ),
        published_days_ago=5,
        employment_type="Contract",
    ),
)

# Ingested after the seeded visit, so these arrive unread. The last one is
# closed again below; the designer posting does not match the seeded criteria
# and never reaches the feed, which is the matching rules doing their job.
_UNREAD_POSTINGS = (
    _DemoPosting(
        board=_GREENHOUSE,
        external_id="demo-1",
        title="Senior Integration Engineer",
        locations=("Vancouver, BC",),
        remote="hybrid",
        description=(
            "Demo posting from a fictional company. Own integrations between our product "
            "and customer SaaS systems: API design, event-driven sync, retries and "
            "idempotency. Backend Python services on Azure with PostgreSQL."
        ),
        published_days_ago=2,
        compensation={"min": 130000, "max": 165000, "currency": "CAD", "interval": "year"},
    ),
    _DemoPosting(
        board=_GREENHOUSE,
        external_id="demo-2",
        title="Backend Platform Engineer",
        locations=("Remote (Canada)",),
        remote="remote",
        description=(
            "Demo posting from a fictional company. Build the backend platform other "
            "teams ship on: FastAPI services, CI/CD, tracing and reliability. "
            "Integration experience with third-party APIs is a plus."
        ),
        published_days_ago=1,
        compensation={"min": 140000, "max": 175000, "currency": "CAD", "interval": "year"},
    ),
    _DemoPosting(
        board=_GREENHOUSE,
        external_id="demo-5",
        title="Platform Integration Engineer",
        locations=("Vancouver, BC",),
        remote="hybrid",
        description=(
            "Demo posting from a fictional company. Platform and integration work "
            "connecting billing, CRM and support systems. This posting is seeded "
            "already closed, to show how closed postings look in the feed."
        ),
        published_days_ago=4,
    ),
    _DemoPosting(
        board=_GREENHOUSE,
        external_id="demo-6",
        title="Product Designer",
        locations=("Vancouver, BC",),
        remote="hybrid",
        description=(
            "Demo posting from a fictional company. Design onboarding flows and a "
            "component library with product and research partners in Vancouver. "
            "This posting is seeded to be filtered out by the demo criteria."
        ),
        published_days_ago=1,
        department="Design",
    ),
)

_DISMISSED_KEY = _READ_POSTINGS[1].key
_CLOSED_POSTING = _UNREAD_POSTINGS[2]


async def seed_demo_data(
    *,
    users: UserService,
    resumes: ResumeService,
    watchlist: WatchlistService,
    feed: FeedService,
    ingestion: IngestionService,
    clock: Clock = utc_now,
) -> None:
    """Populate the Demo User account. Safe to call again: nothing duplicates,
    and user changes made since the first seed (dismissals, criteria edits, a
    renamed resume) are left alone."""
    user = await users.ensure_user(
        Principal(
            kind=PrincipalKind.USER,
            id=DEMO_USER_ID,
            email="demo@example.test",
            display_name="Demo User",
        )
    )
    if not await resumes.list_for_user(DEMO_USER_ID):
        await resumes.create(DEMO_USER_ID, name=DEMO_RESUME_NAME, text=_RESUME_TEXT, make_default=True)
    if not (await watchlist.get(DEMO_USER_ID)).companies:
        await watchlist.set_criteria(DEMO_USER_ID, _CRITERIA)
        for board in DEMO_BOARDS:
            await watchlist.add_company(DEMO_USER_ID, board)

    now = clock()
    await ingestion.ingest_batch([posting.event("posting.created", now) for posting in _READ_POSTINGS])
    if user.last_feed_visit_at is None:
        # Stamp the seeded visit between the two batches so the feed opens with
        # a realistic mix of read and unread items. Skipped on a re-seed, which
        # must not clear the unread flags.
        await feed.list_feed(user, FeedFilters())
    await ingestion.ingest_batch(
        [
            *(posting.event("posting.created", now) for posting in _UNREAD_POSTINGS),
            _CLOSED_POSTING.event("posting.closed", now),
        ]
    )
    await feed.dismiss(DEMO_USER_ID, _DISMISSED_KEY)
    logger.info("Seeded demo data for %s (SEED_DEMO_DATA).", DEMO_USER_ID)
