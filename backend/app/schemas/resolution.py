"""Pydantic schemas for conflict analysis, transactional ingestion, and manual review."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models.conflict import (
    ConflictSeverity,
    ConflictType,
    ResolutionAction,
)
from app.schemas.extraction import FactEventType, UncertaintyLevel
from app.schemas.memory import (
    ConflictRead,
    MemoryDetailRead,
    MemoryRead,
    ResolutionEventRead,
    SourceInput,
)

ShortLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
MediumLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class LLMResolutionProposal(BaseModel):
    """Structured decision proposal returned by the LLM (never executed directly)."""

    proposed_decision: Literal[
        "CREATE", "MERGE", "REPLACE", "MODIFY", "COEXIST", "REJECT", "FLAG_FOR_REVIEW"
    ]
    detected_conflict_type: ConflictType = ConflictType.NONE
    severity: ConflictSeverity = ConflictSeverity.LOW
    semantic_assessment: float = Field(default=0.8, ge=0.0, le=1.0)
    rationale: str = Field(min_length=1)


class StructuredFactInput(BaseModel):
    """Optional pre-structured fact input for direct ingestion or conflict analysis."""

    model_config = ConfigDict(extra="forbid")

    subject: MediumLabel
    predicate: MediumLabel
    value: Any
    previous_value: Any = None
    statement: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)
    ]
    context: dict[str, Any] = Field(default_factory=dict)
    scope: ShortLabel | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    evidence_quote: str | None = None
    evidence_grounded: bool = True
    event_type: FactEventType = "assertion"
    negated: bool = False
    is_uncertain: bool = False
    uncertainty_level: UncertaintyLevel = "certain"
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    related_entities: list[str] = Field(default_factory=list)
    dependencies: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_value(self) -> StructuredFactInput:
        if self.value is None:
            raise ValueError("value must not be null (use 'unknown' if unknown)")
        return self


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)
    ] = None
    facts: list[StructuredFactInput] | None = None
    source: SourceInput
    reference_date: date | None = None
    idempotency_key: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
    ] = None
    use_llm_analysis: bool = True

    @model_validator(mode="after")
    def _require_text_or_facts(self) -> IngestRequest:
        if self.text is None and not self.facts:
            raise ValueError("Provide either 'text' or a non-empty 'facts' list.")
        return self


class ConflictAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)
    ] = None
    facts: list[StructuredFactInput] | None = None
    source: SourceInput | None = None
    reference_date: date | None = None
    use_llm_analysis: bool = True

    @model_validator(mode="after")
    def _require_text_or_facts(self) -> ConflictAnalyzeRequest:
        if self.text is None and not self.facts:
            raise ValueError("Provide either 'text' or a non-empty 'facts' list.")
        return self


class ConfidenceBreakdownRead(BaseModel):
    score: float
    is_calibrated_probability: Literal[False] = False
    scoring_note: str
    components: dict[str, float]
    weights: dict[str, float]
    supporting_factors: list[str]
    penalties: list[str]


class ConflictAnalysisItem(BaseModel):
    incoming_fact: dict[str, Any]
    existing_memory_ids: list[uuid.UUID]
    candidate_memories: list[MemoryRead]
    detected_conflict_type: ConflictType
    severity: ConflictSeverity
    proposed_decision: ResolutionAction
    validated_decision: ResolutionAction
    validator_verdict: str
    applicable_rules: list[str]
    confidence_estimate: ConfidenceBreakdownRead
    supporting_evidence: list[dict[str, Any]]
    conflicting_evidence: list[dict[str, Any]]
    explanation: str


class ConflictAnalyzeResponse(BaseModel):
    workspace_id: uuid.UUID
    analyses: list[ConflictAnalysisItem]


class IngestedFactOutcome(BaseModel):
    decision: ResolutionAction
    proposed_decision: ResolutionAction
    validator_verdict: str
    detected_conflict_type: ConflictType
    applicable_rules: list[str]
    confidence_estimate: ConfidenceBreakdownRead
    explanation: str
    memory: MemoryDetailRead | None = None
    conflict: ConflictRead | None = None
    resolution_event: ResolutionEventRead


class IngestMemoriesResponse(BaseModel):
    workspace_id: uuid.UUID
    source_id: uuid.UUID
    idempotent_replay: bool = False
    outcomes: list[IngestedFactOutcome]


class ConflictResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution_action: Literal["REPLACE", "MODIFY", "COEXIST", "REJECT", "APPROVE", "DISMISS"]
    resolution_notes: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    reviewer_id: ShortLabel | None = None
    override_statement: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)
    ] = None
    override_value: Any = None


class ConflictResolveResponse(BaseModel):
    conflict: ConflictRead
    resolution_event: ResolutionEventRead
    affected_memory: MemoryDetailRead | None = None
