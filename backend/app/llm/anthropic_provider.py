"""Claude through Anthropic's own API (Messages API, official SDK).

Anthropic's OpenAI-compatible endpoint is not an option for us: it rejects
``response_format: json_object`` and, on current models, ``temperature: 0``,
both of which ``OpenRouterProvider`` sends. Here the reply shape is enforced
with a JSON schema instead (structured outputs).
"""

from __future__ import annotations

from typing import Any

import anthropic

from app.llm.provider import LLMError

# Room for the names of a full batch plus the model's thinking, which counts too.
MAX_TOKENS = 16_000
# Naming a few clusters is a simple task: keep thinking (time, cost) short.
EFFORT = "low"
# One retry (on 429, 5xx, timeouts): the user is waiting for the graph.
MAX_RETRIES = 1

# Older models that reject the effort setting.
MODELS_WITHOUT_EFFORT = ("claude-haiku-4-5", "claude-sonnet-4-5")
# Models with safety classifiers for which the API can retry a declined request
# on another model by itself (Haiku has no such fallback).
MODELS_WITH_FALLBACK = (
    "claude-fable-5-1",
    "claude-fable-5-2",
    "claude-opus-5",  # also 5.5 and 5.6
    "claude-sonnet-5-5",
    "claude-sonnet-5-6",
)
FALLBACK_BETA = "server-side-fallback-2026-07-01"

STOP_PROBLEMS = {
    "refusal": "Claude declined to name these activities",
    "max_tokens": "the reply was cut off; lower LLM_BATCH_SIZE",
    "schema_enforcement_failed": "the reply did not match the expected JSON",
}


class AnthropicProvider:
    """One Messages API request per call; the reply is JSON matching ``reply_schema``."""

    def __init__(
        self,
        api_key: str,
        model: str,
        reply_schema: dict[str, Any],
        timeout_seconds: float = 90.0,
        client: anthropic.Anthropic | None = None,
    ) -> None:
        self.model = model
        self._schema = reply_schema
        self._timeout = timeout_seconds
        self._client = client or anthropic.Anthropic(
            api_key=api_key, timeout=timeout_seconds, max_retries=MAX_RETRIES
        )

    def complete(self, system: str, user: str) -> str:
        output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": self._schema}}
        if not self.model.startswith(MODELS_WITHOUT_EFFORT):
            output_config["effort"] = EFFORT
        request: dict[str, Any] = {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": output_config,
        }
        try:
            if self.model.startswith(MODELS_WITH_FALLBACK):
                reply = self._client.beta.messages.create(**request, betas=[FALLBACK_BETA], fallbacks="default")
            else:
                reply = self._client.messages.create(**request)
        except anthropic.AnthropicError as exc:
            raise LLMError(self._explain(exc)) from exc

        if reply.stop_reason != "end_turn":
            raise LLMError(STOP_PROBLEMS.get(reply.stop_reason or "", f"unexpected stop: {reply.stop_reason}"))
        # Thinking blocks may come first; the JSON is in the last text block.
        text = next((b.text for b in reversed(reply.content) if b.type == "text"), "")
        if not text.strip():
            raise LLMError("LLM returned an empty reply")
        return text

    def _explain(self, exc: anthropic.AnthropicError) -> str:
        """A message for the *Notes* panel: what to change, never the key itself."""
        match exc:
            case anthropic.AuthenticationError():
                return "Anthropic rejected the API key (HTTP 401); check ANTHROPIC_API_KEY"
            case anthropic.PermissionDeniedError():
                return f"this Anthropic API key may not use {self.model} (HTTP 403)"
            case anthropic.NotFoundError():
                return f"Anthropic has no model {self.model!r} for this key (HTTP 404); check LLM_MODEL"
            case anthropic.RateLimitError():
                return "Anthropic rate or spend limit reached (HTTP 429)"
            case anthropic.APIStatusError():
                detail = f": {exc.api_message[:200]}" if exc.api_message else ""
                return f"Anthropic request failed with HTTP {exc.status_code}{detail}"
            case anthropic.APITimeoutError():
                return f"LLM request timed out after {self._timeout:.0f}s"
            case anthropic.APIConnectionError():
                return "could not connect to the Anthropic API"
            case _:
                return f"LLM request failed: {type(exc).__name__}"
