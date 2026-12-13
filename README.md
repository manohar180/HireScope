# HireScope

HireScope turns a hiring request into a market brief with posting-level evidence for demand, compensation, skills and recommendations. The headless Python engine uses LangGraph for routing, interruption and parallel batches, LangChain for model-selected search, and Pydantic for validated JSON and Markdown.

## Run offline in PowerShell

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

Additional cases are `analyst`, `mechanical`, `nurse`, `deployed`, `driver`, `niche` and `empty`. The last returns an insufficient-evidence outcome. See [workflow tests](backend/tests/test_workflow.py) for manual interrupt handling by thread and interrupt ID, optional plan edits and recovery. Tests disable network sockets.

## Evidence and limits

- The offline model uses a small geographic alias catalogue and deterministic examples. Synthetic labels check implementation behaviour. They cannot establish real-world accuracy. Confidence and hiring pressure are provisional heuristics about sampled advertising activity.
- A search covers up to three query variants and two pages each. Explicit windows constrain expansion. A brief can be limited even when every ad was processed, for example when comparable pay is unavailable.
- The Adzuna adapter supports India, the US, Canada and Great Britain. Its structured salary bounds use local currency. Unknown periods stay separate from comparable pay. Model extraction sees available snippets. [Adzuna API schema](https://developer.adzuna.com/swagger/spec/test2.json)
- Both real adapters default to denied. Tests inject mock HTTP transports. The verification command always uses synthetic fixtures. In-memory checkpoints and attempt receipts last only for the current process. Before authorised live testing, connect owner-scoped persistent accounting, confirm available allowance and provider permissions, and supply server-only settings from [.env.example](.env.example). Each Adzuna HTTP attempt needs separate approval. Gemini calls need an explicitly approved budget.
- [Requirements and verification status](docs/requirements.md) · [Evidence rules](docs/architecture.md#evidence-rules)
