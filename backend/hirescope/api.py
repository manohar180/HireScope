"""FastAPI boundary for polling and durable commands."""

import hashlib
import logging
import os
import re
import secrets
from contextlib import asynccontextmanager
from threading import Event, Thread
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import Error as PgError
from psycopg_pool import PoolTimeout

from .contracts import (
    Error,
    Preferences,
    Resume,
    Revision,
    Start,
    Status,
    Token,
    status_view,
)
from .domain import MarketBrief
from .offline import fixture
from .persistence import Database, Problem
from .report import current_brief, markdown, recheck_empty
from .runner import run

Key = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\w.-]+$")
]
auth = HTTPBearer(auto_error=False)


def owner(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(auth)]):
    token = credentials.credentials if credentials else ""
    private = os.getenv("HIRESCOPE_OWNER_TOKEN", "")
    if len(private) >= 32 and secrets.compare_digest(token.encode(), private.encode()):
        return "operator"
    if re.fullmatch(r"demo_[a-f0-9]{64}", token):
        return hashlib.sha256(token.encode()).hexdigest()
    raise Problem(401, "unauthorised", "Supply your research session token.")


Owner = Annotated[str, Depends(owner)]


def error(status, code, message, retry=False):
    return JSONResponse(
        Error(code=code, message=message, retryable=retry).model_dump(), status_code=status
    )


def create_app(database=None, *, worker=True, initialize=False):
    @asynccontextmanager
    async def lifespan(app):
        # HTTPX logs complete request URLs, including provider query credentials.
        for logger in ("httpx", "httpcore", "httpx2", "httpcore2"):
            logging.getLogger(logger).setLevel(logging.WARNING)
        if app.state.db is None and os.getenv("DATABASE_URL"):
            app.state.db = Database(os.environ["DATABASE_URL"])
        db = app.state.db
        stop = Event()
        thread = None
        try:
            if db:
                db.pool.open()
                if initialize:
                    db.setup()
                    db.ready()
                if worker:
                    thread = Thread(target=run, args=(db, stop), name="research-consumer")
                    thread.start()
            yield
        finally:
            stop.set()
            if thread:
                thread.join()
            if db:
                db.pool.close()

    app = FastAPI(title="HireScope", version="1.0", lifespan=lifespan)
    app.state.db = database
    origins = os.getenv("FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(
        ","
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[s.strip() for s in origins if s.strip() != "*"],
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Authorization", "Idempotency-Key", "Content-Type"],
    )

    @app.middleware("http")
    async def limits(request: Request, call_next):
        if request.method in ("POST", "PUT"):
            length = request.headers.get("content-length", "")
            if (
                not length.isdecimal()
                or len(length) > 6
                or int(length) > 16384
                or request.headers.get("transfer-encoding")
            ):
                return error(413, "size_limit", "Supply a request of at most 16 KiB.")
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(Problem)
    async def problem_handler(_, exc):
        return error(exc.status, exc.code, exc.message, exc.retry)

    @app.exception_handler(RequestValidationError)
    async def validation(_, exc):
        fields = ", ".join(
            str(e["loc"][-1])
            for e in exc.errors()[:4]
            if e["loc"]
            and e["loc"][-1]
            in {
                "original",
                "target",
                "case",
                "answer",
                "revision",
                "interrupt_id",
                "id",
                "Idempotency-Key",
                "currency",
            }
        )
        return error(
            422,
            "invalid_request",
            "Check the submitted fields" + (f" ({fields})." if fields else "."),
        )

    @app.exception_handler(PgError)
    @app.exception_handler(PoolTimeout)
    async def unavailable(_, exc):
        return error(
            503, "database_unavailable", "Storage unavailable. Retry with the same key.", True
        )

    @app.exception_handler(Exception)
    async def unexpected(_, exc):
        logging.getLogger(__name__).error("Request failed (%s)", type(exc).__name__)
        return error(500, "internal_error", "Research service unavailable. Refresh status.", True)

    def storage() -> Database:
        if not app.state.db:
            raise Problem(503, "database_unavailable", "Configure and initialise PostgreSQL.", True)
        return app.state.db

    @app.get("/health")
    def health() -> dict[str, bool]:
        return {"healthy": True}

    @app.get("/ready")
    def ready() -> dict[str, bool]:
        storage().ready()
        return {"ready": True}

    router = APIRouter(
        prefix="/api/v1",
        responses={code: {"model": Error} for code in (401, 403, 404, 409, 413, 422, 429, 503)},
    )

    @router.post("/demo-session")
    def demo() -> Token:
        return Token(token="demo_" + secrets.token_hex(32))

    @router.post("/research", status_code=202)
    def start(data: Start, user: Owner, key: Key) -> Status:
        if data.case == "live":
            if user != "operator" or os.getenv("HIRESCOPE_LIVE") != "enabled":
                raise Problem(
                    403, "live_disabled", "Live research requires an authorised operator."
                )
            if not data.original:
                raise Problem(422, "invalid_request", "Enter a role and location.")
            if not all(
                os.getenv(k, "").strip()
                for k in ("GEMINI_MODEL", "GEMINI_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY")
            ):
                raise Problem(
                    503, "provider_configuration", "Live provider configuration is incomplete."
                )
            data.target = data.target or 30
        else:
            text, _, target = fixture("software" if data.case == "recovery" else data.case)
            data.original = data.original or text
            data.target = data.target or target
        return status_view(storage().submit(user, key, data.model_dump()))

    @router.get("/research")
    def history(
        user: Owner, limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0)
    ) -> list[Status]:
        return [status_view(row) for row in storage().history(user, limit, offset)]

    def saved_page(db, row):
        if row["outcome"] in ("declined", "insufficient_evidence") and row["progress"].get(
            "retrieved", 0
        ):
            checkpoint = db.saver.get({"configurable": {"thread_id": str(row["id"])}})
            if checkpoint:
                return recheck_empty(checkpoint["channel_values"])
        return None

    @router.get("/research/{id}")
    def status(id: UUID, user: Owner) -> Status:
        db = storage()
        row = db.get(user, id)
        view = status_view(row)
        if saved := saved_page(db, row):
            view.request, decisions, brief = saved
            if brief:
                view.confirmed = brief.coverage.confirmed
                view.actions.append("report")
                view.outcome = "limited"
                view.issue = None
                view.message = "Brief prepared from saved advertisements."
            elif decisions:
                uncertain = sum(d.status == "uncertain" for d in decisions.values())
                excluded = sum(d.status == "irrelevant" for d in decisions.values())
                view.message = (
                    f"No relevant ads confirmed. {uncertain} uncertain · {excluded} excluded."
                )
                if view.request.seniority and uncertain:
                    view.message += f" Keep the {view.request.seniority} requirement or edit the request to include other levels."
                if view.issue:
                    view.issue.message = view.message
        return view

    @router.post("/research/{id}/resume", status_code=202)
    def resume(id: UUID, data: Resume, user: Owner, key: Key) -> Status:
        return status_view(
            storage().submit(user, key, data.model_dump(exclude_none=True), id, "resume")
        )

    @router.post("/research/{id}/cancel")
    def cancel(id: UUID, data: Revision, user: Owner, key: Key) -> Status:
        return status_view(storage().submit(user, key, data.model_dump(), id, "cancel"))

    @router.post("/research/{id}/retry-analysis", status_code=202)
    def retry(id: UUID, data: Revision, user: Owner, key: Key) -> Status:
        return status_view(storage().submit(user, key, data.model_dump(), id, "retry"))

    @router.get("/research/{id}/report")
    def report(id: UUID, user: Owner) -> MarketBrief:
        db = storage()
        row = db.get(user, id)
        if saved := saved_page(db, row):
            _, _, brief = saved
            if brief:
                return brief
        if row["outcome"] not in ("limited", "completed"):
            raise Problem(409, "report_unavailable", "Check research status for the next action.")
        checkpoint = db.saver.get({"configurable": {"thread_id": str(id)}})
        return current_brief(checkpoint["channel_values"])

    @router.get("/research/{id}/export/json", response_model=MarketBrief)
    def export_json(id: UUID, user: Owner):
        return Response(
            report(id, user).model_dump_json(indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="hirescope-{id}.json"'},
        )

    @router.get("/research/{id}/export/markdown", response_class=PlainTextResponse)
    def export_markdown(id: UUID, user: Owner):
        return Response(
            markdown(report(id, user)),
            media_type="text/markdown",
            headers={"Content-Disposition": f'attachment; filename="hirescope-{id}.md"'},
        )

    @router.get("/preferences")
    def preferences(user: Owner) -> Preferences:
        return Preferences(**storage().preferences(user))

    @router.put("/preferences")
    def save_preferences(user: Owner, data: Preferences) -> Preferences:
        storage().store.put(("preferences", user), "defaults", data.model_dump())
        return data

    app.include_router(router)
    return app


app = create_app()
