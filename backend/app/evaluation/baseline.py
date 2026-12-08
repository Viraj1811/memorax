"""Conventional append-only memory store with semantic top-k retrieval baseline."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.evaluation.dataset import BenchmarkFactSpec
from app.services.embeddings import (
    EmbeddingProvider,
    build_memory_embedding_text,
    cosine_similarity,
)


@dataclass(frozen=True)
class BaselineRecord:
    subject: str
    predicate: str
    value: Any
    statement: str
    scope: str
    context: dict[str, Any]
    vector: list[float]


@dataclass(frozen=True)
class BaselineHit:
    record: BaselineRecord
    similarity: float


class AppendOnlySemanticBaseline:
    """Conventional baseline: append-only statements + semantic top-k retrieval (no governance)."""

    def __init__(self, embedding_provider: EmbeddingProvider) -> None:
        self._embedder = embedding_provider
        self._records: list[BaselineRecord] = []

    def add_fact(self, fact: BenchmarkFactSpec) -> None:
        text = build_memory_embedding_text(
            subject=fact.subject,
            predicate=fact.predicate,
            statement=fact.statement,
            scope=fact.scope,
            context=fact.context,
        )
        vec = self._embedder.embed_text(text).vector
        self._records.append(
            BaselineRecord(
                subject=fact.subject,
                predicate=fact.predicate,
                value=fact.value,
                statement=fact.statement,
                scope=fact.scope,
                context=dict(fact.context),
                vector=vec,
            )
        )

    def retrieve(self, query: str, *, top_k: int = 5) -> list[BaselineHit]:
        if not self._records:
            return []
        q_vec = self._embedder.embed_text(query).vector
        scored = [
            BaselineHit(record=rec, similarity=cosine_similarity(q_vec, rec.vector))
            for rec in self._records
        ]
        scored.sort(key=lambda h: h.similarity, reverse=True)
        return scored[:top_k]
