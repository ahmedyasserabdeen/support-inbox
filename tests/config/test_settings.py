"""Settings: defaults, environment precedence, validation and .env.example parity."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from config.settings import PLACEHOLDER_API_KEY, PROJECT_ROOT, Settings


def test_defaults_need_no_environment() -> None:
    settings = Settings(_env_file=None)
    assert settings.LLM_BASE_URL == "http://localhost:11434/v1"
    assert settings.LLM_MODEL == "llama3.2:3b"
    assert settings.LLM_API_KEY.get_secret_value() == PLACEHOLDER_API_KEY
    assert settings.uses_placeholder_key
    assert settings.REQUEST_TIMEOUT == 120
    assert settings.MAX_LLM_ATTEMPTS == 3
    assert settings.LLM_CONCURRENCY == 2
    assert settings.MAX_INPUT_CHARS == 4000
    assert settings.CONFIDENCE_THRESHOLD == 0.6
    assert settings.GRAPH_MEMORY_BACKEND == "sqlite"


def test_the_three_llm_variables_come_from_the_environment(monkeypatch) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "http://grader:11434/v1")
    monkeypatch.setenv("LLM_MODEL", "llama3.2:3b-instruct")
    monkeypatch.setenv("LLM_API_KEY", "secret-key-123")
    settings = Settings(_env_file=None)
    assert settings.LLM_BASE_URL == "http://grader:11434/v1"
    assert settings.LLM_MODEL == "llama3.2:3b-instruct"
    assert settings.LLM_API_KEY.get_secret_value() == "secret-key-123"
    assert not settings.uses_placeholder_key
    assert "secret-key-123" not in repr(settings)


@pytest.mark.parametrize("value", ["", "   "])
def test_blank_api_key_becomes_placeholder(monkeypatch, value: str) -> None:
    monkeypatch.setenv("LLM_API_KEY", value)
    assert Settings(_env_file=None).LLM_API_KEY.get_secret_value() == PLACEHOLDER_API_KEY


def test_real_environment_wins_over_dotenv(tmp_path: Path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MODEL=from-file\nPORT=9001\n", encoding="utf-8")
    monkeypatch.setenv("LLM_MODEL", "from-environment")
    settings = Settings(_env_file=env_file)
    assert settings.LLM_MODEL == "from-environment"
    assert settings.PORT == 9001


def test_missing_dotenv_is_fine(tmp_path: Path) -> None:
    settings = Settings(_env_file=tmp_path / "does-not-exist.env")
    assert settings.PORT == 8000


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("PORT", "0"),
        ("GRAPH_MEMORY_BACKEND", "redis"),
        ("CONFIDENCE_THRESHOLD", "1.5"),
        ("LOG_FORMAT", "xml"),
        ("TRACING_PROVIDER", "langfuse"),
        ("MAX_LLM_ATTEMPTS", "0"),
    ],
)
def test_invalid_values_are_rejected(monkeypatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_log_level_is_case_insensitive(monkeypatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "debug")
    assert Settings(_env_file=None).LOG_LEVEL == "DEBUG"


def test_api_prefix_is_normalized(monkeypatch) -> None:
    monkeypatch.setenv("API_PREFIX", "api/v2/")
    assert Settings(_env_file=None).API_PREFIX == "/api/v2"


def test_comma_separated_lists(monkeypatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test,")
    monkeypatch.setenv("API_KEYS", "k1,  k2")
    settings = Settings(_env_file=None)
    assert settings.cors_origins == ["http://a.test", "http://b.test"]
    assert settings.api_keys == ["k1", "k2"]


def test_resolve_path_uses_the_repo_root(tmp_path: Path) -> None:
    settings = Settings(_env_file=None)
    assert settings.resolve_path("data/tickets.json") == PROJECT_ROOT / "data" / "tickets.json"
    assert settings.resolve_path(str(tmp_path)) == tmp_path


def _env_example_keys() -> set[str]:
    keys = set()
    for line in (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, separator, _ = stripped.partition("=")
        assert separator, f"not a KEY=value line: {line!r}"
        keys.add(key.strip())
    return keys


def test_env_example_lists_exactly_the_settings_fields() -> None:
    fields = set(Settings.model_fields)
    keys = _env_example_keys()
    assert fields - keys == set(), "settings missing from .env.example"
    assert keys - fields == set(), ".env.example keys that are not settings"


def test_env_example_values_are_the_code_defaults() -> None:
    from_file = Settings(_env_file=PROJECT_ROOT / ".env.example")
    defaults = Settings(_env_file=None)
    assert from_file.model_dump(mode="json") == defaults.model_dump(mode="json")
