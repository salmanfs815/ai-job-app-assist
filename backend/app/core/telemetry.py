"""OpenTelemetry tracing (ADR 0009) and metrics (ADR 0016).

Spans are always created (so log lines and problem+json responses can carry a
trace ID), but export is off by default: ``OTEL_TRACES_EXPORTER=none`` drops
them, ``console`` prints them locally, and ``otlp`` sends them to
``OTEL_EXPORTER_OTLP_ENDPOINT`` (the local Grafana stack). No paid backend is
required. Metrics work the same way through ``OTEL_METRICS_EXPORTER``.

FastAPI auto-instrumentation extracts the W3C ``traceparent`` header, so a
watcher dispatch continues into ingestion as one trace. httpx instrumentation
covers outbound calls (board resolver, JWKS). Cosmos spans come from the Azure
SDK's maintained ``azure-core-tracing-opentelemetry`` bridge.

Never put resume or job-description text in span attributes. Exceptions are the
indirect route: their messages can quote a request, so every exporter is wrapped
to keep the exception type and drop its message and stack trace. Logs keep both.
"""

import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING

from opentelemetry import metrics, trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import ConsoleMetricExporter, MetricExporter, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
from opentelemetry.semconv.attributes.exception_attributes import EXCEPTION_MESSAGE, EXCEPTION_STACKTRACE
from opentelemetry.trace import Status

from app.core.metrics import instruments

if TYPE_CHECKING:
    from fastapi import FastAPI

    from app.core.settings import Settings

logger = logging.getLogger(__name__)

_provider_installed = False
_httpx_instrumented = False


def get_tracer(name: str = "app") -> trace.Tracer:
    return trace.get_tracer(name)


def current_trace_id() -> str | None:
    context = trace.get_current_span().get_span_context()
    if not context.is_valid:
        return None
    return format(context.trace_id, "032x")


def current_span_id() -> str | None:
    context = trace.get_current_span().get_span_context()
    if not context.is_valid:
        return None
    return format(context.span_id, "016x")


class ContentFreeExporter(SpanExporter):
    """Removes free text that instrumentation copies from exceptions, then passes spans on."""

    def __init__(self, inner: SpanExporter) -> None:
        self._inner = inner

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        return self._inner.export([_without_exception_text(span) for span in spans])

    def shutdown(self) -> None:
        self._inner.shutdown()

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return self._inner.force_flush(timeout_millis)


def _without_exception_text(span: ReadableSpan) -> ReadableSpan:
    if not span.status.description and not any(event.name == "exception" for event in span.events):
        return span
    dropped = {EXCEPTION_MESSAGE, EXCEPTION_STACKTRACE}
    return ReadableSpan(
        name=span.name,
        context=span.context,
        parent=span.parent,
        resource=span.resource,
        attributes=span.attributes,
        events=[
            Event(
                event.name,
                {key: value for key, value in (event.attributes or {}).items() if key not in dropped},
                event.timestamp,
            )
            for event in span.events
        ],
        links=span.links,
        kind=span.kind,
        status=Status(span.status.status_code),
        start_time=span.start_time,
        end_time=span.end_time,
        instrumentation_scope=span.instrumentation_scope,
    )


def _exporter(settings: "Settings") -> SpanExporter | None:
    if settings.otel_traces_exporter == "console":
        return ConsoleSpanExporter()
    if settings.otel_traces_exporter == "otlp":
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        return OTLPSpanExporter(endpoint=settings.otlp_endpoint("traces"))
    return None


def _metric_exporter(settings: "Settings") -> MetricExporter | None:
    if settings.otel_metrics_exporter == "console":
        return ConsoleMetricExporter()
    if settings.otel_metrics_exporter == "otlp":
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter

        return OTLPMetricExporter(endpoint=settings.otlp_endpoint("metrics"))
    return None


def setup_telemetry(app: "FastAPI", settings: "Settings", *, span_exporter: SpanExporter | None = None) -> None:
    """Install the tracer provider (once) and instrument this app.

    ``span_exporter`` is a test seam (in-memory exporter); production export is
    chosen from settings.
    """
    global _provider_installed, _httpx_instrumented
    if _provider_installed and span_exporter is not None:
        # Test seam: attach the in-memory exporter to the live provider.
        provider = trace.get_tracer_provider()
        if isinstance(provider, TracerProvider):
            provider.add_span_processor(SimpleSpanProcessor(ContentFreeExporter(span_exporter)))
    if not _provider_installed:
        resource = Resource.create({"service.name": settings.otel_service_name, "service.version": app.version})
        provider = TracerProvider(
            resource=resource,
            sampler=ParentBased(TraceIdRatioBased(settings.otel_traces_sampler_ratio)),
        )
        exporter = span_exporter if span_exporter is not None else _exporter(settings)
        if exporter is not None:
            processor = (
                SimpleSpanProcessor(ContentFreeExporter(exporter))
                if isinstance(exporter, ConsoleSpanExporter) or span_exporter is not None
                else BatchSpanProcessor(ContentFreeExporter(exporter))
            )
            provider.add_span_processor(processor)
        trace.set_tracer_provider(provider)
        metric_exporter = _metric_exporter(settings)
        if metric_exporter is not None:
            # Interval: OTEL_METRIC_EXPORT_INTERVAL (milliseconds), read by the SDK; 60 s by default.
            metrics.set_meter_provider(
                MeterProvider(resource=resource, metric_readers=[PeriodicExportingMetricReader(metric_exporter)])
            )
            instruments.start_counters()
        _provider_installed = True
        _enable_azure_sdk_tracing()
        logger.info(
            "Telemetry ready (exporter=%s, metrics=%s, sampler_ratio=%s)",
            settings.otel_traces_exporter,
            settings.otel_metrics_exporter,
            settings.otel_traces_sampler_ratio,
        )
    if not getattr(app.state, "telemetry_instrumented", False):
        FastAPIInstrumentor.instrument_app(app)
        app.state.telemetry_instrumented = True
    if not _httpx_instrumented:
        HTTPXClientInstrumentor().instrument()
        _httpx_instrumented = True


def _enable_azure_sdk_tracing() -> None:
    """Route Azure SDK (Cosmos) spans through OpenTelemetry."""
    try:
        from azure.core.settings import settings as azure_settings
        from azure.core.tracing.ext.opentelemetry_span import OpenTelemetrySpan

        azure_settings.tracing_implementation = OpenTelemetrySpan
    except Exception:
        logger.warning("Azure SDK tracing bridge unavailable; Cosmos spans disabled", exc_info=True)
