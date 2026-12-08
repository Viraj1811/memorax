"use client";

import "@xyflow/react/dist/style.css";

import {
  Background,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import { Activity, Network, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { PriorityBadge } from "@/components/ui/status-badge";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api-client";
import type {
  ImpactAnalysisResponse,
  KnowledgeGraphResponse,
  MemoryRead,
  MemoryStatus,
  RelationshipProvenance,
  RelationshipType,
} from "@/types/api";

const REL_TYPES: RelationshipType[] = [
  "DEPENDS_ON",
  "SUPPORTS",
  "CONTRADICTS",
  "SUPERSEDES",
  "DERIVED_FROM",
  "RELATED_TO",
  "BELONGS_TO_CONTEXT",
];

function nodeStyleForDto(
  dto: KnowledgeGraphResponse["nodes"][number],
  impactedIds: Set<string>,
  selectedNodeId: string | null,
): Record<string, string | number> {
  const memId = dto.data.memory_id as string | undefined;
  const isImpacted = memId ? impactedIds.has(memId) : false;
  const isSelected = dto.id === selectedNodeId;
  const status = dto.data.status as string | undefined;

  let borderColor = "#334155";
  let background = "#11131a";
  if (dto.type === "memoryNode") {
    if (isImpacted) {
      borderColor = "#f59e0b";
      background = "#291d09";
    } else if (status === "DISPUTED" || status === "INVALIDATED") {
      borderColor = "#ef4444";
      background = "#261013";
    } else if (status === "PENDING_REVIEW" || dto.data.needs_revalidation) {
      borderColor = "#f59e0b";
      background = "#231a09";
    } else if (status === "ACTIVE") {
      borderColor = "#10b981";
      background = "#0b1f18";
    }
  } else if (dto.type === "entityNode") {
    borderColor = "#6366f1";
    background = "#14162c";
  } else if (dto.type === "contextNode") {
    borderColor = "#0ea5e9";
    background = "#0d1b28";
  }

  return {
    border: `${isSelected ? 2.5 : 1.5}px solid ${isSelected ? "#6366f1" : borderColor}`,
    background,
    color: "#f8fafc",
    borderRadius: 8,
    padding: "8px 12px",
    fontSize: 12,
    minWidth: 160,
    boxShadow: isImpacted ? "0 0 0 2px rgba(245, 158, 11, 0.35)" : "none",
  };
}

function nodeLabelForDto(dto: KnowledgeGraphResponse["nodes"][number]): string {
  if (dto.type === "memoryNode") {
    return `${String(dto.data.subject)}.${String(dto.data.predicate)} (${String(dto.data.status)})`;
  }
  if (dto.type === "versionNode") {
    return `v${String(dto.data.version_number)} (${String(dto.data.status)})`;
  }
  return String(dto.data.label ?? dto.id);
}

function KnowledgeGraphContent({ apiKey }: { apiKey: string }) {
  const { notify } = useToast();
  const [graphData, setGraphData] = useState<KnowledgeGraphResponse | null>(null);
  const [memories, setMemories] = useState<MemoryRead[]>([]);
  const [impact, setImpact] = useState<ImpactAnalysisResponse | null>(null);

  const [contextFilter, setContextFilter] = useState("");
  const [relFilter, setRelFilter] = useState<RelationshipType | "">("");
  const [statusFilter, setStatusFilter] = useState<MemoryStatus | "">("");
  const [includeStructural, setIncludeStructural] = useState(false);

  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [showAddEdge, setShowAddEdge] = useState(false);
  const [srcMemId, setSrcMemId] = useState("");
  const [tgtMemId, setTgtMemId] = useState("");
  const [newRelType, setNewRelType] = useState<RelationshipType>("DEPENDS_ON");
  const [newProv, setNewProv] = useState<RelationshipProvenance>("VERIFIED");
  const [evidenceQuote, setEvidenceQuote] = useState("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadGraph = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [g, memRes] = await Promise.all([
        api.getGraph(apiKey, {
          context: contextFilter.trim() || undefined,
          relationship_type: relFilter ? [relFilter] : undefined,
          status: statusFilter ? [statusFilter] : undefined,
          include_entities: includeStructural,
          include_versions: false,
          include_sources: includeStructural,
          include_contexts: includeStructural,
        }),
        api.listMemories(apiKey, { limit: 100, offset: 0 }),
      ]);
      setGraphData(g);
      setMemories(memRes.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load knowledge graph.");
    } finally {
      setLoading(false);
    }
  }, [apiKey, contextFilter, relFilter, statusFilter, includeStructural]);

  useEffect(() => {
    void loadGraph();
  }, [loadGraph]);

  const impactedSet = new Set(
    impact?.impacted_memories.map((item) => item.affected_memory_id) ?? [],
  );

  const flowNodes: Node[] = (graphData?.nodes ?? []).map((dto) => ({
    id: dto.id,
    position: dto.position,
    data: { label: nodeLabelForDto(dto), raw: dto.data },
    style: nodeStyleForDto(dto, impactedSet, selectedNodeId),
  }));

  const flowEdges: Edge[] = (graphData?.edges ?? []).map((edge) => {
    const isAi = Boolean(edge.data.is_ai_suggested);
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      label: edge.label,
      animated: edge.animated,
      markerEnd: { type: MarkerType.ArrowClosed },
      style: {
        stroke: isAi ? "#f59e0b" : "#6366f1",
        strokeDasharray: isAi ? "5 5" : undefined,
      },
      labelStyle: { fill: "#cbd5e1", fontSize: 10 },
    };
  });

  const selectedDto = graphData?.nodes.find((n) => n.id === selectedNodeId) ?? null;
  const selectedMemoryId = selectedDto?.data.memory_id as string | undefined;
  const connectedEdges = (graphData?.edges ?? []).filter(
    (e) => e.source === selectedNodeId || e.target === selectedNodeId,
  );

  async function runImpactHighlight(memoryId: string) {
    try {
      const res = await api.analyzeImpact(apiKey, memoryId, { trigger_action: "SIMULATED" });
      setImpact(res);
      notify({
        kind: "info",
        title: `Highlighted ${res.impacted_memories.length} impacted memory node(s)`,
        description: `${res.direct_impact_count} direct · ${res.indirect_impact_count} indirect`,
      });
    } catch (err) {
      notify({
        kind: "error",
        title: "Impact highlight failed",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    }
  }

  async function handleCreateEdge(e: FormEvent) {
    e.preventDefault();
    if (!srcMemId || !tgtMemId || !evidenceQuote.trim()) {
      notify({
        kind: "warning",
        title: "Evidence required",
        description: "Select source & target memories and provide an evidence quote.",
      });
      return;
    }
    try {
      await api.createGraphRelationship(apiKey, {
        source_memory_id: srcMemId,
        target_memory_id: tgtMemId,
        relationship_type: newRelType,
        provenance_kind: newProv,
        evidence_quote: evidenceQuote.trim(),
      });
      notify({ kind: "success", title: "Relationship created" });
      setShowAddEdge(false);
      setEvidenceQuote("");
      await loadGraph();
    } catch (err) {
      notify({
        kind: "error",
        title: "Could not create relationship",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    }
  }

  async function handleDeleteEdge(relationshipId: string) {
    try {
      await api.deleteGraphRelationship(apiKey, relationshipId);
      notify({ kind: "success", title: "Relationship removed" });
      await loadGraph();
    } catch (err) {
      notify({
        kind: "error",
        title: "Delete failed",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold tracking-tight">Knowledge Graph</h1>
          <p className="text-sm text-muted-foreground">
            Interactive React Flow canvas backed by PostgreSQL relationships and NetworkX impact
            highlighting.
          </p>
        </div>
        <div className="flex gap-2">
          <Button size="sm" variant="outline" onClick={() => setShowAddEdge((v) => !v)}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            Add Relationship
          </Button>
          <Button size="sm" variant="outline" onClick={() => void loadGraph()}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
        </div>
      </div>

      {showAddEdge ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Create Evidence-Backed Relationship</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreateEdge} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Select
                aria-label="Source memory"
                value={srcMemId}
                onChange={(e) => setSrcMemId(e.target.value)}
                required
              >
                <option value="">Select source memory...</option>
                {memories.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.subject}.{m.predicate} ({m.scope})
                  </option>
                ))}
              </Select>
              <Select
                aria-label="Relationship type"
                value={newRelType}
                onChange={(e) => setNewRelType(e.target.value as RelationshipType)}
              >
                {REL_TYPES.map((rt) => (
                  <option key={rt} value={rt}>
                    {rt}
                  </option>
                ))}
              </Select>
              <Select
                aria-label="Target memory"
                value={tgtMemId}
                onChange={(e) => setTgtMemId(e.target.value)}
                required
              >
                <option value="">Select target memory...</option>
                {memories.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.subject}.{m.predicate} ({m.scope})
                  </option>
                ))}
              </Select>
              <Select
                aria-label="Provenance"
                value={newProv}
                onChange={(e) => setNewProv(e.target.value as RelationshipProvenance)}
              >
                <option value="VERIFIED">VERIFIED</option>
                <option value="AI_SUGGESTED">AI_SUGGESTED</option>
              </Select>
              <div className="sm:col-span-2 lg:col-span-3">
                <Input
                  placeholder="Evidence quote justifying this relationship (required)..."
                  value={evidenceQuote}
                  onChange={(e) => setEvidenceQuote(e.target.value)}
                  required
                />
              </div>
              <Button type="submit" size="sm">
                Save Edge
              </Button>
            </form>
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardContent className="flex flex-wrap items-center gap-3 pt-4 text-xs">
          <Input
            placeholder="Filter context/scope..."
            value={contextFilter}
            onChange={(e) => setContextFilter(e.target.value)}
            className="w-44"
          />
          <Select
            aria-label="Filter relationship type"
            value={relFilter}
            onChange={(e) => setRelFilter(e.target.value as RelationshipType | "")}
          >
            <option value="">All relationship types</option>
            {REL_TYPES.map((rt) => (
              <option key={rt} value={rt}>
                {rt}
              </option>
            ))}
          </Select>
          <Select
            aria-label="Filter node status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as MemoryStatus | "")}
          >
            <option value="">All statuses</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="DISPUTED">DISPUTED</option>
            <option value="PENDING_REVIEW">PENDING_REVIEW</option>
            <option value="HISTORICAL">HISTORICAL</option>
          </Select>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={includeStructural}
              onChange={(e) => setIncludeStructural(e.target.checked)}
            />
            <span>Show entity, context & source nodes</span>
          </label>
          {impact ? (
            <Button size="sm" variant="ghost" onClick={() => setImpact(null)}>
              Clear Impact Highlight ({impact.impacted_memories.length})
            </Button>
          ) : null}
        </CardContent>
      </Card>

      {error ? <ErrorState title="Could not load graph" message={error} onRetry={loadGraph} /> : null}

      {loading && !graphData ? (
        <LoadingState label="Building NetworkX & React Flow graph..." />
      ) : flowNodes.length === 0 ? (
        <EmptyState
          icon={Network}
          title="No graph nodes match these filters"
          description="Run the Guided Demo or adjust filters to visualize memory nodes and dependency edges."
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
          <Card className="overflow-hidden">
            <div className="h-[560px] w-full bg-[#090b10]">
              <ReactFlow
                nodes={flowNodes}
                edges={flowEdges}
                fitView
                onNodeClick={(_event, node) => setSelectedNodeId(node.id)}
              >
                <Background color="#1e293b" gap={20} />
                <Controls />
                <MiniMap
                  nodeColor="#4f46e5"
                  maskColor="rgba(9, 11, 16, 0.75)"
                  style={{ background: "#11131a" }}
                />
              </ReactFlow>
            </div>
          </Card>

          <Card className="h-fit">
            <CardHeader className="border-b py-3.5">
              <CardTitle className="text-sm">Inspector</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 pt-4 text-xs">
              {graphData ? (
                <div className="grid grid-cols-2 gap-2 rounded-md border bg-background p-2.5 font-mono text-[11px]">
                  <span>Nodes: {graphData.summary.total_nodes}</span>
                  <span>Edges: {graphData.summary.total_edges}</span>
                  <span>Verified: {graphData.summary.verified_edges}</span>
                  <span>AI-Suggested: {graphData.summary.ai_suggested_edges}</span>
                </div>
              ) : null}

              {!selectedDto ? (
                <p className="text-muted-foreground">
                  Click any node inside the React Flow canvas to inspect properties, edges, or
                  highlight downstream blast radius.
                </p>
              ) : (
                <div className="space-y-3">
                  <div>
                    <Badge variant="outline">{selectedDto.type}</Badge>
                    <p className="mt-1.5 font-mono font-medium text-foreground">
                      {nodeLabelForDto(selectedDto)}
                    </p>
                    {selectedDto.data.statement ? (
                      <p className="mt-1 text-muted-foreground">
                        {String(selectedDto.data.statement)}
                      </p>
                    ) : null}
                  </div>

                  {selectedMemoryId ? (
                    <Button
                      size="sm"
                      className="w-full"
                      onClick={() => void runImpactHighlight(selectedMemoryId)}
                    >
                      <Activity className="h-3.5 w-3.5" aria-hidden="true" />
                      Highlight Downstream Impact
                    </Button>
                  ) : null}

                  {connectedEdges.length > 0 ? (
                    <div className="space-y-2 border-t pt-3">
                      <p className="font-medium text-foreground">
                        Connected Edges ({connectedEdges.length})
                      </p>
                      {connectedEdges.map((edge) => {
                        const relId = edge.data.relationship_id as string | undefined;
                        return (
                          <div
                            key={edge.id}
                            className="flex items-start justify-between gap-2 rounded border bg-background p-2"
                          >
                            <div className="min-w-0">
                              <p className="font-mono font-medium">{edge.label}</p>
                              <p className="text-[11px] text-muted-foreground">
                                {String(edge.data.provenance_kind)}
                                {edge.data.evidence_quote
                                  ? ` · ${String(edge.data.evidence_quote)}`
                                  : ""}
                              </p>
                            </div>
                            {relId ? (
                              <button
                                type="button"
                                aria-label="Delete relationship"
                                onClick={() => void handleDeleteEdge(relId)}
                                className="rounded p-1 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                              >
                                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                            ) : null}
                          </div>
                        );
                      })}
                    </div>
                  ) : null}

                  {impact && impact.impacted_memories.length > 0 ? (
                    <div className="space-y-1.5 border-t pt-3">
                      <p className="font-medium text-foreground">
                        Impacted Dependents ({impact.impacted_memories.length})
                      </p>
                      {impact.impacted_memories.map((im) => (
                        <div key={im.affected_memory_id} className="rounded border bg-background p-2">
                          <div className="flex items-center justify-between gap-1">
                            <span className="font-mono font-medium">
                              {im.subject}.{im.predicate}
                            </span>
                            <PriorityBadge priority={im.priority} />
                          </div>
                          <p className="mt-1 text-[11px] text-muted-foreground">{im.explanation}</p>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}

export default function GraphPage() {
  return <AuthGuard>{(session) => <KnowledgeGraphContent apiKey={session.apiKey} />}</AuthGuard>;
}
