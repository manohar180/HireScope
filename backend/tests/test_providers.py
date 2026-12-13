import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from pydantic import ValidationError

from hirescope.domain import Page, Query
from hirescope.models import Gemini
from hirescope.providers import Adzuna, Attempts, ProviderError, deduplicate, normalise, url_key

QUERY = Query(title="C++ Engineer", location="New York", country="us", days=30, page=1, size=25)
RAW = {
    "id": "123",
    "title": "C++ &amp; Systems <b>Engineer</b>",
    "location": {"display_name": "New York"},
    "company": {"display_name": "Example LLC"},
    "description": "Build compilers.",
    "salary_min": 100000,
    "salary_is_predicted": "0",
    "created": "2026-12-07T12:00:00Z",
}


def test_real_adapter_contract_mock_http():
    calls = []

    def transport(req):
        calls.append(req)
        assert req.url.host == "api.adzuna.com" and req.url.path == "/v1/api/jobs/us/search/1"
        assert req.url.params["what"] == "C++ Engineer" and req.url.params["max_days_old"] == "30"
        assert req.extensions["timeout"]["connect"] == 5 and req.extensions["timeout"]["read"] == 20
        return httpx.Response(200, json={"count": 111, "results": [RAW, None, {"title": ""}]})

    auth = []
    adapter = Adzuna(
        "test-id",
        "test-key",
        authorise=lambda *args: auth.append(args),
        transport=httpx.MockTransport(transport),
    )
    page = adapter.fetch(QUERY, "op")
    assert len(calls) == len(auth) == 1 and page.total == 111 and page.malformed == 2
    p = page.postings[0]
    assert (p.title, p.id, p.currency, p.period, p.predicted) == (
        "C++ & Systems Engineer",
        "adzuna:123",
        "USD",
        "unknown",
        False,
    )


@pytest.mark.parametrize("status", [302, 400, 401, 403, 429, 500, 503])
def test_http_failure_never_retries(status):
    count = []

    def transport(req):
        count.append(req)
        return httpx.Response(
            status,
            headers={"Retry-After": "30", "Location": "https://example.invalid"},
            text="sensitive details",
        )

    adapter = Adzuna(
        "id", "secret-123", authorise=lambda *_: None, transport=httpx.MockTransport(transport)
    )
    with pytest.raises(ProviderError) as error:
        adapter.fetch(QUERY, "a")
    assert len(count) == 1 and str(status) in str(error.value)
    assert "secret" not in str(error.value) and "sensitive" not in str(error.value)


def test_timeout_and_bad_responses():
    def timeout(req):
        raise httpx.ReadTimeout("secret")

    for handler, message in [
        (timeout, "timed out"),
        (lambda _: httpx.Response(200, content=b"{"), "Unreadable"),
        (lambda _: httpx.Response(200, json={"count": 3}), "envelope"),
    ]:
        adapter = Adzuna("", "", authorise=lambda *_: None, transport=httpx.MockTransport(handler))
        with pytest.raises(ProviderError, match=message):
            adapter.fetch(QUERY, "a")


def test_default_closed_and_replay():
    with pytest.raises(ProviderError, match="disabled"):
        Adzuna("id", "key").fetch(QUERY, "a")
    with pytest.raises(ProviderError, match="budget"):
        Attempts().run("op", "op", lambda: pytest.fail("unapproved"))
    account = Attempts(1)
    calls = []

    def fetch():
        calls.append(1)
        return Page(postings=[], total=0)

    with pytest.raises(ProviderError, match="approval"):
        account.run("op", "old", fetch)
    with ThreadPoolExecutor(max_workers=2) as pool:
        receipts = list(pool.map(lambda _: account.run("op", "op", fetch), range(2)))
    assert len(calls) == 1 and receipts[0] == receipts[1] and account.remaining == 0


def test_gemini_blocked_before_inference():
    gemini = Gemini("gemini-fixture", "fixture-placeholder")
    with pytest.raises(ProviderError, match="disabled"):
        gemini.intake("Nurse in Toronto", [])


def test_both_sdk_adapters_complete_graph_with_mock_transports():
    from langgraph.types import Command

    from hirescope.offline import AS_OF
    from hirescope.workflow import create_graph, initial

    query = {
        "title": "Data Analyst",
        "location": "New York",
        "days": 30,
        "country": "us",
        "page": 1,
        "size": 50,
    }
    responses = [
        {
            "text": json.dumps(
                {"occupation": "Data Analyst", "location": "New York", "country": "us"}
            )
        },
        {"functionCall": {"name": "search_jobs", "args": query}},
        {
            "text": json.dumps(
                {
                    "items": [
                        {
                            "id": "adzuna:123",
                            "mentions": [
                                {
                                    "name": "Forecasting",
                                    "field": "description",
                                    "kind": "professional",
                                    "excerpt": "Forecasting",
                                }
                            ],
                        }
                    ]
                }
            )
        },
        {"text": json.dumps({"headline": "leading_skill", "priorities": ["skills"]})},
    ]
    payloads = []
    approved = []

    def reply(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"role": "model", "parts": [responses.pop(0)]},
                        "finishReason": "STOP",
                    }
                ]
            },
        )

    def jobs(request):
        return httpx.Response(
            200,
            json={
                "count": 1,
                "results": [
                    RAW | {"title": "Data Analyst", "description": "Forecasting is essential."}
                ],
            },
        )

    def gate(provider, purpose, payload_hash):
        approved.append(provider)

    model = Gemini("gemini-fixture", "fixture-key", gate, transport=httpx.MockTransport(reply))
    adapter = Adzuna("test-id", "test-key", authorise=gate, transport=httpx.MockTransport(jobs))
    graph = create_graph(model, adapter, Attempts(1))
    config = {"configurable": {"thread_id": "synthetic-http"}}
    out = graph.invoke(initial("Data Analyst in New York", AS_OF, target=1), config)
    assert out.get("__interrupt__"), out.get("limitations")
    pause = out["__interrupt__"][0]
    assert pause.value["query"] == query
    assert payloads[1]["tools"][0]["functionDeclarations"][0]["name"] == "search_jobs"
    out = graph.invoke(
        Command(resume={pause.id: {"approve": True, "operation": pause.value["operation"]}}), config
    )
    assert approved == ["Gemini", "Gemini", "Adzuna", "Gemini", "Gemini"]
    assert out["report"]["skills"][0]["label"] == "Forecasting"
    assert out["report"]["provenance"] == "synthetic"
    assert out["report"]["summary"][1].startswith("Forecasting appeared")
    assert all(key not in json.dumps(out) for key in ("test-key", "fixture-key", "test-id"))


@pytest.mark.parametrize("status", [429, 500])
def test_gemini_sdk_uses_one_authorised_http_attempt(status):
    sent = []
    approvals = []

    def offline_http(request):
        sent.append(request)
        return httpx.Response(
            status,
            json={
                "error": {
                    "code": status,
                    "message": "fixture failure",
                    "status": "RESOURCE_EXHAUSTED" if status == 429 else "INTERNAL",
                }
            },
        )

    adapter = Gemini(
        "gemini-fixture",
        "fixture-placeholder",
        lambda *args: approvals.append(args),
        transport=httpx.MockTransport(offline_http),
    )
    with pytest.raises(ProviderError, match="Gemini could not complete"):
        adapter.focus({"band": None})
    with pytest.raises(ProviderError, match="unavailable"):
        adapter.focus({"band": "another batch"})
    assert len(sent) == len(approvals) == 1


@pytest.mark.parametrize(
    "field,value",
    [("country", "xx"), ("page", 0), ("size", 51), ("days", 0), ("url", "http://invalid")],
)
def test_invalid_parameters(field, value):
    with pytest.raises(ValidationError):
        Query(**(QUERY.model_dump() | {field: value}))


def test_deduplication_keeps_distinct_vacancies():
    base = normalise(
        RAW | {"redirect_url": "https://example.test/job/1?utm_source=test&job=1"}, "us"
    )
    duplicate = base.model_copy(update={"id": "other", "url": "https://example.test/job/1?job=1"})
    second = base.model_copy(update={"id": "second", "url": "https://example.test/job/2"})
    posts, aliases = deduplicate({}, {}, [base, base, duplicate, second])
    assert set(posts) == {base.id, "second"} and aliases["other"] == base.id
    assert url_key("javascript:evil") == ""
    assert (
        normalise(RAW | {"redirect_url": "https://example.test/ad?app_key=private"}, "us").url == ""
    )
    p = normalise(
        RAW | {"salary_min": "invalid", "id": None, "redirect_url": "https://example.test/job/8"},
        "us",
    )
    assert p.salary_min is None and p.id.startswith("adzuna:")
