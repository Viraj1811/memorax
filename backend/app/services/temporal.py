"""Reusable bitemporal query service for API endpoints and future AI chat agents."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.errors import NotFoundError
from app.db.base import utcnow
from app.models.memory import MemoryStatus, MemoryVersion
from app.repositories.base import as_utc, as_utc_optional
from app.repositories.conflicts import ConflictRepository
from app.repositories.memories import MemoryRepository, _effective_valid_to
from app.schemas.memory import ResolutionEventRead, SourceRead
from app.schemas.temporal import (
    InterpretedTemporalQueryRead,
    MemoryHistoryResponse,
    SnapshotCompareResponse,
    SnapshotCompareSummary,
    SnapshotMemoryChange,
    TemporalMemoryEntry,
    TemporalSnapshotResponse,
    TemporalState,
    TemporalTimelineResponse,
)
from app.services.normalization import normalize_entity, normalize_predicate, scope_matches
from app.services.temporal_parser import interpret_temporal_query


def classify_temporal_state(
    *,
    valid_from: datetime,
    effective_valid_to: datetime | None,
    superseded_at: datetime | None,
    reference_valid_at: datetime,
    reference_known_at: datetime | None,
) -> TemporalState:
    """Classify a version's temporal state at ``(reference_valid_at, reference_known_at)``."""
    v_from = as_utc(valid_from)
    v_to = as_utc_optional(effective_valid_to)
    sup = as_utc_optional(superseded_at)
    ref_v = as_utc(reference_valid_at)

    if sup is not None and (reference_known_at is None or as_utc(reference_known_at) >= sup):
        return "HISTORICAL_SUPERSEDED"
    if v_from > ref_v:
        return "FUTURE_EFFECTIVE"
    if v_to is not None and v_to <= ref_v:
        return "EXPIRED"
    return "CURRENTLY_VALID"


class TemporalQueryService:
    """Bitemporal reasoning and Memory Time Machine queries scoped by ``workspace_id``."""

    def __init__(
        self,
        *,
        memory_repo: MemoryRepository | None = None,
        conflict_repo: ConflictRepository | None = None,
    ) -> None:
        self._memories = memory_repo or MemoryRepository()
        self._conflicts = conflict_repo or ConflictRepository()

    def get_snapshot(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        valid_at: datetime | None = None,
        known_at: datetime | None = None,
        query: str | None = None,
        reference_time: datetime | None = None,
        subject: str | None = None,
        predicate: str | None = None,
        scope: str | None = None,
        statuses: list[MemoryStatus] | None = None,
        include_future: bool = False,
        include_expired: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> TemporalSnapshotResponse:
        """Reconstruct memory state at ``(valid_at, known_at)`` with full provenance."""
        now = as_utc(reference_time or utcnow())
        interpreted_read: InterpretedTemporalQueryRead | None = None

        resolved_valid_at = as_utc_optional(valid_at)
        resolved_known_at = as_utc_optional(known_at)

        if query:
            parsed = interpret_temporal_query(query, reference_time=now)
            interpreted_read = InterpretedTemporalQueryRead(
                original_query=parsed.original_query,
                valid_at=parsed.valid_at,
                known_at=parsed.known_at,
                matched_expressions=parsed.matched_expressions,
                interpretation_mode=parsed.interpretation_mode,
            )
            if resolved_valid_at is None and parsed.valid_at is not None:
                resolved_valid_at = parsed.valid_at
            if resolved_known_at is None and parsed.known_at is not None:
                resolved_known_at = parsed.known_at

        effective_valid_at = resolved_valid_at or resolved_known_at or now
        entries = self._query_snapshot_entries(
            session,
            workspace_id=workspace_id,
            valid_at=effective_valid_at,
            known_at=resolved_known_at,
            subject=subject,
            predicate=predicate,
            scope=scope,
            statuses=statuses,
            include_future=include_future,
            include_expired=include_expired,
        )

        total = len(entries)
        return TemporalSnapshotResponse(
            workspace_id=workspace_id,
            valid_at=effective_valid_at,
            known_at=resolved_known_at,
            include_future=include_future,
            include_expired=include_expired,
            interpreted_query=interpreted_read,
            total=total,
            limit=limit,
            offset=offset,
            items=entries[offset : offset + limit],
        )

    def get_timeline(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID | None = None,
        subject: str | None = None,
        predicate: str | None = None,
        scope: str | None = None,
        valid_from: datetime | None = None,
        valid_to: datetime | None = None,
        known_at: datetime | None = None,
        reference_time: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> TemporalTimelineResponse:
        """Return chronological version timeline across the workspace (or one memory)."""
        now = as_utc(reference_time or utcnow())
        eff_known = as_utc_optional(known_at)
        v_start = as_utc_optional(valid_from)
        v_end = as_utc_optional(valid_to)

        stmt = (
            select(MemoryVersion)
            .options(joinedload(MemoryVersion.source))
            .where(MemoryVersion.workspace_id == workspace_id)
        )
        if memory_id is not None:
            stmt = stmt.where(MemoryVersion.memory_id == memory_id)
        if eff_known is not None:
            stmt = stmt.where(MemoryVersion.recorded_at <= eff_known)

        rows = list(
            session.execute(
                stmt.order_by(
                    MemoryVersion.valid_from.asc(),
                    MemoryVersion.recorded_at.asc(),
                    MemoryVersion.version_number.asc(),
                )
            )
            .scalars()
            .all()
        )

        norm_subj = normalize_entity(subject) if subject else None
        norm_pred = normalize_predicate(predicate) if predicate else None

        entries: list[TemporalMemoryEntry] = []
        ref_valid = eff_known or now
        for ver in rows:
            if norm_subj is not None and normalize_entity(ver.subject) != norm_subj:
                continue
            if norm_pred is not None and normalize_predicate(ver.predicate) != norm_pred:
                continue
            if scope is not None and not scope_matches(ver.scope, scope):
                continue

            eff_valid_to = _effective_valid_to(ver, eff_known)
            if v_start is not None and eff_valid_to is not None and as_utc(eff_valid_to) <= v_start:
                continue
            if v_end is not None and as_utc(ver.valid_from) >= v_end:
                continue

            entries.append(
                self._to_entry(
                    ver,
                    effective_valid_to=eff_valid_to,
                    reference_valid_at=ref_valid,
                    reference_known_at=eff_known,
                )
            )

        total = len(entries)
        return TemporalTimelineResponse(
            workspace_id=workspace_id,
            known_at=eff_known,
            total=total,
            limit=limit,
            offset=offset,
            entries=entries[offset : offset + limit],
        )

    def compare_snapshots(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        from_valid_at: datetime,
        to_valid_at: datetime,
        from_known_at: datetime | None = None,
        to_known_at: datetime | None = None,
        subject: str | None = None,
        predicate: str | None = None,
        scope: str | None = None,
    ) -> SnapshotCompareResponse:
        """Diff two historical snapshots across valid time and/or transaction time."""
        from_v = as_utc(from_valid_at)
        to_v = as_utc(to_valid_at)
        from_k = as_utc_optional(from_known_at)
        to_k = as_utc_optional(to_known_at)

        snap_a = self._query_snapshot_entries(
            session,
            workspace_id=workspace_id,
            valid_at=from_v,
            known_at=from_k,
            subject=subject,
            predicate=predicate,
            scope=scope,
            statuses=None,
            include_future=False,
            include_expired=False,
        )
        snap_b = self._query_snapshot_entries(
            session,
            workspace_id=workspace_id,
            valid_at=to_v,
            known_at=to_k,
            subject=subject,
            predicate=predicate,
            scope=scope,
            statuses=None,
            include_future=False,
            include_expired=False,
        )

        map_a = {item.memory_id: item for item in snap_a}
        map_b = {item.memory_id: item for item in snap_b}

        added = [map_b[mid] for mid in map_b if mid not in map_a]
        removed = [map_a[mid] for mid in map_a if mid not in map_b]
        changed: list[SnapshotMemoryChange] = []
        unchanged_count = 0

        for mid in sorted(set(map_a) & set(map_b), key=str):
            a_item = map_a[mid]
            b_item = map_b[mid]
            changed_fields: list[str] = []
            if a_item.memory_version_id != b_item.memory_version_id:
                changed_fields.append("version")
            if a_item.structured_value != b_item.structured_value:
                changed_fields.append("structured_value")
            if a_item.statement != b_item.statement:
                changed_fields.append("statement")
            if a_item.status != b_item.status:
                changed_fields.append("status")
            if a_item.confidence != b_item.confidence:
                changed_fields.append("confidence")
            if a_item.context != b_item.context:
                changed_fields.append("context")

            if changed_fields:
                changed.append(
                    SnapshotMemoryChange(
                        memory_id=mid,
                        subject=b_item.subject,
                        predicate=b_item.predicate,
                        changed_fields=changed_fields,
                        from_entry=a_item,
                        to_entry=b_item,
                    )
                )
            else:
                unchanged_count += 1

        return SnapshotCompareResponse(
            workspace_id=workspace_id,
            from_valid_at=from_v,
            to_valid_at=to_v,
            from_known_at=from_k,
            to_known_at=to_k,
            summary=SnapshotCompareSummary(
                added_count=len(added),
                removed_count=len(removed),
                changed_count=len(changed),
                unchanged_count=unchanged_count,
            ),
            added=added,
            removed=removed,
            changed=changed,
        )

    def get_memory_history(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
        known_at: datetime | None = None,
        valid_at: datetime | None = None,
        reference_time: datetime | None = None,
    ) -> MemoryHistoryResponse:
        """Return complete bitemporal version history and audit trail for a single memory."""
        memory = self._memories.get_memory(
            session, workspace_id=workspace_id, memory_id=memory_id
        )
        eff_known = as_utc_optional(known_at)
        eff_valid = as_utc_optional(valid_at)
        now = as_utc(reference_time or utcnow())

        if eff_known is not None and as_utc(memory.recorded_at) > eff_known:
            # Verify whether ANY version existed at eff_known; if none existed, memory was unknown
            any_ver = session.execute(
                select(MemoryVersion.id).where(
                    MemoryVersion.workspace_id == workspace_id,
                    MemoryVersion.memory_id == memory_id,
                    MemoryVersion.recorded_at <= eff_known,
                )
            ).first()
            if any_ver is None:
                raise NotFoundError("Memory was not yet recorded at the requested known_at time.")

        stmt = (
            select(MemoryVersion)
            .options(joinedload(MemoryVersion.source))
            .where(
                MemoryVersion.workspace_id == workspace_id,
                MemoryVersion.memory_id == memory_id,
            )
            .order_by(MemoryVersion.version_number.asc())
        )
        if eff_known is not None:
            stmt = stmt.where(MemoryVersion.recorded_at <= eff_known)

        versions = list(session.execute(stmt).scalars().all())
        ref_valid = eff_valid or eff_known or now

        entries: list[TemporalMemoryEntry] = []
        for ver in versions:
            eff_valid_to = _effective_valid_to(ver, eff_known)
            if eff_valid is not None:
                if as_utc(ver.valid_from) > eff_valid:
                    continue
                if eff_valid_to is not None and as_utc(eff_valid_to) <= eff_valid:
                    continue
            entries.append(
                self._to_entry(
                    ver,
                    effective_valid_to=eff_valid_to,
                    reference_valid_at=ref_valid,
                    reference_known_at=eff_known,
                )
            )

        events = self._conflicts.list_resolution_events(
            session, workspace_id=workspace_id, memory_id=memory_id, limit=200, offset=0
        )
        if eff_known is not None:
            events = [ev for ev in events if as_utc(ev.created_at) <= eff_known]

        return MemoryHistoryResponse(
            memory_id=memory.id,
            workspace_id=workspace_id,
            subject=memory.subject,
            predicate=memory.predicate,
            current_status=MemoryStatus(memory.status),
            current_version_number=memory.current_version_number,
            known_at=eff_known,
            valid_at=eff_valid,
            versions=entries,
            resolution_events=[ResolutionEventRead.model_validate(ev) for ev in events],
        )

    def _query_snapshot_entries(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        valid_at: datetime,
        known_at: datetime | None,
        subject: str | None,
        predicate: str | None,
        scope: str | None,
        statuses: list[MemoryStatus] | None,
        include_future: bool,
        include_expired: bool,
    ) -> list[TemporalMemoryEntry]:
        stmt = (
            select(MemoryVersion)
            .options(joinedload(MemoryVersion.source))
            .where(MemoryVersion.workspace_id == workspace_id)
        )
        if known_at is not None:
            stmt = stmt.where(
                MemoryVersion.recorded_at <= known_at,
                (MemoryVersion.superseded_at.is_(None))
                | (MemoryVersion.superseded_at > known_at),
            )

        rows = list(
            session.execute(
                stmt.order_by(
                    MemoryVersion.memory_id,
                    MemoryVersion.version_number.desc(),
                )
            )
            .scalars()
            .all()
        )

        norm_subj = normalize_entity(subject) if subject else None
        norm_pred = normalize_predicate(predicate) if predicate else None
        allowed_statuses = {s.value for s in statuses} if statuses else None

        selected: dict[uuid.UUID, tuple[MemoryVersion, datetime | None]] = {}
        for ver in rows:
            eff_valid_to = _effective_valid_to(ver, known_at)
            v_from = as_utc(ver.valid_from)
            v_to = as_utc_optional(eff_valid_to)

            # When known_at is None (current knowledge), skip superseded versions unless
            # they cover a historical valid_at (and skip zero-width retroactive corrections).
            if known_at is None and ver.superseded_at is not None:
                if v_to is not None and v_to <= v_from:
                    continue

            is_future = v_from > valid_at
            is_expired = v_to is not None and v_to <= valid_at
            if is_future and not include_future:
                continue
            if is_expired and not include_expired:
                continue

            # Pick the highest version_number per memory matching the temporal window
            if ver.memory_id not in selected:
                selected[ver.memory_id] = (ver, eff_valid_to)

        entries: list[TemporalMemoryEntry] = []
        for ver, eff_valid_to in selected.values():
            if norm_subj is not None and normalize_entity(ver.subject) != norm_subj:
                continue
            if norm_pred is not None and normalize_predicate(ver.predicate) != norm_pred:
                continue
            if scope is not None and not scope_matches(ver.scope, scope):
                continue
            if allowed_statuses is not None and ver.status not in allowed_statuses:
                continue
            # Exclude REJECTED/INVALIDATED by default unless caller explicitly filtered statuses
            if allowed_statuses is None and ver.status in (
                MemoryStatus.REJECTED.value,
                MemoryStatus.INVALIDATED.value,
            ):
                continue

            entries.append(
                self._to_entry(
                    ver,
                    effective_valid_to=eff_valid_to,
                    reference_valid_at=valid_at,
                    reference_known_at=known_at,
                )
            )

        entries.sort(key=lambda e: (as_utc(e.valid_from), str(e.memory_id)), reverse=True)
        return entries

    @staticmethod
    def _to_entry(
        ver: MemoryVersion,
        *,
        effective_valid_to: datetime | None,
        reference_valid_at: datetime,
        reference_known_at: datetime | None,
    ) -> TemporalMemoryEntry:
        state = classify_temporal_state(
            valid_from=ver.valid_from,
            effective_valid_to=effective_valid_to,
            superseded_at=ver.superseded_at,
            reference_valid_at=reference_valid_at,
            reference_known_at=reference_known_at,
        )
        # If reconstructed at a known_at prior to supersession, reflect active status at that time
        # rather than a future HISTORICAL transition caused by later supersession.
        effective_status = ver.status
        if (
            reference_known_at is not None
            and ver.superseded_at is not None
            and as_utc(reference_known_at) < as_utc(ver.superseded_at)
            and ver.status == MemoryStatus.HISTORICAL.value
        ):
            effective_status = MemoryStatus.ACTIVE.value

        sup_visible: datetime | None = ver.superseded_at
        if (
            reference_known_at is not None
            and ver.superseded_at is not None
            and as_utc(reference_known_at) < as_utc(ver.superseded_at)
        ):
            sup_visible = None

        return TemporalMemoryEntry(
            memory_id=ver.memory_id,
            memory_version_id=ver.id,
            workspace_id=ver.workspace_id,
            version_number=ver.version_number,
            subject=ver.subject,
            predicate=ver.predicate,
            structured_value=ver.structured_value,
            statement=ver.statement,
            scope=ver.scope,
            context=dict(ver.context),
            confidence=float(ver.confidence),
            status=MemoryStatus(effective_status),
            temporal_state=state,
            valid_from=as_utc(ver.valid_from),
            valid_to=as_utc_optional(effective_valid_to),
            recorded_at=as_utc(ver.recorded_at),
            superseded_at=as_utc_optional(sup_visible),
            change_reason=ver.change_reason,
            source_id=ver.source_id,
            source=SourceRead.model_validate(ver.source) if ver.source is not None else None,
        )
