import os
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from hirescope.api import create_app
from hirescope.domain import MarketBrief
from hirescope.persistence import Database
from hirescope.runner import tick

ROOT = "/api/v1/research"
PREF = "/api/v1/preferences"
pytestmark = pytest.mark.allow_hosts(["127.0.0.1", "::1"])


def auth(client):
    token = client.post("/api/v1/demo-session").json()["token"]
    return {"Authorization": "Bearer " + token}


def test_public_demo_rejects_private_configuration(monkeypatch):
    from hirescope.demo import create_demo

    monkeypatch.delenv("DEMO_DATABASE_URL", raising=False)
    for name in ("HIRESCOPE_LIVE", "HIRESCOPE_OWNER_TOKEN", "GEMINI_API_KEY", "ADZUNA_APP_ID"):
        with monkeypatch.context() as env:
            env.setenv(name, "enabled")
            with pytest.raises(RuntimeError, match="private credentials"):
                create_demo()
    with pytest.raises(RuntimeError, match="DEMO_DATABASE_URL"):
        create_demo()


def post(client, path, body, key=None):
    return client.post(path, json=body, headers={"Idempotency-Key": key or uuid4().hex})


def test_api_schema_and_unconfigured(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
        spec = client.get("/openapi.json").json()
        assert spec["openapi"].startswith("3.")
        assert "MarketBrief" in spec["components"]["schemas"]

        def validate_refs(node):
            if isinstance(node, dict):
                if "$ref" in node:
                    target = spec
                    for part in node["$ref"].removeprefix("#/").split("/"):
                        target = target[part]
                for child in node.values():
                    validate_refs(child)
            elif isinstance(node, list):
                for item in node:
                    validate_refs(item)

        validate_refs(spec)
        assert client.get("/docs").status_code == 200
        assert client.get(ROOT).status_code == 401
        client.headers.update(auth(client))
        assert (
            post(client, ROOT, {"case": "live", "original": "Data Analyst in London"}).status_code
            == 403
        )
        for body in [{"original": " "}, {"case": "bogus"}, {"target": 0}, {"url": "invalid"}]:
            assert post(client, ROOT, body).status_code == 422
        assert client.get(ROOT + "/invalid").status_code == 422
        assert post(client, ROOT, {"case": "software"}).status_code == 503


@pytest.fixture
def db():
    url = os.getenv("HIRESCOPE_ISOLATED_TEST_DB", "")
    if not url.startswith("postgresql://hs_test:") or "@127.0.0.1:" not in url:
        pytest.skip("Run tests/postgres_cluster.py for disposable PostgreSQL tests")
    db = Database(url)
    with db.pool:
        db.setup()
        db.ready()
        yield db


@pytest.fixture
def api(db):
    client = TestClient(create_app(db, worker=False))
    client.headers.update(auth(client))
    yield client
    client.close()


def poll(api, path, db):
    assert tick(db)
    response = api.get(path)
    assert response.status_code == 200, response.text
    return response.json()


def answer(api, path, state, value, key=None):
    return post(
        api,
        path + "/resume",
        {
            "revision": state["revision"],
            "interrupt_id": state["pending"]["interrupt_id"],
            "answer": value,
        },
        key,
    )


def create(api, case="software", **kwargs):
    response = post(api, ROOT, {"case": case, "target": 5, **kwargs})
    assert response.status_code == 202, response.text
    return ROOT + "/" + response.json()["id"]


@pytest.mark.parametrize("legacy", [True, False])
def test_junior_developer_unrequested_work_filters(db, api, monkeypatch, legacy):
    from hirescope import runner, workflow
    from hirescope.domain import HiringRequest, Page, Posting
    from hirescope.models import OfflineModel
    from hirescope.offline import FixtureJobs

    class Intake(OfflineModel):
        def intake(self, original, answers):
            return HiringRequest(
                occupation="Software Developer",
                seniority="junior",
                location="Bangalore",
                country="in",
                arrangement="on-site",
                contract="permanent",
                employment="full_time",
            )

    titles = [
        "Junior Software Developer",
        "Jr. Software Engineer",
        "Jr. SDE",
        "Junior Software Developer",
        "Software Developer",
        "Senior Software Engineer",
        "Software Developer",
        "Junior Software Developer",
    ]
    ads = [
        Posting(
            id=str(i),
            provider="synthetic",
            title=t,
            employer=f"Firm {i}",
            country="in",
            location="Mumbai" if i == 7 else "Bengaluru",
            description="Python required.",
        )
        for i, t in enumerate(titles)
    ]
    jobs = FixtureJobs({}, Page(postings=ads, total=80))
    monkeypatch.setattr(runner, "components", lambda *_: (Intake(), jobs))
    if legacy:
        # Simulate the former graph accepting all model defaults, including the declined expansion.
        monkeypatch.setattr(workflow, "grounded_request", lambda r, *_: r)
    path = create(api, original="junior software developer bangalore", target=30)
    pending = poll(api, path, db)
    assert pending["pending"]["kind"] == "provider" and not jobs.calls
    filters = ("arrangement", "contract", "employment")
    assert all(bool(pending["request"][k]) == legacy for k in filters)
    assert answer(api, path, pending, {"kind": "provider", "approve": True}).status_code == 202
    more = poll(api, path, db)
    assert more["confirmed"] == (0 if legacy else 4)
    assert answer(api, path, more, {"kind": "provider", "approve": False}).status_code == 202
    state = poll(api, path, db)
    assert state["confirmed"] == 4 and state["retrieved"] == 8 and state["actions"] == ["report"]
    assert not any(state["request"][k] for k in filters)
    report = api.get(path + "/report").json()
    assert report["coverage"]["skill_assessed"] == (0 if legacy else 4)
    assert report["demand"]["ids"] == ["0", "1", "2", "3"]
    assert report["skills"][0]["count"] == 4
    assert api.get(path + "/export/json").json() == report
    assert "Python" in api.get(path + "/export/markdown").text
    assert api.get(path + "/report", headers=auth(api)).status_code == 404
    assert len(jobs.calls) == 1
    if legacy:
        saved = db.saver.get({"configurable": {"thread_id": state["id"]}})["channel_values"]
        assert saved["report"] is None and saved["request"]["contract"] == "permanent"
        assert saved["outcome"] == "declined"


def test_clear(db, api):
    path = create(api)
    state = poll(api, path, db)
    assert state["stage"] == "provider", state
    assert api.get(path).json() == state
    assert state["pending"]["requests"] == 1
    assert api.get(path + "/report").status_code == 409
    body = {"kind": "provider", "approve": True}
    assert answer(api, path, state, body, "same").status_code == 202
    assert answer(api, path, state, body, "same").status_code == 202
    assert answer(api, path, state, body).status_code == 409
    done = poll(api, path, db)
    assert done["status"] == "completed", done
    assert done["analysed"] == 8
    report = api.get(path + "/report").json()
    assert MarketBrief(**report).compensation.median == 1700000
    assert api.get(path + "/export/json").json() == report
    assert "17.0 LPA" in api.get(path + "/export/markdown").text
    with db.pool.connection() as conn:
        assert (
            conn.execute(
                "SELECT count(*) n FROM attempts WHERE run_id=%s", (state["id"],)
            ).fetchone()["n"]
            == 1
        )
    other = auth(api)
    for suffix in ["", "/report", "/export/json", "/export/markdown"]:
        assert api.get(path + suffix, headers=other).status_code == 404
    assert api.get(ROOT, headers=other).json() == []


def test_preference_override_and_history_after_restart(db, api):
    api.put(PREF, json={"currency": "INR", "review": True})
    for explicit, expected in [("", "INR"), (", USD", "USD")]:
        path = create(
            api, original="Senior Software Engineer in Bengaluru" + explicit, review=False
        )
        waiting = poll(api, path, db)
        assert waiting["stage"] == "provider"
        assert waiting["request"]["currency"] == expected
        assert post(api, path + "/cancel", {"revision": waiting["revision"]}).status_code == 200
    with TestClient(
        create_app(Database(os.environ["HIRESCOPE_ISOLATED_TEST_DB"]), worker=False)
    ) as second:
        second.headers.update(api.headers)
        assert second.get(PREF).json() == {"currency": "INR", "review": True}
        assert len(second.get(ROOT).json()) == 2


def test_ambiguous_restart(db, api):
    path = create(api, "ambiguous", review=True)
    waiting = poll(api, path, db)
    assert waiting["stage"] == "clarify", waiting
    db.setup()
    replacement = Database(os.environ["HIRESCOPE_ISOLATED_TEST_DB"])
    with TestClient(create_app(replacement, worker=False)) as restarted:
        restarted.headers.update(api.headers)
        assert restarted.get(path).json() == waiting
        assert (
            answer(
                restarted,
                path,
                waiting,
                {
                    "kind": "clarify",
                    "answers": {"occupation": "Mechanical Engineer", "scope": "Houston"},
                },
            ).status_code
            == 202
        )
        plan = poll(restarted, path, replacement)
    assert plan["stage"] == "plan"
    assert (
        answer(api, path, plan, {"kind": "plan", "approve": True, "target": 5}).status_code == 202
    )
    approval = poll(api, path, db)
    assert answer(api, path, approval, {"kind": "provider", "approve": True}).status_code == 202
    done = poll(api, path, db)
    assert done["confirmed"] == 8
    assert len(api.get(path + "/report").json()["exchanges"]) == 2


def test_concurrency_cancel_history_and_preferences(db, api):
    assert api.get("/ready").status_code == 200
    prefs = {"currency": "INR", "review": True}
    assert api.put(PREF, json=prefs).json() == prefs
    assert api.get(PREF, headers=auth(api)).json()["currency"] == ""
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(
            pool.map(lambda _: post(api, ROOT, {"case": "software"}, "create"), range(3))
        )
    assert all(r.status_code == 202 for r in responses)
    ids = {r.json()["id"] for r in responses}
    assert len(ids) == 1 and len(api.get(ROOT).json()) == 1
    assert post(api, ROOT, {"case": "driver"}, "create").status_code == 409
    path = ROOT + "/" + ids.pop()
    state = poll(api, path, db)
    assert state["request"]["currency"] == "INR" and state["stage"] == "plan"
    assert (
        post(api, path + "/cancel", {"revision": state["revision"]}).json()["status"] == "cancelled"
    )
    assert answer(api, path, state, {"kind": "plan", "approve": True}).status_code == 409
    assert api.get(ROOT + "?limit=1&offset=1").json() == []


def test_retry_analysis(db, api):
    path = create(api, "recovery")
    pending = poll(api, path, db)
    assert answer(api, path, pending, {"kind": "provider", "approve": True}).status_code == 202
    state = poll(api, path, db)
    assert "retry-analysis" in state["actions"], state
    assert post(api, path + "/retry-analysis", {"revision": state["revision"]}).status_code == 202
    recovered = poll(api, path, db)
    assert recovered["analysed"] == 8, recovered
    assert len(api.get(path + "/report").json()["history"]) == 1


@pytest.mark.parametrize("case", ["analyst", "niche", "empty"])
def test_background_polling_and_decline(db, case):
    replacement = Database(os.environ["HIRESCOPE_ISOLATED_TEST_DB"])
    with TestClient(create_app(replacement)) as client:
        client.headers.update(auth(client))
        path = create(client, case, target=30)

        def wait_for_pause():
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                state = client.get(path).json()
                if state["status"] not in ("queued", "processing"):
                    return state
                time.sleep(0.05)
            pytest.fail("worker did not settle")

        first = wait_for_pause()
        assert first["stage"] == "provider"
        assert answer(client, path, first, {"kind": "provider", "approve": True}).status_code == 202
        second = wait_for_pause()
        assert (
            answer(client, path, second, {"kind": "provider", "approve": False}).status_code == 202
        )
        done = wait_for_pause()
        assert done["status"] == "limited"
        if case == "empty":
            assert "report" not in done["actions"]
        else:
            assert client.get(path + "/report").json()["compensation"]["median"] is None


def test_stale_and_duplicate_approvals(db, api):
    path = create(api)
    state = poll(api, path, db)
    stale = state | {"pending": {"interrupt_id": "expired"}}
    decision = {"kind": "provider", "approve": True}
    assert answer(api, path, stale, decision).status_code == 409
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: answer(api, path, state, decision), range(2)))
    assert sorted(r.status_code for r in results) == [202, 409]
    with db.claim() as job:
        assert job
        with db.claim() as other:
            assert other is None
    with db.pool.connection() as conn:
        conn.execute(
            "UPDATE research SET lease_until=now()-interval '1 minute' WHERE id=%s", (state["id"],)
        )
    assert poll(api, path, db)["analysed"] == 8


def test_timeout_and_uncertain_accounting(db, api, monkeypatch):
    from hirescope.offline import FixtureJobs
    from hirescope.providers import ProviderError
    from hirescope.runner import Ledger

    path = create(api)
    state = poll(api, path, db)
    answer(api, path, state, {"kind": "provider", "approve": True})

    def timeout(*args):
        raise ProviderError("Search timed out.")

    monkeypatch.setattr(FixtureJobs, "fetch", timeout)
    assert poll(api, path, db)["outcome"] == "provider_failed"
    with db.pool.connection() as conn:
        assert (
            conn.execute("SELECT state FROM attempts WHERE run_id=%s", (state["id"],)).fetchone()[
                "state"
            ]
            == "uncertain"
        )
    # Exercise the accounting transaction in isolation. No live SDK is constructed.
    path = create(api)
    state = poll(api, path, db)
    answer(api, path, state, {"kind": "provider", "approve": True})
    with db.claim() as job:
        with db.pool.connection() as conn:
            conn.execute("INSERT INTO budget VALUES ('adzuna',1)")
            op = conn.execute(
                "UPDATE attempts SET provider='adzuna' WHERE run_id=%s RETURNING operation",
                (job["id"],),
            ).fetchone()["operation"]
        ledger = Ledger(db, job)
        ledger.live = True

        def crash():
            from hirescope.providers import digest

            payload = digest(state["pending"]["query"])
            ledger.authorize("Adzuna", op, payload)
            with pytest.raises(ProviderError):
                ledger.authorize("Adzuna", op, payload)
            raise RuntimeError("worker interrupted")

        with pytest.raises(RuntimeError):
            ledger.run(op, op, crash)
        assert ledger.remaining == 0
    with db.pool.connection() as conn:
        conn.execute(
            "UPDATE research SET lease_until=now()-interval '1 second' WHERE id=%s", (job["id"],)
        )
    with db.claim() as restarted:
        ledger = Ledger(db, restarted)
        ledger.live = True
        with pytest.raises(ProviderError):
            ledger.run(op, op, lambda: pytest.fail("repeated attempt"))
        assert ledger.remaining == 0
        db.publish(restarted, "failed", {}, "failed", outcome="uncertain")


def test_database_error_and_access_limits(api, db, monkeypatch):
    from psycopg import OperationalError

    def offline():
        raise OperationalError("private connection details")

    monkeypatch.setattr(db, "ready", offline)
    response = api.get("/ready")
    assert response.status_code == 503 and "private" not in response.text
    assert post(api, ROOT, {"original": "x" * 17000}).status_code == 413
    assert (
        "access-control-allow-origin"
        not in api.get(ROOT, headers={"Origin": "https://invalid.test"}).headers
    )


def test_persisted_receipt_recovers_after_crash(db, api, monkeypatch):
    from hirescope.offline import FixtureJobs

    path = create(api)
    pending = poll(api, path, db)
    assert answer(api, path, pending, {"kind": "provider", "approve": True}).status_code == 202
    from hirescope.offline import fixture
    from hirescope.runner import Ledger

    with db.claim() as job:
        with db.pool.connection() as conn:
            op = conn.execute(
                "SELECT operation FROM attempts WHERE run_id=%s", (job["id"],)
            ).fetchone()["operation"]
        page = next(iter(fixture("software")[1].pages.values()))
        Ledger(db, job).run(op, op, lambda: page)
    with db.pool.connection() as conn:
        conn.execute(
            "UPDATE research SET lease_until=now()-interval '1 minute' WHERE id=%s", (job["id"],)
        )
    monkeypatch.setattr(FixtureJobs, "fetch", lambda *args: pytest.fail("receipt should be reused"))
    done = poll(api, path, db)
    assert done["analysed"] == 8


def test_demo_cannot_enable_providers_and_zero_budget_blocks_operator(db, api, monkeypatch):
    import secrets

    token = secrets.token_hex(32)
    monkeypatch.setenv("HIRESCOPE_LIVE", "enabled")
    monkeypatch.setenv("HIRESCOPE_OWNER_TOKEN", token)
    for name in ("GEMINI_MODEL", "GEMINI_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        monkeypatch.setenv(name, "fixture")
    payload = {"case": "live", "original": "Data Analyst in Bengaluru"}
    assert post(api, ROOT, payload).status_code == 403
    api.headers["Authorization"] = "Bearer " + token
    result = post(api, ROOT, payload)
    assert result.status_code == 409 and result.json()["code"] == "budget_exhausted"


def test_model_approval_is_single_use_and_bounded(db, api):
    from hirescope.providers import ProviderError
    from hirescope.runner import Ledger

    create(api)
    with db.claim() as job:
        with db.pool.connection() as conn:
            conn.execute("INSERT INTO budget VALUES ('gemini',9)")
        job["input"].update(case="live", gemini_calls=2)
        ledger = Ledger(db, job)
        ledger.authorize("Gemini", "intake", "first")
        with pytest.raises(ProviderError):
            ledger.authorize("Gemini", "intake", "first")
        ledger.authorize("Gemini", "selection", "second")
        job["input"]["model_approval"] = "recovery"
        with pytest.raises(ProviderError, match="Approved model budget exhausted"):
            ledger.authorize("Gemini", "analysis", "third")
        db.publish(job, "failed", {}, "failed", outcome="budget_exhausted")
