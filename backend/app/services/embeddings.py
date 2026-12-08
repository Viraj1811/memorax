"""Local Sentence Transformers embedding service and cosine similarity utilities."""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.config import Settings
from app.core.errors import ProviderError

logger = logging.getLogger(__name__)

_MODEL_CACHE: dict[tuple[str, bool], Any] = {}
_MODEL_LOCK = threading.Lock()
_VECTOR_CACHE: dict[tuple[str, str], list[float]] = {}
_VECTOR_CACHE_LIMIT = 2048


@dataclass(frozen=True)
class EmbeddingResult:
    vector: list[float]
    provider: str
    model: str
    dimension: int
    latency_ms: float


class EmbeddingProvider(Protocol):
    """Interface for text embedding providers."""

    provider_name: str
    model_name: str
    dimension: int

    def embed_text(self, text: str) -> EmbeddingResult: ...

    def embed_batch(self, texts: list[str]) -> list[list[float]]: ...


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = sum(float(a) * float(b) for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(float(a) * float(a) for a in vec_a))
    norm_b = math.sqrt(sum(float(b) * float(b) for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def build_memory_embedding_text(
    *,
    subject: str,
    predicate: str,
    statement: str,
    scope: str | None = None,
    context: dict[str, Any] | None = None,
) -> str:
    """Build canonical text representation of a memory for embedding."""
    parts = [f"{subject} {predicate}", statement]
    if scope and scope != "global":
        parts.append(f"scope={scope}")
    if context:
        ctx_str = " ".join(f"{k}={v}" for k, v in sorted(context.items()))
        if ctx_str:
            parts.append(ctx_str)
    return " | ".join(parts)


def _load_sentence_transformer(model_name: str, local_files_only: bool) -> Any:
    cache_key = (model_name, local_files_only)
    cached = _MODEL_CACHE.get(cache_key)
    if cached is not None:
        return cached

    with _MODEL_LOCK:
        cached = _MODEL_CACHE.get(cache_key)
        if cached is not None:
            return cached

        # Cap OpenBLAS/OMP threads before importing torch/numpy on Windows to prevent
        # thread-pool memory allocation failures in constrained environments.
        os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
        os.environ.setdefault("OMP_NUM_THREADS", "1")

        try:
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(model_name, local_files_only=local_files_only)
        except Exception as exc:  # noqa: BLE001
            logger.exception("embedding_model_load_failed", extra={"model": model_name})
            raise ProviderError(
                f"Failed to load local embedding model {model_name!r}.",
                code="embedding_model_unavailable",
                status_code=503,
            ) from exc

        _MODEL_CACHE[cache_key] = model
        return model


class SentenceTransformerEmbeddingProvider:
    """Local Sentence Transformers embedding generator."""

    provider_name = "sentence_transformers"

    def __init__(
        self,
        *,
        model_name: str,
        dimension: int,
        local_files_only: bool = False,
    ) -> None:
        self.model_name = model_name
        self.dimension = dimension
        self._local_files_only = local_files_only

    def embed_text(self, text: str) -> EmbeddingResult:
        started = time.perf_counter()
        vectors = self.embed_batch([text])
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        return EmbeddingResult(
            vector=vectors[0],
            provider=self.provider_name,
            model=self.model_name,
            dimension=self.dimension,
            latency_ms=latency_ms,
        )

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        results: list[list[float] | None] = [None] * len(texts)
        missing_idx: list[int] = []
        missing_texts: list[str] = []

        for idx, text in enumerate(texts):
            cached = _VECTOR_CACHE.get((self.model_name, text))
            if cached is not None:
                results[idx] = list(cached)
            else:
                missing_idx.append(idx)
                missing_texts.append(text)

        if missing_texts:
            import torch

            model = _load_sentence_transformer(self.model_name, self._local_files_only)
            with torch.inference_mode():
                encoded = model.encode(
                    missing_texts,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
            computed = [[float(x) for x in row] for row in encoded]
            for vec in computed:
                if len(vec) != self.dimension:
                    raise ProviderError(
                        f"Embedding model {self.model_name!r} produced dimension {len(vec)}, "
                        f"expected EMBEDDING_DIMENSION={self.dimension}.",
                        code="embedding_dimension_mismatch",
                        status_code=500,
                    )
            for idx, text, vec in zip(missing_idx, missing_texts, computed, strict=True):
                results[idx] = vec
                if len(_VECTOR_CACHE) >= _VECTOR_CACHE_LIMIT:
                    _VECTOR_CACHE.clear()
                _VECTOR_CACHE[(self.model_name, text)] = list(vec)

        return [vec for vec in results if vec is not None]


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Construct the configured local embedding provider."""
    return SentenceTransformerEmbeddingProvider(
        model_name=settings.embedding_model,
        dimension=settings.embedding_dimension,
        local_files_only=settings.embedding_local_files_only,
    )
