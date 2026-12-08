"""Human-in-the-loop end to end over HTTP with SQLite: the state survives an app restart."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.app import create_app
from src.llm.service import LLMService
from tests.fakes import ScriptedChatModel, triage_json

API = "/api/v1/tickets"


def _app(settings, script: list[str]):
    model = ScriptedChatModel(script=script)
    return create_app(settings, llm=LLMService(settings, model=model)), model


def test_triage_review_and_restart_keep_the_final_state(make_settings) -> None:
    settings = make_settings(GRAPH_MEMORY_BACKEND="sqlite")

    app, _ = _app(settings, [triage_json(), triage_json(category="bug")])
    with TestClient(app) as client:
        assert client.post(f"{API}/T-001/triage").json()["status"] == "pending_review"
        submitted = client.post(API, json={"subject": "Crash", "body": "It crashes on save."})
        submitted_id = submitted.json()["ticket"]["id"]
        approved = client.post(
            f"{API}/T-001/review", json={"action": "approve", "edited_reply": "Edited reply."}
        )
        assert approved.json()["status"] == "approved"

    # Restart: a new app instance on the same SQLite file, with a model that has no answers.
    app, model = _app(settings, [])
    with TestClient(app) as client:
        t001 = client.get(f"{API}/T-001").json()
        assert t001["status"] == "approved"
        assert t001["final_reply"] == "Edited reply."
        restored = client.get(f"{API}/{submitted_id}").json()
        assert restored["status"] == "pending_review"
        assert restored["triage"]["category"] == "bug"
        assert client.get(API).json()["total"] == 31
        assert (
            client.post(f"{API}/{submitted_id}/review", json={"action": "reject"}).status_code
            == 200
        )
    assert model.calls == [], "restoring state never calls the model"
