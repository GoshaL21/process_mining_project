"""LLM settings, read from environment variables / ``backend/.env``.

Variables (see ``backend/.env.example``):
    ANTHROPIC_API_KEY    use Claude directly through Anthropic's API
    OPENROUTER_API_KEY   use OpenRouter or another OpenAI-compatible endpoint
    LLM_PROVIDER         ``anthropic`` or ``openrouter``; only needed if both keys
                         are set (default then: OpenRouter)
    LLM_MODEL            model id in the provider's own notation, e.g.
                         ``claude-opus-5-6`` or ``openai/gpt-4.1-mini``
    LLM_BASE_URL         OpenAI-compatible endpoint (default: OpenRouter)
    LLM_TIMEOUT_SECONDS  per-request timeout (default: 90 Anthropic, 30 OpenRouter)
    LLM_BATCH_SIZE       clusters per request (default 25)
    LLM_CACHE_DIR        where cached names are stored (default ``backend/.cache``)

Without a key for the chosen provider no request is ever sent.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"


class ProviderDefaults(NamedTuple):
    key_variable: str
    model: str
    timeout_seconds: float


# In order of preference when several keys are set and LLM_PROVIDER is not.
PROVIDERS = {
    "openrouter": ProviderDefaults("OPENROUTER_API_KEY", "openai/gpt-4.1-mini", 30.0),
    # Current Claude models think before they answer, so allow more time.
    "anthropic": ProviderDefaults("ANTHROPIC_API_KEY", "claude-opus-5-6", 90.0),
}


@dataclass(frozen=True)
class LLMSettings:
    provider: str  # a key of PROVIDERS
    api_key: str | None
    model: str
    base_url: str
    timeout_seconds: float
    batch_size: int
    cache_dir: Path

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)


def _text(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def _choose_provider() -> str:
    """LLM_PROVIDER if set, else the first provider that has a key."""
    chosen = _text("LLM_PROVIDER").lower()
    if chosen:
        if chosen not in PROVIDERS:
            # Do not guess: the wrong guess would send the log's activity names elsewhere.
            raise ValueError(f"LLM_PROVIDER must be one of {', '.join(sorted(PROVIDERS))}, not {chosen!r}")
        return chosen
    return next((name for name, p in PROVIDERS.items() if _text(p.key_variable)), "openrouter")


def load_settings(env_file: Path | None = BACKEND_DIR / ".env") -> LLMSettings:
    """Read settings; values already in the environment win over the .env file."""
    if env_file is not None and env_file.exists():
        load_dotenv(env_file, override=False)
    cache_dir = Path(os.getenv("LLM_CACHE_DIR") or BACKEND_DIR / ".cache")
    if not cache_dir.is_absolute():
        cache_dir = BACKEND_DIR / cache_dir
    provider = _choose_provider()
    defaults = PROVIDERS[provider]
    return LLMSettings(
        provider=provider,
        api_key=_text(defaults.key_variable) or None,
        model=_text("LLM_MODEL") or defaults.model,
        base_url=(os.getenv("LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/"),
        timeout_seconds=_float("LLM_TIMEOUT_SECONDS", defaults.timeout_seconds),
        batch_size=max(1, int(_float("LLM_BATCH_SIZE", 25))),
        cache_dir=cache_dir,
    )
