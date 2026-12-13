# HireScope architecture

One research ID identifies a hiring request, its LangGraph thread and its report. The graph can run from a Python test or local runner before the browser exists. All values shown to recruiters originate in the same versioned report.

## System and technology choices

```mermaid
flowchart LR
  Visitor[Public visitor] --> Demo[Static synthetic reports on Vercel]
  Owner[Authorised researcher] --> Web[React and Vite]
  Web -->|Commands and status polling| API[FastAPI]
  API -->|Queue command and read status| PG[(Supabase PostgreSQL)]
  Worker[Recoverable runner in Python service] -->|Claim work| PG
  Worker --> Graph[Typed LangGraph]
  Graph -->|Checkpoints and results| PG
  Graph --> Gate[Server approval and usage ledger]
  Gate --> PG
  Gate -->|One authorised model invocation| Gemini[Gemini]
  Gate -->|One authorised search attempt| Adzuna[Adzuna]
  Graph --> Domain[Evidence validation and Python analytics]
```

| Decision | Baseline and trade-off |
|---|---|
| Runtime and API | CPython 3.12, FastAPI with Pydantic v2, Uvicorn and HTTPX. Pydantic validates inputs, provider envelopes, extraction and output. A small driver-level SQL layer shares psycopg 3 with the checkpointer. Use versioned SQL migrations for application tables. [FastAPI Pydantic support](https://fastapi.tiangolo.com/how-to/migrate-from-pydantic-v1-to-pydantic-v2/) |
| Orchestration | Candidate stable releases are LangChain 1.6.0, LangGraph 1.3.2, langchain-google-genai 4.6.0 and langgraph-checkpoint-postgres 3.3.0. Their declared ranges overlap on Python 3.12, LangChain Core ≥1.9.4 and <2, checkpoint ≥4.3 and <5, and Pydantic ≥2.7.4 and <3. Saver uses psycopg and psycopg-pool ≥3.2. Pick a generally available Gemini model with tool use and schema support at integration time. [LangChain](https://pypi.org/project/langchain/1.6.0/) · [Graph manifest](https://raw.githubusercontent.com/langchain-ai/langgraph/1.3.2/libs/langgraph/pyproject.toml) · [Gemini manifest](https://raw.githubusercontent.com/langchain-ai/langchain-google/libs/genai/v4.6.0/libs/genai/pyproject.toml) · [Postgres saver](https://pypi.org/project/langgraph-checkpoint-postgres/3.3.0/) |
| Browser | Target Node 24 LTS, React/React DOM 19 at matching patch, strict TypeScript, Vite 8, Tailwind 4, Lucide and TanStack Query 5 for polling, mutation status and cache. Native inputs, tables and CSS bars cover the first release. Add shadcn/ui or Recharts only for a concrete interaction the simpler elements cannot serve. [Vite](https://vite.dev/guide/) · [TanStack Query compatibility](https://tanstack.com/query/latest/docs/framework/react/installation) |
| Verification | Pytest and Ruff, Vitest with React Testing Library for forms, Playwright for critical journeys. Use a Vite-compatible Vitest release. Phase 0 checks metadata only. At first use resolve exact runtime/dev locks, check Python dependencies and npm peers, import the saver, bind a fake tool, exercise the Pydantic schema, and build/test the browser. A successful resolver alone cannot verify SDK behaviour. [Vitest requirements](https://vitest.dev/guide/) |
| Hosting | Vercel serves static assets and deep-link rewrites. One Python web service runs the API and supervised runner. Render Free suits a preview and can sleep during inactivity. Startup and genuine user traffic wake recovery. An always-on completion guarantee would require an approved host that offers it. Keep sole durable state in Supabase PostgreSQL using TLS, direct connection or IPv4 session pooler and a small bounded pool. Reserve connections for the saver and runner. [Vercel Vite](https://vercel.com/docs/frameworks/frontend/vite) · [Render Free](https://render.com/docs/free) · [Supabase connection modes](https://supabase.com/docs/guides/database/connecting-to-postgres) |

### Proposed repository

Only create paths as they acquire working content.

```text
AGENTS.md, .gitignore, docs/             engineering decisions and phase gates
backend/pyproject.toml                  Python runtime and development groups
backend/hirescope/domain.py             request, posting, observation and report schemas
backend/hirescope/analytics.py          relevance rules, normalisation and statistics
backend/hirescope/workflow.py           graph, typed state, prompts and reducers
backend/hirescope/providers.py          Gemini binding, Adzuna tool and transport gate
backend/hirescope/report.py             evidence joins, validation and Markdown
backend/hirescope/api.py                HTTP, ownership and public representations
backend/hirescope/persistence.py        SQL ledger, command claims and recovery
backend/migrations/, backend/tests/     versioned application SQL and offline tests
web/src/                                research, history, report views and shared tokens
web/tests/                              browser journeys
fixtures/                               synthetic inputs and reviewed reference labels
samples/                                approved clear and ambiguous submission outputs
README.md, .env.example, .github/        setup, safe configuration and offline CI
```

## Graph and state

```mermaid
flowchart TD
  Begin([Start]) --> Interpret[Interpret request and answers]
  Interpret -->|Ambiguous| Clarify[Clarify / interrupt]
  Clarify -->|Same-thread answers| Interpret
  Interpret -->|Clear| Plan[Build search plan]
  Plan -->|Review enabled| Review[Review or edit / interrupt]
  Review --> Select[Model selects a bound search tool call]
  Plan -->|Direct| Select
  Select --> Approve[Approve exact HTTP attempt / interrupt]
  Approve -->|Approved| Fetch[Execute tool and persist receipt]
  Fetch --> Classify[Normalise, deduplicate, classify new ads]
  Classify --> Enough{Enough relevant postings?}
  Enough -->|Next useful page| Select
  Enough -->|Too few and expansion available| Refine[Broaden within constraints]
  Refine --> Select
  Enough -->|Sufficient or exhausted| Extract[Extract posting evidence in batches]
  Approve -->|Declined| Extract
  Extract --> Compute[Merge and compute metrics]
  Compute --> Brief[Compose Pydantic brief and verify claims]
  Brief --> Finish([Persist result])
```

Live model nodes acquire a separate explicit Gemini allowance before invocation. A static demo never enters the live graph. For offline graph verification the model emits typed tool calls and extraction results from fixtures, and the real tool executes against a mock transport. Zero usable evidence, unresolved intake, failure and cancellation have explicit outcomes described below.

| Typed state field | Meaning and writer |
|---|---|
| run_id: UUID, mode: enum, as_of: UTC datetime | Server-assigned thread identity, fixture/live provenance and frozen recency reference. Owner comes from verified server context. |
| original_text: str, request: HiringRequest | Original wording plus interpreted occupation, geographic scope/country, seniority, work mode, currency, hard constraints and preferences. Interpret updates the latter. |
| exchanges: list[Exchange], assumptions: list[str] | Clarify appends stable question IDs and answers once. Interpret records defaults and any unresolved optional scope. |
| plan: SearchPlan, expansion_count: int, attempted_queries: set[QueryKey] | Plan/refine record variants, fixed date window, relevant target, geography and ordered search history. A key includes page and plan revision. |
| proposed_call: ToolCall or null, pending_action: ActionRef or null | Selector's tool name and validated arguments, linked to the exact approval or clarification interrupt. Actual credentials and authorisations stay outside checkpoints. |
| posting_refs: map[PostingID,EvidenceRef], decisions: map[PostingID,Decision] | Classifier attaches status, reasons and lineage to canonical IDs. Evidence store retains permitted content once. |
| batches: map[BatchID,BatchResultRef], limitations: list[Limitation] | Extraction writes validated per-ID results or failures and coverage. Replay replaces the same logical result. |
| last_command_id: UUID or null | Resume records the accepted command so recovery can reconcile its durable receipt with the checkpoint. |
| metrics: MetricSet or null, report_ref: ReportRef or null | Compute produces counts, cohorts and evidence references. Finalisation stores the validated report once and checkpoints its reference. |

**Routing policy.** Ask up to three consequential questions per pause. Explicit statewide scope is valid. For “Engineer in Texas”, clarify discipline and whether statewide coverage is intended. After one still-vague answer, offer one narrower follow-up. If essential role/location remains unresolved, end with an actionable intake error and preserved answers. Apply defaults only to nonessential fields.

Start with a stated 30-day lookback, a provisional target of 30 confirmed ads, one page per selected query and at most one additional useful page per query. Paginate only when below target and another page exists. After a query is exhausted, broaden title aliases or a permitted date window at most twice. Record changed dates and recompute coverage. Never relax an explicit hard constraint or silently enlarge geography. Stop earlier on sufficient evidence, repeated query, no novel eligible variant, refusal, timeout or budget exhaustion. Target size controls sampling, independently of confidence. A page, expansion and HTTP retry are separate counters. A refused call ends retrieval for that run.

**Tool execution.** Bind the typed jobs-search tool to the model with a small menu of in-scope variants, pages and dates. Persist the selected tool-call ID and arguments. Reject multiple calls, unknown tools and out-of-scope arguments before approval. After approval, invoke that same tool once against the adapter and return its receipt as a tool result. The model can choose a query but has no direct transport access. Permit one explicitly budgeted schema repair for a bad selection. A missing valid selection ends retrieval with a reason.

**Analysis.** Classify deterministic matches first and ask a tool-free model about genuinely ambiguous cases. Pass every confirmed posting to LLM evidence extraction, including short exact-title matches. Submit IDs, compact title, employer, dates, pay fields and permitted snippet, keeping tool selection separate from ad text. Require typed evidence for demand signals, pay and skills. Batch by both count (initial cap 25) and estimated tokens with space reserved for output. Split oversized input deterministically and record truncation. Sequential execution is the baseline. Optional Send uses concurrency two and an ID-keyed reducer. Reject unknown IDs, retry only malformed/missing items once with approval, retain valid siblings. Exhaustion marks affected IDs unanalysed for that dimension. Aggregate after all batches settle.

## Evidence rules

**Population.** Give each observation provider, stable ID, retrieval attempt, query/page, permitted source URL, field or text span, as-of date and extraction/rule version. Deduplicate on provider ID then identical canonical link. With missing identifiers, merge only a high-specificity match on normalised employer, title, locality and content fingerprint. Preserve contributing IDs. Similar titles alone can describe different openings. Report retrieved, unique, confirmed, uncertain, irrelevant and unanalysed counts. Unique equals the four classification buckets. Extraction failures are a separate dimension within confirmed ads.

**Relevance.** Normalise case, punctuation, word order, seniority abbreviations and verified local aliases such as Bangalore/Bengaluru. Compare occupation, region/city, seniority and each explicit constraint. Confirm exact or verified-equivalent titles with matching geography and satisfied hard constraints even for short snippets. A proven hard mismatch is irrelevant. Unknown mandatory evidence is uncertain. “Sr. Software Engineer” can match “Senior Software Engineer”. “Engineer III”, “Platform Engineer”, “Senior Backend Engineer” and developer titles need scope-specific evidence. A contextual model can resolve a grey case with a verified span. It cannot override a hard mismatch, infer seniority from one keyword or turn missing evidence into rejection. Preserve a reason for every exclusion. Never count aborted classification as uncertain or irrelevant.

**Demand.** Volume equals confirmed unique ads in the stated sampled window. Distinct named employers and top-employer shares use conservative name aliases, showing missing names separately. Recent means provider creation time within seven days of frozen as-of, calculated on known valid dates and accompanied by date coverage. Deduplicate before counting. Future/invalid dates stay unknown. Show counts for each window when expansion changes coverage. Ad creation may differ from vacancy opening. A posting is neither a hire nor a count of available candidates.

**Skills.** Combine proposed semantic skills with bounded token/phrase matches. Require a verified span and field, occupational context and affirmative demand. Preserve required/preferred/title-only evidence as distinct, with title-only explicitly labelled. Reject negation, boilerplate and uses such as “excel at”, ordinary “go”, Java in JavaScript or SQL in NoSQL. Validate single-letter C context. Normalise JS, NodeJS, ReactJS, K8s, AWS, PowerBI, Excel, Postgres, SpringBoot and CI-CD to their canonical forms. Keep an extensible, reviewed alias map. Separate technical/professional skills, qualifications, certifications, experience and duties. Count one posting per canonical skill. Frequency = unique supporting confirmed ads / confirmed ads successfully evaluated for skills, including evaluated ads with zero accepted skills. Report assessed/confirmed coverage and snippet limitations alongside percentages. Lead with repeatedly supported skills, labelling preferred or title-only evidence accurately.

**Salary provenance.** The Adzuna search example shows ID, title, company, location hierarchy, created timestamp, redirect link, a description snippet, salary_min, salary_max and salary_is_predicted. Treat fields as optional and normalise equivalent string/numeric flags explicitly. The example establishes neither universal currency/period nor the meaning of a lone endpoint. Keep response fields separate from filter semantics. Preserve the advertised unit, currency and field/span. Apply a source-country default currency only when documented for that particular response field. Otherwise ambiguous symbols and unknown periods remain labelled unknown. Separate predicted, unknown-origin, conflicting and disclosed pay. A predicted field never establishes disclosure, although independently verified advertised text in the same posting can. [Adzuna search response](https://developer.adzuna.com/docs/search)

**Salary calculation.** Parse each endpoint with Decimal, Indian digit grouping and independent k/lakh suffixes. In an explicit shared-unit range such as ₹12–18 LPA, apply the shared lakh/year unit to both endpoints. “$80k–$100,000” retains its two different scale markers. Monthly INR 1,50,000 is monthly. Preserve an exact single amount, closed range or explicitly open bound. Reconcile structured and text observations per ID. Quarantine conflicts and implausible/nonpositive/reversed ranges for review. Verified partial, unknown-period or foreign-currency disclosures remain visible in separate groups.

- Disclosure share = confirmed ads with any verified advertised numeric pay / all confirmed ads. Identify incomplete pay inspection and present the share as observed disclosure in accessible fields. Zero denominator produces an unavailable value.
- Choose one supported cohort by requested currency/period, then largest compatible cohort with a documented stable tie-break (currency code, period, employment type). Show other cohorts and counts separately. Keep hourly, monthly, annual, different currencies, full/part-time, incompatible contract/pay components and unknown employment basis distinct. Never infer hours or FX. Open bounds and unknown units cannot enter a closed-range cohort.
- Each comparable ad contributes one point (exact amount or midpoint of the two endpoints). For n≥3 show median and arithmetic mean. For n≥5 show linearly interpolated P25/P75 using sorted index (n−1)p. The middle 50% describes these posting-level amounts. Label extrema as lowest advertised lower bound and highest upper bound. Below three, show individual verified disclosures where permitted. Flag extreme but verified values, retain them, and report sensitivity when they materially affect the conclusion. Round only for display. Indian annual ₹1,800,000 may also display as ₹18 LPA.
- Suggest the middle 50% only with n≥5, at least two independent named employers and Medium or High salary confidence. Explain any withheld band. Rank title variants within confirmed postings, resolve ties by user wording, and distinguish a user-supplied working title from an evidence-backed recommendation.

For example, five annual midpoint observations of 40k, 50k, 60k, 70k and 100k yield a median of 60k and a middle 50% of 50k–70k. An additional hourly disclosure increases the disclosure count while leaving those annual figures unchanged.

**Confidence policy v1.** For each finding store support IDs, eligible denominator, coverage of usable inputs, tag and reasons. Starting thresholds are testable product decisions. High requires ≥20 usable observations, ≥80% input coverage, evidence from ≥3 employers and no unresolved material bias. Medium requires ≥5 observations, ≥50% coverage and interpretable evidence. Otherwise use Low. Apply these to the relevant evidence population for the finding and report support separately (e.g. 8 mentions in 22 assessed ads). For a particular skill or employer claim, cap at Medium with fewer than five supporting ads and Low for a singleton. Context can lower a tag. No thresholds here are measured accuracy rates.

| Finding | Usable evidence and reasons to lower confidence |
|---|---|
| Demand | Confirmed IDs, classification coverage among unique retrieved ads, achieved search coverage and freshness. Early stop or unrepresentative search limits extrapolation. |
| Employer competition | Named employers among confirmed ads, independent employer count and largest employer share. Flag concentration above 50% and cap cross-employer inference at Medium. |
| Recency | Dated confirmed ads / all confirmed, timestamp granularity and window. Missing salary has no bearing. |
| Pay | Comparable cohort / confirmed, independent employers, conflicting units, outlier sensitivity and selective disclosure. Verified ranges can be precise for an unrepresentative subset. |
| Skills | Successful skill assessments / confirmed, validated spans, repeated support and snippet quality. Severe truncation or dominant title-only evidence lowers the tag. |
| Recommendations | Use the weakest confidence of the material supporting findings for each recommendation. Expose contributing counts and disclose any assumptions. |

**Hiring outlook.** A provisional employer-side pressure rubric for the same role, geography and stated time window. For confirmed nonempty samples sum three indicators: ≥5 distinct named employers, ≥50% of dated ads created in the last seven days (at least five dated), and ≥10 confirmed ads created in the last seven days. With all indicators measurable, zero gives Favourable, one gives Competitive, two or three give Hard to fill. Two recency indicators capture share and absolute volume and are correlated. Evaluate that choice on held-out markets. Treat unknown indicators as a range of possible scores. If the range crosses categories, use provisional Competitive with Low confidence and explicitly state that pressure is unresolved. Thin samples yield Low even for Favourable. Give the exact enum and a one-line numeric rationale (for example, “Five employers advertised, and 12 of 18 dated ads appeared this week”). Include sampling bias and explain that candidate supply, actual time to fill and pay premiums are unobserved. With zero confirmed ads, return an insufficient-evidence run outcome and run notes, without issuing a market brief.

**Report boundary.** Use schema-constrained model output for evidence-linked findings, narrative choices and recommendation references. The composer receives verified metrics and IDs only. Python joins typed metric references into narrative templates and builds the final Pydantic MarketBrief with schema version, provenance, request/window, two or three summary sentences, count-backed insights, recommendations, outlook and run notes. Reject dangling IDs, invented numbers, denominator mismatches, unsupported claims and invalid enums. A bounded repair uses the same facts. If unavailable, render verified facts into the same typed schema and record the fallback. No facility to turn synthetic records into live evidence.

## Persistence, API and recovery

**Lifecycle.** A new run is queued → running → waiting or completed. Waiting carries exactly one action kind (clarification, optional plan, Gemini allowance or one Adzuna attempt). A valid answer requeues the same thread. Running exposes its graph stage, including analysis. Terminal states are completed, cancelled and failed. Completed carries an outcome of full, limited or insufficient evidence. The last returns notes and counts only. From eligible failures a retry command may requeue local analysis against retained inputs. Preserve terminal history and prevent late worker writes after cancellation.

| Storage | Authoritative contents |
|---|---|
| research | ID, owner, mode, created/updated time, lifecycle projection, revision, waiting action, cancellation, lease generation/expiry, validated report or outcome. One row doubles as the durable work queue. |
| commands | Owner, idempotency key, request digest, run, expected revision/action, typed payload and applied checkpoint or receipt. Unique owner/key covers creation before a run exists. |
| provider_budget | One credential-account scope shared across runs and deployments using those keys, owner-confirmed conservative remaining allowance, observation time, disabled/active status. Missing or unverified balance disables spending. |
| provider_attempt | Logical operation ID, proposal generation, exact argument digest, page, provider/model, owner, purpose/benefit, expiry, approval, state, reserved usage and persisted response reference. Unique operation/generation. Keep an audit record of uncertain outcomes. |
| evidence | Run-scoped immutable receipts, normalised ad records and extraction results keyed by operation and stable ID. Retain only licensed fields and permitted excerpts. Graph holds references to large records. |
| LangGraph-owned tables | Postgres saver stores thread checkpoints and pending writes. Optional PostgresStore stores opt-in preferences under an owner namespace. Keep history/status in research and dialogue in checkpoints. Run versioned application migrations and saver/store setup once per compatible upgrade. |

**Durable execution.** A supervised service loop polls PostgreSQL, claims queued or expired work with row locks/skip-locked, leases and a fencing generation. Serialize graph entry for each run using a session advisory lock held on a dedicated connection. Renew the lease while working. On loss of lock/connection, stop dispatching, and require a valid current lease at side-effect and finalisation boundaries. A startup sweep and active polling find abandoned work. HTTP handlers only record commands. No browser or in-memory task owns progress. Use synchronous checkpoint durability across side-effect boundaries. [LangGraph durability](https://docs.langchain.com/oss/python/langgraph/durable-execution)

Persist the pending question before accepting an answer. Match owner, current interrupt ID, run revision and command key. Resume using the original thread_id and Command(resume=answer). The interrupted node restarts from its beginning, so code before interrupt must be replay-safe. Record the command ID in checkpointed state when consumed. After a crash compare saved checkpoint/interrupt and command receipt before replay. Rebuild stale status from checkpoint and terminal report receipt. Record final report/outcome idempotently before publishing completion. A waiting run consumes no worker lease. [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) · [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)

**Spend and replay protocol.**

1. Default-off live mode has no usable keys in public builds. For each Adzuna page, present provider, exactly one HTTP request, canonical query, page, purpose, expected benefit, expiry and remaining account allowance with timestamp. Include previously consumed trial usage. Never initialise 25 available calls. Budget changes require owner reconciliation and audit. Another client sharing the keys must share the ledger or the owner must allocate a conservative exclusive sub-budget.
2. Owner approval binds the exact payload, run, operation generation and expiry. In a single transaction lock budget/proposal/run, check owner, revision, cancellation, uniqueness and remaining allowance, then reserve one and consume the approval. Repeating an identical command returns its receipt. An edit, expiry or different page needs fresh approval.
3. Commit a single reserved → dispatching transition before the network boundary. Only its winning worker can send. Check cancellation before this transition. Disable transport/SDK retries, redirects, fallback providers and middleware replays. Cap connect/read timeouts (initial 5/20 seconds for search, 60 seconds total for one model invocation). Persist response or typed error under the operation ID. Replays read a durable successful response. Release only a reservation provably never dispatched, atomically with invalidation of its sender.
4. A crash after marking dispatching, even just before send, leaves delivery unknown. Keep the debit, do not resend, and inform the owner. Fresh retry requires a distinct proposal and reservation. No exactly-once guarantee extends to the provider. Cancellation racing an in-flight request prevents further work and preserves its charge.
5. Apply the same dispatch ledger to Gemini. Before live use show exact proposed model call count, purpose, model, expected benefit and known remaining allowance. Owner can approve a bounded set of named invocations, such as three specified extraction batches. Unused slots expire. Repairs are separately proposed unless explicitly covered. Do not probe/list models using credentials. Verify provider adapters at the HTTP boundary with a counting fake transport before enabling live mode.

**Failure policy.** Reject invalid intake and unsupported provider locations before proposing a search. HTTP 400/401 are terminal for that exact request. For 429 respect Retry-After before offering another attempt. Timeout/5xx permit at most one newly approved retry per logical operation, including unknown delivery. Zero automatic live retries. On missing ads or malformed rows, preserve valid siblings and record rejected counts. Gemini timeout, refusal or invalid schema preserves completed batches. Allow one authorised repair per failed batch/selection. Once budgets end, continue with available verified evidence or return an insufficient-evidence outcome. DB unavailability blocks all dispatch and returns recoverable 503. Concrete local-only retries are bounded by a new command and cannot replay external calls.

| HTTP contract | Effect |
|---|---|
| POST /research | Owner submits text and options with Idempotency-Key. Return 202, run ID, revision and status URL. |
| GET /research and GET /research/{id} | Cursor-paged owner history or status projection with stage, revision, persisted counts, pending action, outcome and allowed actions. |
| POST /research/{id}/actions | Discriminated answer, plan edit/accept, approve/decline, cancel or eligible retry. Include key and expected revision, plus action/interrupt ID when waiting. Return receipt and updated status. |
| GET /research/{id}/report | Validated JSON or Markdown via Accept, with safe download name. A completed no-evidence outcome offers run notes distinctly from a market brief. |
| GET /research/{id}/evidence?finding=… | Cursor-paged, permitted sources for one finding. Same owner checks as the report. |

For key reuse with different payload, stale revision or invalid transition return 409. Malformed input returns 422. Unauthenticated access returns 401 and inaccessible IDs return 404. Use safe error code, message, retry eligibility and correlation ID. Poll every two seconds while active, back off to ten seconds on network loss and stop at terminal/waiting states. Refresh on focus, submission, manual retry or reconnect. SSE would need connection recovery and event replay while the database already holds the small status projection.

**Access and retention.** Initial live use is owner-only, using a server-verified operator session. Exchange an operator secret over TLS for a short-lived HttpOnly, Secure, SameSite session, with same-origin API routing, CSRF token/origin checks, exact configured origins and per-owner/IP rate limits. Keep credentials, prompts and connection strings out of browser storage, traces and logs, including Adzuna credential query parameters. Limit input lengths, dates, pages and allowed destination host. Render ads as escaped text and allow only safe source links. Untrusted posting content enters tool-free extraction with explicit data delimiters and independently verified evidence spans. [OWASP prompt injection guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)

Public demo assets are synthetic and contain no private run IDs. Before any real fetch establish applicable rights for model processing, attribution, retention and export. Adzuna sets conditions on trial use, ongoing aggregate research and publication, including source attribution. A public repository makes later withdrawal of copied data difficult. Publish genuine sample aggregates only within confirmed permissions. If rights are insufficient, seek consent or choose another permitted public jobs API in a later phase. Make evidence expiration the shorter of permitted duration and project need. Purge linked evidence, checkpoint payloads, reports, command text and preferences on expiry/deletion as applicable. Retain minimal non-content cost records to preserve accounting. Expired references say evidence expired. [Adzuna API terms](https://developer.adzuna.com/docs/terms_of_service)
