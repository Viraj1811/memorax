"use client";

import { Activity, AlertCircle, CheckCircle2, Clock, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { GuidedDemoPanel } from "@/components/demo/guided-demo";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { StatusPanel } from "@/components/status/status-panel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api-client";
import type { ResolutionEventRead, WorkspaceAnalyticsResponse } from "@/types/api";

function DashboardContent({ apiKey }: { apiKey: string }) {
  const [analytics, setAnalytics] = useState<WorkspaceAnalyticsResponse | null>(null);
  const [resolutions, setResolutions] = useState<ResolutionEventRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ana, res] = await Promise.all([
        api.getAnalytics(apiKey),
        api.listResolutions(apiKey, { limit: 8, offset: 0 }),
      ]);
      setAnalytics(ana);
      setResolutions(res.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load dashboard telemetry.");
    } finally {
      setLoading(false);
    }
  }, [apiKey]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const activeCount = analytics?.memory_counts_by_status.ACTIVE ?? 0;
  const historicalCount = analytics?.memory_counts_by_status.HISTORICAL ?? 0;
  const openConflicts = analytics?.conflict_counts_by_status.OPEN ?? 0;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold tracking-tight">Overview Dashboard</h1>
          <p className="text-sm text-muted-foreground">
            Live database-backed memory counts, unresolved conflicts, resolution events, and
            inference telemetry.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()} disabled={loading}>
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Refresh
        </Button>
      </div>

      <GuidedDemoPanel apiKey={apiKey} onCompleted={() => void loadData()} />

      {error ? <ErrorState title="Could not load workspace metrics" message={error} onRetry={loadData} /> : null}

      {loading && !analytics ? (
        <LoadingState label="Loading workspace metrics..." />
      ) : analytics ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Total Memories</CardDescription>
                <CardTitle className="font-mono text-2xl tabular-nums">
                  {analytics.memory_total}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {analytics.version_count} version(s) · {analytics.relationship_count} graph edge(s)
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-success" aria-hidden="true" />
                  Active Verified
                </CardDescription>
                <CardTitle className="font-mono text-2xl tabular-nums text-success">
                  {activeCount}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {analytics.source_count} provenance source(s)
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center gap-1.5">
                  <Clock className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
                  Historical
                </CardDescription>
                <CardTitle className="font-mono text-2xl tabular-nums">{historicalCount}</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {analytics.needs_revalidation_count} pending revalidation
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center gap-1.5">
                  <AlertCircle className="h-3.5 w-3.5 text-destructive" aria-hidden="true" />
                  Open Conflicts
                </CardDescription>
                <CardTitle
                  className={
                    openConflicts > 0
                      ? "font-mono text-2xl tabular-nums text-destructive"
                      : "font-mono text-2xl tabular-nums"
                  }
                >
                  {openConflicts}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {analytics.impact_open_count} open impact alert(s)
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription className="flex items-center gap-1.5">
                  <Activity className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
                  Inference Metrics
                </CardDescription>
                <CardTitle className="font-mono text-2xl tabular-nums">
                  {analytics.inference_summary.total_calls}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                Avg {analytics.inference_summary.avg_latency_ms} ms ·{" "}
                {analytics.inference_summary.total_tokens} tokens
              </CardContent>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader className="flex flex-row items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-lg">Recent Resolution Activity</CardTitle>
                  <CardDescription>Auditable memory state changes & policy verdicts</CardDescription>
                </div>
                <Button asChild size="sm" variant="outline">
                  <Link href="/conflicts">Conflict Center</Link>
                </Button>
              </CardHeader>
              <CardContent>
                {resolutions.length === 0 ? (
                  <EmptyState
                    icon={Activity}
                    title="No resolution events recorded"
                    description="Run the Guided Demo above or ingest facts in Memory Explorer or AI Playground."
                  />
                ) : (
                  <ul className="space-y-3">
                    {resolutions.map((ev) => (
                      <li key={ev.id} className="rounded-md border bg-background p-3 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <Badge
                              variant={
                                ev.action === "FLAG_FOR_REVIEW" || ev.action === "REJECT"
                                  ? "destructive"
                                  : ev.action === "REPLACE" || ev.action === "MODIFY"
                                    ? "warning"
                                    : "success"
                              }
                            >
                              {ev.action}
                            </Badge>
                            <span className="font-mono text-muted-foreground">
                              {ev.actor_type}
                            </span>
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

            <Card>
              <CardHeader className="flex flex-row items-center justify-between gap-2">
                <div>
                  <CardTitle className="text-lg">Recent Inference Calls</CardTitle>
                  <CardDescription>
                    Recorded provider, model, token usage, and latency
                  </CardDescription>
                </div>
                <Button asChild size="sm" variant="outline">
                  <Link href="/analytics">Analytics</Link>
                </Button>
              </CardHeader>
              <CardContent>
                {analytics.recent_inference_metrics.length === 0 ? (
                  <EmptyState
                    icon={Activity}
                    title="No inference telemetry yet"
                    description="Latency and token counts appear here whenever extraction, ingestion, chat, or retrieval runs."
                  />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b text-muted-foreground">
                          <th className="py-2 pr-3 font-medium">Operation</th>
                          <th className="py-2 pr-3 font-medium">Model</th>
                          <th className="py-2 pr-3 text-right font-medium">Latency</th>
                          <th className="py-2 text-right font-medium">Tokens</th>
                        </tr>
                      </thead>
                      <tbody>
                        {analytics.recent_inference_metrics.slice(0, 8).map((m) => (
                          <tr key={m.id} className="border-b last:border-0">
                            <td className="py-2 pr-3 font-mono">{m.operation}</td>
                            <td className="py-2 pr-3 text-muted-foreground">
                              {m.provider}/{m.model_name}
                            </td>
                            <td className="py-2 pr-3 text-right font-mono tabular-nums">
                              {m.latency_ms} ms
                            </td>
                            <td className="py-2 text-right font-mono tabular-nums">
                              {m.total_tokens}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      ) : null}

      <StatusPanel />
    </div>
  );
}

export default function DashboardPage() {
  return <AuthGuard>{(session) => <DashboardContent apiKey={session.apiKey} />}</AuthGuard>;
}
