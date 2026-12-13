"""End-to-end operator contract with a private disposable database and two in-memory transports."""

import json
import os
from functools import partial
from types import SimpleNamespace
from uuid import uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from hirescope import api, runner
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
    # Simulate configuration lookup only within the two modules. Never change process live mode.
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
        {"occupation": "Conservation Scientist", "location": "Leeds", "country": "GB"},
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

    for mod in (api, runner):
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
            "gemini_calls": 6,
            "target": 2,
        }
        client.headers["Authorization"] = "Bearer " + token
        assert submit(root, payload, "create").status_code == 403
        config["HIRESCOPE_LIVE"] = "enabled"
        assert submit(root, payload, "create").status_code == 503
        for key in ("GEMINI_MODEL", "GEMINI_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
            config[key] = "fixture-" + key.lower()
        assert submit(root, payload, "create").status_code == 409
        assert not calls
        assert isolated.initialize_budget("adzuna", 1)
        assert isolated.initialize_budget("gemini", 6)
        created = submit(root, payload, "create")
        assert created.status_code == 202
        path = root + "/" + created.json()["id"]
        assert runner.tick(isolated)
        state = client.get(path).json()
        assert state["pending"]["query"] == query and calls == ["model", "model"]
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
