"""LLM service with a scripted model: text, JSON mode, error mapping, counters, warm-up."""

from __future__ import annotations

import pytest
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from src.llm.service import JSON_MODE_FORMAT, LLMService
from src.utils.exceptions import LLMError, LLMRateLimitError, LLMTimeoutError
from tests.fakes import (
    ScriptedChatModel,
    api_connection_error,
    api_status_error,
    api_timeout,
    content_filter_error,
    length_finish_error,
)

MESSAGES = [HumanMessage(content="hello")]


def _service(settings, *script, **kwargs) -> tuple[LLMService, ScriptedChatModel]:
    model = ScriptedChatModel(script=list(script))
    return LLMService(settings, model=model, **kwargs), model


async def test_complete_returns_raw_text_and_counts_the_call(settings) -> None:
    service, _ = _service(settings, "plain text answer")
    response = await service.complete(MESSAGES, metadata={"ticket_id": "T-1"})
    assert response.text == "plain text answer"
    assert response.finish_reason == "stop"
    assert response.input_tokens == 100
    assert response.latency_ms >= 0
    assert (service.stats.attempted, service.stats.succeeded, service.stats.failed) == (1, 1, 0)


async def test_json_mode_is_requested_when_enabled(settings) -> None:
    service, model = _service(settings, "{}")
    await service.complete(MESSAGES)
    assert model.calls[0]["kwargs"]["response_format"] == JSON_MODE_FORMAT


async def test_json_mode_off_sends_no_response_format(make_settings) -> None:
    service, model = _service(make_settings(LLM_JSON_MODE=False), "{}")
    await service.complete(MESSAGES)
    assert "response_format" not in model.calls[0]["kwargs"]


async def test_rejected_json_mode_is_retried_once_without_it_and_stays_off(settings) -> None:
    service, model = _service(settings, api_status_error(400), "ok", "again")
    response = await service.complete(MESSAGES)
    assert response.text == "ok"
    assert response.json_mode is False
    assert service.json_mode is False
    assert service.stats.json_mode_disabled
    assert "response_format" not in model.calls[1]["kwargs"]
    assert (service.stats.attempted, service.stats.succeeded, service.stats.failed) == (2, 1, 1)
    await service.complete(MESSAGES)
    assert "response_format" not in model.calls[2]["kwargs"]


async def test_bad_request_without_json_mode_is_an_llm_error(make_settings) -> None:
    service, _ = _service(make_settings(LLM_JSON_MODE=False), api_status_error(400))
    with pytest.raises(LLMError, match="HTTP 400"):
        await service.complete(MESSAGES)


@pytest.mark.parametrize(
    ("error", "expected", "fragment"),
    [
        (api_timeout(), LLMTimeoutError, "timed out"),
        (api_status_error(429), LLMRateLimitError, "429"),
        (api_status_error(500), LLMError, "HTTP 500"),
        (api_status_error(404), LLMError, "HTTP 404"),
        (api_connection_error(), LLMError, "could not connect"),
        (ValueError("bad provider payload"), LLMError, "ValueError"),
    ],
)
async def test_transport_errors_map_to_domain_errors(settings, error, expected, fragment) -> None:
    service, _ = _service(settings, error)
    with pytest.raises(expected, match=fragment):
        await service.complete(MESSAGES)
    assert (service.stats.attempted, service.stats.succeeded, service.stats.failed) == (1, 0, 1)


async def test_empty_output_is_returned_not_raised(settings) -> None:
    service, _ = _service(settings, "")
    response = await service.complete(MESSAGES)
    assert response.text == ""
    assert service.stats.succeeded == 1


async def test_cut_off_output_reports_finish_reason_length(settings) -> None:
    service, _ = _service(settings, ('{"category": "bug", "summ', "length"))
    response = await service.complete(MESSAGES)
    assert response.finish_reason == "length"


async def test_cut_off_json_mode_answer_is_returned_not_raised(settings) -> None:
    service, _ = _service(settings, length_finish_error('{"category": "bug", "summ'))
    response = await service.complete(MESSAGES)
    assert response.finish_reason == "length"
    assert response.text == '{"category": "bug", "summ'
    assert response.output_tokens == 512
    assert (service.stats.attempted, service.stats.succeeded, service.stats.failed) == (1, 1, 0)


async def test_content_filter_stop_is_an_empty_answer(settings) -> None:
    service, _ = _service(settings, content_filter_error())
    response = await service.complete(MESSAGES)
    assert (response.text, response.finish_reason) == ("", "content_filter")
    assert service.stats.succeeded == 1


async def test_warm_up_success_is_not_a_prediction_call(settings) -> None:
    warmup = ScriptedChatModel(script=["ready"])
    service, _ = _service(settings, warmup_model=warmup)
    result = await service.warm_up(MESSAGES, timeout=300)
    assert result.ok and result.error is None
    assert service.stats.attempted == 0


async def test_warm_up_failure_is_reported_not_raised(settings) -> None:
    warmup = ScriptedChatModel(script=[api_timeout()])
    service, _ = _service(settings, warmup_model=warmup)
    result = await service.warm_up(MESSAGES, timeout=300)
    assert not result.ok
    assert "timed out after 300s" in (result.error or "")
    assert service.stats.attempted == 0


def test_chat_model_is_built_from_settings(settings) -> None:
    model = LLMService(settings).get_model()
    assert isinstance(model, ChatOpenAI)
    assert model.model_name == "llama3.2:3b"
    assert model.openai_api_base == "http://localhost:11434/v1"
    assert model.openai_api_key.get_secret_value() == "ollama"
    assert model.temperature == 0.0
    assert model.request_timeout == 120
    assert model.max_retries == 1


def test_request_body_carries_max_tokens_not_max_completion_tokens(settings) -> None:
    model = LLMService(settings).get_model()
    payload = model._get_request_payload(MESSAGES)
    assert "max_completion_tokens" not in payload
    assert "max_tokens" not in payload
    assert payload["extra_body"] == {"max_tokens": settings.LLM_MAX_TOKENS}
