"use client";

import { Activity, AlertTriangle, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { MemoryStatusBadge, PriorityBadge } from "@/components/ui/status-badge";
import { ApiError, api } from "@/lib/api-client";
import type {
  ImpactAnalysisResponse,
  ImpactEventRead,
  ImpactPriority,
  ImpactStatus,
  MemoryRead,
} from "@/types/api";

function ImpactAnalysisContent({ apiKey }: { apiKey: string }) {
  const [memories, setMemories] = useState<MemoryRead[]>([]);
  const [selectedMemoryId, setSelectedMemoryId] = useState("");
  const [triggerAction, setTriggerAction] = useState("REPLACE");
  const [analysis, setAnalysis] = useState<ImpactAnalysisResponse | null>(null);
  const [events, setEvents] = useState<ImpactEventRead[]>([]);
  const [priorityFilter, setPriorityFilter] = useState<ImpactPriority | "">("");
  const [statusFilter, setStatusFilter] = useState<ImpactStatus | "">("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadBase = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [mems, evs] = await Promise.all([
        api.listMemories(apiKey, { limit: 100, offset: 0 }),
        api.listImpactEvents(apiKey, {
          priority: priorityFilter || undefined,
          status: statusFilter || undefined,
          limit: 50,
          offset: 0,
        }),
      ]);
      setMemories(mems.items);
      setEvents(evs.items);
      if (!selectedMemoryId && mems.items[0]) {
        setSelectedMemoryId(mems.items[0].id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load impact analysis data.");
    } finally {
      setLoading(false);
    }
  }, [apiKey, priorityFilter, statusFilter, selectedMemoryId]);

  useEffect(() => {
    void loadBase();
  }, [loadBase]);

  const runAnalysis = useCallback(async () => {
    if (!selectedMemoryId) return;
    setError(null);
    try {
      const res = await api.analyzeImpact(apiKey, selectedMemoryId, {
        trigger_action: triggerAction,
      });
      setAnalysis(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to compute impact analysis.");
    }
  }, [apiKey, selectedMemoryId, triggerAction]);

  useEffect(() => {
    if (selectedMemoryId) {
      void runAnalysis();
    }
  }, [selectedMemoryId, triggerAction, runAnalysis]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold tracking-tight">Impact Analysis</h1>
          <p className="text-sm text-muted-foreground">
            Trace direct and indirect dependency propagation paths and inspect auditable
            revalidation events.
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={() => void loadBase()}>
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Refresh
        </Button>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Dependency Blast Radius Simulator</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-3 text-xs">
          <Select
            aria-label="Target memory"
            value={selectedMemoryId}
            onChange={(e) => setSelectedMemoryId(e.target.value)}
            className="min-w-[260px] flex-1"
          >
            <option value="">Select a memory...</option>
            {memories.map((m) => (
              <option key={m.id} value={m.id}>
                {m.subject}.{m.predicate} ({m.scope}) — {m.status}
              </option>
            ))}
          </Select>
          <Select
            aria-label="Trigger action"
            value={triggerAction}
            onChange={(e) => setTriggerAction(e.target.value)}
          >
            <option value="REPLACE">REPLACE</option>
            <option value="MODIFY">MODIFY</option>
            <option value="INVALIDATE">INVALIDATE</option>
            <option value="SIMULATED">SIMULATED</option>
          </Select>
          <Button size="sm" onClick={() => void runAnalysis()} disabled={!selectedMemoryId}>
            <Activity className="h-3.5 w-3.5" aria-hidden="true" />
            Analyze Paths
          </Button>
        </CardContent>
      </Card>

      {error ? <ErrorState title="Impact analysis error" message={error} onRetry={loadBase} /> : null}

      {loading && !analysis ? (
        <LoadingState label="Analyzing workspace dependency graph..." />
      ) : analysis ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle className="text-lg">
                  Blast Radius: {analysis.trigger_subject}.{analysis.trigger_predicate}
                </CardTitle>
                <CardDescription>
                  Action: {analysis.trigger_action} · {analysis.direct_impact_count} direct ·{" "}
                  {analysis.indirect_impact_count} indirect dependent(s)
                </CardDescription>
              </div>
              {analysis.cycle_detected ? (
                <Badge variant="warning">
                  Cycle detected ({analysis.cycle_paths.length}) — safely bounded
                </Badge>
              ) : null}
            </div>
          </CardHeader>
          <CardContent>
            {analysis.cycle_detected ? (
              <div className="mb-4 flex items-start gap-2 rounded-md border border-warning/40 bg-warning/10 p-3 text-xs text-warning">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>
                  Graph cycle detected in reachable dependencies; NetworkX traversal terminated
                  without infinite loops.
                </span>
              </div>
            ) : null}

            {analysis.impacted_memories.length === 0 ? (
              <EmptyState
                icon={Activity}
                title="No downstream dependents"
                description="No DEPENDS_ON, DERIVED_FROM, REQUIRES, or SUPPORTS paths propagate from this memory."
              />
            ) : (
              <ul className="space-y-2.5 text-xs">
                {analysis.impacted_memories.map((item) => (
                  <li key={item.affected_memory_id} className="rounded-md border bg-background p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono font-medium text-foreground">
                          {item.subject}.{item.predicate}
                        </span>
                        <PriorityBadge priority={item.priority} />
                        <Badge variant="outline">
                          {item.is_direct ? "Direct (hop 1)" : `Indirect (hop ${item.impact_depth})`}
                        </Badge>
                        <MemoryStatusBadge status={item.status} />
                      </div>
                      {item.needs_revalidation ? (
                        <Badge variant="warning">Needs Revalidation</Badge>
                      ) : null}
                    </div>
                    <p className="mt-1.5 text-foreground">{item.statement}</p>
                    <p className="mt-1 text-muted-foreground">{item.explanation}</p>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader className="flex flex-wrap items-center justify-between gap-3 sm:flex-row">
          <div>
            <CardTitle className="text-lg">Persisted Impact Events ({events.length})</CardTitle>
            <CardDescription>
              Audit log generated automatically whenever memories are replaced, modified, or
              invalidated
            </CardDescription>
          </div>
          <div className="flex gap-2">
            <Select
              aria-label="Filter priority"
              value={priorityFilter}
              onChange={(e) => setPriorityFilter(e.target.value as ImpactPriority | "")}
            >
              <option value="">All priorities</option>
              <option value="CRITICAL">CRITICAL</option>
              <option value="HIGH">HIGH</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="LOW">LOW</option>
            </Select>
            <Select
              aria-label="Filter status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as ImpactStatus | "")}
            >
              <option value="">All statuses</option>
              <option value="OPEN">OPEN</option>
              <option value="REVIEWED">REVIEWED</option>
              <option value="DISMISSED">DISMISSED</option>
            </Select>
          </div>
        </CardHeader>
        <CardContent>
          {events.length === 0 ? (
            <EmptyState
              icon={Activity}
              title="No persisted impact events"
              description="Run the Guided Demo or update a depended-upon memory in Memory Explorer."
            />
          ) : (
            <ul className="space-y-2 text-xs">
              {events.map((ev) => (
                <li key={ev.id} className="rounded-md border bg-background p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <PriorityBadge priority={ev.priority} />
                      <Badge variant="outline">{ev.trigger_action} v{ev.trigger_version_number}</Badge>
                      <Badge variant="outline">Depth {ev.impact_depth}</Badge>
                      <Badge variant="secondary">{ev.status}</Badge>
                    </div>
                    <time className="font-mono text-[11px] text-muted-foreground">
                      {new Date(ev.created_at).toLocaleString()}
                    </time>
                  </div>
                  <p className="mt-1.5 text-foreground">{ev.explanation}</p>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default function ImpactPage() {
  return <AuthGuard>{(session) => <ImpactAnalysisContent apiKey={session.apiKey} />}</AuthGuard>;
}
