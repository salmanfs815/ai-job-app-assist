"""Daily rollups: storage, best-effort recording, and counting each person once a day."""

import asyncio
from datetime import date

import pytest

from app.auth.principal import Principal, PrincipalKind
from app.domain.rollups import DailyRollup, Metric, last_days
from app.domain.usage import GLOBAL_OWNER_ID, UsageKind, UsageRecord
from app.domain.users import User
from app.repositories.base import RepositoryUnavailableError
from app.repositories.cosmos import CosmosUsageRepository
from app.repositories.cosmos_accounts import CosmosUserRepository
from app.repositories.cosmos_rollups import CosmosRollupRepository
from app.repositories.fallback import FallbackUsageRepository
from app.repositories.memory import (
    InMemoryResultsRepository,
    InMemoryResumeRepository,
    InMemoryRollupRepository,
    InMemoryUsageRepository,
    InMemoryUserRepository,
)
from app.services.rollups import RollupRecorder
from app.services.users import UserService
from tests.conftest import FakeClock
from tests.unit.test_cosmos_repositories import FakeContainer, FakeContainers

DAY = date(2026, 11, 9)
ALICE = Principal(kind=PrincipalKind.USER, id="alice")


def test_last_days_ends_today_and_crosses_months() -> None:
    assert last_days(date(2026, 3, 1), 3) == [date(2026, 2, 27), date(2026, 2, 28), date(2026, 3, 1)]


# --- Cosmos ------------------------------------------------------------------------------


def cosmos() -> tuple[CosmosRollupRepository, FakeContainer]:
    container = FakeContainer("userId")
    return CosmosRollupRepository(FakeContainers(usage=container), "usage"), container  # type: ignore[arg-type]


async def test_cosmos_increments_create_the_day_then_add_to_it() -> None:
    repository, container = cosmos()

    await repository.increment(DAY, {Metric.SIGNUPS: 1, Metric.ACTIVE_USERS: 1})
    await repository.increment(DAY, {Metric.ACTIVE_USERS: 2})
    await repository.increment(date(2026, 11, 20), dict.fromkeys(Metric, 1))

    [stored] = await repository.list_days(date(2026, 11, 1), date(2026, 11, 10))
    assert stored.day == DAY
    assert (stored.count(Metric.SIGNUPS), stored.count(Metric.ACTIVE_USERS)) == (1, 3)
    assert stored.count(Metric.EVENTS_APPLIED) == 0
    # Expires like the budget records in the same container.
    assert container.items[("rollup", "2026-11-09")]["ttl"] == 400 * 24 * 60 * 60


async def test_losing_the_race_to_create_the_day_still_counts() -> None:
    repository, container = cosmos()
    create = container.create_item

    def beaten(body: dict[str, object]) -> dict[str, object]:
        create({**body, "signups": 5})  # another request got there first
        return create(body)

    container.create_item = beaten  # type: ignore[method-assign]

    await repository.increment(DAY, {Metric.SIGNUPS: 1})

    assert container.items[("rollup", "2026-11-09")]["signups"] == 6


async def test_a_missing_container_is_reported() -> None:
    repository, container = cosmos()
    container.missing = True

    with pytest.raises(RepositoryUnavailableError):
        await repository.increment(DAY, {Metric.SIGNUPS: 1})
    with pytest.raises(RepositoryUnavailableError):
        await repository.list_days(DAY, DAY)


async def test_budget_history_and_account_count_are_readable() -> None:
    container, users = FakeContainer("userId"), FakeContainer("id")
    containers = FakeContainers(usage=container, users=users)
    usage = CosmosUsageRepository(containers, "usage")  # type: ignore[arg-type]
    accounts = CosmosUserRepository(containers, "users")  # type: ignore[arg-type]
    await usage.create(UsageRecord(GLOBAL_OWNER_ID, DAY, UsageKind.GLOBAL, generations=4))
    await usage.create(UsageRecord("alice", DAY, UsageKind.USER, generations=1))
    now = FakeClock()()
    await accounts.upsert(User(id="alice", created_at=now, last_seen_at=now))

    assert [record.generations for record in await usage.list_days(GLOBAL_OWNER_ID, DAY, DAY)] == [4]
    assert await accounts.count() == 1


async def test_history_is_never_answered_from_the_fallback() -> None:
    class Down(InMemoryUsageRepository):
        async def list_days(self, owner_id: str, first: date, last: date) -> list[UsageRecord]:
            raise RepositoryUnavailableError("down")

    with pytest.raises(RepositoryUnavailableError):
        await FallbackUsageRepository(Down(), InMemoryUsageRepository()).list_days(GLOBAL_OWNER_ID, DAY, DAY)


# --- Recording ---------------------------------------------------------------------------


async def test_a_failed_count_never_fails_the_request(clock: FakeClock, caplog: pytest.LogCaptureFixture) -> None:
    class Down(InMemoryRollupRepository):
        async def increment(self, day: date, counts: object) -> None:
            raise RepositoryUnavailableError("down")

    await RollupRecorder(Down(), clock=clock).add({Metric.SIGNUPS: 1})

    assert "Could not record daily counts" in caplog.text


class SlowUsers(InMemoryUserRepository):
    """Yields on every call, so concurrent requests interleave as they do against Cosmos."""

    fail_writes = False

    async def get(self, user_id: str) -> User | None:
        await asyncio.sleep(0)
        return await super().get(user_id)

    async def upsert(self, user: User) -> User:
        await asyncio.sleep(0)
        if self.fail_writes:
            raise RepositoryUnavailableError("down")
        return await super().upsert(user)


def user_service(users: SlowUsers, rollups: InMemoryRollupRepository, clock: FakeClock) -> UserService:
    return UserService(
        users,
        InMemoryResumeRepository(),
        InMemoryUsageRepository(),
        InMemoryResultsRepository(),
        rollups=RollupRecorder(rollups, clock=clock),
        clock=clock,
    )


async def people(rollups: InMemoryRollupRepository) -> list[tuple[int, int]]:
    days: list[DailyRollup] = await rollups.list_days(DAY, date(2026, 11, 30))
    return [(day.count(Metric.SIGNUPS), day.count(Metric.ACTIVE_USERS)) for day in days]


async def test_a_person_counts_once_a_day_even_with_parallel_requests_and_restarts(clock: FakeClock) -> None:
    users, rollups = SlowUsers(), InMemoryRollupRepository()
    service = user_service(users, rollups, clock)

    await asyncio.gather(*(service.ensure_user(ALICE) for _ in range(4)))
    await user_service(users, rollups, clock).ensure_user(ALICE)  # a new process, same day
    assert await people(rollups) == [(1, 1)]

    clock.advance(days=1)
    await asyncio.gather(*(service.ensure_user(ALICE) for _ in range(4)))
    assert await people(rollups) == [(1, 1), (0, 1)]


async def test_a_failed_sign_up_is_counted_when_it_succeeds(clock: FakeClock) -> None:
    users, rollups = SlowUsers(), InMemoryRollupRepository()
    service = user_service(users, rollups, clock)
    users.fail_writes = True
    with pytest.raises(RepositoryUnavailableError):
        await service.ensure_user(ALICE)

    users.fail_writes = False
    await service.ensure_user(ALICE)

    assert await people(rollups) == [(1, 1)]
