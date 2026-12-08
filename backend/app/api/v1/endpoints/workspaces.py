"""Workspace creation (bootstrap) and workspace-scoped API key management."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Response, status

from app.api.deps import AdminDep, AuthDep, DbSession, SettingsDep
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import verify_bootstrap_token
from app.models.api_key import ApiKey
from app.schemas.common import ErrorResponse
from app.schemas.workspace import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyRead,
    WorkspaceBootstrapResponse,
    WorkspaceCreate,
    WorkspaceRead,
)
from app.services import workspaces as workspace_service

router = APIRouter(prefix="/workspaces", tags=["workspaces"])

_AUTH_ERRORS: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse, "description": "Missing or invalid API key"},
    403: {"model": ErrorResponse, "description": "Insufficient role"},
}


def _created_schema(key: ApiKey, secret: str) -> ApiKeyCreated:
    return ApiKeyCreated(
        id=key.id,
        name=key.name,
        role=key.role,  # type: ignore[arg-type]  # validated into ApiKeyRole by pydantic
        key_prefix=key.key_prefix,
        created_at=key.created_at,
        last_used_at=key.last_used_at,
        revoked_at=key.revoked_at,
        secret=secret,
    )


@router.post(
    "",
    response_model=WorkspaceBootstrapResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a workspace and its first admin API key",
    responses={
        401: {"model": ErrorResponse, "description": "Invalid bootstrap token"},
        403: {"model": ErrorResponse, "description": "Workspace creation is disabled"},
        409: {"model": ErrorResponse, "description": "Slug already in use"},
    },
)
def create_workspace(
    payload: WorkspaceCreate,
    session: DbSession,
    settings: SettingsDep,
    x_bootstrap_token: Annotated[
        str | None, Header(description="Server bootstrap secret (ADMIN_BOOTSTRAP_TOKEN)")
    ] = None,
) -> WorkspaceBootstrapResponse:
    if settings.admin_bootstrap_token is None:
        raise ForbiddenError(
            "Workspace creation is disabled. Set ADMIN_BOOTSTRAP_TOKEN to enable it.",
            code="bootstrap_disabled",
        )
    if not verify_bootstrap_token(x_bootstrap_token, settings.admin_bootstrap_token):
        raise UnauthorizedError("Invalid bootstrap token.", code="invalid_bootstrap_token")

    created = workspace_service.create_workspace(
        session, name=payload.name, slug=payload.slug, pepper=settings.secret_key
    )
    return WorkspaceBootstrapResponse(
        workspace=WorkspaceRead.model_validate(created.workspace),
        api_key=_created_schema(created.api_key, created.secret),
    )


@router.get(
    "/current",
    response_model=WorkspaceRead,
    summary="Get the workspace of the calling API key",
    responses={401: _AUTH_ERRORS[401]},
)
def get_current_workspace(context: AuthDep, session: DbSession) -> WorkspaceRead:
    workspace = workspace_service.get_workspace(session, context.workspace_id)
    return WorkspaceRead.model_validate(workspace)


@router.get(
    "/current/api-keys",
    response_model=list[ApiKeyRead],
    summary="List API keys of the current workspace",
    responses=_AUTH_ERRORS,
)
def list_api_keys(context: AdminDep, session: DbSession) -> list[ApiKeyRead]:
    keys = workspace_service.list_api_keys(session, context.workspace_id)
    return [ApiKeyRead.model_validate(key) for key in keys]


@router.post(
    "/current/api-keys",
    response_model=ApiKeyCreated,
    status_code=status.HTTP_201_CREATED,
    summary="Create an API key in the current workspace",
    responses=_AUTH_ERRORS,
)
def create_api_key(
    payload: ApiKeyCreate, context: AdminDep, session: DbSession, settings: SettingsDep
) -> ApiKeyCreated:
    key, secret = workspace_service.create_api_key(
        session,
        workspace_id=context.workspace_id,
        name=payload.name,
        role=payload.role,
        pepper=settings.secret_key,
    )
    return _created_schema(key, secret)


@router.delete(
    "/current/api-keys/{key_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke an API key",
    responses={
        **_AUTH_ERRORS,
        404: {"model": ErrorResponse, "description": "Key not found in this workspace"},
        409: {"model": ErrorResponse, "description": "Cannot revoke the last admin key"},
    },
)
def revoke_api_key(key_id: uuid.UUID, context: AdminDep, session: DbSession) -> Response:
    workspace_service.revoke_api_key(session, workspace_id=context.workspace_id, key_id=key_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
