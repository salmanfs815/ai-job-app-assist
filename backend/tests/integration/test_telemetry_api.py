"""Baseline tracing: traceparent propagation, ingestion span attributes,
problem+json traceId, and log trace fields (ADR 0009)."""

import json
import logging

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.core.logging import JsonFormatter
from app.core.telemetry import get_tracer, setup_telemetry
from app.main import create_app
from tests.conftest import make_settings
from tests.integration.test_watchlist_ingestion_api import ALICE, SECRET, event, signed, watch

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
TRACEPARENT = f"00-{TRACE_ID}-00f067aa0ba902b7-01"


@pytest.fixture
def exporter() -> InMemorySpanExporter:
    return InMemorySpanExporter()


@pytest.fixture
def client(exporter: InMemorySpanExporter) -> TestClient:
    settings = make_settings(auth_mode="dev", watcher_hmac_secret=SECRET)
    app = create_app(settings)
    setup_telemetry(app, settings, span_exporter=exporter)
    return TestClient(app)


def test_watcher_trace_continues_into_ingestion(client: TestClient, exporter: InMemorySpanExporter) -> None:
    watch(client, ALICE, ["backend"])
    body = json.dumps({"events": [event()]}).encode()
    headers = signed("POST", "/internal/postings:batch", body) | {"traceparent": TRACEPARENT}
    response = client.post("/internal/postings:batch", content=body, headers=headers)
    assert response.status_code == 200, response.text

    spans = {span.name: span for span in exporter.get_finished_spans()}
    batch = spans["ingestion.batch"]
    event_span = spans["ingestion.event"]
    # The whole request is one trace: the watcher's.
    assert format(batch.context.trace_id, "032x") == TRACE_ID
    assert format(event_span.context.trace_id, "032x") == TRACE_ID
    assert event_span.parent is not None
    assert event_span.parent.span_id == batch.context.span_id
    attributes = dict(event_span.attributes or {})
    assert attributes["event.type"] == "posting.created"
    assert attributes["posting.key"] == "greenhouse:acme:1"
    assert attributes["ingest.result"] == "applied"
    assert attributes["match.user_count"] == 1
    assert attributes["event.id"]


def test_large_batch_uses_span_events(client: TestClient, exporter: InMemorySpanExporter) -> None:
    events = [event(externalId=str(i), key=f"greenhouse:acme:{i}") for i in range(11)]
    body = json.dumps({"events": events}).encode()
    response = client.post(
        "/internal/postings:batch", content=body, headers=signed("POST", "/internal/postings:batch", body)
    )
    assert response.status_code == 200, response.text
    spans = exporter.get_finished_spans()
    assert not [span for span in spans if span.name == "ingestion.event"]
    batch = next(span for span in spans if span.name == "ingestion.batch")
    assert len(batch.events) == 11
    assert dict(batch.events[0].attributes or {})["ingest.result"] == "applied"


def test_problem_response_carries_trace_id(client: TestClient) -> None:
    response = client.get("/watchlist", headers={"traceparent": TRACEPARENT})
    assert response.status_code == 401
    assert response.json()["traceId"] == TRACE_ID


def test_log_lines_carry_trace_and_span_ids() -> None:
    with get_tracer(__name__).start_as_current_span("test-span"):
        record = logging.LogRecord("app.test", logging.INFO, __file__, 1, "hello", (), None)
        payload = json.loads(JsonFormatter().format(record))
    assert len(payload["trace_id"]) == 32
    assert len(payload["span_id"]) == 16
