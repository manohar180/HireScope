"""Headless research graph. All checkpoint values are JSON-compatible."""

from collections import Counter
from datetime import datetime, timedelta
from typing import Annotated, Callable, TypedDict

from langchain.tools import tool
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt

from .domain import (
    Attempt,
    BatchResult,
    Decision,
    Exchange,
    HiringRequest,
    Interpretation,
    Plan,
    Posting,
    Query,
    Question,
    valid_date,
)
from .matching import classify, grounded_request, questions, skills
from .models import Gemini, ModelFailure, contextual_decisions
from .providers import Attempts, ProviderError, deduplicate, digest
from .report import build_brief


def merge_results(previous: dict, updates: dict) -> dict:
    return dict(sorted((previous | updates).items()))


class State(TypedDict, total=False):
    currency_preference: str
    original: str
    as_of: str
    target: int
    review: bool
    request: dict
    exchanges: list[dict]
    questions: list[dict]
    plan: dict
    options: list[dict]
    selected: dict
    tool_call_id: str
    operation: str
    approved: str
    reason: str
    history: list[dict]
    postings: dict[str, dict]
    aliases: dict[str, str]
    decisions: dict[str, dict]
    analyses: Annotated[dict[str, dict], merge_results]
    batches: Annotated[dict[str, dict], merge_results]
    limitations: list[str]
    expansions: int
    stage: str
    outcome: str
    report: dict | None


class BatchWork(TypedDict):
    occupation: str
    batch: list[dict]
    key: str


def initial(original: str, as_of: datetime, *, target: int = 30, review: bool = False) -> State:
    if (
        not original.strip()
        or len(original) > 2000
        or as_of.utcoffset() is None
        or not 1 <= target <= 300
    ):
        raise ValueError(
            "Supply a nonempty request, a timezone-aware reference date and a target of 1–300."
        )
    return State(
        original=original,
        as_of=as_of.isoformat(),
        target=target,
        review=review,
        exchanges=[],
        history=[],
        postings={},
        aliases={},
        decisions={},
        analyses={},
        batches={},
        limitations=[],
        expansions=0,
        report=None,
    )


def make_plan(r: HiringRequest, target: int) -> Plan:
    full = " ".join(filter(None, [r.seniority, r.occupation])).strip()
    root = Query(title=full, location=r.location, country=r.country, days=r.days, page=1, size=50)
    variants = [root]
    alternate = full.lower().replace("software engineer", "software developer")
    if alternate != full.lower():
        variants.append(root.model_copy(update={"title": alternate}))
    if not r.explicit_window:
        for days in (max(60, r.days), max(90, r.days)):
            if len(variants) < 3 and days > r.days:
                variants.append(root.model_copy(update={"days": days}))
    return Plan(queries=variants, target=target)


def create_graph(
    model,
    jobs,
    attempts: Attempts,
    *,
    checkpointer=None,
    cancelled: Callable[[str], bool] = lambda _: False,
):
    @tool("search_jobs", args_schema=Query, response_format="content_and_artifact")
    def search_jobs(config: RunnableConfig, **kwargs):
        """Fetch one approved page of jobs for an exact title, location and search window."""
        context = config["configurable"]
        query = Query.model_validate(kwargs)
        operation = digest([context["thread_id"], context.get("as_of"), query.model_dump()])
        if cancelled(context["thread_id"]):
            raise ProviderError("Research cancelled before dispatch.")
        page = attempts.run(
            operation, context.get("approved", ""), lambda: jobs.fetch(query, operation)
        )
        return f"Received {len(page.postings)} usable ads.", page

    def intake(s: State):
        try:
            exchanges = [Exchange(**x) for x in s["exchanges"]]
            r = HiringRequest.model_validate(model.intake(s["original"], exchanges))
            r = grounded_request(r, s["original"], exchanges)
        except (ValueError, ProviderError):
            return {
                "stage": "stop",
                "outcome": "intake_failed",
                "limitations": ["Unable to interpret request. Check details or retry the model."],
            }
        if not r.currency and s.get("currency_preference"):
            r.currency = s["currency_preference"]
        qs = questions(r)
        stage = "clarify" if qs else "plan"
        if qs and s["exchanges"]:
            # Bound ambiguity by the number of exchanges for each remaining field.
            if any(sum(x["question"]["field"] == q.field for x in s["exchanges"]) >= 2 for q in qs):
                return {
                    "stage": "stop",
                    "outcome": "unresolved",
                    "limitations": ["Essential hiring details remain unclear."],
                }
        if not qs and r.country not in {"gb", "us", "in", "ca"}:
            return {
                "stage": "stop",
                "outcome": "unsupported_location",
                "limitations": ["Unsupported or unresolved search country."],
            }
        return {
            "request": r.model_dump(),
            "questions": [q.model_dump() for q in qs],
            "stage": stage,
        }

    def ask(s: State):
        value = interrupt(
            {"kind": "clarify", "questions": s["questions"], "original": s["original"]}
        )
        if isinstance(value, dict) and value.get("cancel") is True:
            return {"stage": "stop", "outcome": "cancelled"}
        answers = value if isinstance(value, dict) else {}
        exchanges = [
            Exchange(
                question=Question(**q), answer=str(answers.get(q["field"], ""))[:1000]
            ).model_dump()
            for q in s["questions"]
        ]
        return {"exchanges": s["exchanges"] + exchanges, "stage": "interpret"}

    def plan(s: State):
        try:
            p = make_plan(HiringRequest(**s["request"]), s["target"])
        except ValueError:
            return {
                "stage": "stop",
                "outcome": "invalid_plan",
                "limitations": ["Check the role and location length."],
            }
        return {
            "plan": p.model_dump(),
            "stage": "review" if s["review"] else "choose",
            "options": [p.queries[0].model_dump()],
            "reason": "Collect the initial role and location sample.",
        }

    def review(s: State):
        value = interrupt({"kind": "plan", "plan": s["plan"], "editable": ["target", "variants"]})
        if not isinstance(value, dict) or value.get("approve") is not True or value.get("cancel"):
            return {"stage": "stop", "outcome": "cancelled"}
        try:
            original = Plan(**s["plan"])
            allowed = value.get("variants", list(range(len(original.queries))))
            if (
                not isinstance(allowed, list)
                or not allowed
                or allowed[0] != 0
                or len(set(allowed)) != len(allowed)
                or any(type(i) is not int or not 0 <= i < len(original.queries) for i in allowed)
            ):
                raise ValueError("Invalid plan variant")
            p = Plan(
                queries=[original.queries[i] for i in allowed],
                target=value.get("target", original.target),
            )
        except (TypeError, ValueError):
            return {
                "stage": "stop",
                "outcome": "invalid_plan",
                "limitations": ["Plan edits exceed the permitted search scope."],
            }
        return {"plan": p.model_dump(), "stage": "choose"}

    def choose(s: State, config: RunnableConfig):
        plan = Plan(**s["plan"])
        confirmed = sum(d["status"] == "confirmed" for d in s["decisions"].values())
        if confirmed >= plan.target:
            return {"stage": "analyse"}
        options = [Query(**q) for q in s["options"]]
        if attempts.remaining <= 0:
            return {
                "stage": "analyse",
                "outcome": "budget_exhausted",
                "limitations": s["limitations"] + ["Request budget exhausted."],
            }
        diagnostic = "Search model did not select a valid permitted tool call."
        for attempt in range(2):
            try:
                msg = (
                    model.select(options, search_jobs, repair=True)
                    if attempt and isinstance(model, Gemini)
                    else model.select(options, search_jobs)
                )
                if (
                    msg.invalid_tool_calls
                    or len(msg.tool_calls) != 1
                    or msg.tool_calls[0]["name"] != search_jobs.name
                ):
                    diagnostic = "Search model did not select a valid permitted tool call. Expected one search_jobs invocation."
                    continue
                call = msg.tool_calls[0]
                query = Query.model_validate(call["args"])
                if query not in options:
                    diagnostic = "Search model did not select a valid permitted tool call. Arguments differed from the approved plan."
                    continue
                key = digest([config["configurable"]["thread_id"], s["as_of"], query.model_dump()])
                return {
                    "selected": query.model_dump(),
                    "operation": key,
                    "tool_call_id": call.get("id") or key,
                    "approved": "",
                    "stage": "approve",
                }
            except ValueError:
                diagnostic = "Search model did not select a valid permitted tool call. Invalid search arguments."
                continue
            except ProviderError as exc:
                diagnostic = (
                    "Search selection stopped at the model allowance."
                    if "budget" in str(exc).lower()
                    else "Search selection was unavailable or interrupted."
                )
                break
        message = (
            f"Could not extend the search. The brief uses {confirmed} confirmed ads against a target of {plan.target}."
            if confirmed
            else "Could not prepare a search. Check the role and location, then try again."
        )
        return {
            "stage": "analyse",
            "outcome": "model_failed",
            "limitations": s["limitations"]
            + ([message, diagnostic] if confirmed else [diagnostic, message]),
        }

    def approve(s: State):
        value = interrupt(
            {
                "kind": "provider",
                "provider": jobs.source,
                "requests": 1,
                "query": s["selected"],
                "operation": s["operation"],
                "reason": s["reason"],
                "remaining": attempts.remaining,
                "benefit": "Add relevant posting evidence to this research run.",
            }
        )
        if isinstance(value, dict) and value.get("cancel"):
            return {"stage": "stop", "outcome": "cancelled"}
        valid = (
            isinstance(value, dict)
            and value.get("approve") is True
            and value.get("operation") == s["operation"]
        )
        if not valid:
            h = Attempt(
                query=Query(**s["selected"]),
                operation=s["operation"],
                reason=s["reason"],
                status="declined",
            )
            return {
                "stage": "analyse",
                "history": s["history"] + [h.model_dump()],
                "limitations": s["limitations"]
                + (
                    ["Search stopped at your request."]
                    if isinstance(value, dict) and value.get("approve") is False
                    else ["The response did not match this search request."]
                ),
            }
        return {"approved": s["operation"], "stage": "fetch"}

    def fetch(s: State, config: RunnableConfig):
        q = Query(**s["selected"])
        operation = s["operation"]
        h = Attempt(
            query=q,
            operation=operation,
            reason=s["reason"],
            status="received",
            tool_call_id=s["tool_call_id"],
        )
        try:
            call = {
                "name": search_jobs.name,
                "type": "tool_call",
                "id": s["tool_call_id"],
                "args": q.model_dump(),
            }
            receipt = search_jobs.invoke(
                call,
                {
                    "configurable": {
                        "thread_id": config["configurable"]["thread_id"],
                        "as_of": s["as_of"],
                        "approved": s["approved"],
                    }
                },
            )
            page = receipt.artifact
        except ProviderError as exc:
            h.status = "provider_error"
            return {
                "stage": "analyse",
                "history": s["history"] + [h.model_dump()],
                "limitations": s["limitations"] + [str(exc)],
            }
        h.received = len(page.postings) + page.malformed
        h.malformed = page.malformed
        h.total = page.total
        h.posting_ids = [p.id for p in page.postings]
        current = {i: Posting(**v) for i, v in s["postings"].items()}
        posts, aliases = deduplicate(current, s["aliases"], page.postings)
        return {
            "postings": {i: p.model_dump(mode="json") for i, p in posts.items()},
            "aliases": aliases,
            "history": s["history"] + [h.model_dump()],
            "stage": "classify",
        }

    def classify_page(s: State, config: RunnableConfig, *, retry=False):
        r = HiringRequest(**s["request"])
        decisions = s["decisions"].copy()
        as_of = datetime.fromisoformat(s["as_of"])
        window = s["selected"]["days"]
        needs_context = []
        for i, raw in s["postings"].items():
            if cancelled(config["configurable"]["thread_id"]):
                break
            p = Posting(**raw)
            if retry and decisions[i]["status"] != "unanalysed":
                continue
            if (
                not retry
                and i in decisions
                and decisions[i]["reason"] != "Outside search date window"
            ):
                continue
            if (created := valid_date(p.created, as_of)) and created < as_of - timedelta(
                days=window
            ):
                d = Decision(status="irrelevant", reason="Outside search date window")
            else:
                d = classify(p, r)
                if (
                    d.reason == "Review occupational duties and seniority in context"
                    and p.description
                ):
                    needs_context.append(p)
            decisions[i] = d.model_dump()
        for offset in range(0, len(needs_context), 15):
            if cancelled(config["configurable"]["thread_id"]):
                break
            checked = contextual_decisions(model, r, needs_context[offset : offset + 15])
            decisions.update({i: d.model_dump() for i, d in checked.items()})
        return {"decisions": decisions}

    def reassess(s: State, config: RunnableConfig):
        return {**classify_page(s, config, retry=True), "outcome": "", "stage": "analyse"}

    def sufficient(s: State):
        history = [Attempt(**h) for h in s["history"]]
        latest = history[-1]
        count = sum(d["status"] == "confirmed" for d in s["decisions"].values())
        options = []
        expansions = s["expansions"]
        p = Plan(**s["plan"])
        if any(d["status"] == "unanalysed" for d in s["decisions"].values()):
            # Resolve the saved page before asking for more paid evidence.
            return {"stage": "analyse"}
        if count < p.target:
            if latest.query.page == 1 and latest.total > latest.query.size and latest.received:
                options.append(latest.query.model_copy(update={"page": 2}))
            else:
                options = [q for q in p.queries if q not in [a.query for a in history]]
                if expansions >= 2:
                    options = []
                if options:
                    expansions += 1
        options = [q for q in options if all(q != a.query for a in history)]
        if not options or attempts.remaining <= 0:
            limits = s["limitations"][:]
            if count < p.target:
                limits.append(
                    f"Found {count} of {p.target} target ads within the permitted queries and budget."
                )
            return {"stage": "analyse", "limitations": limits}
        return {
            "stage": "choose",
            "expansions": expansions,
            "options": [q.model_dump() for q in options],
            "reason": f"Only {count} of {p.target} target ads confirmed. "
            + (
                "Inspect the next page."
                if options[0].page == 2
                else "Try a permitted search expansion."
            ),
        }

    def dispatch_batches(s: State):
        work = []
        batch = []
        chars = 0
        for i, d in sorted(s["decisions"].items()):
            if d["status"] != "confirmed" or i in s["analyses"]:
                continue
            raw = dict(s["postings"][i])
            raw["description"] = raw["description"][:4000]
            length = len(str(raw))
            # Three batches for a typical page of 50 short snippets. Keep the character cap.
            if batch and (len(batch) >= 17 or chars + length > 20000):
                work.append(batch)
                batch, chars = [], 0
            batch.append(raw)
            chars += length
        if batch:
            work.append(batch)
        return [
            Send(
                "batch",
                {
                    "batch": b,
                    "occupation": s["request"]["occupation"],
                    "key": digest([x["id"] for x in b]),
                },
            )
            for b in work
        ] or ["prepare"]

    def batch_node(s: BatchWork, config: RunnableConfig):
        remaining = {p["id"]: Posting(**p) for p in s["batch"]}
        parsed = {}
        requested = list(remaining)
        attempts_made = 0
        issue = "invalid_or_missing_output"
        queue = [list(remaining.values())]
        while queue:
            chunk = queue.pop(0)
            if cancelled(config["configurable"]["thread_id"]):
                issue = "cancelled"
                break
            attempts_made += 1
            try:
                analyse = (
                    getattr(model, "repair", model.analyse) if attempts_made > 1 else model.analyse
                )
                result = analyse(chunk)
                items = result.items if hasattr(result, "model_dump") else result["items"]
                valid = []
                for raw in items:
                    try:
                        valid.append(Interpretation.model_validate(raw))
                    except ValueError:
                        continue
                counts = Counter(v.id for v in valid)
                requested_ids = {p.id for p in chunk}
                for item in valid:
                    if (
                        item.id not in remaining
                        or item.id not in requested_ids
                        or counts[item.id] != 1
                    ):
                        continue
                    p = remaining.pop(item.id)
                    item.mentions = skills(p, item.mentions, s["occupation"])
                    if item.salary_excerpt not in p.description:
                        item.salary_excerpt = ""
                    if (
                        item.employer_excerpt not in p.employer
                        and item.employer_excerpt not in p.description
                    ):
                        item.employer_excerpt = ""
                    parsed[item.id] = item.model_dump()
                if remaining and attempts_made == 1:
                    queue.append(list(remaining.values()))
            except ModelFailure as exc:
                if attempts_made == 1 and exc.repairable:
                    size = (len(chunk) + 1) // 2 if exc.category == "truncated" else len(chunk)
                    queue.extend(chunk[i : i + size] for i in range(0, len(chunk), size))
                elif not exc.repairable:
                    issue = "model_unavailable"
                    break
            except ProviderError:
                issue = "model_unavailable"
                break
            except (ValueError, KeyError, TypeError):
                if attempts_made == 1:
                    queue.append(list(remaining.values()))
        result = BatchResult(
            requested=requested,
            missing=sorted(remaining),
            attempts=attempts_made,
            issue=issue if remaining else "none",
        )
        return {"analyses": parsed, "batches": {s["key"]: result.model_dump()}}

    def finish(s: State, config: RunnableConfig):
        if cancelled(config["configurable"]["thread_id"]):
            return {"outcome": "cancelled", "report": None}
        if not any(d["status"] == "confirmed" for d in s["decisions"].values()):
            failed = any(h["status"] == "provider_error" for h in s["history"])
            return {
                "report": None,
                "outcome": "provider_failed"
                if failed
                else s.get("outcome")
                or (
                    "classification_failed"
                    if any(d["status"] == "unanalysed" for d in s["decisions"].values())
                    else "declined"
                    if s["history"] and s["history"][-1]["status"] == "declined"
                    else "insufficient_evidence"
                ),
            }
        limits = s["limitations"][:]
        if any(len(p["description"]) > 4000 for p in s["postings"].values()):
            limits.append("Model analysis used the first 4,000 description characters per posting.")
        brief = build_brief(
            original=s["original"],
            request=HiringRequest(**s["request"]),
            as_of=datetime.fromisoformat(s["as_of"]),
            exchanges=[Exchange(**x) for x in s["exchanges"]],
            history=[Attempt(**x) for x in s["history"]],
            postings={i: Posting(**p) for i, p in s["postings"].items()},
            decisions={i: Decision(**d) for i, d in s["decisions"].items()},
            aliases=s["aliases"],
            analyses={i: Interpretation(**v) for i, v in s["analyses"].items()},
            failures={
                i: b["issue"]
                for b in s["batches"].values()
                for i in b["missing"]
                if i not in s["analyses"]
            },
            limitations=limits,
            model=model,
        )
        return {
            "report": brief.model_dump(mode="json"),
            "outcome": "limited" if brief.limitations else "completed",
        }

    g = StateGraph(State)
    for name, fn in [
        ("interpret", intake),
        ("clarify", ask),
        ("plan", plan),
        ("review", review),
        ("choose", choose),
        ("approve", approve),
        ("fetch", fetch),
        ("classify", classify_page),
        ("reassess", reassess),
        ("sufficient", sufficient),
        ("analyse", lambda _: {}),
        ("batch", batch_node),
        ("prepare", lambda _: {"stage": "finish"}),
        ("finish", finish),
    ]:
        g.add_node(name, fn)
    g.add_edge(START, "interpret")

    def route(s: State, config: RunnableConfig):
        if cancelled(config["configurable"]["thread_id"]):
            return "cancel"
        return s["stage"]

    g.add_node("cancel", lambda _: {"outcome": "cancelled", "report": None})
    g.add_edge("cancel", END)
    for name, targets in {
        "interpret": ["clarify", "plan"],
        "clarify": ["interpret"],
        "plan": ["review", "choose"],
        "review": ["choose"],
        "choose": ["approve", "analyse"],
        "approve": ["fetch", "analyse"],
        "fetch": ["classify", "analyse"],
        "sufficient": ["choose", "analyse", "reassess"],
    }.items():
        g.add_conditional_edges(
            name, route, {**{t: t for t in targets}, "stop": END, "cancel": "cancel"}
        )
    g.add_edge("classify", "sufficient")
    g.add_edge("reassess", "analyse")
    g.add_conditional_edges("analyse", dispatch_batches, ["batch", "prepare"])
    g.add_edge("batch", "prepare")
    g.add_edge("prepare", "finish")
    g.add_edge("finish", END)
    graph = g.compile(checkpointer=checkpointer if checkpointer is not None else InMemorySaver())
    return graph.with_config({"max_concurrency": 2, "recursion_limit": 90})


def recover_analysis(graph, config: RunnableConfig):
    """Re-enter the analysis branch on a finished thread without retrieving advertisements."""
    snap = graph.get_state(config)
    if (
        snap.next
        or snap.values.get("outcome")
        not in {
            "limited",
            "classification_failed",
            "provider_failed",
            "model_failed",
            "budget_exhausted",
        }
        or not any(
            d["status"] == "unanalysed"
            or (d["status"] == "confirmed" and i not in snap.values["analyses"])
            for i, d in snap.values["decisions"].items()
        )
    ):
        raise ValueError("No eligible failed analysis on this completed thread")
    graph.update_state(config, {"stage": "reassess"}, as_node="sufficient")
    return graph.invoke(None, config, durability="sync")
