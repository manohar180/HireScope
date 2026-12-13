"""Shared contracts for requests, source evidence and the recruiter-facing brief."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1, max_length=300)]
Country = Literal["in", "us", "ca", "gb"]
Status = Literal["confirmed", "uncertain", "irrelevant", "unanalysed"]
Kind = Literal[
    "technical",
    "tool",
    "professional",
    "interpersonal",
    "qualification",
    "certification",
    "experience",
    "responsibility",
]
Period = Literal["annual", "monthly", "hourly", "unknown"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class HiringRequest(Record):
    occupation: str = ""
    seniority: str = ""
    location: str = ""
    country: str = ""
    required_skills: list[str] = []
    constraints: list[str] = []
    employment: str = ""
    contract: str = ""
    arrangement: str = ""
    currency: str = ""
    days: int = Field(default=30, ge=1, le=365)
    explicit_window: bool = False
    statewide: bool = False


class Question(Record):
    field: Literal["occupation", "location", "scope", "constraint"]
    prompt: Text


class Exchange(Record):
    question: Question
    answer: str = Field(max_length=1000)


class Query(Record):
    title: Text
    location: Text
    country: Country
    days: int = Field(ge=1, le=365)
    page: int = Field(ge=1, le=2)
    size: int = Field(ge=1, le=50)


class Plan(Record):
    queries: list[Query] = Field(min_length=1, max_length=3)
    target: int = Field(ge=1, le=300)


class Posting(Record):
    id: Text
    provider: Literal["synthetic", "adzuna"]
    title: Text
    location: str = ""
    areas: list[str] = []
    country: str = ""
    employer: str = ""
    description: str = ""
    url: str = ""
    created: str = ""
    employment: str = ""
    contract: str = ""
    arrangement: str = ""
    salary_min: Decimal | None = None
    salary_max: Decimal | None = None
    predicted: bool | None = None
    currency: str = ""
    period: Period = "unknown"


class Page(Record):
    postings: list[Posting]
    total: int = Field(ge=0)
    malformed: int = Field(default=0, ge=0)


class Attempt(Record):
    tool_call_id: str = ""
    query: Query
    operation: str
    reason: str
    received: int = 0
    malformed: int = 0
    total: int | None = None
    status: str
    posting_ids: list[str] = []


class Decision(Record):
    status: Status
    reason: Text


class Mention(Record):
    name: Text
    kind: Kind
    field: Literal["title", "description"]
    excerpt: Text
    demand: Literal["required", "preferred", "mentioned", "title-only"] = "mentioned"


class Interpretation(Record):
    id: Text
    mentions: list[Mention] = []
    salary_excerpt: str = Field(default="", max_length=300)
    employer_excerpt: str = Field(default="", max_length=300)


class Batch(Record):
    items: list[Interpretation]


class BatchResult(Record):
    requested: list[str]
    missing: list[str]
    attempts: int
    issue: Literal["none", "invalid_or_missing_output", "model_unavailable", "cancelled"]


class Pay(Record):
    display: str = ""
    posting_id: Text
    raw: str
    status: Literal["advertised", "predicted", "unverified", "invalid", "excluded", "conflict"]
    low: Decimal | None = None
    high: Decimal | None = None
    currency: str = ""
    period: Period = "unknown"
    basis: str = ""
    source: Literal["description", "structured"]
    reason: str = ""


class Confidence(Record):
    tag: Literal["Low", "Medium", "High"]
    reason: str


class Finding(Record):
    label: Text
    ids: list[str]
    count: int = Field(ge=0)
    denominator: int = Field(ge=0)
    percent: float | None
    confidence: Confidence

    @model_validator(mode="after")
    def reconcile(self) -> Self:
        expected = round(100 * self.count / self.denominator, 2) if self.denominator else None
        if (
            len(set(self.ids)) != len(self.ids)
            or self.count != len(self.ids)
            or self.count > self.denominator
            or self.percent != expected
        ):
            raise ValueError("Finding counts or percentage do not reconcile")
        return self


class Skill(Finding):
    kind: Kind
    examples: dict[str, Mention]
    independent_employers: int
    title_only_count: int


class Coverage(Record):
    retrieved: int
    malformed: int
    duplicates: int
    unique: int
    confirmed: int
    uncertain: int
    irrelevant: int
    unanalysed: int
    skill_assessed: int
    source_checked: int = 0

    @model_validator(mode="after")
    def reconcile(self) -> Self:
        if any(v < 0 for v in self.model_dump().values()) or (
            self.unique != self.confirmed + self.uncertain + self.irrelevant + self.unanalysed
            or self.retrieved != self.malformed + self.duplicates + self.unique
            or self.skill_assessed > self.confirmed
            or self.source_checked not in (0, self.confirmed)
        ):
            raise ValueError("Research counts do not reconcile")
        return self


class Distribution(Record):
    mean: Decimal | None
    median: Decimal | None
    p25: Decimal | None
    p75: Decimal | None

    @classmethod
    def from_midpoints(cls, midpoints: dict[str, Decimal]) -> "Distribution":
        values = sorted(midpoints.values())

        def percentile(fraction: str) -> Decimal:
            index = (len(values) - 1) * Decimal(fraction)
            lower = int(index)
            return values[lower] + (values[min(lower + 1, len(values) - 1)] - values[lower]) * (
                index - lower
            )

        return cls(
            mean=sum(values) / len(values) if len(values) >= 3 else None,
            median=percentile("0.5") if len(values) >= 3 else None,
            p25=percentile("0.25") if len(values) >= 5 else None,
            p75=percentile("0.75") if len(values) >= 5 else None,
        )


class Compensation(Distribution):
    explanation: str = ""
    disclosure: Finding
    comparable: Finding
    observations: list[Pay]
    midpoints: dict[str, Decimal]
    currency: str
    period: Period
    basis: str
    minimum: Decimal | None
    maximum: Decimal | None
    unknown_period_ids: list[str]
    outlier_ids: list[str]

    @model_validator(mode="after")
    def check_cohort(self) -> Self:
        advertised = [r for r in self.observations if r.status == "advertised"]
        if set(self.disclosure.ids) != {r.posting_id for r in advertised}:
            raise ValueError("Disclosure requires an advertised salary observation")
        rows = [
            r
            for r in advertised
            if r.posting_id in self.midpoints
            and (r.currency, r.period, r.basis) == (self.currency, self.period, self.basis)
            and r.low is not None
            and r.high is not None
        ]
        if (
            self.midpoints != {r.posting_id: (r.low + r.high) / 2 for r in rows}
            or set(self.midpoints) != set(self.comparable.ids)
            or self.minimum != min((r.low for r in rows), default=None)
            or self.maximum != max((r.high for r in rows), default=None)
        ):
            raise ValueError("Comparable salary figures disagree with their source amounts")
        expected = Distribution.from_midpoints(self.midpoints)
        if any(getattr(self, k) != v for k, v in expected):
            raise ValueError("Salary summary disagrees with posting midpoints")
        return self


class Outlook(Record):
    category: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str
    confidence: Confidence
    provisional: bool


class Advice(Record):
    value: str
    ids: list[str]
    confidence: Confidence


class Recommendations(Record):
    title: Advice
    salary_band: Advice
    skills: list[Advice]
    next_steps: list[str]


class MarketBrief(Record):
    schema_version: Literal["1", "2"] = "1"
    provenance: Literal["synthetic", "adzuna"]
    original: str
    request: HiringRequest
    as_of: AwareDatetime
    window_start: AwareDatetime
    summary: list[str] = Field(min_length=2, max_length=3)
    exchanges: list[Exchange]
    history: list[Attempt]
    assumptions: list[str]
    limitations: list[str]
    coverage: Coverage
    demand: Finding
    recent: Finding
    known_date_ids: list[str]
    employers: list[Finding]
    named_employers: int
    employer_concentration_pct: float | None
    compensation: Compensation
    skills: list[Skill]
    recommendations: Recommendations
    outlook: Outlook
    market_confidence: Confidence
    postings: dict[str, Posting]
    decisions: dict[str, Decision]
    analyses: dict[str, Interpretation]
    analysis_failures: dict[str, str]
    aliases: dict[str, str]

    @model_validator(mode="after")
    def resolve_references(self) -> Self:
        confirmed = {i for i, d in self.decisions.items() if d.status == "confirmed"}
        if (
            set(self.decisions) != set(self.postings)
            or set(self.demand.ids) != confirmed
            or any(k != p.id for k, p in self.postings.items())
            or self.coverage.unique != len(self.postings)
            or self.coverage.confirmed != len(confirmed)
            or self.named_employers != len(self.employers)
            or self.coverage.skill_assessed != len(self.analyses)
            or not self.analyses.keys() <= confirmed
            or self.analysis_failures.keys() != confirmed - self.analyses.keys()
        ):
            raise ValueError("Population disagrees with posting evidence")
        comp = self.compensation
        if (
            self.recent.denominator != len(self.known_date_ids)
            or not set(self.recent.ids) <= set(self.known_date_ids)
            or any(
                f.denominator != len(confirmed)
                for f in [*self.employers, comp.disclosure, comp.comparable]
            )
            or self.demand.denominator != len(self.postings)
            or any(
                s.denominator != (self.coverage.source_checked or len(self.analyses))
                for s in self.skills
            )
            or any(i != a.id for i, a in self.analyses.items())
            or not set(self.aliases.values()) <= self.postings.keys()
        ):
            raise ValueError("Evidence denominators or identifiers disagree with the population")
        findings = [
            self.demand,
            self.recent,
            *self.employers,
            comp.disclosure,
            comp.comparable,
            *self.skills,
        ]
        advice = self.recommendations
        refs = [
            *self.known_date_ids,
            *comp.unknown_period_ids,
            *comp.outlier_ids,
            *(p.posting_id for p in comp.observations),
            *advice.title.ids,
            *advice.salary_band.ids,
            *(i for a in advice.skills for i in a.ids),
            *(i for f in findings for i in f.ids),
        ]
        if not set(refs) <= confirmed or set(comp.midpoints) != set(comp.comparable.ids):
            raise ValueError("Finding references unavailable evidence")
        for skill in self.skills:
            if set(skill.ids) != set(skill.examples) or not set(skill.ids) <= (
                confirmed if self.coverage.source_checked else self.analyses.keys()
            ):
                raise ValueError("Skill references missing analysis")
            for i, m in skill.examples.items():
                if m.excerpt not in getattr(self.postings[i], m.field):
                    raise ValueError("Skill excerpt missing from source")
        return self


def valid_date(value: str, as_of: datetime) -> datetime | None:
    try:
        date = datetime.fromisoformat(value)
        return date if date.tzinfo is not None and date <= as_of else None
    except (ValueError, OverflowError):
        return None
