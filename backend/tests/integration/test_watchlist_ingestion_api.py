"""Phase 2 slice: watchlist endpoints, HMAC internal API, ingestion and matching."""

import json
import time
import uuid
from typing import Any

from fastapi.testclient import TestClient

from app.auth.watcher import sign
from tests.conftest import ClientFactory

SECRET = "test-watcher-secret"
ALICE = {"x-dev-user": "alice"}
BOB = {"x-dev-user": "bob"}


def signed(method: str, path: str, body: bytes, secret: str = SECRET) -> dict[str, str]:
    timestamp = int(time.time())
    return {
        "x-watcher-timestamp": str(timestamp),
        "x-watcher-signature": sign(secret, timestamp=timestamp, method=method, path=path, body=body),
        "content-type": "application/json",
    }


def event(
    event_type: str = "posting.created", title: str = "Senior Backend Engineer", **posting: Any
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "key": "greenhouse:acme:1",
        "platform": "greenhouse",
        "externalId": "1",
        "company": "Acme",
        "title": title,
        "locations": ["Vancouver, BC"],
        "remote": "hybrid",
        "department": None,
        "employmentType": "FullTime",
        "compensation": {"min": 140000, "max": 170000, "currency": "CAD", "interval": "year"},
        "url": "https://boards.greenhouse.io/acme/jobs/1",
        "applyUrl": "https://boards.greenhouse.io/acme/jobs/1",
        "descriptionText": "Build backend services.",
        "publishedAt": "2026-12-20T00:00:00Z",
        "updatedAt": None,
        "contentHash": "abc123",
    }
    body.update(posting)
    if event_type == "posting.closed":
        body = {"key": body["key"], "platform": "greenhouse", "externalId": "1"}
    return {
        "eventId": str(uuid.uuid4()),
        "type": event_type,
        "occurredAt": "2026-12-20T12:00:00Z",
        "target": {"platform": "greenhouse", "token": "acme"},
        "posting": body,
    }


def post_batch(client: TestClient, events: list[dict[str, Any]], secret: str = SECRET) -> Any:
    body = json.dumps({"events": events}).encode()
    return client.post(
        "/internal/postings:batch", content=body, headers=signed("POST", "/internal/postings:batch", body, secret)
    )


def watch(client: TestClient, headers: dict[str, str], keywords: list[str]) -> None:
    response = client.post(
        "/watchlist/companies",
        json={"platform": "greenhouse", "token": "acme", "companyName": "Acme"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    response = client.put(
        "/watchlist/criteria",
        json={"includeKeywords": keywords, "excludeKeywords": [], "titleOnly": False, "locations": [], "remote": "any"},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def test_watchlist_crud_and_targets_union(make_client: ClientFactory) -> None:
    client, _ = make_client(auth_mode="dev", watcher_hmac_secret=SECRET)
    assert client.get("/watchlist", headers=ALICE).json() == {
        "companies": [],
        "criteria": {
            "includeKeywords": [],
            "excludeKeywords": [],
            "titleOnly": False,
            "locations": [],
            "remote": "any",
        },
        "updatedAt": None,
    }
    watch(client, ALICE, ["backend"])
    watch(client, BOB, ["frontend"])

    body = b""
    response = client.get("/internal/watch-targets", headers=signed("GET", "/internal/watch-targets", body))
    assert response.status_code == 200
    assert response.json() == {"companyBoards": [{"platform": "greenhouse", "token": "acme", "region": "global"}]}

    assert client.delete("/watchlist/companies/greenhouse/acme", headers=ALICE).status_code == 204
    response = client.get("/internal/watch-targets", headers=signed("GET", "/internal/watch-targets", body))
    assert len(response.json()["companyBoards"]) == 1  # Bob still subscribes
    assert client.delete("/watchlist/companies/greenhouse/acme", headers=BOB).status_code == 204
    response = client.get("/internal/watch-targets", headers=signed("GET", "/internal/watch-targets", body))
    assert response.json() == {"companyBoards": []}


def test_watchlist_requires_sign_in(make_client: ClientFactory) -> None:
    client, _ = make_client(auth_mode="dev", watcher_hmac_secret=SECRET)
    assert client.get("/watchlist").status_code == 401


def test_ingestion_matches_two_users_once_each_and_replay_is_noop(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev", watcher_hmac_secret=SECRET)
    watch(client, ALICE, ["backend"])
    watch(client, BOB, ["frontend"])  # does not match the backend posting

    created = event()
    response = post_batch(client, [created])
    assert response.status_code == 200, response.text
    assert response.json() == {"results": [{"eventId": created["eventId"], "status": "applied", "error": None}]}

    # Replay: duplicate, and nothing changes.
    response = post_batch(client, [created])
    assert response.json()["results"][0]["status"] == "duplicate"

    import asyncio

    alice_matches = asyncio.run(container.matches.list_for_user("dev-alice"))
    bob_matches = asyncio.run(container.matches.list_for_user("dev-bob"))
    assert len(alice_matches) == 1
    assert alice_matches[0].title == "Senior Backend Engineer"
    assert bob_matches == []


def test_updated_refreshes_snapshot_and_closed_marks_match(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev", watcher_hmac_secret=SECRET)
    watch(client, ALICE, ["backend"])
    assert post_batch(client, [event()]).status_code == 200
    assert post_batch(client, [event("posting.updated", title="Staff Backend Engineer")]).status_code == 200

    import asyncio

    matches = asyncio.run(container.matches.list_for_user("dev-alice"))
    assert len(matches) == 1
    assert matches[0].title == "Staff Backend Engineer"
    assert matches[0].posting_closed is False

    assert client.patch(f"/feed/{matches[0].id}", json={"status": "applied"}, headers=ALICE).status_code == 200
    assert post_batch(client, [event("posting.closed")]).status_code == 200
    matches = asyncio.run(container.matches.list_for_user("dev-alice"))
    assert len(matches) == 1
    assert matches[0].posting_closed is True
    # The application outlives the listing.
    assert [change.status.value for change in matches[0].history] == ["new", "applied"]


def test_one_bad_event_never_fails_the_batch(make_client: ClientFactory) -> None:
    client, _ = make_client(auth_mode="dev", watcher_hmac_secret=SECRET)
    watch(client, ALICE, ["backend"])
    good = event()
    bad = event()
    bad["posting"]["key"] = "greenhouse:other:1"
    response = post_batch(client, [bad, good])
    assert response.status_code == 200
    results = response.json()["results"]
    assert results[0]["status"] == "rejected"
    assert results[1]["status"] == "applied"


def test_internal_endpoints_reject_bad_credentials_and_user_tokens(make_client: ClientFactory) -> None:
    client, _ = make_client(auth_mode="dev", watcher_hmac_secret=SECRET)
    body = json.dumps({"events": []}).encode()
    assert client.post("/internal/postings:batch", content=body).status_code == 401
    assert post_batch(client, [], secret="wrong").status_code == 401
    assert (
        client.post(
            "/internal/postings:batch",
            content=body,
            headers={"authorization": "Bearer <redacted>", "content-type": "application/json"},
        ).status_code
        == 401
    )
    assert client.get("/internal/watch-targets", headers=ALICE).status_code == 401


def test_internal_endpoints_fail_closed_without_secret(make_client: ClientFactory) -> None:
    client, _ = make_client(auth_mode="dev")
    body = json.dumps({"events": []}).encode()
    response = client.post(
        "/internal/postings:batch", content=body, headers=signed("POST", "/internal/postings:batch", body)
    )
    assert response.status_code == 401


def test_batch_over_100_events_is_whole_request_422(make_client: ClientFactory) -> None:
    client, _ = make_client(auth_mode="dev", watcher_hmac_secret=SECRET)
    assert post_batch(client, [event() for _ in range(101)]).status_code == 422


def set_criteria(client: TestClient, headers: dict[str, str], keywords: list[str]) -> None:
    response = client.put(
        "/watchlist/criteria",
        json={"includeKeywords": keywords, "excludeKeywords": [], "titleOnly": False, "locations": [], "remote": "any"},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def test_loosening_criteria_rematches_stored_postings(make_client: ClientFactory) -> None:
    import asyncio

    client, container = make_client(auth_mode="dev", watcher_hmac_secret=SECRET)
    watch(client, ALICE, ["frontend"])  # backend posting is filtered out at ingestion
    assert post_batch(client, [event()]).status_code == 200
    assert asyncio.run(container.matches.list_for_user("dev-alice")) == []

    set_criteria(client, ALICE, ["backend"])  # loosening brings the stored posting in
    matches = asyncio.run(container.matches.list_for_user("dev-alice"))
    assert [match.title for match in matches] == ["Senior Backend Engineer"]

    set_criteria(client, ALICE, ["backend"])  # re-saving is idempotent, no duplicate
    assert len(asyncio.run(container.matches.list_for_user("dev-alice"))) == 1

    set_criteria(client, ALICE, ["frontend"])  # tightening never removes existing matches
    assert len(asyncio.run(container.matches.list_for_user("dev-alice"))) == 1


def test_adding_company_backfills_open_postings_but_not_dismissed_or_closed(
    make_client: ClientFactory,
) -> None:
    import asyncio

    from app.domain.postings import MatchStatus

    client, container = make_client(auth_mode="dev", watcher_hmac_secret=SECRET)
    watch(client, BOB, ["backend"])  # Bob's subscription gets the board ingested
    closed = event(key="greenhouse:acme:2", externalId="2", title="Backend Engineer, Platform")
    assert post_batch(client, [event(), closed]).status_code == 200
    closed_event = event("posting.closed")
    closed_event["posting"] = {"key": "greenhouse:acme:2", "platform": "greenhouse", "externalId": "2"}
    assert post_batch(client, [closed_event]).status_code == 200

    # Alice joins later with default (match-everything) criteria: the open posting
    # is backfilled, the closed one is not surfaced.
    response = client.post(
        "/watchlist/companies",
        json={"platform": "greenhouse", "token": "acme", "companyName": "Acme"},
        headers=ALICE,
    )
    assert response.status_code == 201, response.text
    matches = asyncio.run(container.matches.list_for_user("dev-alice"))
    assert [match.posting_key for match in matches] == ["greenhouse:acme:1"]

    # Dismissing then re-saving criteria does not resurface the match.
    assert client.post("/feed/greenhouse:acme:1/dismiss", headers=ALICE).status_code == 200
    set_criteria(client, ALICE, [])
    matches = asyncio.run(container.matches.list_for_user("dev-alice"))
    assert len(matches) == 1
    assert matches[0].status is MatchStatus.DISMISSED
