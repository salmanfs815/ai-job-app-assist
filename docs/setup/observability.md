# Observability (baseline tracing)

OpenTelemetry tracing is built in but export is off by default (ADR 0009).
Spans are always created, so log lines carry `trace_id`/`span_id` and error
responses carry `traceId` even with no exporter configured.

## See traces locally

Start the Jaeger all-in-one from the Compose `observability` profile and point
the API at it:

```bash
OTEL_TRACES_EXPORTER=otlp docker compose --profile observability up
```

The backend service already defaults `OTEL_EXPORTER_OTLP_ENDPOINT` to
`http://jaeger:4318/v1/traces`. Open http://localhost:16686, pick the
`ai-job-app-assist-api` service, and search. Ingestion spans are searchable by
the `posting.key` and `event.id` attributes; a watcher request that sends a
W3C `traceparent` header continues into `ingestion.batch` as one trace.

Without Docker, `OTEL_TRACES_EXPORTER=console` prints spans to stdout instead.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `OTEL_TRACES_EXPORTER` | `none` | `none` (drop), `console`, or `otlp` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | unset | OTLP/HTTP traces endpoint (required for `otlp` outside Compose) |
| `OTEL_SERVICE_NAME` | `ai-job-app-assist-api` | `service.name` resource attribute |
| `OTEL_TRACES_SAMPLER_RATIO` | `1.0` | Parent-based sampling ratio |

Production export stays off unless these are set on the Container App; no paid
backend is required. Phase 3 adds GenAI LLM spans, metrics and a dashboard.
