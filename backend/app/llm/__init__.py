"""Optional LLM helpers. Used only to *name* subprocesses, never to build the
decomposition (course rule). See ``naming.py``."""

from __future__ import annotations

from app.llm.cache import NameCache
from app.llm.config import LLMSettings, load_settings
from app.llm.naming import ClusterInfo, ClusterName, NamingService, fallback_name
from app.llm.provider import LLMError, LLMProvider, OpenRouterProvider


def build_naming_service(settings: LLMSettings | None = None) -> NamingService:
    """Service from settings: real provider only if an API key is configured."""
    s = settings or load_settings()
    provider = (
        OpenRouterProvider(s.api_key, s.model, s.base_url, s.timeout_seconds) if s.api_key else None
    )
    return NamingService(provider, NameCache(s.cache_dir), model=s.model, batch_size=s.batch_size)


__all__ = [
    "ClusterInfo",
    "ClusterName",
    "LLMError",
    "LLMProvider",
    "NameCache",
    "NamingService",
    "OpenRouterProvider",
    "build_naming_service",
    "fallback_name",
    "load_settings",
]
