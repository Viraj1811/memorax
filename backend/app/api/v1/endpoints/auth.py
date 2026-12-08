"""Server-managed HttpOnly browser session & CSRF endpoints."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request, Response, status
from sqlalchemy import select

from app.api.deps import AuthDep, DbSession, SettingsDep
from app.core.config import Environment
from app.core.errors import NotFoundError, UnauthorizedError
from app.core.security import (
    API_KEY_PREFIX,
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    create_session_token,
    generate_csrf_token,
    verify_session_token,
)
from app.models.api_key import ApiKey
from app.models.workspace import Workspace
from app.schemas.common import ErrorResponse
from app.schemas.workspace import AuthSessionCreate, AuthSessionRead, WorkspaceRead
from app.services.auth import authenticate_api_key

router = APIRouter(prefix="/auth", tags=["auth"])


def _cookie_policy(settings: SettingsDep) -> tuple[bool, str]:
    is_prod = settings.app_env == Environment.PRODUCTION
    samesite = "none" if is_prod else "lax"
    return is_prod, samesite


@router.post(
    "/session",
    response_model=AuthSessionRead,
    status_code=status.HTTP_200_OK,
    summary="Exchange a workspace API key for a server-signed HttpOnly session cookie",
    responses={401: {"model": ErrorResponse, "description": "Invalid or revoked API key"}},
)
def create_browser_session(
    payload: AuthSessionCreate,
    response: Response,
    session: DbSession,
    settings: SettingsDep,
) -> AuthSessionRead:
    plaintext = payload.api_key
    if not plaintext.startswith(API_KEY_PREFIX):
        raise UnauthorizedError("Invalid API key.")
    auth_ctx = authenticate_api_key(session, plaintext, settings.secret_key)
    if auth_ctx is None:
        raise UnauthorizedError("Invalid or revoked API key.")

    key_row = session.execute(
        select(ApiKey).where(ApiKey.id == auth_ctx.api_key_id)
    ).scalar_one_or_none()
    workspace = session.execute(
        select(Workspace).where(Workspace.id == auth_ctx.workspace_id)
    ).scalar_one_or_none()
    if key_row is None or workspace is None:
        raise NotFoundError("Workspace not found.")

    csrf_token = generate_csrf_token()
    cookie_token, expires_epoch = create_session_token(
        workspace_id=workspace.id,
        api_key_id=key_row.id,
        key_prefix=key_row.key_prefix,
        role=key_row.role,
        csrf_token=csrf_token,
        secret_key=settings.secret_key,
        ttl_seconds=settings.session_ttl_seconds,
    )
    is_prod, samesite = _cookie_policy(settings)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=cookie_token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=is_prod,
        samesite=samesite,
        path="/api/v1",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=settings.session_ttl_seconds,
        httponly=False,
        secure=is_prod,
        samesite=samesite,
        path="/",
    )
    return AuthSessionRead(
        workspace=WorkspaceRead.model_validate(workspace),
        key_prefix=key_row.key_prefix,
        key_role=auth_ctx.role,
        expires_at=datetime.fromtimestamp(expires_epoch, tz=UTC),
        csrf_token=csrf_token,
    )


@router.get(
    "/session",
    response_model=AuthSessionRead,
    summary="Inspect the current authenticated workspace session",
    responses={401: {"model": ErrorResponse, "description": "No active session"}},
)
def get_browser_session(
    request: Request,
    context: AuthDep,
    session: DbSession,
    settings: SettingsDep,
) -> AuthSessionRead:
    key_row = session.execute(
        select(ApiKey).where(ApiKey.id == context.api_key_id)
    ).scalar_one_or_none()
    workspace = session.execute(
        select(Workspace).where(Workspace.id == context.workspace_id)
    ).scalar_one_or_none()
    if key_row is None or workspace is None:
        raise NotFoundError("Workspace not found.")

    expires_at: datetime | None = None
    csrf_token: str | None = None
    raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_cookie:
        claims = verify_session_token(raw_cookie, settings.secret_key)
        if claims is not None:
            expires_at = datetime.fromtimestamp(claims.expires_at, tz=UTC)
            csrf_token = claims.csrf_token

    return AuthSessionRead(
        workspace=WorkspaceRead.model_validate(workspace),
        key_prefix=key_row.key_prefix,
        key_role=context.role,
        expires_at=expires_at,
        csrf_token=csrf_token,
    )


@router.delete(
    "/session",
    status_code=status.HTTP_200_OK,
    summary="Clear the HttpOnly browser workspace session cookies",
)
def delete_browser_session(
    response: Response,
    settings: SettingsDep,
) -> dict[str, str]:
    is_prod, samesite = _cookie_policy(settings)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/api/v1",
        secure=is_prod,
        samesite=samesite,
    )
    response.delete_cookie(
        key=CSRF_COOKIE_NAME,
        path="/",
        secure=is_prod,
        samesite=samesite,
    )
    return {"status": "signed_out"}
