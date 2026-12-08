"""Workspace-scoped memory endpoints: CRUD, version history, provenance, and relationships."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.deps import (
    AuthDep,
    DbSession,
    EmbeddingProviderDep,
    LLMProviderDep,
    SettingsDep,
)
from app.models.conflict import ResolutionActorType
from app.models.memory import MemoryStatus
from app.repositories.memories import MemoryRepository
from app.repositories.telemetry import TelemetryRepository
from app.schemas.common import ErrorResponse
from app.schemas.extraction import (
    ExtractMemoriesRequest,
    ExtractMemoriesResponse,
    MemorySearchHit,
    MemorySearchRequest,
    MemorySearchResponse,
    SearchTelemetry,
)
from app.schemas.memory import (
    InferenceMetricCreate,
    MemoryCreate,
    MemoryDetailRead,
    MemoryListResponse,
    MemoryProvenanceRead,
    MemoryRead,
    MemoryRelationshipCreate,
    MemoryRelationshipRead,
    MemoryUpdate,
    MemoryVersionListResponse,
    MemoryVersionRead,
    ProvenanceLineageEntry,
    ResolutionEventRead,
    SourceRead,
)
from app.schemas.resolution import IngestMemoriesResponse, IngestRequest
from app.schemas.temporal import (
    MemoryHistoryResponse,
    SnapshotCompareResponse,
    TemporalSnapshotResponse,
    TemporalTimelineResponse,
)
from app.services.conflict_engine import ConflictResolutionEngine
from app.services.extraction import FactExtractionService
from app.services.retrieval import HybridRetrievalService
from app.services.temporal import TemporalQueryService

router = APIRouter(prefix="/memories", tags=["memories"])
_repo = MemoryRepository()
_telemetry_repo = TelemetryRepository()
_retrieval_service = HybridRetrievalService(_repo)
_extraction_service = FactExtractionService(
    telemetry_repo=_telemetry_repo,
    retrieval_service=_retrieval_service,
)
_resolution_engine = ConflictResolutionEngine(
    memory_repo=_repo,
    telemetry_repo=_telemetry_repo,
    retrieval_service=_retrieval_service,
    extraction_service=_extraction_service,
)
_temporal_service = TemporalQueryService(memory_repo=_repo)

_AUTH_ERRORS: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse, "description": "Missing or invalid API key"},
}


@router.post(
    "",
    response_model=MemoryDetailRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a memory (idempotent when idempotency_key is provided)",
    responses={
        **_AUTH_ERRORS,
        200: {"model": MemoryDetailRead, "description": "Idempotent replay of existing memory"},
        409: {"model": ErrorResponse, "description": "Idempotency key conflict"},
        422: {"model": ErrorResponse, "description": "Validation error"},
    },
)
def create_memory(
    payload: MemoryCreate,
    response: Response,
    context: AuthDep,
    session: DbSession,
    settings: SettingsDep,
) -> MemoryDetailRead:
    memory, created = _repo.create_memory(
        session,
        workspace_id=context.workspace_id,
        payload=payload,
        expected_embedding_dim=settings.embedding_dimension,
        actor_type=ResolutionActorType.API_AGENT,
        actor_id=str(context.api_key_id),
    )
    if not created:
        response.status_code = status.HTTP_200_OK
        response.headers["X-Idempotent-Replay"] = "true"
    loaded = _repo.get_memory(
        session,
        workspace_id=context.workspace_id,
        memory_id=memory.id,
        with_details=True,
    )
    return MemoryDetailRead.model_validate(loaded)


@router.get(
    "",
    response_model=MemoryListResponse,
    summary="List and filter memories (supports bitemporal point-in-time queries)",
    responses=_AUTH_ERRORS,
)
def list_memories(
    context: AuthDep,
    session: DbSession,
    memory_status: Annotated[MemoryStatus | None, Query(alias="status")] = None,
    subject: Annotated[str | None, Query(max_length=255)] = None,
    predicate: Annotated[str | None, Query(max_length=255)] = None,
    scope: Annotated[str | None, Query(max_length=120)] = None,
    source_type: Annotated[str | None, Query(max_length=64)] = None,
    min_confidence: Annotated[float | None, Query(ge=0.0, le=1.0)] = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
    valid_at: Annotated[datetime | None, Query()] = None,
    recorded_at: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MemoryListResponse:
    items, total = _repo.list_memories(
        session,
        workspace_id=context.workspace_id,
        status=memory_status,
        subject=subject,
        predicate=predicate,
        scope=scope,
        source_type=source_type,
        min_confidence=min_confidence,
        search=search,
        valid_at=valid_at,
        recorded_at=recorded_at,
        limit=limit,
        offset=offset,
    )
    return MemoryListResponse(
        items=[MemoryRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/relationships",
    response_model=MemoryRelationshipRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a directed relationship between two memories in the workspace",
    responses={
        **_AUTH_ERRORS,
        404: {"model": ErrorResponse, "description": "Referenced memory or source not found"},
        409: {"model": ErrorResponse, "description": "Relationship already exists"},
    },
)
def create_relationship(
    payload: MemoryRelationshipCreate,
    context: AuthDep,
    session: DbSession,
) -> MemoryRelationshipRead:
    rel = _repo.create_relationship(
        session, workspace_id=context.workspace_id, payload=payload
    )
    return MemoryRelationshipRead.model_validate(rel)


@router.post(
    "/ingest",
    response_model=IngestMemoriesResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest natural language or structured facts through the conflict resolution engine",
    responses={
        **_AUTH_ERRORS,
        200: {"model": IngestMemoriesResponse, "description": "Idempotent replay"},
        409: {"model": ErrorResponse, "description": "Idempotency or concurrency conflict"},
        429: {"model": ErrorResponse, "description": "LLM provider rate limited"},
        502: {"model": ErrorResponse, "description": "Provider error or malformed output"},
        503: {"model": ErrorResponse, "description": "LLM provider not configured"},
        504: {"model": ErrorResponse, "description": "LLM provider timeout"},
    },
)
def ingest_memories(
    payload: IngestRequest,
    response: Response,
    context: AuthDep,
    session: DbSession,
    llm_provider: LLMProviderDep,
    embedding_provider: EmbeddingProviderDep,
) -> IngestMemoriesResponse:
    result = _resolution_engine.ingest(
        session,
        workspace_id=context.workspace_id,
        payload=payload,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
        actor_id=str(context.api_key_id),
    )
    if result.idempotent_replay:
        response.status_code = status.HTTP_200_OK
        response.headers["X-Idempotent-Replay"] = "true"
    return result


@router.post(
    "/extract",
    response_model=ExtractMemoriesResponse,
    summary="Extract structured facts from natural language and retrieve candidate memories",
    responses={
        **_AUTH_ERRORS,
        429: {"model": ErrorResponse, "description": "LLM provider rate limited"},
        502: {"model": ErrorResponse, "description": "Provider error or malformed output"},
        503: {"model": ErrorResponse, "description": "LLM provider not configured"},
        504: {"model": ErrorResponse, "description": "LLM provider timeout"},
    },
)
def extract_memories(
    payload: ExtractMemoriesRequest,
    context: AuthDep,
    session: DbSession,
    llm_provider: LLMProviderDep,
    embedding_provider: EmbeddingProviderDep,
) -> ExtractMemoriesResponse:
    return _extraction_service.extract(
        session,
        workspace_id=context.workspace_id,
        payload=payload,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
    )


@router.post(
    "/search",
    response_model=MemorySearchResponse,
    summary="Hybrid memory retrieval: normalized entity/predicate matching + vector similarity",
    responses={
        **_AUTH_ERRORS,
        503: {"model": ErrorResponse, "description": "Embedding model unavailable"},
    },
)
def search_memories(
    payload: MemorySearchRequest,
    context: AuthDep,
    session: DbSession,
    embedding_provider: EmbeddingProviderDep,
) -> MemorySearchResponse:
    out = _retrieval_service.search(
        session,
        workspace_id=context.workspace_id,
        embedding_provider=embedding_provider,
        query=payload.query,
        subject=payload.subject,
        predicate=payload.predicate,
        scope=payload.scope,
        context=payload.context,
        statuses=payload.statuses,
        min_confidence=payload.min_confidence,
        valid_at=payload.valid_at,
        recorded_at=payload.recorded_at,
        min_similarity=payload.min_similarity,
        top_k=payload.top_k,
    )
    _telemetry_repo.record_inference_metric(
        session,
        workspace_id=context.workspace_id,
        payload=InferenceMetricCreate(
            operation="semantic_search",
            provider=out.embedding_provider,
            model_name=out.embedding_model,
            latency_ms=out.latency_ms,
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            success=True,
            metadata_json={"result_count": len(out.candidates)},
        ),
    )
    return MemorySearchResponse(
        workspace_id=context.workspace_id,
        normalized_subject=out.normalized_subject,
        normalized_predicate=out.normalized_predicate,
        results=[
            MemorySearchHit(
                memory=MemoryRead.model_validate(hit.memory),
                normalized_entity_match=hit.normalized_entity_match,
                normalized_predicate_match=hit.normalized_predicate_match,
                semantic_similarity=hit.semantic_similarity,
                hybrid_score=hit.hybrid_score,
                match_type=hit.match_type,
                contradiction_proven=hit.contradiction_proven,
                match_note=hit.match_note,
            )
            for hit in out.candidates
        ],
        telemetry=SearchTelemetry(
            embedding_provider=out.embedding_provider,
            embedding_model=out.embedding_model,
            embedding_dimension=out.embedding_dimension,
            latency_ms=out.latency_ms,
        ),
    )


@router.get(
    "/timeline",
    response_model=TemporalTimelineResponse,
    summary="Retrieve chronological bitemporal timeline across workspace memories",
    responses=_AUTH_ERRORS,
)
def get_memory_timeline(
    context: AuthDep,
    session: DbSession,
    memory_id: Annotated[uuid.UUID | None, Query()] = None,
    subject: Annotated[str | None, Query(max_length=255)] = None,
    predicate: Annotated[str | None, Query(max_length=255)] = None,
    scope: Annotated[str | None, Query(max_length=120)] = None,
    valid_from: Annotated[datetime | None, Query()] = None,
    valid_to: Annotated[datetime | None, Query()] = None,
    known_at: Annotated[datetime | None, Query()] = None,
    reference_time: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TemporalTimelineResponse:
    return _temporal_service.get_timeline(
        session,
        workspace_id=context.workspace_id,
        memory_id=memory_id,
        subject=subject,
        predicate=predicate,
        scope=scope,
        valid_from=valid_from,
        valid_to=valid_to,
        known_at=known_at,
        reference_time=reference_time,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/snapshot",
    response_model=TemporalSnapshotResponse,
    summary="Reconstruct bitemporal memory snapshot as of valid_at and/or known_at",
    responses=_AUTH_ERRORS,
)
def get_memory_snapshot(
    context: AuthDep,
    session: DbSession,
    valid_at: Annotated[datetime | None, Query()] = None,
    known_at: Annotated[datetime | None, Query()] = None,
    query: Annotated[str | None, Query(max_length=500)] = None,
    reference_time: Annotated[datetime | None, Query()] = None,
    subject: Annotated[str | None, Query(max_length=255)] = None,
    predicate: Annotated[str | None, Query(max_length=255)] = None,
    scope: Annotated[str | None, Query(max_length=120)] = None,
    statuses: Annotated[list[MemoryStatus] | None, Query(alias="status")] = None,
    include_future: bool = False,
    include_expired: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TemporalSnapshotResponse:
    return _temporal_service.get_snapshot(
        session,
        workspace_id=context.workspace_id,
        valid_at=valid_at,
        known_at=known_at,
        query=query,
        reference_time=reference_time,
        subject=subject,
        predicate=predicate,
        scope=scope,
        statuses=statuses,
        include_future=include_future,
        include_expired=include_expired,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/compare",
    response_model=SnapshotCompareResponse,
    summary="Compare two historical snapshots across valid time and/or transaction time",
    responses=_AUTH_ERRORS,
)
def compare_memory_snapshots(
    from_valid_at: Annotated[datetime, Query()],
    to_valid_at: Annotated[datetime, Query()],
    context: AuthDep,
    session: DbSession,
    from_known_at: Annotated[datetime | None, Query()] = None,
    to_known_at: Annotated[datetime | None, Query()] = None,
    subject: Annotated[str | None, Query(max_length=255)] = None,
    predicate: Annotated[str | None, Query(max_length=255)] = None,
    scope: Annotated[str | None, Query(max_length=120)] = None,
) -> SnapshotCompareResponse:
    return _temporal_service.compare_snapshots(
        session,
        workspace_id=context.workspace_id,
        from_valid_at=from_valid_at,
        to_valid_at=to_valid_at,
        from_known_at=from_known_at,
        to_known_at=to_known_at,
        subject=subject,
        predicate=predicate,
        scope=scope,
    )


@router.get(
    "/{memory_id}",
    response_model=MemoryDetailRead,
    summary="Retrieve a single memory with its latest source and version history",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Memory not found"}},
)
def get_memory(
    memory_id: uuid.UUID,
    context: AuthDep,
    session: DbSession,
) -> MemoryDetailRead:
    memory = _repo.get_memory(
        session,
        workspace_id=context.workspace_id,
        memory_id=memory_id,
        with_details=True,
    )
    return MemoryDetailRead.model_validate(memory)


@router.post(
    "/{memory_id}/versions",
    response_model=MemoryDetailRead,
    status_code=status.HTTP_201_CREATED,
    summary="Append a new version to a memory (never mutates or deletes prior versions)",
    responses={
        **_AUTH_ERRORS,
        404: {"model": ErrorResponse, "description": "Memory not found"},
        409: {"model": ErrorResponse, "description": "Concurrent modification"},
    },
)
def append_memory_version(
    memory_id: uuid.UUID,
    payload: MemoryUpdate,
    context: AuthDep,
    session: DbSession,
    settings: SettingsDep,
) -> MemoryDetailRead:
    _repo.append_version(
        session,
        workspace_id=context.workspace_id,
        memory_id=memory_id,
        payload=payload,
        expected_embedding_dim=settings.embedding_dimension,
        actor_type=ResolutionActorType.API_AGENT,
        actor_id=str(context.api_key_id),
    )
    loaded = _repo.get_memory(
        session,
        workspace_id=context.workspace_id,
        memory_id=memory_id,
        with_details=True,
    )
    return MemoryDetailRead.model_validate(loaded)


@router.get(
    "/{memory_id}/history",
    response_model=MemoryHistoryResponse,
    summary="Retrieve complete bitemporal history, sources, and audit events for a memory",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Memory not found"}},
)
def get_memory_history(
    memory_id: uuid.UUID,
    context: AuthDep,
    session: DbSession,
    known_at: Annotated[datetime | None, Query()] = None,
    valid_at: Annotated[datetime | None, Query()] = None,
    reference_time: Annotated[datetime | None, Query()] = None,
) -> MemoryHistoryResponse:
    return _temporal_service.get_memory_history(
        session,
        workspace_id=context.workspace_id,
        memory_id=memory_id,
        known_at=known_at,
        valid_at=valid_at,
        reference_time=reference_time,
    )


@router.get(
    "/{memory_id}/versions",
    response_model=MemoryVersionListResponse,
    summary="Retrieve append-only bitemporal version history for a memory",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Memory not found"}},
)
def list_memory_versions(
    memory_id: uuid.UUID,
    context: AuthDep,
    session: DbSession,
    valid_at: Annotated[datetime | None, Query()] = None,
    recorded_at: Annotated[datetime | None, Query()] = None,
) -> MemoryVersionListResponse:
    versions = _repo.list_versions(
        session,
        workspace_id=context.workspace_id,
        memory_id=memory_id,
        valid_at=valid_at,
        recorded_at=recorded_at,
    )
    return MemoryVersionListResponse(
        memory_id=memory_id,
        workspace_id=context.workspace_id,
        versions=[MemoryVersionRead.model_validate(v) for v in versions],
    )


@router.get(
    "/{memory_id}/provenance",
    response_model=MemoryProvenanceRead,
    summary="Retrieve source provenance, version lineage, and audit events for a memory",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Memory not found"}},
)
def get_memory_provenance(
    memory_id: uuid.UUID,
    context: AuthDep,
    session: DbSession,
) -> MemoryProvenanceRead:
    sources, lineage, events = _repo.get_provenance(
        session, workspace_id=context.workspace_id, memory_id=memory_id
    )
    return MemoryProvenanceRead(
        memory_id=memory_id,
        workspace_id=context.workspace_id,
        sources=[SourceRead.model_validate(s) for s in sources],
        lineage=[
            ProvenanceLineageEntry(
                version=MemoryVersionRead.model_validate(ver),
                source=SourceRead.model_validate(src) if src is not None else None,
            )
            for ver, src in lineage
        ],
        resolution_events=[ResolutionEventRead.model_validate(ev) for ev in events],
    )


@router.get(
    "/{memory_id}/relationships",
    response_model=list[MemoryRelationshipRead],
    summary="List relationships connected to a memory",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Memory not found"}},
)
def list_memory_relationships(
    memory_id: uuid.UUID,
    context: AuthDep,
    session: DbSession,
) -> list[MemoryRelationshipRead]:
    relationships = _repo.list_relationships(
        session, workspace_id=context.workspace_id, memory_id=memory_id
    )
    return [MemoryRelationshipRead.model_validate(r) for r in relationships]
