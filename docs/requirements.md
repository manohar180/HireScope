# HireScope requirements

The five-page Talent Market Scout Agent assessment defines the submission. The HireScope product brief adds durability, cost controls and a recruiter-facing interface. This document paraphrases the assessment for implementation. The confidential source stays outside the repository.

## Assessment traceability

Sections and pages refer to the assessment. **M** means mandatory, **R** recommended and **B** bonus. **V** means verified offline, **Partial** requires remaining live or submission evidence, **P** means planned and **D** deferred. Verification uses [domain cases](../backend/tests/test_evidence.py), [provider contracts](../backend/tests/test_providers.py) and [graph journeys](../backend/tests/test_workflow.py).

| ID | Level | Assessment section | Implementation and module | Acceptance criterion | Verification | State |
|---|---|---|---|---|---|---|
| A01 | M | p2 step 1, p4 minimum | Interpret free text into typed request and StateGraph state, workflow | Retain original wording, role, location and supplied seniority, work arrangement or currency. Explain each field. | Intake fixtures and state walkthrough | V |
| A02 | M | p2 step 2, p4 minimum | Conditional edge to clarify or plan, workflow | A clear request goes directly to plan. A materially vague request raises 1–3 targeted questions. | Trace clear and ambiguous paths | V |
| A03 | M | p2 step 2, p4 minimum | Checkpointer, interrupt() and Command(resume=...), workflow | Same thread consumes answers at its pause, preserves Q&A and continues. An in-memory saver satisfies the assessment minimum. | Inspect interrupted snapshot and resumed state | V |
| A04 | M | p2 step 3 | Build bounded plan, workflow | Plan records title variants, geography, dates and target posting count. | Validate plan schema against request | V |
| A05 | M | p1 objective, p2 step 3, p4 minimum/data | Expose public jobs search as a LangChain @tool bound to the model, providers/workflow | Model selects valid search arguments, tool fetches actual ads under approval, and normalisation removes duplicates. | Assert tool-call trace with doubles, later verify authorised real run | Partial |
| A06 | M | p2 step 3, p4 minimum | Second conditional edge on relevant evidence, workflow | Thin evidence leads to a justified broader query, at most twice. Exhaustion yields available evidence and a limitation. | Sparse, sufficient and exhausted graph traces | V |
| A07 | M | p3 step 4 | LLM posting analysis in bounded batches, workflow | Model sees posting content across demand, pay and skills. More than 200 postings fit bounded inputs and merge once per ID. | 250-ad fixture, inspect model inputs and merge totals | Partial |
| A08 | M | p3 demand | Compute unique relevant postings, recency and top employers, report | Known dates and employers have explicit denominators. Counts reproduce from source IDs. | Hand-counted fixture | V |
| A09 | M | p3 compensation | Measure pay disclosure and median plus middle 50% (P25–P75), report | Present comparable pay in one labelled currency and period. Explain exclusions and insufficient evidence. | Mixed-pay fixture with known quartiles | V |
| A10 | M | p3 skills | Canonicalise spelling and count once per posting, report | Repeated Postgres/PostgreSQL in one ad produces one observation. | Alias and negative examples | V |
| A11 | M | p3 step 5, p4 minimum | Produce Pydantic brief via structured output, report | Same validated object yields machine-readable JSON and readable Markdown with a 2–3 sentence role/location summary. | Validate both exports, compare values | V |
| A12 | M | p3 insights/confidence | Attach High, Medium or Low and contributing posting count to every insight, report | Each number resolves to real evidence. Explain the thresholds and caveats per finding. | Recompute every number and inspect tag boundaries | Partial |
| A13 | M | p3 recommendations | Recommend job title, salary band and leading skills, report | Each recommendation has supporting ads or explicitly states which evidence is missing. | Full and missing-pay snapshots | V |
| A14 | M | p3 outlook | Select exactly one of Favourable, Competitive, Hard to fill per issued brief, report | One-line reason gives observed evidence and acknowledges uncertainty when thin. | Three controlled demand scenarios and sparse cases | V |
| A15 | M | p3 run notes | Include questions, answers, postings analysed and assumptions, report | Counts reconcile with accepted batch IDs and preserved conversation. | Synthetic cases with and without answers | V |
| A16 | M | p3 step 6 | Route recoverably across data and provider failures, workflow/providers | Exercise >200 ads, scarce local/niche results, vague request and vague reply, mixed hourly/annual or missing pay, rate limits, timeouts and API errors. Each ends or pauses intelligibly. | Offline fault matrix in [implementation plan](implementation-plan.md) | V |
| A17 | M | p4 frameworks/data, p5 rules | Use LangGraph and LangChain, original agent logic, permitted public jobs API, private configuration | No prohibited scraping or off-the-shelf labour-market/salary engine. Keep keys in local .env or server secret configuration, outside repo. Candidate owns costs and explains every component, including AI-assisted work. | Dependency/code review, repository scan, live interview | Partial |
| A18 | R | p4 language/data | Python preferred, Adzuna recommended, any LLM API allowed | Selected Python, Adzuna and Gemini have documented roles. Alternatives would need justification for language and permitted data access. | Architecture review | V |
| A19 | R | p4 good to have | React workspace, web | An ordinary user can answer a paused run and receive a brief. | [Chrome journeys](../web/tests/workspace.spec.ts) | V |
| A20 | R | p4 good to have | Accessible deployment, web/API | Reviewer can open the link and use the no-key demo. | Cold open from clean browser | D |
| A21 | R | p4 good to have | Optional plan-review interrupt, workflow | User may approve or edit plan before fetching. Changes invalidate earlier proposed calls. | Edit/resume trace | V |
| A22 | R | p4 good to have | Parallel batch analysis via LangGraph Send, workflow | Bounded fan-out merges each batch once, including out-of-order completion. | Sequential/parallel equality | V |
| A23 | R | p4 good to have | Bounded structured-output recovery, workflow | Malformed output can be retried within approval or handled by documented fallback. | Invalid output then recovery | V |
| A24 | B | p4 stretch | Owner-scoped LangGraph PostgresStore, persistence | Remember an opted-in preference across threads. An explicit new request overrides it. | PostgreSQL HTTP preference and owner tests | V |
| S01 | M | p4 submission 1, p5 rules | Public, cloneable GitHub repo, root | Meaningful commits, clean structure, README covers purpose/setup/run/limitations, .env.example contains safe placeholders. No secrets or assessment in history. | Backend setup and safe env example present, publication pending | Partial |
| S02 | M | p4 submission 2 | Two genuine sample runs, samples/ | One clear request skips clarification and one ambiguous request pauses. Each contains JSON, Markdown and questions if asked. Answers appear in run notes. | [Clear](../samples/clear/) and [ambiguous](../samples/ambiguous/) instructions prepared. Four genuine exports pending. | Partial |
| S03 | M | p5 submission 3 | One-page write-up, docs or shareable document | Explain graph/state rationale, pause/resume, actual failures and next improvements. Google Doc, Markdown or PDF accepted. | [Write-up](submission-writeup.pdf) rendered and checked as one page | V |
| S04 | M | p5 submission 4 | Recorded 2–3 minute walkthrough, submission link | Show graph and code, explain key decisions. Reviewer can open unlisted YouTube, Loom or Drive link. | Time and open link signed out | P |
| S05 | M | pp1,5 submission/interview | Individual project, submission and live walkthrough, candidate | Within three days of receipt send repo link, write-up link and walkthrough. Be ready to run an evaluator-chosen role/location and explain the decisions on screen. | Confirm receipt time, rehearse unseen request, check submission links | P |
| S06 | R | p5 submission | Optional extra recording of the agent running and live link if deployed | Optional links open independently. | Link check | D |

The three-day daily breakdown on page 1 is suggested sequencing. Exact evaluation weights on page 5 follow.

| Evaluation area | Weight | Evidence a reviewer can inspect |
|---|---:|---|
| Graph architecture and state design | 25% | Typed state, graph diagram, both routing edges and actual execution trace |
| Human-in-the-loop and robustness | 20% | Ambiguous run, same-thread answers and fault cases |
| Output quality | 20% | Specific findings with reproducible posting counts |
| Prompting and structured output | 15% | Prompts, Pydantic schemas, invalid-output handling |
| Code quality and README | 10% | Readable modules and a fresh-clone run |
| Good-to-have and stretch | 5% | Demonstrated, integrated extras |
| Write-up | 5% | Clear decisions and honest assessment of observed failures |

## Product requirements and acceptance

| ID | HireScope commitment | Acceptance evidence |
|---|---|---|
| H01 | A hiring manager can research a clear request in one submission. Ask only for consequential ambiguity. | Examples preserve text, geography aliases and hard constraints. Required spend approval remains separate from intake. |
| H02 | Explain relevance, pay, skills, employer activity and uncertainty independently. | Every insight has an ID set, denominator when applicable, confidence and reason. Distinguish unknown, failed and absent evidence. See [evidence rules](architecture.md#evidence-rules). |
| H03 | Enforce explicit approval, accounting and private access for live providers. | Duplicate clicks, stale proposals, restarts, concurrent workers and transport retries cannot send unapproved requests. Blank/unknown balance permits zero attempts. |
| H04 | Retain owner-scoped history and recover a persistent run. | Refresh, cancellation, network loss, worker crash and database outage tests reconcile checkpoints, report and ledger. |
| H05 | Responsive interface with real progress and evidence inspection. | All seven viewport sizes, keyboard-only flows, sparse states and both downloads pass. |
| H06 | Provide a public no-key demonstration and protect private data. | Synthetic report clearly labelled in screen and exports. No provider credentials or private research needed to use demo. |
| H07 | Build the smallest maintainable end-to-end system. | Headless graph tests, single report contract, offline CI, separately gated live validation and independently reviewed evaluation cases. |

## Phase 6 verification

[Operator integration](../backend/tests/test_operator.py) uses the installed SDK, in-memory HTTP transports and a separate disposable PostgreSQL database. It verifies structured request payloads, tool selection, operator isolation, approval replay, budget exhaustion, partial extraction repair and both exports. The browser suite exercises the synthetic workspace. A05, A07 and A12 still require genuine provider evidence.

[Fixed regression pools](../backend/tests/test_evaluation.py) cover software engineering, data analysis, nursing, mechanical engineering and organ building. The five pools include 26 unique candidates and five duplicate rows. All 11 expected matches were selected and no other candidate was included. All 11 expected per-ad skill sets matched. These are author-labelled synthetic regression cases, not independent human evaluation or a measure of whole-market recall. The [workflow tests](../backend/tests/test_workflow.py) also cover ambiguity, missing evidence, mixed pay, 250 ads, model failures and all three outlooks.

The [41-ad regression fixture](../backend/tests/test_corrections.py) checks A06, A09–A11 and A13–A14 with synthetic data. Targets of 30 and 41 stop after one approved page. Failed expansion at 50 retains all 41 ads. Reopening a simulated older report removes 19 title mentions and keeps five disclosures with unknown periods out of annual benchmarks. This fixture cannot establish the cause of a specific live warning.

For A05–A07, A10–A12 and A16, the [operator tests](../backend/tests/test_operator.py) exercise 50 synthetic ads with the pinned SDK and disposable PostgreSQL. Two simulated contextual timeouts leave 25 source-checked ads and 25 awaiting relevance review. Explicit recovery uses the same page. The [failure tests](../backend/tests/test_reliability.py) cover HTTP errors, invalid rows, truncation, concurrent batches and sanitized diagnostics. External provider behaviour remains unverified.

The [occupational relevance regressions](../backend/tests/test_occupations.py) exercise A06, A08 and A11 with equivalent titles, incomplete snippets, conflicting duties, explicit constraints and saved evidence. Strong titles can confirm relevance without generating skill evidence. Reopening an eligible brief recalculates findings in memory and preserves the original model assessment count.

The [eight-ad intake regression](../backend/tests/test_api.py) checks A01, A06 and A16. It injects unrequested employment, contract and workplace filters, declines expansion and verifies both a fresh search and read-only recovery from an older empty result. Four synthetic junior matches survive. The original checkpoint and provider ledger remain unchanged by reopening the result.

## Open questions and working decisions

Phase 3 verification for H03–H04 covers the FastAPI contract, isolated PostgreSQL queue and checkpoint recovery, concurrent commands, replayed receipts, uncertain spending and owner-scoped preferences. See [HTTP integration tests](../backend/tests/test_api.py).

Phases 4–5 add [component tests](../web/src/components.test.tsx) and [offline Chrome journeys](../web/tests/workspace.spec.ts) for H01–H06. These cover guided intake, explicit simulated search approvals, replay after network loss, history and refresh, evidence inspection, downloads, seven viewport sizes and demo isolation. H07 uses generated OpenAPI types and the same saved brief for display and export. Hosted Supabase, authorised live evidence and independent evaluation remain pending.

- The assessment specifies neither a minimum sample nor confidence cutoffs. Use the provisional rules in the architecture and calibrate against independently reviewed cases. Evidence-free attempts return a run outcome without a fabricated market brief. Every issued brief uses exactly one required outlook.
- The known historical trial use, actual remaining allowance and provider terms applicable to private model processing, retention and public sample exports need owner confirmation before live work. Genuine assessment samples and a fresh interview run require permitted data and budget. A synthetic demo demonstrates the interface only.
- The receipt timestamp and deadline are unknown. The student supplies those before scheduling submission. The architecture and offline domain work can proceed independently.
