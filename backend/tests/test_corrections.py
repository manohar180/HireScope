"""Synthetic regression cases modelled on the reported shapes, not live records."""

from collections import Counter
from datetime import timedelta

import pytest
from langchain_core.messages import AIMessage
from langgraph.types import Command

from hirescope.domain import Batch, Interpretation, MarketBrief, Mention, Page, Posting
from hirescope.matching import skills
from hirescope.models import OfflineModel
from hirescope.offline import AS_OF, FixtureJobs
from hirescope.providers import Attempts, ProviderError, normalise
from hirescope.report import current_brief, markdown
from hirescope.workflow import create_graph, initial


def proposal(name, field="description"):
    return Mention(name=name, kind="professional", field=field, excerpt=name)


@pytest.mark.parametrize(
    "role,competency",
    [
        ("Software Engineer", "Software Engineering"),
        ("Registered Nurse", "Patient Care"),
        ("Mechanical Engineer", "Thermal Modelling"),
        ("Finance Manager", "Financial Planning"),
        ("Sales Representative", "Negotiation"),
        ("Operations Coordinator", "Inventory Control"),
        ("Pipe Organ Voicer", "Flue Voicing"),
        ("Data Analyst", "Data Analysis"),
    ],
)
def test_occupation_is_not_a_competency(role, competency):
    junk = [
        "Northwind",
        "Bengaluru",
        "Bachelor's degree",
        "3 years experience",
        "Manage daily reports",
        "Join our team",
        "Apply now",
        "The team prepares reports.",
    ]
    p = Posting(
        id="ad",
        provider="synthetic",
        title="Sr. " + role + " - C++ / C#",
        employer="Northwind Ltd",
        location="Bangalore, India",
        description="; ".join([competency, *junk]),
    )
    rows = skills(
        p,
        [
            proposal(role, "title"),
            proposal("Sr. " + role, "title"),
            proposal(competency),
            *(proposal(x) for x in junk),
            proposal("Invented"),
        ],
        role,
    )
    assert {m.name for m in rows} == {competency, "C++", "C#"}
    assert all(m.demand == "title-only" for m in rows if m.field == "title")


def observed_ads():
    titles = (
        ["Data Analyst"] * 10
        + ["Senior Data Analyst"] * 6
        + ["Sr. Data Analyst"] * 2
        + ["(Senior) Data Analyst"]
        + ["Data Analyst"] * 22
    )
    # Four reported examples and a fifth synthetic disclosure.
    ranges = [
        (700000, 1500000),
        (600000, 600000),
        (1200000, 2000000),
        (1900000, 2000000),
        (800000, 1000000),
    ]
    ads = []
    for i, title in enumerate(titles):
        description = [
            "Business Intelligence with SQL and PowerBI",
            "SQL and Power BI for Business Intelligence",
            "SQL for Business Intelligence and data analytics",
            "Business Intelligence and SQL",
            "Python for data analytics",
            "Python and data analytics",
            "AI",
        ]
        p = normalise(
            {
                "id": str(i),
                "title": title,
                "location": {"display_name": "Bangalore"},
                "company": {"display_name": f"Firm {i % 35}"},
                "description": description[i] if i < 7 else "Prepare reports.",
                "created": (AS_OF - timedelta(days=2 if i < 14 else 18)).isoformat()
                if i < 39
                else "",
                **(
                    {
                        "salary_min": ranges[i][0],
                        "salary_max": ranges[i][1],
                        "salary_is_predicted": "0",
                    }
                    if i < 5
                    else {}
                ),
            },
            "in",
        )
        p.provider = "synthetic"
        ads.append(p)
    return ads


class Selections(OfflineModel):
    def __init__(self, failure=None):
        self.selections = 0
        self.failure = failure

    def select(self, options, tool):
        self.selections += 1
        if self.selections > 1:
            if self.failure == "unavailable":
                raise ProviderError("fixture-private-detail")
            return AIMessage(content="invalid")
        return super().select(options, tool)

    def analyse(self, posts):
        return Batch(
            items=[
                Interpretation(
                    id=p.id,
                    mentions=[proposal(p.title, "title")] if int(p.id.split(":")[1]) < 19 else [],
                )
                for p in posts
            ]
        )


def search(target, failure=None):
    model = Selections(failure)
    jobs = FixtureJobs({}, Page(postings=observed_ads(), total=93))
    graph = create_graph(model, jobs, Attempts(5))
    config = {"configurable": {"thread_id": "observed-shape"}}
    pause = graph.invoke(initial("Data Analyst in bangalore", AS_OF, target=target), config)[
        "__interrupt__"
    ][0]
    assert pause.value["kind"] == "provider" and not jobs.calls
    state = graph.invoke(
        Command(resume={pause.id: {"approve": True, "operation": pause.value["operation"]}}), config
    )
    assert len(jobs.calls) == 1 and not state.get("__interrupt__")
    return model, MarketBrief.model_validate(state["report"])


@pytest.mark.parametrize("target", [30, 41])
def test_stop_and_report(target):
    model, b = search(target)
    assert model.selections == 1 and b.coverage.confirmed == 41 and b.named_employers == 35
    assert (b.recent.count, b.recent.denominator) == (14, 39)
    assert b.outlook.category == "Hard to fill" and b.outlook.confidence.tag == "Medium"
    assert not any("search" in note.lower() for note in b.limitations)
    assert {x.label: x.count for x in b.skills} == {
        "SQL": 4,
        "Business Intelligence": 4,
        "Power BI": 2,
        "Data Analytics": 3,
        "Python": 2,
        "AI": 1,
    }
    assert all("Analyst" not in s.value for s in b.recommendations.skills)
    assert not any("Analyst appeared" in s for s in b.summary)
    c = b.compensation
    assert c.disclosure.count == 5 and not c.comparable.count and c.median is None
    assert c.explanation.startswith("5 of 41 advertisements")
    values = {x.display for x in c.observations}
    assert {"₹7,00,000 – ₹15,00,000", "₹6,00,000", "₹12,00,000 – ₹20,00,000"} <= values
    md = markdown(b)
    assert all(v in md for v in values) and "LPA" not in md
    assert "Data Analyst — 10/" not in md and "SQL — 4/41" in md


@pytest.mark.parametrize("failure,calls", [("invalid", 3), ("unavailable", 2)])
def test_keep_evidence_after_failed_expansion(failure, calls):
    model, b = search(50, failure)
    assert model.selections == calls and b.coverage.confirmed == 41
    assert "Could not extend" in b.limitations[0] and "tool" not in b.limitations[0]
    assert "fixture-private" not in b.model_dump_json()


def test_old_saved_evidence_rebuild_without_mutating_checkpoint():
    _, b = search(41)
    old = b.model_dump(mode="json")
    old["schema_version"] = "1"
    for row in old["compensation"]["observations"]:
        row.pop("display")
    old["compensation"].pop("explanation")
    for i in range(19):
        ad = old["postings"][f"adzuna:{i}"]
        old["analyses"][ad["id"]]["mentions"].append(proposal(ad["title"], "title").model_dump())
    before = Counter(m["name"] for a in old["analyses"].values() for m in a["mentions"])
    assert [
        before[v]
        for v in (
            "Data Analyst",
            "Senior Data Analyst",
            "Sr. Data Analyst",
            "(Senior) Data Analyst",
        )
    ] == [10, 6, 2, 1]
    upgraded = current_brief(
        {"report": old, "limitations": ["Search model did not select a valid permitted tool call."]}
    )
    assert upgraded.original == old["original"] and upgraded.schema_version == "2"
    assert upgraded.skills == b.skills and upgraded.compensation == b.compensation
    assert (
        old["schema_version"] == "1"
        and old["analyses"]["adzuna:0"]["mentions"][-1]["name"] == "Data Analyst"
    )
