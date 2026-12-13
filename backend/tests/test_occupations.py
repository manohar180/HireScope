"""Offline title, context and read-only saved-report regression checks."""

from datetime import timedelta

import pytest
from langgraph.types import Command

from hirescope.domain import Attempt, Decision, Interpretation, MarketBrief, Page, Posting
from hirescope.matching import classify, interpret
from hirescope.models import ContextMatch, OfflineModel, contextual_decisions, verify_context
from hirescope.offline import AS_OF, FixtureJobs
from hirescope.providers import Attempts
from hirescope.report import build_brief, current_brief, markdown
from hirescope.workflow import create_graph, initial, make_plan

REQUEST = "Software Backend Developer in Bangalore"
ROLE = interpret(REQUEST, [])
TITLE = "Software Development Engineer (Backend)"


def ad(name, description="", key="1", **changes):
    return Posting(
        id=key,
        provider="synthetic",
        title=name,
        location="Bengaluru",
        country="in",
        description=description,
        **changes,
    )


@pytest.mark.parametrize(
    "role,name",
    [
        ("Backend Developer", "Jr. SDE (Back-end)"),
        ("Software Backend Developer", "Senior Software Engineer II – Backend Development"),
        ("Backend Software Engineer", "Software Developer | Back End"),
        ("ICU Registered Nurse", "RN (ICU)"),
        ("Registered Nurse", "Registered Nurse (RN)"),
        ("Mechanical Engineer", "Sr. Mech. Engineer II"),
        ("Data Analyst", "Junior Data Analyst"),
        ("Organ Builder", "Sr. Organ Builder"),
        ("Warehouse Operations Coordinator", "Operations Coordinator (Warehouse)"),
    ],
)
def test_aliases_with_no_description(role, name):
    assert classify(ad(name), interpret(role + " in Bangalore", [])).status == "confirmed"


@pytest.mark.parametrize("name", ["Python Developer", "API Developer", "SDE III"])
def test_generic_titles_need_role_specific_duties(name):
    assert classify(ad(name), ROLE).status == "uncertain"
    intro = ad(name, "We build software for clients.")
    optimistic = ContextMatch(
        status="confirmed", title_excerpt=name, duties_excerpt=intro.description
    )
    assert verify_context(optimistic, ROLE, intro).status == "uncertain"
    supported = ad(name, "Build and maintain server-side APIs.")
    assert contextual_decisions(OfflineModel(), ROLE, [supported])["1"].status == "confirmed"


def test_mismatches_are_not_rescued_by_title():
    split = ROLE.model_copy(update={"occupation": "Software Developer", "constraints": ["backend"]})
    assert classify(ad(TITLE), split).status == "confirmed"
    assert (
        classify(ad("Frontend Engineer", "Works with backend teams."), split).status != "confirmed"
    )
    for name in [
        "Frontend Engineer",
        "PMO",
        "Software Engineer (Frontend)",
        "Backend Engineering Manager",
    ]:
        assert classify(ad(name), ROLE).status == "irrelevant"
    assert (
        classify(ad(TITLE, "This role is exclusively front-end development."), ROLE).status
        == "uncertain"
    )
    senior = interpret("Senior " + REQUEST, [])
    assert classify(ad(TITLE), senior).status == "uncertain"
    assert classify(ad("Jr. " + TITLE), senior).status == "irrelevant"
    assert classify(ad("Sr. " + TITLE), senior).status == "confirmed"
    assert (
        classify(ad(TITLE), ROLE.model_copy(update={"location": "Mumbai"})).status == "irrelevant"
    )
    assert (
        classify(ad(TITLE), ROLE.model_copy(update={"required_skills": ["Python"]})).status
        == "uncertain"
    )
    assert (
        classify(ad(TITLE), ROLE.model_copy(update={"arrangement": "remote"})).status == "uncertain"
    )


def examples():
    return [
        ad(TITLE, "Build backend services in Python.", employer="AbleCredit"),
        ad(TITLE, "We are an email company.", "2", employer="Titan Email"),
        ad("Senior Software Engineer II – Backend Development", "", "3", employer="SurveyMonkey"),
    ]


def test_strong_titles_skip_context_and_no_skills_invented():
    class NoContext(OfflineModel):
        def contexts(self, *args):
            pytest.fail("Explicit titles should bypass contextual matching")

    jobs = FixtureJobs({}, Page(postings=examples(), total=50))
    graph = create_graph(NoContext(), jobs, Attempts(2))
    config = {"configurable": {"thread_id": "strong-titles"}}
    pause = graph.invoke(initial(REQUEST, AS_OF, target=3), config)["__interrupt__"][0]
    state = graph.invoke(
        Command(resume={pause.id: {"approve": True, "operation": pause.value["operation"]}}), config
    )
    b = MarketBrief.model_validate(state["report"])
    assert b.coverage.confirmed == 3 and len(jobs.calls) == 1
    assert b.decisions["1"] == b.decisions["2"] and "backend engineering" in b.decisions["2"].reason
    assert [(s.label, s.ids) for s in b.skills] == [("Python", ["1"])]
    assert "1 supporting ad from 1 named employer." in b.skills[0].confidence.reason


def test_saved_report_recomputed_without_changing_source_or_model_counts():
    posts = examples() + [ad(TITLE, key="4", created=(AS_OF - timedelta(days=45)).isoformat())]
    posts[2].description = "Use Python. Salary 15 LPA."
    history = [
        Attempt(
            query=make_plan(ROLE, 3).queries[0],
            operation="old",
            reason="search",
            received=4,
            status="received",
        )
    ]
    old = build_brief(
        original=REQUEST,
        request=ROLE,
        as_of=AS_OF,
        history=history,
        exchanges=[],
        postings={p.id: p for p in posts},
        aliases={},
        limitations=[],
        failures={},
        model=None,
        decisions={
            p.id: Decision(
                status="confirmed" if p.id == "1" else "uncertain",
                reason=f"{p.title} — old excerpt",
            )
            for p in posts
        },
        analyses={"1": Interpretation(id="1")},
    )
    saved = old.model_dump(mode="json")
    upgraded = current_brief(
        {
            "report": saved,
            "plan": {"target": 3},
            "limitations": ["Found 1 of 3 target ads within the permitted queries and budget."],
        }
    )
    assert not any("target ads" in note for note in upgraded.limitations)
    assert saved == old.model_dump(mode="json")
    assert upgraded.demand.ids == ["1", "2", "3"] and upgraded.named_employers == 3
    assert upgraded.coverage.skill_assessed == 1 and upgraded.coverage.source_checked == 3
    assert upgraded.compensation.disclosure.count == 1
    assert upgraded.recommendations.skills[0].ids == ["1", "3"]
    assert "Python — 2/3" in markdown(upgraded)
    assert upgraded.history == old.history and upgraded.postings == old.postings
    assert MarketBrief.model_validate_json(upgraded.model_dump_json()) == upgraded
