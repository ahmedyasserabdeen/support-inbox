"""Offline test doubles: a scripted chat model and helpers that build OpenAI client errors."""

from __future__ import annotations

import json
import threading
from typing import Any

import httpx
import openai
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from openai.types.chat import ChatCompletion, ChatCompletionMessage
from openai.types.chat.chat_completion import Choice
from openai.types.completion_usage import CompletionUsage
from pydantic import ConfigDict, Field, PrivateAttr

_REQUEST = httpx.Request("POST", "http://llm.test/v1/chat/completions")


class ScriptedChatModel(BaseChatModel):
    """Returns scripted outputs in order and records every call.

    Script items: a string (completion text, finish_reason "stop"), a `(text, finish_reason)`
    tuple, or an exception instance to raise.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    script: list[Any] = Field(default_factory=list)
    calls: list[dict[str, Any]] = Field(default_factory=list)
    _lock: threading.Lock = PrivateAttr(default_factory=threading.Lock)

    @property
    def _llm_type(self) -> str:
        return "scripted-test-model"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        with self._lock:
            self.calls.append({"messages": messages, "kwargs": kwargs})
            if not self.script:
                raise AssertionError("ScriptedChatModel ran out of scripted responses")
            item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        text, finish_reason = item if isinstance(item, tuple) else (item, "stop")
        message = AIMessage(
            content=text,
            response_metadata={"finish_reason": finish_reason},
            usage_metadata={"input_tokens": 100, "output_tokens": 40, "total_tokens": 140},
        )
        return ChatResult(generations=[ChatGeneration(message=message)])


def triage_json(**overrides: Any) -> str:
    """A valid model answer as JSON text, with optional field overrides."""
    payload: dict[str, Any] = {
        "category": "billing",
        "priority": "high",
        "summary": "Customer reports a duplicate charge and asks for help.",
        "suggested_reply": "Thanks for reaching out. Our billing team will look into the charge.",
        "confidence": 0.9,
    }
    payload.update(overrides)
    return json.dumps(payload)


def api_timeout() -> openai.APITimeoutError:
    return openai.APITimeoutError(request=_REQUEST)


def api_connection_error() -> openai.APIConnectionError:
    return openai.APIConnectionError(request=_REQUEST)


def length_finish_error(partial_text: str) -> openai.LengthFinishReasonError:
    """What the OpenAI SDK raises in JSON mode when the answer hits max_tokens."""
    completion = ChatCompletion(
        id="chatcmpl-test",
        object="chat.completion",
        created=0,
        model="test-model",
        choices=[
            Choice(
                index=0,
                finish_reason="length",
                message=ChatCompletionMessage(role="assistant", content=partial_text),
            )
        ],
        usage=CompletionUsage(prompt_tokens=500, completion_tokens=512, total_tokens=1012),
    )
    return openai.LengthFinishReasonError(completion=completion)


def content_filter_error() -> openai.ContentFilterFinishReasonError:
    """What the OpenAI SDK raises in JSON mode when the endpoint filters the answer."""
    return openai.ContentFilterFinishReasonError()


def api_status_error(status: int) -> openai.APIStatusError:
    classes: dict[int, type[openai.APIStatusError]] = {
        400: openai.BadRequestError,
        404: openai.NotFoundError,
        429: openai.RateLimitError,
        500: openai.InternalServerError,
    }
    error_class = classes.get(status, openai.APIStatusError)
    response = httpx.Response(status, request=_REQUEST)
    return error_class(f"HTTP {status}", response=response, body=None)
