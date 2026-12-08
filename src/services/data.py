"""Load data/tickets.json and data/labels.json through Pydantic, tolerating messy records.

A malformed ticket is salvaged (whatever text it has), flagged and still triaged; it never
breaks the load. A malformed label is skipped with a warning: labels are ground truth and are
never repaired or invented.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from config.logger import get_logger
from src.utils.exceptions import DataFileError
from src.utils.models import TICKET_ID_MAX_CHARS, Label, LabelsFile, Ticket

logger = get_logger(__name__)

ROW_ID_TEMPLATE = "ROW-{index:03d}"


@dataclass(frozen=True)
class LoadedTicket:
    """A ticket from the data file and whether it had to be salvaged."""

    ticket: Ticket
    malformed: bool = False
    problem: str | None = None


@dataclass(frozen=True)
class LoadedLabels:
    """Valid labels by ticket id, plus a note for every label that was skipped."""

    labels: dict[str, Label]
    skipped: list[str] = field(default_factory=list)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DataFileError(f"data file not found: {path.name}") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DataFileError(f"data file is not readable JSON: {path.name}") from exc


def _short_error(exc: ValidationError) -> str:
    first = exc.errors()[0]
    location = ".".join(str(item) for item in first["loc"]) or "record"
    return f"{location}: {first['msg']}"


def _salvage_ticket(item: Any, index: int) -> Ticket:
    """Keep whatever text a malformed record has; never invent content."""
    data: dict[str, Any] = item if isinstance(item, dict) else {"body": item}

    def text(key: str) -> str:
        value = data.get(key)
        return "" if value is None else str(value)

    raw_id = text("id").strip()[:TICKET_ID_MAX_CHARS]
    return Ticket(
        id=raw_id or ROW_ID_TEMPLATE.format(index=index + 1),
        channel=text("channel"),
        sender=text("from") or text("sender"),
        subject=text("subject"),
        body=text("body"),
    )


def load_tickets(path: Path) -> list[LoadedTicket]:
    """Every record in file order. Duplicate ids get a `#<row>` suffix so none is lost."""
    raw = _read_json(path)
    if not isinstance(raw, list):
        raise DataFileError(f"{path.name} must contain a JSON array of tickets")
    loaded: list[LoadedTicket] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        problem: str | None = None
        try:
            ticket = Ticket.model_validate(item)
        except ValidationError as exc:
            problem = _short_error(exc)
            ticket = _salvage_ticket(item, index)
        if ticket.id in seen:
            problem = problem or "duplicate id"
            ticket = ticket.model_copy(update={"id": f"{ticket.id}#{index + 1}"})
        seen.add(ticket.id)
        if problem:
            logger.warning("ticket record %d (%s) is malformed: %s", index + 1, ticket.id, problem)
        loaded.append(LoadedTicket(ticket=ticket, malformed=problem is not None, problem=problem))
    logger.info("loaded %d tickets from %s", len(loaded), path.name)
    return loaded


def load_labels(path: Path) -> LoadedLabels:
    """Labels by ticket id. Invalid or duplicate labels are skipped and reported."""
    try:
        document = LabelsFile.model_validate(_read_json(path))
    except ValidationError as exc:
        raise DataFileError(f"{path.name} is not a labels document: {_short_error(exc)}") from exc
    labels: dict[str, Label] = {}
    skipped: list[str] = []
    for index, item in enumerate(document.labels):
        try:
            label = Label.model_validate(item)
        except ValidationError as exc:
            skipped.append(f"label {index + 1}: {_short_error(exc)}")
            continue
        if label.id in labels:
            skipped.append(f"label {index + 1}: duplicate id {label.id}")
            continue
        labels[label.id] = label
    for note in skipped:
        logger.warning("skipped %s", note)
    logger.info("loaded %d labels from %s", len(labels), path.name)
    return LoadedLabels(labels=labels, skipped=skipped)
