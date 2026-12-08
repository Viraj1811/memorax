"""Workspace-scoped repositories for conflicts and resolution audit events."""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.base import utcnow
from app.models.conflict import (
    Conflict,
    ConflictSeverity,
    ConflictStatus,
    ResolutionAction,
    ResolutionActorType,
    ResolutionEvent,
)
from app.models.memory import Memory
from app.repositories.base import atomic_write
from app.schemas.memory import ConflictCreate


class ConflictRepository:
    """Data access for contradictory facts and resolution audit events."""

    def create_conflict(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        payload: ConflictCreate,
        commit: bool = True,
    ) -> Conflict:
        """Create a conflict record after verifying workspace ownership of referenced memories."""
        existing = session.execute(
            select(Memory.id).where(
                Memory.id == payload.existing_memory_id,
                Memory.workspace_id == workspace_id,
            )
        ).scalar_one_or_none()
        if existing is None:
            raise NotFoundError("Existing memory not found.")

        if payload.incoming_memory_id is not None:
            incoming = session.execute(
                select(Memory.id).where(
                    Memory.id == payload.incoming_memory_id,
                    Memory.workspace_id == workspace_id,
                )
            ).scalar_one_or_none()
            if incoming is None:
                raise NotFoundError("Incoming memory not found.")

        conflict = Conflict(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            existing_memory_id=payload.existing_memory_id,
            existing_version_id=payload.existing_version_id,
            incoming_memory_id=payload.incoming_memory_id,
            incoming_source_id=payload.incoming_source_id,
            incoming_statement=payload.incoming_statement,
            incoming_value=payload.incoming_value,
            conflict_type=payload.conflict_type.value,
            severity=payload.severity.value,
            status=payload.status.value,
            reason=payload.reason,
            similarity_score=payload.similarity_score,
            proposed_action=payload.proposed_action.value if payload.proposed_action else None,
            detected_at=utcnow(),
        )
        with atomic_write(session, commit=commit):
            session.add(conflict)
            session.flush()
        return conflict

    def get_conflict(
        self, session: Session, *, workspace_id: uuid.UUID, conflict_id: uuid.UUID
    ) -> Conflict:
        conflict = session.execute(
            select(Conflict).where(
                Conflict.id == conflict_id,
                Conflict.workspace_id == workspace_id,
            )
        ).scalar_one_or_none()
        if conflict is None:
            raise NotFoundError("Conflict not found.")
        return conflict

    def list_conflicts(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        status: ConflictStatus | None = None,
        severity: ConflictSeverity | None = None,
        memory_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Conflict], int]:
        conditions = [Conflict.workspace_id == workspace_id]
        if status is not None:
            conditions.append(Conflict.status == status.value)
        if severity is not None:
            conditions.append(Conflict.severity == severity.value)
        if memory_id is not None:
            conditions.append(
                or_(
                    Conflict.existing_memory_id == memory_id,
                    Conflict.incoming_memory_id == memory_id,
                )
            )

        total = session.execute(
            select(func.count()).select_from(Conflict).where(*conditions)
        ).scalar_one()
        items = list(
            session.execute(
                select(Conflict)
                .where(*conditions)
                .order_by(Conflict.detected_at.desc(), Conflict.id)
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return items, int(total)

    def record_resolution_event(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        action: ResolutionAction,
        actor_type: ResolutionActorType,
        explanation: str,
        memory_id: uuid.UUID | None = None,
        memory_version_id: uuid.UUID | None = None,
        conflict_id: uuid.UUID | None = None,
        source_id: uuid.UUID | None = None,
        actor_id: str | None = None,
        proposed_action: str | None = None,
        validator_verdict: str | None = None,
        detected_conflict_type: str | None = None,
        incoming_fact: dict[str, object] | None = None,
        existing_memory_ids: list[str] | None = None,
        affected_memory_ids: list[str] | None = None,
        supporting_evidence: list[dict[str, object]] | None = None,
        conflicting_evidence: list[dict[str, object]] | None = None,
        applicable_rules: list[str] | None = None,
        confidence_breakdown: dict[str, object] | None = None,
        input_payload: dict[str, object] | None = None,
        decision_metadata: dict[str, object] | None = None,
        confidence_before: float | None = None,
        confidence_after: float | None = None,
        commit: bool = True,
    ) -> ResolutionEvent:
        event = ResolutionEvent(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            memory_id=memory_id,
            memory_version_id=memory_version_id,
            conflict_id=conflict_id,
            source_id=source_id,
            action=action.value,
            actor_type=actor_type.value,
            actor_id=actor_id,
            proposed_action=proposed_action,
            validator_verdict=validator_verdict,
            detected_conflict_type=detected_conflict_type,
            explanation=explanation,
            incoming_fact=dict(incoming_fact or {}),
            existing_memory_ids=list(existing_memory_ids or []),
            affected_memory_ids=list(affected_memory_ids or []),
            supporting_evidence=list(supporting_evidence or []),
            conflicting_evidence=list(conflicting_evidence or []),
            applicable_rules=list(applicable_rules or []),
            confidence_breakdown=dict(confidence_breakdown or {}),
            input_payload=dict(input_payload or {}),
            decision_metadata=dict(decision_metadata or {}),
            confidence_before=confidence_before,
            confidence_after=confidence_after,
            created_at=utcnow(),
        )
        with atomic_write(session, commit=commit):
            session.add(event)
            session.flush()
        return event

    def list_resolution_events(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID | None = None,
        conflict_id: uuid.UUID | None = None,
        action: ResolutionAction | None = None,
        conflict_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ResolutionEvent]:
        stmt = select(ResolutionEvent).where(ResolutionEvent.workspace_id == workspace_id)
        if memory_id is not None:
            stmt = stmt.where(ResolutionEvent.memory_id == memory_id)
        if conflict_id is not None:
            stmt = stmt.where(ResolutionEvent.conflict_id == conflict_id)
        if action is not None:
            stmt = stmt.where(ResolutionEvent.action == action.value)
        if conflict_type is not None:
            stmt = stmt.where(ResolutionEvent.detected_conflict_type == conflict_type)
        stmt = (
            stmt.order_by(ResolutionEvent.created_at.asc(), ResolutionEvent.id)
            .limit(limit)
            .offset(offset)
        )
        return list(session.execute(stmt).scalars().all())

    def list_resolution_events_paginated(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID | None = None,
        conflict_id: uuid.UUID | None = None,
        action: ResolutionAction | None = None,
        conflict_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ResolutionEvent], int]:
        conditions = [ResolutionEvent.workspace_id == workspace_id]
        if memory_id is not None:
            conditions.append(ResolutionEvent.memory_id == memory_id)
        if conflict_id is not None:
            conditions.append(ResolutionEvent.conflict_id == conflict_id)
        if action is not None:
            conditions.append(ResolutionEvent.action == action.value)
        if conflict_type is not None:
            conditions.append(ResolutionEvent.detected_conflict_type == conflict_type)

        total = session.execute(
            select(func.count()).select_from(ResolutionEvent).where(*conditions)
        ).scalar_one()
        items = list(
            session.execute(
                select(ResolutionEvent)
                .where(*conditions)
                .order_by(ResolutionEvent.created_at.desc(), ResolutionEvent.id)
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return items, int(total)
