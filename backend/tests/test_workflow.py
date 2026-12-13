from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import ValidationError

from hirescope.domain import MarketBrief, Page
from hirescope.models import OfflineModel
from hirescope.offline import AS_OF, FixtureJobs, fixture, run_case
from hirescope.providers import Attempts, ProviderError
from hirescope.report import markdown
from hirescope.workflow import create_graph, initial, recover_analysis


def setup(case="software", *, model=None, jobs=None, allowance=6, checkpointer=None):
    request, fixtures, target = fixture(case)
    jobs = jobs or fixtures
    graph = create_graph(
        model or OfflineModel(), jobs, Attempts(allowance), checkpointer=checkpointer
    )
    config = {"configurable": {"thread_id": uuid4().hex}}
    return graph, config, jobs, initial(request, AS_OF, target=target)


def resume(g, c, state, answer):
    (pause,) = state["__interrupt__"]
    return g.invoke(Command(resume={pause.id: answer}), c)


def finish(g, c, state):
    while state.get("__interrupt__"):
        event = state["__interrupt__"][0].value
        assert event["kind"] == "provider"
        state = resume(g, c, state, {"approve": True, "operation": event["operation"]})
    return state


def test_clear_salary_oracle_and_exports():
    s = run_case("software")
    b = MarketBrief.model_validate_json(MarketBrief(**s["report"]).model_dump_json())
    c = b.compensation
    assert [v / 100000 for v in (c.mean, c.median, c.p25, c.p75)] == list(
        map(Decimal, ["17.5", "17", "13.5", "20.5"])
    )
    assert c.disclosure.count == 8 and c.disclosure.percent == 100 and len(c.midpoints) == 8
    assert b.coverage.duplicates == 1 and len(b.history) == 3 and s["expansions"] == 2
    assert b.exchanges == [] and b.named_employers == 5
    assert {x.label: x.count for x in b.skills} == {"Python": 8, "AWS": 8, "PostgreSQL": 8}
    md = markdown(b)
    assert "Synthetic" in md or "synthetic" in md
    for value in [
        "17.5 LPA",
        "17.0 LPA",
        "13.50 LPA",
        "20.50 LPA",
        "Python — 8/8",
        "8 recent ads",
        "Hard to fill",
    ]:
        assert value in md
    bad = b.model_dump()
    bad["recent"]["ids"][0] = "not-a-posting"
    with pytest.raises(ValidationError):
        MarketBrief(**bad)


@pytest.mark.parametrize(
    "case,count",
    [("analyst", 8), ("mechanical", 8), ("nurse", 8), ("driver", 8), ("niche", 1), ("deployed", 8)],
)
def test_multi_market(case, count):
    b = MarketBrief(**run_case(case)["report"])
    assert b.coverage.confirmed == count and b.compensation.median is None
    assert b.recommendations.salary_band.value == "Insufficient comparable pay"
    if case == "analyst":
        assert b.compensation.disclosure.count == 1 and len(b.compensation.unknown_period_ids) == 1
    if case == "nurse":
        assert "Infection Control" in {s.label for s in b.skills}
        assert all(s.kind != "certification" for s in b.skills)


def test_empty():
    state = run_case("empty")
    assert state["outcome"] == "insufficient_evidence" and state["report"] is None
    assert len(state["history"]) <= 3


def test_parallel_and_sequential_reports_match():
    results = []
    for concurrency in (1, 2):
        graph, config, _, state = setup("large")
        config["max_concurrency"] = concurrency
        outcome = finish(graph, config, graph.invoke(state, config))
        batches = list(outcome["batches"].values())
        assert len(batches) >= 10 and max(len(b["requested"]) for b in batches) <= 25
        assert sum(len(b["requested"]) for b in batches) == 250
        results.append(MarketBrief(**outcome["report"]).model_dump(exclude={"history"}))
    assert results[0] == results[1]


def test_one_failed_parallel_batch_and_bad_synthesis():
    class Broken(OfflineModel):
        def analyse(self, posts):
            if any(p.id == "synthetic:large:0" for p in posts):
                raise ProviderError("Model timeout")
            return super().analyse(posts)

        def focus(self, facts):
            return {"headline": "Unsupported 999%", "priorities": []}

    graph, config, _, state = setup("large", model=Broken())
    out = finish(graph, config, graph.invoke(state, config))
    b = MarketBrief(**out["report"])
    assert 200 < len(b.analyses) < 250
    assert len(b.analysis_failures) + len(b.analyses) == 250
    assert b.analysis_failures["synthetic:large:0"] == "model_unavailable"
    assert "999%" not in markdown(b)


def test_mixed_cohort_hand_calculation():
    _, jobs, _ = fixture("large")
    ads = next(iter(jobs.pages.values())).postings[:10]
    for i, ad in enumerate(ads):
        ad.description = "SQL and Postgres with PostgreSQL." if i < 2 else "SQL."
        if i < 5:
            ad.description += f" Salary: USD {[40, 50, 60, 70, 100][i]}k annually"
        elif i == 5:
            ad.description += " Salary: USD 30/hour"
    graph, config, _, state = setup("large", jobs=FixtureJobs({}, Page(postings=ads, total=10)))
    state["target"] = 10
    out = finish(graph, config, graph.invoke(state, config))
    b = MarketBrief(**out["report"])
    pay = b.compensation
    assert pay.disclosure.percent == 60 and pay.comparable.count == 5
    assert (pay.mean, pay.median, pay.p25, pay.p75) == (64000, 60000, 50000, 70000)
    assert next(skill for skill in b.skills if skill.label == "PostgreSQL").percent == 20
    out["report"]["compensation"]["median"] = "99999"
    with pytest.raises(ValidationError):
        MarketBrief(**out["report"])


def test_replay_original_approval_on_same_checkpoint():
    graph, config, jobs, state = setup()
    state["target"] = 5
    waiting = graph.invoke(state, config)
    checkpoint = graph.get_state(config).config
    answer = {"approve": True, "operation": waiting["operation"]}
    for _ in range(2):
        assert resume(graph, checkpoint, waiting, answer)["report"]["coverage"]["confirmed"] == 8
    assert len(jobs.calls) == 1


def test_duplicate_analysis_id_is_repaired_without_reanalysing_valid_rows():
    class Duplicate(OfflineModel):
        calls = []

        def analyse(self, posts):
            self.calls.append(len(posts))
            result = super().analyse(posts)
            if len(posts) > 1:
                result.items.append(result.items[0])
            return result

    model = Duplicate()
    graph, config, _, state = setup(model=model)
    out = finish(graph, config, graph.invoke(state, config))
    assert model.calls == [8, 1]
    assert out["report"]["analysis_failures"] == {}


def test_ambiguous_review_and_resume_from_checkpoint():
    saver = InMemorySaver()
    g, c, j, s = setup("ambiguous", checkpointer=saver)
    s["review"] = True
    out = g.invoke(s, c)
    q = out["__interrupt__"][0].value
    assert q["kind"] == "clarify" and len(q["questions"]) == 2 and not j.calls
    # A new graph instance uses the same saver and same thread.
    g = create_graph(OfflineModel(), j, Attempts(3), checkpointer=saver)
    out = resume(g, c, out, {"occupation": "Mechanical Engineer", "scope": "Houston"})
    assert out["__interrupt__"][0].value["kind"] == "plan" and not j.calls
    out = resume(g, c, out, {"approve": True, "target": 5, "variants": [0]})
    assert out["__interrupt__"][0].value["kind"] == "provider" and not j.calls
    out = finish(g, c, out)
    assert len(j.calls) == 1 and len(out["report"]["exchanges"]) == 2
    assert out["report"]["request"]["location"] == "Houston"


def test_vague_answer_cancel_and_unsupported():
    g, c, j, s = setup("ambiguous")
    out = g.invoke(s, c)
    for _ in range(2):
        out = resume(g, c, out, {"occupation": "not sure", "scope": ""})
    assert out["outcome"] == "unresolved" and not j.calls
    g, c, j, s = setup()
    out = resume(g, c, g.invoke(s, c), {"cancel": True})
    assert out["outcome"] == "cancelled" and not j.calls
    g, c, j, s = setup()
    s["original"] = "Accountant in Atlantis"
    assert g.invoke(s, c)["outcome"] == "unsupported_location" and not j.calls


def test_decline_additional_page_and_duplicate_approval():
    g, c, j, s = setup("large")
    first = g.invoke(s, c)
    key = first["__interrupt__"][0].value["operation"]
    out = resume(g, c, first, {"approve": True, "operation": key})
    assert out["__interrupt__"][0].value["query"]["page"] == 2 and len(j.calls) == 1
    out = resume(g, c, out, {"approve": True, "operation": key})
    assert len(j.calls) == 1 and out["report"]["coverage"]["confirmed"] == 50
    assert out["history"][-1]["status"] == "declined"


def test_partial_failure_analysis_only_recovery():
    class Flaky(OfflineModel):
        healthy = False
        batches = []

        def analyse(self, posts):
            self.batches.append([p.id for p in posts])
            items = super().analyse(posts).items
            if self.healthy:
                return {"items": items}
            valid = [i for i in items if not i.id.endswith(":0")]
            return {"items": [*valid, {"id": "bad", "mentions": "truncated"}]}

    model = Flaky()
    g, c, j, s = setup(model=model)
    s["target"] = 5
    out = finish(g, c, g.invoke(s, c))
    assert out["report"]["coverage"]["skill_assessed"] == 7 and len(j.calls) == 1
    assert out["report"]["compensation"]["disclosure"]["count"] == 8
    assert model.batches[-1] == ["synthetic:software:0"]
    model.healthy = True
    recovered = recover_analysis(g, c)
    assert recovered["report"]["coverage"]["skill_assessed"] == 8 and len(j.calls) == 1
    assert model.batches[-1] == ["synthetic:software:0"]


def test_large_reduction_and_query_uniqueness():
    b = MarketBrief(**run_case("large")["report"])
    assert b.coverage.confirmed == b.coverage.skill_assessed == 250
    assert len(b.analyses) == 250 and all(s.count == 250 for s in b.skills)
    assert len({h.query.model_dump_json() for h in b.history}) == len(b.history) == 5


def test_invalid_tool_output_and_budget():
    class Bad(OfflineModel):
        def select(self, options, tool):
            return AIMessage(
                content="",
                tool_calls=[
                    {"id": "e", "name": tool.name, "args": options[0].model_dump() | {"size": 51}}
                ],
            )

    g, c, j, s = setup(model=Bad())
    out = g.invoke(s, c)
    assert not j.calls and "valid permitted tool" in out["limitations"][0]
    g, c, j, s = setup(allowance=0)
    out = finish(g, c, g.invoke(s, c))
    assert not j.calls and "budget" in out["limitations"][0]


def test_provider_failure_is_distinct_from_zero_results():
    class Failed:
        source = "synthetic"

        def fetch(self, query, operation):
            raise ProviderError("Search timed out.")

    g, c, _, s = setup(jobs=Failed())
    out = finish(g, c, g.invoke(s, c))
    assert out["outcome"] == "provider_failed" and out["history"][0]["status"] == "provider_error"


@pytest.mark.parametrize(
    "companies,age,label", [(1, 14, "Favourable"), (5, 14, "Competitive"), (5, 1, "Hard to fill")]
)
def test_outlook_scenarios(companies, age, label):
    _, jobs, _ = fixture("software")
    ads = list(jobs.pages.values())[0].postings[:8]
    ads = [
        p.model_copy(
            update={
                "employer": f"Company {i % companies}",
                "created": (AS_OF - timedelta(days=age)).isoformat(),
            }
        )
        for i, p in enumerate(ads)
    ]
    g, c, j, s = setup(jobs=FixtureJobs({}, Page(postings=ads, total=8)))
    s["target"] = 8
    b = MarketBrief(**finish(g, c, g.invoke(s, c))["report"])
    assert b.outlook.category == label and str(companies) in b.outlook.reason
