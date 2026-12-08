"""human_review: pause for a reviewer with `interrupt()`; resumed by `Command(resume=decision)`.

The node runs again from the top when resumed, so nothing happens before `interrupt()`.
"""

from __future__ import annotations

from typing import Any

from langgraph.types import interrupt

from src.graph.instrument import NodeFn, logged_node
from src.graph.state import TriageState
from src.utils.models import ReviewDecision


def make_human_review_node() -> NodeFn:
    """Factory for the human_review node."""

    @logged_node("human_review")
    async def human_review(state: TriageState) -> dict[str, Any]:
        decision = interrupt(
            {
                "ticket_id": state["ticket"]["id"],
                "triage": state["triage"],
                "flags": state.get("flags", []),
                "escalation_reasons": state.get("escalation_reasons", []),
            }
        )
        review = ReviewDecision.model_validate(decision)
        return {"review": review.model_dump(mode="json")}

    return human_review
