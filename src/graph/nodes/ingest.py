"""ingest: parse and normalize the ticket, truncate long text, flag empty or suspicious input.
No model call."""

from __future__ import annotations

import time
from typing import Any

from pydantic import ValidationError

from config.logger import get_logger
from config.settings import Settings
from src.graph.instrument import NodeFn, logged_node
from src.graph.rules import looks_like_injection, neutralize_delimiters
from src.graph.state import RUN_RESET, TriageState
from src.utils.models import (
    FLAG_EMPTY,
    FLAG_INJECTION,
    FLAG_MALFORMED,
    FLAG_TRUNCATED,
    TICKET_ID_MAX_CHARS,
    Ticket,
)
from src.utils.text import normalize_whitespace

logger = get_logger(__name__)

SUBJECT_MAX_CHARS = 300
UNKNOWN_TICKET_ID = "unknown"


def _parse_ticket(raw: dict[str, Any]) -> tuple[Ticket, bool]:
    """Validate the ticket; a record that fails is salvaged as text and marked malformed."""
    try:
        return Ticket.model_validate(raw), False
    except ValidationError:
        raw_id = str(raw.get("id") or "").strip()[:TICKET_ID_MAX_CHARS] or UNKNOWN_TICKET_ID

        def text(key: str) -> str:
            value = raw.get(key)
            return "" if value is None else str(value)

        return (
            Ticket(
                id=raw_id,
                channel=text("channel"),
                sender=text("from") or text("sender"),
                subject=text("subject"),
                body=text("body"),
            ),
            True,
        )


def make_ingest_node(settings: Settings) -> NodeFn:
    """Factory for the ingest node."""

    @logged_node("ingest")
    async def ingest(state: TriageState) -> dict[str, Any]:
        flags = list(state.get("flags") or [])
        ticket, malformed = _parse_ticket(state.get("ticket") or {})
        if malformed:
            flags.append(FLAG_MALFORMED)

        subject = " ".join(normalize_whitespace(ticket.subject).split())
        body = normalize_whitespace(ticket.body)
        # Detect on the normalized text, so invisible characters cannot split a pattern.
        suspicious = looks_like_injection(f"{subject}\n{body}")
        subject, subject_tags = neutralize_delimiters(subject)
        body, body_tags = neutralize_delimiters(body)

        if suspicious or subject_tags or body_tags:
            flags.append(FLAG_INJECTION)
        if not body:
            flags.append(FLAG_EMPTY)

        if len(subject) > SUBJECT_MAX_CHARS:
            subject = subject[:SUBJECT_MAX_CHARS]
            flags.append(FLAG_TRUNCATED)
        body_budget = max(0, settings.MAX_INPUT_CHARS - len(subject))
        if len(body) > body_budget:
            body = body[:body_budget]
            flags.append(FLAG_TRUNCATED)

        flags = list(dict.fromkeys(flags))
        if flags:
            logger.info("ticket %s flagged: %s", ticket.id, ", ".join(flags))
        normalized = ticket.model_copy(update={"subject": subject, "body": body})
        return {
            **RUN_RESET,
            "ticket": normalized.model_dump(mode="json"),
            "flags": flags,
            "attempts": 0,
            "started_at": time.time(),
            "status": "triaging",
        }

    return ingest
