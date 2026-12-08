"""Node instrumentation: entry, exit and duration logs (ids and timings only, never text)."""

from __future__ import annotations

import functools
import time
from collections.abc import Awaitable, Callable
from typing import Any

from config.logger import get_logger
from src.graph.state import TriageState

logger = get_logger("src.graph.nodes")

NodeFn = Callable[[TriageState], Awaitable[dict[str, Any]]]


def logged_node(name: str) -> Callable[[NodeFn], NodeFn]:
    """Log a node's start and its duration on normal exit. Exceptions (including LangGraph's
    interrupt signal) pass through untouched."""

    def decorate(node: NodeFn) -> NodeFn:
        @functools.wraps(node)
        async def wrapper(state: TriageState) -> dict[str, Any]:
            ticket_id = (state.get("ticket") or {}).get("id", "?")
            logger.debug("node %s start (ticket=%s)", name, ticket_id)
            started = time.perf_counter()
            update = await node(state)
            logger.debug(
                "node %s done in %.1f ms (ticket=%s)",
                name,
                (time.perf_counter() - started) * 1000,
                ticket_id,
            )
            return update

        return wrapper

    return decorate
