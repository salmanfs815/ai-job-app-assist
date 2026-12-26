# Local development

Mock mode needs nothing but Docker: no OpenAI key, no Azure, no identity provider.

## Quick start (3 commands)

```bash
git clone https://github.com/salmanfs815/ai-job-app-assist.git
```

```bash
cd ai-job-app-assist
```

```bash
docker compose up --build
```

Open <http://localhost:3000>. The API docs are at <http://localhost:8000/docs>.

What you get: deterministic sample output instead of OpenAI (the UI shows a "Demo output"
badge), in-memory storage, and **dev sign-in** (`AUTH_MODE=dev`): the **Sign in** button signs
you in as "Demo User" so you can try saved resumes and settings. The Demo User has the
`Admin` role, so **Admin** is in the account menu.

## Without Docker (live reload)

Backend (Python 3.12):

```bash
cd backend && python -m venv .venv && .venv/Scripts/activate && pip install -r requirements-dev.txt
```

```bash
ENVIRONMENT=local AUTH_MODE=dev TRUSTED_PROXY_HOPS=0 FRONTEND_ORIGIN=http://localhost:5173 uvicorn app.main:app --reload --port 8000
```

On PowerShell set the variables first, e.g. `$env:ENVIRONMENT="local"`. On macOS/Linux the
activate script is `.venv/bin/activate`.

Frontend (Node 22+):

```bash
cd frontend && npm ci && npm run dev
```

The frontend reads `VITE_*` variables from `frontend/.env.local`; for dev sign-in use:

```env
VITE_API_BASE_URL=http://localhost:8000
VITE_AUTH_MODE=dev
```

## Seeded demo data (assistant alone)

To see Phase 2 working without the watcher, Azure or an OpenAI key, start the
stack with `SEED_DEMO_DATA=true`:

PowerShell:

```powershell
$env:SEED_DEMO_DATA = "true"
docker compose up --build
```

bash:

```bash
SEED_DEMO_DATA=true docker compose up --build
```

Open <http://localhost:3000>, click **Sign in** (the local "Demo User"), and the
account is already populated with fictional, clearly labelled data:

- **Watchlist**: two "(Demo)" companies (Greenhouse + Ashby) and match criteria
  (backend / integration / platform, Vancouver or Canada, no intern titles).
- **Feed**: four matching postings from today — three unread, one already read, one of
  the unread ones already closed — above nine older ones at various stages, plus a dismissed posting under the dismissed
  filter. A fifth seeded posting (a designer role) is filtered out by the
  criteria and never appears. Scoring a posting works against the seeded
  resume in mock mode.
- **Resumes**: one default "Demo resume (fictional)".
- **Insights and Admin**: twelve weeks of matches and 45 days of service activity, so the
  charts have something to show. Today's own numbers are real.

Seeding runs at API startup through the same watchlist/resume services and the
watcher ingestion path (deterministic event IDs), so re-seeding or restarting
never duplicates anything. Only the older history is written directly to the
in-memory store. It is opt-in and local-only by construction: the API
refuses to start with `SEED_DEMO_DATA=true` unless `ENVIRONMENT=local`,
`AUTH_MODE=dev` and `PERSISTENCE_ENABLED=false`, so it cannot seed production
or a Cosmos database. Data is in memory, so restarting the stack reseeds from
scratch. Without Docker, add `SEED_DEMO_DATA=true` to the backend command
above (PowerShell: `$env:SEED_DEMO_DATA="true"`).

The seeded board tokens are fictional — the watcher cannot fetch them — so turn
seeding off for the integrated run below.

## Integrated two-repo run (assistant + watcher)

This runs the real Phase 2 loop locally: the watcher fetches a real public job
board and pushes signed posting events to the assistant, which matches them
into the Demo User's feed. Both repos cloned side by side; Docker for both.

1. **Start the assistant** with a shared HMAC secret and seeding **off**.
   PowerShell, in `ai-job-app-assist`:

   ```powershell
   $env:WATCHER_HMAC_SECRET = "local-dev-secret-change-me"
   $env:SEED_DEMO_DATA = "false"
   docker compose up --build
   ```

   bash:

   ```bash
   WATCHER_HMAC_SECRET=local-dev-secret-change-me SEED_DEMO_DATA=false docker compose up --build
   ```

   (Any string works locally; it just has to match step 3. Putting it in a
   repo-root `.env` instead also works — Compose reads it either way.)

2. **Watch a real board.** Open <http://localhost:3000>, sign in as the Demo
   User, and on **Watchlist** add a company by careers URL — for example
   `https://job-boards.greenhouse.io/gitlab` (a real public board, also used
   in the watcher's `watchlist.example.yml`). Leave the criteria empty (or set
   wide keywords and no locations) so the first run reliably produces matches.

3. **Configure the watcher** for integrated mode. In `job-posting-watcher`,
   copy the example watchlist (Compose mounts it; in assistant mode its boards
   are ignored and the environment below overrides its sink switches) and
   create `.env`:

   PowerShell:

   ```powershell
   Copy-Item watchlist.example.yml watchlist.yml
   ```

   bash:

   ```bash
   cp watchlist.example.yml watchlist.yml
   ```

   `.env` in `job-posting-watcher` (git-ignored):

   ```env
   WATCHER_TARGETS_SOURCE=assistant
   WATCHER_SINKS_ASSISTANT_ENABLED=true
   WATCHER_SINKS_EMAIL_ENABLED=false
   WATCHER_ASSISTANT_BASE_URL=http://host.docker.internal:8000
   WATCHER_ASSISTANT_HMAC_SECRET=local-dev-secret-change-me
   ```

   `host.docker.internal` is how the watcher container reaches the assistant's
   published port 8000 on the host (Docker Desktop on Windows/macOS). The
   secret must match `WATCHER_HMAC_SECRET` from step 1 exactly; the assistant
   fails closed (401) on a mismatch or an empty secret.

4. **Run the watcher once** (in `job-posting-watcher`):

   ```bash
   docker compose up --build watcher
   ```

   This also starts its PostgreSQL. The watcher asks the assistant for watch
   targets (`GET /internal/watch-targets`), fetches each board once, and
   pushes the changes (`POST /internal/postings:batch`), then exits
   (`WATCHER_MODE=once` is the default). Run it again with
   `docker compose run --rm watcher`: with no board changes, nothing new is
   pushed.

5. **Verify.** Refresh **Feed** in the assistant: the board's postings that
   match your criteria are there, marked unread. If the feed is empty, check
   the watcher run's log output first (a 401 means the secrets differ; a
   partial run names the board that failed), then narrow-check your criteria.

Ports used by the two stacks: assistant frontend 3000, assistant API 8000,
watcher PostgreSQL 5432, Mailpit 8025 (only if you also start it). On Linux
Docker Engine, where `host.docker.internal` may not resolve, run the watcher
on the host instead: `docker compose up -d postgres` in `job-posting-watcher`,
set `WATCHER_ASSISTANT_BASE_URL=http://localhost:8000` in the environment, and
run `.\mvnw.cmd spring-boot:run` (PowerShell) or `./mvnw spring-boot:run`
(bash; Java 21). Its datasource defaults already point at
`localhost:5432/watcher`.

Tracing is optional and off by default in both services. To see one trace
across the watcher → assistant hop, start the assistant with its Grafana
profile (`OTEL_TRACES_EXPORTER=otlp docker compose --profile observability up`,
UI at <http://localhost:3001>) and add
`OTEL_EXPORTER_OTLP_ENDPOINT=http://host.docker.internal:4318` to the
watcher's `.env`. Details: [observability.md](observability.md). Do not also
start the watcher's own `observability` profile at the same time — its Grafana
(3000) and OTLP collector (4318) collide with the assistant's frontend and
collector ports.

## Checks (what CI runs)

```bash
cd backend && ruff check . && ruff format --check . && mypy && pytest --cov=app
```

```bash
cd frontend && npm run typecheck && npm run lint && npm run format:check && npm test && npm run build
```

### End-to-end tests

Playwright starts its own API (port 8010) and frontend build (port 5183), so nothing needs to be
running first. It uses mock LLM output, seeded data and a stub board resolver: no real job board,
OpenAI or Azure call is made, whatever is in your `.env`.

PowerShell, from the repo root, with the backend installed in `backend\.venv`:

```powershell
cd frontend
npm ci
npx playwright install chromium
$env:E2E_PYTHON = "$PWD\..\backend\.venv\Scripts\python.exe"
npm run e2e
```

The browser download is needed once per Playwright version. On macOS or Linux, set
`E2E_PYTHON=../backend/.venv/bin/python` instead. `npm run screenshots` redraws the README
images with the same setup.

`pre-commit install` runs ruff and mypy on every commit.

## Configuration

Every variable is listed with a comment in [`.env.example`](../../.env.example). The ones you are
most likely to change locally:

| Variable | Default | Meaning |
| --- | --- | --- |
| `OPENAI_API_KEY` | empty | Empty = mock mode. |
| `ENVIRONMENT` | `production` | Set `local` for development (required for dev sign-in). |
| `AUTH_MODE` | `entra` | `dev` fakes users via `X-Dev-User` (roles via `X-Dev-Roles`). |
| `GUEST_DAILY_GENERATION_LIMIT` / `USER_DAILY_GENERATION_LIMIT` | 3 / 20 | Daily generations. |
| `GLOBAL_DAILY_LLM_BUDGET_USD` | 1.00 | Estimated spend per UTC day before generation pauses. |
| `RATE_LIMIT_ENABLED` | `true` | Per-IP token bucket. |
| `TRUSTED_PROXY_HOPS` | 1 | Set 0 when nothing sits in front of the API. |
| `PERSISTENCE_ENABLED` | `false` | `true` uses Cosmos DB instead of memory. |
| `SEED_DEMO_DATA` | `false` | `true` seeds fictional Demo User data at startup (local + dev auth + in-memory only). |
| `WATCHER_HMAC_SECRET` | empty | Shared secret for the watcher's `/internal/*` calls; empty fails closed. |

## Optional: Cosmos DB emulator

To try the Cosmos repositories locally, run the Linux (vNext) emulator (instructions verified
2026-11-09 against Microsoft Learn; it serves HTTP on 8081 by default, which the Python SDK
supports):

```bash
docker run --detach --name cosmos --publish 8081:8081 --publish 8080:8080 --publish 1234:1234 mcr.microsoft.com/cosmosdb/linux/azure-cosmos-emulator:vnext-latest
```

Create the database `jobassist` with containers `results` (`/type`), `users` (`/id`),
`resumes` (`/userId`) and `usage` (`/userId`, TTL on) in the Data Explorer at
<http://localhost:1234>, then start the API with `PERSISTENCE_ENABLED=true`,
`COSMOS_ENDPOINT=http://localhost:8081/` and the emulator's well-known account key. The
emulator does not enforce authentication and does not implement request-unit accounting, so it
is only for functional checks.

The automated tests do not need the emulator: repositories are tested against in-memory
implementations and a fake of the Cosmos SDK container.
