"""Hybrid candidate retrieval: normalized entity/predicate matching + vector similarity."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.memory import Memory, MemoryStatus
from app.repositories.memories import MemoryRepository
from app.services.embeddings import (
    EmbeddingProvider,
    build_memory_embedding_text,
    cosine_similarity,
)
from app.services.normalization import normalize_entity, normalize_predicate

_CONTRADICTION_DISCLAIMER = (
    "Candidate match only; semantic similarity alone does not prove contradiction."
)


@dataclass(frozen=True)
class RetrievalCandidate:
    memory: Memory
    normalized_entity_match: bool
    normalized_predicate_match: bool
    semantic_similarity: float
    hybrid_score: float
    match_type: str
    contradiction_proven: bool = False
    match_note: str = _CONTRADICTION_DISCLAIMER


@dataclass(frozen=True)
class HybridSearchOutput:
    normalized_subject: str | None
    normalized_predicate: str | None
    candidates: list[RetrievalCandidate]
    embedding_provider: str
    embedding_model: str
    embedding_dimension: int
    latency_ms: float


class HybridRetrievalService:
    """Two-stage candidate retriever: normalized structured pre-matching then vector similarity."""

    def __init__(self, memory_repo: MemoryRepository | None = None) -> None:
        self._memories = memory_repo or MemoryRepository()

    def search(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        embedding_provider: EmbeddingProvider,
        query: str,
        subject: str | None = None,
        predicate: str | None = None,
        scope: str | None = None,
        context: dict[str, Any] | None = None,
        statuses: list[MemoryStatus] | None = None,
        min_confidence: float | None = None,
        valid_at: datetime | None = None,
        recorded_at: datetime | None = None,
        min_similarity: float = 0.0,
        top_k: int = 10,
    ) -> HybridSearchOutput:
        started = time.perf_counter()

        norm_query_subject = normalize_entity(subject) if subject else None
        norm_query_predicate = normalize_predicate(predicate) if predicate else None

        # Fetch workspace-scoped memories respecting bitemporal & structured filters.
        pool, _ = self._memories.list_memories(
            session,
            workspace_id=workspace_id,
            scope=scope,
            min_confidence=min_confidence,
            valid_at=valid_at,
            recorded_at=recorded_at,
            limit=500,
            offset=0,
        )

        allowed_statuses = {s.value for s in statuses} if statuses else None
        filtered: list[Memory] = []
        for mem in pool:
            if allowed_statuses is not None and mem.status not in allowed_statuses:
                continue
            if context and not _context_matches(mem.context, context):
                continue
            filtered.append(mem)

        if not filtered:
            return HybridSearchOutput(
                normalized_subject=norm_query_subject,
                normalized_predicate=norm_query_predicate,
                candidates=[],
                embedding_provider=embedding_provider.provider_name,
                embedding_model=embedding_provider.model_name,
                embedding_dimension=embedding_provider.dimension,
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
            )

        # Stage 1: Normalized entity & predicate matching before vector similarity.
        structured_flags: list[tuple[Memory, bool, bool]] = []
        for mem in filtered:
            entity_match = (
                norm_query_subject is not None
                and normalize_entity(mem.subject) == norm_query_subject
            )
            predicate_match = (
                norm_query_predicate is not None
                and normalize_predicate(mem.predicate) == norm_query_predicate
            )
            structured_flags.append((mem, entity_match, predicate_match))

        # Stage 2: Semantic similarity search using pgvector on PostgreSQL when available,
        # and local SentenceTransformer embeddings for unembedded rows or SQLite tests.
        query_embed = embedding_provider.embed_text(query)
        query_vec = query_embed.vector

        pgvector_scores: dict[uuid.UUID, float] = {}
        is_pg = (
            session.bind is not None
            and session.bind.dialect.name == "postgresql"
            and valid_at is None
            and recorded_at is None
        )
        if is_pg:
            pg_rows = session.execute(
                select(
                    Memory.id,
                    (1.0 - Memory.embedding.cosine_distance(query_vec)).label("similarity"),
                ).where(
                    Memory.workspace_id == workspace_id,
                    Memory.id.in_([m.id for m in filtered]),
                    Memory.embedding.is_not(None),
                )
            ).all()
            pgvector_scores = {
                row.id: max(-1.0, min(1.0, float(row.similarity))) for row in pg_rows
            }

        missing_indices: list[int] = []
        missing_texts: list[str] = []
        mem_vectors: list[list[float] | None] = []
        for idx, (mem, _, _) in enumerate(structured_flags):
            if mem.id in pgvector_scores:
                mem_vectors.append(None)
                continue
            if mem.embedding is not None and len(mem.embedding) == embedding_provider.dimension:
                mem_vectors.append([float(v) for v in mem.embedding])
            else:
                mem_vectors.append(None)
                missing_indices.append(idx)
                missing_texts.append(
                    build_memory_embedding_text(
                        subject=mem.subject,
                        predicate=mem.predicate,
                        statement=mem.statement,
                        scope=mem.scope,
                        context=mem.context,
                    )
                )

        if missing_texts:
            computed = embedding_provider.embed_batch(missing_texts)
            for idx, vec in zip(missing_indices, computed, strict=True):
                mem_vectors[idx] = vec

        ranked: list[tuple[int, float, float, RetrievalCandidate]] = []
        for idx, (mem, entity_match, predicate_match) in enumerate(structured_flags):
            if mem.id in pgvector_scores:
                sem_sim = round(pgvector_scores[mem.id], 4)
            else:
                vec = mem_vectors[idx]
                sem_sim = round(cosine_similarity(query_vec, vec), 4) if vec is not None else 0.0

            if not (entity_match or predicate_match) and sem_sim < min_similarity:
                continue

            if entity_match and predicate_match:
                priority = 3
                match_type = "normalized_entity_and_predicate"
            elif entity_match:
                priority = 2
                match_type = "normalized_entity_and_semantic"
            elif predicate_match:
                priority = 1
                match_type = "normalized_predicate_and_semantic"
            else:
                priority = 0
                match_type = "semantic_similarity"

            hybrid_score = round(
                min(
                    1.0,
                    0.65 * max(0.0, sem_sim)
                    + (0.25 if entity_match else 0.0)
                    + (0.10 if predicate_match else 0.0),
                ),
                4,
            )

            candidate = RetrievalCandidate(
                memory=mem,
                normalized_entity_match=entity_match,
                normalized_predicate_match=predicate_match,
                semantic_similarity=sem_sim,
                hybrid_score=hybrid_score,
                match_type=match_type,
                contradiction_proven=False,
                match_note=_CONTRADICTION_DISCLAIMER,
            )
            ranked.append((priority, hybrid_score, float(mem.confidence), candidate))

        ranked.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
        top_candidates = [item[3] for item in ranked[:top_k]]

        return HybridSearchOutput(
            normalized_subject=norm_query_subject,
            normalized_predicate=norm_query_predicate,
            candidates=top_candidates,
            embedding_provider=embedding_provider.provider_name,
            embedding_model=embedding_provider.model_name,
            embedding_dimension=embedding_provider.dimension,
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
        )


def _context_matches(memory_context: dict[str, Any], required_context: dict[str, Any]) -> bool:
    lowered_mem = {str(k).lower(): str(v).lower() for k, v in memory_context.items()}
    for key, expected in required_context.items():
        actual = lowered_mem.get(str(key).lower())
        if actual != str(expected).lower():
            return False
    return True
