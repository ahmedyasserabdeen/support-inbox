"""Data loading: the real files validate; messy records are flagged, never fatal."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from config.settings import PROJECT_ROOT
from src.services.data import load_labels, load_tickets
from src.utils.exceptions import DataFileError


def test_real_tickets_load_cleanly() -> None:
    tickets = load_tickets(PROJECT_ROOT / "data" / "tickets.json")
    assert len(tickets) == 30
    assert [t.ticket.id for t in tickets][:2] == ["T-001", "T-002"]
    assert not any(t.malformed for t in tickets)
    assert tickets[0].ticket.sender.endswith("@example.com")


def test_real_labels_load_cleanly() -> None:
    loaded = load_labels(PROJECT_ROOT / "data" / "labels.json")
    assert len(loaded.labels) == 16
    assert loaded.skipped == []
    tickets = {t.ticket.id for t in load_tickets(PROJECT_ROOT / "data" / "tickets.json")}
    assert set(loaded.labels) <= tickets


def _write(tmp_path: Path, payload: object, name: str = "data.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_messy_ticket_records_are_salvaged_and_flagged(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        [
            {"id": "A", "subject": "ok", "body": "fine"},
            {"subject": "no id", "body": "still a message"},
            "just a string",
            {"id": "A", "body": "duplicate id"},
            {"id": "C", "body": {"nested": True}, "received_at": "yesterday"},
        ],
    )
    loaded = load_tickets(path)
    assert [t.ticket.id for t in loaded] == ["A", "ROW-002", "ROW-003", "A#4", "C"]
    assert [t.malformed for t in loaded] == [False, True, True, True, True]
    assert loaded[1].ticket.body == "still a message"
    assert loaded[2].ticket.body == "just a string"
    assert all(t.problem for t in loaded[1:])


def test_missing_or_wrong_files_raise_data_errors(tmp_path: Path) -> None:
    with pytest.raises(DataFileError, match="not found"):
        load_tickets(tmp_path / "missing.json")
    with pytest.raises(DataFileError, match="JSON array"):
        load_tickets(_write(tmp_path, {"tickets": []}))
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(DataFileError, match="readable JSON"):
        load_tickets(bad)


def test_invalid_labels_are_skipped_not_repaired(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "_README": "test",
            "labels": [
                {"id": "A", "category": "billing", "priority": "high"},
                {"id": "B", "category": "spam", "priority": "low"},
                {"id": "A", "category": "bug", "priority": "low"},
            ],
        },
    )
    loaded = load_labels(path)
    assert list(loaded.labels) == ["A"]
    assert loaded.labels["A"].category == "billing"
    assert len(loaded.skipped) == 2
