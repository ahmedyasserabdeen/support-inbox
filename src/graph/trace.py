"""Run config for one ticket's graph thread: thread id, recursion limit, tags, tracing."""

from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from config.settings import Settings
from src.llm.tracing import get_callbacks, trace_metadata

GRAPH_TAG = "triage-graph"


def run_config(ticket_id: str, settings: Settings) -> RunnableConfig:
    """Config for invoking, inspecting or resuming the thread of `ticket_id`."""
    return RunnableConfig(
        configurable={"thread_id": ticket_id},
        recursion_limit=settings.GRAPH_RECURSION_LIMIT,
        tags=[GRAPH_TAG],
        metadata=trace_metadata(settings, {"ticket_id": ticket_id}),
        callbacks=get_callbacks(settings),
    )
