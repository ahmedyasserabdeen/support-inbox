"""Boundary models: ticket aliases, model-output validation, review decisions."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.utils.models import LabelsFile, ModelTriage, ReviewDecision, Ticket, TriageResult

VALID = {
    "category": "bug",
    "priority": "high",
    "summary": "App crashes on export.",
    "suggested_reply": "Thanks, we are looking into it.",
    "confidence": 0.8,
}


def test_ticket_reads_the_from_field_and_ignores_unknown_keys() -> None:
    ticket = Ticket.model_validate({"id": "T-1", "from": "a@example.com", "body": "hi", "extra": 1})
    assert ticket.sender == "a@example.com"
    assert ticket.subject == ""
    assert Ticket.model_validate({"id": "T-2", "sender": "b@example.com"}).sender == "b@example.com"


def test_ticket_parses_the_timestamp() -> None:
    ticket = Ticket.model_validate({"id": "T-1", "received_at": "2026-06-22T08:14:00Z"})
    assert ticket.received_at is not None and ticket.received_at.hour == 8


def test_labels_file_reads_the_readme_alias() -> None:
    parsed = LabelsFile.model_validate({"_README": "notes", "labels": [{"id": "T-1"}]})
    assert parsed.readme == "notes"
    assert parsed.labels == [{"id": "T-1"}]


def test_model_triage_accepts_a_valid_answer_and_ignores_extra_keys() -> None:
    triage = ModelTriage.model_validate({**VALID, "reasoning": "because", "escalate": True})
    assert triage.category == "bug"
    assert not hasattr(triage, "reasoning")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("category", "technical"),
        ("priority", "critical"),
        ("confidence", 1.5),
        ("confidence", -0.1),
        ("confidence", True),
        ("confidence", "high"),
        ("summary", "line one\nline two"),
        ("summary", ""),
        ("suggested_reply", "   "),
        ("summary", "x" * 201),
        ("category", 3),
    ],
)
def test_model_triage_rejects_bad_values(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        ModelTriage.model_validate({**VALID, field: value})


def test_model_triage_rejects_missing_fields() -> None:
    with pytest.raises(ValidationError):
        ModelTriage.model_validate({k: v for k, v in VALID.items() if k != "confidence"})


def test_triage_result_forbids_unknown_fields() -> None:
    result = TriageResult.model_validate(
        {**VALID, "escalate": False, "escalation_reasons": [], "source": "llm"}
    )
    assert result.flags == []
    with pytest.raises(ValidationError):
        TriageResult.model_validate({**VALID, "escalate": False, "source": "llm", "x": 1})


def test_review_decision_validation() -> None:
    decision = ReviewDecision.model_validate({"action": "approve", "edited_reply": "  Hello  "})
    assert decision.edited_reply == "Hello"
    with pytest.raises(ValidationError):
        ReviewDecision.model_validate({"action": "send"})
    with pytest.raises(ValidationError):
        ReviewDecision.model_validate({"action": "approve", "auto_send": True})
    with pytest.raises(ValidationError):
        ReviewDecision.model_validate({"action": "approve", "edited_reply": "   "})
    with pytest.raises(ValidationError):
        ReviewDecision.model_validate({"action": "reject", "category": "spam"})
