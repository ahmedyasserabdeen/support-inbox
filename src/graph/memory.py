"""Checkpointer factory: SQLite (default, survives restarts) or in-memory (tests and eval).

SQLite uses one AsyncSqliteSaver on a single shared aiosqlite connection for the whole process;
the saver's asyncio lock serializes every read and write, so concurrent triage is safe.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from config.logger import get_logger
from config.settings import Settings

logger = get_logger(__name__)


@asynccontextmanager
async def open_checkpointer(
    settings: Settings, backend: Literal["memory", "sqlite"] | None = None
) -> AsyncIterator[BaseCheckpointSaver]:
    """Open the checkpointer for `backend` (default: GRAPH_MEMORY_BACKEND) and close it after."""
    backend = backend or settings.GRAPH_MEMORY_BACKEND
    if backend == "memory":
        yield InMemorySaver()
        return
    path = settings.resolve_path(settings.GRAPH_MEMORY_URL)
    path.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(path)) as saver:
        await saver.setup()
        logger.info("review state stored in %s", path.name)
        yield saver
