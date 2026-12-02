"""Claude streaming LLM adapter (Phase 8.5, spec §10), ADR-801.

- Official `anthropic` SDK (async), beta Messages stream so server-side refusal
  fallbacks can be on (`fallbacks="default"`, beta `server-side-fallback-2026-07-01`;
  on a model without fallbacks the request simply runs alone).
- Default model `claude-opus-5-5` at effort `low` (thinking cannot be disabled on that
  model; effort is the latency lever). `claude-haiku-5-5` is selectable. Which one is
  the default is decided from 8.9 latency measurements.
- The system prompt is stable per session and cached (`cache_control`); per-turn data
  (knowledge evidence, Phase 9) goes in the user turn, never in `system`.
- Retries are off (`max_retries=0`): a voice turn cannot wait for backoff. The runtime
  applies its own bounded recovery policy.
- Errors are normalised; the API key and message content never appear in them.
"""

from __future__ import annotations

import contextlib
import time
from collections.abc import AsyncIterator, Callable
from typing import Any, Final

import anthropic

from app.services.voice.adapters.base import (
    AdapterInfo,
    LlmDelta,
    LlmRequest,
    VoiceErrorCode,
    VoiceProviderError,
)

DEFAULT_MODEL: Final = "claude-opus-5-5"
SUPPORTED_MODELS: Final = ("claude-opus-5-5", "claude-haiku-5-5")
EFFORTS: Final = ("low", "medium", "high")
FALLBACK_BETA: Final = "server-side-fallback-2026-07-01"


def _error(exc: Exception) -> VoiceProviderError:
    code: VoiceErrorCode
    if isinstance(exc, anthropic.APITimeoutError):
        code, msg = "timeout", "The language model did not answer in time."
    elif isinstance(exc, anthropic.APIConnectionError):
        code, msg = "unavailable", "Could not reach the language model."
    elif isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        code, msg = "auth_failed", "The language model rejected the API key."
    elif isinstance(exc, anthropic.RateLimitError):
        code, msg = "rate_limited", "Language model rate limit reached."
    elif isinstance(exc, anthropic.BadRequestError | anthropic.NotFoundError):
        code, msg = "invalid_request", "The language model rejected the request."
    elif isinstance(exc, anthropic.APIStatusError):
        code, msg = "unavailable", "The language model is unavailable."
    else:
        code, msg = "protocol_error", "Unexpected language model response."
    status = getattr(exc, "status_code", None)
    return VoiceProviderError("llm", code, msg, provider_code=str(status) if status else None)


class ClaudeLlm:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        model: str = DEFAULT_MODEL,
        effort: str = "low",
        client: anthropic.AsyncAnthropic | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if model not in SUPPORTED_MODELS:
            raise ValueError(f"Unsupported model {model!r}")
        if effort not in EFFORTS:
            raise ValueError(f"Unsupported effort {effort!r}")
        if client is None and not api_key:
            raise ValueError("Anthropic API key is required")
        self.model = model
        self.effort = effort
        self.client = client or anthropic.AsyncAnthropic(api_key=api_key, max_retries=0)
        self.clock = clock

    def info(self) -> AdapterInfo:
        return AdapterInfo(
            adapter_key="anthropic",
            component="llm",
            model_key=self.model,
            streaming=True,
            cancellation=True,
            extra={"effort": self.effort},
        )

    def params(self, request: LlmRequest) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": request.max_output_tokens,
            "system": [
                {"type": "text", "text": request.system, "cache_control": {"type": "ephemeral"}}
            ],
            "messages": [{"role": m.role, "content": m.text} for m in request.messages],
            "output_config": {"effort": self.effort},
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
        }
        if request.tools:
            params["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in request.tools
            ]
        return params

    async def start(self, request: LlmRequest) -> ClaudeStream:
        if not request.messages or request.messages[0].role != "user":
            raise VoiceProviderError(
                "llm", "invalid_request", "Conversation must start with the caller."
            )
        return ClaudeStream(self, request)


class ClaudeStream:
    def __init__(self, llm: ClaudeLlm, request: LlmRequest) -> None:
        self.llm = llm
        self.request = request
        self._stream: Any = None
        self._cancelled = False

    async def cancel(self) -> None:
        """Stop generation now (barge-in / new turn): closes the HTTP stream."""
        self._cancelled = True
        if self._stream is not None:
            with contextlib.suppress(Exception):  # closing a broken stream is fine
                await self._stream.close()

    async def deltas(self) -> AsyncIterator[LlmDelta]:
        clock = self.llm.clock
        client = self.llm.client.with_options(timeout=self.request.timeout_s, max_retries=0)
        try:
            async with client.beta.messages.stream(**self.llm.params(self.request)) as stream:
                self._stream = stream
                async for event in stream:
                    if self._cancelled:
                        return
                    if event.type != "content_block_delta":
                        continue
                    delta = event.delta
                    if delta.type == "text_delta" and delta.text:
                        yield LlmDelta("text", clock(), text=delta.text)
                if self._cancelled:
                    return
                final = await stream.get_final_message()
        except Exception as exc:  # normalised; never re-raised with provider payloads
            if self._cancelled:
                return
            yield LlmDelta("error", clock(), error=_error(exc))
            return

        for block in final.content:
            if block.type == "tool_use":
                yield LlmDelta(
                    "tool_call",
                    clock(),
                    tool_name=block.name,
                    tool_input=block.input if isinstance(block.input, dict) else {},
                )
        usage = {
            "input_tokens": final.usage.input_tokens,
            "output_tokens": final.usage.output_tokens,
            "cache_read_input_tokens": final.usage.cache_read_input_tokens or 0,
        }
        if final.stop_reason == "refusal":
            yield LlmDelta(
                "error",
                clock(),
                stop_reason="refusal",
                usage=usage,
                error=VoiceProviderError(
                    "llm", "refused", "The language model declined to answer."
                ),
            )
            return
        yield LlmDelta("done", clock(), stop_reason=final.stop_reason, usage=usage)
