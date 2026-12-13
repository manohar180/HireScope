"""Durable queue consumer and the request boundary shared by all workers."""

import logging
import os
from threading import Event
from time import monotonic

from langgraph.types import Command
from psycopg import Error as PgError
from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout

from .domain import Page
from .models import Gemini, OfflineModel
from .offline import AS_OF, fixture
from .persistence import Database, model_limit
from .providers import Adzuna, ProviderError, digest
from .workflow import create_graph, initial, recover_analysis

log = logging.getLogger(__name__)


class Ledger:
    def __init__(self, db: Database, row: dict):
        self.db, self.row = db, row
        self.live = row["input"]["case"] == "live"
        self.last_check = 0
        self.stopped = False

    def active(self, conn):
        ok = conn.execute(
            """UPDATE research SET lease_until=now()+interval '90 seconds'
          WHERE id=%s AND owner=%s AND generation=%s AND status='processing'
          AND lease_until>now() RETURNING id""",
            (self.row["id"], self.row["owner"], self.row["generation"]),
        ).fetchone()
        if not ok:
            raise ProviderError("Research cancelled or worker lease expired.")

    def cancelled(self, _):
        if monotonic() - self.last_check > 0.25:
            with self.db.pool.connection() as conn:
                try:
                    self.active(conn)
                except ProviderError:
                    self.stopped = True
            self.last_check = monotonic()
        return self.stopped

    @property
    def remaining(self):
        with self.db.pool.connection() as conn:
            if self.live:
                budget = conn.execute(
                    "SELECT remaining FROM budget WHERE provider='adzuna'"
                ).fetchone()
                return budget["remaining"] if budget else 0
            return conn.execute(
                """SELECT 6-count(*) AS balance FROM attempts
                WHERE run_id=%s AND state NOT IN ('approved','declined')""",
                (self.row["id"],),
            ).fetchone()["balance"]

    def reserve(self, conn, provider):
        if not conn.execute(
            "UPDATE budget SET remaining=remaining-1 WHERE provider=%s AND remaining>0", (provider,)
        ).rowcount:
            raise ProviderError("Request budget exhausted.")

    def authorize(self, provider, purpose, payload_hash):
        if not self.live:
            raise ProviderError("Synthetic run cannot use live services.")
        run = self.row["id"]
        with self.db.pool.connection() as conn, conn.transaction():
            self.active(conn)
            if provider == "Adzuna":
                saved = conn.execute(
                    """UPDATE attempts SET dispatched_at=now() WHERE run_id=%s AND operation=%s
                    AND provider='adzuna' AND state='dispatching' AND dispatched_at IS NULL
                    RETURNING arguments""",
                    (run, purpose),
                ).fetchone()
                if not saved or digest(saved["arguments"]) != payload_hash:
                    raise ProviderError("Request does not match approval.")
                return
            approval = self.row["input"]["model_approval"]
            if conn.execute(
                """SELECT 1 FROM attempts WHERE provider='gemini'
                   AND (receipt->>'retry_at')::numeric > extract(epoch from now()) LIMIT 1"""
            ).fetchone():
                raise ProviderError("Gemini rate limit cooldown is active.")
            count = conn.execute(
                "SELECT count(*) AS used FROM attempts WHERE run_id=%s AND provider='gemini'",
                (run,),
            ).fetchone()["used"]
            if count >= min(model_limit(), self.row["input"]["gemini_calls"]):
                raise ProviderError("Approved model budget exhausted.")
            operation = digest([purpose, payload_hash, approval])
            if not conn.execute(
                """INSERT INTO attempts(run_id,operation,approval,provider,arguments,state)
                VALUES (%s,%s,%s,'gemini',%s,'dispatching') ON CONFLICT DO NOTHING""",
                (
                    run,
                    operation,
                    operation,
                    Jsonb({"purpose": purpose, "digest": payload_hash, "approval": approval}),
                ),
            ).rowcount:
                raise ProviderError("Model attempt already reserved.")
            self.reserve(conn, "gemini")
            self.model_attempt = count + 1
            return operation

    def settle(self, operation, state, receipt=None):
        if receipt and "category" in receipt:
            receipt = dict(receipt, run_attempt=self.model_attempt)
            if state != "received":
                log.warning("Research %s Gemini %s", self.row["id"], receipt)
        with self.db.pool.connection() as conn:
            conn.execute(
                """UPDATE attempts SET state=%s,receipt=%s
              WHERE run_id=%s AND operation=%s AND state='dispatching'""",
                (state, Jsonb(receipt) if receipt else None, self.row["id"], operation),
            )

    def run(self, operation, approved, fn):
        run = self.row["id"]
        with self.db.pool.connection() as conn, conn.transaction():
            self.active(conn)
            entry = conn.execute(
                "SELECT * FROM attempts WHERE run_id=%s AND operation=%s FOR UPDATE",
                (run, operation),
            ).fetchone()
            if (
                not entry
                or approved != operation
                or entry["provider"] != ("adzuna" if self.live else "synthetic")
            ):
                raise ProviderError("Exact provider approval required.")
            if entry["state"] == "received":
                return Page.model_validate(entry["receipt"])
            if entry["state"] != "approved":
                raise ProviderError("Attempt already claimed. Delivery may be uncertain.")
            if self.live:
                self.reserve(conn, "adzuna")
            conn.execute(
                "UPDATE attempts SET state='dispatching' WHERE run_id=%s AND operation=%s",
                (run, operation),
            )
        try:
            page = fn()
        except ProviderError as exc:
            self.settle(operation, "failed" if "HTTP " in str(exc) else "uncertain")
            raise
        self.settle(operation, "received", page.model_dump(mode="json"))
        return page


class RecoveryDemo(OfflineModel):
    def analyse(self, posts):
        raise ProviderError("Simulated analysis interruption.")


def components(row, ledger):
    data = row["input"]
    if ledger.live:
        if os.getenv("HIRESCOPE_LIVE") != "enabled":
            raise ProviderError("External services are disabled.")
        return (
            Gemini(
                os.environ["GEMINI_MODEL"],
                os.environ["GEMINI_API_KEY"],
                ledger.authorize,
                settle=ledger.settle,
            ),
            Adzuna(
                os.environ["ADZUNA_APP_ID"],
                os.environ["ADZUNA_APP_KEY"],
                authorise=ledger.authorize,
            ),
        )
    case = data["case"]
    retry = (row["command"] or {}).get("kind") == "retry"
    model = RecoveryDemo() if case == "recovery" and not retry else OfflineModel()
    return model, fixture("software" if case == "recovery" else case)[1]


def progress(state):
    return {
        "request": state.get("request"),
        "retrieved": sum(h["received"] for h in state.get("history", [])),
        "analysed": len(state.get("analyses", {})),
        "confirmed": sum(d["status"] == "confirmed" for d in state.get("decisions", {}).values()),
    }


def execute(db: Database, row: dict):
    ledger = Ledger(db, row)
    model, jobs = components(row, ledger)
    graph = create_graph(model, jobs, ledger, checkpointer=db.saver, cancelled=ledger.cancelled)
    config = {"configurable": {"thread_id": str(row["id"])}}
    snapshot = graph.get_state(config)
    cmd = row["command"] or {}
    data = row["input"]
    start = None
    if not snapshot.values and not snapshot.next:
        start = initial(
            data["original"],
            row["created_at"] if ledger.live else AS_OF,
            target=data["target"],
            review=data["review"],
        )
        start["currency_preference"] = data["currency"]
    elif snapshot.interrupts:
        pause = snapshot.interrupts[0]
        if pause.id == cmd.get("interrupt"):
            start = Command(resume={pause.id: cmd["answer"]})
    elif (
        cmd.get("kind") == "retry"
        and not snapshot.next
        and snapshot.config["configurable"]["checkpoint_id"] == cmd["checkpoint"]
    ):
        recover_analysis(graph, config)
    if start is not None or (snapshot.next and not snapshot.interrupts):
        for event in graph.stream(start, config, stream_mode="values", durability="sync"):
            if ledger.cancelled(None):
                return
            if "original" in event:
                db.publish(row, event.get("stage", "interpret"), progress(event))
    snapshot = graph.get_state(config)
    values = snapshot.values
    counts = progress(values)
    if snapshot.interrupts:
        pause = snapshot.interrupts[0]
        db.publish(
            row, pause.value["kind"], counts, "waiting", {"interrupt_id": pause.id, **pause.value}
        )
        return
    outcome = values.get("outcome", "execution_failed")
    if outcome == "provider_failed":
        failures = " ".join(values["limitations"])
        if any("budget exhausted" in limit.lower() for limit in values["limitations"]):
            outcome = "budget_exhausted"
        elif any("uncertain" in limit.lower() for limit in values["limitations"]):
            outcome = "uncertain"
        elif "HTTP 429" in failures:
            outcome = "provider_rate"
        elif "HTTP 401" in failures or "HTTP 403" in failures:
            outcome = "provider_auth"
        elif "HTTP 400" in failures:
            outcome = "provider_rejected"
    retry = any(
        d["status"] == "unanalysed" or (d["status"] == "confirmed" and i not in values["analyses"])
        for i, d in values["decisions"].items()
    )
    if retry:
        counts["checkpoint"] = snapshot.config["configurable"]["checkpoint_id"]
    if values.get("report"):
        status = "completed" if outcome == "completed" else "limited"
    elif outcome in ("insufficient_evidence", "declined"):
        status = "limited"
    else:
        status = "failed"
    db.publish(row, status, counts, status, outcome=outcome, retry=retry)


def tick(db):
    with db.claim() as row:
        if not row:
            return False
        try:
            execute(db, row)
        except (PgError, PoolTimeout):
            raise
        except Exception as exc:
            log.error("Research %s interrupted (%s)", row["id"], type(exc).__name__)
            db.publish(row, "failed", row["progress"], "failed", outcome="execution_failed")
        return True


def run(db: Database, stop: Event):
    while not stop.is_set():
        try:
            if not tick(db):
                stop.wait(0.5)
        except Exception as exc:
            log.error("Worker unavailable (%s)", type(exc).__name__)
            stop.wait(3)
