"""LLM spans and metrics (ADR 0016): right numbers, and never any prompt or output text."""

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import APIStatusError
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode

from app.api.container import AppContainer
from app.core import metrics
from app.core.settings import Settings
from app.core.telemetry import get_tracer, setup_telemetry
from app.main import create_app
from tests.conftest import ClientFactory, make_settings
from tests.unit.test_llm_client import FakeOpenAI, FakeStream, chunk

SECRET = "ZEBRA-7741"  # stands for anything a person typed or the model wrote
PAYLOAD = {
    "resume_text": f"Backend engineer with Python experience. {SECRET}",
    "job_description_text": f"Seeking a backend engineer to build reliable services. {SECRET}",
    "tone": SECRET,
    "company_name": SECRET,
    "role_title": SECRET,
}


class Telemetry:
    def __init__(self) -> None:
        self.exporter = InMemorySpanExporter()
        self._reader = InMemoryMetricReader()
        self.meter = MeterProvider(metric_readers=[self._reader]).get_meter("test")

    def llm_span(self) -> ReadableSpan:
        [span] = [span for span in self.exporter.get_finished_spans() if span.name.startswith("chat ")]
        return span

    def points(self, name: str) -> list[Any]:
        data = self._reader.get_metrics_data()
        found = [
            point
            for resource in (data.resource_metrics if data else [])
            for scope in resource.scope_metrics
            for metric in scope.metrics
            if metric.name == name
            for point in metric.data.data_points
        ]
        return found

    def everything(self) -> str:
        data = self._reader.get_metrics_data()
        return "".join(span.to_json() for span in self.exporter.get_finished_spans()) + (data.to_json() if data else "")


@pytest.fixture
def telemetry(monkeypatch: pytest.MonkeyPatch) -> Iterator[Telemetry]:
    captured = Telemetry()
    monkeypatch.setattr(metrics, "instruments", metrics.Instruments(captured.meter))
    yield captured
    captured.exporter.shutdown()


def app_with(telemetry: Telemetry, result: Any, **overrides: Any) -> TestClient:
    """The real app with only the OpenAI client replaced."""
    settings = make_settings(openai_api_key="sk-test", rate_limit_enabled=False, **overrides)
    app = create_app(settings)
    container: AppContainer = app.state.container
    container.llm._client_factory = lambda **_: FakeOpenAI(result)
    setup_telemetry(app, settings, span_exporter=telemetry.exporter)
    return TestClient(app, raise_server_exceptions=False)


def finished(reason: str) -> SimpleNamespace:
    last = chunk("")
    last.choices[0].finish_reason = reason
    return last


def test_a_generation_is_described_by_one_span_and_its_metrics(telemetry: Telemetry) -> None:
    stream = FakeStream([chunk(f"Hello {SECRET}"), chunk(" there"), finished("stop"), chunk(usage=(1200, 300))])
    client = app_with(telemetry, stream)

    assert client.post("/generate/cover-letter", json=PAYLOAD).status_code == 200

    span = telemetry.llm_span()
    attributes = dict(span.attributes or {})
    assert span.name == "chat gpt-4.1-mini"
    assert span.kind is SpanKind.CLIENT
    assert span.parent is not None  # belongs to the request's trace
    assert span.status.status_code is StatusCode.UNSET
    first_token = attributes.pop("gen_ai.response.time_to_first_chunk")
    assert isinstance(first_token, float)
    assert attributes == {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": "openai",
        "gen_ai.request.model": "gpt-4.1-mini",
        "gen_ai.request.temperature": 0.4,
        "gen_ai.request.max_tokens": make_settings().llm_max_output_tokens,
        "gen_ai.response.model": "gpt-4.1-mini-2025-04-14",
        "gen_ai.response.finish_reasons": ("stop",),
        "gen_ai.usage.input_tokens": 1200,
        "gen_ai.usage.output_tokens": 300,
        "jobassist.feature": "cover_letter",
    }

    tokens = telemetry.points("gen_ai.client.token.usage")
    assert {p.attributes["gen_ai.token.type"]: p.sum for p in tokens} == {"input": 1200, "output": 300}
    [duration] = telemetry.points("gen_ai.client.operation.duration")
    [first] = telemetry.points("gen_ai.client.operation.time_to_first_chunk")
    assert duration.count == first.count == 1
    assert 0 <= first.sum <= duration.sum
    assert "error.type" not in duration.attributes
    # $0.40 and $1.60 per million tokens.
    assert telemetry.points("jobassist.llm.cost")[0].value == pytest.approx(0.00096)
    assert telemetry.points("jobassist.budget.spent")[0].value == pytest.approx(0.00096)
    assert telemetry.points("jobassist.budget.limit")[0].value == 1.0
    assert SECRET not in telemetry.everything()


def provider_error() -> APIStatusError:
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    message = f"Invalid prompt: {SECRET}"
    return APIStatusError(message, response=httpx.Response(400, request=request), body={"message": message})


@pytest.mark.parametrize(
    ("error", "error_type"),
    [(provider_error(), "400"), (RuntimeError(f"cannot process {SECRET}"), "RuntimeError")],
    ids=["provider error", "unexpected error"],
)
def test_failures_are_recorded_without_quoting_the_request(
    telemetry: Telemetry, error: Exception, error_type: str
) -> None:
    client = app_with(telemetry, error)

    client.post("/generate/resume-suggestions", json=PAYLOAD)

    span = telemetry.llm_span()
    assert span.status.status_code is StatusCode.ERROR
    assert dict(span.attributes or {})["error.type"] == error_type
    assert telemetry.points("gen_ai.client.operation.duration")[0].attributes["error.type"] == error_type
    assert telemetry.points("gen_ai.client.operation.time_to_first_chunk") == []
    assert SECRET not in telemetry.everything()


def test_exceptions_on_any_span_keep_their_type_only(telemetry: Telemetry) -> None:
    app_with(telemetry, None)

    def fail() -> None:
        with get_tracer("test").start_as_current_span("some work"):
            raise ValueError(SECRET)

    with pytest.raises(ValueError, match=SECRET):
        fail()

    [span] = [span for span in telemetry.exporter.get_finished_spans() if span.name == "some work"]
    assert span.status.status_code is StatusCode.ERROR
    [event] = span.events
    assert dict(event.attributes or {})["exception.type"] == "ValueError"
    assert SECRET not in telemetry.everything()


async def test_a_closed_browser_is_not_counted_as_a_failure(telemetry: Telemetry, make_client: ClientFactory) -> None:
    client, container = make_client()
    setup_telemetry(client.app, container.settings, span_exporter=telemetry.exporter)  # type: ignore[arg-type]
    stream = container.llm.stream_markdown([], feature="score", temperature=0.2, mock_text="text " * 50)

    await anext(stream)
    await stream.aclose()  # type: ignore[attr-defined]

    span = telemetry.llm_span()
    assert dict(span.attributes or {})["error.type"] == "client_disconnected"
    assert span.status.status_code is StatusCode.UNSET


def test_refusals_are_counted(telemetry: Telemetry, make_client: ClientFactory) -> None:
    client, _ = make_client(guest_daily_generation_limit=1, rate_limit_enabled=False)
    codes = [client.post("/generate/resume-suggestions", json=PAYLOAD).status_code for _ in range(3)]
    broke, _ = make_client(global_daily_llm_budget_usd=0, rate_limit_enabled=False)
    codes.append(broke.post("/generate/resume-suggestions", json=PAYLOAD).status_code)

    assert codes == [200, 429, 429, 503]
    [refused] = telemetry.points("jobassist.quota.refusals")
    assert (refused.value, dict(refused.attributes)) == (2, {"jobassist.scope": "guest"})
    assert telemetry.points("jobassist.budget.refusals")[0].value == 1


@pytest.mark.parametrize("configured", ["http://lgtm:4318", "http://lgtm:4318/", "http://lgtm:4318/v1/traces"])
def test_one_endpoint_setting_serves_both_signals(configured: str) -> None:
    settings: Settings = make_settings(otel_exporter_otlp_endpoint=configured)

    assert settings.otlp_endpoint("traces") == "http://lgtm:4318/v1/traces"
    assert settings.otlp_endpoint("metrics") == "http://lgtm:4318/v1/metrics"


def test_nothing_is_exported_by_default() -> None:
    settings = make_settings()

    assert (settings.otel_traces_exporter, settings.otel_metrics_exporter) == ("none", "none")
    assert settings.otlp_endpoint("metrics") is None
