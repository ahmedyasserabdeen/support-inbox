"""triage: the one model call per attempt. A retry carries the previous validation error."""

from __future__ import annotations

from typing import Any

from src.graph.instrument import NodeFn, logged_node
from src.graph.state import TriageState
from src.llm.service import LLMService
from src.prompts.triage import PROMPT_VERSION, build_triage_messages
from src.utils.exceptions import LLMError

RAW_OUTPUT_MAX_CHARS = 8000


def make_triage_node(llm: LLMService) -> NodeFn:
    """Factory for the triage node."""

    @logged_node("triage")
    async def triage(state: TriageState) -> dict[str, Any]:
        ticket = state["ticket"]
        attempt = state.get("attempts", 0) + 1
        messages = build_triage_messages(
            channel=ticket.get("channel", ""),
            subject=ticket.get("subject", ""),
            body=ticket.get("body", ""),
            previous_error=state.get("last_error"),
        )
        try:
            response = await llm.complete(
                messages,
                metadata={
                    "ticket_id": ticket["id"],
                    "attempt": attempt,
                    "prompt_version": PROMPT_VERSION,
                },
            )
        except LLMError as exc:
            reason = f"{exc.code}: {exc.message}"
            return {
                "attempts": attempt,
                "llm_error": reason,
                "raw_output": None,
                "finish_reason": None,
                "errors": [f"attempt {attempt}: {reason}"],
            }
        return {
            "attempts": attempt,
            "llm_error": None,
            "raw_output": response.text[:RAW_OUTPUT_MAX_CHARS],
            "finish_reason": response.finish_reason,
            "llm_latency_ms": response.latency_ms,
        }

    return triage
