"""Workspace-scoped conflict listing, dry-run analysis, and authorized manual review."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import AdminDep, AuthDep, DbSession, EmbeddingProviderDep, LLMProviderDep
from app.models.conflict import ConflictSeverity, ConflictStatus
from app.repositories.conflicts import ConflictRepository
from app.schemas.common import ErrorResponse
from app.schemas.memory import ConflictListResponse, ConflictRead
from app.schemas.resolution import (
    ConflictAnalyzeRequest,
    ConflictAnalyzeResponse,
    ConflictResolveRequest,
    ConflictResolveResponse,
)
from app.services.conflict_engine import ConflictResolutionEngine

router = APIRouter(prefix="/conflicts", tags=["conflicts"])
_repo = ConflictRepository()
_engine = ConflictResolutionEngine(conflict_repo=_repo)

_AUTH_ERRORS: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse, "description": "Missing or invalid API key"},
}


@router.post(
    "/analyze",
    response_model=ConflictAnalyzeResponse,
    summary="Analyze potential conflicts without mutating stored memories",
    responses={
        **_AUTH_ERRORS,
        503: {"model": ErrorResponse, "description": "Provider unavailable"},
    },
)
def analyze_conflicts(
    payload: ConflictAnalyzeRequest,
    context: AuthDep,
    session: DbSession,
    llm_provider: LLMProviderDep,
    embedding_provider: EmbeddingProviderDep,
) -> ConflictAnalyzeResponse:
    return _engine.analyze(
        session,
        workspace_id=context.workspace_id,
        payload=payload,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
    )


@router.get(
    "",
    response_model=ConflictListResponse,
    summary="List contradictory memory conflicts in the current workspace",
    responses=_AUTH_ERRORS,
)
def list_conflicts(
    context: AuthDep,
    session: DbSession,
    conflict_status: Annotated[ConflictStatus | None, Query(alias="status")] = None,
    severity: Annotated[ConflictSeverity | None, Query()] = None,
    memory_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConflictListResponse:
    items, total = _repo.list_conflicts(
        session,
        workspace_id=context.workspace_id,
        status=conflict_status,
        severity=severity,
        memory_id=memory_id,
        limit=limit,
        offset=offset,
    )
    return ConflictListResponse(
        items=[ConflictRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{conflict_id}",
    response_model=ConflictRead,
    summary="Get a single conflict record",
    responses={**_AUTH_ERRORS, 404: {"model": ErrorResponse, "description": "Conflict not found"}},
)
def get_conflict(
    conflict_id: uuid.UUID,
    context: AuthDep,
    session: DbSession,
) -> ConflictRead:
    conflict = _repo.get_conflict(
        session, workspace_id=context.workspace_id, conflict_id=conflict_id
    )
    return ConflictRead.model_validate(conflict)


@router.post(
    "/{conflict_id}/resolve",
    response_model=ConflictResolveResponse,
    summary="Manually resolve a flagged conflict (requires admin API key)",
    responses={
        **_AUTH_ERRORS,
        403: {"model": ErrorResponse, "description": "Admin API key required"},
        404: {"model": ErrorResponse, "description": "Conflict not found"},
        409: {"model": ErrorResponse, "description": "Conflict already resolved"},
    },
)
def resolve_conflict(
    conflict_id: uuid.UUID,
    payload: ConflictResolveRequest,
    context: AdminDep,
    session: DbSession,
    embedding_provider: EmbeddingProviderDep,
) -> ConflictResolveResponse:
    return _engine.resolve_conflict(
        session,
        workspace_id=context.workspace_id,
        conflict_id=conflict_id,
        payload=payload,
        embedding_provider=embedding_provider,
        actor_id=str(context.api_key_id),
    )
