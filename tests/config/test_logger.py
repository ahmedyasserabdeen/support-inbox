"""Logging: redaction, request ids, formats and idempotent setup."""

from __future__ import annotations

import json
import logging

from config.logger import (
    REDACTED,
    ColorFormatter,
    JsonFormatter,
    RedactionFilter,
    RequestIdFilter,
    redact,
    register_secret,
    request_id_ctx,
    setup_logging,
)


def _record(message: str, *args: object) -> logging.LogRecord:
    return logging.LogRecord("test", logging.INFO, __file__, 1, message, args, None)


def test_redact_masks_bearer_tokens_and_api_keys() -> None:
    text = redact("Authorization: Bearer abcdefghijklmnop api_key=sk-1234567890abcdef")
    assert "abcdefghijklmnop" not in text
    assert "sk-1234567890abcdef" not in text
    assert REDACTED in text


def test_registered_secret_is_masked_in_log_records() -> None:
    register_secret("super-secret-value")
    record = _record("calling with %s", "super-secret-value")
    RedactionFilter().filter(record)
    assert record.getMessage() == f"calling with {REDACTED}"


def test_short_values_are_not_registered() -> None:
    register_secret("abc")
    assert redact("abc def") == "abc def"


def test_console_line_contains_the_request_id() -> None:
    token = request_id_ctx.set("req-42")
    try:
        record = _record("hello")
        RequestIdFilter().filter(record)
        line = ColorFormatter(use_color=False).format(record)
    finally:
        request_id_ctx.reset(token)
    assert "| INFO     | test | req-42 | hello" in line


def test_json_format_is_one_object_per_line() -> None:
    record = _record("hello %s", "world")
    RequestIdFilter().filter(record)
    payload = json.loads(JsonFormatter().format(record))
    assert payload["message"] == "hello world"
    assert payload["request_id"] == "-"
    assert payload["level"] == "INFO"


def test_setup_logging_is_idempotent(settings) -> None:
    root = logging.getLogger()
    setup_logging(settings)
    first = len(root.handlers)
    setup_logging(settings)
    assert len(root.handlers) == first
    assert settings.resolve_path(settings.LOG_DIR).is_dir()


def test_setup_logging_routes_uvicorn_through_root(settings) -> None:
    setup_logging(settings)
    server_logger = logging.getLogger("uvicorn.error")
    assert server_logger.handlers == [] and server_logger.propagate
    # The request middleware logs access lines; uvicorn's would be duplicates.
    access_logger = logging.getLogger("uvicorn.access")
    assert access_logger.handlers == [] and not access_logger.propagate
