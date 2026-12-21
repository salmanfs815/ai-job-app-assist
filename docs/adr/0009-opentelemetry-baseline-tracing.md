# 9. OpenTelemetry for operations, Cosmos rollups for product analytics

- Status: Accepted
- Date: 2026-12-21

## Context and problem statement

"Why didn't posting X show up in my feed?" needs one trace that follows a
posting from the watcher's dispatch into ingestion and matching, searchable by
`posting.key` or `event.id`. Product questions (sign-ups, quota hits, spend)
are a different concern and belong in Cosmos rollups (Phase 3 admin analytics),
not in spans. The $0 hosting constraint rules out a paid telemetry backend.

## Decision

- **OpenTelemetry SDK, export off by default.** Spans are always created so
  log lines and `problem+json` responses can carry `trace_id`/`traceId`, but
  `OTEL_TRACES_EXPORTER` defaults to `none` (dropped). `console` prints spans
  locally; `otlp` sends them to `OTEL_EXPORTER_OTLP_ENDPOINT` — a local Jaeger
  (Compose `observability` profile) today, optionally Grafana Cloud Free in
  Phase 3. Sampling is parent-based with a configurable ratio
  (`OTEL_TRACES_SAMPLER_RATIO`, default 1.0).
- **Auto-instrumentation where it exists.** FastAPI instrumentation creates the
  server span and extracts the W3C `traceparent` header, so a watcher dispatch
  continues into ingestion as one trace. httpx instrumentation covers outbound
  calls (board resolver, JWKS). Cosmos spans come from the Azure SDK's
  maintained `azure-core-tracing-opentelemetry` bridge rather than hand-wrapped
  repository spans; there is no separate Cosmos instrumentation package to
  adopt.
- **Ingestion spans carry the operational facts.** `ingestion.batch` records
  batch size and applied/duplicate/rejected counts. Each event records
  `event.id`, `event.type`, `posting.key`, `ingest.result` and
  `match.user_count` — as a child span for batches up to 10 events, and as a
  span event on the batch span for larger batches, to bound span volume.
- **Correlation everywhere.** Every structured log line includes `trace_id`
  and `span_id` when a span is active; every `problem+json` error includes
  `traceId`, so a reported error can be found in the trace backend.
- **No content in spans.** Resume and job-description text never appear in
  span attributes (Phase 3 adds an automated no-content test alongside the
  GenAI LLM spans).

## Consequences

- Good: one trace answers the feed question end to end; zero cost and zero
  behaviour change in production until an exporter is configured; standard
  OTLP env vars keep the backend choice open.
- Bad: with export off, production traces exist only as IDs in logs — the
  span detail is lost unless an exporter is turned on before an incident.
  The Azure tracing bridge is a beta package (`1.0.0b13`), pinned exactly.
