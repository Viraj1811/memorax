"use client";

import { CheckCircle2, Play, Sparkles } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api-client";

interface DemoStepLog {
  step: string;
  status: "done" | "error";
  detail: string;
}

export function GuidedDemoPanel({
  apiKey,
  onCompleted,
}: {
  apiKey: string;
  onCompleted?: () => void;
}) {
  const { notify } = useToast();
  const [running, setRunning] = useState(false);
  const [logs, setLogs] = useState<DemoStepLog[]>([]);
  const [retrievalAnswer, setRetrievalAnswer] = useState<string | null>(null);

  async function runGuidedDemo() {
    setRunning(true);
    setLogs([]);
    setRetrievalAnswer(null);
    const runTag = new Date().toISOString().replace(/[:.]/g, "-");
    const stepLogs: DemoStepLog[] = [];

    const pushLog = (step: string, status: "done" | "error", detail: string) => {
      stepLogs.push({ step, status, detail });
      setLogs([...stepLogs]);
    };

    try {
      // Step 1: Create verified baseline production & staging facts + dependency link.
      const authMem = await api.createMemory(apiKey, {
        subject: "auth_service",
        predicate: "token_protocol",
        structured_value: { algorithm: "JWT-RS256", ttl_minutes: 15 },
        statement: "auth_service issues JWT-RS256 tokens with a 15 minute TTL in production.",
        scope: "production",
        context: { environment: "production", region: "us-east-1" },
        confidence: 0.95,
        status: "ACTIVE",
        valid_from: "2026-11-01T00:00:00Z",
        recorded_at: "2026-11-01T00:00:00Z",
        source: {
          source_type: "architecture_doc",
          source_identifier: `ADR-AUTH-${runTag}`,
          title: "Auth Service Token Spec (Synthetic Demo)",
          original_evidence:
            "Verified architecture doc: auth_service signs JWT-RS256 tokens with 15m TTL in production.",
          source_timestamp: "2026-11-01T00:00:00Z",
          configured_reliability: 0.95,
          metadata_json: { synthetic_demo: true, claim_origin: "VERIFIED_EVIDENCE" },
        },
      });

      const edgeMem = await api.createMemory(apiKey, {
        subject: "edge_gateway",
        predicate: "token_verifier",
        structured_value: { verifier: "auth_service_jwks", mode: "strict" },
        statement: "edge_gateway validates requests using auth_service JWT-RS256 keys.",
        scope: "production",
        context: { environment: "production" },
        confidence: 0.92,
        status: "ACTIVE",
        valid_from: "2026-11-05T00:00:00Z",
        recorded_at: "2026-11-05T00:00:00Z",
        source: {
          source_type: "architecture_doc",
          source_identifier: `ADR-EDGE-${runTag}`,
          original_evidence: "edge_gateway depends on auth_service JWT-RS256 JWKS endpoint.",
          source_timestamp: "2026-11-05T00:00:00Z",
          configured_reliability: 0.93,
          metadata_json: { synthetic_demo: true, claim_origin: "VERIFIED_EVIDENCE" },
        },
      });

      await api.createMemory(apiKey, {
        subject: "auth_service",
        predicate: "token_protocol",
        structured_value: { algorithm: "JWT-RS256", ttl_minutes: 60 },
        statement: "auth_service uses a 60 minute TTL in staging.",
        scope: "staging",
        context: { environment: "staging" },
        confidence: 0.9,
        status: "ACTIVE",
        valid_from: "2026-11-02T00:00:00Z",
        recorded_at: "2026-11-02T00:00:00Z",
        source: {
          source_type: "runbook",
          source_identifier: `STG-RUNBOOK-${runTag}`,
          original_evidence: "Staging allows 60 minute JWT TTL for QA testing.",
          source_timestamp: "2026-11-02T00:00:00Z",
          configured_reliability: 0.9,
          metadata_json: { synthetic_demo: true, claim_origin: "VERIFIED_EVIDENCE" },
        },
      });

      await api.createGraphRelationship(apiKey, {
        source_memory_id: edgeMem.id,
        target_memory_id: authMem.id,
        relationship_type: "DEPENDS_ON",
        provenance_kind: "VERIFIED",
        confidence: 0.94,
        evidence_quote: "edge_gateway verifies JWTs issued by auth_service.",
      });
      pushLog(
        "1. Baseline + Graph Edge",
        "done",
        "Created production/staging auth_service facts and linked edge_gateway DEPENDS_ON auth_service.",
      );

      // Step 2: Bitemporal version update triggering automatic ImpactEvent & needs_revalidation.
      await api.appendMemoryVersion(apiKey, authMem.id, {
        structured_value: { algorithm: "EdDSA", ttl_minutes: 15 },
        statement: "auth_service rotated production token signing to EdDSA on Dec 2.",
        expected_row_version: authMem.row_version,
        valid_from: "2026-12-02T00:00:00Z",
        change_reason: "guided_demo_key_rotation",
        action: "REPLACE",
        source: {
          source_type: "release_note",
          source_identifier: `REL-EDDSA-${runTag}`,
          original_evidence: "Migrated auth_service signing key from RS256 to EdDSA on Dec 2.",
          source_timestamp: "2026-12-02T12:00:00Z",
          configured_reliability: 0.96,
          metadata_json: { synthetic_demo: true, claim_origin: "VERIFIED_EVIDENCE" },
        },
      });
      pushLog(
        "2. Bitemporal REPLACE + Impact",
        "done",
        "Appended v2 (EdDSA) preserving v1 historically, flagging edge_gateway for revalidation.",
      );

      // Step 3: Conflicting low-reliability user claim via /agent/memory (deterministic rule engine).
      await api.ingestAgentMemory(apiKey, {
        agent_id: "guided-demo-slack-bot",
        claim_origin: "USER_PROVIDED_CLAIM",
        use_llm_analysis: false,
        source: {
          source_type: "slack",
          source_identifier: `slack://demo/${runTag}`,
          original_evidence: "Unverified Slack note claiming auth_service uses HS256 with 120m TTL.",
          source_timestamp: "2026-12-03T09:00:00Z",
          configured_reliability: 0.42,
          metadata_json: { synthetic_demo: true },
        },
        facts: [
          {
            subject: "auth_service",
            predicate: "token_protocol",
            value: { algorithm: "HS256", ttl_minutes: 120 },
            statement: "auth_service supposedly switched to HS256 with 120m TTL in production.",
            scope: "production",
            context: { environment: "production" },
            confidence: 0.52,
            is_uncertain: true,
            uncertainty_level: "uncertain",
          },
        ],
      });
      pushLog(
        "3. Conflict Ingestion",
        "done",
        "Ingested low-reliability conflicting claim; flagged conflict for review without overwriting verified truth.",
      );

      // Step 4: Live retrieval pipeline query returning citations, conflicts, and impact radius.
      const retrieval = await api.retrieveAgentMemory(apiKey, {
        agent_id: "guided-demo-inspector",
        query: "What depends on auth_service token_protocol in production and are there conflicts?",
        context: { environment: "production" },
        include_conflicts: true,
        include_impact: true,
      });
      setRetrievalAnswer(
        `Retrieved ${retrieval.citations.length} citation(s), certainty="${retrieval.certainty_level}", ` +
          `${retrieval.conflicts.length} open conflict(s), ` +
          `${retrieval.impact_analysis?.direct_impact_count ?? 0} direct impact(s).`,
      );
      pushLog(
        "4. Live Retrieval Verification",
        "done",
        "Executed real 9-stage retrieval pipeline returning citations, conflict details, and blast radius.",
      );

      notify({
        kind: "success",
        title: "Guided demo completed",
        description: "Real synthetic records were created in your workspace across all tables.",
      });
      onCompleted?.();
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Guided demo execution failed.";
      pushLog("Demo Execution", "error", msg);
      notify({ kind: "error", title: "Guided demo failed", description: msg });
    } finally {
      setRunning(false);
    }
  }

  return (
    <Card className="border-primary/30 bg-card">
      <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-primary" aria-hidden="true" />
            <CardTitle className="text-lg">Interactive Guided Demo</CardTitle>
            <Badge variant="warning">Synthetic Dataset</Badge>
          </div>
          <CardDescription className="mt-1">
            Runs real backend writes & retrievals (memory creation, graph edge, bitemporal REPLACE,
            conflict detection, and 9-stage retrieval) inside this workspace.
          </CardDescription>
        </div>
        <Button onClick={runGuidedDemo} disabled={running} size="sm">
          <Play className="h-3.5 w-3.5" aria-hidden="true" />
          {running ? "Running Live Pipeline..." : "Run Live Demo Flow"}
        </Button>
      </CardHeader>
      {logs.length > 0 ? (
        <CardContent className="space-y-3 border-t pt-4">
          <ul className="space-y-2 text-xs">
            {logs.map((entry) => (
              <li key={entry.step} className="flex items-start gap-2">
                <CheckCircle2
                  className={
                    entry.status === "done"
                      ? "mt-0.5 h-3.5 w-3.5 shrink-0 text-success"
                      : "mt-0.5 h-3.5 w-3.5 shrink-0 text-destructive"
                  }
                  aria-hidden="true"
                />
                <div>
                  <span className="font-medium text-foreground">{entry.step}: </span>
                  <span className="text-muted-foreground">{entry.detail}</span>
                </div>
              </li>
            ))}
          </ul>
          {retrievalAnswer ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border bg-background p-3 text-xs">
              <span className="font-mono text-foreground">{retrievalAnswer}</span>
              <div className="flex flex-wrap gap-2">
                <Link href="/memories" className="text-primary underline-offset-4 hover:underline">
                  Explorer
                </Link>
                <Link href="/conflicts" className="text-primary underline-offset-4 hover:underline">
                  Conflicts
                </Link>
                <Link href="/graph" className="text-primary underline-offset-4 hover:underline">
                  Graph
                </Link>
                <Link href="/time-machine" className="text-primary underline-offset-4 hover:underline">
                  Time Machine
                </Link>
              </div>
            </div>
          ) : null}
        </CardContent>
      ) : null}
    </Card>
  );
}
