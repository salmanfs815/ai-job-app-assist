"""Contract tests: payloads validate against contracts/watcher-assistant.openapi.yaml.

The sample event mirrors the watcher's stored outbox shape exactly (nullable
fields present, closed events carrying only key/platform/externalId), as pinned
by PostgresRepositoriesIT.outboxPayloadMatchesTheContractShapeAndRoundTrips in
the watcher repo.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "watcher-assistant.openapi.yaml"


@pytest.fixture(scope="module")
def contract() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(CONTRACT.read_text())
    return loaded


def validator_for(contract: dict[str, Any], schema_name: str) -> Draft202012Validator:
    schema = {"$ref": f"#/components/schemas/{schema_name}", "components": contract["components"]}
    return Draft202012Validator(schema)


CREATED_EVENT = {
    "eventId": "123e4567-e89b-12d3-a456-426614174000",
    "type": "posting.created",
    "occurredAt": "2026-11-10T18:00:00Z",
    "target": {"platform": "greenhouse", "token": "acme"},
    "posting": {
        "key": "greenhouse:acme:1",
        "platform": "greenhouse",
        "externalId": "1",
        "company": "Acme",
        "title": "Senior Backend Engineer",
        "locations": ["Vancouver, BC"],
        "remote": "hybrid",
        "department": None,
        "employmentType": "FullTime",
        "compensation": {"min": 140000, "max": 170000, "currency": "CAD", "interval": "year"},
        "url": "https://boards.greenhouse.io/acme/jobs/1",
        "applyUrl": "https://boards.greenhouse.io/acme/jobs/1",
        "descriptionText": "Build backend services.",
        "publishedAt": "2026-11-09T00:00:00Z",
        "updatedAt": None,
        "contentHash": "abc123",
    },
}

CLOSED_EVENT = {
    "eventId": "123e4567-e89b-12d3-a456-426614174001",
    "type": "posting.closed",
    "occurredAt": "2026-11-10T18:00:00Z",
    "target": {"platform": "greenhouse", "token": "acme"},
    "posting": {"key": "greenhouse:acme:9", "platform": "greenhouse", "externalId": "9"},
}


def test_contract_declares_both_internal_endpoints(contract: dict[str, Any]) -> None:
    assert set(contract["paths"]) == {"/internal/watch-targets", "/internal/postings:batch"}


def test_batch_and_results_validate(contract: dict[str, Any]) -> None:
    validator_for(contract, "PostingsBatch").validate({"events": [CREATED_EVENT, CLOSED_EVENT]})
    validator_for(contract, "BatchResults").validate(
        {
            "results": [
                {"eventId": CREATED_EVENT["eventId"], "status": "applied", "error": None},
                {"eventId": CLOSED_EVENT["eventId"], "status": "duplicate", "error": None},
            ]
        }
    )


def test_watch_targets_validate(contract: dict[str, Any]) -> None:
    validator_for(contract, "WatchTargets").validate(
        {
            "companyBoards": [
                {"platform": "greenhouse", "token": "acme", "region": "global"},
                {"platform": "lever", "token": "acme", "region": "eu"},
            ]
        }
    )


def test_batch_over_100_events_violates_contract(contract: dict[str, Any]) -> None:
    validator = validator_for(contract, "PostingsBatch")
    errors = list(validator.iter_errors({"events": [CREATED_EVENT] * 101}))
    assert errors
