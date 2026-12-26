"""Phase 2 slice 4: seeded local demo data, visible through the normal API."""

import asyncio

from app.services.demo_seed import seed_demo_data
from tests.conftest import ClientFactory

DEMO = {"x-dev-user": "demo"}


def test_seeded_demo_is_visible_to_the_demo_user(make_client: ClientFactory) -> None:
    client, _ = make_client(auth_mode="dev", seed_demo_data=True)
    with client:  # entering the client runs the lifespan, which seeds
        resumes = client.get("/resumes", headers=DEMO).json()["items"]
        assert [(r["name"], r["isDefault"]) for r in resumes] == [("Demo resume (fictional)", True)]

        watchlist = client.get("/watchlist", headers=DEMO).json()
        assert [c["targetKey"] for c in watchlist["companies"]] == [
            "greenhouse:demo-northwind",
            "ashby:demo-harbourlight",
        ]
        assert watchlist["criteria"]["includeKeywords"] == ["backend", "integration", "platform"]

        feed = client.get("/feed", params={"markVisited": "false"}, headers=DEMO).json()
        by_id = {item["id"]: item for item in feed["items"] if ":past-" not in item["id"]}
        # The designer posting does not match the criteria; the dismissed
        # contract posting is hidden by default. Four matches remain, besides the history.
        assert set(by_id) == {
            "greenhouse:demo-northwind:demo-1",
            "greenhouse:demo-northwind:demo-2",
            "ashby:demo-harbourlight:demo-3",
            "greenhouse:demo-northwind:demo-5",
        }
        assert feed["unreadCount"] == 3
        assert by_id["ashby:demo-harbourlight:demo-3"]["unread"] is False
        assert by_id["greenhouse:demo-northwind:demo-5"]["postingClosed"] is True
        assert all("(Demo)" in item["company"] for item in feed["items"])

        dismissed = client.get("/feed", params={"status": "dismissed"}, headers=DEMO).json()["items"]
        assert [item["id"] for item in dismissed] == ["ashby:demo-harbourlight:demo-4"]

        # Scoring works against the seeded resume in mock mode, no key needed.
        score = client.post("/feed/greenhouse:demo-northwind:demo-2/score", json={}, headers=DEMO)
        assert score.status_code == 200, score.text
        assert score.json()["demo"] is True


def test_reseeding_is_idempotent_and_keeps_unread_flags(make_client: ClientFactory) -> None:
    client, container = make_client(auth_mode="dev", seed_demo_data=True)
    with client:
        asyncio.run(
            seed_demo_data(
                users=container.users,
                resumes=container.resumes,
                watchlist=container.watchlist,
                feed=container.feed,
                ingestion=container.ingestion,
            )
        )
        assert len(client.get("/resumes", headers=DEMO).json()["items"]) == 1
        assert len(client.get("/watchlist", headers=DEMO).json()["companies"]) == 2
        feed = client.get("/feed", params={"markVisited": "false"}, headers=DEMO).json()
        assert len(feed["items"]) == 4 + 9
        assert feed["unreadCount"] == 3


def test_history_fills_the_insights_and_admin_charts(make_client: ClientFactory) -> None:
    client, _ = make_client(auth_mode="dev", seed_demo_data=True)
    with client:
        insights = client.get("/insights", headers=DEMO).json()
        assert [stage["count"] for stage in insights["funnel"]] == [14, 6, 5, 3, 1]
        assert sum(1 for week in insights["weekly"] if week["matches"]) > 5
        assert insights["skills"]["missing"][0]["skill"] == "Kafka"

        admin = client.get("/admin/analytics?days=30", headers=DEMO | {"x-dev-roles": "Admin"}).json()
        assert all(day["activeUsers"] and day["estimatedCostUsd"] for day in admin["days"][:-1])
        # Today's numbers stay real: the budget and quotas are not touched.
        assert admin["budget"]["spentUsd"] == 0


def test_demo_is_empty_without_the_flag(make_client: ClientFactory) -> None:
    client, _ = make_client(auth_mode="dev")
    with client:
        assert client.get("/resumes", headers=DEMO).json()["items"] == []
        assert client.get("/feed", headers=DEMO).json()["items"] == []
