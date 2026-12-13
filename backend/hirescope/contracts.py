"""Public request and status models. Graph internals stay server-side."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from .domain import HiringRequest, Plan, Query, Question, Record


class Preferences(Record):
    currency: Literal["", "USD", "CAD", "GBP", "INR", "EUR"] = ""
    review: bool = False


class Token(Record):
    token: str


class Error(Record):
    code: str
    message: str
    retryable: bool = False


class Start(Record):
    case: Literal[
        "software",
        "analyst",
        "ambiguous",
        "mechanical",
        "nurse",
        "driver",
        "niche",
        "empty",
        "large",
        "deployed",
        "recovery",
        "live",
    ] = "software"
    original: str | None = Field(None, min_length=1, max_length=2000)
    target: int | None = Field(None, ge=1, le=300)
    review: bool | None = None
    gemini_calls: int = Field(0, ge=0, le=50)


class Revision(Record):
    revision: int = Field(ge=1)


class Retry(Revision):
    gemini_calls: int = Field(0, ge=0, le=50)


class Clarification(Record):
    kind: Literal["clarify"]
    answers: dict[str, Annotated[str, Field(max_length=1000)]] = Field(min_length=1, max_length=3)


class Approval(Record):
    kind: Literal["provider"]
    approve: bool = Field(strict=True)


class PlanAnswer(Record):
    kind: Literal["plan"]
    approve: bool = Field(strict=True)
    target: int | None = Field(None, ge=1, le=300)
    variants: list[int] | None = Field(None, min_length=1, max_length=3)


class Resume(Revision):
    interrupt_id: str = Field(min_length=1, max_length=128)
    answer: Clarification | Approval | PlanAnswer = Field(discriminator="kind")


class QuestionsPending(Record):
    interrupt_id: str
    kind: Literal["clarify"]
    original: str
    questions: list[Question]


class PlanPending(Record):
    interrupt_id: str
    kind: Literal["plan"]
    plan: Plan
    editable: list[str]


class ProviderPending(Record):
    interrupt_id: str
    kind: Literal["provider"]
    provider: str
    requests: int
    query: Query
    reason: str
    benefit: str
    remaining: int


class Status(Record):
    id: UUID
    revision: int
    status: Literal[
        "queued", "processing", "waiting", "completed", "limited", "cancelled", "failed"
    ]
    stage: str
    message: str
    original: str
    synthetic: bool
    request: HiringRequest | None
    pending: QuestionsPending | PlanPending | ProviderPending | None
    actions: list[Literal["resume", "cancel", "retry-analysis", "report"]]
    retrieved: int
    confirmed: int
    analysed: int
    outcome: str | None
    issue: Error | None
    created_at: datetime
    updated_at: datetime


MESSAGES = {
    "queued": "Research queued.",
    "interpret": "Interpreting your request.",
    "clarify": "Answer the outstanding questions.",
    "plan": "Review the search plan.",
    "choose": "Selecting a search query.",
    "provider": "Approve or decline this single request.",
    "approve": "Preparing the request for approval.",
    "fetch": "Retrieving advertisements.",
    "classify": "Checking relevance.",
    "analyse": "Analysing matching advertisements.",
    "reassess": "Rechecking saved advertisements.",
    "finish": "Preparing the market brief.",
    "review": "Preparing the search plan.",
    "completed": "Your brief is ready.",
    "limited": "Your brief includes evidence limitations.",
    "cancelled": "Research cancelled.",
    "failed": "Research stopped. Check the request and try again.",
    "insufficient_evidence": "No relevant ads were confirmed. Try a different scope.",
    "declined": "Search stopped with no confirmed matches. Try another role or location.",
    "budget_exhausted": "The authorised request allowance is exhausted. Check remaining allowances before starting again.",
    "model_failed": "Search selection failed. Check the model configuration and approved call limit.",
    "provider_failed": "The jobs provider could not complete the request. Check its availability before a new search.",
    "provider_rejected": "Adzuna rejected the search. Check the location, title and search period before trying again.",
    "provider_auth": "Adzuna denied access. Check backend credentials and account permissions before a new search.",
    "provider_rate": "Adzuna rate limit reached. Wait for the provider limit to reset before another search.",
    "classification_failed": "Classification failed. Retry analysis using the saved ads.",
    "unresolved": "Essential hiring details remain unclear. Start with a specific role and location.",
    "unsupported_location": "Specify a location in India, Canada, the UK or the US.",
    "intake_failed": "Check the request and model availability.",
    "partial_analysis": "Some analysis is unfinished. Retry using saved ads.",
    "uncertain": "Request delivery is uncertain. The reserved attempt remains counted.",
}


def status_view(row):
    progress = row["progress"]
    pending = dict(row["pending"]) if row["pending"] else None
    if pending:
        pending.pop("operation", None)
    status = row["status"]
    outcome = row["outcome"]
    actions = []
    if pending:
        actions.append("resume")
    if status in ("processing", "queued", "waiting"):
        actions.append("cancel")
    if outcome in ("completed", "limited"):
        actions.append("report")
    if row["can_retry"]:
        actions.append("retry-analysis")
    code = "partial_analysis" if row["can_retry"] else outcome
    message = MESSAGES.get(code, MESSAGES.get(row["stage"], "Processing research."))
    issue = (
        Error(code=code, message=message, retryable=row["can_retry"])
        if code and code not in ("completed", "limited")
        else None
    )
    return Status(
        id=row["id"],
        revision=row["revision"],
        status=status,
        stage=row["stage"],
        message=message,
        original=row["input"]["original"],
        synthetic=row["input"]["case"] != "live",
        request=progress.get("request"),
        actions=actions,
        pending=pending,
        outcome=outcome,
        issue=issue,
        retrieved=progress.get("retrieved", 0),
        confirmed=progress.get("confirmed", 0),
        analysed=progress.get("analysed", 0),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
