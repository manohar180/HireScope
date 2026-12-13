"""Fixed synthetic labels independent of the demo generator. No model accuracy claim."""

from decimal import Decimal

import pytest
from langgraph.types import Command

from hirescope.domain import MarketBrief, Page, Posting
from hirescope.models import OfflineModel
from hirescope.offline import AS_OF, FixtureJobs
from hirescope.pay import format_pay, observations
from hirescope.providers import Attempts
from hirescope.workflow import create_graph, initial

# Each pool contains distinct text, one duplicate, a near miss and a geographic mismatch.
POOLS = [
    (
        "Senior Software Engineer in Bengaluru",
        "in",
        "Bangalore",
        [
            (
                "Sr. Software Developer",
                "Build Python services using Postgres and PostgreSQL.",
                {"Python", "PostgreSQL"},
            ),
            (
                "Senior Software Engineer - Backend",
                "Maintain REST APIs on AWS. No Java required.",
                {"REST APIs", "AWS"},
            ),
            ("Senior Software Engineer", "", set()),
            ("Junior Software Engineer", "Build Python services.", None),
            ("Senior Software Test Engineer", "Write integration tests.", None),
        ],
    ),
    (
        "Data Analyst in Bangalore",
        "in",
        "Bengaluru Urban",
        [
            (
                "Data Analyst",
                "Use SQL and MS Excel for reconciliation.",
                {"SQL", "Excel", "Reconciliation"},
            ),
            (
                "Data Analyst – Bengaluru",
                "Design Tableau dashboards with PowerBI.",
                {"Tableau", "Power BI"},
            ),
            ("Business Analyst", "Work with the data analyst team.", None),
            ("Data Engineer", "Maintain warehouse systems with SQL.", None),
        ],
    ),
    (
        "Registered Nurse in Toronto",
        "ca",
        "Toronto, Ontario",
        [
            ("RN", "Provide triage and patient assessment.", {"Triage", "Patient assessment"}),
            ("Registered Nurse (RN)", "Infection control is essential.", {"Infection Control"}),
            ("Registered Nurse - ICU", "", set()),
            ("Registered Practical Nurse", "Support the registered nurse.", None),
            ("Registered Nurse Manager", "Manage a care unit.", None),
        ],
    ),
    (
        "Mechanical Engineer in Houston",
        "us",
        "Houston, TX",
        [
            ("Mech. Engineer", "SolidWorks and GD&T required.", {"SolidWorks", "GD&T"}),
            ("Mechanical Engineer", "Create AutoCAD assembly drawings.", {"AutoCAD"}),
            ("Civil Engineer", "Build bridges.", None),
            ("Mechanical Engineer Recruiter", "Find design talent.", None),
        ],
    ),
    (
        "Organ Builder in London",
        "gb",
        "London",
        [
            ("Organ Builder", "Restore windchests. Teamwork essential.", {"Teamwork"}),
            ("Organ Builder Assistant", "Assist the organ builder.", None),
            ("Sales Manager", "Manage instrument sales.", None),
        ],
    ),
]


@pytest.mark.parametrize("request_text,country,location,rows", POOLS)
def test_frozen_pool(request_text, country, location, rows):
    posts = [
        Posting(
            id=str(i),
            provider="synthetic",
            country=country,
            location=location,
            title=title,
            description=snippet,
            employer=f"Studio {i}",
            created=AS_OF.isoformat(),
        )
        for i, (title, snippet, _) in enumerate(rows)
    ]
    posts += [posts[0], posts[0].model_copy(update={"id": "outside", "location": "Elsewhere"})]
    jobs = FixtureJobs({}, Page(postings=posts, total=len(posts)))
    graph = create_graph(OfflineModel(), jobs, Attempts(1))
    config = {"configurable": {"thread_id": country}}
    pause = graph.invoke(initial(request_text, AS_OF), config)["__interrupt__"][0]
    state = graph.invoke(
        Command(resume={pause.id: {"approve": True, "operation": pause.value["operation"]}}), config
    )
    b = MarketBrief.model_validate(state["report"])
    labels = {str(i): expected for i, (_, _, expected) in enumerate(rows) if expected is not None}
    assert set(b.demand.ids) == labels.keys()
    assert b.coverage.duplicates == 1 and b.coverage.unique == len(rows) + 1
    assert b.named_employers == b.recent.count == len(labels)
    assert b.compensation.disclosure.count == 0
    for pid, expected in labels.items():
        assert {s.label for s in b.skills if pid in s.ids} == expected
        assert all(m.excerpt in getattr(b.postings[pid], m.field) for m in b.analyses[pid].mentions)


@pytest.mark.parametrize(
    "phrase,code,unit,low,high",
    [
        ("Salary 15–24LPA", "INR", "annual", 1500000, 2400000),
        ("Rs. 75,000 a month", "INR", "monthly", 75000, 75000),
        ("Base pay 12 lakh", "INR", "unknown", 1200000, 1200000),
        ("US$41.75 an hour", "USD", "hourly", 41.75, 41.75),
        ("CAD $42.25 an hour", "CAD", "hourly", 42.25, 42.25),
        ("£42,000 a year", "GBP", "annual", 42000, 42000),
        ("C$35–C$55 per hr", "CAD", "hourly", 35, 55),
        ("Salary $95,000 CAD annually", "CAD", "annual", 95000, 95000),
        ("AUD 84k per year", "AUD", "annual", 84000, 84000),
        ("A$42 per hour", "AUD", "hourly", 42, 42),
        ("NZ$6,000 monthly", "NZD", "monthly", 6000, 6000),
        ("5000 EUR/month", "EUR", "monthly", 5000, 5000),
        ("$90k annually", "", "annual", 90000, 90000),
    ],
)
def test_explicit_units(phrase, code, unit, low, high):
    p = Posting(id="fixture", provider="adzuna", country="in", title="Example", description=phrase)
    (row,) = observations(p)
    assert (row.currency, row.period, row.low, row.high) == (code, unit, low, high)
    assert row.status == "advertised"


def test_hourly_precision():
    assert format_pay(Decimal("27.75"), "CAD", "hourly") == "CAD 27.75"
