"""validate: extract the JSON object, fix only unambiguous slips, validate, run the reply guard."""

from __future__ import annotations

import re
import time
from typing import Any

from pydantic import ValidationError

from src.graph.instrument import NodeFn, logged_node
from src.graph.reply_guard import check_reply
from src.graph.state import TriageState
from src.utils.json_extract import JsonExtractionError, extract_json_object
from src.utils.models import ModelTriage

_PERCENT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
_SEPARATORS = re.compile(r"[\s-]+")
ERROR_MAX_CHARS = 300
MAX_REPORTED_ERRORS = 3
PERCENT_SCALE = 100.0
CUT_OFF_ERROR = "the answer was cut off at the token limit; return a shorter JSON object"


class OutputRejected(ValueError):
    """The output parsed but must not be used. The message is one line for the retry prompt."""


def normalize_model_output(data: dict[str, Any]) -> dict[str, Any]:
    """Deterministic fixes for unambiguous slips only: enum case and whitespace,
    `feature request` -> `feature_request`, a multi-line summary joined into one line and a
    percentage confidence such as "85%". Everything else is left for validation to reject."""
    fixed = dict(data)
    for key in ("category", "priority"):
        value = fixed.get(key)
        if isinstance(value, str):
            value = value.strip().lower()
            fixed[key] = _SEPARATORS.sub("_", value) if key == "category" else value
    confidence = fixed.get("confidence")
    if isinstance(confidence, str):
        match = _PERCENT.fullmatch(confidence.strip())
        if match and float(match.group(1)) <= PERCENT_SCALE:
            fixed["confidence"] = float(match.group(1)) / PERCENT_SCALE
    summary = fixed.get("summary")
    if isinstance(summary, str):
        fixed["summary"] = " ".join(summary.split())
    return fixed


def summarize_validation_error(exc: ValidationError) -> str:
    """The first few Pydantic errors as one short line, e.g. `confidence: Field required`."""
    parts = []
    for error in exc.errors()[:MAX_REPORTED_ERRORS]:
        location = ".".join(str(item) for item in error["loc"]) or "output"
        parts.append(f"{location}: {error['msg']}")
    line = "; ".join(parts)
    return line if len(line) <= ERROR_MAX_CHARS else line[: ERROR_MAX_CHARS - 3] + "..."


def ticket_text(state: TriageState) -> str:
    """Everything the customer sent: subject, body and sender address."""
    ticket = state.get("ticket") or {}
    return "\n".join(str(ticket.get(key) or "") for key in ("subject", "body", "sender"))


def make_validate_node() -> NodeFn:
    """Factory for the validate node."""

    @logged_node("validate")
    async def validate(state: TriageState) -> dict[str, Any]:
        attempt = state.get("attempts", 0)
        guard_hits: list[str] = []
        guard_ms = 0.0
        try:
            try:
                data = extract_json_object(state.get("raw_output"))
            except JsonExtractionError:
                if state.get("finish_reason") == "length":
                    raise OutputRejected(CUT_OFF_ERROR) from None
                raise
            triage = ModelTriage.model_validate(normalize_model_output(data))
            started = time.perf_counter()
            broken = check_reply(
                triage.suggested_reply, triage.category, ticket_text=ticket_text(state)
            )
            guard_ms = (time.perf_counter() - started) * 1000
            if broken:
                guard_hits = [rule.name for rule in broken]
                raise OutputRejected(broken[0].message)
        except JsonExtractionError as exc:
            error = str(exc)
        except ValidationError as exc:
            error = summarize_validation_error(exc)
        except OutputRejected as exc:
            error = str(exc)
        else:
            return {
                "candidate": triage.model_dump(mode="json"),
                "last_error": None,
                "guard_ms": guard_ms,
            }
        return {
            "candidate": None,
            "last_error": error,
            "errors": [f"attempt {attempt}: {error}"],
            "invalid_outputs": 1,
            "guard_hits": guard_hits,
            "guard_ms": guard_ms,
        }

    return validate
