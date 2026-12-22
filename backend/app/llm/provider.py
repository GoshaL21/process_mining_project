"""Provider interface for chat-completion LLMs + the OpenRouter implementation.

Any OpenAI-compatible endpoint works with ``OpenRouterProvider`` by changing
``LLM_BASE_URL``. Claude through Anthropic's own API is in
``anthropic_provider.py``. No test talks to a real API.
"""

from __future__ import annotations

from typing import Protocol

import httpx


class LLMError(RuntimeError):
    """Any failure of the provider (network, HTTP status, malformed response)."""


class LLMProvider(Protocol):
    """What the naming service needs from an LLM: one system+user prompt in,
    the raw text of the reply out. Must raise ``LLMError`` (or any exception)
    on failure; the caller falls back to non-LLM names."""

    model: str

    def complete(self, system: str, user: str) -> str: ...


class OpenRouterProvider:
    """Chat completions via OpenRouter (OpenAI-compatible API), temperature 0."""

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = "https://openrouter.ai/api/v1",
        timeout_seconds: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._timeout = timeout_seconds
        self._client = client

    def complete(self, system: str, user: str) -> str:
        payload = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            if self._client is not None:
                resp = self._client.post(self._url, json=payload, headers=headers, timeout=self._timeout)
            else:
                resp = httpx.post(self._url, json=payload, headers=headers, timeout=self._timeout)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
        except httpx.TimeoutException as exc:
            raise LLMError(f"LLM request timed out after {self._timeout:.0f}s") from exc
        except httpx.HTTPStatusError as exc:
            raise LLMError(f"LLM request failed with HTTP {exc.response.status_code}") from exc
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError(f"LLM request failed: {type(exc).__name__}") from exc
        if not isinstance(content, str) or not content.strip():
            raise LLMError("LLM returned an empty reply")
        return content
