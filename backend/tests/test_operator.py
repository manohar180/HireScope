"""End-to-end operator contract with a private disposable database and two in-memory transports."""

import json
import os
from datetime import UTC, datetime, timedelta
from functools import partial
from types import SimpleNamespace
from uuid import uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from hirescope import api, persistence, runner
from hirescope.persistence import Database

pytestmark = pytest.mark.allow_hosts(["127.0.0.1", "::1"])


@pytest.fixture
def isolated():
    url = os.getenv("HIRESCOPE_ISOLATED_TEST_DB", "")
    if not url.startswith("postgresql://hs_test:") or "@127.0.0.1:" not in url:
        pytest.skip("Requires disposable PostgreSQL harness")
    # Separate from all other ledger tests. The cluster owns and removes this database.
    name = "operator_" + uuid4().hex
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(psycopg.sql.SQL("CREATE DATABASE {}").format(psycopg.sql.Identifier(name)))
    db = Database(url.rsplit("/", 1)[0] + "/" + name)
    with db.pool:
        db.setup()
        yield db


def test_operator_http_contract(isolated, monkeypatch):
    token = uuid4().hex
    config = {"HIRESCOPE_OWNER_TOKEN": token}
    # Simulate configuration lookup in these modules only. Never change process live mode.
    fake = SimpleNamespace(getenv=config.get, environ=config)
    calls = []
    query = {
        "title": "Conservation Scientist",
        "location": "Leeds",
        "country": "gb",
        "days": 30,
        "page": 1,
        "size": 50,
    }
    replies = [
        {
            "occupation": "Conservation Scientist",
            "location": "Leeds",
            "country": "GB",
            "employment": "full_time",
            "contract": "permanent",
            "arrangement": "on-site",
        },
        {"functionCall": {"name": "search_jobs", "args": query}},
        {
            "items": [
                {
                    "id": "adzuna:2",
                    "status": "confirmed",
                    "title_excerpt": "Conservation Scientist",
                    "duties_excerpt": "Restore wetlands",
                }
            ]
        },
        {
            "items": [
                {
                    "id": "adzuna:1",
                    "mentions": [
                        {
                            "name": "Hydrology",
                            "field": "description",
                            "excerpt": "Hydrology",
                            "kind": "professional",
                        }
                    ],
                }
            ]
        },
        {
            "items": [
                {
                    "id": "adzuna:2",
                    "mentions": [
                        {
                            "name": "hydrology",
                            "field": "description",
                            "excerpt": "hydrology",
                            "kind": "technical",
                        }
                    ],
                }
            ]
        },
        {"headline": "leading_skill", "priorities": ["skills", "coverage"]},
    ]

    def model(req):
        request = json.loads(req.content)
        calls.append("model")
        generation = request["generationConfig"]
        assert generation["maxOutputTokens"] == 8192
        assert req.extensions["timeout"]["read"] == 60
        if len(calls) == 2:
            assert request["tools"][0]["functionDeclarations"][0]["name"] == "search_jobs"
        else:
            assert generation["responseMimeType"] == "application/json"
            assert generation["responseJsonSchema"]["type"] == "object"
        reply = replies.pop(0)
        part = reply if "functionCall" in reply else {"text": json.dumps(reply)}
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"role": "model", "parts": [part]}, "finishReason": "STOP"}
                ]
            },
        )

    def jobs(req):
        calls.append("jobs")
        assert req.url.params["what"] == query["title"] and req.url.params["where"] == "Leeds"
        base = {
            "id": "1",
            "title": query["title"],
            "location": {"display_name": "Leeds, West Yorkshire", "area": ["UK", "Leeds"]},
            "company": {"display_name": "River Co"},
            "description": "Hydrology required. Salary £38,000 annually.",
            "salary_min": 38000,
            "salary_max": 38000,
            "salary_is_predicted": "0",
            "created": "2026-12-01T12:00:00Z",
        }
        second = base | {
            "id": "2",
            "title": "Conservation Scientist - Wetlands",
            "description": "Restore wetlands using hydrology.",
            "salary_is_predicted": "1",
        }
        return httpx.Response(200, json={"count": 4, "results": [base, second, base, None]})

    for mod in (api, runner, persistence):
        monkeypatch.setattr(mod, "os", fake)
    monkeypatch.setattr(
        runner, "Gemini", partial(runner.Gemini, transport=httpx.MockTransport(model))
    )
    monkeypatch.setattr(
        runner, "Adzuna", partial(runner.Adzuna, transport=httpx.MockTransport(jobs))
    )
    root = "/api/v1/research"

    def submit(path, body, key):
        return client.post(path, json=body, headers={"Idempotency-Key": key})

    with TestClient(api.create_app(isolated, worker=False)) as client:
        payload = {
            "case": "live",
            "original": "Conservation Scientist in Leeds, UK",
            "target": 2,
        }
        client.headers["Authorization"] = "Bearer " + token
        assert submit(root, payload | {"gemini_calls": 50}, "override").status_code == 422
        assert submit(root, payload, "create").status_code == 403
        config["HIRESCOPE_LIVE"] = "enabled"
        assert submit(root, payload, "create").status_code == 503
        for key in ("GEMINI_MODEL", "GEMINI_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
            config[key] = "fixture-" + key.lower()
        assert submit(root, payload, "create").status_code == 409
        assert not calls
        assert isolated.initialize_budget("adzuna", 1)
        assert isolated.initialize_budget("gemini", 6)
        assert persistence.model_limit() == 16
        config["GEMINI_MAX_CALLS_PER_RUN"] = "invalid"
        assert submit(root, payload, "bad-config").status_code == 503
        config["GEMINI_MAX_CALLS_PER_RUN"] = "9"
        created = submit(root, payload, "create")
        assert created.status_code == 202
        path = root + "/" + created.json()["id"]
        assert isolated.get("operator", created.json()["id"])["input"]["gemini_calls"] == 6
        assert runner.tick(isolated)
        state = client.get(path).json()
        assert state["pending"]["query"] == query and calls == ["model", "model"]
        assert not any(state["request"][k] for k in ("contract", "employment", "arrangement"))
        assert not runner.tick(isolated)
        answer = {
            "revision": state["revision"],
            "interrupt_id": state["pending"]["interrupt_id"],
            "answer": {"kind": "provider", "approve": True},
        }
        for _ in range(2):
            assert submit(path + "/resume", answer, "approved").status_code == 202
        assert runner.tick(isolated)
        assert calls == ["model", "model", "jobs", "model", "model", "model", "model"]
        assert not replies
        assert isolated.balances() == {"gemini": 0, "adzuna": 0}
        assert not isolated.initialize_budget("adzuna", 100)
        assert isolated.balances()["adzuna"] == 0
        report = client.get(path + "/report").json()
        assert report["coverage"]["duplicates"] == report["coverage"]["malformed"] == 1
        assert report["skills"][0]["count"] == 2
        assert report["compensation"]["comparable"]["count"] == 1
        assert report["provenance"] == "synthetic"  # mock transport provenance is explicit
        assert client.get(path + "/export/json").json() == report
        assert "Hydrology" in client.get(path + "/export/markdown").text
        assert "fixture-" not in json.dumps(report)
        client.headers["Authorization"] = (
            "Bearer " + client.post("/api/v1/demo-session").json()["token"]
        )
        assert client.get(path + "/export/json").status_code == 404
        assert submit(root, payload, "other").status_code == 403
        assert calls.count("jobs") == 1


@pytest.mark.parametrize("timeouts", [False, True])
def test_saved_page_and_context_recovery(isolated, monkeypatch, caplog, timeouts):
    token = uuid4().hex
    config = dict(
        HIRESCOPE_OWNER_TOKEN=token,
        HIRESCOPE_LIVE="enabled",
        GEMINI_MODEL="gemini-3.5-flash-lite",
        GEMINI_API_KEY="fixture-secret",
        ADZUNA_APP_KEY="fixture-secret",
        ADZUNA_APP_ID="fixture-id",
    )
    fake = SimpleNamespace(getenv=config.get, environ=config)
    for mod in (api, runner, persistence):
        monkeypatch.setattr(mod, "os", fake)
    calls = []
    pages = []

    def model(req):
        data = json.loads(req.content)
        payload = json.loads(data["contents"][-1]["parts"][0]["text"])
        calls.append(1)
        if "tools" in data:
            part = {"functionCall": {"name": "search_jobs", "args": payload[0]}}
        else:
            if "ads" in payload:
                if timeouts and len(calls) <= 4:
                    raise httpx.ReadTimeout("fixture-secret private-description")
                obj = {
                    "items": [
                        dict(
                            id=p["id"],
                            status="confirmed",
                            title_excerpt=p["title"],
                            duties_excerpt="Prepare reports",
                        )
                        for p in payload["ads"]
                    ]
                }
            elif isinstance(payload, list):
                obj = {"items": [dict(id=p["id"]) for p in payload]}
            elif "headlines" in payload:
                obj = {"headline": "leading_skill", "priorities": ["skills"]}
            else:
                obj = dict(occupation="Data Analyst", location="Bangalore", country="in")
            part = {"text": json.dumps(obj)}
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"role": "model", "parts": [part]}, "finishReason": "STOP"}
                ]
            },
        )

    def jobs(req):
        pages.append(1)
        rows = [
            dict(
                id=str(i),
                title="Data Analyst" if i < 25 else "Data Analyst - Retail",
                description=f"Prepare reports in SQL for project {i}. No Python required.",
                location={"display_name": "Bengaluru"},
                company={"display_name": f"Firm {i % 21}"},
                created=(datetime.now(UTC) - timedelta(days=2 if i < 8 else 12)).isoformat(),
                **(
                    dict(salary_min=700000, salary_max=1500000, salary_is_predicted="0")
                    if i < 2
                    else {}
                ),
            )
            for i in range(50)
        ]
        return httpx.Response(200, json={"count": 100, "results": rows})

    monkeypatch.setattr(
        runner, "Gemini", partial(runner.Gemini, transport=httpx.MockTransport(model))
    )
    monkeypatch.setattr(
        runner, "Adzuna", partial(runner.Adzuna, transport=httpx.MockTransport(jobs))
    )
    isolated.initialize_budget("gemini", 16)
    isolated.initialize_budget("adzuna", 2)
    with TestClient(api.create_app(isolated, worker=False)) as client:
        client.headers["Authorization"] = "Bearer " + token

        def post(path, body):
            resp = client.post(path, json=body, headers={"Idempotency-Key": uuid4().hex})
            assert resp.status_code == 202
            assert runner.tick(isolated)
            return resp.json()

        root = "/api/v1/research"
        path = (
            root
            + "/"
            + post(root, dict(case="live", original="data analyst in bangalore", target=30))["id"]
        )
        state = client.get(path).json()
        assert len(calls) == 2 and not pages
        post(
            path + "/resume",
            dict(
                revision=state["revision"],
                interrupt_id=state["pending"]["interrupt_id"],
                answer=dict(kind="provider", approve=True),
            ),
        )
        state = client.get(path).json()
        b = client.get(path + "/report").json()
        c = b["coverage"]
        if not timeouts:
            assert c["confirmed"] == c["source_checked"] == c["skill_assessed"] == 50
            assert len(calls) == 8 and len(pages) == 1
            assert isolated.balances() == {"gemini": 8, "adzuna": 1}
            return
        assert "retry-analysis" in state["actions"] and len(calls) == 4 and len(pages) == 1
        assert (
            c["unique"] == 50
            and c["confirmed"] == c["source_checked"] == c["unanalysed"] == 25
            and c["skill_assessed"] == 0
        )
        assert (
            b["named_employers"] == 21
            and b["recent"]["count"] == 8
            and b["compensation"]["disclosure"]["count"] == 2
        )
        assert [(s["label"], s["count"]) for s in b["skills"]] == [("SQL", 25)]
        assert b["market_confidence"]["tag"] != "High" and "Contextual relevance" in " ".join(
            b["limitations"]
        )
        assert "SQL" in client.get(path + "/export/markdown").text
        assert isolated.balances() == {"adzuna": 1, "gemini": 12}
        with isolated.pool.connection() as conn:
            rows = conn.execute(
                "SELECT receipt FROM attempts WHERE provider='gemini' AND state='uncertain'"
            ).fetchall()
        assert len(rows) == 2 and all(r["receipt"]["category"] == "timeout" for r in rows)
        assert {r["receipt"]["run_attempt"] for r in rows} == {3, 4}
        assert "fixture-secret" not in caplog.text and "private-description" not in caplog.text
        post(path + "/retry-analysis", dict(revision=state["revision"]))
        recovered = client.get(path + "/report").json()
        assert (
            recovered["coverage"]["skill_assessed"] == 50
            and recovered["coverage"]["unanalysed"] == 0
        )
        assert (
            len(pages) == 1
            and len(calls) == 10
            and isolated.balances() == {"adzuna": 1, "gemini": 6}
        )


def test_cooldown_survives_new_worker(isolated):
    from hirescope.providers import ProviderError

    isolated.initialize_budget("gemini", 8)
    isolated.initialize_budget("adzuna", 1)
    isolated.submit("operator", uuid4().hex, {"case": "live", "original": "Fixture"})
    with isolated.claim() as job:
        ledger = runner.Ledger(isolated, job)
        operation = ledger.authorize("Gemini", "intake", "first")
        ledger.settle(
            operation,
            "failed",
            dict(category="rate_limit", retry_at=int(datetime.now(UTC).timestamp()) + 120),
        )
        with pytest.raises(ProviderError, match="cooldown"):
            runner.Ledger(isolated, job).authorize("Gemini", "selection", "second")
        assert isolated.balances()["gemini"] == 7


def test_cors(monkeypatch):
    monkeypatch.delenv("FRONTEND_ORIGINS", raising=False)

    def allowed(origin):
        response = TestClient(api.create_app(worker=False)).options(
            "/api/v1/research", headers={"Origin": origin, "Access-Control-Request-Method": "POST"}
        )
        return response.headers.get("access-control-allow-origin") == origin

    assert allowed("http://localhost:5173") and allowed("http://127.0.0.1:5173")
    assert not allowed("https://outside.invalid")
    monkeypatch.setenv("FRONTEND_ORIGINS", "https://workspace.invalid")
    assert allowed("https://workspace.invalid") and not allowed("http://localhost:5173")
