"""finalize: record the reviewer's decision and the final reply. It never sends anything."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from config.logger import get_logger
from src.graph.instrument import NodeFn, logged_node
from src.graph.state import TriageState
from src.utils.models import ReviewDecision, TriageResult

logger = get_logger(__name__)


def make_finalize_node() -> NodeFn:
    """Factory for the finalize node."""

    @logged_node("finalize")
    async def finalize(state: TriageState) -> dict[str, Any]:
        review = ReviewDecision.model_validate(state["review"])
        triage = TriageResult.model_validate(state["triage"])
        approved = review.action == "approve"
        status = "approved" if approved else "rejected"
        logger.info(
            "ticket %s %s (reply edited: %s)",
            state["ticket"]["id"],
            status,
            review.edited_reply is not None,
        )
        return {
            "status": status,
            "final_category": review.category or triage.category,
            "final_priority": review.priority or triage.priority,
            "final_reply": (review.edited_reply or triage.suggested_reply) if approved else None,
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
        }

    return finalize
