"""Pydantic schemas for temporal queries, snapshots, timeline, comparison, and history."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.memory import MemoryStatus
from app.schemas.memory import ResolutionEventRead, SourceRead

TemporalState = Literal[
    "CURRENTLY_VALID",
    "FUTURE_EFFECTIVE",
    "EXPIRED",
    "HISTORICAL_SUPERSEDED",
]


class InterpretedTemporalQueryRead(BaseModel):
    original_query: str
    valid_at: datetime | None = None
    known_at: datetime | None = None
    matched_expressions: list[str] = Field(default_factory=list)
    interpretation_mode: str


class TemporalMemoryEntry(BaseModel):
    memory_id: uuid.UUID
    memory_version_id: uuid.UUID
    workspace_id: uuid.UUID
    version_number: int
    subject: str
    predicate: str
    structured_value: Any
    statement: str
    scope: str
    context: dict[str, Any]
    confidence: float
    status: MemoryStatus
    temporal_state: TemporalState
    valid_from: datetime
    valid_to: datetime | None = None
    recorded_at: datetime
    superseded_at: datetime | None = None
    change_reason: str | None = None
    source_id: uuid.UUID | None = None
    source: SourceRead | None = None


class TemporalSnapshotResponse(BaseModel):
    workspace_id: uuid.UUID
    valid_at: datetime
    known_at: datetime | None = None
    include_future: bool = False
    include_expired: bool = False
    interpreted_query: InterpretedTemporalQueryRead | None = None
    total: int
    limit: int
    offset: int
    items: list[TemporalMemoryEntry]


class TemporalTimelineResponse(BaseModel):
    workspace_id: uuid.UUID
    known_at: datetime | None = None
    total: int
    limit: int
    offset: int
    entries: list[TemporalMemoryEntry]


class SnapshotMemoryChange(BaseModel):
    memory_id: uuid.UUID
    subject: str
    predicate: str
    changed_fields: list[str]
    from_entry: TemporalMemoryEntry
    to_entry: TemporalMemoryEntry


class SnapshotCompareSummary(BaseModel):
    added_count: int
    removed_count: int
    changed_count: int
    unchanged_count: int


class SnapshotCompareResponse(BaseModel):
    workspace_id: uuid.UUID
    from_valid_at: datetime
    to_valid_at: datetime
    from_known_at: datetime | None = None
    to_known_at: datetime | None = None
    summary: SnapshotCompareSummary
    added: list[TemporalMemoryEntry]
    removed: list[TemporalMemoryEntry]
    changed: list[SnapshotMemoryChange]


class MemoryHistoryResponse(BaseModel):
    memory_id: uuid.UUID
    workspace_id: uuid.UUID
    subject: str
    predicate: str
    current_status: MemoryStatus
    current_version_number: int
    known_at: datetime | None = None
    valid_at: datetime | None = None
    versions: list[TemporalMemoryEntry]
    resolution_events: list[ResolutionEventRead] = Field(default_factory=list)
