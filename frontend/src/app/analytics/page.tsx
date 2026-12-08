"use client";

import { BarChart3, Play, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api-client";
import type { WorkspaceAnalyticsResponse } from "@/types/api";

function HorizontalBarRow({
  label,
  value,
  max,
  barClass = "bg-primary",
}: {
  label: string;
  value: number;
  max: number;
  barClass?: string;
}) {
  const pct = max > 0 ? Math.max(4, Math.round((value / max) * 100)) : 0;
  return (
    <div className="space-y-1 text-xs">
      <div className="flex items-center justify-between font-mono">
        <span className="text-foreground">{label}</span>
        <span className="tabular-nums text-muted-foreground">{value}</span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded bg-secondary">
        <div className={`h-full rounded ${barClass}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function AnalyticsContent({ apiKey }: { apiKey: string }) {
  const { notify } = useToast();
  const [data, setData] = useState<WorkspaceAnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [runningBench, setRunningBench] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getAnalytics(apiKey);
      setData(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load analytics.");
    } finally {
      setLoading(false);
    }
  }, [apiKey]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleRunBenchmark() {
    setRunningBench(true);
    try {
      const res = await api.runBenchmark(apiKey, { split: "eval", use_llm: false });
      notify({
        kind: "success",
        title: `Benchmark finished (${res.total_scenarios} held-out scenarios)`,
        description: `MemoraX ${(res.memorax_accuracy * 100).toFixed(1)}% vs Baseline ${(res.baseline_accuracy * 100).toFixed(1)}%`,
      });
      await load();
    } catch (err) {
      notify({
        kind: "error",
        title: "Benchmark run failed",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    } finally {
      setRunningBench(false);
    }
  }

  const statusEntries = Object.entries(data?.memory_counts_by_status ?? {});
  const statusMax = Math.max(1, ...statusEntries.map(([, v]) => v));

  const decisionEntries = Object.entries(data?.decision_distribution ?? {});
  const decisionMax = Math.max(1, ...decisionEntries.map(([, v]) => v));

  const conflictEntries = Object.entries(data?.conflict_counts_by_status ?? {});
  const conflictMax = Math.max(1, ...conflictEntries.map(([, v]) => v));

  const recentMetrics = data?.recent_inference_metrics ?? [];
  const maxLatency = Math.max(1, ...recentMetrics.map((m) => m.latency_ms));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold tracking-tight">Analytics</h1>
          <p className="text-sm text-muted-foreground">
            Actual token usage, request latency, conflict distribution, decision counts, and
            stored benchmark evaluations.
          </p>
        </div>
        <div className="flex gap-2">
          <Button size="sm" onClick={() => void handleRunBenchmark()} disabled={runningBench}>
            <Play className="h-3.5 w-3.5" aria-hidden="true" />
            {runningBench ? "Running Held-Out Eval..." : "Run Held-Out Benchmark"}
          </Button>
          <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </Button>
        </div>
      </div>

      {error ? <ErrorState title="Could not load analytics" message={error} onRetry={load} /> : null}

      {loading && !data ? (
        <LoadingState label="Aggregating database telemetry..." />
      ) : data ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Total Tokens</CardDescription>
                <CardTitle className="font-mono text-2xl tabular-nums">
                  {data.inference_summary.total_tokens}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                Prompt {data.inference_summary.total_prompt_tokens} · Completion{" "}
                {data.inference_summary.total_completion_tokens}
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Average Latency</CardDescription>
                <CardTitle className="font-mono text-2xl tabular-nums">
                  {data.inference_summary.avg_latency_ms} ms
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                Across {data.inference_summary.total_calls} logged call(s)
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Success Rate</CardDescription>
                <CardTitle className="font-mono text-2xl tabular-nums text-success">
                  {data.inference_summary.total_calls > 0
                    ? `${Math.round((data.inference_summary.success_calls / data.inference_summary.total_calls) * 100)}%`
                    : "0%"}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {data.inference_summary.success_calls} successful operation(s)
              </CardContent>
            </Card>
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Open Conflicts</CardDescription>
                <CardTitle className="font-mono text-2xl tabular-nums text-destructive">
                  {data.conflict_counts_by_status.OPEN ?? 0}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                Total resolved: {data.conflict_counts_by_status.RESOLVED ?? 0}
              </CardContent>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Memories by Status</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {statusEntries.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No memories recorded yet.</p>
                ) : (
                  statusEntries.map(([label, value]) => (
                    <HorizontalBarRow
                      key={label}
                      label={label}
                      value={value}
                      max={statusMax}
                      barClass={
                        label === "ACTIVE"
                          ? "bg-success"
                          : label === "DISPUTED" || label === "INVALIDATED"
                            ? "bg-destructive"
                            : label === "PENDING_REVIEW"
                              ? "bg-warning"
                              : "bg-muted-foreground"
                      }
                    />
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Resolution Decision Distribution</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {decisionEntries.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No resolution decisions yet.</p>
                ) : (
                  decisionEntries.map(([label, value]) => (
                    <HorizontalBarRow key={label} label={label} value={value} max={decisionMax} />
                  ))
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-base">Conflict Breakdown</CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                {conflictEntries.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No conflicts recorded yet.</p>
                ) : (
                  conflictEntries.map(([label, value]) => (
                    <HorizontalBarRow
                      key={label}
                      label={label}
                      value={value}
                      max={conflictMax}
                      barClass={label === "OPEN" ? "bg-destructive" : "bg-success"}
                    />
                  ))
                )}
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Recent Request Latency Profile (ms)</CardTitle>
              <CardDescription>Last 24 measured inference/retrieval operations</CardDescription>
            </CardHeader>
            <CardContent>
              {recentMetrics.length === 0 ? (
                <EmptyState
                  icon={BarChart3}
                  title="No latency telemetry"
                  description="Latency bars populate automatically when retrieval, extraction, or chat endpoints run."
                />
              ) : (
                <div className="flex h-36 items-end gap-1.5 rounded-md border bg-background p-4">
                  {recentMetrics
                    .slice(0, 24)
                    .reverse()
                    .map((m) => {
                      const heightPct = Math.max(8, Math.round((m.latency_ms / maxLatency) * 100));
                      return (
                        <div
                          key={m.id}
                          title={`${m.operation}: ${m.latency_ms} ms (${m.total_tokens} tok)`}
                          className="flex flex-1 flex-col items-center justify-end gap-1"
                        >
                          <div
                            className="w-full rounded-t bg-primary/80 transition-all hover:bg-primary"
                            style={{ height: `${heightPct}%` }}
                          />
                        </div>
                      );
                    })}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Benchmark Results</CardTitle>
              <CardDescription>
                Real stored benchmark_results rows for evaluation runs in this workspace
              </CardDescription>
            </CardHeader>
            <CardContent>
              {data.benchmark_results.length === 0 ? (
                <EmptyState
                  icon={BarChart3}
                  title="No benchmark results recorded"
                  description="No evaluation suite runs have been written to benchmark_results in this workspace yet."
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b text-muted-foreground">
                        <th className="py-2 pr-3 font-medium">Run Name</th>
                        <th className="py-2 pr-3 font-medium">Variant</th>
                        <th className="py-2 pr-3 font-medium">Dataset</th>
                        <th className="py-2 pr-3 text-right font-medium">Answer Acc.</th>
                        <th className="py-2 pr-3 text-right font-medium">Historical</th>
                        <th className="py-2 pr-3 text-right font-medium">Context</th>
                        <th className="py-2 pr-3 text-right font-medium">Conflict F1</th>
                        <th className="py-2 pr-3 text-right font-medium">Decision</th>
                        <th className="py-2 text-right font-medium">Avg Latency</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.benchmark_results.map((b) => {
                        const m = b.metrics_json as Record<string, number | null | undefined>;
                        const pct = (v: number | null | undefined) =>
                          v === null || v === undefined ? "N/A" : `${(v * 100).toFixed(1)}%`;
                        return (
                          <tr key={b.id} className="border-b last:border-0">
                            <td className="py-2 pr-3 font-medium">{b.run_name}</td>
                            <td className="py-2 pr-3">
                              <Badge variant={b.system_variant === "memorax" ? "success" : "outline"}>
                                {b.system_variant}
                              </Badge>
                            </td>
                            <td className="py-2 pr-3 font-mono">
                              {b.dataset_name} ({b.dataset_size})
                            </td>
                            <td className="py-2 pr-3 text-right font-mono">
                              {pct(b.answer_accuracy)}
                            </td>
                            <td className="py-2 pr-3 text-right font-mono">
                              {pct(m.historical_retrieval_accuracy)}
                            </td>
                            <td className="py-2 pr-3 text-right font-mono">
                              {pct(m.context_aware_retrieval_accuracy)}
                            </td>
                            <td className="py-2 pr-3 text-right font-mono">
                              {pct(m.conflict_detection_f1)}
                            </td>
                            <td className="py-2 pr-3 text-right font-mono">
                              {pct(m.resolution_decision_accuracy)}
                            </td>
                            <td className="py-2 text-right font-mono">
                              {b.avg_latency_ms !== null ? `${b.avg_latency_ms} ms` : "N/A"}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>
        </>
      ) : null}
    </div>
  );
}

export default function AnalyticsPage() {
  return <AuthGuard>{(session) => <AnalyticsContent apiKey={session.apiKey} />}</AuthGuard>;
}
