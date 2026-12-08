"""Pydantic schemas for AI structured fact extraction and hybrid semantic search."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.memory import MemoryStatus
from app.models.memory_relationship import RelationshipType
from app.schemas.memory import MemoryRead, SourceInput

UncertaintyLevel = Literal[
    "certain", "probable", "uncertain", "ambiguous", "speculative", "unknown"
]
FactEventType = Literal[
    "assertion",
    "migration",
    "update",
    "correction",
    "negation",
    "deprecation",
    "policy",
    "question",
    "speculation",
    "unknown",
]


# ---------------------------------------------------------------------------
# Wire schemas sent to / validated from the LLM provider
# ---------------------------------------------------------------------------


class LLMContextEntry(BaseModel):
    key: str
    value: str


class LLMDependency(BaseModel):
    target_subject: str
    target_predicate: str | None = None
    relationship_type: RelationshipType = RelationshipType.DEPENDS_ON
    reason: str | None = None


class LLMUncertainty(BaseModel):
    is_uncertain: bool = False
    level: UncertaintyLevel = "certain"
    markers: list[str] = Field(default_factory=list)
    reason: str | None = None


class LLMExtractedFact(BaseModel):
    subject: str = Field(min_length=1)
    predicate: str = Field(min_length=1)
    value: str | int | float | bool | None = None
    previous_value: str | int | float | bool | None = None
    statement: str = Field(min_length=1)
    context: list[LLMContextEntry] = Field(default_factory=list)
    scope: str | None = None
    valid_from: str | None = None
    valid_to: str | None = None
    evidence_quote: str = ""
    event_type: FactEventType = "assertion"
    negated: bool = False
    uncertainty: LLMUncertainty = Field(default_factory=LLMUncertainty)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    related_entities: list[str] = Field(default_factory=list)
    dependencies: list[LLMDependency] = Field(default_factory=list)


class LLMExtractionResult(BaseModel):
    facts: list[LLMExtractedFact] = Field(default_factory=list)
    extraction_notes: str | None = None


# ---------------------------------------------------------------------------
# API request and response schemas
# ---------------------------------------------------------------------------


class ExtractMemoriesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)
    ]
    source: SourceInput | None = None
    persist_source: bool = False
    reference_date: date | None = None
    include_candidates: bool = True
    candidate_limit: int = Field(default=5, ge=1, le=20)


class ExtractedDependency(BaseModel):
    target_subject: str
    normalized_target_subject: str
    target_predicate: str | None = None
    normalized_target_predicate: str | None = None
    relationship_type: RelationshipType
    reason: str | None = None


class UncertaintyDetails(BaseModel):
    is_uncertain: bool
    level: UncertaintyLevel
    markers: list[str] = Field(default_factory=list)
    reason: str | None = None


class MemorySearchHit(BaseModel):
    memory: MemoryRead
    normalized_entity_match: bool
    normalized_predicate_match: bool
    semantic_similarity: float
    hybrid_score: float
    match_type: str
    contradiction_proven: bool = False
    match_note: str


class ExtractedFactRead(BaseModel):
    subject: str
    normalized_subject: str
    predicate: str
    normalized_predicate: str
    value: Any
    previous_value: Any = None
    statement: str
    context: dict[str, Any]
    scope: str | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    evidence_quote: str
    evidence_grounded: bool
    event_type: FactEventType
    negated: bool
    uncertainty: UncertaintyDetails
    confidence: float
    related_entities: list[str]
    dependencies: list[ExtractedDependency]
    source_reference: dict[str, Any] | None = None
    candidate_memories: list[MemorySearchHit] = Field(default_factory=list)


class ExtractionTelemetry(BaseModel):
    provider: str
    model: str
    latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ExtractMemoriesResponse(BaseModel):
    workspace_id: uuid.UUID
    source_id: uuid.UUID | None = None
    facts: list[ExtractedFactRead]
    extraction_notes: str | None = None
    telemetry: ExtractionTelemetry


class MemorySearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]
    subject: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
    ] = None
    predicate: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
    ] = None
    scope: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ] = None
    context: dict[str, Any] | None = None
    statuses: list[MemoryStatus] | None = None
    min_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    valid_at: datetime | None = None
    recorded_at: datetime | None = None
    min_similarity: float = Field(default=0.0, ge=-1.0, le=1.0)
    top_k: int = Field(default=10, ge=1, le=100)


class SearchTelemetry(BaseModel):
    embedding_provider: str
    embedding_model: str
    embedding_dimension: int
    latency_ms: float


class MemorySearchResponse(BaseModel):
    workspace_id: uuid.UUID
    normalized_subject: str | None = None
    normalized_predicate: str | None = None
    results: list[MemorySearchHit]
    telemetry: SearchTelemetry
