"""API key authentication."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.security import hash_api_key
from app.db.base import utcnow
from app.models.api_key import ApiKey, ApiKeyRole

logger = logging.getLogger(__name__)

_LAST_USED_RESOLUTION = timedelta(seconds=60)


@dataclass(frozen=True)
class AuthContext:
    """The authenticated caller. All data access must be scoped by ``workspace_id``."""

    workspace_id: uuid.UUID
    api_key_id: uuid.UUID
    role: ApiKeyRole


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def authenticate_api_key(session: Session, plaintext: str, pepper: str) -> AuthContext | None:
    """Return the caller for a valid, non-revoked key, otherwise ``None``."""
    digest = hash_api_key(plaintext, pepper)
    key = session.execute(
        select(ApiKey).where(ApiKey.key_hash == digest, ApiKey.revoked_at.is_(None))
    ).scalar_one_or_none()
    if key is None:
        return None

    context = AuthContext(
        workspace_id=key.workspace_id, api_key_id=key.id, role=ApiKeyRole(key.role)
    )

    # Record usage at most once per minute to avoid a write on every request.
    now = utcnow()
    last_used = _as_utc(key.last_used_at)
    if last_used is None or now - last_used > _LAST_USED_RESOLUTION:
        try:
            key.last_used_at = now
            session.commit()
        except SQLAlchemyError:
            session.rollback()
            logger.warning("api_key_last_used_update_failed")
    return context
