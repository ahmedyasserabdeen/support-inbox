"""Composition root for request handlers: shared objects come from `app.state`."""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Depends, Header, Request

from config.settings import Settings
from src.services.triage import TriageService
from src.utils.exceptions import UnauthorizedError


def get_app_settings(request: Request) -> Settings:
    """Settings the app was created with."""
    return request.app.state.settings


def get_triage_service(request: Request) -> TriageService:
    """The triage service built in the lifespan."""
    return request.app.state.triage_service


async def require_api_key(
    settings: Annotated[Settings, Depends(get_app_settings)],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
) -> None:
    """Check X-API-Key when API_KEYS is set; an empty API_KEYS disables auth."""
    keys = settings.api_keys
    if not keys:
        return
    supplied = (x_api_key or "").encode()
    if not any(secrets.compare_digest(supplied, key.encode()) for key in keys):
        raise UnauthorizedError("missing or invalid API key")
