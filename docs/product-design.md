# HireScope product design

**Hiring decisions, backed by evidence.** A recruiter should be able to enter a role and location, understand what the sample supports and read the ads behind an important decision.

## Visual system

| Token | Value and use |
|---|---|
| Canvas / surface / ink | Warm #F7F6F2 canvas, #FFFFFF reading surfaces, #22252B primary text, #525963 secondary text |
| Action / focus | Indigo #4338CA for primary action and links. A 3px #4338CA focus ring with 2px offset remains visible on light surfaces. |
| Status | Emerald #16634A for completed, amber #824900 for limits, violet #63429A for review and #9B2C2C for errors. Pair each with a text label. |
| Type | Geist, with system sans fallback. Body 16/24px, metadata 14/20px, section 22/28px, page title 32/38px. Tabular numerals align amounts and percentages. |
| Spacing and shape | 4, 8, 12, 16, 24, 32 and 48px spacing. Reading column up to 72 characters, report canvas up to 1200px. Controls 8px radius, panels 12px, restrained dividers. |
| Interaction | Lucide icons accompany recognisable labels. Native inputs, buttons and disclosure elements first. Transitions 120–160ms, with reduced motion removing nonessential animation. |

## Navigation and entry

The header contains the HireScope wordmark, Research and History. The landing page places the tagline, a one-sentence explanation and the hiring request field together above the fold. Label the field “Who are you hiring, and where?” The primary action reads **Research market**. Examples such as “Data Analyst in Bengaluru” fill an editable input. Optional search controls expand in place for seniority, work arrangement or currency. An explicit entry conflicting with the text triggers a focused clarification.

Below the form, show recent private research only to its owner and a separate **Demo reports · synthetic data** area accessible without an account. A public visitor can open a saved example immediately. A free-form request needing live research explains owner access before any submission can spend quota. A saved report shows its original research date. Editing a previous search creates a new run with editable defaults. Back navigation preserves drafts.

## A research session

| Moment | What the recruiter sees and does |
|---|---|
| Clear intake | A single submission creates a stable run URL. Preserve input while submitting and disable duplicate sends. On retry after a lost response reuse the same command key. |
| Ambiguity | Show original wording above one to three inline questions. For “Engineer in Texas” offer specialisms and statewide/city choices plus free text. “Continue research” resumes the same run. A vague answer leads to a narrower question and a clear way to end. |
| Plan review, if enabled | Show titles, area, date window and target. Allow edit or approve. Revised terms become visible in run history. |
| Live approval | State provider, exact call count, purpose, benefit and remaining allowance/as-of or “Unknown”. For Adzuna show page and scope with **Approve 1 request** and **Finish with current evidence**. Show Gemini batch count and purpose separately. An expired approval offers a fresh proposal. |
| Active research | Show the actual stage, counts and last update, e.g. “Checking relevance · 18 of 26 unique ads reviewed”. Show indeterminate loading until the first persisted count. Announce stage changes in a polite live region. Cancel is available during work. |
| Disconnected or sleeping host | Preserve the run and form values. Show “Reconnecting” and last known update. Refresh/reconnect retrieves current status and any pending action. Cancellation with an in-flight request explains that the current call may already have been sent. |
| Return via History | List role, location, date, status and mode. Reopen the report or pending question, scoped to the same owner. Empty history links back to Research. |

## Reading the brief

The first screen shows role, location, date/window and provenance, followed by a 2–3 sentence executive summary. A compact strip shows relevant ads, named employers, median pay with period and recent ads with date coverage. Place the outlook and its numerical reason alongside the recommended title, salary band and leading skills. A confidence label expands to its evidence count, denominator and reason. The desktop layout uses one main reading column and a narrow strategy column. Mobile reads in the same decision order.

| Section | Presentation and evidence interaction |
|---|---|
| Compensation | Start with median, middle 50%, currency/period, comparable n and disclosure fraction. A small range plot appears only when quartiles exist. A details row carries mean, bounds, other pay units, predicted/unknown observations and exclusions. INR annual can show LPA and exact rupees. Selecting a statistic opens the contributing observations and how each amount was interpreted. |
| Skills | Ranked semantic list with count and “of assessed ads” denominator. CSS bars share a labelled scale. Expand a skill to see the canonical name, aliases, source field, demand context and matching ads. Differentiate title-only from body evidence. |
| Hiring activity | Rank named employers by verified count and show freshness with its denominator. Open an employer or recency finding to inspect permitted source links, observed dates and deduplication notes. |
| Strategy and limitations | Show each suggestion beside its supporting count and confidence. Call out incomplete sampling, thin pay cohorts, partial batches and that ads measure employer activity. A clearly worded unavailable band still occupies its place in the recommendation. |
| Sources and run notes | Show provider attribution, filters, assumptions, Q&A and counts. Evidence opens in an accessible inline disclosure or side panel with labelled close, Escape and focus return. If source display has expired, retain permitted metadata and explain availability. |
| Downloads | Offer JSON and Markdown from the report header and reading end. Both use the same report revision, provenance and limitations. Display download errors inline with a retry action. |

## Sparse and failure states

- Empty search results show what was searched, expansions used and how to edit the request. A no-evidence outcome has run notes and no outlook chart.
- A few relevant ads yield a limited brief. Show observed counts, the outlook caveat and missing fields. A missing median reads “Insufficient comparable pay” alongside observed disclosure. A measured zero is shown as zero.
- Partial extraction shows completed/eligible counts and which findings were affected. Retry only eligible analysis. A failed call reports whether delivery was uncertain and whether a fresh approval is needed.
- Loading uses a labelled state in the region being updated. Invalid inputs retain focus and values, with an adjacent correction message. Unsupported locations offer an editable location field. Cancellation retains the run record and its reason.

## Responsive and accessibility acceptance

| Viewport | Inspect |
|---|---|
| 1920 × 1080, 1440 × 900 | Centred readable width, summary and strategy on first screen, evidence panel keeps context. |
| 1366 × 768, 1024 × 768 | Compact header, wrapped counts without truncation, usable evidence panel or inline disclosure. |
| 768 × 1024 | Single reading column when dual columns become cramped. Strategy follows summary, data tables retain labels. |
| 390 × 844, 360 × 800 | Stacked actions, short numeric labels, full-width evidence view, no page-level horizontal scroll. Long titles, currencies and errors wrap. |

Test all seven sizes with long titles, missing pay and an open clarification. Verify logical headings, labelled controls, Enter submission, visible focus, keyboard-only open/close/resume, 44px touch targets, sufficient text contrast (4.5:1 normal text), 200% zoom and reduced motion. Tables use real headers, charts have text equivalents, and screen readers announce changed status or errors without reading every poll.
