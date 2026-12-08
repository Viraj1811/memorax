"use client";

import { CheckCircle2, ShieldAlert } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import type { WorkspaceSession } from "@/components/auth/auth-provider";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select, Textarea } from "@/components/ui/input";
import { ConflictStatusBadge, MemoryStatusBadge } from "@/components/ui/status-badge";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api-client";
import type {
  ConflictAnalyzeResponse,
  ConflictRead,
  ConflictStatus,
  MemoryDetailRead,
} from "@/types/api";

type ResolutionChoice = "REPLACE" | "MODIFY" | "COEXIST" | "APPROVE" | "REJECT" | "DISMISS";

function ConflictCenterContent({ session }: { session: WorkspaceSession }) {
  const { notify } = useToast();
  const [conflicts, setConflicts] = useState<ConflictRead[]>([]);
  const [existingMap, setExistingMap] = useState<Record<string, MemoryDetailRead>>({});
  const [statusFilter, setStatusFilter] = useState<ConflictStatus | "">("OPEN");
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const limit = 10;
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Resolution state per conflict card
  const [notesByConflict, setNotesByConflict] = useState<Record<string, string>>({});
  const [resolvingId, setResolvingId] = useState<string | null>(null);

  // Dry-run conflict analyzer
  const [dryText, setDryText] = useState("");
  const [dryResult, setDryResult] = useState<ConflictAnalyzeResponse | null>(null);
  const [analyzing, setAnalyzing] = useState(false);

  const isAdmin = session.keyRole === "admin";

  const loadConflicts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listConflicts(session.apiKey, {
        status: statusFilter || undefined,
        limit,
        offset,
      });
      setConflicts(res.items);
      setTotal(res.total);

      const uniqueExistingIds = Array.from(new Set(res.items.map((c) => c.existing_memory_id)));
      const loadedPairs = await Promise.all(
        uniqueExistingIds.map(async (id) => {
          try {
            const mem = await api.getMemory(session.apiKey, id);
            return [id, mem] as const;
          } catch {
            return null;
          }
        }),
      );
      const nextMap: Record<string, MemoryDetailRead> = {};
      for (const pair of loadedPairs) {
        if (pair) nextMap[pair[0]] = pair[1];
      }
      setExistingMap(nextMap);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load conflicts.");
    } finally {
      setLoading(false);
    }
  }, [session.apiKey, statusFilter, offset]);

  useEffect(() => {
    void loadConflicts();
  }, [loadConflicts]);

  async function handleResolve(conflictId: string, action: ResolutionChoice) {
    const notes = (notesByConflict[conflictId] ?? "").trim();
    if (!notes) {
      notify({
        kind: "warning",
        title: "Resolution notes required",
        description: "Enter an audit justification before resolving a conflict.",
      });
      return;
    }
    setResolvingId(conflictId);
    try {
      const res = await api.resolveConflict(session.apiKey, conflictId, {
        resolution_action: action,
        resolution_notes: notes,
        reviewer_id: session.keyPrefix,
      });
      notify({
        kind: "success",
        title: `Conflict resolved via ${action}`,
        description: res.resolution_event.explanation,
      });
      await loadConflicts();
    } catch (err) {
      notify({
        kind: "error",
        title: "Manual resolution failed",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    } finally {
      setResolvingId(null);
    }
  }

  async function handleDryRunAnalyze(e: FormEvent) {
    e.preventDefault();
    if (!dryText.trim()) return;
    setAnalyzing(true);
    try {
      const res = await api.analyzeConflicts(session.apiKey, {
        text: dryText.trim(),
        use_llm_analysis: false,
      });
      setDryResult(res);
    } catch (err) {
      notify({
        kind: "error",
        title: "Dry-run conflict analysis failed",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    } finally {
      setAnalyzing(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold tracking-tight">
            Conflict Resolution Center
          </h1>
          <p className="text-sm text-muted-foreground">
            Compare existing and incoming evidence side by side, review proposed decisions, and
            authorize manual resolutions.
          </p>
        </div>
        <Select
          aria-label="Filter conflict status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as ConflictStatus | "");
            setOffset(0);
          }}
        >
          <option value="OPEN">OPEN</option>
          <option value="RESOLVED">RESOLVED</option>
          <option value="DISMISSED">DISMISSED</option>
          <option value="">All statuses</option>
        </Select>
      </div>

      {!isAdmin ? (
        <div className="rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs text-warning">
          Connected with role <strong>{session.keyRole}</strong>. Resolving conflicts requires an{" "}
          <strong>admin</strong> API key.
        </div>
      ) : null}

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Dry-Run Conflict Analyzer</CardTitle>
          <CardDescription>
            Preview how incoming statements compare against stored memories without modifying the
            database. Requires Gemini configuration for NL extraction.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <form onSubmit={handleDryRunAnalyze} className="flex gap-2">
            <Input
              placeholder="e.g. auth_service switched to HS256 tokens in production."
              value={dryText}
              onChange={(e) => setDryText(e.target.value)}
            />
            <Button type="submit" size="sm" variant="outline" disabled={analyzing || !dryText.trim()}>
              {analyzing ? "Analyzing..." : "Analyze"}
            </Button>
          </form>
          {dryResult ? (
            <div className="space-y-2 text-xs">
              {dryResult.analyses.map((a, idx) => (
                <div key={idx} className="rounded-md border bg-background p-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="default">Proposed: {a.proposed_decision}</Badge>
                    <Badge variant="success">Validated: {a.validated_decision}</Badge>
                    <Badge variant="outline">{a.detected_conflict_type}</Badge>
                    <span className="font-mono text-muted-foreground">
                      Heuristic score {(a.confidence_estimate.score * 100).toFixed(0)}% (not
                      calibrated probability)
                    </span>
                  </div>
                  <p className="mt-1.5 text-foreground">{a.explanation}</p>
                </div>
              ))}
            </div>
          ) : null}
        </CardContent>
      </Card>

      {error ? (
        <ErrorState title="Could not load conflicts" message={error} onRetry={loadConflicts} />
      ) : null}

      {loading ? (
        <LoadingState label="Loading conflicts..." />
      ) : conflicts.length === 0 ? (
        <EmptyState
          icon={CheckCircle2}
          title="No conflicts matching filter"
          description="Your workspace has zero unresolved contradictions in this view."
        />
      ) : (
        <div className="space-y-4">
          {conflicts.map((conflict) => {
            const existing = existingMap[conflict.existing_memory_id];
            return (
              <Card key={conflict.id} className="border-destructive/30">
                <CardHeader className="border-b pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <ShieldAlert className="h-4 w-4 text-destructive" aria-hidden="true" />
                      <ConflictStatusBadge status={conflict.status} />
                      <Badge variant="destructive">{conflict.severity}</Badge>
                      <Badge variant="outline">{conflict.conflict_type}</Badge>
                      {conflict.proposed_action ? (
                        <Badge variant="default">Proposed: {conflict.proposed_action}</Badge>
                      ) : null}
                    </div>
                    <span className="font-mono text-xs text-muted-foreground">
                      Detected {new Date(conflict.detected_at).toLocaleString()}
                    </span>
                  </div>
                  <p className="pt-1 text-sm text-foreground">{conflict.reason}</p>
                </CardHeader>
                <CardContent className="space-y-4 pt-4 text-xs">
                  <div className="grid gap-4 md:grid-cols-2">
                    <div className="space-y-2 rounded-md border bg-background p-3.5">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-foreground">Existing Memory</span>
                        {existing ? <MemoryStatusBadge status={existing.status} /> : null}
                      </div>
                      {existing ? (
                        <>
                          <p className="font-mono text-primary">
                            {existing.subject}.{existing.predicate} ({existing.scope})
                          </p>
                          <p className="text-foreground">{existing.statement}</p>
                          <pre className="overflow-x-auto rounded bg-muted p-2 font-mono text-[11px]">
                            {JSON.stringify(existing.structured_value)}
                          </pre>
                          <p className="text-muted-foreground">
                            Confidence {(existing.confidence * 100).toFixed(0)}% · v
                            {existing.current_version_number}
                          </p>
                        </>
                      ) : (
                        <p className="font-mono text-muted-foreground">
                          Memory ID: {conflict.existing_memory_id}
                        </p>
                      )}
                    </div>

                    <div className="space-y-2 rounded-md border border-warning/40 bg-warning/5 p-3.5">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-foreground">Incoming Evidence</span>
                        {conflict.similarity_score !== null ? (
                          <Badge variant="outline">
                            Sim {(conflict.similarity_score * 100).toFixed(0)}%
                          </Badge>
                        ) : null}
                      </div>
                      <p className="text-foreground">{conflict.incoming_statement}</p>
                      <pre className="overflow-x-auto rounded bg-muted p-2 font-mono text-[11px]">
                        {JSON.stringify(conflict.incoming_value)}
                      </pre>
                      <p className="font-mono text-muted-foreground">
                        Source ID: {conflict.incoming_source_id ?? "inline"}
                      </p>
                    </div>
                  </div>

                  {conflict.status === "OPEN" ? (
                    <div className="space-y-2.5 border-t pt-3">
                      <Textarea
                        placeholder="Audit rationale for manual decision (required)..."
                        value={notesByConflict[conflict.id] ?? ""}
                        onChange={(e) =>
                          setNotesByConflict((prev) => ({
                            ...prev,
                            [conflict.id]: e.target.value,
                          }))
                        }
                        disabled={!isAdmin || resolvingId === conflict.id}
                      />
                      <div className="flex flex-wrap gap-2">
                        {(["REPLACE", "MODIFY", "COEXIST", "APPROVE", "REJECT", "DISMISS"] as const).map(
                          (action) => (
                            <Button
                              key={action}
                              size="sm"
                              variant={action === "REJECT" || action === "DISMISS" ? "outline" : "default"}
                              disabled={!isAdmin || resolvingId === conflict.id}
                              onClick={() => void handleResolve(conflict.id, action)}
                            >
                              {action}
                            </Button>
                          ),
                        )}
                      </div>
                    </div>
                  ) : (
                    <p className="border-t pt-3 text-muted-foreground">
                      Resolved as <strong>{conflict.resolved_action}</strong>:{" "}
                      {conflict.resolution_notes}
                    </p>
                  )}
                </CardContent>
              </Card>
            );
          })}

          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>
              Showing {offset + 1}–{Math.min(offset + conflicts.length, total)} of {total}
            </span>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={offset === 0}
                onClick={() => setOffset((v) => Math.max(0, v - limit))}
              >
                Previous
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={offset + limit >= total}
                onClick={() => setOffset((v) => v + limit)}
              >
                Next
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function ConflictsPage() {
  return <AuthGuard>{(session) => <ConflictCenterContent session={session} />}</AuthGuard>;
}
