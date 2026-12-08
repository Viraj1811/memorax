"""Workspace-scoped knowledge graph, relationship, and dependency impact endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from fastapi import status as http_status

from app.api.deps import AuthDep, DbSession
from app.models.memory import MemoryStatus
from app.models.memory_relationship import (
    ImpactPriority,
    ImpactStatus,
    RelationshipType,
)
from app.repositories.memories import MemoryRepository
from app.schemas.common import ErrorResponse
from app.schemas.graph import (
    GraphNeighborsResponse,
    GraphRelationshipCreate,
    ImpactAnalysisResponse,
    ImpactEventListResponse,
    ImpactEventRead,
    KnowledgeGraphResponse,
)
from app.schemas.memory import MemoryRelationshipRead
from app.services.graph import KnowledgeGraphService
from app.services.impact_analysis import ImpactAnalysisService

router = APIRouter(prefix="/graph", tags=["graph"])

_memories = MemoryRepository()
_graph_service = KnowledgeGraphService()
_impact_service = ImpactAnalysisService()


@router.get(
    "",
    response_model=KnowledgeGraphResponse,
    responses={401: {"model": ErrorResponse}},
)
def get_knowledge_graph(
    auth: AuthDep,
    session: DbSession,
    context: str | None = None,
    relationship_type: Annotated[list[RelationshipType] | None, Query()] = None,
    status: Annotated[list[MemoryStatus] | None, Query()] = None,
    valid_at: datetime | None = None,
    known_at: datetime | None = None,
    include_entities: bool = True,
    include_versions: bool = True,
    include_sources: bool = True,
    include_contexts: bool = True,
) -> KnowledgeGraphResponse:
    """Return a React Flow-compatible knowledge graph with optional filters."""
    return _graph_service.get_graph(
        session,
        workspace_id=auth.workspace_id,
        context=context,
        relationship_types=relationship_type,
        statuses=[s.value for s in status] if status else None,
        valid_at=valid_at,
        known_at=known_at,
        include_entities=include_entities,
        include_versions=include_versions,
        include_sources=include_sources,
        include_contexts=include_contexts,
    )


@router.get(
    "/neighbors/{memory_id}",
    response_model=GraphNeighborsResponse,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def get_graph_neighbors(
    memory_id: uuid.UUID,
    auth: AuthDep,
    session: DbSession,
    depth: int = Query(default=1, ge=1, le=6),
    direction: Literal["both", "incoming", "outgoing"] = "both",
    relationship_type: Annotated[list[RelationshipType] | None, Query()] = None,
    include_entities: bool = True,
    include_versions: bool = False,
    include_sources: bool = True,
    include_contexts: bool = False,
) -> GraphNeighborsResponse:
    """Traverse neighboring memories up to ``depth`` hops using NetworkX."""
    return _graph_service.get_neighbors(
        session,
        workspace_id=auth.workspace_id,
        memory_id=memory_id,
        depth=depth,
        direction=direction,
        relationship_types=relationship_type,
        include_entities=include_entities,
        include_versions=include_versions,
        include_sources=include_sources,
        include_contexts=include_contexts,
    )


@router.post(
    "/relationships",
    response_model=MemoryRelationshipRead,
    status_code=http_status.HTTP_201_CREATED,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
def create_graph_relationship(
    payload: GraphRelationshipCreate,
    auth: AuthDep,
    session: DbSession,
) -> MemoryRelationshipRead:
    """Create a validated, workspace-isolated relationship between two memories."""
    rel = _memories.create_relationship(
        session, workspace_id=auth.workspace_id, payload=payload
    )
    return MemoryRelationshipRead.model_validate(rel)


@router.get(
    "/relationships/{relationship_id}",
    response_model=MemoryRelationshipRead,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def get_graph_relationship(
    relationship_id: uuid.UUID,
    auth: AuthDep,
    session: DbSession,
) -> MemoryRelationshipRead:
    """Retrieve a single workspace-scoped relationship by ID."""
    rel = _memories.get_relationship(
        session, workspace_id=auth.workspace_id, relationship_id=relationship_id
    )
    return MemoryRelationshipRead.model_validate(rel)


@router.delete(
    "/relationships/{relationship_id}",
    status_code=http_status.HTTP_204_NO_CONTENT,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def delete_graph_relationship(
    relationship_id: uuid.UUID,
    auth: AuthDep,
    session: DbSession,
) -> Response:
    """Delete a workspace-scoped memory relationship."""
    _memories.delete_relationship(
        session, workspace_id=auth.workspace_id, relationship_id=relationship_id
    )
    return Response(status_code=http_status.HTTP_204_NO_CONTENT)


@router.get(
    "/impact/{memory_id}",
    response_model=ImpactAnalysisResponse,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def analyze_memory_impact(
    memory_id: uuid.UUID,
    auth: AuthDep,
    session: DbSession,
    trigger_action: str = Query(default="SIMULATED"),
    max_depth: int = Query(default=10, ge=1, le=20),
) -> ImpactAnalysisResponse:
    """Analyze direct and indirect dependency impacts for a memory."""
    return _impact_service.analyze_impact(
        session,
        workspace_id=auth.workspace_id,
        memory_id=memory_id,
        trigger_action=trigger_action,
        max_depth=max_depth,
    )


@router.get(
    "/impacts",
    response_model=ImpactEventListResponse,
    responses={401: {"model": ErrorResponse}},
)
def list_impact_events(
    auth: AuthDep,
    session: DbSession,
    trigger_memory_id: uuid.UUID | None = None,
    affected_memory_id: uuid.UUID | None = None,
    priority: ImpactPriority | None = None,
    status: ImpactStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ImpactEventListResponse:
    """List auditable dependency impact events within the workspace."""
    items, total = _impact_service.list_impact_events(
        session,
        workspace_id=auth.workspace_id,
        trigger_memory_id=trigger_memory_id,
        affected_memory_id=affected_memory_id,
        priority=priority,
        status=status,
        limit=limit,
        offset=offset,
    )
    return ImpactEventListResponse(
        items=[ImpactEventRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
