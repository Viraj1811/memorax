"""Workspace-scoped repository for memories, bitemporal versions, provenance, and graph edges."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.errors import AppError, ConflictError, NotFoundError
from app.db.base import utcnow
from app.models.conflict import ResolutionAction, ResolutionActorType, ResolutionEvent
from app.models.memory import Memory, MemoryStatus, MemoryVersion
from app.models.memory_relationship import MemoryRelationship
from app.models.source import Source
from app.repositories.base import (
    as_utc,
    as_utc_optional,
    atomic_write,
    canonical_json_hash,
    escape_like,
)
from app.repositories.conflicts import ConflictRepository
from app.repositories.sources import SourceRepository
from app.schemas.memory import MemoryCreate, MemoryRelationshipCreate, MemoryUpdate
from app.services.normalization import scope_matches, scope_variants


class MemoryRepository:
    """Data access for workspace-isolated, bitemporal, append-only memories."""

    def __init__(self) -> None:
        self._sources = SourceRepository()
        self._conflicts = ConflictRepository()

    def create_memory(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        payload: MemoryCreate,
        expected_embedding_dim: int,
        actor_type: ResolutionActorType = ResolutionActorType.API_AGENT,
        actor_id: str | None = None,
        commit: bool = True,
        record_audit_event: bool = True,
    ) -> tuple[Memory, bool]:
        """Create a memory, its v1 bitemporal version, provenance source, and audit event.

        Returns ``(memory, created)``. When ``idempotency_key`` matches an existing
        memory with the same canonical payload, returns ``(existing_memory, False)``.
        """
        self._validate_embedding(payload.embedding, expected_embedding_dim)
        payload_hash = self._compute_create_hash(payload)

        if payload.idempotency_key is not None:
            existing = self._find_by_idempotency_key(
                session, workspace_id=workspace_id, idempotency_key=payload.idempotency_key
            )
            if existing is not None:
                if existing.payload_hash != payload_hash:
                    raise ConflictError(
                        "Idempotency key was already used with a different memory payload.",
                        code="idempotency_conflict",
                    )
                return existing, False

        now = utcnow()
        effective_valid_from = as_utc(payload.valid_from or payload.source.source_timestamp)
        effective_valid_to = as_utc_optional(payload.valid_to)
        effective_recorded_at = as_utc(payload.recorded_at or now)

        memory_id = uuid.uuid4()
        version_id = uuid.uuid4()

        try:
            with atomic_write(session, commit=commit):
                source = self._sources.get_or_create(
                    session, workspace_id=workspace_id, payload=payload.source, commit=False
                )
                memory = Memory(
                    id=memory_id,
                    workspace_id=workspace_id,
                    subject=payload.subject,
                    predicate=payload.predicate,
                    structured_value=payload.structured_value,
                    statement=payload.statement,
                    scope=payload.scope,
                    context=dict(payload.context),
                    confidence=payload.confidence,
                    status=payload.status.value,
                    latest_source_id=source.id,
                    current_version_number=1,
                    row_version=1,
                    idempotency_key=payload.idempotency_key,
                    payload_hash=payload_hash,
                    valid_from=effective_valid_from,
                    valid_to=effective_valid_to,
                    recorded_at=effective_recorded_at,
                    embedding=list(payload.embedding) if payload.embedding is not None else None,
                    created_at=now,
                    updated_at=now,
                )
                version = MemoryVersion(
                    id=version_id,
                    workspace_id=workspace_id,
                    memory_id=memory_id,
                    version_number=1,
                    subject=payload.subject,
                    predicate=payload.predicate,
                    structured_value=payload.structured_value,
                    statement=payload.statement,
                    scope=payload.scope,
                    context=dict(payload.context),
                    confidence=payload.confidence,
                    status=payload.status.value,
                    source_id=source.id,
                    valid_from=effective_valid_from,
                    valid_to=effective_valid_to,
                    original_valid_to=effective_valid_to,
                    recorded_at=effective_recorded_at,
                    superseded_at=None,
                    change_reason=payload.change_reason or "initial_ingestion",
                    embedding=list(payload.embedding) if payload.embedding is not None else None,
                )
                session.add(memory)
                session.add(version)
                session.flush()

                if record_audit_event:
                    self._conflicts.record_resolution_event(
                        session,
                        workspace_id=workspace_id,
                        action=ResolutionAction.CREATE,
                        actor_type=actor_type,
                        actor_id=actor_id,
                        memory_id=memory.id,
                        memory_version_id=version.id,
                        source_id=source.id,
                        proposed_action=ResolutionAction.CREATE.value,
                        validator_verdict="ACCEPTED",
                        explanation=(
                            f"Created memory v1 for ({payload.subject}, {payload.predicate})."
                        ),
                        input_payload={
                            "subject": payload.subject,
                            "predicate": payload.predicate,
                            "scope": payload.scope,
                            "idempotency_key": payload.idempotency_key,
                        },
                        decision_metadata={"version_number": 1, "source_id": str(source.id)},
                        confidence_before=None,
                        confidence_after=payload.confidence,
                        commit=False,
                    )
            return memory, True
        except IntegrityError as exc:
            if payload.idempotency_key is not None:
                winner = self._find_by_idempotency_key(
                    session, workspace_id=workspace_id, idempotency_key=payload.idempotency_key
                )
                if winner is not None:
                    if winner.payload_hash != payload_hash:
                        raise ConflictError(
                            "Idempotency key was already used with a different memory payload.",
                            code="idempotency_conflict",
                        ) from exc
                    return winner, False
            raise

    def append_version(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
        payload: MemoryUpdate,
        expected_embedding_dim: int,
        actor_type: ResolutionActorType = ResolutionActorType.API_AGENT,
        actor_id: str | None = None,
        commit: bool = True,
        record_audit_event: bool = True,
    ) -> Memory:
        """Append a new version to an existing memory without mutating or deleting history."""
        self._validate_embedding(payload.embedding, expected_embedding_dim)
        now = utcnow()

        with atomic_write(session, commit=commit):
            memory = session.execute(
                select(Memory)
                .where(Memory.id == memory_id, Memory.workspace_id == workspace_id)
                .with_for_update()
            ).scalar_one_or_none()
            if memory is None:
                raise NotFoundError("Memory not found.")

            if (
                payload.expected_row_version is not None
                and memory.row_version != payload.expected_row_version
            ):
                raise ConflictError(
                    "Memory was modified concurrently; "
                    "reload and retry with the latest row_version.",
                    code="concurrent_modification",
                )

            current_row_version = memory.row_version
            next_version_number = memory.current_version_number + 1
            confidence_before = memory.confidence

            new_subject = payload.subject if payload.subject is not None else memory.subject
            new_predicate = payload.predicate if payload.predicate is not None else memory.predicate
            new_value = (
                payload.structured_value
                if payload.structured_value is not None
                else memory.structured_value
            )
            new_statement = payload.statement if payload.statement is not None else memory.statement
            new_scope = payload.scope if payload.scope is not None else memory.scope
            new_context = (
                dict(payload.context) if payload.context is not None else dict(memory.context)
            )
            new_confidence = (
                payload.confidence if payload.confidence is not None else memory.confidence
            )
            new_status = payload.status.value if payload.status is not None else memory.status

            effective_valid_from = as_utc(payload.valid_from or payload.source.source_timestamp)
            effective_valid_to = as_utc_optional(payload.valid_to)
            effective_recorded_at = as_utc(payload.recorded_at or now)
            if effective_valid_to is not None and effective_valid_to < effective_valid_from:
                raise AppError(
                    "valid_to must be greater than or equal to valid_from.",
                    code="invalid_temporal_order",
                    status_code=422,
                )

            open_versions = list(
                session.execute(
                    select(MemoryVersion)
                    .where(
                        MemoryVersion.memory_id == memory.id,
                        MemoryVersion.workspace_id == workspace_id,
                        MemoryVersion.superseded_at.is_(None),
                    )
                    .order_by(MemoryVersion.version_number.desc())
                )
                .scalars()
                .all()
            )
            for old in open_versions:
                if effective_recorded_at < as_utc(old.recorded_at):
                    raise AppError(
                        "New version recorded_at cannot precede the prior version's recorded_at.",
                        code="invalid_temporal_order",
                        status_code=422,
                    )
                old.superseded_at = effective_recorded_at
                if old.valid_to is None and effective_valid_from >= as_utc(old.valid_from):
                    old.valid_to = effective_valid_from
                if old.status == MemoryStatus.ACTIVE.value:
                    old.status = MemoryStatus.HISTORICAL.value

            source = self._sources.get_or_create(
                session, workspace_id=workspace_id, payload=payload.source, commit=False
            )

            new_version = MemoryVersion(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                memory_id=memory.id,
                version_number=next_version_number,
                subject=new_subject,
                predicate=new_predicate,
                structured_value=new_value,
                statement=new_statement,
                scope=new_scope,
                context=new_context,
                confidence=new_confidence,
                status=new_status,
                source_id=source.id,
                valid_from=effective_valid_from,
                valid_to=effective_valid_to,
                original_valid_to=effective_valid_to,
                recorded_at=effective_recorded_at,
                superseded_at=None,
                change_reason=payload.change_reason,
                embedding=(
                    list(payload.embedding) if payload.embedding is not None else memory.embedding
                ),
            )
            session.add(new_version)

            update_values: dict[str, object] = {
                "subject": new_subject,
                "predicate": new_predicate,
                "structured_value": new_value,
                "statement": new_statement,
                "scope": new_scope,
                "context": new_context,
                "confidence": new_confidence,
                "status": new_status,
                "latest_source_id": source.id,
                "current_version_number": next_version_number,
                "row_version": current_row_version + 1,
                "valid_from": effective_valid_from,
                "valid_to": effective_valid_to,
                "recorded_at": effective_recorded_at,
                "updated_at": now,
            }
            if payload.embedding is not None:
                update_values["embedding"] = list(payload.embedding)

            result = session.execute(
                update(Memory)
                .where(
                    Memory.id == memory.id,
                    Memory.workspace_id == workspace_id,
                    Memory.row_version == current_row_version,
                )
                .values(**update_values)
            )
            if result.rowcount != 1:
                raise ConflictError(
                    "Memory was modified concurrently; reload and retry.",
                    code="concurrent_modification",
                )

            session.flush()
            if record_audit_event:
                self._conflicts.record_resolution_event(
                    session,
                    workspace_id=workspace_id,
                    action=payload.action,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    memory_id=memory.id,
                    memory_version_id=new_version.id,
                    source_id=source.id,
                    proposed_action=payload.action.value,
                    validator_verdict="ACCEPTED",
                    explanation=f"Appended version {next_version_number}: {payload.change_reason}.",
                    input_payload={"change_reason": payload.change_reason},
                    decision_metadata={
                        "previous_version": current_row_version,
                        "new_version_number": next_version_number,
                    },
                    confidence_before=confidence_before,
                    confidence_after=new_confidence,
                    commit=False,
                )

            session.refresh(memory)
            if (
                payload.action
                in (
                    ResolutionAction.REPLACE,
                    ResolutionAction.MODIFY,
                    ResolutionAction.INVALIDATE,
                )
                or new_status == MemoryStatus.INVALIDATED.value
            ):
                from app.services.impact_analysis import ImpactAnalysisService

                effective_trigger_action = (
                    "INVALIDATE"
                    if new_status == MemoryStatus.INVALIDATED.value
                    else payload.action.value
                )
                ImpactAnalysisService().propagate_impact(
                    session,
                    workspace_id=workspace_id,
                    trigger_memory=memory,
                    trigger_action=effective_trigger_action,
                    commit=False,
                )

        return memory

    def merge_memory(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
        new_confidence: float | None = None,
        expected_row_version: int | None = None,
        commit: bool = True,
    ) -> Memory:
        """Reinforce an existing memory on duplicate ingestion without adding redundant versions."""
        now = utcnow()
        with atomic_write(session, commit=commit):
            memory = session.execute(
                select(Memory)
                .where(Memory.id == memory_id, Memory.workspace_id == workspace_id)
                .with_for_update()
            ).scalar_one_or_none()
            if memory is None:
                raise NotFoundError("Memory not found.")
            if expected_row_version is not None and memory.row_version != expected_row_version:
                raise ConflictError(
                    "Memory was modified concurrently; reload and retry.",
                    code="concurrent_modification",
                )
            current_rv = memory.row_version
            merged_confidence = (
                max(float(memory.confidence), float(new_confidence))
                if new_confidence is not None
                else float(memory.confidence)
            )
            result = session.execute(
                update(Memory)
                .where(
                    Memory.id == memory.id,
                    Memory.workspace_id == workspace_id,
                    Memory.row_version == current_rv,
                )
                .values(
                    confidence=merged_confidence,
                    row_version=current_rv + 1,
                    updated_at=now,
                )
            )
            if result.rowcount != 1:
                raise ConflictError(
                    "Memory was modified concurrently; reload and retry.",
                    code="concurrent_modification",
                )
        session.refresh(memory)
        return memory

    def get_memory(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
        with_details: bool = False,
    ) -> Memory:
        """Retrieve a single memory scoped to ``workspace_id`` or raise ``NotFoundError``."""
        stmt = select(Memory).where(Memory.id == memory_id, Memory.workspace_id == workspace_id)
        if with_details:
            stmt = stmt.options(
                joinedload(Memory.latest_source),
                selectinload(Memory.versions),
            )
        memory = session.execute(stmt).scalar_one_or_none()
        if memory is None:
            raise NotFoundError("Memory not found.")
        return memory

    def list_memories(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        status: MemoryStatus | None = None,
        subject: str | None = None,
        predicate: str | None = None,
        scope: str | None = None,
        source_type: str | None = None,
        min_confidence: float | None = None,
        search: str | None = None,
        valid_at: datetime | None = None,
        recorded_at: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Memory], int]:
        """List and filter workspace memories, supporting bitemporal point-in-time queries."""
        if valid_at is not None or recorded_at is not None:
            return self._list_memories_bitemporal(
                session,
                workspace_id=workspace_id,
                status=status,
                subject=subject,
                predicate=predicate,
                scope=scope,
                source_type=source_type,
                min_confidence=min_confidence,
                search=search,
                valid_at=as_utc_optional(valid_at),
                recorded_at=as_utc_optional(recorded_at),
                limit=limit,
                offset=offset,
            )

        conditions: list[Any] = [Memory.workspace_id == workspace_id]
        if status is not None:
            conditions.append(Memory.status == status.value)
        if subject is not None:
            conditions.append(Memory.subject == subject)
        if predicate is not None:
            conditions.append(Memory.predicate == predicate)
        if scope is not None:
            variants = scope_variants(scope)
            if variants:
                conditions.append(Memory.scope.in_(variants))
            else:
                conditions.append(Memory.scope == scope)
        if min_confidence is not None:
            conditions.append(Memory.confidence >= min_confidence)
        if search:
            pattern = f"%{escape_like(search)}%"
            conditions.append(
                or_(
                    Memory.subject.ilike(pattern, escape="\\"),
                    Memory.predicate.ilike(pattern, escape="\\"),
                    Memory.statement.ilike(pattern, escape="\\"),
                )
            )
        if source_type is not None:
            conditions.append(
                Memory.latest_source.has(
                    (Source.workspace_id == workspace_id) & (Source.source_type == source_type)
                )
            )

        total = session.execute(
            select(func.count()).select_from(Memory).where(*conditions)
        ).scalar_one()
        items = list(
            session.execute(
                select(Memory)
                .where(*conditions)
                .order_by(Memory.updated_at.desc(), Memory.id)
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return items, int(total)

    def _list_memories_bitemporal(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        status: MemoryStatus | None,
        subject: str | None,
        predicate: str | None,
        scope: str | None,
        source_type: str | None,
        min_confidence: float | None,
        search: str | None,
        valid_at: datetime | None,
        recorded_at: datetime | None,
        limit: int,
        offset: int,
    ) -> tuple[list[Memory], int]:
        conditions: list[Any] = [MemoryVersion.workspace_id == workspace_id]
        if recorded_at is not None:
            conditions.append(MemoryVersion.recorded_at <= recorded_at)
            conditions.append(
                or_(
                    MemoryVersion.superseded_at.is_(None),
                    MemoryVersion.superseded_at > recorded_at,
                )
            )

        rows = session.execute(
            select(MemoryVersion, Memory)
            .join(Memory, Memory.id == MemoryVersion.memory_id)
            .where(*conditions)
            .order_by(MemoryVersion.memory_id, MemoryVersion.version_number.desc())
        ).all()

        # Filter by valid_at using the effective valid_to as known at recorded_at, then
        # select the highest matching version per memory_id.
        selected: dict[uuid.UUID, tuple[MemoryVersion, Memory, datetime | None]] = {}
        for version, parent in rows:
            effective_valid_to = _effective_valid_to(version, recorded_at)
            if valid_at is not None:
                v_from = as_utc(version.valid_from)
                if v_from > valid_at:
                    continue
                if effective_valid_to is not None and as_utc(effective_valid_to) <= valid_at:
                    continue
            if version.memory_id not in selected:
                selected[version.memory_id] = (version, parent, effective_valid_to)

        source_type_ids: set[uuid.UUID] | None = None
        if source_type is not None:
            source_ids = [
                ver.source_id for ver, _, _ in selected.values() if ver.source_id is not None
            ]
            if source_ids:
                source_type_ids = set(
                    session.execute(
                        select(Source.id).where(
                            Source.workspace_id == workspace_id,
                            Source.id.in_(source_ids),
                            Source.source_type == source_type,
                        )
                    )
                    .scalars()
                    .all()
                )
            else:
                source_type_ids = set()

        snapshots: list[Memory] = []
        search_lower = search.lower() if search else None
        for version, parent, effective_valid_to in selected.values():
            if status is not None and version.status != status.value:
                continue
            if subject is not None and version.subject != subject:
                continue
            if predicate is not None and version.predicate != predicate:
                continue
            if scope is not None and not scope_matches(version.scope, scope):
                continue
            if min_confidence is not None and version.confidence < min_confidence:
                continue
            if source_type_ids is not None and version.source_id not in source_type_ids:
                continue
            if search_lower is not None and not (
                search_lower in version.subject.lower()
                or search_lower in version.predicate.lower()
                or search_lower in version.statement.lower()
            ):
                continue

            # Build a detached transient Memory snapshot so session state is never mutated.
            snapshots.append(
                Memory(
                    id=parent.id,
                    workspace_id=parent.workspace_id,
                    subject=version.subject,
                    predicate=version.predicate,
                    structured_value=version.structured_value,
                    statement=version.statement,
                    scope=version.scope,
                    context=dict(version.context),
                    confidence=version.confidence,
                    status=version.status,
                    latest_source_id=version.source_id,
                    current_version_number=version.version_number,
                    row_version=parent.row_version,
                    idempotency_key=parent.idempotency_key,
                    payload_hash=parent.payload_hash,
                    valid_from=version.valid_from,
                    valid_to=effective_valid_to,
                    recorded_at=version.recorded_at,
                    needs_revalidation=parent.needs_revalidation,
                    revalidation_reason=parent.revalidation_reason,
                    revalidation_requested_at=parent.revalidation_requested_at,
                    created_at=parent.created_at,
                    updated_at=parent.updated_at,
                )
            )

        snapshots.sort(key=lambda item: (as_utc(item.recorded_at), str(item.id)), reverse=True)
        total = len(snapshots)
        return snapshots[offset : offset + limit], total

    def list_versions(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
        valid_at: datetime | None = None,
        recorded_at: datetime | None = None,
    ) -> list[MemoryVersion]:
        """Return append-only version history, optionally filtered by bitemporal timestamps."""
        self.get_memory(session, workspace_id=workspace_id, memory_id=memory_id)
        conditions: list[Any] = [
            MemoryVersion.workspace_id == workspace_id,
            MemoryVersion.memory_id == memory_id,
        ]
        if valid_at is not None:
            vt = as_utc(valid_at)
            conditions.append(MemoryVersion.valid_from <= vt)
            conditions.append(or_(MemoryVersion.valid_to.is_(None), MemoryVersion.valid_to > vt))
        if recorded_at is not None:
            rt = as_utc(recorded_at)
            conditions.append(MemoryVersion.recorded_at <= rt)
            conditions.append(
                or_(MemoryVersion.superseded_at.is_(None), MemoryVersion.superseded_at > rt)
            )
        return list(
            session.execute(
                select(MemoryVersion)
                .where(*conditions)
                .order_by(MemoryVersion.version_number.asc())
            )
            .scalars()
            .all()
        )

    def get_provenance(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
    ) -> tuple[list[Source], list[tuple[MemoryVersion, Source | None]], list[ResolutionEvent]]:
        """Return deduplicated sources, per-version source lineage, and resolution events."""
        self.get_memory(session, workspace_id=workspace_id, memory_id=memory_id)
        versions = list(
            session.execute(
                select(MemoryVersion)
                .options(joinedload(MemoryVersion.source))
                .where(
                    MemoryVersion.workspace_id == workspace_id,
                    MemoryVersion.memory_id == memory_id,
                )
                .order_by(MemoryVersion.version_number.asc())
            )
            .scalars()
            .all()
        )
        seen_sources: dict[uuid.UUID, Source] = {}
        lineage: list[tuple[MemoryVersion, Source | None]] = []
        for version in versions:
            src = version.source
            if src is not None and src.workspace_id == workspace_id:
                seen_sources[src.id] = src
                lineage.append((version, src))
            else:
                lineage.append((version, None))

        events = self._conflicts.list_resolution_events(
            session, workspace_id=workspace_id, memory_id=memory_id, limit=200, offset=0
        )
        sources = sorted(
            seen_sources.values(),
            key=lambda s: (as_utc(s.source_timestamp), str(s.id)),
        )
        return sources, lineage, events

    def create_relationship(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        payload: MemoryRelationshipCreate,
        commit: bool = True,
    ) -> MemoryRelationship:
        """Create a directed graph edge between two memories in the same workspace."""
        if payload.source_memory_id == payload.target_memory_id:
            raise AppError(
                "Self-referential memory relationships are not allowed.",
                code="invalid_relationship",
                status_code=422,
            )

        found_ids = set(
            session.execute(
                select(Memory.id).where(
                    Memory.workspace_id == workspace_id,
                    Memory.id.in_([payload.source_memory_id, payload.target_memory_id]),
                )
            )
            .scalars()
            .all()
        )
        if payload.source_memory_id not in found_ids or payload.target_memory_id not in found_ids:
            raise NotFoundError("Referenced memory not found.")

        if payload.created_by_source_id is not None:
            self._sources.get(
                session, workspace_id=workspace_id, source_id=payload.created_by_source_id
            )

        now = utcnow()
        relationship = MemoryRelationship(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            source_memory_id=payload.source_memory_id,
            target_memory_id=payload.target_memory_id,
            relationship_type=payload.relationship_type.value,
            confidence=payload.confidence,
            provenance_kind=payload.provenance_kind.value,
            evidence_quote=payload.evidence_quote,
            description=payload.description,
            metadata_json=dict(payload.metadata_json),
            created_by_source_id=payload.created_by_source_id,
            created_at=now,
            updated_at=now,
        )
        try:
            with atomic_write(session, commit=commit):
                session.add(relationship)
                session.flush()
            return relationship
        except IntegrityError as exc:
            raise ConflictError(
                "This relationship already exists between the two memories.",
                code="relationship_exists",
            ) from exc

    def list_relationships(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
    ) -> list[MemoryRelationship]:
        """List all incoming and outgoing edges for a memory in the workspace."""
        self.get_memory(session, workspace_id=workspace_id, memory_id=memory_id)
        return list(
            session.execute(
                select(MemoryRelationship)
                .where(
                    MemoryRelationship.workspace_id == workspace_id,
                    or_(
                        MemoryRelationship.source_memory_id == memory_id,
                        MemoryRelationship.target_memory_id == memory_id,
                    ),
                )
                .order_by(MemoryRelationship.created_at.asc(), MemoryRelationship.id)
            )
            .scalars()
            .all()
        )

    def get_relationship(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        relationship_id: uuid.UUID,
    ) -> MemoryRelationship:
        """Fetch a single workspace-scoped relationship or raise ``NotFoundError``."""
        rel = session.execute(
            select(MemoryRelationship).where(
                MemoryRelationship.id == relationship_id,
                MemoryRelationship.workspace_id == workspace_id,
            )
        ).scalar_one_or_none()
        if rel is None:
            raise NotFoundError("Memory relationship not found.")
        return rel

    def list_workspace_relationships(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        relationship_types: list[str] | None = None,
    ) -> list[MemoryRelationship]:
        """List all relationships within a workspace, optionally filtered by type."""
        stmt = select(MemoryRelationship).where(MemoryRelationship.workspace_id == workspace_id)
        if relationship_types:
            stmt = stmt.where(MemoryRelationship.relationship_type.in_(relationship_types))
        return list(
            session.execute(
                stmt.order_by(MemoryRelationship.created_at.asc(), MemoryRelationship.id)
            )
            .scalars()
            .all()
        )

    def delete_relationship(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        relationship_id: uuid.UUID,
        commit: bool = True,
    ) -> None:
        """Delete a relationship in the workspace (404 if missing or foreign)."""
        rel = self.get_relationship(
            session, workspace_id=workspace_id, relationship_id=relationship_id
        )
        with atomic_write(session, commit=commit):
            session.delete(rel)
            session.flush()

    def _find_by_idempotency_key(
        self, session: Session, *, workspace_id: uuid.UUID, idempotency_key: str
    ) -> Memory | None:
        return session.execute(
            select(Memory).where(
                Memory.workspace_id == workspace_id,
                Memory.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()

    @staticmethod
    def _compute_create_hash(payload: MemoryCreate) -> str:
        return canonical_json_hash(
            {
                "subject": payload.subject,
                "predicate": payload.predicate,
                "structured_value": payload.structured_value,
                "statement": payload.statement,
                "scope": payload.scope,
                "context": payload.context,
                "status": payload.status.value,
            }
        )

    @staticmethod
    def _validate_embedding(embedding: list[float] | None, expected_dim: int) -> None:
        if embedding is None:
            return
        if len(embedding) != expected_dim:
            raise AppError(
                f"Embedding vector length {len(embedding)} does not match configured "
                f"EMBEDDING_DIMENSION={expected_dim}.",
                code="invalid_embedding_dimension",
                status_code=422,
            )


def _effective_valid_to(
    version: MemoryVersion, known_at: datetime | None
) -> datetime | None:
    """Return valid_to as the system believed it at ``known_at``."""
    if known_at is None or version.superseded_at is None:
        return version.valid_to
    if as_utc(known_at) < as_utc(version.superseded_at):
        return version.original_valid_to
    return version.valid_to
