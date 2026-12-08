"""Knowledge graph service backed by PostgreSQL tables and NetworkX."""

from __future__ import annotations

import uuid
from collections import deque
from datetime import datetime
from typing import Any, Literal

import networkx as nx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models.memory import Memory, MemoryVersion
from app.models.memory_relationship import (
    MemoryRelationship,
    RelationshipProvenance,
    RelationshipType,
)
from app.models.source import Source
from app.repositories.base import as_utc
from app.repositories.memories import MemoryRepository
from app.schemas.graph import (
    GraphNeighborsResponse,
    GraphSummary,
    KnowledgeGraphResponse,
    ReactFlowEdge,
    ReactFlowNode,
    ReactFlowPosition,
)


class KnowledgeGraphService:
    """Builds filtered React Flow knowledge graphs and neighbor subgraphs using NetworkX."""

    def __init__(self) -> None:
        self._memories = MemoryRepository()

    def get_graph(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        context: str | None = None,
        relationship_types: list[RelationshipType] | None = None,
        statuses: list[str] | None = None,
        valid_at: datetime | None = None,
        known_at: datetime | None = None,
        include_entities: bool = True,
        include_versions: bool = True,
        include_sources: bool = True,
        include_contexts: bool = True,
    ) -> KnowledgeGraphResponse:
        """Build a workspace-scoped React Flow knowledge graph with structured filters."""
        memories = self._load_filtered_memories(
            session,
            workspace_id=workspace_id,
            context=context,
            statuses=statuses,
            valid_at=valid_at,
            known_at=known_at,
        )
        memory_map: dict[uuid.UUID, Memory] = {m.id: m for m in memories}

        rel_conditions: list[Any] = [MemoryRelationship.workspace_id == workspace_id]
        if relationship_types:
            rel_conditions.append(
                MemoryRelationship.relationship_type.in_([rt.value for rt in relationship_types])
            )
        relationships = [
            rel
            for rel in session.scalars(select(MemoryRelationship).where(*rel_conditions)).all()
            if rel.source_memory_id in memory_map and rel.target_memory_id in memory_map
        ]

        versions_by_memory: dict[uuid.UUID, list[MemoryVersion]] = {}
        if include_versions and memory_map:
            ver_stmt = select(MemoryVersion).where(
                MemoryVersion.workspace_id == workspace_id,
                MemoryVersion.memory_id.in_(list(memory_map.keys())),
            )
            if known_at is not None:
                ver_stmt = ver_stmt.where(MemoryVersion.recorded_at <= as_utc(known_at))
            ver_stmt = ver_stmt.order_by(MemoryVersion.version_number.asc())
            for ver in session.scalars(ver_stmt).all():
                versions_by_memory.setdefault(ver.memory_id, []).append(ver)

        source_ids: set[uuid.UUID] = {m.latest_source_id for m in memories}
        for ver_list in versions_by_memory.values():
            for ver in ver_list:
                source_ids.add(ver.source_id)
        for rel in relationships:
            if rel.created_by_source_id is not None:
                source_ids.add(rel.created_by_source_id)

        sources_map: dict[uuid.UUID, Source] = {}
        if include_sources and source_ids:
            sources = list(
                session.scalars(
                    select(Source).where(
                        Source.workspace_id == workspace_id,
                        Source.id.in_(list(source_ids)),
                    )
                ).all()
            )
            sources_map = {s.id: s for s in sources}

        return self._assemble_react_flow_graph(
            workspace_id=workspace_id,
            memories=memories,
            relationships=relationships,
            versions_by_memory=versions_by_memory,
            sources_map=sources_map,
            relationship_types_filter=relationship_types,
            include_entities=include_entities,
            include_versions=include_versions,
            include_sources=include_sources,
            include_contexts=include_contexts,
        )

    def get_neighbors(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        memory_id: uuid.UUID,
        depth: int = 1,
        direction: Literal["both", "incoming", "outgoing"] = "both",
        relationship_types: list[RelationshipType] | None = None,
        include_entities: bool = True,
        include_versions: bool = False,
        include_sources: bool = True,
        include_contexts: bool = False,
    ) -> GraphNeighborsResponse:
        """Traverse up to ``depth`` hops from ``memory_id`` safely handling cycles."""
        all_memories = list(
            session.scalars(select(Memory).where(Memory.workspace_id == workspace_id)).all()
        )
        memory_map: dict[uuid.UUID, Memory] = {m.id: m for m in all_memories}
        if memory_id not in memory_map:
            raise NotFoundError(f"Memory '{memory_id}' was not found.", code="memory_not_found")

        rel_conditions: list[Any] = [MemoryRelationship.workspace_id == workspace_id]
        if relationship_types:
            rel_conditions.append(
                MemoryRelationship.relationship_type.in_([rt.value for rt in relationship_types])
            )
        all_relationships = list(
            session.scalars(select(MemoryRelationship).where(*rel_conditions)).all()
        )

        nx_graph = nx.MultiDiGraph()
        for mem_id in memory_map:
            nx_graph.add_node(mem_id)
        for rel in all_relationships:
            if rel.source_memory_id in memory_map and rel.target_memory_id in memory_map:
                nx_graph.add_edge(rel.source_memory_id, rel.target_memory_id, rel_id=rel.id)

        visited: set[uuid.UUID] = {memory_id}
        queue: deque[tuple[uuid.UUID, int]] = deque([(memory_id, 0)])
        while queue:
            current_id, current_depth = queue.popleft()
            if current_depth >= depth:
                continue

            next_candidates: list[uuid.UUID] = []
            if direction in ("outgoing", "both"):
                next_candidates.extend(nx_graph.successors(current_id))
            if direction in ("incoming", "both"):
                next_candidates.extend(nx_graph.predecessors(current_id))

            for neighbor_id in sorted(set(next_candidates), key=str):
                if neighbor_id not in visited:
                    visited.add(neighbor_id)
                    queue.append((neighbor_id, current_depth + 1))

        selected_memories = sorted(
            [memory_map[mid] for mid in visited],
            key=lambda m: (m.subject, m.predicate, str(m.id)),
        )
        selected_relationships = [
            rel
            for rel in all_relationships
            if rel.source_memory_id in visited and rel.target_memory_id in visited
        ]
        neighbor_ids = sorted(
            [mid for mid in visited if mid != memory_id],
            key=str,
        )

        versions_by_memory: dict[uuid.UUID, list[MemoryVersion]] = {}
        if include_versions and visited:
            ver_rows = list(
                session.scalars(
                    select(MemoryVersion)
                    .where(
                        MemoryVersion.workspace_id == workspace_id,
                        MemoryVersion.memory_id.in_(list(visited)),
                    )
                    .order_by(MemoryVersion.version_number.asc())
                ).all()
            )
            for ver in ver_rows:
                versions_by_memory.setdefault(ver.memory_id, []).append(ver)

        source_ids: set[uuid.UUID] = {m.latest_source_id for m in selected_memories}
        for ver_list in versions_by_memory.values():
            for ver in ver_list:
                source_ids.add(ver.source_id)
        sources_map: dict[uuid.UUID, Source] = {}
        if include_sources and source_ids:
            sources_map = {
                s.id: s
                for s in session.scalars(
                    select(Source).where(
                        Source.workspace_id == workspace_id,
                        Source.id.in_(list(source_ids)),
                    )
                ).all()
            }

        assembled = self._assemble_react_flow_graph(
            workspace_id=workspace_id,
            memories=selected_memories,
            relationships=selected_relationships,
            versions_by_memory=versions_by_memory,
            sources_map=sources_map,
            relationship_types_filter=relationship_types,
            include_entities=include_entities,
            include_versions=include_versions,
            include_sources=include_sources,
            include_contexts=include_contexts,
        )
        return GraphNeighborsResponse(
            workspace_id=workspace_id,
            center_memory_id=memory_id,
            depth=depth,
            direction=direction,
            nodes=assembled.nodes,
            edges=assembled.edges,
            neighbor_memory_ids=neighbor_ids,
        )

    def _load_filtered_memories(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        context: str | None,
        statuses: list[str] | None,
        valid_at: datetime | None,
        known_at: datetime | None,
    ) -> list[Memory]:
        if valid_at is not None or known_at is not None:
            memories, _ = self._memories._list_memories_bitemporal(
                session,
                workspace_id=workspace_id,
                valid_at=as_utc(valid_at) if valid_at is not None else None,
                recorded_at=as_utc(known_at) if known_at is not None else None,
                status=None,
                subject=None,
                predicate=None,
                scope=None,
                min_confidence=None,
                source_type=None,
                search=None,
                limit=5000,
                offset=0,
            )
            if statuses:
                allowed_statuses = set(statuses)
                memories = [m for m in memories if m.status in allowed_statuses]
        else:
            conditions: list[Any] = [Memory.workspace_id == workspace_id]
            if statuses:
                conditions.append(Memory.status.in_(statuses))
            memories = list(
                session.scalars(
                    select(Memory)
                    .where(*conditions)
                    .order_by(Memory.subject.asc(), Memory.predicate.asc(), Memory.id.asc())
                ).all()
            )

        if context:
            needle = context.strip().lower()
            filtered: list[Memory] = []
            for mem in memories:
                if self._matches_context(mem, needle):
                    filtered.append(mem)
            return filtered
        return memories

    @staticmethod
    def _matches_context(memory: Memory, needle: str) -> bool:
        if memory.scope and needle in memory.scope.lower():
            return True
        for key, val in (memory.context or {}).items():
            if needle in str(key).lower() or needle in str(val).lower():
                return True
        return False

    def _assemble_react_flow_graph(
        self,
        *,
        workspace_id: uuid.UUID,
        memories: list[Memory],
        relationships: list[MemoryRelationship],
        versions_by_memory: dict[uuid.UUID, list[MemoryVersion]],
        sources_map: dict[uuid.UUID, Source],
        relationship_types_filter: list[RelationshipType] | None,
        include_entities: bool,
        include_versions: bool,
        include_sources: bool,
        include_contexts: bool,
    ) -> KnowledgeGraphResponse:
        nx_mem_graph = nx.DiGraph()
        for mem in memories:
            nx_mem_graph.add_node(str(mem.id))
        for rel in relationships:
            nx_mem_graph.add_edge(str(rel.source_memory_id), str(rel.target_memory_id))
        cycle_count = len(list(nx.simple_cycles(nx_mem_graph)))

        nodes: list[ReactFlowNode] = []
        edges: list[ReactFlowEdge] = []
        seen_entities: dict[str, int] = {}
        seen_contexts: dict[str, int] = {}
        seen_sources: dict[str, int] = {}
        version_idx = 0

        filter_set = set(relationship_types_filter) if relationship_types_filter else None
        # When caller filters by a specific relationship_type (e.g., DEPENDS_ON), only emit
        # matching structural edges (e.g., BELONGS_TO_CONTEXT) so edge filters remain exact.
        emit_structural_non_rel = filter_set is None
        emit_structural_context = (
            filter_set is None or RelationshipType.BELONGS_TO_CONTEXT in filter_set
        )

        verified_edges = 0
        ai_suggested_edges = 0

        for idx, mem in enumerate(memories):
            mem_node_id = f"memory:{mem.id}"
            nodes.append(
                ReactFlowNode(
                    id=mem_node_id,
                    type="memoryNode",
                    position=ReactFlowPosition(x=360.0, y=float(idx * 140)),
                    data={
                        "kind": "memory",
                        "memory_id": str(mem.id),
                        "subject": mem.subject,
                        "predicate": mem.predicate,
                        "statement": mem.statement,
                        "structured_value": mem.structured_value,
                        "scope": mem.scope,
                        "context": dict(mem.context),
                        "status": mem.status,
                        "confidence": mem.confidence,
                        "current_version_number": mem.current_version_number,
                        "needs_revalidation": mem.needs_revalidation,
                        "revalidation_reason": mem.revalidation_reason,
                        "valid_from": mem.valid_from.isoformat(),
                        "valid_to": mem.valid_to.isoformat() if mem.valid_to else None,
                        "recorded_at": mem.recorded_at.isoformat(),
                    },
                )
            )

            if include_entities and emit_structural_non_rel:
                entity_key = mem.subject
                if entity_key not in seen_entities:
                    ent_pos = len(seen_entities)
                    seen_entities[entity_key] = ent_pos
                    nodes.append(
                        ReactFlowNode(
                            id=f"entity:{entity_key}",
                            type="entityNode",
                            position=ReactFlowPosition(x=0.0, y=float(ent_pos * 120)),
                            data={"kind": "entity", "subject": entity_key, "label": entity_key},
                        )
                    )
                edges.append(
                    ReactFlowEdge(
                        id=f"edge:entity:{mem.id}:{entity_key}",
                        source=mem_node_id,
                        target=f"entity:{entity_key}",
                        label="ABOUT_ENTITY",
                        data={
                            "kind": "structural",
                            "relationship_type": "ABOUT_ENTITY",
                            "provenance_kind": RelationshipProvenance.VERIFIED.value,
                        },
                    )
                )

            if include_contexts and emit_structural_context and mem.scope:
                ctx_key = mem.scope
                if ctx_key not in seen_contexts:
                    ctx_pos = len(seen_contexts)
                    seen_contexts[ctx_key] = ctx_pos
                    nodes.append(
                        ReactFlowNode(
                            id=f"context:{ctx_key}",
                            type="contextNode",
                            position=ReactFlowPosition(x=180.0, y=float(ctx_pos * 120)),
                            data={"kind": "context", "scope": ctx_key, "label": ctx_key},
                        )
                    )
                edges.append(
                    ReactFlowEdge(
                        id=f"edge:context:{mem.id}:{ctx_key}",
                        source=mem_node_id,
                        target=f"context:{ctx_key}",
                        label=RelationshipType.BELONGS_TO_CONTEXT.value,
                        data={
                            "kind": "structural",
                            "relationship_type": RelationshipType.BELONGS_TO_CONTEXT.value,
                            "provenance_kind": RelationshipProvenance.VERIFIED.value,
                        },
                    )
                )

            if include_versions and emit_structural_non_rel:
                for ver in versions_by_memory.get(mem.id, []):
                    ver_node_id = f"version:{ver.id}"
                    nodes.append(
                        ReactFlowNode(
                            id=ver_node_id,
                            type="versionNode",
                            position=ReactFlowPosition(x=740.0, y=float(version_idx * 100)),
                            data={
                                "kind": "version",
                                "version_id": str(ver.id),
                                "memory_id": str(mem.id),
                                "version_number": ver.version_number,
                                "status": ver.status,
                                "statement": ver.statement,
                                "valid_from": ver.valid_from.isoformat(),
                                "valid_to": ver.valid_to.isoformat() if ver.valid_to else None,
                                "recorded_at": ver.recorded_at.isoformat(),
                                "superseded_at": (
                                    ver.superseded_at.isoformat() if ver.superseded_at else None
                                ),
                            },
                        )
                    )
                    version_idx += 1
                    edges.append(
                        ReactFlowEdge(
                            id=f"edge:version:{mem.id}:{ver.id}",
                            source=mem_node_id,
                            target=ver_node_id,
                            label=f"v{ver.version_number}",
                            data={
                                "kind": "structural",
                                "relationship_type": "HAS_VERSION",
                                "provenance_kind": RelationshipProvenance.VERIFIED.value,
                            },
                        )
                    )

            if include_sources and emit_structural_non_rel:
                src = sources_map.get(mem.latest_source_id)
                if src is not None:
                    src_key = str(src.id)
                    if src_key not in seen_sources:
                        src_pos = len(seen_sources)
                        seen_sources[src_key] = src_pos
                        nodes.append(
                            ReactFlowNode(
                                id=f"source:{src.id}",
                                type="sourceNode",
                                position=ReactFlowPosition(x=1080.0, y=float(src_pos * 120)),
                                data={
                                    "kind": "source",
                                    "source_id": str(src.id),
                                    "source_type": src.source_type,
                                    "source_identifier": src.source_identifier,
                                    "reliability": src.configured_reliability,
                                    "label": f"{src.source_type}:{src.source_identifier}",
                                },
                            )
                        )
                    edges.append(
                        ReactFlowEdge(
                            id=f"edge:source:{mem.id}:{src.id}",
                            source=mem_node_id,
                            target=f"source:{src.id}",
                            label="EVIDENCED_BY",
                            data={
                                "kind": "structural",
                                "relationship_type": "EVIDENCED_BY",
                                "provenance_kind": RelationshipProvenance.VERIFIED.value,
                            },
                        )
                    )

        for rel in relationships:
            rel_type_val = str(rel.relationship_type)
            prov_val = str(rel.provenance_kind)
            is_ai = prov_val == RelationshipProvenance.AI_SUGGESTED.value
            if is_ai:
                ai_suggested_edges += 1
            else:
                verified_edges += 1
            edges.append(
                ReactFlowEdge(
                    id=f"rel:{rel.id}",
                    source=f"memory:{rel.source_memory_id}",
                    target=f"memory:{rel.target_memory_id}",
                    label=rel_type_val,
                    animated=is_ai,
                    data={
                        "kind": "memory_relationship",
                        "relationship_id": str(rel.id),
                        "relationship_type": rel_type_val,
                        "provenance_kind": prov_val,
                        "is_ai_suggested": is_ai,
                        "confidence": rel.confidence,
                        "description": rel.description,
                        "evidence_quote": rel.evidence_quote,
                        "created_by_source_id": (
                            str(rel.created_by_source_id) if rel.created_by_source_id else None
                        ),
                    },
                )
            )

        summary = GraphSummary(
            total_nodes=len(nodes),
            total_edges=len(edges),
            memory_nodes=len(memories),
            entity_nodes=len(seen_entities),
            version_nodes=version_idx,
            source_nodes=len(seen_sources),
            context_nodes=len(seen_contexts),
            verified_edges=verified_edges,
            ai_suggested_edges=ai_suggested_edges,
            cycle_count=cycle_count,
        )
        return KnowledgeGraphResponse(
            workspace_id=workspace_id,
            nodes=nodes,
            edges=edges,
            summary=summary,
        )
