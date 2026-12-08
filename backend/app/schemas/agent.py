"""Pydantic schemas for the Phase 7 AI agent, chat, intent routing, and REST interfaces."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.extraction import LLMContextEntry
from app.schemas.graph import ImpactAnalysisResponse
from app.schemas.memory import (
    ConflictRead,
    ConversationRead,
    MessageRead,
    SourceInput,
)
from app.schemas.resolution import IngestMemoriesResponse, StructuredFactInput

ShortLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
MediumLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
NonEmptyText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)
]

AgentIntent = Literal[
    "QUESTION",
    "MEMORY_UPDATE",
    "HISTORICAL_QUERY",
    "CONFLICT_QUERY",
    "GRAPH_QUERY",
]

ClaimOrigin = Literal[
    "VERIFIED_EVIDENCE",
    "USER_PROVIDED_CLAIM",
    "DISPUTED_EVIDENCE",
    "AI_GENERATED_INFERENCE",
]

CertaintyLevel = Literal[
    "grounded",
    "partial",
    "disputed",
    "insufficient",
    "clarification_needed",
]


# ---------------------------------------------------------------------------
# LLM structured wire schemas (validated via Pydantic, never trusted raw)
# ---------------------------------------------------------------------------


class LLMIntentProposal(BaseModel):
    """Structured intent classification output from the configured LLM."""

    intent: AgentIntent = "QUESTION"
    subject: str | None = None
    predicate: str | None = None
    context: list[LLMContextEntry] = Field(default_factory=list)
    scope: str | None = None
    temporal_constraint_text: str | None = None
    asks_about_provenance: bool = False
    asks_about_impact: bool = False
    is_ambiguous: bool = False
    ambiguity_reason: str | None = None
    should_store_memory: bool = False
    confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    rationale: str = Field(default="Classified from user query.", min_length=1)


class LLMAgentAnswerProposal(BaseModel):
    """Structured grounded answer generated from untrusted retrieved evidence."""

    answer: str = Field(min_length=1)
    certainty_level: CertaintyLevel = "grounded"
    needs_clarification: bool = False
    clarification_question: str | None = None
    cited_memory_ids: list[str] = Field(default_factory=list)
    ai_inference_notes: str | None = None


# ---------------------------------------------------------------------------
# Pipeline trace, citations, and telemetry schemas
# ---------------------------------------------------------------------------


class IntentClassificationRead(BaseModel):
    intent: AgentIntent
    subject: str | None = None
    normalized_subject: str | None = None
    predicate: str | None = None
    normalized_predicate: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    scope: str | None = None
    temporal_constraint_text: str | None = None
    valid_at: datetime | None = None
    known_at: datetime | None = None
    asks_about_provenance: bool = False
    asks_about_impact: bool = False
    is_ambiguous: bool = False
    ambiguity_reason: str | None = None
    should_store_memory: bool = False
    confidence: float
    rationale: str


class EvidenceCitationRead(BaseModel):
    memory_id: uuid.UUID
    memory_version_id: uuid.UUID | None = None
    version_number: int
    subject: str
    predicate: str
    structured_value: Any
    statement: str
    scope: str
    context: dict[str, Any]
    status: str
    confidence: float
    needs_revalidation: bool = False
    claim_origin: ClaimOrigin
    valid_from: datetime
    valid_to: datetime | None = None
    recorded_at: datetime
    source_id: uuid.UUID | None = None
    source_type: str | None = None
    source_identifier: str | None = None
    evidence_quote: str | None = None
    configured_reliability: float | None = None
    rank_score: float
    semantic_similarity: float | None = None
    unresolved_conflicts: list[dict[str, Any]] = Field(default_factory=list)


class RetrievalPipelineTrace(BaseModel):
    intent_classification: IntentClassificationRead
    entities: list[str] = Field(default_factory=list)
    predicates: list[str] = Field(default_factory=list)
    context_filter: dict[str, Any] = Field(default_factory=dict)
    scope_filter: str | None = None
    valid_at: datetime | None = None
    known_at: datetime | None = None
    candidate_count: int = 0
    filtered_count: int = 0
    conflict_count: int = 0
    impact_count: int = 0
    prompt_injection_signals_neutralized: int = 0


class AgentTelemetryRead(BaseModel):
    provider: str
    model: str
    total_latency_ms: float
    llm_latency_ms: float
    retrieval_latency_ms: float
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    retrieved_count: int
    stored_count: int = 0


# ---------------------------------------------------------------------------
# Chat & Conversation API schemas
# ---------------------------------------------------------------------------


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: NonEmptyText
    conversation_id: uuid.UUID | None = None
    title: MediumLabel | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    scope: ShortLabel | None = None
    reference_time: datetime | None = None
    valid_at: datetime | None = None
    known_at: datetime | None = None
    store_mode: Literal["explicit_only", "never"] = "explicit_only"
    explicit_store: bool = False
    source: SourceInput | None = None
    use_llm: bool = True
    stream: bool = False
    top_k: int = Field(default=8, ge=1, le=25)


class ChatResponse(BaseModel):
    workspace_id: uuid.UUID
    conversation_id: uuid.UUID
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID
    intent: AgentIntent
    answer: str
    certainty_level: CertaintyLevel
    needs_clarification: bool
    clarification_question: str | None = None
    claims_summary: dict[str, int]
    ai_inference_notes: str | None = None
    citations: list[EvidenceCitationRead]
    conflicts: list[ConflictRead] = Field(default_factory=list)
    impact_analysis: ImpactAnalysisResponse | None = None
    ingested_result: IngestMemoriesResponse | None = None
    pipeline_trace: RetrievalPipelineTrace
    telemetry: AgentTelemetryRead


class ConversationListResponse(BaseModel):
    items: list[ConversationRead]
    total: int
    limit: int
    offset: int


class ConversationDetailResponse(BaseModel):
    conversation: ConversationRead
    messages: list[MessageRead]


# ---------------------------------------------------------------------------
# External AI Agent REST API schemas
# ---------------------------------------------------------------------------


class AgentMemoryIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: ShortLabel = "external_agent"
    text: NonEmptyText | None = None
    facts: list[StructuredFactInput] | None = None
    source: SourceInput
    claim_origin: Literal["VERIFIED_EVIDENCE", "USER_PROVIDED_CLAIM"] = "USER_PROVIDED_CLAIM"
    reference_date: date | None = None
    idempotency_key: Annotated[
        str | None, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
    ] = None
    use_llm_analysis: bool = True

    @model_validator(mode="after")
    def _require_text_or_facts(self) -> AgentMemoryIngestRequest:
        if self.text is None and not self.facts:
            raise ValueError("Provide either 'text' or a non-empty 'facts' list.")
        return self


class AgentMemoryIngestResponse(BaseModel):
    workspace_id: uuid.UUID
    agent_id: str
    claim_origin: Literal["VERIFIED_EVIDENCE", "USER_PROVIDED_CLAIM"]
    idempotent_replay: bool
    source_id: uuid.UUID
    summary: dict[str, int]
    outcomes: list[Any]
    telemetry: AgentTelemetryRead


class AgentRetrieveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: ShortLabel = "external_agent"
    query: NonEmptyText
    intent_override: AgentIntent | None = None
    subject: ShortLabel | None = None
    predicate: ShortLabel | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    scope: ShortLabel | None = None
    valid_at: datetime | None = None
    known_at: datetime | None = None
    reference_time: datetime | None = None
    include_conflicts: bool = True
    include_impact: bool = False
    use_llm_router: bool = False
    top_k: int = Field(default=10, ge=1, le=50)


class AgentRetrieveResponse(BaseModel):
    workspace_id: uuid.UUID
    agent_id: str
    query: str
    intent: AgentIntent
    certainty_level: CertaintyLevel
    needs_clarification: bool
    clarification_question: str | None = None
    claims_summary: dict[str, int]
    citations: list[EvidenceCitationRead]
    conflicts: list[ConflictRead] = Field(default_factory=list)
    impact_analysis: ImpactAnalysisResponse | None = None
    pipeline_trace: RetrievalPipelineTrace
    telemetry: AgentTelemetryRead
