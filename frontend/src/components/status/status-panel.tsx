"use client";

import { Database, GitBranch, RefreshCw, Server, type LucideIcon } from "lucide-react";

import { useBackendStatus, type BackendSnapshot } from "@/components/status/backend-status-provider";
import { Badge, type BadgeProps } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { API_BASE_URL } from "@/lib/env";

type Tone = "ok" | "warn" | "error" | "pending";

interface RowModel {
  id: string;
  title: string;
  icon: LucideIcon;
  tone: Tone;
  label: string;
  detail: string | null;
}

const TONE_BADGE: Record<Tone, BadgeProps["variant"]> = {
  ok: "success",
  warn: "warning",
  error: "destructive",
  pending: "secondary",
};

function buildRows(snapshot: BackendSnapshot): RowModel[] {
  const { health, readiness, state, error } = snapshot;
  const checking = state === "checking";

  const api: RowModel = health
    ? {
        id: "api",
        title: "API service",
        icon: Server,
        tone: "ok",
        label: "Running",
        detail: `${health.service}, version ${health.version}, ${health.environment} environment.`,
      }
    : checking
      ? { id: "api", title: "API service", icon: Server, tone: "pending", label: "Checking", detail: null }
      : {
          id: "api",
          title: "API service",
          icon: Server,
          tone: "error",
          label: "Unreachable",
          detail: error?.message ?? "No response from the backend.",
        };

  const database = readiness?.checks.database;
  const databaseRow: RowModel = database
    ? {
        id: "database",
        title: "Database",
        icon: Database,
        tone: database.status === "ok" ? "ok" : "error",
        label: database.status === "ok" ? "Connected" : "Unavailable",
        detail:
          database.status === "ok"
            ? `Test query answered in ${database.latency_ms ?? "?"} ms.`
            : (database.detail ?? "The database check failed."),
      }
    : checking
      ? { id: "database", title: "Database", icon: Database, tone: "pending", label: "Checking", detail: null }
      : {
          id: "database",
          title: "Database",
          icon: Database,
          tone: "pending",
          label: "Not checked",
          detail: "Readiness could not be read from the backend.",
        };

  const migrations = readiness?.checks.migrations;
  let migrationRow: RowModel;
  if (migrations) {
    const tone: Tone =
      migrations.status === "ok" ? "ok" : migrations.status === "skipped" ? "pending" : "warn";
    const labels: Record<string, string> = {
      ok: "Up to date",
      pending: "Pending",
      not_initialized: "Not applied",
      skipped: "Skipped",
      error: "Error",
    };
    migrationRow = {
      id: "migrations",
      title: "Schema migrations",
      icon: GitBranch,
      tone: migrations.status === "error" ? "error" : tone,
      label: labels[migrations.status] ?? migrations.status,
      detail:
        migrations.status === "ok"
          ? `Database is at revision ${migrations.current_revision}.`
          : (migrations.detail ?? null),
    };
  } else {
    migrationRow = {
      id: "migrations",
      title: "Schema migrations",
      icon: GitBranch,
      tone: "pending",
      label: checking ? "Checking" : "Not checked",
      detail: checking ? null : "Readiness could not be read from the backend.",
    };
  }

  return [api, databaseRow, migrationRow];
}

function StatusRow({ row, loading }: { row: RowModel; loading: boolean }) {
  const Icon = row.icon;
  return (
    <li className="flex items-start gap-4 py-4">
      <div className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-secondary text-secondary-foreground">
        <Icon className="h-4 w-4" aria-hidden="true" />
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">{row.title}</h3>
          <Badge variant={TONE_BADGE[row.tone]}>{row.label}</Badge>
        </div>
        {loading && row.detail === null ? (
          <Skeleton className="mt-2 h-4 w-3/4" />
        ) : (
          <p className="mt-1 text-sm text-muted-foreground">{row.detail}</p>
        )}
      </div>
    </li>
  );
}

export function StatusPanel() {
  const status = useBackendStatus();
  const rows = buildRows(status);
  const loading = status.state === "checking";

  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between gap-4 space-y-0">
        <div className="space-y-1.5">
          <CardTitle>Backend connection</CardTitle>
          <CardDescription>
            Live results from <code className="font-mono text-xs">{API_BASE_URL}</code>
          </CardDescription>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => void status.refresh()}
          disabled={status.isRefreshing}
        >
          <RefreshCw className={status.isRefreshing ? "animate-spin" : undefined} aria-hidden="true" />
          {status.isRefreshing ? "Checking" : "Check again"}
        </Button>
      </CardHeader>
      <CardContent>
        <ul className="divide-y">
          {rows.map((row) => (
            <StatusRow key={row.id} row={row} loading={loading} />
          ))}
        </ul>

        {status.state === "unreachable" ? (
          <div className="mt-2 rounded-md border bg-muted/50 p-4 text-sm">
            <p className="font-medium">Start the backend</p>
            <p className="mt-1 text-muted-foreground">
              From the <code className="font-mono text-xs">backend</code> folder, with the virtual
              environment active:
            </p>
            <pre className="mt-2 overflow-x-auto rounded-md bg-card p-3 font-mono text-xs">
              uvicorn app.main:create_app --factory --reload --port 8000
            </pre>
            {status.error?.requestId ? (
              <p className="mt-2 text-xs text-muted-foreground">
                Request ID: {status.error.requestId}
              </p>
            ) : null}
          </div>
        ) : null}

        {status.checkedAt ? (
          <p className="mt-4 text-xs text-muted-foreground">
            Last checked at {status.checkedAt.toLocaleTimeString()}
            {status.latencyMs !== null ? `, health round trip ${status.latencyMs} ms` : ""}.
            Refreshes every 30 seconds.
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
