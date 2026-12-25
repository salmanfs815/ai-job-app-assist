"""The admin page's API: who may call it, and that the daily counts match what happened."""

import asyncio
from typing import Any

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.auth.principal import ADMIN_ROLE
from app.auth.tokens import EntraTokenValidator, JwksCache
from app.repositories.base import RepositoryUnavailableError
from app.repositories.memory import InMemoryRollupRepository
from tests.conftest import ClientFactory
from tests.support import API_CLIENT_ID, ISSUER, TENANT_ID, FakeJwks, SigningKey, make_token

ALICE = {"X-Dev-User": "alice"}
ADMIN = {"X-Dev-User": "root", "X-Dev-Roles": ADMIN_ROLE}
GENERATE = {
    "resume_text": "Backend engineer with Python, FastAPI and Azure experience.",
    "job_description_text": "Seeking a backend engineer to build Python APIs and reliable cloud services.",
}


def test_only_tokens_with_the_admin_role_are_let_in(make_client: ClientFactory) -> None:
    client, container = make_client(
        environment="production",
        auth_mode="entra",
        entra_tenant_id=TENANT_ID,
        entra_tenant_subdomain="jobassist",
        entra_api_client_id=API_CLIENT_ID,
        rate_limit_enabled=False,
    )
    key = SigningKey("test-key")
    container.token_validator = EntraTokenValidator(
        issuer=ISSUER,
        audiences=container.settings.resolved_entra_audiences,
        jwks=JwksCache(FakeJwks(key)),
        required_scope="access_as_user",
    )

    def status(headers: dict[str, str]) -> int:
        return client.get("/admin/analytics", headers=headers).status_code

    def bearer(signing_key: SigningKey, **claims: Any) -> dict[str, str]:
        return {"Authorization": f"Bearer {make_token(signing_key, **claims)}"}

    assert status(bearer(key, roles=[ADMIN_ROLE])) == 200
    assert status({}) == 401
    assert status(bearer(SigningKey("test-key"), roles=[ADMIN_ROLE])) == 401  # forged signature
    assert status(bearer(key)) == 403
    assert status(bearer(key, roles=["admin", "Postings.Ingest"])) == 403
    # An application is never an admin, whatever roles it holds.
    assert status(bearer(key, scp=None, roles=[ADMIN_ROLE], azp="watcher")) == 403
    # Development headers mean nothing here.
    assert status(ADMIN) == 401


def test_every_admin_route_requires_the_role(client: TestClient) -> None:
    from app.api.routers.admin import router

    routes = [route for route in router.routes if isinstance(route, APIRoute)]
    assert routes
    for route in routes:
        for method in route.methods:
            assert client.request(method, route.path).status_code == 401, route.path


def test_the_counts_match_what_happened(make_client: ClientFactory) -> None:
    client, container = make_client(
        auth_mode="dev", rate_limit_enabled=False, guest_daily_generation_limit=1, user_daily_generation_limit=5
    )
    for _ in range(2):
        client.get("/me", headers=ALICE)
        client.post("/generate/resume-suggestions", json=GENERATE, headers=ALICE)
    for _ in range(3):  # one allowed, two refused
        client.post("/generate/resume-suggestions", json=GENERATE)
    asyncio.run(container.ingestion.ingest_batch([{"eventId": "broken"}]))

    response = client.get("/admin/analytics", params={"days": 7}, headers=ADMIN)

    assert response.status_code == 200
    body = response.json()
    assert body["accounts"] == 1
    assert body["budget"]["limitUsd"] == container.settings.global_daily_llm_budget_usd
    assert len(body["days"]) == 7
    today, earlier = body["days"][-1], body["days"][:-1]
    assert (today["signups"], today["activeUsers"]) == (1, 1)
    assert (today["generations"], today["userGenerations"], today["guestGenerations"]) == (3, 2, 1)
    assert (today["userQuotaRefusals"], today["guestQuotaRefusals"]) == (0, 2)
    assert (today["eventsApplied"], today["eventsRejected"]) == (0, 1)
    assert today["inputTokens"] > 0
    assert today["estimatedCostUsd"] == 0  # mock mode is free
    assert all(day["generations"] == day["activeUsers"] == 0 for day in earlier)
    # Totals only: nothing that identifies a person.
    assert "alice" not in response.text


def test_budget_refusals_are_counted(make_client: ClientFactory) -> None:
    client, _ = make_client(auth_mode="dev", rate_limit_enabled=False, global_daily_llm_budget_usd=0)

    assert client.post("/generate/resume-suggestions", json=GENERATE).status_code == 503

    today = client.get("/admin/analytics", headers=ADMIN).json()["days"][-1]
    assert (today["budgetRefusals"], today["generations"]) == (1, 0)


@pytest.mark.parametrize("days", [0, 91, "many"])
def test_the_range_is_limited(make_client: ClientFactory, days: object) -> None:
    client, _ = make_client(auth_mode="dev")

    assert client.get("/admin/analytics", params={"days": str(days)}, headers=ADMIN).status_code == 422


def test_a_storage_outage_is_an_error_not_zeros(make_client: ClientFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = make_client(auth_mode="dev")

    async def down(*_: object) -> None:
        raise RepositoryUnavailableError("down")

    monkeypatch.setattr(InMemoryRollupRepository, "list_days", down)

    assert client.get("/admin/analytics", headers=ADMIN).json()["code"] == "storage_unavailable"
