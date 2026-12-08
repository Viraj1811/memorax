"""Workspace and API key management. Every query here is scoped to a workspace."""

from __future__ import annotations

import re
import secrets
import unicodedata
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.security import generate_api_key, hash_api_key
from app.db.base import utcnow
from app.models.api_key import ApiKey, ApiKeyRole
from app.models.workspace import Workspace

_MAX_SLUG = 48


@dataclass(frozen=True)
class CreatedWorkspace:
    workspace: Workspace
    api_key: ApiKey
    secret: str


def slugify(name: str) -> str:
    """Derive a URL-safe slug (3-48 chars) from a display name."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:_MAX_SLUG].strip("-")
    if not slug:
        return "workspace"
    if len(slug) < 3:
        return f"{slug}-workspace"
    return slug


def _slug_exists(session: Session, slug: str) -> bool:
    return session.execute(select(Workspace.id).where(Workspace.slug == slug)).first() is not None


def _unique_slug(session: Session, base: str) -> str:
    if not _slug_exists(session, base):
        return base
    for _ in range(5):
        candidate = f"{base[: _MAX_SLUG - 7]}-{secrets.token_hex(3)}"
        if not _slug_exists(session, candidate):
            return candidate
    raise ConflictError("Could not allocate a unique workspace slug; please provide one.")


def _build_key(
    workspace_id: uuid.UUID, name: str, role: ApiKeyRole, pepper: str
) -> tuple[ApiKey, str]:
    plaintext, prefix = generate_api_key()
    key = ApiKey(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        name=name,
        role=role.value,
        key_prefix=prefix,
        key_hash=hash_api_key(plaintext, pepper),
    )
    return key, plaintext


def create_workspace(
    session: Session, *, name: str, slug: str | None, pepper: str
) -> CreatedWorkspace:
    """Create a workspace together with its first admin API key."""
    if slug is not None:
        if _slug_exists(session, slug):
            raise ConflictError("A workspace with this slug already exists.", code="slug_taken")
        final_slug = slug
    else:
        final_slug = _unique_slug(session, slugify(name))

    workspace = Workspace(id=uuid.uuid4(), name=name, slug=final_slug)
    key, secret = _build_key(workspace.id, "Initial admin key", ApiKeyRole.ADMIN, pepper)
    session.add(workspace)
    session.add(key)
    try:
        session.commit()
    except IntegrityError as exc:  # lost a race on the unique slug
        session.rollback()
        raise ConflictError(
            "A workspace with this slug already exists.", code="slug_taken"
        ) from exc
    return CreatedWorkspace(workspace=workspace, api_key=key, secret=secret)


def get_workspace(session: Session, workspace_id: uuid.UUID) -> Workspace:
    workspace = session.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFoundError("Workspace not found.")
    return workspace


def list_api_keys(session: Session, workspace_id: uuid.UUID) -> list[ApiKey]:
    stmt = (
        select(ApiKey)
        .where(ApiKey.workspace_id == workspace_id)
        .order_by(ApiKey.created_at.desc(), ApiKey.id)
    )
    return list(session.execute(stmt).scalars().all())


def create_api_key(
    session: Session, *, workspace_id: uuid.UUID, name: str, role: ApiKeyRole, pepper: str
) -> tuple[ApiKey, str]:
    key, secret = _build_key(workspace_id, name, role, pepper)
    session.add(key)
    session.commit()
    return key, secret


def revoke_api_key(session: Session, *, workspace_id: uuid.UUID, key_id: uuid.UUID) -> None:
    """Revoke a key. Keys from other workspaces are reported as not found."""
    key = session.execute(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.workspace_id == workspace_id)
    ).scalar_one_or_none()
    if key is None:
        raise NotFoundError("API key not found.")
    if key.revoked_at is not None:
        return  # idempotent

    if key.role == ApiKeyRole.ADMIN.value:
        other_admins = session.execute(
            select(func.count())
            .select_from(ApiKey)
            .where(
                ApiKey.workspace_id == workspace_id,
                ApiKey.role == ApiKeyRole.ADMIN.value,
                ApiKey.revoked_at.is_(None),
                ApiKey.id != key_id,
            )
        ).scalar_one()
        if other_admins == 0:
            raise ConflictError(
                "Cannot revoke the last active admin key. Create another admin key first.",
                code="last_admin_key",
            )

    key.revoked_at = utcnow()
    session.commit()
