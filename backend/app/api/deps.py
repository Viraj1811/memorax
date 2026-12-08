"""Shared FastAPI dependencies: settings, database session, Bearer & cookie/CSRF authentication."""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import (
    API_KEY_PREFIX,
    SESSION_COOKIE_NAME,
    verify_session_token,
)
from app.db.session import get_db
from app.models.api_key import ApiKey, ApiKeyRole
from app.services.auth import AuthContext, authenticate_api_key
from app.services.embeddings import EmbeddingProvider
from app.services.llm.base import LLMProvider

_MAX_KEY_LENGTH = 256
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

bearer_scheme = HTTPBearer(
    auto_error=False, description="Workspace API key: `Authorization: Bearer mx_...`"
)


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_llm_provider(request: Request) -> LLMProvider:
    provider: LLMProvider = request.app.state.llm_provider
    return provider


def get_embedding_provider(request: Request) -> EmbeddingProvider:
    provider: EmbeddingProvider = request.app.state.embedding_provider
    return provider


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
DbSession = Annotated[Session, Depends(get_db)]
LLMProviderDep = Annotated[LLMProvider, Depends(get_llm_provider)]
EmbeddingProviderDep = Annotated[EmbeddingProvider, Depends(get_embedding_provider)]


def get_auth_context(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: DbSession,
    settings: SettingsDep,
) -> AuthContext:
    # 1. Explicit Bearer token auth (used by external AI agents, CLI tools, and API clients).
    if credentials is not None and credentials.credentials:
        token = credentials.credentials
        if not token.startswith(API_KEY_PREFIX) or len(token) > _MAX_KEY_LENGTH:
            raise UnauthorizedError("Invalid API key.")
        context = authenticate_api_key(session, token, settings.secret_key)
        if context is None:
            raise UnauthorizedError("Invalid or revoked API key.")
        return context

    # 2. Browser HttpOnly cookie session auth with CSRF verification on state-changing requests.
    session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if session_cookie:
        claims = verify_session_token(session_cookie, settings.secret_key)
        if claims is None:
            raise UnauthorizedError("Session expired or invalid. Please reconnect your workspace.")

        if request.method.upper() in _UNSAFE_METHODS:
            origin = request.headers.get("origin")
            if origin is not None and origin.rstrip("/") not in settings.cors_origin_list:
                raise ForbiddenError("Cross-origin cookie request blocked by origin policy.")
            csrf_header = request.headers.get("x-csrf-token", "")
            if not csrf_header or not hmac.compare_digest(csrf_header, claims.csrf_token):
                raise ForbiddenError("Invalid or missing CSRF token.", code="csrf_failed")

        key_row = session.execute(
            select(ApiKey).where(
                ApiKey.id == claims.api_key_id,
                ApiKey.workspace_id == claims.workspace_id,
                ApiKey.revoked_at.is_(None),
            )
        ).scalar_one_or_none()
        if key_row is None:
            raise UnauthorizedError("Workspace session key has been revoked.")

        return AuthContext(
            workspace_id=key_row.workspace_id,
            api_key_id=key_row.id,
            role=ApiKeyRole(key_row.role),
        )

    raise UnauthorizedError(
        "Missing authentication. Send 'Authorization: Bearer <key>' or establish a browser session."
    )


AuthDep = Annotated[AuthContext, Depends(get_auth_context)]


def require_admin(context: AuthDep) -> AuthContext:
    if context.role != ApiKeyRole.ADMIN:
        raise ForbiddenError("This operation requires an admin API key.")
    return context


AdminDep = Annotated[AuthContext, Depends(require_admin)]
