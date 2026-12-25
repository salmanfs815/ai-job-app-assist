# 16. LLM telemetry without content

- Status: Accepted
- Date: 2026-12-25
- Extends [ADR 0009](0009-opentelemetry-baseline-tracing.md)

## Context and problem statement

Baseline tracing shows requests, but not what an LLM call did: which model, how many tokens, how
long until the first text, or why it failed. Prompts and outputs contain resumes, so they must
never reach telemetry. Hosting must stay at $0, so nothing may be exported from production.

## Decision

- **One span per LLM call**, named and labelled after the OpenTelemetry GenAI conventions, inside
  the request's trace. It holds the model, settings, token counts, time to first text, finish reason
  and error type.
- **Metrics:** call duration, time to first text and tokens (GenAI conventions), plus our own cost,
  quota refusals, budget refusals, and budget spent and limit. Labels are limited to fixed sets of
  values, such as the feature or model. No user IDs.
- **Written by hand, not by an auto-instrumentation package.** Those packages can capture prompts
  behind a setting. Here there is no code that could.
- **Exception text is removed from every exported span.** OpenTelemetry copies exception messages
  and stack traces onto spans, and an error can quote the request. The exporter keeps the exception
  type and drops the rest. Tests send a marker through every input, the output and failing calls,
  and fail if it appears in any span or metric.
- **Export stays off by default** for both signals. With it off, no metrics provider is installed.
- **One endpoint setting for both signals.** `OTEL_EXPORTER_OTLP_ENDPOINT` is now the collector's base
  URL. The full traces URL that Phase 2 documented still works.
- **Locally, `grafana/otel-lgtm` replaces Jaeger**, pinned to a version, because Jaeger does not
  store metrics. The dashboard is a JSON file in the repository, loaded at startup. The ports are
  open to the local machine only, because the bundled Grafana signs everyone in as an admin.
- **A browser that closes mid-stream is not an error.** It is labelled `client_disconnected`, and
  the dashboard leaves it out of failures.

## Consequences

- Good: slow, failing and expensive calls can be told apart, and switching on export later is
  configuration only.
- Bad: traces show an error's type but not its message. The logs have the details, found by trace ID.
- Bad: the GenAI conventions are still in development, so names may change with an SDK upgrade.
- Bad: production has no telemetry history while export is off. The admin page (ADR 0015) covers
  daily cost and refusals there.
