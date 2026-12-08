"""FastAPI application factory and the `python -m src.app` entry point.

`create_app` and `src/api/deps.py` form the composition root: the only places that build the
LLM service, the graph and the triage service. Booting makes no model calls.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config.logger import get_logger, setup_logging
from config.settings import Settings, get_settings
from src import __version__
from src.api.deps import require_api_key
from src.api.error_handlers import register_error_handlers
from src.api.middleware import BodySizeLimitMiddleware, RequestContextMiddleware
from src.api.routes import health, tickets
from src.api.routes.ui import mount_ui
from src.graph.builder import build_graph
from src.graph.memory import open_checkpointer
from src.llm.service import LLMService
from src.llm.tracing import flush_tracing
from src.services.data import load_tickets
from src.services.triage import TriageService

logger = get_logger(__name__)


def create_app(settings: Settings | None = None, *, llm: LLMService | None = None) -> FastAPI:
    """Build the app: settings, logging, middleware, routers, error handlers and the lifespan.

    `llm` lets tests inject a service backed by a fake chat model.
    """
    settings = settings or get_settings()
    setup_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "starting %s %s (env=%s, model=%s, review state=%s)",
            settings.APP_NAME,
            __version__,
            settings.APP_ENV,
            settings.LLM_MODEL,
            settings.GRAPH_MEMORY_BACKEND,
        )
        llm_service = llm or LLMService(settings)
        seed = load_tickets(settings.resolve_path(settings.TICKETS_PATH))
        async with open_checkpointer(settings) as checkpointer:
            service = TriageService(
                build_graph(llm_service, settings, checkpointer), settings, seed
            )
            restored = await service.restore_submitted()
            app.state.triage_service = service
            logger.info(
                "review queue ready: %d seeded + %d submitted tickets (no model calls at boot)",
                len(seed),
                restored,
            )
            try:
                yield
            finally:
                await service.aclose()
                await llm_service.aclose()
                flush_tracing()
        logger.info("shutdown complete")

    app = FastAPI(
        title=settings.APP_NAME,
        version=__version__,
        root_path=settings.ROOT_PATH,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.started_at = time.monotonic()

    # Added innermost first: the request-context middleware ends up outermost.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-API-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.MAX_BODY_BYTES)
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)

    app.include_router(health.router)
    app.include_router(
        tickets.router, prefix=settings.API_PREFIX, dependencies=[Depends(require_api_key)]
    )
    mount_ui(app, settings.resolve_path(settings.FRONTEND_DIST))
    return app


app = create_app()


if __name__ == "__main__":
    _settings = get_settings()
    # access_log=False: RequestContextMiddleware already logs one line per request.
    uvicorn.run(
        "src.app:app",
        host=_settings.HOST,
        port=_settings.PORT,
        reload=_settings.RELOAD,
        access_log=False,
    )
