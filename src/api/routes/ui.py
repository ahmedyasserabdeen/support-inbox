"""Serve the built review UI (frontend/dist) on the API's port, or explain how to build it."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from config.logger import get_logger

logger = get_logger(__name__)

UI_NOT_BUILT_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Support Inbox Review</title></head>
<body style="font-family: system-ui, sans-serif; max-width: 40rem; margin: 3rem auto;">
<h1>The review UI is not built yet</h1>
<p>The API is running. Build the UI once with <code>make frontend-build</code>
(needs Node.js and npm), then restart <code>make run</code>.</p>
<p>API documentation: <a href="docs">/docs</a>. Health: <a href="health">/health</a>.</p>
</body></html>
"""


def mount_ui(app: FastAPI, dist: Path) -> bool:
    """Serve `dist` at `/` when it holds a build; otherwise serve a short how-to page.

    Must run after the API routers are included, so `/api/...` and `/health` win.
    Returns whether the built UI is served.
    """
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="ui")
        return True

    @app.get("/", include_in_schema=False, response_class=HTMLResponse)
    async def ui_not_built() -> str:
        return UI_NOT_BUILT_PAGE

    logger.info("review UI not built (%s missing): serving the API only", dist / "index.html")
    return False
