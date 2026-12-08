"""Graph state: plain JSON-serializable values only, so the checkpointer never pickles classes.

Nodes re-validate what they read with the Pydantic models in `src.utils.models`.

Per-attempt fields accumulate within one run (errors, guard hits, timings). They must describe
only the current run when a thread is triaged again, so their reducers treat an update of `None`
as "start over"; `ingest` sends that reset (see `RUN_RESET`) at the start of every run.
"""

from __future__ import annotations

from typing import Annotated, Any, TypedDict


def accumulate_list(current: list[str] | None, update: list[str] | None) -> list[str]:
    """Append this update's entries; `None` resets the list for a new run."""
    if update is None:
        return []
    return [*(current or []), *update]


def accumulate_number(current: float | None, update: float | None) -> float:
    """Add this update; `None` resets the total for a new run."""
    if update is None:
        return 0
    return (current or 0) + update


class TriageState(TypedDict, total=False):
    """State of one ticket's thread (thread_id = ticket id)."""

    # ingest
    ticket: dict[str, Any]  # normalized Ticket
    flags: list[str]
    started_at: float  # epoch seconds, for triage_ms
    status: str  # triaging -> pending_review -> approved | rejected
    # triage / validate loop
    attempts: int
    raw_output: str | None
    finish_reason: str | None
    llm_error: str | None
    last_error: str | None
    errors: Annotated[list[str], accumulate_list]
    invalid_outputs: Annotated[int, accumulate_number]
    guard_hits: Annotated[list[str], accumulate_list]
    guard_ms: Annotated[float, accumulate_number]
    llm_latency_ms: Annotated[float, accumulate_number]
    candidate: dict[str, Any] | None  # validated ModelTriage awaiting policy
    # fallback / policy
    source: str | None
    fallback_reason: str | None
    triage: dict[str, Any] | None  # TriageResult
    escalation_reasons: list[str]
    triage_ms: float | None
    # human review / finalize
    review: dict[str, Any] | None  # ReviewDecision
    final_category: str | None
    final_priority: str | None
    final_reply: str | None
    reviewed_at: str | None


# Sent by `ingest` at the start of every run so nothing carries over from an earlier run.
RUN_RESET: dict[str, Any] = {
    "errors": None,
    "invalid_outputs": None,
    "guard_hits": None,
    "guard_ms": None,
    "llm_latency_ms": None,
    "raw_output": None,
    "finish_reason": None,
    "llm_error": None,
    "last_error": None,
    "candidate": None,
    "source": None,
    "fallback_reason": None,
    "triage": None,
    "escalation_reasons": [],
    "triage_ms": None,
    "review": None,
    "final_category": None,
    "final_priority": None,
    "final_reply": None,
    "reviewed_at": None,
}
