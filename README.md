# HireScope

HireScope turns a hiring request into a market brief with posting-level evidence for demand, compensation, skills and recommendations. The headless Python engine uses LangGraph for routing, interruption and parallel batches, LangChain for model-selected search, and Pydantic for validated JSON and Markdown.

## Run the complete offline workspace

Use two PowerShell windows from the repository root. Install uv, Node.js 22.13 or later and PostgreSQL command-line tools (`initdb` and `pg_ctl` on PATH). The first window creates a disposable loopback PostgreSQL cluster and starts FastAPI with live transports disabled. Stop it with Ctrl+C to discard this database.

```powershell
Set-Location backend
uv sync --locked --python 3.12
.\.venv\Scripts\python.exe tests/postgres_cluster.py --serve
```

In the second window install the locked packages and start Vite.

```powershell
Set-Location web
npm.cmd ci
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'
npm.cmd run dev
```

Open [HireScope](http://127.0.0.1:5173/) and check [API readiness](http://127.0.0.1:8000/ready). The public API base above is the default and the only frontend configuration. Keep all credentials on the server. Choose an example, submit it and approve one simulated search. Each browser tab keeps a demo bearer token through refresh. History belongs to that session and disappears when the disposable cluster is removed. The demo supports listed scenarios only. Set the advertisement target above eight to explore additional approvals.

With both services running, use a third window for validation. Playwright uses installed Chrome and writes ignored screenshots under `web/private/review/`. Regenerate `src/schema.d.ts` with `npm.cmd run types` after backend contract changes.

```powershell
Set-Location web
npm.cmd run build
npm.cmd run lint
npm.cmd test
npm.cmd run e2e
```

For persistent storage use the API setup below instead of the disposable server. The private route `/operator` accepts an existing operator credential in memory on a trusted installation. Refresh requires reauthentication. Connection alone never enables live calls. Live provider access, permission and budgets must be configured separately on the backend.

## Run the offline engine in PowerShell

From the repository root with [uv](https://docs.astral.sh/uv/) available, create the isolated environment once. The lockfile targets Python 3.12.

```powershell
Set-Location backend
uv sync --locked --python 3.12
```

In an existing backend environment, run these commands from `backend`. The examples use synthetic ads and scripted answers to real graph interrupts. They require no credentials or database.

```powershell
.\.venv\Scripts\python.exe -m hirescope.offline software
.\.venv\Scripts\python.exe -m hirescope.offline ambiguous --json
.\.venv\Scripts\python.exe -m hirescope.offline large
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check hirescope tests
.\.venv\Scripts\ruff.exe format --check hirescope tests
uv pip check --offline
```

Additional cases are `analyst`, `mechanical`, `nurse`, `deployed`, `driver`, `niche` and `empty`. The last returns an insufficient-evidence outcome. See [workflow tests](backend/tests/test_workflow.py) for interrupt handling. Tests block external sockets and allow loopback for HTTP tests.

## Persistent API

Use PostgreSQL with permission to create a private schema. For Supabase use the direct or **Session pooler** URI on port 5432, including its supplied username, URL-encoded password and `sslmode=require` or stricter. Session affinity is required for worker locks. The pool uses at most five connections per process, autocommit, dictionary rows and disabled automatic preparation. [Connection modes](https://supabase.com/docs/guides/database/connecting-to-postgres) · [Psycopg preparation](https://www.psycopg.org/psycopg3/docs/advanced/prepare.html) · [Postgres saver](https://pypi.org/project/langgraph-checkpoint-postgres/)

From `backend` in PowerShell, enter the URI at the masked prompt. Initialization is repeatable and preserves existing runs and budgets. Settings come from process environment variables.

```powershell
$dbSecret = Read-Host 'PostgreSQL URI' -AsSecureString
$env:DATABASE_URL = [System.Net.NetworkCredential]::new('', $dbSecret).Password
$env:FRONTEND_ORIGINS = 'http://127.0.0.1:5173,http://localhost:5173'
$env:HIRESCOPE_LIVE = 'disabled'
.\.venv\Scripts\python.exe -m hirescope.persistence
.\.venv\Scripts\python.exe -m uvicorn hirescope.api:app --host 127.0.0.1 --port 8000
```

Open [Swagger](http://127.0.0.1:8000/docs) or [OpenAPI](http://127.0.0.1:8000/openapi.json). Check `/ready` for database availability. Use `/api/v1` for these actions.

1. POST `/demo-session` and use the returned token in Swagger Authorize or as a Bearer token. Keep the synthetic token in session storage for refresh recovery. A separate random operator bearer token can be configured for private research. Use HTTPS outside localhost, keep private tokens in memory and never bundle them with React.
2. POST `/research` with `{"case":"ambiguous","review":true,"target":5}` or use `software`, `analyst`, `niche` or `recovery`. Each creation, resume, cancellation and retry requires an `Idempotency-Key` header. Use a fresh UUID per intent, reusing it after a lost response.
3. Poll GET `/research/{id}` every two seconds until waiting or terminal. POST `/research/{id}/resume` with the current `revision`, pending `interrupt_id` and an `answer` object. Example answers are `{"kind":"clarify","answers":{"occupation":"Mechanical Engineer","scope":"Houston"}}`, `{"kind":"plan","approve":true}` and `{"kind":"provider","approve":true}`. Each page pauses separately. Refresh after a 409. Follow the returned actions for reports, cancellation and retries. GET/PUT `/preferences` controls default review and currency.
4. For the complete test suite install PostgreSQL utilities on PATH and run `.\.venv\Scripts\python.exe tests/postgres_cluster.py`. This starts and removes a disposable loopback cluster. Plain pytest skips tests requiring the temporary cluster.

The private `hirescope` schema stores the queue, checkpoints (including the validated report), request receipts, budgets and owner preferences. Keep it outside exposed Supabase schemas. Apply provider-specific retention before real use. Purge checkpoint threads and receipt content together when evidence expires, retaining non-content spending records. Cleanup is manual.

## Evidence and limits

- The offline model uses a small geographic alias catalogue and deterministic examples. Synthetic labels check implementation behaviour. They cannot establish real-world accuracy. Confidence and hiring pressure are provisional heuristics about sampled advertising activity.
- A search covers up to three query variants and two pages each. Explicit windows constrain expansion. A brief can be limited even when every ad was processed, for example when comparable pay is unavailable.
- The Adzuna adapter supports India, the US, Canada and Great Britain. Its structured salary bounds use local currency. Unknown periods stay separate from comparable pay. Model extraction sees available snippets. [Adzuna API schema](https://developer.adzuna.com/swagger/spec/test2.json)
- Live calls default to denied. Only the operator can request `case=live` with explicit `original` and a per-run `gemini_calls` ceiling for intake, search, classification, extraction and synthesis. This also requires `HIRESCOPE_LIVE=enabled`, the server-only [provider variables](.env.example) and confirmed account allowances. The initializer accepts one-time `--initial-adzuna` and `--initial-gemini` remaining counts, including zero. Omission leaves new accounts blocked. Re-running initialization cannot replenish a budget. Every Adzuna attempt needs its own approval. An uncertain debit stays counted. Live retry-analysis requires a new model allowance.
- [Requirements and verification status](docs/requirements.md) · [Evidence rules](docs/architecture.md#evidence-rules)
