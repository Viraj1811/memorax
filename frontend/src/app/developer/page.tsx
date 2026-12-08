"use client";

import { Check, Code2, Copy, Play } from "lucide-react";
import { useState, type FormEvent } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api-client";
import { API_BASE_URL, API_PREFIX } from "@/lib/env";

interface EndpointSpec {
  method: "GET" | "POST" | "DELETE";
  path: string;
  auth: string;
  summary: string;
  sampleBody?: string;
}

const ENDPOINTS: EndpointSpec[] = [
  {
    method: "POST",
    path: "/agent/retrieve",
    auth: "Bearer mx_...",
    summary: "External AI agent 9-stage retrieval with temporal, context, conflict, and impact outputs.",
    sampleBody: JSON.stringify(
      {
        agent_id: "deploy-planner",
        query: "What Python version does checkout_api use in production?",
        context: { environment: "production" },
        include_conflicts: true,
        include_impact: true,
      },
      null,
      2,
    ),
  },
  {
    method: "POST",
    path: "/agent/memory",
    auth: "Bearer mx_...",
    summary: "External AI agent ingestion routed through hybrid conflict detection & validation.",
    sampleBody: JSON.stringify(
      {
        agent_id: "incident-bot",
        claim_origin: "USER_PROVIDED_CLAIM",
        source: {
          source_type: "agent_observation",
          source_identifier: "runbook-sync-42",
          original_evidence: "checkout_api moved to Python 3.12 on Dec 2.",
          source_timestamp: "2026-12-03T10:00:00Z",
          configured_reliability: 0.85,
        },
        facts: [
          {
            subject: "checkout_api",
            predicate: "python_version",
            value: "3.12",
            statement: "checkout_api uses Python 3.12 in production.",
            scope: "production",
            context: { environment: "production" },
          },
        ],
      },
      null,
      2,
    ),
  },
  {
    method: "POST",
    path: "/chat",
    auth: "Bearer mx_...",
    summary: "Conversational turn with intent router, citation attachment, persistence, and SSE stream=true.",
  },
  {
    method: "GET",
    path: "/memories/snapshot?valid_at=...&known_at=...",
    auth: "Bearer mx_...",
    summary: "Bitemporal Time Machine snapshot distinguishing truth time from system knowledge time.",
  },
  {
    method: "GET",
    path: "/graph/impact/{memory_id}",
    auth: "Bearer mx_...",
    summary: "Cycle-safe NetworkX traversal returning direct/indirect dependents and review priority.",
  },
  {
    method: "POST",
    path: "/conflicts/{id}/resolve",
    auth: "Bearer mx_... (admin)",
    summary: "Authorize manual REPLACE, MODIFY, COEXIST, APPROVE, REJECT, or DISMISS resolution.",
  },
];

function DeveloperApiContent({ apiKey, workspaceName }: { apiKey: string; workspaceName: string }) {
  const { notify } = useToast();
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [copied, setCopied] = useState(false);

  // Live workspace-scoped agent retrieval tester
  const [testQuery, setTestQuery] = useState(
    "What depends on auth_service token_protocol in production?",
  );
  const [testContext, setTestContext] = useState("production");
  const [liveResult, setLiveResult] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  const activeSpec = ENDPOINTS[selectedIdx] ?? ENDPOINTS[0];
  const fullUrl = `${API_BASE_URL}${API_PREFIX}${activeSpec.path}`;
  const curlExample = activeSpec.sampleBody
    ? `curl -X ${activeSpec.method} "${fullUrl}" \\\n  -H "Authorization: Bearer <YOUR_WORKSPACE_API_KEY>" \\\n  -H "Content-Type: application/json" \\\n  -d '${activeSpec.sampleBody}'`
    : `curl -X ${activeSpec.method} "${fullUrl}" \\\n  -H "Authorization: Bearer <YOUR_WORKSPACE_API_KEY>"`;

  async function copyCurl() {
    try {
      await navigator.clipboard.writeText(curlExample);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      notify({ kind: "warning", title: "Clipboard blocked" });
    }
  }

  async function handleLiveRetrieve(e: FormEvent) {
    e.preventDefault();
    if (!testQuery.trim()) return;
    setRunning(true);
    try {
      const res = await api.retrieveAgentMemory(apiKey, {
        agent_id: "developer-console-test",
        query: testQuery.trim(),
        context: testContext.trim() ? { environment: testContext.trim() } : {},
        include_conflicts: true,
        include_impact: true,
      });
      setLiveResult(JSON.stringify(res, null, 2));
    } catch (err) {
      setLiveResult(
        JSON.stringify(
          { error: err instanceof ApiError ? err.message : "Request failed" },
          null,
          2,
        ),
      );
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold tracking-tight">Developer API</h1>
          <p className="text-sm text-muted-foreground">
            Workspace-scoped REST interfaces for external AI agents (<code className="font-mono">{workspaceName}</code>).
          </p>
        </div>
        <Button asChild size="sm" variant="outline">
          <a href={`${API_BASE_URL}${API_PREFIX}/docs`} target="_blank" rel="noreferrer">
            Open OpenAPI Swagger UI
          </a>
        </Button>
      </div>

      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        <Card className="h-fit">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">REST Endpoints</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5 text-xs">
            {ENDPOINTS.map((ep, idx) => (
              <button
                key={ep.path}
                type="button"
                onClick={() => setSelectedIdx(idx)}
                className={`flex w-full items-center gap-2 rounded-md border px-3 py-2 text-left transition-colors ${
                  idx === selectedIdx
                    ? "border-primary bg-primary/10 text-foreground"
                    : "border-transparent hover:bg-secondary"
                }`}
              >
                <Badge variant={ep.method === "POST" ? "default" : "outline"}>{ep.method}</Badge>
                <span className="truncate font-mono">{ep.path}</span>
              </button>
            ))}
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Code2 className="h-4 w-4 text-primary" aria-hidden="true" />
                  <CardTitle className="font-mono text-base">
                    {activeSpec.method} {API_PREFIX}
                    {activeSpec.path}
                  </CardTitle>
                </div>
                <Badge variant="outline">{activeSpec.auth}</Badge>
              </div>
              <CardDescription>{activeSpec.summary}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-muted-foreground">
                  Request Example (secret masked — pass your key at runtime)
                </span>
                <Button size="sm" variant="outline" onClick={() => void copyCurl()}>
                  {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                  {copied ? "Copied" : "Copy curl"}
                </Button>
              </div>
              <pre className="overflow-x-auto rounded-md border bg-background p-3.5 font-mono text-xs leading-relaxed">
                {curlExample}
              </pre>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Live Workspace API Tester</CardTitle>
              <CardDescription>
                Executes a real <code className="font-mono">POST /api/v1/agent/retrieve</code>{" "}
                request using your connected workspace key.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3 text-xs">
              <form onSubmit={handleLiveRetrieve} className="flex flex-wrap gap-2">
                <Input
                  value={testQuery}
                  onChange={(e) => setTestQuery(e.target.value)}
                  placeholder="Query..."
                  className="min-w-[240px] flex-1"
                />
                <Input
                  value={testContext}
                  onChange={(e) => setTestContext(e.target.value)}
                  placeholder="environment"
                  className="w-36"
                />
                <Button type="submit" size="sm" disabled={running}>
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  {running ? "Executing..." : "Run Request"}
                </Button>
              </form>
              {liveResult ? (
                <pre className="max-h-96 overflow-auto rounded-md border bg-background p-3.5 font-mono text-[11px]">
                  {liveResult}
                </pre>
              ) : null}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

export default function DeveloperPage() {
  return (
    <AuthGuard>
      {(session) => (
        <DeveloperApiContent apiKey={session.apiKey} workspaceName={session.workspace.name} />
      )}
    </AuthGuard>
  );
}
