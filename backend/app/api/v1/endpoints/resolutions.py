"""Workspace-scoped audit log endpoints for resolution events."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import AuthDep, DbSession
from app.models.conflict import ResolutionAction
from app.repositories.conflicts import ConflictRepository
from app.schemas.common import ErrorResponse
from app.schemas.memory import ResolutionEventRead, ResolutionListResponse

router = APIRouter(prefix="/resolutions", tags=["resolutions"])
_repo = ConflictRepository()

_AUTH_ERRORS: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse, "description": "Missing or invalid API key"},
}


@router.get(
    "",
    response_model=ResolutionListResponse,
    summary="List auditable resolution events for the current workspace",
    responses=_AUTH_ERRORS,
)
def list_resolutions(
    context: AuthDep,
    session: DbSession,
    memory_id: Annotated[uuid.UUID | None, Query()] = None,
    conflict_id: Annotated[uuid.UUID | None, Query()] = None,
    action: Annotated[ResolutionAction | None, Query()] = None,
    conflict_type: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ResolutionListResponse:
    items, total = _repo.list_resolution_events_paginated(
        session,
        workspace_id=context.workspace_id,
        memory_id=memory_id,
        conflict_id=conflict_id,
        action=action,
        conflict_type=conflict_type,
        limit=limit,
        offset=offset,
    )
    return ResolutionListResponse(
        items=[ResolutionEventRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
