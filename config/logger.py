"""Logging setup: console (colored) or JSON lines, a rotating file, request ids and redaction.

Line format: ``timestamp | level | module | request_id | message``. Above DEBUG the code logs
sizes, ids and counts, never prompts or ticket text.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from config.settings import Settings

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

LINE_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(request_id)s | %(message)s"
LOG_FILE_NAME = "app.log"
LOG_FILE_MAX_BYTES = 5 * 1024 * 1024
LOG_FILE_BACKUPS = 3
NOISY_LOGGERS = ("httpx", "httpx2", "httpcore", "openai", "aiosqlite", "asyncio", "watchfiles")
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error")
# The request middleware writes one access line per request (with the request id), so
# uvicorn's own access log would only duplicate it.
UVICORN_ACCESS_LOGGER = "uvicorn.access"
REDACTED = "***"
MIN_SECRET_LENGTH = 6
_HANDLER_FLAG = "_support_inbox_handler"

_SECRET_PATTERNS = (
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"),
    re.compile(
        r"(?i)((?:api[_-]?key|x-api-key|authorization)[\"']?\s*[:=]\s*[\"']?)[^\s\"',;]{4,}"
    ),
)
_registered_secrets: set[str] = set()

_LEVEL_COLORS = {
    "DEBUG": "\033[36m",
    "INFO": "\033[32m",
    "WARNING": "\033[33m",
    "ERROR": "\033[31m",
    "CRITICAL": "\033[1;31m",
}
_RESET = "\033[0m"


def register_secret(value: str | None) -> None:
    """Mask this exact value in every log line from now on."""
    if value and len(value) >= MIN_SECRET_LENGTH:
        _registered_secrets.add(value)


def redact(text: str) -> str:
    """Mask bearer tokens, API keys and registered secrets in a string."""
    for secret in _registered_secrets:
        text = text.replace(secret, REDACTED)
    for pattern in _SECRET_PATTERNS:
        if pattern.groups:
            text = pattern.sub(lambda m: f"{m.group(1)}{REDACTED}", text)
        else:
            text = pattern.sub(REDACTED, text)
    return text


class RequestIdFilter(logging.Filter):
    """Attach the current request id (or '-') to every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        return True


class RedactionFilter(logging.Filter):
    """Render the message once and mask secrets in it."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = redact(message)
        if redacted != message or record.args:
            record.msg = redacted
            record.args = ()
        return True


class ColorFormatter(logging.Formatter):
    """Console formatter that colors the level name when writing to a terminal."""

    def __init__(self, use_color: bool) -> None:
        super().__init__(LINE_FORMAT)
        self._use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        if not self._use_color:
            return line
        color = _LEVEL_COLORS.get(record.levelname, "")
        return line.replace(record.levelname, f"{color}{record.levelname}{_RESET}", 1)


class JsonFormatter(logging.Formatter):
    """One JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc_info"] = redact(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def _build_formatter(log_format: str, use_color: bool) -> logging.Formatter:
    return JsonFormatter() if log_format == "json" else ColorFormatter(use_color)


def setup_logging(settings: Settings) -> None:
    """Configure root logging. Safe to call more than once: earlier handlers are replaced."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_FLAG, False):
            root.removeHandler(handler)
            handler.close()

    filters: list[logging.Filter] = [RequestIdFilter(), RedactionFilter()]

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(_build_formatter(settings.LOG_FORMAT, sys.stderr.isatty()))

    log_dir = settings.resolve_path(settings.LOG_DIR)
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        log_dir / LOG_FILE_NAME,
        maxBytes=LOG_FILE_MAX_BYTES,
        backupCount=LOG_FILE_BACKUPS,
        encoding="utf-8",
        delay=True,
    )
    file_handler.setFormatter(_build_formatter(settings.LOG_FORMAT, use_color=False))

    for handler in (console, file_handler):
        setattr(handler, _HANDLER_FLAG, True)
        for log_filter in filters:
            handler.addFilter(log_filter)
        root.addHandler(handler)
    root.setLevel(settings.LOG_LEVEL)

    for name in UVICORN_LOGGERS:
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
    access_logger = logging.getLogger(UVICORN_ACCESS_LOGGER)
    access_logger.handlers = []
    access_logger.propagate = False
    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    if not settings.uses_placeholder_key:
        register_secret(settings.LLM_API_KEY.get_secret_value())
    for key in settings.api_keys:
        register_secret(key)


def get_logger(name: str) -> logging.Logger:
    """Return a module logger."""
    return logging.getLogger(name)
