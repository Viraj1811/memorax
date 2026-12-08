"""Pydantic schemas for memories, bitemporal versions, sources, relationships, and conflicts."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models.conflict import (
    ConflictSeverity,
    ConflictStatus,
    ConflictType,
    ResolutionAction,
    ResolutionActorType,
)
from app.models.conversation import ConversationStatus, MessageRole
from app.models.memory import MemoryStatus
from app.models.memory_relationship import RelationshipProvenance, RelationshipType

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ShortLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
MediumLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class SourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ]
    source_identifier: MediumLabel
    title: MediumLabel | None = None
    original_evidence: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)
    ]
    source_timestamp: datetime
    configured_reliability: float = Field(default=0.8, ge=0.0, le=1.0)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class SourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    source_type: str
    source_identifier: str
    title: str | None = None
    original_evidence: str
    source_timestamp: datetime
    configured_reliability: float
    content_hash: str
    metadata_json: dict[str, Any]
    created_at: datetime


class MemoryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: MediumLabel
    predicate: MediumLabel
    structured_value: Any
    statement: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)
    ]
    scope: ShortLabel = "global"
    context: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0)
    status: MemoryStatus = MemoryStatus.ACTIVE
    source: SourceInput
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    recorded_at: datetime | None = None
    idempotency_key: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
    ] = None
    embedding: list[float] | None = None
    change_reason: MediumLabel | None = None

    @model_validator(mode="after")
    def _validate_temporal_and_value(self) -> MemoryCreate:
        if self.structured_value is None:
            raise ValueError("structured_value must not be null")
        effective_valid_from = self.valid_from or self.source.source_timestamp
        if self.valid_to is not None and self.valid_to < effective_valid_from:
            raise ValueError("valid_to must be greater than or equal to valid_from")
        return self


class MemoryUpdate(BaseModel):
    """Append-only update payload: closes the previous version and records a new one."""

    model_config = ConfigDict(extra="forbid")

    subject: MediumLabel | None = None
    predicate: MediumLabel | None = None
    structured_value: Any = None
    statement: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)
    ] = None
    scope: ShortLabel | None = None
    context: dict[str, Any] | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    status: MemoryStatus | None = None
    source: SourceInput
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    recorded_at: datetime | None = None
    expected_row_version: int | None = Field(default=None, ge=1)
    embedding: list[float] | None = None
    change_reason: MediumLabel = "memory_updated"
    action: ResolutionAction = ResolutionAction.MODIFY

    @model_validator(mode="after")
    def _validate_temporal(self) -> MemoryUpdate:
        if (
            self.valid_from is not None
            and self.valid_to is not None
            and self.valid_to < self.valid_from
        ):
            raise ValueError("valid_to must be greater than or equal to valid_from")
        return self


class MemoryVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    memory_id: uuid.UUID
    version_number: int
    subject: str
    predicate: str
    structured_value: Any
    statement: str
    scope: str
    context: dict[str, Any]
    confidence: float
    status: MemoryStatus
    source_id: uuid.UUID | None = None
    valid_from: datetime
    valid_to: datetime | None = None
    recorded_at: datetime
    superseded_at: datetime | None = None
    change_reason: str | None = None


class MemoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    subject: str
    predicate: str
    structured_value: Any
    statement: str
    scope: str
    context: dict[str, Any]
    confidence: float
    status: MemoryStatus
    latest_source_id: uuid.UUID | None = None
    current_version_number: int
    row_version: int
    idempotency_key: str | None = None
    valid_from: datetime
    valid_to: datetime | None = None
    recorded_at: datetime
    needs_revalidation: bool = False
    revalidation_reason: str | None = None
    revalidation_requested_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class MemoryDetailRead(MemoryRead):
    latest_source: SourceRead | None = None
    versions: list[MemoryVersionRead] = Field(default_factory=list)


class MemoryListResponse(BaseModel):
    items: list[MemoryRead]
    total: int
    limit: int
    offset: int


class MemoryVersionListResponse(BaseModel):
    memory_id: uuid.UUID
    workspace_id: uuid.UUID
    versions: list[MemoryVersionRead]


class ResolutionEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    memory_id: uuid.UUID | None = None
    memory_version_id: uuid.UUID | None = None
    conflict_id: uuid.UUID | None = None
    source_id: uuid.UUID | None = None
    action: ResolutionAction
    actor_type: ResolutionActorType
    actor_id: str | None = None
    proposed_action: str | None = None
    validator_verdict: str | None = None
    detected_conflict_type: str | None = None
    explanation: str
    incoming_fact: dict[str, Any] = Field(default_factory=dict)
    existing_memory_ids: list[str] = Field(default_factory=list)
    affected_memory_ids: list[str] = Field(default_factory=list)
    supporting_evidence: list[dict[str, Any]] = Field(default_factory=list)
    conflicting_evidence: list[dict[str, Any]] = Field(default_factory=list)
    applicable_rules: list[str] = Field(default_factory=list)
    confidence_breakdown: dict[str, Any] = Field(default_factory=dict)
    input_payload: dict[str, Any]
    decision_metadata: dict[str, Any]
    confidence_before: float | None = None
    confidence_after: float | None = None
    created_at: datetime


class ResolutionListResponse(BaseModel):
    items: list[ResolutionEventRead]
    total: int
    limit: int
    offset: int


class ProvenanceLineageEntry(BaseModel):
    version: MemoryVersionRead
    source: SourceRead | None = None


class MemoryProvenanceRead(BaseModel):
    memory_id: uuid.UUID
    workspace_id: uuid.UUID
    sources: list[SourceRead]
    lineage: list[ProvenanceLineageEntry]
    resolution_events: list[ResolutionEventRead]


class MemoryRelationshipCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_memory_id: uuid.UUID
    target_memory_id: uuid.UUID
    relationship_type: RelationshipType
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    provenance_kind: RelationshipProvenance = RelationshipProvenance.VERIFIED
    evidence_quote: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ] = None
    description: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ] = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_by_source_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _reject_self_loop(self) -> MemoryRelationshipCreate:
        if self.source_memory_id == self.target_memory_id:
            raise ValueError("source_memory_id and target_memory_id must differ")
        return self


class MemoryRelationshipRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    source_memory_id: uuid.UUID
    target_memory_id: uuid.UUID
    relationship_type: RelationshipType
    confidence: float
    provenance_kind: RelationshipProvenance = RelationshipProvenance.VERIFIED
    evidence_quote: str | None = None
    description: str | None = None
    metadata_json: dict[str, Any]
    created_by_source_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class ConflictCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    existing_memory_id: uuid.UUID
    existing_version_id: uuid.UUID | None = None
    incoming_memory_id: uuid.UUID | None = None
    incoming_source_id: uuid.UUID | None = None
    incoming_statement: NonEmptyText
    incoming_value: Any
    conflict_type: ConflictType
    severity: ConflictSeverity = ConflictSeverity.MEDIUM
    status: ConflictStatus = ConflictStatus.OPEN
    reason: NonEmptyText
    similarity_score: float | None = Field(default=None, ge=0.0, le=1.0)
    proposed_action: ResolutionAction | None = None


class ConflictRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    existing_memory_id: uuid.UUID
    existing_version_id: uuid.UUID | None = None
    incoming_memory_id: uuid.UUID | None = None
    incoming_source_id: uuid.UUID | None = None
    incoming_statement: str
    incoming_value: Any
    conflict_type: ConflictType
    severity: ConflictSeverity
    status: ConflictStatus
    reason: str
    similarity_score: float | None = None
    proposed_action: str | None = None
    resolved_action: str | None = None
    resolution_notes: str | None = None
    detected_at: datetime
    resolved_at: datetime | None = None


class ConflictListResponse(BaseModel):
    items: list[ConflictRead]
    total: int
    limit: int
    offset: int


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: MediumLabel = "New Conversation"
    external_session_id: ShortLabel | None = None
    model_name: ShortLabel | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    external_session_id: str | None = None
    model_name: str | None = None
    status: ConversationStatus
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: MessageRole
    content: NonEmptyText
    source_id: uuid.UUID | None = None
    retrieved_memory_ids: list[str] = Field(default_factory=list)
    decision_summary: dict[str, Any] = Field(default_factory=dict)


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    conversation_id: uuid.UUID
    sequence_number: int
    role: MessageRole
    content: str
    source_id: uuid.UUID | None = None
    retrieved_memory_ids: list[str]
    decision_summary: dict[str, Any]
    created_at: datetime


class InferenceMetricCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: uuid.UUID | None = None
    message_id: uuid.UUID | None = None
    operation: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    provider: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    model_name: ShortLabel
    latency_ms: float = Field(ge=0.0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    success: bool = True
    error_code: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ] = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class InferenceMetricRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    message_id: uuid.UUID | None = None
    operation: str
    provider: str
    model_name: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    success: bool
    error_code: str | None = None
    metadata_json: dict[str, Any]
    created_at: datetime


class BenchmarkResultCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_name: ShortLabel
    system_variant: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ]
    dataset_name: ShortLabel
    dataset_size: int = Field(ge=0)
    conflict_precision: float | None = Field(default=None, ge=0.0, le=1.0)
    conflict_recall: float | None = Field(default=None, ge=0.0, le=1.0)
    stale_memory_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    answer_accuracy: float | None = Field(default=None, ge=0.0, le=1.0)
    avg_latency_ms: float | None = Field(default=None, ge=0.0)
    metrics_json: dict[str, Any] = Field(default_factory=dict)
    notes: str | None = None
    started_at: datetime
    completed_at: datetime | None = None


class BenchmarkResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    run_name: str
    system_variant: str
    dataset_name: str
    dataset_size: int
    conflict_precision: float | None = None
    conflict_recall: float | None = None
    stale_memory_rate: float | None = None
    answer_accuracy: float | None = None
    avg_latency_ms: float | None = None
    metrics_json: dict[str, Any]
    notes: str | None = None
    started_at: datetime
    completed_at: datetime | None = None
    created_at: datetime
