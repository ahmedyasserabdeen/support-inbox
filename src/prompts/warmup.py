"""Warm-up prompt: a tiny call that makes a cold model load before the real triage calls."""

from __future__ import annotations

from langchain_core.messages import BaseMessage, HumanMessage

WARMUP_PROMPT = "Reply with the single word: ready"


def build_warmup_messages() -> list[BaseMessage]:
    """Messages for the warm-up call."""
    return [HumanMessage(content=WARMUP_PROMPT)]
