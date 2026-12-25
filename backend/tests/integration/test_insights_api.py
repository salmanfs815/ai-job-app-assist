from datetime import UTC, datetime

from app.domain.postings import MatchStatus
from tests.conftest import ClientFactory
from tests.integration.test_feed_api import ALICE, BOB, make_resume, seed

KAFKA = "Backend engineer with Python and Kafka, building event-driven services on AWS."


def test_insights_require_sign_in(make_client: ClientFactory) -> None:
    assert make_client(auth_mode="dev")[0].get("/insights").status_code == 401


def test_insights_cover_only_the_callers_postings_and_cost_nothing(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev")
    now = datetime.now(UTC)
    seed(container, external_id="1", description=KAFKA, created_at=now)
    seed(container, external_id="2", description=KAFKA, status=MatchStatus.DISMISSED, created_at=now)
    seed(container, external_id="3", description=None, company="Globex", created_at=now)
    client.patch("/feed/greenhouse:acme:1", json={"status": "applied"}, headers=ALICE)
    make_resume(client)

    body = client.get("/insights", headers=ALICE).json()

    assert body["totalMatches"] == 3
    assert body["weekly"][-1]["matches"] == 3
    assert body["companies"][0] == {"company": "Acme", "matches": 2, "applied": 1}
    assert {entry["status"]: entry["count"] for entry in body["funnel"]}["applied"] == 1
    assert {entry["status"]: entry["count"] for entry in body["statuses"]}["dismissed"] == 1
    assert (body["medianDaysToApplied"], body["applications"]) == (0.0, 1)
    # Dismissed postings and postings without a description are left out of the skills.
    assert body["skills"]["postingsAnalyzed"] == 1
    assert {entry["skill"] for entry in body["skills"]["missing"]} == {"Event-driven architecture", "Kafka"}
    assert {entry["skill"] for entry in body["skills"]["covered"]} == {"AWS", "Python"}
    assert client.get("/quota", headers=ALICE).json()["used"] == 0

    other = client.get("/insights", headers=BOB).json()
    assert other["totalMatches"] == 0
    assert other["medianDaysToApplied"] is None
    assert other["skills"]["resumeName"] is None
