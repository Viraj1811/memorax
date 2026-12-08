"""Workspace and API key schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models.api_key import ApiKeyRole

DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Slug = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", min_length=3, max_length=48),
]


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: DisplayName
    slug: Slug | None = None


class WorkspaceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    owner_id: str | None = None
    name: str
    slug: str
    created_at: datetime
    updated_at: datetime | None = None


class ApiKeyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: DisplayName
    role: ApiKeyRole = ApiKeyRole.AGENT


class ApiKeyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    role: ApiKeyRole
    key_prefix: str
    created_at: datetime
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None


class ApiKeyCreated(ApiKeyRead):
    """Returned once at creation. ``secret`` is never retrievable afterwards."""

    secret: str


class WorkspaceBootstrapResponse(BaseModel):
    workspace: WorkspaceRead
    api_key: ApiKeyCreated


class AuthSessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]


class AuthSessionRead(BaseModel):
    workspace: WorkspaceRead
    key_prefix: str
    key_role: ApiKeyRole
    expires_at: datetime | None = None
    csrf_token: str | None = None
