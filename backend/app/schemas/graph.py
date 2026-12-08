"""Pydantic schemas for React Flow knowledge graph and dependency impact analysis."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.memory_relationship import (
    ImpactPriority,
    ImpactStatus,
    RelationshipProvenance,
    RelationshipType,
)
from app.schemas.memory import MemoryRelationshipCreate


class GraphRelationshipCreate(MemoryRelationshipCreate):
    """Graph relationship creation payload requiring explicit evidence/provenance."""

    @model_validator(mode="after")
    def _require_evidence(self) -> GraphRelationshipCreate:
        if (
            self.created_by_source_id is None
            and not self.evidence_quote
            and not self.description
        ):
            raise ValueError(
                "Do not invent dependencies without evidence: provide created_by_source_id, "
                "evidence_quote, or description."
            )
        return self


class ReactFlowPosition(BaseModel):
    x: float
    y: float


class ReactFlowNode(BaseModel):
    id: str
    type: str
    position: ReactFlowPosition
    data: dict[str, Any]


class ReactFlowEdge(BaseModel):
    id: str
    source: str
    target: str
    type: str = "smoothstep"
    label: str
    animated: bool = False
    data: dict[str, Any]


class GraphSummary(BaseModel):
    total_nodes: int
    total_edges: int
    memory_nodes: int
    entity_nodes: int
    version_nodes: int
    source_nodes: int
    context_nodes: int
    verified_edges: int
    ai_suggested_edges: int
    cycle_count: int = 0


class KnowledgeGraphResponse(BaseModel):
    workspace_id: uuid.UUID
    nodes: list[ReactFlowNode]
    edges: list[ReactFlowEdge]
    summary: GraphSummary


class GraphNeighborsResponse(BaseModel):
    workspace_id: uuid.UUID
    center_memory_id: uuid.UUID
    depth: int
    direction: Literal["both", "incoming", "outgoing"]
    nodes: list[ReactFlowNode]
    edges: list[ReactFlowEdge]
    neighbor_memory_ids: list[uuid.UUID]


class ImpactedMemoryItem(BaseModel):
    affected_memory_id: uuid.UUID
    subject: str
    predicate: str
    statement: str
    status: str
    confidence: float
    impact_depth: int
    is_direct: bool
    priority: ImpactPriority
    needs_revalidation: bool
    relationship_path: list[dict[str, Any]]
    explanation: str


class ImpactAnalysisResponse(BaseModel):
    workspace_id: uuid.UUID
    trigger_memory_id: uuid.UUID
    trigger_subject: str
    trigger_predicate: str
    trigger_action: str
    cycle_detected: bool
    cycle_paths: list[list[str]] = Field(default_factory=list)
    direct_impact_count: int
    indirect_impact_count: int
    impacted_memories: list[ImpactedMemoryItem]
    persisted_event_ids: list[uuid.UUID] = Field(default_factory=list)


class ImpactEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    trigger_memory_id: uuid.UUID
    trigger_version_number: int
    trigger_action: str
    affected_memory_id: uuid.UUID
    impact_depth: int
    is_direct: bool
    priority: ImpactPriority
    relationship_path: list[dict[str, Any]]
    explanation: str
    marked_for_revalidation: bool
    status: ImpactStatus
    created_at: datetime


class ImpactEventListResponse(BaseModel):
    items: list[ImpactEventRead]
    total: int
    limit: int
    offset: int


__all__ = [
    "GraphNeighborsResponse",
    "GraphRelationshipCreate",
    "GraphSummary",
    "ImpactAnalysisResponse",
    "ImpactEventListResponse",
    "ImpactEventRead",
    "ImpactedMemoryItem",
    "KnowledgeGraphResponse",
    "ReactFlowEdge",
    "ReactFlowNode",
    "ReactFlowPosition",
    "RelationshipProvenance",
    "RelationshipType",
]
