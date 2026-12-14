<div align="center">

# HireScope

### AI-Powered Talent Market Intelligence

Turn a hiring request into an evidence-backed market brief covering
compensation, in-demand skills, hiring activity and competing employers.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=flat-square&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?style=flat-square)
![Gemini](https://img.shields.io/badge/Google_Gemini-8E75B2?style=flat-square&logo=googlegemini&logoColor=white)

[**Live Demo**](https://hirescope-2x0f.onrender.com/) ·
[**Technical Write-up**](docs/submission-writeup.pdf) ·
[**Research Samples**](samples/) ·
[**Architecture**](docs/architecture.md)

</div>

---

## Overview

Hiring teams often need answers to a few practical questions before
opening a position.

- What job title should we advertise?
- Which skills should we prioritise?
- What compensation range does the available evidence support?
- Which employers are competing for similar talent?
- How competitive is the current hiring market?

HireScope uses a stateful AI agent to investigate these questions through
job advertisements retrieved from Adzuna.

The agent interprets hiring requirements, resolves ambiguity, selects
search queries, evaluates relevant advertisements and generates a
structured market brief.

Each report includes supporting evidence, confidence indicators,
research coverage and limitations so users can judge the reliability
of its findings.

## Try HireScope

### [Launch the interactive demo →](https://hirescope-2x0f.onrender.com/)

The hosted application provides a credential-free synthetic workspace
for exploring the complete research experience.

| Example request | What it demonstrates |
|---|---|
| Senior Software Engineer in Bengaluru | Market overview, salary distribution and skill analysis |
| Registered Nurse in Toronto | Handling limited compensation evidence |
| Mechanical Engineer in Houston | Occupational and geographic research |
| Engineer in Texas | Clarification and workflow resumption |

> [!NOTE]
> The public deployment uses predefined synthetic scenarios to provide
> a reproducible demonstration without consuming external API quotas.
> Live research using Gemini and Adzuna is available through the private
> operator workspace. The free hosting instance may take a short time
> to start after inactivity.

---

## Key Features

| Capability | Implementation |
|---|---|
| Natural language intake | Converts hiring requests into structured search requirements |
| Human-in-the-loop clarification | Pauses ambiguous requests and resumes after receiving answers |
| Search plan review | Allows users to inspect and edit the proposed research plan |
| Model-driven tool selection | Uses Gemini with a bound LangChain search tool |
| Adaptive search | Evaluates search sufficiency and broadens sparse searches up to twice |
| Relevance verification | Checks occupation, location, seniority and mandatory constraints |
| Parallel analysis | Distributes bounded advertisement batches using LangGraph Send |
| Compensation analysis | Calculates comparable salary statistics and pay disclosure rates |
| Skill intelligence | Normalises skill aliases and links findings to supporting advertisements |
| Hiring outlook | Estimates advertising competition with confidence and an explanation |
| Evidence inspection | Allows users to inspect the advertisements behind findings |
| Research recovery | Reuses saved advertisements when analysis is interrupted |
| Persistent preferences | Stores user preferences across research sessions |
| Structured exports | Generates validated JSON and Markdown market briefs |

---

## System Architecture

HireScope separates the user interface, workflow orchestration,
external providers, evidence analysis and persistent storage.

```mermaid
flowchart TB

    User["Recruiter / Hiring Manager"]

    subgraph Frontend["Presentation Layer"]
        UI["React + TypeScript"]
        Dashboard["Research Dashboard"]
        Evidence["Evidence Explorer"]
    end

    subgraph Backend["Application Layer"]
        API["FastAPI"]
        Worker["Research Worker"]
        Graph["LangGraph StateGraph"]
    end

    subgraph Intelligence["Research and Analysis"]
        Gemini["Google Gemini"]
        Tool["LangChain Search Tool"]
        Match["Relevance and Deduplication"]
        Analytics["Skills and Salary Analytics"]
        Report["Pydantic Market Brief"]
    end

    subgraph External["External Data"]
        Adzuna["Adzuna Jobs API"]
    end

    subgraph Storage["Persistence Layer"]
        DB[("PostgreSQL / Supabase")]
        Checkpoints["LangGraph Checkpoints"]
        Store["LangGraph Store"]
        Ledger["Provider Usage and Approvals"]
    end

    User --> UI
    UI --> API
    UI --> Dashboard
    Dashboard --> Evidence

    API --> Worker
    Worker --> Graph

    Graph <--> Gemini
    Graph --> Tool
    Tool <--> Adzuna

    Graph --> Match
    Match --> Analytics
    Analytics --> Report
    Report --> API

    API <--> DB
    Worker <--> DB
    Graph <--> Checkpoints
    API <--> Store
    Graph <--> Ledger

    Checkpoints --> DB
    Store --> DB
    Ledger --> DB

    classDef frontend fill:#EEF2FF,stroke:#6366F1,color:#1E1B4B
    classDef backend fill:#E0F2FE,stroke:#0284C7,color:#0C4A6E
    classDef intelligence fill:#F3E8FF,stroke:#9333EA,color:#581C87
    classDef storage fill:#D1FAE5,stroke:#059669,color:#064E3B
    classDef external fill:#FEF3C7,stroke:#D97706,color:#78350F

    class UI,Dashboard,Evidence frontend
    class API,Worker,Graph backend
    class Gemini,Tool,Match,Analytics,Report intelligence
    class DB,Checkpoints,Store,Ledger storage
    class Adzuna external
```

### Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| Client state and API requests | TanStack Query |
| Backend | Python 3.12, FastAPI, Uvicorn |
| Agent orchestration | LangGraph |
| LLM integration | LangChain, Google Gemini |
| Jobs data | Adzuna Jobs API |
| Data validation | Pydantic |
| Database | PostgreSQL, Supabase |
| Persistence | LangGraph PostgresSaver and PostgresStore |
| Testing | Pytest, Vitest, Playwright |
| Code quality | Ruff, ESLint, Prettier, TypeScript |
| Deployment | Render, Supabase |

---

## Agent Workflow

The research agent is implemented as a typed LangGraph `StateGraph`.
Conditional edges determine when clarification, additional retrieval
or analysis is required.

```mermaid
flowchart TD

    A([Hiring Request]) --> B[Interpret Requirements]
    B --> C{Clarification required?}

    C -->|Yes| D[Pause and Ask Questions]
    D --> E[Receive User Answers]
    E --> B

    C -->|No| F[Generate Search Plan]

    F --> G{Plan review enabled?}
    G -->|Yes| H[Approve or Edit Plan]
    G -->|No| I[Select Search Tool]
    H --> I

    I --> J{Approve API Request?}
    J -->|Yes| K[Retrieve Job Advertisements]
    J -->|Decline| P[Evaluate Available Evidence]

    K --> L[Deduplicate and Verify Relevance]
    L --> M{Enough Relevant Ads?}

    M -->|Yes| P
    M -->|No| N{More Searches Permitted?}

    N -->|Yes| O[Next Page or Broaden Search]
    O --> I
    N -->|No| P

    P --> Q{Usable Evidence?}

    Q -->|No| R[Report Insufficient Evidence]
    Q -->|Yes| S[Parallel Batch Analysis]

    S --> T[Validate and Aggregate Findings]
    T --> U[Generate Market Brief]
    U --> V[JSON and Markdown Exports]

    V --> W([Complete])
    R --> W

    classDef human fill:#FEF3C7,stroke:#D97706,color:#78350F
    classDef decision fill:#EEF2FF,stroke:#6366F1,color:#312E81
    classDef success fill:#D1FAE5,stroke:#059669,color:#064E3B
    classDef analysis fill:#F3E8FF,stroke:#9333EA,color:#581C87

    class D,E,H,J human
    class C,G,M,N,Q decision
    class U,V,W success
    class S,T analysis
```

The diagram summarises the primary research path. The implementation
also handles cancellation, provider failures, incomplete analysis and
checkpoint recovery.

### Graph State

The typed state maintains information throughout the workflow,
including:

- Original hiring request and interpreted requirements.
- Clarification questions and user responses.
- Search plans and approved queries.
- Retrieved advertisements and relevance decisions.
- Search history and expansion attempts.
- Advertisement-level analysis results.
- Evidence limitations and final market brief.

The graph uses PostgreSQL checkpoints to preserve progress across
interactions.

**Implementation:** [workflow.py](backend/hirescope/workflow.py)

---

## Human-in-the-Loop Design

HireScope supports three points of human intervention.

### 1. Requirement clarification

An ambiguous request triggers a LangGraph `interrupt()` before
research continues.

For example, a user enters:

> Engineer in Texas

The agent can ask which engineering discipline is required and
whether the search should cover a particular city.

After receiving the answers, the workflow resumes through
`Command(resume=...)` on the same checkpoint thread.

A sufficiently specific request skips this pause.

### 2. Search plan approval

Users can optionally review the proposed search plan and adjust
the search variants or target advertisement count before retrieval.

### 3. Provider request approval

Each live Adzuna request requires explicit approval. Users can
decline further searches and continue with the evidence already
collected.

This gives users control over external API consumption.

---

## Research Methodology

### Advertisement retrieval and relevance

Gemini selects a permitted search query through a LangChain
`@tool` bound to the model.

Retrieved advertisements are checked for duplicates and evaluated
against the requested occupation, geography, seniority and constraints.

Each advertisement receives a relevance classification.

| Classification | Meaning |
|---|---|
| Confirmed | Available evidence supports the requested role and constraints |
| Uncertain | Available information is insufficient to confirm relevance |
| Irrelevant | The advertisement conflicts with the research requirements |
| Unanalysed | Processing could not be completed |

Only confirmed advertisements contribute to the relevant market sample.

### Compensation analysis

HireScope evaluates advertised compensation using deterministic
Python calculations.

The analysis includes:

- Salary disclosure rate.
- Mean and median advertised compensation.
- 25th and 75th percentiles.
- Minimum and maximum advertised endpoints.
- Comparable salary observations.
- Suggested hiring bands when evidence is sufficient.

For a closed salary range, the midpoint is calculated as:

```text
Midpoint = (Minimum Salary + Maximum Salary) / 2
```

| Statistic | Minimum evidence |
|---|---|
| Median | 3 comparable advertisements |
| Quartiles | 5 comparable advertisements |
| Suggested hiring band | 5 comparable advertisements plus coverage and employer-diversity checks |

Salary comparisons require compatible currencies, pay periods and
employment groups.

Predicted salaries, unverified pay periods and open-ended ranges
are excluded from the comparable distribution.

### Skill analysis

Skill extraction combines model-assisted analysis with source-text
verification and alias normalisation.

Each skill is counted at most once per supporting advertisement.

```text
Skill Frequency = Supporting Ads / Assessed Ads × 100
```

The report preserves supporting excerpts and distinguishes
title-only mentions where applicable.

### Hiring outlook

The agent produces one of three hiring outlook categories.

| Outlook | Interpretation |
|---|---|
| Favourable | Lower observed advertising competition |
| Competitive | Moderate observed advertising competition |
| Hard to fill | Higher observed advertising competition |

The outlook considers named employers and recent advertising activity.
Each result includes a confidence level and supporting explanation.

These indicators estimate advertising pressure. Candidate supply and
actual time to hire remain unobserved.

---

## Sample Research Runs

The repository includes two genuine research runs retrieved through
the Adzuna Jobs API.

Both examples preserve their original research evidence, clarification
history and analysis limitations.

### 1. Clear request

> Data Analyst in Bangalore

The agent identified the occupation and location and proceeded
without clarification.

### 2. Clarified request

> Backend Developer in Bangalore

The agent paused to clarify the intended occupation.

**Agent:** Which occupation or discipline are you hiring for?

**User:** Software backend developer

The research resumed with the clarified occupation.

### Results

| Metric | Data Analyst | Backend Developer |
|---|---:|---:|
| Advertisements retrieved | 50 | 44 |
| Confirmed relevant ads | 41 | 16 |
| Named employers | 35 | 13 |
| Clarification questions | 0 | 1 |
| Pay disclosure | 12.2% | 12.5% |
| Hiring outlook | Hard to fill | Competitive |
| Market confidence | Medium | Low |

### Downloadable reports

| Sample | JSON | Markdown | Research notes |
|---|---|---|---|
| Clear request | [JSON](samples/clear/brief.json) | [Markdown](samples/clear/brief.md) | [Notes](samples/clear/README.md) |
| Clarified request | [JSON](samples/ambiguous/brief.json) | [Markdown](samples/ambiguous/brief.md) | [Notes](samples/ambiguous/README.md) |

Both reports contain limited evidence. The available salary disclosures
did not establish a verified pay period, so annual salary benchmarks
were withheld. Additional limitations are documented in each report.

**Data source:** [Adzuna](https://www.adzuna.com/)  
**Research date:** 13 December 2026

---

## Reliability and Failure Handling

The application preserves research progress and communicates incomplete
results when external services or evidence quality limit analysis.

| Failure scenario | Handling |
|---|---|
| Ambiguous request | Pause and collect targeted clarification |
| Duplicate advertisements | Deduplicate before aggregation |
| Insufficient relevant results | Attempt bounded search expansion |
| Malformed model output | Validate and attempt bounded output repair |
| Provider unavailable | Preserve completed work and expose recovery options |
| Interrupted analysis | Retry eligible analysis using saved advertisements |
| Unknown salary period | Exclude from comparable salary statistics |
| Insufficient evidence | Return explicit limitations or stop without issuing a brief |
| Duplicate submission | Apply idempotency and revision checks |
| Exhausted provider allowance | Block additional provider dispatch |
| Uncertain request delivery | Preserve the recorded debit to prevent accidental overspending |

### Parallel processing

LangGraph `Send` distributes advertisements into bounded analysis
batches. Results are merged by posting identifier before final
aggregation.

The offline regression suite includes a 250-advertisement scenario.

### Persistence and recovery

PostgreSQL stores research records, workflow checkpoints, approvals,
provider attempts and user preferences.

The application uses:

- `PostgresSaver` for checkpoint-based workflow continuation.
- `PostgresStore` for preferences across research runs.
- A persistent provider ledger for request accounting.
- Saved advertisement evidence for analysis recovery.

Reopening an existing report can refresh deterministic evidence checks
without issuing another provider request. Explicit model-based retries
may consume additional Gemini allowance.

---

## Project Structure

```text
HireScope/
├── backend/
│   ├── hirescope/
│   │   ├── api.py            # FastAPI endpoints and access control
│   │   ├── contracts.py      # API request and response contracts
│   │   ├── demo.py           # Public synthetic deployment
│   │   ├── domain.py         # Typed domain and report models
│   │   ├── workflow.py       # LangGraph nodes and routing
│   │   ├── runner.py         # Workflow execution and resumption
│   │   ├── models.py         # Gemini integration and output repair
│   │   ├── providers.py      # External jobs data integration
│   │   ├── matching.py       # Relevance and evidence verification
│   │   ├── pay.py            # Compensation calculations
│   │   ├── report.py         # Market brief generation
│   │   ├── persistence.py    # PostgreSQL and checkpoint storage
│   │   └── offline.py        # Synthetic research scenarios
│   ├── migrations/
│   ├── tests/
│   ├── pyproject.toml
│   └── uv.lock
├── web/
│   ├── public/
│   ├── src/
│   ├── tests/
│   └── package.json
├── samples/
│   ├── clear/
│   └── ambiguous/
├── docs/
│   ├── architecture.md
│   ├── requirements.md
│   ├── product-design.md
│   ├── implementation-plan.md
│   ├── submission-writeup.md
│   └── submission-writeup.pdf
├── .env.example
├── .gitignore
└── README.md
```

---

## Getting Started

### Prerequisites

| Dependency | Requirement |
|---|---|
| Python | 3.12 |
| Node.js | 22.13 or later |
| Package manager | uv |
| Database | PostgreSQL |
| Local database utilities | `initdb` and `pg_ctl` available on PATH |
| Version control | Git |

The following instructions use Windows PowerShell.

### 1. Clone the repository

```powershell
git clone https://github.com/manohar180/HireScope.git
Set-Location HireScope
```

### 2. Install dependencies

Install uv if it is unavailable.

```powershell
winget install --id astral-sh.uv -e
```

Reopen PowerShell after installation and return to the repository root.

```powershell
Set-Location backend
uv sync --locked --python 3.12

Set-Location ..\web
npm.cmd ci

Set-Location ..
```

### 3. Run the local synthetic demo

The quickest local setup requires no provider credentials or hosted
database.

From the repository root, run:

```powershell
npm.cmd --prefix web run build:demo

Set-Location backend

.\.venv\Scripts\python.exe tests/postgres_cluster.py --demo
```

Open [http://127.0.0.1:5176](http://127.0.0.1:5176).

This starts the frontend and backend together with a temporary local
PostgreSQL database. Stopping the preview discards its temporary
research history.

---

## Development and Live Research

<details>
<summary><strong>Run the frontend and backend separately</strong></summary>

### Terminal 1 — Backend

From the repository root:

```powershell
Set-Location backend

.\.venv\Scripts\python.exe tests/postgres_cluster.py --serve
```

### Terminal 2 — Frontend

From the repository root:

```powershell
Set-Location web

$env:VITE_API_BASE_URL = 'http://127.0.0.1:8000/api/v1'

npm.cmd run dev
```

| Service | URL |
|---|---|
| Application | http://127.0.0.1:5173 |
| API documentation | http://127.0.0.1:8000/docs |
| Database readiness | http://127.0.0.1:8000/ready |
| OpenAPI schema | http://127.0.0.1:8000/openapi.json |

This configuration uses isolated synthetic scenarios.

</details>

<details>
<summary><strong>Configure PostgreSQL and live provider access</strong></summary>

### Environment configuration

Copy the environment template from the repository root if a local
environment file does not already exist.

```powershell
if (!(Test-Path .env)) {
    Copy-Item .env.example .env
}
```

Configure the following backend environment variables.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Persistent PostgreSQL connection URI |
| `HIRESCOPE_OWNER_TOKEN` | Private operator authentication token |
| `HIRESCOPE_LIVE` | Enables or disables live research |
| `GEMINI_API_KEY` | Google Gemini API credential |
| `GEMINI_MODEL` | Gemini model supporting tool calls and structured output |
| `ADZUNA_APP_ID` | Adzuna application identifier |
| `ADZUNA_APP_KEY` | Adzuna API credential |
| `GEMINI_MAX_CALLS_PER_RUN` | Server-side model request ceiling |
| `FRONTEND_ORIGINS` | Trusted frontend origins |

The default Gemini request ceiling is 16 per research run, subject to
the remaining persistent allowance.

Use an operator token containing at least 32 random characters without
the reserved `demo_` prefix.

For Supabase, use a direct or session-pooler connection on port 5432
with a URL-encoded password and `sslmode=require` or stronger.

The database user needs permission to create the private `hirescope`
schema. Transaction pooling is incompatible with the session locks
used by the application.

### Initialise the database

Stop any temporary backend server before starting the persistent API.

From the repository root:

```powershell
Set-Location backend

$env:HIRESCOPE_LIVE = 'disabled'
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'

uv run --no-sync --env-file ../.env python -m hirescope.persistence --show-budgets
```

This initialises the database schema and displays locally recorded
provider allowances. It does not retrieve provider account balances.

### Configure provider allowances

Confirm the remaining provider quotas before initialising request
ceilings.

For a new database with both allowances uninitialised:

```powershell
$ads = Read-Host 'Confirmed Adzuna request ceiling'
$models = Read-Host 'Approved Gemini request ceiling'

uv run --no-sync --env-file ../.env python -m hirescope.persistence --initial-adzuna $ads --initial-gemini $models --show-budgets
```

Only initialise missing allowances. Existing balances are preserved,
including exhausted balances.

### Start the live backend

```powershell
$env:HIRESCOPE_LIVE = 'enabled'

uv run --no-sync --env-file ../.env python -m uvicorn hirescope.api:app --host 127.0.0.1 --port 8000 --no-access-log
```

Start the frontend in a separate terminal using the development
instructions above.

Open [Operator Workspace](http://127.0.0.1:5173/operator) and enter
the configured owner token.

The operator token remains in memory. Refreshing the page requires
reauthentication.

> [!IMPORTANT]
> Live research consumes external provider quotas. Starting research
> authorises Gemini processing. Each Adzuna request requires separate
> confirmation. Keep credentials on the backend and exclude `.env`
> from version control.

</details>

<details>
<summary><strong>Deploy the public synthetic demo</strong></summary>

The hosted demonstration runs as a single Render web service with
a separate Supabase PostgreSQL database.

### Environment variables

| Variable | Configuration |
|---|---|
| `PYTHON_VERSION` | `3.12.12` |
| `NODE_VERSION` | `22.22.0` |
| `HIRESCOPE_LIVE` | `disabled` |
| `DEMO_DATABASE_URL` | Separate TLS-enabled PostgreSQL database |
| `FRONTEND_ORIGINS` | Public HTTPS application origin |

Leave the Render root directory empty.

### Build command

```bash
python -m pip install uv && npm --prefix web ci --include=dev && npm --prefix web run build:demo && cd backend && uv sync --locked --no-dev
```

### Start command

```bash
cd backend && .venv/bin/python -m uvicorn hirescope.demo:create_demo --factory --host 0.0.0.0 --port "$PORT" --workers 1 --no-access-log
```

### Health check

```text
/ready
```

The public deployment serves the React application and FastAPI
endpoints from the same origin.

The demo startup configuration rejects live provider credentials
and operator tokens. The `/operator` route redirects to the public
workspace.

Keep demo storage separate from private research records and
provider budgets. Configure appropriate request limits and data
retention before public release.

</details>

---

## Testing and Verification

The project includes backend unit tests, isolated PostgreSQL integration
tests, frontend component tests and browser-based end-to-end tests.

### Backend

Run from the `backend` directory.

```powershell
.\.venv\Scripts\python.exe tests/postgres_cluster.py

.\.venv\Scripts\ruff.exe check hirescope tests

.\.venv\Scripts\ruff.exe format --check hirescope tests
```

### Offline agent execution

```powershell
.\.venv\Scripts\python.exe -m hirescope.offline software
```

### Frontend

Run from the `web` directory.

```powershell
npm.cmd run build

npm.cmd run lint

npm.cmd test
```

### End-to-end testing

Start the disposable development backend and frontend first.
Run the following from `web` with Chrome installed.

```powershell
npm.cmd run e2e
```

Browser tests should run only against isolated demo environments.

### Test coverage areas

- Conditional graph routing and clarification.
- Same-thread checkpoint resumption.
- Search approvals and request accounting.
- Occupational and geographic relevance.
- Duplicate detection.
- Salary validation and statistical calculations.
- Large advertisement batches.
- Malformed model responses and provider failures.
- Research recovery and session isolation.
- JSON and Markdown export consistency.

---

## Engineering Decisions

| Decision | Rationale |
|---|---|
| LangGraph orchestration | Makes conditional routing, interruptions and resumable execution explicit |
| PostgreSQL checkpointing | Preserves research progress across interactions and process restarts |
| Model-bound search tool | Allows the model to select permitted searches within application constraints |
| Deterministic calculations | Keeps salary statistics and posting counts reproducible |
| Pydantic validation | Maintains a consistent report contract across API, UI and exports |
| Human approval | Gives users control over external API consumption |
| Separate synthetic deployment | Provides an accessible demonstration while protecting private credentials |
| Evidence-linked findings | Allows reviewers to inspect the basis of individual recommendations |

---

## Limitations

- Adzuna may return truncated descriptions that omit responsibilities,
  qualifications and salary details.
- Search coverage currently includes India, the United States,
  Canada and Great Britain.
- Search expansion is bounded to control provider consumption.
- Missing or incompatible salary periods limit compensation analysis.
- Skill mentions may describe company capabilities rather than explicit
  candidate requirements.
- Hiring outlook and confidence thresholds are provisional heuristics.
- External provider availability and rate limits can interrupt analysis.
- Synthetic demonstrations cannot establish live-market accuracy.
- Provider data processing, retention and redistribution remain subject
  to applicable usage terms.

## Future Improvements

- Evaluate relevance using independently labelled job advertisements.
- Calibrate hiring outlook against observed recruitment outcomes.
- Improve extraction from incomplete advertisement descriptions.
- Expand geographic coverage and supported job data providers.
- Introduce automated evidence retention and expiry policies.
- Improve resilience to temporary model-provider outages.

---

## Documentation

| Document | Description |
|---|---|
| [Technical Write-up](docs/submission-writeup.pdf) | One-page overview of architecture, human intervention, failure modes and future work |
| [System Architecture](docs/architecture.md) | System design, graph structure and evidence rules |
| [Requirements](docs/requirements.md) | Requirement traceability and acceptance criteria |
| [Product Design](docs/product-design.md) | User journeys, interface states and responsive design |
| [Implementation Plan](docs/implementation-plan.md) | Development phases and verification strategy |
| [Research Samples](samples/) | Genuine research outputs in JSON and Markdown |

---

## Author

**Manohar Reddy Vanukuri**

[GitHub](https://github.com/manohar180) ·
[HireScope Demo](https://hirescope-2x0f.onrender.com/)

---

<div align="center">

**HireScope — Hiring decisions, backed by evidence.**

</div>