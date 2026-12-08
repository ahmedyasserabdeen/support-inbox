"""Liveness endpoint at the root path. It never calls the model or any other service."""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from config.settings import Settings
from src import __version__
from src.api.deps import get_app_settings
from src.api.schemas.responses import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness check")
async def health(
    request: Request, settings: Annotated[Settings, Depends(get_app_settings)]
) -> HealthResponse:
    """Report that the process is up, with version, environment and uptime."""
    started_at: float = request.app.state.started_at
    return HealthResponse(
        status="ok",
        service=settings.APP_NAME,
        version=__version__,
        env=settings.APP_ENV,
        uptime_s=round(time.monotonic() - started_at, 3),
    )
