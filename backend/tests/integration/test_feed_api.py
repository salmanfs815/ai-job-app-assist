"""Phase 2 slice 2: feed list/detail, dismiss, unread tracking and scoring."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from app.api.container import AppContainer
from app.domain.postings import Match, MatchStatus, Posting, StatusChange
from app.domain.watchlist import Platform, RemoteType
from tests.conftest import ClientFactory

ALICE = {"x-dev-user": "alice"}
BOB = {"x-dev-user": "bob"}
BASE = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
DESCRIPTION = (
    "Senior backend engineer building Python APIs with FastAPI, PostgreSQL and AWS. "
    "You will design services, mentor engineers and own reliability."
)
RESUME_TEXT = (
    "Backend engineer with Python, FastAPI and PostgreSQL experience building APIs on AWS. "
    "Led service reliability work and mentored junior engineers."
)


def seed(
    container: AppContainer,
    *,
    user_id: str = "dev-alice",
    external_id: str = "1",
    title: str = "Senior Backend Engineer",
    company: str = "Acme",
    status: MatchStatus = MatchStatus.NEW,
    created_at: datetime = BASE,
    description: str | None = DESCRIPTION,
    content_hash: str | None = "hash-1",
) -> Match:
    posting = Posting(
        key=f"greenhouse:acme:{external_id}",
        platform=Platform.GREENHOUSE,
        token="acme",
        external_id=external_id,
        company=company,
        title=title,
        locations=("Vancouver, BC",),
        remote=RemoteType.HYBRID,
        department="Engineering",
        employment_type="FullTime",
        url=f"https://boards.greenhouse.io/acme/jobs/{external_id}",
        apply_url=f"https://boards.greenhouse.io/acme/jobs/{external_id}",
        description_text=description,
        published_at=created_at,
        content_hash=content_hash,
    )
    match = Match.from_posting(user_id, posting, created_at)
    if status is not MatchStatus.NEW:
        match = Match(
            user_id=match.user_id,
            posting_key=match.posting_key,
            target_key=match.target_key,
            title=match.title,
            company=match.company,
            locations=match.locations,
            url=match.url,
            status=status,
            history=(StatusChange(MatchStatus.NEW, created_at), StatusChange(status, created_at)),
            created_at=created_at,
            updated_at=created_at,
        )

    async def store() -> None:
        await container.postings.upsert(posting)
        await container.matches.upsert(match)

    asyncio.run(store())
    return match


def make_resume(client: TestClient, headers: dict[str, str] = ALICE, name: str = "Backend resume") -> dict[str, Any]:
    response = client.post("/resumes", json={"name": name, "text": RESUME_TEXT}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_feed_requires_sign_in(make_client: ClientFactory) -> None:
    client, _ = make_client(auth_mode="dev")
    assert client.get("/feed").status_code == 401
    assert client.get("/feed/greenhouse:acme:1").status_code == 401
    assert client.post("/feed/greenhouse:acme:1/dismiss", json={}).status_code == 401
    assert client.patch("/feed/greenhouse:acme:1", json={"status": "saved"}).status_code == 401
    assert client.post("/feed/greenhouse:acme:1/score", json={}).status_code == 401


def test_feed_filters_sorting_and_dismissed_hidden_by_default(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev")
    seed(container, external_id="1", title="Senior Backend Engineer", company="Acme", created_at=BASE)
    seed(container, external_id="2", title="Frontend Engineer", company="Globex", created_at=BASE + timedelta(days=1))
    seed(
        container,
        external_id="3",
        title="Backend Platform Engineer",
        company="Acme",
        status=MatchStatus.DISMISSED,
        created_at=BASE + timedelta(days=2),
    )

    body = client.get("/feed", headers=ALICE).json()
    assert [item["id"] for item in body["items"]] == ["greenhouse:acme:2", "greenhouse:acme:1"]
    assert body["nextCursor"] is None

    assert [i["id"] for i in client.get("/feed", params={"q": "backend"}, headers=ALICE).json()["items"]] == [
        "greenhouse:acme:1"
    ]
    assert [i["id"] for i in client.get("/feed", params={"company": "acm"}, headers=ALICE).json()["items"]] == [
        "greenhouse:acme:1"
    ]
    assert [i["id"] for i in client.get("/feed", params={"status": "dismissed"}, headers=ALICE).json()["items"]] == [
        "greenhouse:acme:3"
    ]
    ranged = client.get(
        "/feed",
        params={"from": "2026-12-02T00:00:00Z", "to": "2026-12-02T23:59:59Z"},
        headers=ALICE,
    ).json()
    assert [item["id"] for item in ranged["items"]] == ["greenhouse:acme:2"]
    assert client.get("/feed", params={"status": "bogus"}, headers=ALICE).status_code == 422


def test_feed_cursor_pagination(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev")
    for index in range(5):
        seed(container, external_id=str(index), created_at=BASE + timedelta(days=index))

    first = client.get("/feed", params={"limit": 2}, headers=ALICE).json()
    assert [item["id"] for item in first["items"]] == ["greenhouse:acme:4", "greenhouse:acme:3"]
    assert first["nextCursor"]

    second = client.get("/feed", params={"limit": 2, "cursor": first["nextCursor"]}, headers=ALICE).json()
    assert [item["id"] for item in second["items"]] == ["greenhouse:acme:2", "greenhouse:acme:1"]

    third = client.get("/feed", params={"limit": 2, "cursor": second["nextCursor"]}, headers=ALICE).json()
    assert [item["id"] for item in third["items"]] == ["greenhouse:acme:0"]
    assert third["nextCursor"] is None

    assert client.get("/feed", params={"cursor": "not-a-cursor"}, headers=ALICE).status_code == 422


def test_feed_ownership_other_user_gets_404(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev")
    seed(container)
    make_resume(client, BOB)
    assert client.get("/feed/greenhouse:acme:1", headers=BOB).status_code == 404
    assert client.post("/feed/greenhouse:acme:1/dismiss", headers=BOB).status_code == 404
    assert client.patch("/feed/greenhouse:acme:1", json={"status": "saved"}, headers=BOB).status_code == 404
    assert client.post("/feed/greenhouse:acme:1/score", json={}, headers=BOB).status_code == 404
    assert client.get("/feed", headers=BOB).json()["items"] == []


def test_feed_detail_and_dismiss_history(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev")
    seed(container)

    detail = client.get("/feed/greenhouse:acme:1", headers=ALICE).json()
    assert detail["descriptionText"] == DESCRIPTION
    assert detail["department"] == "Engineering"
    assert detail["remote"] == "hybrid"
    assert detail["scores"] == []
    assert [change["status"] for change in detail["history"]] == ["new"]

    dismissed = client.post("/feed/greenhouse:acme:1/dismiss", headers=ALICE)
    assert dismissed.status_code == 200
    assert dismissed.json()["status"] == "dismissed"
    # Idempotent: no second history entry.
    assert client.post("/feed/greenhouse:acme:1/dismiss", headers=ALICE).status_code == 200
    detail = client.get("/feed/greenhouse:acme:1", headers=ALICE).json()
    assert [change["status"] for change in detail["history"]] == ["new", "dismissed"]
    assert client.get("/feed", headers=ALICE).json()["items"] == []


def test_status_pipeline_is_enforced_recorded_and_filterable(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev")
    seed(container)
    url = "/feed/greenhouse:acme:1"

    applied = client.patch(url, json={"status": "applied"}, headers=ALICE)
    assert applied.status_code == 200, applied.text
    assert applied.json()["status"] == "applied"
    assert applied.json()["allowedStatuses"] == ["saved", "interviewing", "offer", "rejected", "dismissed"]

    refused = client.patch(url, json={"status": "new"}, headers=ALICE)
    assert refused.status_code == 409
    assert refused.json()["code"] == "invalid_status_transition"
    assert refused.json()["allowedStatuses"] == applied.json()["allowedStatuses"]
    assert client.patch(url, json={"status": "hired"}, headers=ALICE).status_code == 422

    assert [i["status"] for i in client.get("/feed?status=applied", headers=ALICE).json()["items"]] == ["applied"]
    assert client.get("/feed?status=saved", headers=ALICE).json()["items"] == []

    # The dismiss endpoint and PATCH share the rules, and undo restores the earlier status.
    assert client.post(f"{url}/dismiss", headers=ALICE).json()["allowedStatuses"] == ["applied"]
    assert client.patch(url, json={"status": "applied"}, headers=ALICE).status_code == 200
    history = client.get(url, headers=ALICE).json()["history"]
    assert [change["status"] for change in history] == ["new", "applied", "dismissed", "applied"]


def test_unread_count_peek_and_visit_stamp(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev")
    seed(container, external_id="1", created_at=BASE)
    seed(container, external_id="2", created_at=BASE + timedelta(days=1))

    peek = client.get("/feed", params={"markVisited": "false", "limit": 1}, headers=ALICE).json()
    assert peek["unreadCount"] == 2
    assert peek["lastVisitAt"] is None

    first = client.get("/feed", headers=ALICE).json()
    assert first["unreadCount"] == 2
    assert all(item["unread"] for item in first["items"])

    second = client.get("/feed", headers=ALICE).json()
    assert second["unreadCount"] == 0
    assert not any(item["unread"] for item in second["items"])
    assert second["lastVisitAt"] is not None

    seed(container, external_id="3", created_at=datetime.now(UTC) + timedelta(minutes=1))
    third = client.get("/feed", headers=ALICE).json()
    assert third["unreadCount"] == 1
    assert [item["id"] for item in third["items"] if item["unread"]] == ["greenhouse:acme:3"]


def test_score_mock_default_resume_cached_and_charged_once(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev", rate_limit_enabled=False)
    seed(container)
    resume = make_resume(client)

    first = client.post("/feed/greenhouse:acme:1/score", json={}, headers=ALICE)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["resumeId"] == resume["id"]
    assert 0 <= body["score"] <= 100
    assert body["rationale"]
    assert body["strengths"]
    assert body["gaps"] is not None
    assert body["cached"] is False
    assert body["demo"] is True
    assert client.get("/quota", headers=ALICE).json()["used"] == 1

    repeat = client.post("/feed/greenhouse:acme:1/score", json={}, headers=ALICE).json()
    assert repeat["cached"] is True
    assert repeat["score"] == body["score"]
    assert client.get("/quota", headers=ALICE).json()["used"] == 1

    detail = client.get("/feed/greenhouse:acme:1", headers=ALICE).json()
    assert detail["latestScore"]["score"] == body["score"]
    assert detail["scores"][0]["resumeId"] == resume["id"]


def test_score_explicit_resume_and_errors(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev", rate_limit_enabled=False)
    seed(container)
    # No saved resume yet.
    response = client.post("/feed/greenhouse:acme:1/score", json={}, headers=ALICE)
    assert response.status_code == 422
    assert response.json()["code"] == "no_saved_resume"

    other = make_resume(client, BOB, "Bob resume")
    response = client.post("/feed/greenhouse:acme:1/score", json={"resumeId": other["id"]}, headers=ALICE)
    assert response.status_code == 404

    mine = make_resume(client)
    second = make_resume(client, ALICE, "Second resume")
    assert (
        client.post("/feed/greenhouse:acme:1/score", json={"resumeId": second["id"]}, headers=ALICE).status_code == 200
    )
    assert client.get("/quota", headers=ALICE).json()["used"] == 1
    # A different resume is a different cache entry and charges again.
    assert client.post("/feed/greenhouse:acme:1/score", json={"resumeId": mine["id"]}, headers=ALICE).status_code == 200
    assert client.get("/quota", headers=ALICE).json()["used"] == 2


def test_score_quota_exhausted_but_cache_still_serves(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev", rate_limit_enabled=False, user_daily_generation_limit=1)
    seed(container, external_id="1")
    seed(container, external_id="2", content_hash="hash-2")
    make_resume(client)

    assert client.post("/feed/greenhouse:acme:1/score", json={}, headers=ALICE).status_code == 200
    blocked = client.post("/feed/greenhouse:acme:2/score", json={}, headers=ALICE)
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "quota_exceeded"
    assert blocked.headers.get("retry-after")
    # The cached score needs no generation, so the quota does not block it.
    cached = client.post("/feed/greenhouse:acme:1/score", json={}, headers=ALICE)
    assert cached.status_code == 200
    assert cached.json()["cached"] is True


def test_score_without_description_is_422_and_free(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev", rate_limit_enabled=False)
    seed(container, description=None)
    make_resume(client)
    response = client.post("/feed/greenhouse:acme:1/score", json={}, headers=ALICE)
    assert response.status_code == 422
    assert response.json()["code"] == "posting_description_unavailable"
    assert client.get("/quota", headers=ALICE).json()["used"] == 0
