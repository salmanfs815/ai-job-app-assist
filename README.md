# AI Job Application Assistant

Tailor your resume to a job description in seconds. Paste or upload a resume and a job
posting, and get a candid match score, specific rewrites that never invent experience, and a
cover letter draft, streamed as they are written. Sign in to keep several resume versions and
get a larger daily allowance.

**Live demo:** <https://agreeable-field-0639e271e.7.azurestaticapps.net> (no account needed)
· **Companion service:** [`job-posting-watcher`](https://github.com/salmanfs815/job-posting-watcher)
(collects postings from public job boards)

![The job feed: matched postings with their application status](docs/images/feed.png)

| A posting, scored against a resume | Insights | Admin |
| --- | --- | --- |
| ![A posting with its score, status history and next steps](docs/images/posting.png) | ![Charts of matches, applications and skill gaps](docs/images/insights.png) | ![Charts of daily users, generations and cost](docs/images/admin.png) |

Screenshots show the seeded demo; every company and number in them is fictional.

## What you can do

- **Analyze a resume** against a job description: match score, strengths and gaps,
  section-by-section feedback, and a complete tailored rewrite.
- **Draft a cover letter** for the same role.
- **Upload PDF or DOCX** (scanned PDFs are read with OCR) or paste text; edit before generating.
- **Save resumes** (signed in): keep versions, choose a default, reuse without re-uploading.
- **Watch companies** (signed in): add Greenhouse, Lever or Ashby boards by careers URL,
  set match criteria (keywords, locations, workplace), and get a **feed** of new matching
  postings with an unread indicator.
- **Track applications**: move a posting from saved to applied, interviewing, offer or rejected,
  with a dated history that stays after the posting is taken down.
- **See your insights**: matches per week, top companies, how far applications got, median days
  to apply, and skills your matched postings ask for that your resume does not mention.
- **Score a posting** against a saved resume from the feed (cached, so repeats are free),
  then jump into tailoring or a cover letter with the job description already filled in.
- **Stay in control**: see today's remaining generations; delete your account and everything
  saved with it from Settings.

## How it works

```mermaid
flowchart LR
  U[Browser] -->|HTTPS| SWA[Static Web App<br/>React + TypeScript]
  U <-->|Sign-in, PKCE| ENTRA[Entra External ID]
  SWA -->|Bearer token or guest| API[FastAPI<br/>Container Apps]
  API -->|JWKS| ENTRA
  API --> COSMOS[(Cosmos DB)]
  API -->|streamed completions| OPENAI[OpenAI]
  W[job-posting-watcher<br/>Phase 2] -.->|signed requests| API
```

1. The browser sends the resume and job description to the API (signed in or as a guest).
2. The API checks the per-IP rate limit, the caller's daily quota, and the global daily budget.
3. It streams the model's Markdown back over Server-Sent Events and records token usage.
4. Signed-in users' results are stored; guest results are not.

---

## For engineers

### Repository layout

```
backend/            FastAPI app (Python 3.12)
  app/core/         settings, problem+json errors, logging, client IP
  app/auth/         token validation (Entra), dev auth, principals
  app/api/          routers, schemas, middleware, dependency wiring
  app/domain/       pure rules: rate limiting, pricing, usage, resumes, users, matching, scoring
  app/services/     use cases: quotas & budget, resumes, accounts, watchlist, ingestion, feed
  app/repositories/ interfaces + in-memory and Cosmos implementations
  app/integrations/ OpenAI streaming client (with mock mode)
  app/parsing/      PDF/DOCX extraction with OCR fallback
  tests/unit, tests/integration
frontend/           React 19 + TypeScript + Vite, Tailwind, Radix UI, TanStack Query, MSAL
infra/azure         Terraform for Azure (imports the existing resources)
infra/entra         Terraform for the External ID app registrations
observability/      Grafana dashboard for the local observability profile
docs/adr            architecture decision records
docs/setup          setup guides
```

Rules the code follows: routers stay thin; `domain/` has no FastAPI or Cosmos imports; every
repository has an in-memory implementation used by tests and local mode.

### Run it locally (mock mode, 3 commands)

```bash
git clone https://github.com/salmanfs815/ai-job-app-assist.git
```

```bash
cd ai-job-app-assist
```

```bash
docker compose up --build
```

Open <http://localhost:3000>. No OpenAI key, Azure account or identity provider is needed:
output is deterministic sample text and **Sign in** uses a local "Demo User". Add
`SEED_DEMO_DATA=true` to that last command (`$env:SEED_DEMO_DATA="true"` first on
PowerShell) and the Demo User starts with a fictional watchlist, feed and saved resume, so
the Phase 2 features are visible immediately. Seeded demo, the integrated two-repo local
run with the watcher, live-reload setup, the Cosmos emulator and every setting:
[docs/setup/local-development.md](docs/setup/local-development.md).

### Sign-in sequence

```mermaid
sequenceDiagram
  participant B as Browser (MSAL)
  participant E as Entra External ID
  participant R as /redirect.html
  participant A as API
  B->>E: authorize (code + PKCE)
  E->>R: redirect with code
  R-->>B: hand back response (redirect bridge)
  B->>E: redeem code
  E-->>B: access token (scope access_as_user)
  B->>A: GET /me (Bearer token)
  A->>E: fetch signing keys (cached)
  A->>A: check signature, issuer, audience, expiry, scope
  A-->>B: profile (account created on first call)
```

### API

| Endpoint | Who | Notes |
| --- | --- | --- |
| `GET /health` | anyone | never rate limited |
| `POST /resume/extract`, `POST /job-description/extract` | guest or user | multipart upload; text only is returned, files are discarded |
| `POST /generate/resume-suggestions`, `POST /generate/cover-letter` | guest or user | SSE stream: `status`, `delta`, `done`, `error` |
| `GET /quota` | guest or user | today's allowance and whether generation is available |
| `GET /me`, `DELETE /me` | user | profile; delete the account and all its data |
| `GET/POST /resumes`, `GET/PATCH/DELETE /resumes/{id}` | user | saved resume text and metadata |
| `GET /watchlist`, `POST/DELETE /watchlist/companies`, `PUT /watchlist/criteria` | user | watched boards and match criteria |
| `POST /watchlist/companies:resolve` | user | validate a careers URL against the board's public API |
| `GET /feed`, `GET /feed/{matchId}` | user | matched postings; filters, cursor pagination, unread count |
| `POST /feed/{matchId}/score` | user | alignment score vs a saved resume; one generation, cached per posting/resume version |
| `PATCH /feed/{matchId}` | user | change the application status; `allowedStatuses` on each item lists the valid next steps |
| `POST /feed/{matchId}/dismiss` | user | dismiss a posting (kept in history, hidden by default) |
| `GET /insights` | user | weekly matches, companies, status funnel, days to applied, skill gaps; computed on request, no LLM |
| `GET /admin/analytics?days=30` | `Admin` role | daily service totals: accounts, generations, cost, refusals, watcher events |
| `GET /internal/watch-targets`, `POST /internal/postings:batch` | watcher (HMAC) | shared contract: `contracts/watcher-assistant.openapi.yaml` |

Interactive docs: `/docs`. Errors are RFC 9457 `application/problem+json` with a stable
`code`; `429` and `503` carry `Retry-After`. Reference: [docs/errors.md](docs/errors.md).

### Limits and spend protection

| Layer | Default | When exceeded |
| --- | --- | --- |
| Per-IP token bucket (all endpoints) | burst 60, 1 req/s; uploads and generations cost 10 | `429` + `Retry-After` |
| Generations per day | 3 per guest IP, 20 per user | `429` + `Retry-After` until 00:00 UTC |
| Global LLM budget | USD 1.00 per UTC day (estimated from token usage) | `503` + `Retry-After`; non-LLM features keep working |

Design and trade-offs: [ADR 0003](docs/adr/0003-rate-limiting-and-spend-protection.md).

### Data model (Cosmos DB for NoSQL)

| Container | Partition key | Holds |
| --- | --- | --- |
| `users` | `/id` | one document per account |
| `resumes` | `/userId` | extracted resume text and metadata (never the file) |
| `usage` | `/userId` | one counter document per owner per UTC day; `userId = "global"` for the budget, `"rollup"` for the daily admin totals; per-item TTL |
| `results` | `/type` | generated results of signed-in users (existing container) |
| `watchlists` | `/userId` | watched boards and match criteria |
| `targets` | `/targetKey` | board subscribers; source for the watcher's target list |
| `postings` | `/targetKey` | latest posting state per board (id = posting key) |
| `matches` | `/userId` | per-user feed items: snapshot, status history, cached scores |
| `processedEvents` | `/eventId` | ingestion idempotency keys, 30-day TTL |

Why these keys, and why the account is serverless today: [ADR 0004](docs/adr/0004-cosmos-partitioning-and-throughput.md).

### Testing and CI

- Backend: ruff, mypy (strict on `domain`, `services`, `auth`), pytest with a coverage gate of
  85% on `domain`, `services` and `auth` (currently 95%). Auth tests sign JWTs locally and
  serve them from a fake JWKS.
- Frontend: TypeScript strict, ESLint (with jsx-a11y), Prettier, Vitest + Testing Library.
- End to end: Playwright runs the built frontend against the real API in mock mode, with axe
  WCAG 2.1 A/AA checks in light and dark themes, keyboard focus and 320-pixel layout checks, and
  Lighthouse (at least 90 for accessibility and best practices). It runs on every pull request
  that changes the app. No real job board is ever called.
- Workflows: backend tests gate the image build and Container Apps rollout; frontend checks gate
  the Static Web Apps deploy; Terraform is planned on PRs (plan posted as a comment) and applied
  from `master` after approval on the `production` environment.

### Infrastructure as code

All Azure resources are in Terraform and were **imported**, not recreated: a read-only plan
against production shows `7 to import, 0 to add, 0 to change, 0 to destroy`. Phase 1 changes
land as a second, separately reviewed plan. Guide: [docs/setup/terraform.md](docs/setup/terraform.md);
decision: [ADR 0008](docs/adr/0008-terraform-with-imported-resources.md).

### Security and privacy

- **Stored:** account ID, email and display name from the identity provider; saved resume text;
  generated results of signed-in users; daily usage counters; watchlist, matched postings
  and cached scores; last feed visit; daily service totals that identify no one.
- **Not stored:** uploaded files, guest results, raw IP addresses (guests are counted by a
  salted hash that expires after two days), passwords (handled by Entra External ID).
- **Not logged:** resume or job-description text, tokens. LLM traces and metrics hold counts and
  timings, never prompts or output, and nothing is exported from production
  ([docs/setup/observability.md](docs/setup/observability.md)).
- **Deleting your data:** Settings → Delete account removes resumes, results and usage records.
- The OpenAI key never reaches the browser. Generated Markdown is rendered without raw HTML.
- Development sign-in cannot be enabled outside `ENVIRONMENT=local`; the API refuses to start.
  The same applies to seeded demo data (`SEED_DEMO_DATA`), which additionally requires dev
  sign-in and in-memory storage.

### Configuration

Every variable is documented in [`.env.example`](.env.example). Sign-in setup:
[docs/setup/entra-external-id.md](docs/setup/entra-external-id.md).

### Decisions

See the [ADR index](docs/adr/README.md): auth provider, guest mode, rate limiting and spend
protection, Cosmos partitioning, service-to-service auth, deterministic matching, Terraform
with imports, feed scoring cache and unread semantics, OpenTelemetry tracing
and LLM telemetry.

### Roadmap

- **Phase 2 (implemented):** watchlist of company job boards (Greenhouse, Lever, Ashby),
  HMAC-signed ingestion from the watcher (`contracts/watcher-assistant.openapi.yaml`), the
  feed with filters, unread tracking, dismiss and on-demand cached scoring, baseline
  OpenTelemetry tracing (export off by default; see `docs/setup/observability.md`), and a
  seeded local demo dataset plus integrated two-repo local run docs
  (`docs/setup/local-development.md`). The watcher's first scheduled cloud run follows the
  one-time setup in the watcher repo's `infra/azure/README.md`.
- **Phase 3 (implemented):** application tracking, personal insights, admin analytics, LLM
  telemetry, accessibility and UI polish, and end-to-end tests in CI.
