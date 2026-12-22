"""Provider selection and the Anthropic provider.

The real SDK runs against an in-process transport, so the tests see the exact
HTTP request without any network access (see conftest._no_network).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import anthropic
import httpx2
import pytest

from app.llm import (
    AnthropicProvider,
    ClusterInfo,
    LLMError,
    NameCache,
    NamingService,
    OpenRouterProvider,
    build_naming_service,
    build_provider,
    load_settings,
)
from app.llm.naming import REPLY_SCHEMA

KEY = "sk-ant-test-key"
NAMES = {"clusters": [{"id": "sp::1", "name": "Order Handling", "short_description": "Handles orders."}]}


# ---- which provider is used ------------------------------------------------- #
@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Callable:
    """Load settings from exactly the given variables (no .env, no real environment)."""
    names = (
        "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "LLM_PROVIDER", "LLM_MODEL",
        "LLM_BASE_URL", "LLM_TIMEOUT_SECONDS", "LLM_BATCH_SIZE",
    )

    def load(**env: str):
        for name in names:
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path))
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        return load_settings(env_file=None)

    return load


def test_anthropic_key_alone_selects_claude(settings) -> None:
    s = settings(ANTHROPIC_API_KEY=f" {KEY} ", OPENROUTER_API_KEY="")  # blank line left in .env
    assert (s.provider, s.api_key, s.model, s.timeout_seconds) == ("anthropic", KEY, "claude-opus-5-6", 90)
    assert isinstance(build_provider(s), AnthropicProvider)
    service = build_naming_service(s)
    assert service.available and service.model == "claude-opus-5-6"


def test_openrouter_setup_is_unchanged(settings) -> None:
    s = settings(OPENROUTER_API_KEY="or-key")
    assert (s.provider, s.api_key, s.model, s.timeout_seconds) == ("openrouter", "or-key", "openai/gpt-4.1-mini", 30)
    assert isinstance(build_provider(s), OpenRouterProvider)


@pytest.mark.parametrize(
    ("choice", "expected"), [("", "openrouter"), ("Anthropic", "anthropic"), ("openrouter", "openrouter")]
)
def test_llm_provider_decides_between_two_keys(settings, choice: str, expected: str) -> None:
    s = settings(ANTHROPIC_API_KEY=KEY, OPENROUTER_API_KEY="or-key", LLM_PROVIDER=choice)
    assert s.provider == expected


def test_model_and_timeout_can_be_changed(settings) -> None:
    s = settings(ANTHROPIC_API_KEY=KEY, LLM_MODEL="claude-haiku-5-5", LLM_TIMEOUT_SECONDS="20")
    assert (s.model, s.timeout_seconds) == ("claude-haiku-5-5", 20)


def test_no_key_for_the_chosen_provider_means_no_provider(settings) -> None:
    assert build_provider(settings()) is None
    # the key of the other provider is never used instead
    assert build_provider(settings(OPENROUTER_API_KEY="or-key", LLM_PROVIDER="anthropic")) is None


def test_unknown_provider_is_an_error(settings) -> None:
    with pytest.raises(ValueError, match="LLM_PROVIDER must be one of anthropic, openrouter"):
        settings(ANTHROPIC_API_KEY=KEY, LLM_PROVIDER="claude")


# ---- Anthropic requests and replies ------------------------------------------- #
def message(*texts: str, stop_reason: str = "end_turn") -> httpx2.Response:
    content = [{"type": "thinking", "thinking": "", "signature": "s"}, *({"type": "text", "text": t} for t in texts)]
    return httpx2.Response(
        200,
        json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
            "content": content, "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        },
    )


def error(status: int, text: str = "details") -> httpx2.Response:
    return httpx2.Response(status, json={"type": "error", "error": {"type": "some_error", "message": text}})


def provider(
    answer: httpx2.Response | Exception, model: str = "claude-opus-5-6"
) -> tuple[AnthropicProvider, list[httpx2.Request]]:
    """A provider whose API always gives ``answer``, plus the requests it receives."""
    requests: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = anthropic.Anthropic(
        api_key=KEY,
        base_url="https://api.anthropic.com",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle)),
    )
    return AnthropicProvider(KEY, model, REPLY_SCHEMA, timeout_seconds=90, client=client), requests


def test_request_uses_the_messages_api_with_a_schema() -> None:
    claude, requests = provider(message(json.dumps(NAMES)))
    assert json.loads(claude.complete("the system prompt", "the clusters")) == NAMES

    (request,) = requests
    body = json.loads(request.content)
    assert request.url.path == "/v1/messages" and request.headers["authorization"] == f"Bearer {KEY}"
    assert body["model"] == "claude-opus-5-6" and body["system"] == "the system prompt"
    assert body["messages"] == [{"role": "user", "content": "the clusters"}]
    assert body["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": REPLY_SCHEMA}}
    # rejected by current Claude models
    assert not {"temperature", "response_format", "thinking"} & body.keys()


@pytest.mark.parametrize(
    ("model", "fallback", "effort"),
    [
        ("claude-opus-5-6", True, True),
        ("claude-sonnet-5-6", True, True),
        ("claude-haiku-5-5", False, True),
        ("claude-haiku-4-5", False, False),
    ],
)
def test_only_options_the_model_supports_are_sent(model: str, fallback: bool, effort: bool) -> None:
    claude, requests = provider(message(json.dumps(NAMES)), model)
    claude.complete("s", "u")
    body = json.loads(requests[0].content)
    assert body.get("fallbacks") == ("default" if fallback else None)
    assert ("server-side-fallback-2026-07-01" in requests[0].headers.get("anthropic-beta", "")) == fallback
    assert ("effort" in body["output_config"]) == effort


def test_last_text_block_is_the_reply() -> None:
    claude, _ = provider(message("Let me see.", json.dumps(NAMES)))
    assert json.loads(claude.complete("s", "u")) == NAMES


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (message(stop_reason="refusal"), "declined"),
        (message('{"clusters": [', stop_reason="max_tokens"), "cut off"),
        (message(stop_reason="schema_enforcement_failed"), "did not match"),
        (message(" "), "empty reply"),
        (error(400, "Your credit balance is too low"), "HTTP 400: Your credit balance is too low"),
        (error(401), "check ANTHROPIC_API_KEY"),
        (error(403), "may not use claude-opus-5-6"),
        (error(404), "check LLM_MODEL"),
        (error(429), "HTTP 429"),
        (error(529), "HTTP 529"),
        (httpx2.ReadTimeout("slow"), "timed out after 90s"),
        (httpx2.ConnectError("offline"), "could not connect"),
    ],
)
def test_problems_become_readable_errors(answer: httpx2.Response | Exception, expected: str) -> None:
    claude, _ = provider(answer)
    with pytest.raises(LLMError) as caught:
        claude.complete("s", "u")
    assert expected in str(caught.value) and KEY not in str(caught.value)


def test_naming_with_claude_end_to_end(tmp_path: Path) -> None:
    cluster = ClusterInfo(id="sp::1", activities=["Pick", "Pack"], fallback="Pick +1")

    refused, _ = provider(error(401))
    names, warnings = NamingService(refused, NameCache(tmp_path), model="").name_clusters([cluster])
    assert names["sp::1"].name == "Pick +1" and "check ANTHROPIC_API_KEY" in warnings[0]

    claude, requests = provider(message(json.dumps(NAMES)))
    for source in ("llm", "cache"):  # the second run needs no request
        names, warnings = NamingService(claude, NameCache(tmp_path), model="").name_clusters([cluster])
        assert (names["sp::1"].name, names["sp::1"].source, warnings) == ("Order Handling", source, [])
        assert names["sp::1"].model == "claude-opus-5-6"
    assert len(requests) == 1
