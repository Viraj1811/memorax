"""Google Gemini structured-output provider built on google-genai."""

from __future__ import annotations

import json
import logging
import time
from typing import Any, TypeVar

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel, ValidationError

from app.core.errors import (
    ProviderError,
    ProviderNotConfiguredError,
    ProviderOutputError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from app.services.llm.base import LLMResult

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class GeminiLLMProvider:
    """Gemini implementation of ``LLMProvider`` with bounded retries and safe telemetry."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str | None,
        model_name: str = "gemini-2.5-flash",
        timeout_seconds: int = 30,
        max_retries: int = 2,
        client: Any | None = None,
    ) -> None:
        self._api_key = api_key
        self.model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._client = client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self._api_key:
            raise ProviderNotConfiguredError(
                "Gemini API key is not configured. Set GEMINI_API_KEY to enable AI extraction."
            )
        self._client = genai.Client(
            api_key=self._api_key,
            http_options=genai_types.HttpOptions(timeout=self._timeout_seconds * 1000),
        )
        return self._client

    def generate_structured(
        self,
        *,
        system_prompt: str,
        user_content: str,
        schema: type[T],
        temperature: float = 0.0,
    ) -> LLMResult[T]:
        client = self._get_client()

        started = time.perf_counter()
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0
        last_validation_error: str | None = None

        for attempt in range(self._max_retries + 1):
            contents = user_content
            if attempt > 0 and last_validation_error is not None:
                contents = (
                    f"{user_content}\n\n"
                    "[RETRY INSTRUCTION: Your previous response was not valid JSON matching the "
                    f"required schema ({last_validation_error}). Return strictly valid JSON.]"
                )

            config = genai_types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=temperature,
                response_mime_type="application/json",
                response_schema=schema,
            )

            try:
                response = client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=config,
                )
            except (TimeoutError, httpx.TimeoutException) as exc:
                logger.warning(
                    "llm_request_timeout",
                    extra={
                        "provider": self.provider_name,
                        "model": self.model_name,
                        "attempt": attempt + 1,
                    },
                )
                raise ProviderTimeoutError(
                    "The AI extraction provider timed out before responding."
                ) from exc
            except httpx.RequestError as exc:
                logger.warning(
                    "llm_request_network_error",
                    extra={
                        "provider": self.provider_name,
                        "model": self.model_name,
                        "attempt": attempt + 1,
                        "error_type": type(exc).__name__,
                    },
                )
                raise ProviderError(
                    "Network failure while contacting the AI extraction provider."
                ) from exc
            except genai_errors.APIError as exc:
                code = int(getattr(exc, "code", 0) or 0)
                if code in (429, 503) and attempt < self._max_retries:
                    logger.warning(
                        "llm_transient_error_retrying",
                        extra={
                            "provider": self.provider_name,
                            "model": self.model_name,
                            "status_code": code,
                            "attempt": attempt + 1,
                        },
                    )
                    time.sleep(0.4 * (attempt + 1))
                    continue
                self._handle_api_error(exc, attempt=attempt + 1)

            usage = getattr(response, "usage_metadata", None)
            if usage is not None:
                p_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
                c_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
                t_tok = int(getattr(usage, "total_token_count", 0) or (p_tok + c_tok))
                prompt_tokens += p_tok
                completion_tokens += c_tok
                total_tokens += t_tok

            raw_text = getattr(response, "text", None)
            if not isinstance(raw_text, str) or not raw_text.strip():
                last_validation_error = "empty_response"
                logger.warning(
                    "llm_empty_structured_output",
                    extra={
                        "provider": self.provider_name,
                        "model": self.model_name,
                        "attempt": attempt + 1,
                    },
                )
                continue

            try:
                parsed = schema.model_validate_json(raw_text)
                latency_ms = round((time.perf_counter() - started) * 1000, 2)
                logger.info(
                    "llm_structured_generation_succeeded",
                    extra={
                        "provider": self.provider_name,
                        "model": self.model_name,
                        "attempt": attempt + 1,
                        "latency_ms": latency_ms,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "total_tokens": total_tokens,
                    },
                )
                return LLMResult(
                    parsed=parsed,
                    provider=self.provider_name,
                    model=self.model_name,
                    latency_ms=latency_ms,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    total_tokens=total_tokens,
                )
            except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                last_validation_error = type(exc).__name__
                logger.warning(
                    "llm_invalid_structured_output",
                    extra={
                        "provider": self.provider_name,
                        "model": self.model_name,
                        "attempt": attempt + 1,
                        "error_type": last_validation_error,
                    },
                )

        raise ProviderOutputError(
            "The AI extraction provider returned malformed or schema-invalid output."
        )

    def _handle_api_error(self, exc: genai_errors.APIError, *, attempt: int) -> None:
        code = int(getattr(exc, "code", 0) or 0)
        logger.warning(
            "llm_provider_api_error",
            extra={
                "provider": self.provider_name,
                "model": self.model_name,
                "status_code": code,
                "attempt": attempt,
            },
        )
        if code == 429:
            raise ProviderRateLimitError(
                "The AI extraction provider rate limit was exceeded. Please retry shortly."
            ) from exc
        if code in (408, 504):
            raise ProviderTimeoutError(
                "The AI extraction provider timed out while processing the request."
            ) from exc
        if code == 503:
            raise ProviderError(
                "The AI extraction provider is temporarily unavailable. Please retry shortly.",
                code="provider_unavailable",
                status_code=503,
            ) from exc
        if code in (401, 403):
            raise ProviderError(
                "The configured AI provider credentials were rejected.",
                code="provider_auth_error",
                status_code=502,
            ) from exc
        raise ProviderError(
            "The AI extraction provider failed to complete the request."
        ) from exc
