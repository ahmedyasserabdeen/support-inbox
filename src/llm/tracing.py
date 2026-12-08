"""Tracing hook for model calls.

TRACING_PROVIDER=none (the only value today) returns no callbacks. The hook stays in every model
call so a provider such as Langfuse can be added here later without touching callers.
"""

from __future__ import annotations

from typing import Any

from langchain_core.callbacks import BaseCallbackHandler

from config.logger import request_id_ctx
from config.settings import Settings


def get_callbacks(settings: Settings) -> list[BaseCallbackHandler]:
    """Callbacks for the configured provider. `none` is the only provider today, so: none."""
    del settings  # the provider switch goes here once a second provider exists
    return []


def trace_metadata(settings: Settings, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Metadata attached to every model call: service, request id and caller-supplied ids."""
    metadata: dict[str, Any] = {"service": settings.APP_NAME, "request_id": request_id_ctx.get()}
    if extra:
        metadata.update(extra)
    return metadata


def flush_tracing() -> None:
    """Flush pending traces on shutdown. Nothing to flush while tracing is off."""
