"""policy: final confidence and escalation from observable signals.

A 3B model's self-reported confidence is poorly calibrated, so it is discounted by what we can
observe:

    confidence = model_confidence
                 x 0.85 ** (attempts - 1)    retries needed before the output was valid
                 x 0.5   if prompt injection is suspected
                 x 0.8   if the text was truncated
                 x 0.8   if the record was malformed
    fallback triage: capped at 0.3

A ticket is escalated when confidence < CONFIDENCE_THRESHOLD, the fallback was used, injection
is suspected, or the category is security. Escalation only sorts and flags the queue; every
ticket still waits for a human.
"""

from __future__ import annotations

import time
from typing import Any

from config.logger import get_logger
from config.settings import Settings
from src.graph.instrument import NodeFn, logged_node
from src.graph.state import TriageState
from src.utils.models import (
    FLAG_INJECTION,
    FLAG_MALFORMED,
    FLAG_TRUNCATED,
    ModelTriage,
    TriageResult,
)

logger = get_logger(__name__)

ATTEMPT_PENALTY = 0.85
INJECTION_FACTOR = 0.5
TRUNCATION_FACTOR = 0.8
MALFORMED_FACTOR = 0.8
FALLBACK_MAX_CONFIDENCE = 0.3
CONFIDENCE_DECIMALS = 3
MS_PER_SECOND = 1000

REASON_FALLBACK = "fallback_used"
REASON_INJECTION = "prompt_injection_suspected"
REASON_SECURITY = "security_category"
REASON_LOW_CONFIDENCE = "low_confidence"


def final_confidence(
    model_confidence: float, *, source: str, attempts: int, flags: list[str]
) -> float:
    """Apply the documented penalties to the model's own confidence."""
    confidence = model_confidence
    if source == "llm":
        confidence *= ATTEMPT_PENALTY ** max(0, attempts - 1)
    if FLAG_INJECTION in flags:
        confidence *= INJECTION_FACTOR
    if FLAG_TRUNCATED in flags:
        confidence *= TRUNCATION_FACTOR
    if FLAG_MALFORMED in flags:
        confidence *= MALFORMED_FACTOR
    if source == "fallback":
        confidence = min(confidence, FALLBACK_MAX_CONFIDENCE)
    return round(min(1.0, max(0.0, confidence)), CONFIDENCE_DECIMALS)


def escalation_reasons(
    *, confidence: float, source: str, flags: list[str], category: str, threshold: float
) -> list[str]:
    """Every reason that applies, in a stable order. Empty means no escalation."""
    reasons = []
    if source == "fallback":
        reasons.append(REASON_FALLBACK)
    if FLAG_INJECTION in flags:
        reasons.append(REASON_INJECTION)
    if category == "security":
        reasons.append(REASON_SECURITY)
    if confidence < threshold:
        reasons.append(REASON_LOW_CONFIDENCE)
    return reasons


def make_policy_node(settings: Settings) -> NodeFn:
    """Factory for the policy node."""

    @logged_node("policy")
    async def policy(state: TriageState) -> dict[str, Any]:
        candidate = ModelTriage.model_validate(state["candidate"])
        source = state.get("source") or "llm"
        flags = list(state.get("flags") or [])
        confidence = final_confidence(
            candidate.confidence, source=source, attempts=state.get("attempts", 0), flags=flags
        )
        reasons = escalation_reasons(
            confidence=confidence,
            source=source,
            flags=flags,
            category=candidate.category,
            threshold=settings.CONFIDENCE_THRESHOLD,
        )
        result = TriageResult.model_validate(
            {
                **candidate.model_dump(),
                "confidence": confidence,
                "escalate": bool(reasons),
                "escalation_reasons": reasons,
                "source": source,
                "flags": flags,
            }
        )
        started_at = state.get("started_at")
        triage_ms = (time.time() - started_at) * MS_PER_SECOND if started_at else 0.0
        logger.info(
            "ticket %s triaged: %s/%s conf=%.2f source=%s escalate=%s",
            state["ticket"]["id"],
            result.category,
            result.priority,
            result.confidence,
            source,
            result.escalate,
        )
        return {
            "triage": result.model_dump(mode="json"),
            "source": source,
            "escalation_reasons": reasons,
            "triage_ms": triage_ms,
            "status": "pending_review",
        }

    return policy
