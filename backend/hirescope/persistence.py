"""One private PostgreSQL schema for the queue, accounting and LangGraph."""

import argparse
import os
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.store.postgres import PostgresStore
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .providers import digest

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


class Problem(Exception):
    def __init__(self, status: int, code: str, message: str, retry=False):
        self.status = status
        self.code = code
        self.message = message
        self.retry = retry
        super().__init__(message)


def model_limit() -> int:
    value = os.getenv("GEMINI_MAX_CALLS_PER_RUN", "16").strip()
    if not value.isascii() or not value.isdecimal() or len(value) > 2 or not 2 <= int(value) <= 50:
        raise Problem(503, "provider_configuration", "Configure a model limit between 2 and 50.")
    return int(value)


def configure(conn):
    conn.execute("SET search_path TO hirescope")
    conn.execute("SET statement_timeout TO '20s'")


class Database:
    def __init__(self, url: str):
        options = conninfo_to_dict(url)
        if options.get("host") not in ("localhost", "127.0.0.1", "::1") and options.get(
            "sslmode"
        ) not in ("require", "verify-ca", "verify-full"):
            raise ValueError("Remote DATABASE_URL requires TLS")
        if options.get("port") == "6543":
            raise ValueError("Use a direct or session pooler connection")
        self.pool = ConnectionPool(
            url,
            open=False,
            min_size=1,
            max_size=5,
            timeout=4,
            configure=configure,
            kwargs={
                "autocommit": True,
                "row_factory": dict_row,
                "prepare_threshold": None,
                "connect_timeout": 4,
            },
        )
        self.saver = PostgresSaver(self.pool)
        self.store = PostgresStore(self.pool)

    def setup(self):
        with self.pool.connection() as conn:
            conn.execute("SELECT pg_advisory_lock(3218001)")
            try:
                conn.execute("CREATE SCHEMA IF NOT EXISTS hirescope")
                conn.execute("REVOKE ALL ON SCHEMA hirescope FROM PUBLIC")
                conn.execute("CREATE TABLE IF NOT EXISTS migrations (version text PRIMARY KEY)")
                for path in sorted(MIGRATIONS.glob("*.sql")):
                    with conn.transaction():
                        if not conn.execute(
                            "SELECT 1 FROM migrations WHERE version=%s", (path.name,)
                        ).fetchone():
                            conn.execute(path.read_text(encoding="utf8"))
                            conn.execute("INSERT INTO migrations VALUES (%s)", (path.name,))
                self.saver.setup()
                self.store.setup()
            finally:
                conn.execute("SELECT pg_advisory_unlock(3218001)")

    def ready(self):
        with self.pool.connection() as conn:
            conn.execute(
                "SELECT 1 FROM research,checkpoints,store,commands,budget,attempts LIMIT 0"
            )

    def get(self, owner, run_id):
        with self.pool.connection() as conn:
            return owned(conn, owner, run_id)

    def history(self, owner, limit, offset):
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT * FROM research WHERE owner=%s ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s",
                (owner, limit, offset),
            ).fetchall()

    def initialize_budget(self, provider: str, amount: int) -> bool:
        """Only insert a missing ledger. Never replace or replenish an existing balance."""
        with self.pool.connection() as conn:
            return bool(
                conn.execute(
                    "INSERT INTO budget VALUES (%s,%s) ON CONFLICT DO NOTHING", (provider, amount)
                ).rowcount
            )

    def balances(self):
        with self.pool.connection() as conn:
            return {r["provider"]: r["remaining"] for r in conn.execute("SELECT * FROM budget")}

    def submit(self, owner, key, body, run_id=None, action="create"):
        fingerprint = digest([action, str(run_id), body])
        prefs = self.preferences(owner) if action == "create" else {}
        with self.pool.connection() as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (owner,))
            previous = conn.execute(
                "SELECT * FROM commands WHERE owner=%s AND key=%s", (owner, key)
            ).fetchone()
            if previous:
                if previous["fingerprint"] != fingerprint:
                    raise Problem(409, "key_conflict", "Use a new key for a different request.")
                return owned(conn, owner, previous["run_id"])
            if action == "create":
                if owner != "operator":
                    # A fresh demo token must not bypass the shared queue limit.
                    conn.execute("SELECT pg_advisory_xact_lock(3218002)")
                    recent = conn.execute(
                        """SELECT count(*) AS n FROM research WHERE owner <> 'operator'
                        AND created_at > now()-interval '1 minute'"""
                    ).fetchone()
                    if recent["n"] >= 60:
                        raise Problem(429, "demo_limit", "Demo busy. Try again in a minute.", True)
                counts = conn.execute(
                    """SELECT count(*) FILTER (WHERE status IN ('processing','queued','waiting')) active,
                    count(*) FILTER (WHERE created_at>now()-interval '1 minute') recent
                    FROM research WHERE owner=%s""",
                    (owner,),
                ).fetchone()
                if counts["active"] >= 5 or counts["recent"] >= 12:
                    raise Problem(
                        429, "research_limit", "Finish active searches or try again later.", True
                    )
                run_id = uuid4()
                if body["case"] == "live":
                    balances = {
                        r["provider"]: r["remaining"] for r in conn.execute("SELECT * FROM budget")
                    }
                    ceiling = min(model_limit(), balances.get("gemini", 0))
                    if not balances.get("adzuna") or ceiling < 2:
                        raise Problem(
                            409, "budget_exhausted", "Insufficient authorised provider allowance."
                        )
                    body = {**body, "gemini_calls": ceiling}
                payload = {
                    **body,
                    "currency": prefs.get("currency", ""),
                    "model_approval": str(uuid4()),
                }
                if body.get("review") is None:
                    payload["review"] = prefs.get("review", False)
                conn.execute(
                    "INSERT INTO research(id,owner,input) VALUES (%s,%s,%s)",
                    (run_id, owner, Jsonb(payload)),
                )
            else:
                row = owned(conn, owner, run_id, lock=True)
                if (
                    row["input"]["case"] == "live"
                    and action != "cancel"
                    and os.getenv("HIRESCOPE_LIVE") != "enabled"
                ):
                    raise Problem(403, "live_disabled", "Live research is disabled.")
                if row["revision"] != body["revision"]:
                    raise Problem(409, "stale_revision", "Refresh the research before continuing.")
                if action == "cancel":
                    if row["status"] not in ("queued", "processing", "waiting"):
                        raise Problem(409, "already_finished", "Research has already finished.")
                    conn.execute(
                        """UPDATE research SET status='cancelled',stage='cancelled',pending=NULL,command=NULL,
                        outcome='cancelled',generation=generation+1,revision=revision+1,updated_at=now() WHERE id=%s""",
                        (run_id,),
                    )
                    conn.execute(
                        "UPDATE attempts SET state='uncertain' WHERE run_id=%s AND state='dispatching'",
                        (run_id,),
                    )
                else:
                    cmd = {"kind": action}
                    if action == "resume":
                        cmd.update(validate_resume(conn, row, body))
                    elif not row["can_retry"]:
                        raise Problem(409, "retry_unavailable", "No unfinished analysis to retry.")
                    else:
                        cmd["checkpoint"] = row["progress"]["checkpoint"]
                        if row["input"]["case"] == "live":
                            ceiling = min(model_limit(), row["input"]["gemini_calls"])
                            if not conn.execute(
                                """SELECT 1 FROM budget WHERE provider='gemini' AND remaining > 0
                                   AND (SELECT count(*) FROM attempts WHERE run_id=%s AND provider='gemini') < %s""",
                                (run_id, ceiling),
                            ).fetchone():
                                raise Problem(
                                    409, "budget_exhausted", "Insufficient Gemini allowance."
                                )
                            payload = {
                                **row["input"],
                                "model_approval": str(uuid4()),
                                "gemini_calls": ceiling,
                            }
                            conn.execute(
                                "UPDATE research SET input=%s WHERE id=%s", (Jsonb(payload), run_id)
                            )
                    conn.execute(
                        """UPDATE research SET status='queued',stage='queued',pending=NULL,command=%s,
                        outcome=NULL,can_retry=false,revision=revision+1,updated_at=now() WHERE id=%s""",
                        (Jsonb(cmd), run_id),
                    )
            conn.execute(
                "INSERT INTO commands VALUES (%s,%s,%s,%s)", (owner, key, fingerprint, run_id)
            )
            return owned(conn, owner, run_id)

    def preferences(self, owner):
        item = self.store.get(("preferences", owner), "defaults")
        return item.value if item else {}

    @contextmanager
    def claim(self):
        with self.pool.connection() as conn:
            with conn.transaction():
                row = conn.execute("""SELECT * FROM research WHERE status='queued' OR
                    (status='processing' AND lease_until<now()) ORDER BY created_at
                    FOR UPDATE SKIP LOCKED LIMIT 1""").fetchone()
                locked = (
                    row
                    and conn.execute(
                        "SELECT pg_try_advisory_lock(hashtextextended(id::text,1)) ok FROM research WHERE id=%s",
                        (row["id"],),
                    ).fetchone()["ok"]
                )
                if locked:
                    row = conn.execute(
                        """UPDATE research SET status='processing',generation=generation+1,
                          lease_until=now()+interval '90 seconds',updated_at=now() WHERE id=%s RETURNING *""",
                        (row["id"],),
                    ).fetchone()
                    conn.execute(
                        "UPDATE attempts SET state='uncertain' WHERE run_id=%s AND state='dispatching'",
                        (row["id"],),
                    )
            try:
                yield row if locked else None
            finally:
                if locked:
                    conn.execute(
                        "SELECT pg_advisory_unlock(hashtextextended(%s,1))", (str(row["id"]),)
                    )

    def publish(
        self, row, stage, progress, status="processing", pending=None, outcome=None, retry=False
    ):
        with self.pool.connection() as conn:
            conn.execute(
                """UPDATE research SET status=%s,stage=%s,progress=%s,pending=%s,outcome=%s,
                can_retry=%s,command=CASE WHEN %s THEN command ELSE NULL END,
                lease_until=now()+interval '90 seconds',updated_at=now(),revision=revision+%s
                WHERE id=%s AND generation=%s AND status='processing' AND lease_until>now()""",
                (
                    status,
                    stage,
                    Jsonb(progress),
                    Jsonb(pending) if pending else None,
                    outcome,
                    retry,
                    status == "processing",
                    int(status != "processing"),
                    row["id"],
                    row["generation"],
                ),
            )


def owned(conn, owner, run_id, lock=False):
    sql = "SELECT * FROM research WHERE id=%s AND owner=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (run_id, owner)).fetchone()
    if not row:
        raise Problem(404, "not_found", "Research not found.")
    return row


def validate_resume(conn, row, body):
    pending = row["pending"]
    if row["status"] != "waiting" or not pending or pending["interrupt_id"] != body["interrupt_id"]:
        raise Problem(409, "stale_interrupt", "Refresh and respond to the current question.")
    answer = body["answer"].copy()
    if answer.pop("kind") != pending["kind"]:
        raise Problem(409, "wrong_action", "Answer the current question.")
    if pending["kind"] == "clarify":
        answer = answer["answers"]
        if set(answer) != {q["field"] for q in pending["questions"]}:
            raise Problem(422, "missing_answers", "Answer each outstanding question.")
    elif pending["kind"] == "plan" and "variants" in answer:
        indices = answer["variants"]
        if (
            indices[0] != 0
            or len(indices) != len(set(indices))
            or any(i < 0 or i >= len(pending["plan"]["queries"]) for i in indices)
        ):
            raise Problem(
                422,
                "invalid_plan",
                "Keep the original query and choose distinct permitted variants.",
            )
    elif pending["kind"] == "provider":
        answer["operation"] = pending["operation"]
        conn.execute(
            """INSERT INTO attempts(run_id,operation,provider,approval,arguments,state)
            VALUES (%s,%s,%s,%s,%s,%s)""",
            (
                row["id"],
                pending["operation"],
                pending["provider"],
                body["interrupt_id"],
                Jsonb(pending["query"]),
                "approved" if answer["approve"] else "declined",
            ),
        )
    return {"interrupt": body["interrupt_id"], "answer": answer}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Initialize the private HireScope schema")
    parser.add_argument("--initial-adzuna", type=int)
    parser.add_argument("--initial-gemini", type=int)
    parser.add_argument("--show-budgets", action="store_true")
    args = parser.parse_args()
    if any(
        not 0 <= n <= 2147483647
        for n in (args.initial_adzuna, args.initial_gemini)
        if n is not None
    ):
        parser.error("Initial balances must be non-negative 32-bit integers.")
    db = Database(os.environ["DATABASE_URL"])
    with db.pool:
        db.setup()
        db.ready()
        for provider, amount in [("adzuna", args.initial_adzuna), ("gemini", args.initial_gemini)]:
            if amount is not None:
                added = db.initialize_budget(provider, amount)
                print(provider, "initialized" if added else "already configured")
        if args.show_budgets:
            balances = db.balances()
            for provider in ("adzuna", "gemini"):
                print(provider, "local allowance:", balances.get(provider, "uninitialized"))
        print("HireScope database ready.")
