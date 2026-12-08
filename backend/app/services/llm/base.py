"""Provider-independent structured LLM interface."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class LLMResult(Generic[T]):
    """Schema-validated LLM response together with real provider telemetry."""

    parsed: T
    provider: str
    model: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class LLMProvider(Protocol):
    """Abstract interface implemented by concrete LLM providers (e.g. Gemini)."""

    provider_name: str
    model_name: str

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_content: str,
        schema: type[T],
        temperature: float = 0.0,
    ) -> LLMResult[T]:
        """Execute a structured JSON generation request and validate against ``schema``."""
        ...
