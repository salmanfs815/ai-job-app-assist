"""OpenTelemetry baseline tracing (ADR 0009).

Spans are always created (so log lines and problem+json responses can carry a
trace ID), but export is off by default: ``OTEL_TRACES_EXPORTER=none`` drops
them, ``console`` prints them locally, and ``otlp`` sends them to
``OTEL_EXPORTER_OTLP_ENDPOINT`` (a local Jaeger/collector, or Grafana Cloud
Free later). No paid backend is required.

FastAPI auto-instrumentation extracts the W3C ``traceparent`` header, so a
watcher dispatch continues into ingestion as one trace. httpx instrumentation
covers outbound calls (board resolver, JWKS). Cosmos spans come from the Azure
SDK's maintained ``azure-core-tracing-opentelemetry`` bridge.

Never put resume or job-description text in span attributes.
"""

import logging
from typing import TYPE_CHECKING

from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SimpleSpanProcessor, SpanExporter
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased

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


def _exporter(settings: "Settings") -> SpanExporter | None:
    if settings.otel_traces_exporter == "console":
        return ConsoleSpanExporter()
    if settings.otel_traces_exporter == "otlp":
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        endpoint = settings.otel_exporter_otlp_endpoint or None
        return OTLPSpanExporter(endpoint=endpoint)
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
            provider.add_span_processor(SimpleSpanProcessor(span_exporter))
    if not _provider_installed:
        provider = TracerProvider(
            resource=Resource.create({"service.name": settings.otel_service_name, "service.version": app.version}),
            sampler=ParentBased(TraceIdRatioBased(settings.otel_traces_sampler_ratio)),
        )
        exporter = span_exporter if span_exporter is not None else _exporter(settings)
        if exporter is not None:
            processor = (
                SimpleSpanProcessor(exporter)
                if isinstance(exporter, ConsoleSpanExporter) or span_exporter is not None
                else BatchSpanProcessor(exporter)
            )
            provider.add_span_processor(processor)
        trace.set_tracer_provider(provider)
        _provider_installed = True
        _enable_azure_sdk_tracing()
        logger.info(
            "Telemetry ready (exporter=%s, sampler_ratio=%s)",
            settings.otel_traces_exporter,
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
