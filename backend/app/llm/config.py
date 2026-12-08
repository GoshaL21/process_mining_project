"""LLM settings, read from environment variables / ``backend/.env``.

Variables (see ``backend/.env.example``):
    OPENROUTER_API_KEY   API key; without it no request is ever sent
    LLM_MODEL            model id, e.g. ``openai/gpt-4.1-mini``
    LLM_BASE_URL         OpenAI-compatible endpoint (default: OpenRouter)
    LLM_TIMEOUT_SECONDS  per-request timeout (default 30)
    LLM_BATCH_SIZE       clusters per request (default 25)
    LLM_CACHE_DIR        where cached names are stored (default ``backend/.cache``)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_MODEL = "openai/gpt-4.1-mini"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"


@dataclass(frozen=True)
class LLMSettings:
    api_key: str | None
    model: str
    base_url: str
    timeout_seconds: float
    batch_size: int
    cache_dir: Path

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def load_settings(env_file: Path | None = BACKEND_DIR / ".env") -> LLMSettings:
    """Read settings; values already in the environment win over the .env file."""
    if env_file is not None and env_file.exists():
        load_dotenv(env_file, override=False)
    cache_dir = Path(os.getenv("LLM_CACHE_DIR") or BACKEND_DIR / ".cache")
    if not cache_dir.is_absolute():
        cache_dir = BACKEND_DIR / cache_dir
    return LLMSettings(
        api_key=(os.getenv("OPENROUTER_API_KEY") or "").strip() or None,
        model=(os.getenv("LLM_MODEL") or DEFAULT_MODEL).strip(),
        base_url=(os.getenv("LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/"),
        timeout_seconds=_float("LLM_TIMEOUT_SECONDS", 30.0),
        batch_size=max(1, int(_float("LLM_BATCH_SIZE", 25))),
        cache_dir=cache_dir,
    )
