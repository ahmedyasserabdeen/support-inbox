"""GET /health: status payload, no external calls."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src import __version__
from src.app import create_app


def test_health_returns_status_payload(settings) -> None:
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == settings.APP_NAME
    assert body["version"] == __version__
    assert body["env"] == "development"
    assert body["uptime_s"] >= 0
