"use client";

import { Clock, GitCompare, History } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { MemoryStatusBadge } from "@/components/ui/status-badge";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api-client";
import type {
  SnapshotCompareResponse,
  TemporalSnapshotResponse,
  TemporalTimelineResponse,
} from "@/types/api";

function TimeMachineContent({ apiKey }: { apiKey: string }) {
  const { notify } = useToast();
  const [mode, setMode] = useState<"valid_at" | "known_at" | "dual">("dual");
  const [validAtInput, setValidAtInput] = useState("");
  const [knownAtInput, setKnownAtInput] = useState("");
  const [nlQuery, setNlQuery] = useState("");
  const [includeFuture, setIncludeFuture] = useState(true);
  const [includeExpired, setIncludeExpired] = useState(false);

  const [snapshot, setSnapshot] = useState<TemporalSnapshotResponse | null>(null);
  const [timeline, setTimeline] = useState<TemporalTimelineResponse | null>(null);
  const [compareFrom, setCompareFrom] = useState("");
  const [compareTo, setCompareTo] = useState("");
  const [comparison, setComparison] = useState<SnapshotCompareResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadSnapshotAndTimeline = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const validIso =
        mode !== "known_at" && validAtInput ? new Date(validAtInput).toISOString() : undefined;
      const knownIso =
        mode !== "valid_at" && knownAtInput ? new Date(knownAtInput).toISOString() : undefined;

      const [snap, tl] = await Promise.all([
        api.getSnapshot(apiKey, {
          valid_at: validIso,
          known_at: knownIso,
          query: nlQuery.trim() || undefined,
          include_future: includeFuture,
          include_expired: includeExpired,
          limit: 50,
        }),
        api.getTimeline(apiKey, {
          known_at: knownIso,
          limit: 50,
        }),
      ]);
      setSnapshot(snap);
      setTimeline(tl);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load temporal snapshot.");
    } finally {
      setLoading(false);
    }
  }, [apiKey, mode, validAtInput, knownAtInput, nlQuery, includeFuture, includeExpired]);

  useEffect(() => {
    void loadSnapshotAndTimeline();
  }, [loadSnapshotAndTimeline]);

  async function handleCompare(e: FormEvent) {
    e.preventDefault();
    if (!compareFrom || !compareTo) {
      notify({ kind: "warning", title: "Choose both From and To dates to compare snapshots." });
      return;
    }
    try {
      const fromIso = new Date(compareFrom).toISOString();
      const toIso = new Date(compareTo).toISOString();
      const targetValidIso = validAtInput ? new Date(validAtInput).toISOString() : toIso;
      const res = await api.compareSnapshots(
        apiKey,
        mode === "known_at"
          ? {
              from_valid_at: targetValidIso,
              to_valid_at: targetValidIso,
              from_known_at: fromIso,
              to_known_at: toIso,
            }
          : { from_valid_at: fromIso, to_valid_at: toIso },
      );
      setComparison(res);
    } catch (err) {
      notify({
        kind: "error",
        title: "Comparison failed",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-semibold tracking-tight">Memory Time Machine</h1>
        <p className="text-sm text-muted-foreground">
          Reconstruct what was true (valid time) versus what the system knew (transaction time), and
          compare historical snapshots side by side.
        </p>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Bitemporal Query Controls</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          <div className="grid gap-3 md:grid-cols-4">
            <Select
              aria-label="Temporal mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as "valid_at" | "known_at" | "dual")}
            >
              <option value="dual">Dual Bitemporal (valid + known)</option>
              <option value="valid_at">Valid-Time Only</option>
              <option value="known_at">Transaction-Time Only (known_at)</option>
            </Select>
            <Input
              type="datetime-local"
              aria-label="Valid at"
              disabled={mode === "known_at"}
              value={validAtInput}
              onChange={(e) => setValidAtInput(e.target.value)}
            />
            <Input
              type="datetime-local"
              aria-label="Known at"
              disabled={mode === "valid_at"}
              value={knownAtInput}
              onChange={(e) => setKnownAtInput(e.target.value)}
            />
            <Button size="sm" onClick={() => void loadSnapshotAndTimeline()}>
              <Clock className="h-3.5 w-3.5" aria-hidden="true" />
              Reconstruct
            </Button>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Input
              placeholder="Natural-language temporal query (e.g. What did we know on Dec 1, 2026?)"
              value={nlQuery}
              onChange={(e) => setNlQuery(e.target.value)}
              className="min-w-[260px] flex-1"
            />
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={includeFuture}
                onChange={(e) => setIncludeFuture(e.target.checked)}
              />
              Include future-effective
            </label>
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={includeExpired}
                onChange={(e) => setIncludeExpired(e.target.checked)}
              />
              Include expired
            </label>
          </div>
          {snapshot?.interpreted_query ? (
            <p className="font-mono text-[11px] text-primary">
              Interpreted ({snapshot.interpreted_query.interpretation_mode}): valid_at=
              {snapshot.interpreted_query.valid_at ?? "none"} · known_at=
              {snapshot.interpreted_query.known_at ?? "none"}
            </p>
          ) : null}
        </CardContent>
      </Card>

      {error ? (
        <ErrorState
          title="Could not load temporal data"
          message={error}
          onRetry={loadSnapshotAndTimeline}
        />
      ) : null}

      {loading && !snapshot ? (
        <LoadingState label="Reconstructing bitemporal snapshot..." />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-lg">
                Snapshot ({snapshot?.total ?? 0})
              </CardTitle>
              <CardDescription>
                Valid at: {snapshot ? new Date(snapshot.valid_at).toISOString() : "now"} · Known
                at:{" "}
                {snapshot?.known_at ? new Date(snapshot.known_at).toISOString() : "latest"}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {!snapshot || snapshot.items.length === 0 ? (
                <EmptyState
                  icon={History}
                  title="Empty snapshot at this coordinate"
                  description="No recorded memory versions were active or known at the selected timestamp."
                />
              ) : (
                <ul className="space-y-2.5 text-xs">
                  {snapshot.items.map((item) => (
                    <li key={item.memory_version_id} className="rounded-md border bg-background p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-mono font-medium">
                          {item.subject}.{item.predicate} (v{item.version_number})
                        </span>
                        <div className="flex items-center gap-1.5">
                          <Badge variant="outline">{item.temporal_state}</Badge>
                          <MemoryStatusBadge status={item.status} />
                        </div>
                      </div>
                      <p className="mt-1 text-foreground">{item.statement}</p>
                      <p className="mt-1 font-mono text-[11px] text-muted-foreground">
                        Valid: {new Date(item.valid_from).toLocaleDateString()} →{" "}
                        {item.valid_to ? new Date(item.valid_to).toLocaleDateString() : "open"} ·
                        Recorded: {new Date(item.recorded_at).toLocaleString()}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-lg">
                Version Timeline ({timeline?.total ?? 0})
              </CardTitle>
              <CardDescription>
                Append-only chronological history across valid and transaction timestamps
              </CardDescription>
            </CardHeader>
            <CardContent>
              {!timeline || timeline.entries.length === 0 ? (
                <EmptyState
                  icon={Clock}
                  title="No timeline events"
                  description="Ingest or update memories to populate the workspace timeline."
                />
              ) : (
                <ul className="max-h-[420px] space-y-2 overflow-y-auto text-xs">
                  {timeline.entries.map((entry) => (
                    <li
                      key={entry.memory_version_id}
                      className="rounded-md border bg-background p-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono font-medium">
                          {entry.subject}.{entry.predicate} v{entry.version_number}
                        </span>
                        <Badge variant="outline">{entry.temporal_state}</Badge>
                      </div>
                      <p className="mt-1 text-foreground">{entry.statement}</p>
                      <p className="mt-1 font-mono text-[11px] text-muted-foreground">
                        Source: {entry.source?.source_type}:{entry.source?.source_identifier}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <GitCompare className="h-4 w-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-lg">Compare Two Historical Snapshots</CardTitle>
          </div>
        </CardHeader>
        <CardContent className="space-y-4 text-xs">
          <form onSubmit={handleCompare} className="flex flex-wrap items-center gap-3">
            <Input
              type="datetime-local"
              aria-label="From timestamp"
              value={compareFrom}
              onChange={(e) => setCompareFrom(e.target.value)}
              className="w-56"
              required
            />
            <span className="text-muted-foreground">vs</span>
            <Input
              type="datetime-local"
              aria-label="To timestamp"
              value={compareTo}
              onChange={(e) => setCompareTo(e.target.value)}
              className="w-56"
              required
            />
            <Button type="submit" size="sm">
              Compare Snapshots
            </Button>
          </form>

          {comparison ? (
            <div className="space-y-3">
              <div className="flex flex-wrap gap-2">
                <Badge variant="success">Added: {comparison.summary.added_count}</Badge>
                <Badge variant="warning">Changed: {comparison.summary.changed_count}</Badge>
                <Badge variant="destructive">Removed: {comparison.summary.removed_count}</Badge>
                <Badge variant="secondary">Unchanged: {comparison.summary.unchanged_count}</Badge>
              </div>
              {comparison.changed.map((ch) => (
                <div key={ch.memory_id} className="rounded-md border bg-background p-3">
                  <p className="font-mono font-medium">
                    {ch.subject}.{ch.predicate} · changed {ch.changed_fields.join(", ")}
                  </p>
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    <div className="rounded border p-2">
                      <span className="text-muted-foreground">From v{ch.from_entry.version_number}:</span>
                      <p className="mt-0.5">{ch.from_entry.statement}</p>
                    </div>
                    <div className="rounded border border-primary/30 p-2">
                      <span className="text-primary">To v{ch.to_entry.version_number}:</span>
                      <p className="mt-0.5">{ch.to_entry.statement}</p>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}

export default function TimeMachinePage() {
  return <AuthGuard>{(session) => <TimeMachineContent apiKey={session.apiKey} />}</AuthGuard>;
}
