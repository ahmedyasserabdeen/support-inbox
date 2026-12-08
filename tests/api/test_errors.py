"""Every row of the error table returns the standard body with a request id and no secrets."""

from __future__ import annotations

import pytest

from src.services.triage import TriageService
from src.utils.exceptions import GraphExecutionError
from tests.fakes import triage_json

API = "/api/v1/tickets"


def _error(response, status: int, code: str) -> dict:
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code
    assert error["request_id"] == response.headers["X-Request-ID"]
    assert "Traceback" not in response.text
    return error


def test_validation_error_422(make_client) -> None:
    client, _ = make_client()
    error = _error(
        client.post(f"{API}/T-001/review", json={"action": "send"}), 422, "validation_error"
    )
    assert error["details"][0]["loc"][-1] == "action"
    assert "send" not in str(error["details"]), "submitted values are not echoed"


@pytest.mark.parametrize(
    "payload",
    [
        {"body": "x", "unexpected": True},
        {"body": "x" * 20_001},
        {"body": "x", "channel": "Not A Channel!"},
    ],
)
def test_bad_message_payloads_are_rejected(make_client, payload: dict) -> None:
    client, _ = make_client()
    _error(client.post(API, json=payload), 422, "validation_error")


def test_invalid_input_400(make_client) -> None:
    client, _ = make_client()
    _error(client.post(API, json={"subject": " ", "body": "  "}), 400, "invalid_input")


def test_unauthorized_401_when_api_keys_are_set(make_client) -> None:
    client, _ = make_client(API_KEYS="secret-key-1,secret-key-2")
    error = _error(client.get(API), 401, "unauthorized")
    assert "secret-key" not in str(error)
    _error(client.get(API, headers={"X-API-Key": "wrong"}), 401, "unauthorized")
    assert client.get(API, headers={"X-API-Key": "secret-key-2"}).status_code == 200
    assert client.get("/health").status_code == 200, "health stays open"


def test_ticket_not_found_404(make_client) -> None:
    client, _ = make_client()
    _error(client.get(f"{API}/T-999"), 404, "ticket_not_found")
    _error(client.post(f"{API}/T-999/review", json={"action": "approve"}), 404, "ticket_not_found")


def test_unknown_route_404(make_client) -> None:
    client, _ = make_client()
    _error(client.get("/api/v1/nothing-here"), 404, "not_found")


def test_review_not_pending_409(make_client) -> None:
    client, _ = make_client([triage_json()])
    _error(
        client.post(f"{API}/T-001/review", json={"action": "approve"}), 409, "review_not_pending"
    )
    client.post(f"{API}/T-001/triage")
    assert client.post(f"{API}/T-001/review", json={"action": "approve"}).status_code == 200
    _error(client.post(f"{API}/T-001/review", json={"action": "reject"}), 409, "review_not_pending")


def test_payload_too_large_413(make_client) -> None:
    client, _ = make_client(MAX_BODY_BYTES=2048)
    _error(client.post(API, json={"body": "x" * 5000}), 413, "payload_too_large")


def test_graph_error_500(make_client, monkeypatch) -> None:
    client, _ = make_client()

    async def broken(self, ticket_id):
        raise GraphExecutionError("triage of T-001 failed")

    monkeypatch.setattr(TriageService, "triage_ticket", broken)
    error = _error(client.post(f"{API}/T-001/triage"), 500, "graph_error")
    assert error["message"] == "triage of T-001 failed"


def test_unexpected_error_500_is_generic(make_client, monkeypatch) -> None:
    client, _ = make_client()

    async def broken(self):
        raise RuntimeError("database password=hunter2 leaked in a message")

    monkeypatch.setattr(TriageService, "list_queue", broken)
    response = client.get(API)
    error = _error(response, 500, "internal_error")
    assert error["message"] == "Internal server error."
    assert "hunter2" not in response.text
