"""Typed application settings.

Every setting has a working default, so the app and `make eval` start with nothing set at all.
The grading machine provides only LLM_BASE_URL, LLM_MODEL and LLM_API_KEY. A `.env` file at
the repo root is optional, and real environment variables always win over it.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Ollama ignores the API key, but the OpenAI client refuses an empty one.
PLACEHOLDER_API_KEY = "ollama"


class Settings(BaseSettings):
    """All runtime configuration. Field names are the environment variable names."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        validate_default=True,
    )

    # --- App ---
    APP_NAME: str = "support-inbox-assistant"
    APP_ENV: Literal["development", "production"] = "development"
    HOST: str = "127.0.0.1"
    PORT: int = Field(default=8000, ge=1, le=65535)
    API_PREFIX: str = "/api/v1"
    ROOT_PATH: str = ""
    CORS_ORIGINS: str = "http://localhost:5173"
    API_KEYS: SecretStr = SecretStr("")
    RELOAD: bool = False
    MAX_BODY_BYTES: int = Field(default=65_536, ge=1_024)
    FRONTEND_DIST: str = "frontend/dist"

    # --- LLM ---
    LLM_BASE_URL: str = "http://localhost:11434/v1"
    LLM_MODEL: str = "llama3.2:3b"
    LLM_API_KEY: SecretStr = SecretStr(PLACEHOLDER_API_KEY)
    LLM_TEMPERATURE: float = Field(default=0.0, ge=0.0, le=2.0)
    LLM_MAX_TOKENS: int = Field(default=512, ge=16, le=8192)
    LLM_JSON_MODE: bool = True
    REQUEST_TIMEOUT: float = Field(default=120.0, gt=0)
    MAX_RETRIES: int = Field(default=1, ge=0, le=10)
    MAX_LLM_ATTEMPTS: int = Field(default=3, ge=1, le=10)
    LLM_CONCURRENCY: int = Field(default=2, ge=1, le=32)
    MAX_INPUT_CHARS: int = Field(default=4000, ge=200, le=100_000)
    CONFIDENCE_THRESHOLD: float = Field(default=0.6, ge=0.0, le=1.0)

    # --- Data and eval ---
    TICKETS_PATH: str = "data/tickets.json"
    LABELS_PATH: str = "data/labels.json"
    EVAL_OUTPUT_DIR: str = "eval"
    EVAL_WARMUP_TIMEOUT: float = Field(default=300.0, gt=0)

    # --- Logging ---
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    LOG_FORMAT: Literal["console", "json"] = "console"
    LOG_DIR: str = "files/logs"

    # --- Tracing ---
    TRACING_PROVIDER: Literal["none"] = "none"

    # --- Agent graph ---
    GRAPH_RECURSION_LIMIT: int = Field(default=25, ge=5, le=200)
    GRAPH_MEMORY_BACKEND: Literal["memory", "sqlite"] = "sqlite"
    GRAPH_MEMORY_URL: str = "files/checkpoints.sqlite"

    @field_validator("LOG_LEVEL", mode="before")
    @classmethod
    def _upper_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("LLM_API_KEY", mode="before")
    @classmethod
    def _placeholder_for_blank_key(cls, value: object) -> object:
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return PLACEHOLDER_API_KEY
        return value

    @field_validator("API_PREFIX")
    @classmethod
    def _normalize_prefix(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if value and not value.startswith("/"):
            value = f"/{value}"
        return value

    @property
    def cors_origins(self) -> list[str]:
        """CORS origins from the comma-separated CORS_ORIGINS value."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def api_keys(self) -> list[str]:
        """Accepted X-API-Key values; an empty list disables auth."""
        raw = self.API_KEYS.get_secret_value()
        return [key.strip() for key in raw.split(",") if key.strip()]

    @property
    def uses_placeholder_key(self) -> bool:
        """True when no real LLM_API_KEY was configured."""
        return self.LLM_API_KEY.get_secret_value() == PLACEHOLDER_API_KEY

    def resolve_path(self, value: str) -> Path:
        """Resolve a configured path; relative paths are taken from the repo root."""
        path = Path(value)
        return path if path.is_absolute() else PROJECT_ROOT / path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached process-wide settings."""
    return Settings()
