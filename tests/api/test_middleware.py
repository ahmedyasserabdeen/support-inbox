"""Request ids, CORS and access logging."""

from __future__ import annotations

import logging

API = "/api/v1/tickets"


def test_request_id_is_generated_and_returned(make_client) -> None:
    client, _ = make_client()
    response = client.get("/health")
    request_id = response.headers["X-Request-ID"]
    assert len(request_id) == 32


def test_valid_incoming_request_id_is_reused(make_client) -> None:
    client, _ = make_client()
    response = client.get("/health", headers={"X-Request-ID": "trace-123.abc"})
    assert response.headers["X-Request-ID"] == "trace-123.abc"
    bad = client.get("/health", headers={"X-Request-ID": "has spaces and <tags>"})
    assert bad.headers["X-Request-ID"] != "has spaces and <tags>"


def test_cors_allows_the_configured_origin(make_client) -> None:
    client, _ = make_client(CORS_ORIGINS="http://localhost:5173")
    response = client.options(
        API,
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    other = client.options(
        API, headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"}
    )
    assert "access-control-allow-origin" not in other.headers


def test_access_log_has_method_path_status_and_request_id(make_client, caplog) -> None:
    client, _ = make_client()
    with caplog.at_level(logging.INFO, logger="src.api.access"):
        client.get("/health", headers={"X-Request-ID": "req-777"})
    lines = [r for r in caplog.records if r.name == "src.api.access"]
    assert any("GET /health -> 200" in r.getMessage() for r in lines)
    assert any(getattr(r, "request_id", None) == "req-777" for r in lines)
