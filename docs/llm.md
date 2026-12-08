# Model layer

`src/llm/service.py` (`LLMService`) is the only code that builds or calls a chat model. It uses `langchain-openai`'s `ChatOpenAI` against any OpenAI-compatible endpoint. The default is a local Ollama serving `llama3.2:3b`.

## Model setup (by hand, once)

The app never installs, pulls or starts a model: not in the Makefile, Docker or scripts.

```bash
ollama list                 # is llama3.2:3b there?
ollama pull llama3.2:3b     # only if it is missing (~2 GB, once)
```

Ollama then serves `http://localhost:11434/v1`. The grading endpoint already serves the model.

## Calls

- **Settings:** `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` (a placeholder is sent when it is blank), `LLM_TEMPERATURE` (0), `REQUEST_TIMEOUT` (120 s), `MAX_RETRIES` (1).
- **`max_tokens` travels in `extra_body`.** langchain-openai sends `max_completion_tokens`, which Ollama 0.40 ignores: with a cap of 8 it generated 100 tokens. Raw `max_tokens` is honoured (`LLM_MAX_TOKENS`, 512).
- **JSON mode** (`response_format: {"type": "json_object"}`) is requested when `LLM_JSON_MODE` is true. The text is always parsed by our own code, so nothing depends on the endpoint honouring it. If the endpoint answers HTTP 400 while JSON mode is on, the call is repeated once without it and JSON mode stays off for the rest of the process.
- **Cut-off and filtered answers in JSON mode.** The OpenAI SDK raises `LengthFinishReasonError` or `ContentFilterFinishReasonError` instead of returning the text. The service turns them back into a normal answer: the partial text with `finish_reason=length`, or an empty answer. Validation then rejects it and the graph retries.
- **`with_structured_output` is not used.** The retry loop needs the raw text and the exact validation error, and the shared grading endpoint may ignore or reject `response_format` or tool calls.

## Retries, never stacked

| Layer | Handles | Limit |
| --- | --- | --- |
| OpenAI client | timeouts, 429, 5xx, connection errors | `MAX_RETRIES` (1) per call |
| Graph loop | invalid output (bad JSON, schema errors, reply-guard hits) | `MAX_LLM_ATTEMPTS` (3) calls per ticket |

Once the client's retries are used up, a transport failure goes straight to the fallback. Errors are mapped to `LLMTimeoutError`, `LLMRateLimitError` or `LLMError`.

## Counting and logging

`LLMService.stats` counts prediction calls (attempted, succeeded, failed), latencies and tokens. A call counts as successful when the endpoint returned a completion, valid or not. Each call is logged with latency, token counts, finish reason and ticket id, never with prompt or ticket text.

The eval makes one warm-up call first, with its own timeout (`EVAL_WARMUP_TIMEOUT`, 300 s), because a cold local model can take about 100 s to load. The warm-up is logged separately and never counted. If it fails, the run continues.

## Tracing

`src/llm/tracing.py` supplies `get_callbacks()` and `trace_metadata()` (service, request id, ticket id) for every model call and graph run. `TRACING_PROVIDER` only accepts `none` today, so no callbacks are attached. A provider such as Langfuse can be added there later without touching callers.
