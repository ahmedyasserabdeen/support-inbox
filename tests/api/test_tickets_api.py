"""Ticket routes end to end through the HTTP layer, with a scripted model."""

from __future__ import annotations

import time

from tests.fakes import triage_json

API = "/api/v1/tickets"
TICKET_COUNT = 30
POLL_SECONDS = 15


def test_queue_lists_every_seeded_ticket_without_model_calls(make_client) -> None:
    client, model = make_client()
    response = client.get(API)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == TICKET_COUNT
    assert body["counts"] == {"new": TICKET_COUNT}
    assert body["triage_all_running"] is False
    first = body["items"][0]
    assert set(first) >= {"id", "subject", "sender", "status", "escalate", "flags"}
    assert model.calls == []


def test_get_ticket_shows_the_ticket_text(make_client) -> None:
    client, _ = make_client()
    body = client.get(f"{API}/T-001").json()
    assert body["status"] == "new"
    assert body["ticket"]["id"] == "T-001"
    assert body["ticket"]["sender"] == "marta.kovac@example.com"
    assert body["triage"] is None


def test_triage_then_review_flow(make_client) -> None:
    client, model = make_client([triage_json(category="billing", priority="high")])
    triaged = client.post(f"{API}/T-001/triage")
    assert triaged.status_code == 200
    record = triaged.json()
    assert record["status"] == "pending_review"
    assert record["triage"]["category"] == "billing"
    assert record["triage"]["source"] == "llm"

    again = client.post(f"{API}/T-001/triage").json()
    assert again["status"] == "pending_review"
    assert len(model.calls) == 1

    reviewed = client.post(
        f"{API}/T-001/review",
        json={
            "action": "approve",
            "edited_reply": "Hi Marta, we are looking into it.",
            "priority": "urgent",
        },
    )
    assert reviewed.status_code == 200
    final = reviewed.json()
    assert final["status"] == "approved"
    assert final["final_reply"] == "Hi Marta, we are looking into it."
    assert final["final_priority"] == "urgent"

    queue = client.get(API).json()
    row = next(item for item in queue["items"] if item["id"] == "T-001")
    assert (row["status"], row["priority"]) == ("approved", "urgent")


def test_reject_records_no_final_reply(make_client) -> None:
    client, _ = make_client([triage_json()])
    client.post(f"{API}/T-002/triage")
    rejected = client.post(f"{API}/T-002/review", json={"action": "reject", "note": "duplicate"})
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["final_reply"] is None


def test_submit_a_new_message(make_client) -> None:
    client, model = make_client([triage_json(category="bug", priority="medium")])
    response = client.post(
        API, json={"subject": "Export broken", "body": "The CSV export fails.", "sender": "a@b.co"}
    )
    assert response.status_code == 201
    record = response.json()
    assert record["ticket"]["id"].startswith("M-")
    assert record["ticket"]["channel"] == "api"
    assert record["status"] == "pending_review"
    assert len(model.calls) == 1
    queue = client.get(API).json()
    assert queue["total"] == TICKET_COUNT + 1


def test_long_message_is_truncated_and_flagged(make_client) -> None:
    client, _ = make_client([triage_json()])
    record = client.post(API, json={"subject": "Long", "body": "word " * 2000}).json()
    assert "truncated" in record["flags"]
    assert len(record["ticket"]["body"]) <= 4000


def test_triage_all_runs_in_the_background(make_client) -> None:
    client, model = make_client([triage_json()] * 40)
    response = client.post(f"{API}/triage-all")
    assert response.status_code == 202
    assert response.json()["started"] is True
    assert response.json()["queued"] == TICKET_COUNT
    deadline = time.monotonic() + POLL_SECONDS
    queue = client.get(API).json()
    while queue["triage_all_running"] and time.monotonic() < deadline:
        time.sleep(0.05)
        queue = client.get(API).json()
    assert queue["triage_all_running"] is False
    assert queue["counts"] == {"pending_review": TICKET_COUNT}
    assert len(model.calls) == TICKET_COUNT - 1  # T-030 is empty: fallback, no model call
    escalated = [item["escalate"] for item in queue["items"]]
    assert escalated == sorted(escalated, reverse=True), "escalated tickets come first"
    assert client.post(f"{API}/triage-all").json()["queued"] == 0
