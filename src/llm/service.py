"""LLM service: the only place that builds or calls chat models.

Calls go to an OpenAI-compatible endpoint (Ollama by default) through langchain-openai. The
service returns raw text; parsing and validation happen in the graph. Transport retries are
the OpenAI client's own `max_retries`; this module adds no retry loop of its own.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx
import openai
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI

from config.logger import get_logger
from config.settings import Settings
from src.llm.tracing import get_callbacks, trace_metadata
from src.utils.exceptions import LLMError, LLMRateLimitError, LLMTimeoutError

logger = get_logger(__name__)

JSON_MODE_FORMAT = {"type": "json_object"}
WARMUP_MAX_TOKENS = 5
TRACE_TAG = "support-inbox-assistant"

# Errors a model call can raise: the OpenAI client's own, raw transport errors, and malformed
# provider responses that langchain-openai reports as ValueError/KeyError/TypeError.
_CALL_ERRORS = (openai.OpenAIError, httpx.HTTPError, ValueError, KeyError, TypeError)


@dataclass(frozen=True)
class LLMResponse:
    """Raw completion text plus what we need to judge it."""

    text: str
    finish_reason: str | None
    latency_ms: float
    input_tokens: int | None
    output_tokens: int | None
    json_mode: bool


@dataclass
class LLMCallStats:
    """Counters for prediction calls. The warm-up call is never counted here."""

    attempted: int = 0
    succeeded: int = 0
    failed: int = 0
    total_latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    json_mode_disabled: bool = False
    latencies_ms: list[float] = field(default_factory=list)


@dataclass(frozen=True)
class WarmupResult:
    """Outcome of the one warm-up call made before an eval run."""

    ok: bool
    latency_ms: float
    error: str | None = None


def _completion_parts(completion: Any) -> tuple[str, int | None, int | None]:
    """Text and token counts of a raw OpenAI ChatCompletion (as carried by SDK errors)."""
    try:
        text = completion.choices[0].message.content or ""
    except (AttributeError, IndexError, TypeError):
        text = ""
    usage = getattr(completion, "usage", None)
    return text, getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None)


def _message_text(content: Any) -> str:
    """Text of a chat message whose content may be a string or a list of parts."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            part if isinstance(part, str) else str(part.get("text", ""))
            for part in content
            if isinstance(part, str | dict)
        ]
        return "".join(parts)
    return str(content or "")


class LLMService:
    """Builds the chat model from settings and makes counted, logged, error-mapped calls."""

    def __init__(
        self,
        settings: Settings,
        model: BaseChatModel | None = None,
        warmup_model: BaseChatModel | None = None,
    ) -> None:
        self._settings = settings
        self._model = model or self._build_chat_model(
            timeout=settings.REQUEST_TIMEOUT,
            max_retries=settings.MAX_RETRIES,
            max_tokens=settings.LLM_MAX_TOKENS,
        )
        self._warmup_model = warmup_model
        self._json_mode = settings.LLM_JSON_MODE
        self.stats = LLMCallStats()

    def _build_chat_model(self, *, timeout: float, max_retries: int, max_tokens: int) -> ChatOpenAI:
        # Ollama ignores `max_completion_tokens` (what langchain-openai sends for max_tokens),
        # so the cap travels as a raw `max_tokens` field in the request body.
        return ChatOpenAI(
            model=self._settings.LLM_MODEL,
            base_url=self._settings.LLM_BASE_URL,
            api_key=self._settings.LLM_API_KEY,
            temperature=self._settings.LLM_TEMPERATURE,
            timeout=timeout,
            max_retries=max_retries,
            extra_body={"max_tokens": max_tokens},
        )

    def get_model(self) -> BaseChatModel:
        """The underlying chat model (for inspection and tests)."""
        return self._model

    @property
    def json_mode(self) -> bool:
        """Whether calls currently ask for JSON mode."""
        return self._json_mode

    def _run_config(self, metadata: dict[str, Any] | None) -> RunnableConfig:
        return RunnableConfig(
            callbacks=get_callbacks(self._settings),
            tags=[TRACE_TAG],
            metadata=trace_metadata(self._settings, metadata),
        )

    def _map_error(self, exc: BaseException, timeout: float) -> LLMError:
        if isinstance(exc, openai.APITimeoutError | httpx.TimeoutException):
            return LLMTimeoutError(f"model call timed out after {timeout:.0f}s")
        if isinstance(exc, openai.RateLimitError):
            return LLMRateLimitError("model endpoint rate-limited the call (HTTP 429)")
        if isinstance(exc, openai.APIStatusError):
            return LLMError(f"model endpoint returned HTTP {exc.status_code}")
        if isinstance(exc, openai.APIConnectionError | httpx.TransportError):
            return LLMError("could not connect to the model endpoint")
        return LLMError(f"model call failed ({type(exc).__name__})")

    async def _call_once(
        self, messages: list[BaseMessage], metadata: dict[str, Any] | None, json_mode: bool
    ) -> LLMResponse:
        runnable = self._model.bind(response_format=JSON_MODE_FORMAT) if json_mode else self._model
        self.stats.attempted += 1
        started = time.perf_counter()
        try:
            message = await runnable.ainvoke(messages, config=self._run_config(metadata))
        except openai.LengthFinishReasonError as exc:
            # With response_format set, langchain-openai goes through the SDK's parse helper,
            # which raises on a cut-off answer instead of returning it. The model did answer:
            # pass the partial text on so validation rejects it and the graph retries.
            text, input_tokens, output_tokens = _completion_parts(exc.completion)
            return self._record(
                started, json_mode, metadata, text, "length", input_tokens, output_tokens
            )
        except openai.ContentFilterFinishReasonError:
            return self._record(started, json_mode, metadata, "", "content_filter", None, None)
        except _CALL_ERRORS:
            self.stats.failed += 1
            raise
        usage = getattr(message, "usage_metadata", None) or {}
        return self._record(
            started,
            json_mode,
            metadata,
            _message_text(message.content),
            (message.response_metadata or {}).get("finish_reason"),
            usage.get("input_tokens"),
            usage.get("output_tokens"),
        )

    def _record(
        self,
        started: float,
        json_mode: bool,
        metadata: dict[str, Any] | None,
        text: str,
        finish_reason: str | None,
        input_tokens: int | None,
        output_tokens: int | None,
    ) -> LLMResponse:
        """Count, log and package a call that returned a completion."""
        latency_ms = (time.perf_counter() - started) * 1000
        response = LLMResponse(
            text=text,
            finish_reason=finish_reason,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            json_mode=json_mode,
        )
        self.stats.succeeded += 1
        self.stats.total_latency_ms += latency_ms
        self.stats.latencies_ms.append(latency_ms)
        self.stats.input_tokens += response.input_tokens or 0
        self.stats.output_tokens += response.output_tokens or 0
        logger.info(
            "model call ok: %.0f ms, tokens in=%s out=%s, finish=%s, json_mode=%s%s",
            latency_ms,
            response.input_tokens,
            response.output_tokens,
            response.finish_reason,
            json_mode,
            f", ticket={metadata.get('ticket_id')}" if metadata else "",
        )
        if not response.text.strip():
            logger.warning("model returned an empty completion")
        elif response.finish_reason == "length":
            logger.warning("model output hit max_tokens and was cut off")
        return response

    async def complete(
        self, messages: list[BaseMessage], *, metadata: dict[str, Any] | None = None
    ) -> LLMResponse:
        """One model call. Returns the raw completion; raises an LLMError subclass on failure.

        If the endpoint rejects JSON mode (HTTP 400), the call is repeated once without it and
        JSON mode stays off for the rest of the process: the raw-text path never depends on it.
        """
        timeout = self._settings.REQUEST_TIMEOUT
        try:
            return await self._call_once(messages, metadata, self._json_mode)
        except openai.BadRequestError as exc:
            if not self._json_mode:
                raise self._map_error(exc, timeout) from exc
            logger.warning("endpoint rejected JSON mode (HTTP 400): retrying once without it")
            self._json_mode = False
            self.stats.json_mode_disabled = True
        except _CALL_ERRORS as exc:
            error = self._map_error(exc, timeout)
            logger.warning("model call failed: %s", error.message)
            raise error from exc
        try:
            return await self._call_once(messages, metadata, json_mode=False)
        except _CALL_ERRORS as exc:
            error = self._map_error(exc, timeout)
            logger.warning("model call failed: %s", error.message)
            raise error from exc

    async def warm_up(self, messages: list[BaseMessage], *, timeout: float) -> WarmupResult:
        """One small call with its own timeout so a cold model loads before real calls.

        Never raises and never counts as a prediction call.
        """
        model = self._warmup_model or self._build_chat_model(
            timeout=timeout, max_retries=0, max_tokens=WARMUP_MAX_TOKENS
        )
        started = time.perf_counter()
        try:
            await model.ainvoke(messages, config=self._run_config({"purpose": "warm-up"}))
        except _CALL_ERRORS as exc:
            latency_ms = (time.perf_counter() - started) * 1000
            error = self._map_error(exc, timeout)
            logger.warning(
                "warm-up call failed after %.1f s: %s (continuing with the run)",
                latency_ms / 1000,
                error.message,
            )
            return WarmupResult(ok=False, latency_ms=latency_ms, error=error.message)
        finally:
            if model is not self._warmup_model:
                await _close_client(model)
        latency_ms = (time.perf_counter() - started) * 1000
        logger.info("warm-up call ok in %.1f s (not a prediction call)", latency_ms / 1000)
        return WarmupResult(ok=True, latency_ms=latency_ms)

    async def aclose(self) -> None:
        """Close the HTTP client of the chat model this service built."""
        await _close_client(self._model)


async def _close_client(model: BaseChatModel) -> None:
    """Close an OpenAI async client if the model has one (fakes do not)."""
    client = getattr(model, "root_async_client", None)
    if client is not None:
        await client.close()
