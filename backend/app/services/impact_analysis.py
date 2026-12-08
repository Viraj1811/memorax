"""Dependency impact analysis service backed by PostgreSQL relationships and NetworkX."""

from __future__ import annotations

import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import networkx as nx
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.memory import Memory, MemoryStatus
from app.models.memory_relationship import (
    ImpactEvent,
    ImpactPriority,
    ImpactStatus,
    MemoryRelationship,
    RelationshipProvenance,
    RelationshipType,
)
from app.schemas.graph import ImpactAnalysisResponse, ImpactedMemoryItem

# Propagation direction relative to stored (source_memory_id -> target_memory_id):
# - DEPENDS_ON / DERIVED_FROM / REQUIRES: source relies on target, so changes to target
#   impact source.
# - SUPPORTS: source provides evidence/support for target, so changes to source impact target.
REVERSE_PROPAGATION_TYPES: frozenset[RelationshipType] = frozenset(
    {
        RelationshipType.DEPENDS_ON,
        RelationshipType.DERIVED_FROM,
        RelationshipType.REQUIRES,
    }
)
FORWARD_PROPAGATION_TYPES: frozenset[RelationshipType] = frozenset(
    {
        RelationshipType.SUPPORTS,
    }
)
DEPENDENCY_PROPAGATION_TYPES: frozenset[RelationshipType] = (
    REVERSE_PROPAGATION_TYPES | FORWARD_PROPAGATION_TYPES
)
DEPENDENCY_PROPAGATION_VALUES: tuple[str, ...] = tuple(
    rt.value for rt in DEPENDENCY_PROPAGATION_TYPES
)
REVERSE_PROPAGATION_VALUES: frozenset[str] = frozenset(
    rt.value for rt in REVERSE_PROPAGATION_TYPES
)

REVALIDATABLE_STATUSES: frozenset[str] = frozenset(
    {
        MemoryStatus.ACTIVE.value,
        MemoryStatus.DISPUTED.value,
        MemoryStatus.PENDING_REVIEW.value,
    }
)


@dataclass(frozen=True, slots=True)
class ImpactPriorityConfig:
    """Configurable rule weights and thresholds for dependency review priorities."""

    critical_actions: frozenset[str] = field(
        default_factory=lambda: frozenset({"INVALIDATE", "INVALIDATED", "REPLACE"})
    )
    invalidation_actions: frozenset[str] = field(
        default_factory=lambda: frozenset({"INVALIDATE", "INVALIDATED"})
    )
    critical_scopes: frozenset[str] = field(
        default_factory=lambda: frozenset({"production", "prod", "global", "security", "auth"})
    )
    high_confidence_threshold: float = 0.80
    critical_score_threshold: int = 5
    high_score_threshold: int = 3
    medium_score_threshold: int = 2
    max_traversal_depth: int = 10


class ImpactAnalysisService:
    """Traverses persisted dependency relationships with NetworkX to compute and record impact."""

    def __init__(self, priority_config: ImpactPriorityConfig | None = None) -> None:
        self._config = priority_config or ImpactPriorityConfig()

    def build_propagation_graph(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
    ) -> tuple[nx.DiGraph, dict[str, Memory]]:
        """Load workspace memories and build a directed impact propagation graph."""
        memories = list(
            session.scalars(
                select(Memory).where(Memory.workspace_id == workspace_id)
            ).all()
        )
        memory_map: dict[str, Memory] = {str(m.id): m for m in memories}

        graph = nx.DiGraph()
        for mem_id_str, mem in memory_map.items():
            graph.add_node(
                mem_id_str,
                subject=mem.subject,
                predicate=mem.predicate,
                scope=mem.scope,
                status=mem.status,
                confidence=mem.confidence,
            )

        relationships = list(
            session.scalars(
                select(MemoryRelationship).where(
                    MemoryRelationship.workspace_id == workspace_id,
                    MemoryRelationship.relationship_type.in_(DEPENDENCY_PROPAGATION_VALUES),
                )
            ).all()
        )

        for rel in relationships:
            src_str = str(rel.source_memory_id)
            tgt_str = str(rel.target_memory_id)
            if src_str not in memory_map or tgt_str not in memory_map:
                continue

            rel_type_val = str(rel.relationship_type)
            prov_val = str(rel.provenance_kind)
            if rel_type_val in REVERSE_PROPAGATION_VALUES:
                upstream, downstream = tgt_str, src_str
            else:
                upstream, downstream = src_str, tgt_str

            edge_payload = {
                "relationship_id": str(rel.id),
                "relationship_type": rel_type_val,
                "provenance_kind": prov_val,
                "evidence_quote": rel.evidence_quote,
                "description": rel.description,
                "confidence": rel.confidence,
                "stored_source_memory_id": src_str,
                "stored_target_memory_id": tgt_str,
                "from_memory_id": upstream,
                "to_memory_id": downstream,
            }
            # Preserve the highest-confidence verified edge if multiple dependency edges match.
            existing = graph.get_edge_data(upstream, downstream)
            if existing is None or (
                prov_val == RelationshipProvenance.VERIFIED.value
                and existing.get("provenance_kind") != RelationshipProvenance.VERIFIED.value
            ) or (
                existing.get("provenance_kind") == prov_val
                and rel.confidence > float(existing.get("confidence", 0.0))
            ):
                graph.add_edge(upstream, downstream, **edge_payload)

        return graph, memory_map

    def analyze_impact(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
        trigger_action: str = "SIMULATED",
        max_depth: int | None = None,
    ) -> ImpactAnalysisResponse:
        """Analyze direct and indirect dependency impacts without mutating memory state."""
        graph, memory_map = self.build_propagation_graph(session, workspace_id=workspace_id)
        trigger_key = str(memory_id)
        trigger_memory = memory_map.get(trigger_key)
        if trigger_memory is None:
            raise NotFoundError(f"Memory '{memory_id}' was not found.", code="memory_not_found")

        effective_max_depth = max_depth or self._config.max_traversal_depth
        impacted_items, cycle_paths = self._traverse_impact(
            graph=graph,
            memory_map=memory_map,
            trigger_memory=trigger_memory,
            trigger_action=trigger_action,
            max_depth=effective_max_depth,
        )

        persisted_event_ids = list(
            session.scalars(
                select(ImpactEvent.id)
                .where(
                    ImpactEvent.workspace_id == workspace_id,
                    ImpactEvent.trigger_memory_id == memory_id,
                )
                .order_by(ImpactEvent.created_at.desc())
            ).all()
        )

        direct_count = sum(1 for item in impacted_items if item.is_direct)
        indirect_count = sum(1 for item in impacted_items if not item.is_direct)

        return ImpactAnalysisResponse(
            workspace_id=workspace_id,
            trigger_memory_id=trigger_memory.id,
            trigger_subject=trigger_memory.subject,
            trigger_predicate=trigger_memory.predicate,
            trigger_action=trigger_action,
            cycle_detected=bool(cycle_paths),
            cycle_paths=cycle_paths,
            direct_impact_count=direct_count,
            indirect_impact_count=indirect_count,
            impacted_memories=impacted_items,
            persisted_event_ids=persisted_event_ids,
        )

    def propagate_impact(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        trigger_memory: Memory,
        trigger_action: str,
        max_depth: int | None = None,
        commit: bool = False,
    ) -> list[ImpactEvent]:
        """Mark dependent memories for revalidation and record auditable ImpactEvent rows."""
        graph, memory_map = self.build_propagation_graph(session, workspace_id=workspace_id)
        trigger_key = str(trigger_memory.id)
        if trigger_key not in memory_map:
            return []

        effective_max_depth = max_depth or self._config.max_traversal_depth
        impacted_items, _ = self._traverse_impact(
            graph=graph,
            memory_map=memory_map,
            trigger_memory=trigger_memory,
            trigger_action=trigger_action,
            max_depth=effective_max_depth,
        )
        if not impacted_items:
            return []

        now = datetime.now(UTC)
        created_events: list[ImpactEvent] = []
        for item in impacted_items:
            affected = memory_map[str(item.affected_memory_id)]
            can_revalidate = affected.status in REVALIDATABLE_STATUSES
            if can_revalidate:
                session.execute(
                    update(Memory)
                    .where(
                        Memory.id == affected.id,
                        Memory.workspace_id == workspace_id,
                    )
                    .values(
                        needs_revalidation=True,
                        revalidation_reason=item.explanation,
                        revalidation_requested_at=now,
                    )
                )

            event = ImpactEvent(
                workspace_id=workspace_id,
                trigger_memory_id=trigger_memory.id,
                trigger_version_number=trigger_memory.current_version_number,
                trigger_action=trigger_action,
                affected_memory_id=affected.id,
                impact_depth=item.impact_depth,
                is_direct=item.is_direct,
                priority=item.priority.value,
                relationship_path=item.relationship_path,
                explanation=item.explanation,
                marked_for_revalidation=can_revalidate,
                status=ImpactStatus.OPEN.value,
            )
            session.add(event)
            created_events.append(event)

        session.flush()
        if commit:
            session.commit()
        return created_events

    def list_impact_events(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        trigger_memory_id: uuid.UUID | None = None,
        affected_memory_id: uuid.UUID | None = None,
        priority: ImpactPriority | None = None,
        status: ImpactStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ImpactEvent], int]:
        """List workspace-scoped auditable impact events."""
        conditions: list[Any] = [ImpactEvent.workspace_id == workspace_id]
        if trigger_memory_id is not None:
            conditions.append(ImpactEvent.trigger_memory_id == trigger_memory_id)
        if affected_memory_id is not None:
            conditions.append(ImpactEvent.affected_memory_id == affected_memory_id)
        if priority is not None:
            conditions.append(ImpactEvent.priority == priority.value)
        if status is not None:
            conditions.append(ImpactEvent.status == status.value)

        total = int(
            session.scalar(select(func.count(ImpactEvent.id)).where(*conditions)) or 0
        )
        rows = list(
            session.scalars(
                select(ImpactEvent)
                .where(*conditions)
                .order_by(ImpactEvent.created_at.desc(), ImpactEvent.impact_depth.asc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return rows, total

    def _traverse_impact(
        self,
        *,
        graph: nx.DiGraph,
        memory_map: dict[str, Memory],
        trigger_memory: Memory,
        trigger_action: str,
        max_depth: int,
    ) -> tuple[list[ImpactedMemoryItem], list[list[str]]]:
        trigger_key = str(trigger_memory.id)
        reachable_nodes = nx.descendants(graph, trigger_key) | {trigger_key}
        subgraph = graph.subgraph(reachable_nodes)
        cycle_paths: list[list[str]] = []
        for cycle in nx.simple_cycles(subgraph):
            if cycle:
                cycle_paths.append([*cycle, cycle[0]])
        cycle_paths.sort(key=lambda path: (len(path), path))

        visited: set[str] = {trigger_key}
        queue: deque[tuple[str, int, list[dict[str, Any]]]] = deque([(trigger_key, 0, [])])
        impacted: list[ImpactedMemoryItem] = []

        while queue:
            current_key, depth, path = queue.popleft()
            if depth >= max_depth:
                continue

            # Deterministic neighbor ordering ensures reproducible impact outputs and audit trails.
            neighbors = sorted(graph.successors(current_key))
            for next_key in neighbors:
                if next_key in visited:
                    continue
                visited.add(next_key)
                edge_data = dict(graph.get_edge_data(current_key, next_key) or {})
                next_depth = depth + 1
                next_path = [*path, edge_data]
                affected = memory_map[next_key]
                priority = self._compute_priority(
                    affected=affected,
                    depth=next_depth,
                    trigger_action=trigger_action,
                    path=next_path,
                )
                explanation = self._build_explanation(
                    memory_map=memory_map,
                    trigger_memory=trigger_memory,
                    trigger_action=trigger_action,
                    affected=affected,
                    depth=next_depth,
                    path=next_path,
                )
                impacted.append(
                    ImpactedMemoryItem(
                        affected_memory_id=affected.id,
                        subject=affected.subject,
                        predicate=affected.predicate,
                        statement=affected.statement,
                        status=affected.status,
                        confidence=affected.confidence,
                        impact_depth=next_depth,
                        is_direct=next_depth == 1,
                        priority=priority,
                        needs_revalidation=affected.status in REVALIDATABLE_STATUSES,
                        relationship_path=next_path,
                        explanation=explanation,
                    )
                )
                queue.append((next_key, next_depth, next_path))

        priority_rank = {
            ImpactPriority.CRITICAL: 0,
            ImpactPriority.HIGH: 1,
            ImpactPriority.MEDIUM: 2,
            ImpactPriority.LOW: 3,
        }
        impacted.sort(
            key=lambda item: (priority_rank[item.priority], item.impact_depth, item.subject)
        )
        return impacted, cycle_paths

    def _compute_priority(
        self,
        *,
        affected: Memory,
        depth: int,
        trigger_action: str,
        path: list[dict[str, Any]],
    ) -> ImpactPriority:
        cfg = self._config
        normalized_action = trigger_action.upper()
        score = 0
        if normalized_action in cfg.invalidation_actions:
            score += 3
        elif normalized_action in cfg.critical_actions:
            score += 2
        else:
            score += 1

        if depth == 1:
            score += 2
        elif depth == 2:
            score += 1

        if (affected.scope or "").lower() in cfg.critical_scopes:
            score += 1

        all_verified = all(
            step.get("provenance_kind") == RelationshipProvenance.VERIFIED.value
            for step in path
        )
        if all_verified and affected.confidence >= cfg.high_confidence_threshold:
            score += 1

        if score >= cfg.critical_score_threshold:
            return ImpactPriority.CRITICAL
        if score >= cfg.high_score_threshold:
            return ImpactPriority.HIGH
        if score >= cfg.medium_score_threshold:
            return ImpactPriority.MEDIUM
        return ImpactPriority.LOW

    def _build_explanation(
        self,
        *,
        memory_map: dict[str, Memory],
        trigger_memory: Memory,
        trigger_action: str,
        affected: Memory,
        depth: int,
        path: list[dict[str, Any]],
    ) -> str:
        trigger_label = f"{trigger_memory.subject}.{trigger_memory.predicate}"
        affected_label = f"{affected.subject}.{affected.predicate}"
        if depth == 1 and path:
            step = path[0]
            rel_type = step.get("relationship_type", "DEPENDS_ON")
            prov = step.get("provenance_kind", RelationshipProvenance.VERIFIED.value)
            evidence = step.get("evidence_quote") or step.get("description")
            suffix = f" Evidence: {evidence}" if evidence else ""
            return (
                f"Direct {rel_type} impact ({prov}): '{affected_label}' is linked to "
                f"'{trigger_label}' after {trigger_action.upper()}.{suffix}"
            )

        chain_parts: list[str] = []
        for step in path:
            src_mem = memory_map.get(step.get("from_memory_id", ""))
            tgt_mem = memory_map.get(step.get("to_memory_id", ""))
            src_name = (
                f"{src_mem.subject}.{src_mem.predicate}"
                if src_mem
                else step.get("from_memory_id", "?")
            )
            tgt_name = (
                f"{tgt_mem.subject}.{tgt_mem.predicate}"
                if tgt_mem
                else step.get("to_memory_id", "?")
            )
            rel_type = step.get("relationship_type", "DEPENDS_ON")
            chain_parts.append(f"'{src_name}' -[{rel_type}]-> '{tgt_name}'")
        chain_text = "; ".join(chain_parts)
        return (
            f"Indirect {depth}-hop impact after {trigger_action.upper()} on '{trigger_label}': "
            f"'{affected_label}' reached via {chain_text}."
        )
