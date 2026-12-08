"""Shared fixtures. Tests run offline: no model, no network and no developer `.env`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from config.settings import Settings


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove every settings variable from the environment so tests see the code defaults."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def make_settings(tmp_path) -> Callable[..., Settings]:
    """Build Settings without reading any .env, with runtime files under tmp_path."""

    def factory(**overrides: Any) -> Settings:
        values: dict[str, Any] = {
            "LOG_DIR": str(tmp_path / "logs"),
            "GRAPH_MEMORY_URL": str(tmp_path / "checkpoints.sqlite"),
            "EVAL_OUTPUT_DIR": str(tmp_path / "eval"),
        }
        values.update(overrides)
        return Settings(_env_file=None, **values)

    return factory


@pytest.fixture
def settings(make_settings: Callable[..., Settings]) -> Settings:
    """Default test settings."""
    return make_settings()
