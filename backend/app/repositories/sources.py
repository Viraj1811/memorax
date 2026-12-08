"""Workspace-scoped repository for provenance sources."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.source import Source
from app.repositories.base import as_utc, atomic_write, text_sha256
from app.schemas.memory import SourceInput


class SourceRepository:
    """Data access for provenance ``sources`` scoped by ``workspace_id``."""

    def get_or_create(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        payload: SourceInput,
        commit: bool = True,
    ) -> Source:
        """Return an existing matching source or insert a new one idempotently."""
        content_hash = text_sha256(payload.original_evidence)
        existing = self._find_by_dedup_key(
            session,
            workspace_id=workspace_id,
            source_type=payload.source_type,
            source_identifier=payload.source_identifier,
            content_hash=content_hash,
        )
        if existing is not None:
            return existing

        source = Source(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            source_type=payload.source_type,
            source_identifier=payload.source_identifier,
            title=payload.title,
            original_evidence=payload.original_evidence,
            source_timestamp=as_utc(payload.source_timestamp),
            configured_reliability=payload.configured_reliability,
            content_hash=content_hash,
            metadata_json=dict(payload.metadata_json),
        )
        try:
            with atomic_write(session, commit=commit):
                session.add(source)
                session.flush()
            return source
        except IntegrityError:
            winner = self._find_by_dedup_key(
                session,
                workspace_id=workspace_id,
                source_type=payload.source_type,
                source_identifier=payload.source_identifier,
                content_hash=content_hash,
            )
            if winner is not None:
                return winner
            raise

    def get(self, session: Session, *, workspace_id: uuid.UUID, source_id: uuid.UUID) -> Source:
        """Fetch a source within the workspace or raise ``NotFoundError``."""
        source = session.execute(
            select(Source).where(Source.id == source_id, Source.workspace_id == workspace_id)
        ).scalar_one_or_none()
        if source is None:
            raise NotFoundError("Source not found.")
        return source

    def list(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        source_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Source]:
        stmt = select(Source).where(Source.workspace_id == workspace_id)
        if source_type is not None:
            stmt = stmt.where(Source.source_type == source_type)
        stmt = stmt.order_by(Source.source_timestamp.desc(), Source.id).limit(limit).offset(offset)
        return list(session.execute(stmt).scalars().all())

    def _find_by_dedup_key(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        source_type: str,
        source_identifier: str,
        content_hash: str,
    ) -> Source | None:
        return session.execute(
            select(Source).where(
                Source.workspace_id == workspace_id,
                Source.source_type == source_type,
                Source.source_identifier == source_identifier,
                Source.content_hash == content_hash,
            )
        ).scalar_one_or_none()
