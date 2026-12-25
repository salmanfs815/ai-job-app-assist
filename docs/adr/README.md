# Architecture decision records

Decisions are recorded in [MADR](https://adr.github.io/madr/) format. A new decision gets the
next number; a changed decision gets a new record that supersedes the old one.

| # | Decision | Status |
| --- | --- | --- |
| [0001](0001-authentication-provider.md) | Microsoft Entra External ID for user sign-in | Accepted |
| [0002](0002-guest-mode.md) | Guest mode for the original tool | Accepted |
| [0003](0003-rate-limiting-and-spend-protection.md) | Rate limiting and LLM spend protection | Accepted |
| [0004](0004-cosmos-partitioning-and-throughput.md) | Cosmos DB partitioning and capacity mode (serverless) | Accepted |
| [0005](0005-watcher-pushes-postings.md) | Watcher pushes postings to the API instead of sharing a database | Accepted |
| [0006](0006-service-to-service-auth.md) | HMAC request signing between the watcher and the API | Accepted |
| [0007](0007-deterministic-matching.md) | Deterministic matching and skill extraction (no LLM cost) | Accepted |
| [0008](0008-terraform-with-imported-resources.md) | Terraform with imported resources | Accepted |
| [0009](0009-opentelemetry-baseline-tracing.md) | OpenTelemetry for operations, Cosmos rollups for product analytics | Accepted |
| [0010](0010-feed-scoring-cache-and-unread.md) | Feed scoring cache, quota charging and unread semantics | Accepted |
| [0011](0011-rematch-on-watchlist-change.md) | Re-match stored postings when the watchlist changes | Accepted |
| [0012](0012-application-status-pipeline.md) | Application status pipeline | Accepted |
| [0013](0013-end-to-end-tests-on-the-mock-stack.md) | End-to-end tests run on the real stack in mock mode | Accepted |
| [0014](0014-personal-insights.md) | Personal insights computed on request | Accepted |
| [0015](0015-admin-analytics-rollups.md) | Admin analytics from daily rollups | Accepted |
| [0016](0016-llm-telemetry.md) | LLM telemetry without content | Accepted |
