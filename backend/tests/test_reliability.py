"""Pinned SDK, fake HTTP only."""

import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from hirescope.domain import HiringRequest, Posting
from hirescope.models import Gemini, contextual_decisions
from hirescope.providers import ProviderError


def reply(obj, reason="STOP"):
    part = {"text": obj if isinstance(obj, str) else json.dumps(obj)}
    return httpx.Response(
        200,
        json={
            "candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": reason}]
        },
    )


def client(handler, receipts):
    return Gemini(
        "gemini-3.5-flash-lite",
        "private-key",
        lambda *_: "op",
        transport=httpx.MockTransport(handler),
        settle=lambda _, state, info: receipts.append((state, info)),
    )


@pytest.mark.parametrize(
    "status,category",
    [
        (400, "invalid_request"),
        (401, "authentication"),
        (403, "authentication"),
        (429, "rate_limit"),
        (500, "provider_unavailable"),
        (503, "provider_unavailable"),
    ],
)
def test_failed_response_is_not_uncertain(status, category):
    receipts = []

    def handler(req):
        if receipts:
            return reply({"headline": "recency", "priorities": ["pay"]})
        return httpx.Response(
            status,
            headers={"Retry-After": "120"} if status == 429 else {},
            json={
                "error": {
                    "code": status,
                    "message": "private-key job-text",
                    "status": "RESOURCE_EXHAUSTED" if status == 429 else "private-value",
                }
            },
        )

    m = client(handler, receipts)
    with pytest.raises(ProviderError):
        m.contexts(
            HiringRequest(),
            [Posting(id="ad", title="Job", provider="synthetic", description="job-text")],
        )
    state, d = receipts[0]
    assert state == "failed" and not d["delivery_uncertain"] and d["http_status"] == status
    assert d["stage"] == "contextual relevance" and d["category"] == category
    assert d["batch_size"] == d["attempt"] == 1 and d["elapsed_ms"] >= 0
    assert d["model"] == "gemini-3.5-flash-lite"
    assert "private" not in json.dumps(d) and "job-text" not in json.dumps(d)
    if status == 429:
        assert d["retry_at"] and d["provider_code"] == "RESOURCE_EXHAUSTED"
    if status == 400:
        assert m.focus({}).headline == "recency"
    else:
        with pytest.raises(ProviderError, match="unavailable"):
            m.focus({})
        assert len(receipts) == 1


@pytest.mark.parametrize("failure", ["invalid", "truncated", "one_bad_row"])
def test_context_repairs_only_missing_rows(failure):
    receipts = []
    sizes = []

    def handler(req):
        request = json.loads(req.content)
        assert request["generationConfig"]["responseJsonSchema"]["type"] == "object"
        ads = json.loads(request["contents"][-1]["parts"][0]["text"])["ads"]
        sizes.append(len(ads))
        rows = [
            dict(id=p["id"], title_excerpt="Job", duties_excerpt="Do work", status="confirmed")
            for p in ads
        ]
        if len(sizes) == 1:
            if failure == "truncated":
                return reply('{"items":[', "MAX_TOKENS")
            if failure == "invalid":
                return reply("invalid-json")
            rows[1]["status"] = "private-field"
        return reply({"items": rows})

    m = client(handler, receipts)
    ads = [
        Posting(id=str(i), provider="synthetic", title="Job", description="Do work")
        for i in range(4)
    ]
    assert all(
        x.status == "confirmed" for x in contextual_decisions(m, HiringRequest(), ads).values()
    )
    assert sizes == {"invalid": [4, 4], "truncated": [4, 2, 2], "one_bad_row": [4, 1]}[failure]
    assert receipts[0][0] == "failed" and receipts[-1][1]["attempt"] == 2
    if failure == "one_bad_row":
        assert receipts[0][1]["fields"] == ["status"]
    assert "private-field" not in json.dumps(receipts)


def test_parallel_analysis_keeps_valid_results():
    receipts = []

    def handler(req):
        data = json.loads(json.loads(req.content)["contents"][-1]["parts"][0]["text"])
        if data[0]["id"] == "a":
            raise httpx.ReadTimeout("private-key")
        return reply({"items": [{"id": "b"}]})

    m = client(handler, receipts)

    def analyse(key):
        try:
            return m.analyse([Posting(id=key, title="Job", provider="synthetic")])["items"][0].id
        except ProviderError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(analyse, "ab")) == [None, "b"]
    assert {s for s, d in receipts} == {"received", "uncertain"}
    assert {d["category"] for s, d in receipts} == {"timeout", "ok"}
