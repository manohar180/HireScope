from datetime import timedelta
from decimal import Decimal

import pytest

from hirescope.domain import Exchange, HiringRequest, Posting, Question, valid_date
from hirescope.matching import classify, grounded_request, interpret, questions, skills
from hirescope.models import OfflineModel, contextual_decisions
from hirescope.offline import AS_OF
from hirescope.pay import format_pay, observations
from hirescope.report import confidence


def post(**changes):
    return Posting(
        **(
            dict(
                id="synthetic:x",
                provider="synthetic",
                title="Senior Software Engineer",
                location="Bangalore",
                country="in",
                currency="USD",
            )
            | changes
        )
    )


@pytest.mark.parametrize(
    "text,lo,hi,currency,period",
    [
        ("₹12–18 LPA", 1200000, 1800000, "INR", "annual"),
        ("₹12 to 18 lakhs per annum", 1200000, 1800000, "INR", "annual"),
        ("INR 15–25 lakhs annually", 1500000, 2500000, "INR", "annual"),
        ("₹18,00,000–₹25,00,000 per year", 1800000, 2500000, "INR", "annual"),
        ("Annual salary: ₹20,00,000", 2000000, 2000000, "INR", "annual"),
        ("Monthly salary: ₹1,50,000", 150000, 150000, "INR", "monthly"),
        ("₹18 lakh p.a.", 1800000, 1800000, "INR", "annual"),
        ("$80k–$120k per year", 80000, 120000, "USD", "annual"),
        ("$80k–$100,000 per year", 80000, 100000, "USD", "annual"),
        ("$80,000–$100k per year", 80000, 100000, "USD", "annual"),
        ("$80–100k annually", 80000, 100000, "USD", "annual"),
        ("Annual base salary: $100,000", 100000, 100000, "USD", "annual"),
        ("$40–$60/hour", 40, 60, "USD", "hourly"),
        ("£50,000 per annum", 50000, 50000, "GBP", "annual"),
        ("€60,000–€80,000 annually", 60000, 80000, "EUR", "annual"),
        ("Salary: INR 50000", 50000, 50000, "INR", "unknown"),
        ("Salary: up to £70,000 per annum", None, 70000, "GBP", "annual"),
    ],
)
def test_text_salary(text, lo, hi, currency, period):
    rows = observations(post(description=text))
    assert len(rows) == 1
    r = rows[0]
    assert (r.low, r.high, r.currency, r.period, r.status) == (
        lo,
        hi,
        currency,
        period,
        "advertised",
    )
    assert r.raw == text


@pytest.mark.parametrize(
    "text",
    [
        "Annual project budget: $300,000",
        "Annual bonus: $5,000",
        "Equity: $20,000 per year",
        "Revenue: $10,000 annually",
        "Work with 200 people and 7 other teams.",
        "Salary: $100k–$80k per year",
        "Salary: $0 per year",
    ],
)
def test_reject_non_salary(text):
    assert not any(r.status == "advertised" for r in observations(post(description=text)))


def test_structured_period_and_currency():
    p = post(
        currency="",
        salary_min=10,
        salary_max=20,
        predicted=False,
        description="Base salary: $80k annually",
    )
    a, b = observations(p)
    assert a.currency == "" and b.period == "unknown"
    assert observations(p.model_copy(update={"predicted": True}))[1].status == "predicted"
    assert format_pay(Decimal(1800000), "INR", "annual") == "₹18,00,000 (18 LPA)"


@pytest.mark.parametrize(
    "name,status",
    [
        ("Sr. Software Engineer", "confirmed"),
        ("Software Engineer, Senior", "confirmed"),
        ("Senior Software Developer", "confirmed"),
        ("Sr. Software Developer (Python / AWS)", "confirmed"),
        ("Senior Software Engineer - PostgreSQL", "confirmed"),
        ("Junior Software Developer (Python / AWS)", "irrelevant"),
        ("Senior Software Engineer - Python Recruiter", "irrelevant"),
        ("Senior Software Engineer - Backend", "confirmed"),
        ("Software Engineer III", "uncertain"),
        ("Engineering Manager", "irrelevant"),
        ("Software Test Engineer", "irrelevant"),
        ("Machine Learning Engineer", "irrelevant"),
        ("Platform Engineer", "uncertain"),
        ("Software Engineer Recruiter", "irrelevant"),
        ("Junior Software Engineer", "irrelevant"),
        ("Business Analyst", "irrelevant"),
    ],
)
def test_labelled_occupations(name, status):
    r = interpret("Senior Software Engineer in Bengaluru", [])
    p = post(
        title=name,
        description="Build services. Work with senior software engineers."
        if "Backend" in name
        else "Our company builds products.",
    )
    decision = classify(p, r)
    if decision.reason == "Review occupational duties and seniority in context":
        decision = contextual_decisions(OfflineModel(), r, [p])[p.id]
    assert decision.status == status


@pytest.mark.parametrize(
    "text,expected",
    [
        ("junior software developer bangalore", ("", "", "")),
        ("Full-time permanent junior developer on site", ("full_time", "permanent", "on-site")),
        ("part time remote contract developer", ("part_time", "contract", "remote")),
        ("junior software developer, remote preferred", ("", "", "")),
        ("junior software developer, not permanent", ("", "", "")),
    ],
)
def test_work_filters_require_user_evidence(text, expected):
    proposed = HiringRequest(
        occupation="Software Developer",
        seniority="junior",
        employment="full_time",
        contract="permanent",
        arrangement="on-site",
        constraints=["full-time", "on-site", "permanent", "2 years"],
        required_skills=["Python"],
    )
    checked = grounded_request(proposed, text, [])
    assert (checked.employment, checked.contract, checked.arrangement) == expected
    assert (
        checked.constraints == ["2 years"]
        and checked.required_skills == ["Python"]
        and checked.seniority == "junior"
    )
    clarification = Exchange(
        question=Question(field="constraint", prompt="Which arrangement?"), answer="Hybrid"
    )
    assert grounded_request(proposed, text, [clarification]).arrangement == "hybrid"


def test_relevance_constraints():
    r = interpret("Senior Software Engineer with Python and AWS in Bengaluru", [])
    p = post(description="Python developer. AWS is not required.")
    assert r.required_skills == ["Python", "AWS"]
    assert classify(p, r).status == "uncertain"
    assert (
        classify(p.model_copy(update={"description": "Use Python and AWS."}), r).status
        == "confirmed"
    )
    assert classify(p.model_copy(update={"location": "Mumbai"}), r).status == "irrelevant"


def test_intake_and_geography():
    r = interpret("Data Analyst in Bangalore, hybrid, 3 years experience, last 10 days, INR", [])
    assert (
        r.occupation,
        r.location,
        r.country,
        r.arrangement,
        r.days,
        r.constraints,
        r.currency,
    ) == ("Data Analyst", "Bengaluru", "in", "hybrid", 10, ["3 years experience"], "INR")
    assert not questions(r)
    assert not questions(interpret("Registered Nurse in Toronto", []))
    assert {q.field for q in questions(interpret("Developer", []))} == {"occupation", "location"}
    assert {q.field for q in questions(interpret("Engineer in Texas", []))} == {
        "occupation",
        "scope",
    }


def test_skill_spans_and_context():
    p = post(
        title="Python Developer",
        description="JS and JavaScript, NodeJS, K8s, Amazon Web Services and Postgres. "
        "No Java or Docker required. Go to markets. We excel at analysis. Use NoSQL. "
        "Teamwork and financial modelling are required.",
    )
    proposed = OfflineModel().analyse([p]).items[0].mentions
    found = {m.name: m for m in skills(p, proposed)}
    assert set(found) == {
        "Python",
        "JavaScript",
        "Node.js",
        "Kubernetes",
        "AWS",
        "PostgreSQL",
        "Teamwork",
        "Financial Modelling",
    }
    assert found["Python"].field == "title" and found["Teamwork"].kind == "interpersonal"
    assert all(m.excerpt in getattr(p, m.field) for m in found.values())


@pytest.mark.parametrize(
    "size,total,employers,tag",
    [(1, 1, 1, "Low"), (5, 8, 2, "Medium"), (20, 25, 4, "High"), (20, 50, 4, "Low")],
)
def test_confidence(size, total, employers, tag):
    assert confidence(size, total, employers).tag == tag


def test_date_edges():
    assert valid_date("unknown", AS_OF) is None
    assert valid_date("2026-12-01", AS_OF) is None
    assert valid_date((AS_OF + timedelta(seconds=1)).isoformat(), AS_OF) is None
    assert valid_date("2026-12-10T17:30:00+05:30", AS_OF) == AS_OF


def test_negation_and_qualification_do_not_pollute_skill_counts():
    p = post(
        description="Use Microsoft Excel in reports. No SQL required. Bachelor's degree required."
    )
    assert [(m.name, m.kind) for m in skills(p, OfflineModel().analyse([p]).items[0].mentions)] == [
        ("Bachelor's Degree", "qualification"),
        ("Excel", "tool"),
    ]


def test_benefits_and_percentages_are_not_pay():
    assert (
        observations(post(description="Salary review after 6 months. Pay includes a 10% bonus."))
        == []
    )
