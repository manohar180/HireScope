# HireScope

**Hiring decisions, backed by evidence.** Enter a role and location to explore advertised demand, competing employers, compensation and skills. Inspect the ads behind a finding, then export a validated JSON or Markdown brief.

[Technical write-up](docs/submission-writeup.pdf) · [Assessment coverage](docs/requirements.md) · [Architecture and evidence rules](docs/architecture.md) · [Sample instructions](samples/)

## Try the synthetic workspace

For a **demo-only preview** with dependencies already installed, run these commands in PowerShell from the repository root. This uses temporary local PostgreSQL and serves both the interface and API on [127.0.0.1:5176](http://127.0.0.1:5176/). No operator login or provider credentials are needed. Closing the preview discards its history.

```powershell
npm.cmd --prefix web run build:demo
Set-Location backend
.\.venv\Scripts\python.exe tests/postgres_cluster.py --demo
```

### Development setup

Use Windows PowerShell, Python 3.12 managed by uv, Node.js 22.13+ and PostgreSQL utilities (`initdb` and `pg_ctl` on PATH). Start two terminals from the repository root. The demo requires no credentials. It runs on temporary loopback PostgreSQL. Ctrl+C stops the API and discards its database.

**Terminal 1** starts FastAPI. If uv is missing, install it with `winget install --id astral-sh.uv -e` and reopen PowerShell. An existing uv executable can also be used by assigning its full path to `$uv`.

```powershell
$uv = if (Get-Command uv.exe -ErrorAction SilentlyContinue) { 'uv.exe' } else { (Resolve-Path .\.venv\bootstrap\bin\uv.exe -ErrorAction Stop).Path }
Set-Location backend
& $uv sync --locked --python 3.12
.\.venv\Scripts\python.exe tests/postgres_cluster.py --serve
```

**Terminal 2** starts the React workspace. The API base below is the only public frontend setting and is also the default. Never put secrets in Vite variables.

```powershell
Set-Location web
npm.cmd ci
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
npm.cmd run dev
```

Open [HireScope](http://127.0.0.1:5173/) and choose a supported example. Submit it, then approve one simulated search. Try **Engineer in Texas** for clarification or increase the target above eight to see further approvals. The browser tab keeps a demo token through refresh. History and preferences belong to that session. Use the same origin to reopen work. [API readiness](http://127.0.0.1:8000/ready) · [OpenAPI](http://127.0.0.1:8000/openapi.json)

## Persistent storage and private research

Stop the temporary API first. Copy [.env.example](.env.example) to the repository root as `.env` **only if absent**. Set a PostgreSQL `DATABASE_URL` with permission to create the private `hirescope` schema. For Supabase use the direct or session pooler URI on port 5432 with its supplied username, URL-encoded password and `sslmode=require` or stronger. Transaction pooling is incompatible with session locks. Keep the schema outside public API access.

For private access set `HIRESCOPE_OWNER_TOKEN` to a random secret of at least 32 characters without the reserved `demo_` prefix. Supply `GEMINI_MODEL` (supports tool calls and JSON schema), `GEMINI_API_KEY`, `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` on the backend only. Keep `HIRESCOPE_LIVE=disabled` in the file. Set `FRONTEND_ORIGINS` to exact trusted browser origins. Use HTTPS outside loopback. Use a fresh terminal so stale environment variables cannot override the file.

From `backend` with the virtual environment installed and `$uv` resolved as above, initialise the schema and inspect **local** balances. This command contacts the configured database. It never checks provider balances.

```powershell
$env:HIRESCOPE_LIVE = 'disabled'
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
& $uv run --no-sync --env-file ..\.env python -m hirescope.persistence --show-budgets
```

Only initialise missing rows after reconciling prior usage, uncertain attempts and other clients with the provider account. Choose conservative integer ceilings for requests. Unknown or zero allowance blocks dispatch. Omit flags for existing providers. An existing row, including zero, is never replenished by these flags. If balances disagree, keep live access disabled until reconciled. Always use the same ledger for the same accounts.

```powershell
$ads = Read-Host 'Confirmed Adzuna request ceiling'
$models = Read-Host 'Approved Gemini request ceiling'
& $uv run --no-sync --env-file ..\.env python -m hirescope.persistence --initial-adzuna $ads --initial-gemini $models --show-budgets
```

For persistent demo use leave the live flag disabled. For authorised research only, explicitly set `$env:HIRESCOPE_LIVE = 'enabled'` in this terminal before starting the API.

```powershell
& $uv run --no-sync --env-file ..\.env python -m uvicorn hirescope.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

With the existing Windows virtual environment and python-dotenv installed, you can also start the API directly from `backend` using `.\.venv\Scripts\python.exe -m uvicorn hirescope.api:app --env-file ..\.env --host 127.0.0.1 --port 8000 --no-access-log`.

Start Terminal 2 as above. Open [the operator workspace](http://127.0.0.1:5173/operator) and enter the owner token. It stays in memory and refresh requires reauthentication. Clicking **Research market** authorizes Gemini processing immediately. The server defaults to `GEMINI_MAX_CALLS_PER_RUN=16` (optional, 2–50), capped by the remaining persistent allowance. Repairs and explicit analysis retries share the same run limit. Each Adzuna page requires separate confirmation. An uncertain delivery stays counted. Use **Finish with current results** to decline expansion.

Reopen an older brief from History to refresh its analysis and exports from saved evidence in memory, free of provider calls. Previously downloaded files and stored checkpoints remain unchanged. Where offered, **Retry analysis** reuses saved ads and may spend remaining Gemini calls.

**Partial analysis.** Research details separates source text checks on confirmed ads from completed model skill assessments. Ads awaiting contextual review remain unanalysed. The retry button rechecks unfinished evidence without a new jobs search. It does not reset either allowance.

**Operator diagnostics.** Look for `Research <run ID> Gemini` in the API terminal. Failed attempts also store a sanitized summary in the existing `hirescope.attempts.receipt` JSON column for `provider='gemini'`. Check the stage, category, HTTP status, termination reason and delivery uncertainty. A `retry_at` value is the earliest permitted retry time in Unix seconds. Historical attempts without receipts cannot be diagnosed retroactively. Keep database access private.

### Public synthetic demo

Deploy the repository as one HTTPS web service with Python 3.12, Node.js 22.13+ and uv available at build time. Keep the built `web/build/demo` directory alongside `backend`. Set `DEMO_DATABASE_URL` to a separate TLS-enabled PostgreSQL database with schema creation permission. Leave `HIRESCOPE_LIVE=disabled`, omit the owner token and all provider credentials, and set `FRONTEND_ORIGINS` to the public origin. The demo uses same-origin API requests, redirects `/operator` to the examples and initializes its schema at startup. Use one worker and check `/ready` for readiness.

Build from the repository root on a Linux host with `npm --prefix web ci && npm --prefix web run build:demo && cd backend && uv sync --locked --no-dev`. Start from the repository root with `cd backend && .venv/bin/python -m uvicorn hirescope.demo:create_demo --factory --host 0.0.0.0 --port "$PORT" --no-access-log`. The host must supply `PORT`. Set retention and request limits at the host before public release. The application limits synthetic starts per session and to 60 per minute across sessions.

Before real use, confirm permission to store and process provider snippets and to share any exports. Review [clear](samples/clear/) and [ambiguous](samples/ambiguous/) sample instructions. Keep raw exports in an ignored private directory. Apply retention manually to checkpoints, receipts and research data while preserving non-content spending records.

## Verification

Run the backend suite from `backend`. Tests block external sockets and the harness uses its own database.

```powershell
.\.venv\Scripts\python.exe tests/postgres_cluster.py
.\.venv\Scripts\ruff.exe check hirescope tests
.\.venv\Scripts\ruff.exe format --check hirescope tests
.\.venv\Scripts\python.exe -m hirescope.offline software
```

From `web`, run `npm.cmd run build` (includes strict TypeScript), `npm.cmd run lint` and `npm.cmd test`. Run `npm.cmd run e2e` with installed Chrome **only against the disposable demo**. Review screenshots in ignored `web/private/review/`. Regenerate API types with `npm.cmd run types` against the local API after contract changes.

## Evidence limits

- Adzuna searches cover India, the US, Canada and Great Britain. The plan allows up to three variants and two pages each. A target is a stopping criterion, not a guarantee of that many ads.
- Results measure sampled advertising. Short descriptions can hide qualifications and pay. Confidence and outlook are provisional heuristics. Candidate supply and actual time to hire are unobserved.
- Comparable pay uses one currency, period and employment group. Predicted fields, unverified units and open bounds do not enter the distribution. Currency preferences never perform FX conversion.
- Synthetic demos and HTTP doubles test behaviour. They cannot validate a particular provider account, model, quota or real-market accuracy.
