"use client";

import { Database, Plus, Search, X } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select, Textarea } from "@/components/ui/input";
import { MemoryStatusBadge } from "@/components/ui/status-badge";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api-client";
import type {
  MemoryDetailRead,
  MemoryProvenanceRead,
  MemoryRead,
  MemoryRelationshipRead,
  MemoryStatus,
} from "@/types/api";

const STATUS_OPTIONS: Array<MemoryStatus | ""> = [
  "",
  "ACTIVE",
  "HISTORICAL",
  "DISPUTED",
  "PENDING_REVIEW",
  "INVALIDATED",
  "REJECTED",
];

function MemoryExplorerContent({ apiKey }: { apiKey: string }) {
  const { notify } = useToast();
  const [memories, setMemories] = useState<MemoryRead[]>([]);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<MemoryStatus | "">("");
  const [scopeFilter, setScopeFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 15;
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Detail Drawer state
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<MemoryDetailRead | null>(null);
  const [provenance, setProvenance] = useState<MemoryProvenanceRead | null>(null);
  const [relationships, setRelationships] = useState<MemoryRelationshipRead[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);

  // Create Memory form state
  const [showCreate, setShowCreate] = useState(false);
  const [newSubject, setNewSubject] = useState("");
  const [newPredicate, setNewPredicate] = useState("");
  const [newValue, setNewValue] = useState("");
  const [newStatement, setNewStatement] = useState("");
  const [newScope, setNewScope] = useState("production");
  const [newSourceType, setNewSourceType] = useState("architecture_doc");
  const [newSourceId, setNewSourceId] = useState("");
  const [newReliability, setNewReliability] = useState("0.90");
  const [submittingCreate, setSubmittingCreate] = useState(false);

  // Append Version form inside drawer
  const [appendStatement, setAppendStatement] = useState("");
  const [appendValue, setAppendValue] = useState("");
  const [appendReason, setAppendReason] = useState("");
  const [appendAction, setAppendAction] = useState<"REPLACE" | "MODIFY" | "INVALIDATE">("REPLACE");
  const [submittingVersion, setSubmittingVersion] = useState(false);

  const loadMemories = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listMemories(apiKey, {
        search: search.trim() || undefined,
        status: statusFilter || undefined,
        scope: scopeFilter.trim() || undefined,
        limit,
        offset,
      });
      setMemories(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load memories.");
    } finally {
      setLoading(false);
    }
  }, [apiKey, search, statusFilter, scopeFilter, offset]);

  useEffect(() => {
    void loadMemories();
  }, [loadMemories]);

  const openDetail = useCallback(
    async (memoryId: string) => {
      setSelectedId(memoryId);
      setDetailLoading(true);
      try {
        const [mem, prov, rels] = await Promise.all([
          api.getMemory(apiKey, memoryId),
          api.getMemoryProvenance(apiKey, memoryId),
          api.listMemoryRelationships(apiKey, memoryId),
        ]);
        setDetail(mem);
        setProvenance(prov);
        setRelationships(rels);
        setAppendStatement(mem.statement);
        setAppendValue(JSON.stringify(mem.structured_value));
      } catch (err) {
        notify({
          kind: "error",
          title: "Failed to load memory details",
          description: err instanceof ApiError ? err.message : "Unknown error",
        });
      } finally {
        setDetailLoading(false);
      }
    },
    [apiKey, notify],
  );

  useEffect(() => {
    if (!selectedId) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSelectedId(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selectedId]);

  async function handleCreateMemory(e: FormEvent) {
    e.preventDefault();
    if (!newSubject.trim() || !newPredicate.trim() || !newStatement.trim() || !newSourceId.trim()) {
      notify({
        kind: "warning",
        title: "Missing required fields",
        description: "Subject, predicate, statement, and source identifier are required.",
      });
      return;
    }
    let parsedVal: unknown = newValue.trim();
    try {
      parsedVal = JSON.parse(newValue);
    } catch {
      // Plain string value
    }

    setSubmittingCreate(true);
    try {
      const created = await api.createMemory(apiKey, {
        subject: newSubject.trim(),
        predicate: newPredicate.trim(),
        structured_value: parsedVal || newStatement.trim(),
        statement: newStatement.trim(),
        scope: newScope.trim() || "global",
        context: { environment: newScope.trim() || "global" },
        confidence: Number(newReliability) || 0.9,
        status: "ACTIVE",
        source: {
          source_type: newSourceType.trim() || "manual",
          source_identifier: newSourceId.trim(),
          original_evidence: newStatement.trim(),
          source_timestamp: new Date().toISOString(),
          configured_reliability: Number(newReliability) || 0.9,
        },
      });
      notify({ kind: "success", title: `Memory created (${created.subject}.${created.predicate})` });
      setShowCreate(false);
      setNewSubject("");
      setNewPredicate("");
      setNewValue("");
      setNewStatement("");
      setNewSourceId("");
      await loadMemories();
    } catch (err) {
      notify({
        kind: "error",
        title: "Failed to create memory",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    } finally {
      setSubmittingCreate(false);
    }
  }

  async function handleAppendVersion(e: FormEvent) {
    e.preventDefault();
    if (!detail) return;
    if (!appendReason.trim()) {
      notify({ kind: "warning", title: "Provide a change reason before appending a version." });
      return;
    }
    let parsedVal: unknown = appendValue.trim();
    try {
      parsedVal = JSON.parse(appendValue);
    } catch {
      // Keep plain string
    }

    setSubmittingVersion(true);
    try {
      await api.appendMemoryVersion(apiKey, detail.id, {
        statement: appendStatement.trim() || detail.statement,
        structured_value: parsedVal,
        status: appendAction === "INVALIDATE" ? "INVALIDATED" : "ACTIVE",
        expected_row_version: detail.row_version,
        change_reason: appendReason.trim(),
        action: appendAction,
        source: {
          source_type: "manual_console",
          source_identifier: `console-v${detail.current_version_number + 1}-${Date.now()}`,
          original_evidence: appendStatement.trim() || appendReason.trim(),
          source_timestamp: new Date().toISOString(),
          configured_reliability: 0.95,
        },
      });
      notify({
        kind: "success",
        title: `Version ${detail.current_version_number + 1} appended`,
        description: "Previous versions preserved and dependent impacts updated.",
      });
      setAppendReason("");
      await Promise.all([loadMemories(), openDetail(detail.id)]);
    } catch (err) {
      notify({
        kind: "error",
        title: "Version update failed",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    } finally {
      setSubmittingVersion(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold tracking-tight">Memory Explorer</h1>
          <p className="text-sm text-muted-foreground">
            Search, filter, inspect source provenance, and manage append-only bitemporal versions.
          </p>
        </div>
        <Button size="sm" onClick={() => setShowCreate((v) => !v)}>
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          {showCreate ? "Close Form" : "Create Memory"}
        </Button>
      </div>

      {showCreate ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Create Verified Memory Record</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreateMemory} className="grid gap-3 sm:grid-cols-2">
              <Input
                placeholder="Subject (e.g. billing_service)"
                value={newSubject}
                onChange={(e) => setNewSubject(e.target.value)}
                required
              />
              <Input
                placeholder="Predicate (e.g. primary_database)"
                value={newPredicate}
                onChange={(e) => setNewPredicate(e.target.value)}
                required
              />
              <Input
                placeholder='Value (JSON or string, e.g. "PostgreSQL 16")'
                value={newValue}
                onChange={(e) => setNewValue(e.target.value)}
              />
              <Input
                placeholder="Scope / Context (e.g. production)"
                value={newScope}
                onChange={(e) => setNewScope(e.target.value)}
              />
              <div className="sm:col-span-2">
                <Textarea
                  placeholder="Human-readable factual statement..."
                  value={newStatement}
                  onChange={(e) => setNewStatement(e.target.value)}
                  required
                />
              </div>
              <Input
                placeholder="Source Type (e.g. architecture_doc)"
                value={newSourceType}
                onChange={(e) => setNewSourceType(e.target.value)}
              />
              <div className="flex gap-2">
                <Input
                  placeholder="Source Identifier (e.g. ADR-101)"
                  value={newSourceId}
                  onChange={(e) => setNewSourceId(e.target.value)}
                  required
                />
                <Input
                  type="number"
                  step="0.05"
                  min="0"
                  max="1"
                  className="w-24"
                  aria-label="Source reliability"
                  value={newReliability}
                  onChange={(e) => setNewReliability(e.target.value)}
                />
              </div>
              <div className="flex justify-end gap-2 sm:col-span-2">
                <Button type="button" variant="outline" size="sm" onClick={() => setShowCreate(false)}>
                  Cancel
                </Button>
                <Button type="submit" size="sm" disabled={submittingCreate}>
                  {submittingCreate ? "Saving..." : "Store Memory"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardContent className="pt-5">
          <div className="flex flex-wrap items-center gap-3">
            <div className="relative min-w-[220px] flex-1">
              <Search
                className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                placeholder="Search subject, predicate, or statement..."
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setOffset(0);
                }}
                className="pl-8"
              />
            </div>
            <Select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as MemoryStatus | "");
                setOffset(0);
              }}
            >
              {STATUS_OPTIONS.map((st) => (
                <option key={st || "ALL"} value={st}>
                  {st || "All statuses"}
                </option>
              ))}
            </Select>
            <Input
              placeholder="Filter scope (e.g. production)"
              value={scopeFilter}
              onChange={(e) => {
                setScopeFilter(e.target.value);
                setOffset(0);
              }}
              className="w-48"
            />
          </div>
        </CardContent>
      </Card>

      {error ? <ErrorState title="Could not load memories" message={error} onRetry={loadMemories} /> : null}

      {loading ? (
        <LoadingState label="Querying workspace memories..." />
      ) : memories.length === 0 ? (
        <EmptyState
          icon={Database}
          title="No memories found"
          description="Try clearing filters, create a memory above, or run the Guided Demo on Overview."
        />
      ) : (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b text-muted-foreground">
                  <th className="px-4 py-3 font-medium">Subject · Predicate</th>
                  <th className="px-4 py-3 font-medium">Statement</th>
                  <th className="px-4 py-3 font-medium">Scope</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 text-right font-medium">Conf.</th>
                  <th className="px-4 py-3 text-right font-medium">Version</th>
                  <th className="px-4 py-3 font-medium">Valid From</th>
                </tr>
              </thead>
              <tbody>
                {memories.map((mem) => (
                  <tr
                    key={mem.id}
                    onClick={() => void openDetail(mem.id)}
                    className="cursor-pointer border-b transition-colors last:border-0 hover:bg-secondary/40"
                  >
                    <td className="px-4 py-3 font-mono font-medium text-foreground">
                      {mem.subject}.{mem.predicate}
                    </td>
                    <td className="max-w-md truncate px-4 py-3 text-muted-foreground">
                      {mem.statement}
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant="outline">{mem.scope}</Badge>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap items-center gap-1">
                        <MemoryStatusBadge status={mem.status} />
                        {mem.needs_revalidation ? (
                          <Badge variant="warning">Revalidate</Badge>
                        ) : null}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right font-mono tabular-nums">
                      {(mem.confidence * 100).toFixed(0)}%
                    </td>
                    <td className="px-4 py-3 text-right font-mono">
                      v{mem.current_version_number}
                    </td>
                    <td className="px-4 py-3 font-mono text-muted-foreground">
                      {new Date(mem.valid_from).toLocaleDateString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between border-t px-4 py-3 text-xs text-muted-foreground">
            <span>
              Showing {offset + 1}–{Math.min(offset + memories.length, total)} of {total}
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
        </Card>
      )}

      {/* Memory Detail Drawer */}
      {selectedId ? (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/60">
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Memory details"
            className="flex h-full w-full max-w-2xl flex-col overflow-y-auto border-l bg-card p-6 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-3 border-b pb-4">
              <div>
                <p className="font-mono text-xs text-primary">
                  {detail ? `${detail.subject}.${detail.predicate}` : "Loading memory..."}
                </p>
                <h2 className="mt-1 font-display text-xl font-semibold">Memory Detail Drawer</h2>
              </div>
              <Button
                size="icon"
                variant="ghost"
                aria-label="Close detail drawer"
                onClick={() => setSelectedId(null)}
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>

            {detailLoading || !detail ? (
              <div className="py-8">
                <LoadingState label="Loading provenance and version history..." />
              </div>
            ) : (
              <div className="mt-5 space-y-6 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <MemoryStatusBadge status={detail.status} />
                  <Badge variant="outline">Scope: {detail.scope}</Badge>
                  <Badge variant="outline">v{detail.current_version_number}</Badge>
                  <Badge variant="outline">
                    Confidence {(detail.confidence * 100).toFixed(0)}%
                  </Badge>
                  {detail.needs_revalidation ? (
                    <Badge variant="warning">Needs Revalidation</Badge>
                  ) : null}
                </div>

                {detail.needs_revalidation && detail.revalidation_reason ? (
                  <div className="rounded-md border border-warning/40 bg-warning/10 p-3 text-warning">
                    <strong>Revalidation Alert:</strong> {detail.revalidation_reason}
                  </div>
                ) : null}

                <div className="space-y-2 rounded-md border bg-background p-4">
                  <p className="font-medium text-foreground">{detail.statement}</p>
                  <pre className="overflow-x-auto rounded bg-muted p-2.5 font-mono text-[11px]">
                    {JSON.stringify(detail.structured_value, null, 2)}
                  </pre>
                  <p className="font-mono text-[11px] text-muted-foreground">
                    Context: {JSON.stringify(detail.context)} · Valid from{" "}
                    {new Date(detail.valid_from).toISOString()} · Recorded{" "}
                    {new Date(detail.recorded_at).toISOString()}
                  </p>
                </div>

                <div className="space-y-2">
                  <h3 className="text-sm font-semibold text-foreground">
                    Append New Version (Preserves History)
                  </h3>
                  <form
                    onSubmit={handleAppendVersion}
                    className="space-y-2.5 rounded-md border bg-background p-3.5"
                  >
                    <Textarea
                      value={appendStatement}
                      onChange={(e) => setAppendStatement(e.target.value)}
                      placeholder="Updated statement"
                    />
                    <div className="grid gap-2 sm:grid-cols-2">
                      <Input
                        value={appendValue}
                        onChange={(e) => setAppendValue(e.target.value)}
                        placeholder="Updated JSON/string value"
                      />
                      <Select
                        aria-label="Version action"
                        value={appendAction}
                        onChange={(e) =>
                          setAppendAction(e.target.value as "REPLACE" | "MODIFY" | "INVALIDATE")
                        }
                      >
                        <option value="REPLACE">REPLACE</option>
                        <option value="MODIFY">MODIFY</option>
                        <option value="INVALIDATE">INVALIDATE</option>
                      </Select>
                    </div>
                    <Input
                      value={appendReason}
                      onChange={(e) => setAppendReason(e.target.value)}
                      placeholder="Change reason (required)"
                      required
                    />
                    <Button type="submit" size="sm" disabled={submittingVersion}>
                      {submittingVersion ? "Appending..." : "Commit New Version"}
                    </Button>
                  </form>
                </div>

                <div className="space-y-2">
                  <h3 className="text-sm font-semibold text-foreground">
                    Bitemporal Version History ({detail.versions.length})
                  </h3>
                  <ul className="space-y-2">
                    {detail.versions.map((ver) => (
                      <li key={ver.id} className="rounded-md border bg-background p-3">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-medium">
                            v{ver.version_number} · {ver.status}
                          </span>
                          <span className="font-mono text-[11px] text-muted-foreground">
                            {new Date(ver.recorded_at).toLocaleString()}
                          </span>
                        </div>
                        <p className="mt-1 text-foreground">{ver.statement}</p>
                        {ver.change_reason ? (
                          <p className="mt-0.5 text-muted-foreground">
                            Reason: {ver.change_reason}
                          </p>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                </div>

                {provenance ? (
                  <div className="space-y-2">
                    <h3 className="text-sm font-semibold text-foreground">
                      Source Provenance ({provenance.sources.length}) & Graph Edges (
                      {relationships.length})
                    </h3>
                    {provenance.sources.map((src) => (
                      <div key={src.id} className="rounded-md border bg-background p-3">
                        <div className="flex items-center justify-between">
                          <span className="font-mono font-medium">
                            {src.source_type}:{src.source_identifier}
                          </span>
                          <Badge variant="outline">
                            Reliability {(src.configured_reliability * 100).toFixed(0)}%
                          </Badge>
                        </div>
                        <p className="mt-1 italic text-muted-foreground">
                          &ldquo;{src.original_evidence}&rdquo;
                        </p>
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}

export default function MemoriesPage() {
  return <AuthGuard>{(session) => <MemoryExplorerContent apiKey={session.apiKey} />}</AuthGuard>;
}
