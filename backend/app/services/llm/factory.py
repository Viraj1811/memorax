"""LLM provider factory."""

from __future__ import annotations

from app.core.config import Settings
from app.core.errors import ProviderNotConfiguredError
from app.services.llm.base import LLMProvider
from app.services.llm.gemini import GeminiLLMProvider


def build_llm_provider(settings: Settings) -> LLMProvider:
    """Instantiate the configured LLM provider from application settings."""
    if settings.llm_provider == "gemini":
        return GeminiLLMProvider(
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
    raise ProviderNotConfiguredError(f"Unsupported LLM provider: {settings.llm_provider}")
