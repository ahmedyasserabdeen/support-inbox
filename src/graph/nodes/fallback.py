"""fallback: rule-based triage when the input is empty or the model output stays unusable."""

from __future__ import annotations

from typing import Any

from config.logger import get_logger
from src.graph.instrument import NodeFn, logged_node
from src.graph.rules import fallback_triage
from src.graph.state import TriageState
from src.utils.models import FLAG_EMPTY

logger = get_logger(__name__)

REASON_EMPTY = "empty_input"
REASON_MODEL_ERROR = "model_error"
REASON_INVALID_OUTPUT = "invalid_output"


def fallback_reason(state: TriageState) -> str:
    """Why the fallback ran, as `<code>: <detail>`."""
    if FLAG_EMPTY in (state.get("flags") or []):
        return f"{REASON_EMPTY}: the message body is empty"
    if state.get("llm_error"):
        return f"{REASON_MODEL_ERROR}: {state['llm_error']}"
    attempts = state.get("attempts", 0)
    last_error = state.get("last_error")
    return f"{REASON_INVALID_OUTPUT}: still invalid after {attempts} attempts ({last_error})"


def make_fallback_node() -> NodeFn:
    """Factory for the fallback node."""

    @logged_node("fallback")
    async def fallback(state: TriageState) -> dict[str, Any]:
        ticket = state["ticket"]
        result = fallback_triage(ticket.get("subject", ""), ticket.get("body", ""))
        reason = fallback_reason(state)
        logger.info("ticket %s -> fallback (%s)", ticket["id"], reason.split(":", 1)[0])
        return {
            "candidate": {
                "category": result.category,
                "priority": result.priority,
                "summary": result.summary,
                "suggested_reply": result.suggested_reply,
                "confidence": result.confidence,
            },
            "source": "fallback",
            "fallback_reason": reason,
        }

    return fallback
