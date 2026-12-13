"""Serve the synthetic React workspace and API on one origin."""

import os
from pathlib import Path

from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .api import create_app
from .persistence import Database


def create_demo():
    private = (
        "HIRESCOPE_OWNER_TOKEN",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "ADZUNA_APP_ID",
        "ADZUNA_APP_KEY",
    )
    if os.getenv("HIRESCOPE_LIVE", "disabled") != "disabled" or any(os.getenv(k) for k in private):
        raise RuntimeError(
            "Disable live mode and remove private credentials from the demo service."
        )
    if not os.getenv("DEMO_DATABASE_URL"):
        raise RuntimeError("Set DEMO_DATABASE_URL to a separate demo PostgreSQL database.")
    web = Path(__file__).resolve().parents[2] / "web" / "build" / "demo"
    if not (web / "index.html").is_file():
        raise RuntimeError("Run npm run build:demo in web before starting the demo.")
    app = create_app(Database(os.environ["DEMO_DATABASE_URL"]), initialize=True)
    app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

    @app.get("/mark.svg", include_in_schema=False)
    def mark():
        return FileResponse(web / "mark.svg")

    @app.get("/operator", include_in_schema=False)
    def home():
        return RedirectResponse("/")

    @app.get("/", include_in_schema=False)
    @app.get("/history", include_in_schema=False)
    @app.get("/settings", include_in_schema=False)
    @app.get("/research/{id}", include_in_schema=False)
    def workspace():
        return FileResponse(web / "index.html", headers={"Cache-Control": "no-cache"})

    return app
