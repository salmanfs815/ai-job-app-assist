# Observability

OpenTelemetry traces and metrics are built in, and export is off by default (ADR 0009, ADR 0016).
Spans are always created, so log lines carry `trace_id`/`span_id` and error responses carry
`traceId` even with nothing exported.

## See it locally

The Compose `observability` profile runs Grafana with Tempo (traces) and Prometheus (metrics) in
one container. The first start downloads about 1 GB.

PowerShell:

```powershell
$env:OTEL_TRACES_EXPORTER = "otlp"
docker compose --profile observability up --build
```

bash:

```bash
OTEL_TRACES_EXPORTER=otlp docker compose --profile observability up --build
```

1. Open the app at <http://localhost:3000> and generate a cover letter. Mock mode works, at no cost.
2. Open the dashboard at <http://localhost:3001/d/jobassist-llm>. Totals appear after about ten
   seconds; the per-minute charts need a few minutes of activity.
3. Under **Recent LLM calls**, open a span to see the whole request.

In mock mode the model is `mock`, tokens are estimated and cost is zero. Mock feed scores are
computed without an LLM call, so they do not appear.

To follow a posting instead, use **Explore → Tempo** and search `{ span.posting.key = "<key>" }` or
`{ span.event.id = "<id>" }`. A watcher request that sends a W3C `traceparent` header continues into
`ingestion.batch` as one trace.

Without Docker, set `OTEL_TRACES_EXPORTER=console` or `OTEL_METRICS_EXPORTER=console` to print to
stdout.

## What is recorded for an LLM call

| Recorded | Never recorded |
| --- | --- |
| Feature, model, temperature, token limit | Resume, job description, prompts |
| Token counts, estimated cost | Generated text |
| Duration, time to first text, finish reason | Exception messages and stack traces (logs only) |
| Error type or HTTP status | User IDs in metrics |

`backend/tests/integration/test_llm_telemetry.py` checks this for successful and failing calls.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `OTEL_TRACES_EXPORTER` | `none` | `none`, `console` or `otlp` |
| `OTEL_METRICS_EXPORTER` | `none` | Same values. In Compose it follows `OTEL_TRACES_EXPORTER`. |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | unset | Base URL of an OTLP/HTTP collector, for example `http://localhost:4318`. Set by Compose. |
| `OTEL_METRIC_EXPORT_INTERVAL` | `60000` | Milliseconds between metric exports. Compose uses `10000`. |
| `OTEL_SERVICE_NAME` | `ai-job-app-assist-api` | `service.name` resource attribute |
| `OTEL_TRACES_SAMPLER_RATIO` | `1.0` | Parent-based sampling ratio |
| `GRAFANA_PORT` | `3001` | Compose only: local Grafana port |

Production exports nothing unless these are set on the Container App. Do not set them without
deciding on a backend and its cost first.

## Changing the dashboard

Edit it in Grafana, choose **Export**, and save the JSON over
`observability/grafana/dashboards/llm.json`. Changes made only in Grafana are lost when the container
is removed.
