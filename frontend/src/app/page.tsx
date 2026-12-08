import {
  Activity,
  ArrowRight,
  Clock,
  Database,
  GitBranch,
  Layers,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import Link from "next/link";

import { LogoMark } from "@/components/layout/logo";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { ConnectionPill } from "@/components/status/connection-pill";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

const INNOVATIONS = [
  {
    icon: Clock,
    title: "Bitemporal Time Machine",
    description:
      "Separates valid time (when a fact was true) from transaction time (when the system learned it) so late-arriving evidence never corrupts past snapshots.",
  },
  {
    icon: ShieldCheck,
    title: "Conflict-Aware Resolution",
    description:
      "Combines deterministic backend policy rules, context separation, and confidence scoring before updating truth—flagging uncertain or disputed claims for human review.",
  },
  {
    icon: GitBranch,
    title: "Knowledge Graph & Impact Radius",
    description:
      "Tracks DEPENDS_ON, SUPPORTS, CONTRADICTS, and DERIVED_FROM edges in PostgreSQL + NetworkX, flagging affected downstream memories for revalidation without false invalidation.",
  },
  {
    icon: Terminal,
    title: "Prompt-Safe Grounded Agent",
    description:
      "Neutralizes embedded instruction-injection directives, distinguishes verified evidence from user claims and AI inferences, and attaches exact source & version citations.",
  },
];

const USE_CASES = [
  {
    title: "Platform & Incident Response",
    detail:
      "Answer exactly which runtime, database engine, or TLS policy production vs staging used during a past incident window, plus which services depend on a rotated key.",
  },
  {
    title: "Auditable Enterprise Governance",
    detail:
      "Replace silent memory overwrites with append-only versions, source reliability lineage, and human-approved conflict resolution logs.",
  },
  {
    title: "Multi-Agent Shared Infrastructure",
    detail:
      "Give autonomous agents tenant-isolated REST interfaces (/agent/memory and /agent/retrieve) backed by hybrid structured + pgvector semantic matching.",
  },
];

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-background text-foreground">
      <header className="sticky top-0 z-20 border-b bg-background/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4 sm:px-6">
          <Link href="/" className="flex items-center gap-2.5">
            <LogoMark className="text-primary" />
            <span className="font-display text-lg font-semibold tracking-tight">MemoraX</span>
            <Badge variant="outline" className="hidden sm:inline-flex">
              SNH-AI-03
            </Badge>
          </Link>
          <div className="flex items-center gap-2">
            <ConnectionPill />
            <ThemeToggle />
            <Button asChild size="sm">
              <Link href="/dashboard">
                Launch Application
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </Button>
          </div>
        </div>
      </header>

      <section className="border-b">
        <div className="mx-auto max-w-6xl px-4 py-16 sm:px-6 lg:py-20">
          <Badge variant="secondary" className="mb-4">
            Bitemporal & Conflict-Aware Memory Infrastructure
          </Badge>
          <h1 className="max-w-3xl font-display text-3xl font-semibold tracking-tight sm:text-5xl">
            Persistent AI memory that knows what was true, when it changed, and what breaks next.
          </h1>
          <p className="mt-5 max-w-2xl text-base leading-relaxed text-muted-foreground">
            MemoraX gives AI agents a verifiable, tenant-isolated memory substrate built on
            append-only bitemporal versions, policy-validated conflict resolution, NetworkX
            dependency impact propagation, and evidence-grounded conversational retrieval.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Button asChild size="lg">
              <Link href="/dashboard">
                Launch Application
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            </Button>
            <Button asChild size="lg" variant="outline">
              <Link href="/developer">Explore Developer API</Link>
            </Button>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
        <div className="grid gap-6 md:grid-cols-2">
          <Card>
            <CardHeader>
              <Badge variant="destructive" className="w-fit">
                The Problem
              </Badge>
              <CardTitle className="mt-2">Why standard agent memory silently fails</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2.5 text-sm text-muted-foreground">
              <p>
                Conventional vector stores overwrite facts silently, mix staging claims with
                production truth, and collapse contradictions into the highest-similarity chunk.
              </p>
              <p>
                Once a fact changes, teams lose what the agent believed last week, why a decision
                was made, and which dependent services relied on the superseded assumption.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <Badge variant="success" className="w-fit">
                The Solution
              </Badge>
              <CardTitle className="mt-2">Deterministic governance + AI reasoning</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2.5 text-sm text-muted-foreground">
              <p>
                In MemoraX, the LLM proposes structured extractions and decisions inside untrusted
                evidence sandboxes, while backend policies own every state transition.
              </p>
              <p>
                Prior versions are never destroyed, uncertain contradictions enter human review, and
                knowledge-graph dependents are automatically flagged for revalidation.
              </p>
            </CardContent>
          </Card>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <h2 className="font-display text-2xl font-semibold tracking-tight">Key Innovations</h2>
        <div className="mt-6 grid gap-4 sm:grid-cols-2">
          {INNOVATIONS.map(({ icon: Icon, title, description }) => (
            <Card key={title}>
              <CardHeader>
                <div className="flex items-center gap-2.5">
                  <div className="flex h-8 w-8 items-center justify-center rounded-md bg-primary/15 text-primary">
                    <Icon className="h-4 w-4" aria-hidden="true" />
                  </div>
                  <CardTitle className="text-lg">{title}</CardTitle>
                </div>
              </CardHeader>
              <CardContent>
                <p className="text-sm leading-relaxed text-muted-foreground">{description}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-primary" aria-hidden="true" />
              <CardTitle>System Architecture</CardTitle>
            </div>
            <CardDescription>
              End-to-end separation between AI proposals, deterministic policies, and bitemporal
              persistence.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="grid gap-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-md border bg-background p-4">
                <p className="font-mono text-xs text-primary">01 · Interface</p>
                <p className="mt-1 font-medium">Next.js + React Flow Console</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Tenant-isolated REST client, SSE chat streaming, interactive graph & Time Machine.
                </p>
              </div>
              <div className="rounded-md border bg-background p-4">
                <p className="font-mono text-xs text-primary">02 · Orchestration</p>
                <p className="mt-1 font-medium">FastAPI Intent & Policy Layer</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Prompt-injection neutralization, deterministic confidence engine, audit logging.
                </p>
              </div>
              <div className="rounded-md border bg-background p-4">
                <p className="font-mono text-xs text-primary">03 · Storage & Graph</p>
                <p className="mt-1 font-medium">PostgreSQL + pgvector + NetworkX</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Bitemporal append-only versions, HNSW cosine search, cycle-safe dependency impact.
                </p>
              </div>
              <div className="rounded-md border bg-background p-4">
                <p className="font-mono text-xs text-primary">04 · Intelligence</p>
                <p className="mt-1 font-medium">Gemini + Sentence Transformers</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Schema-validated extraction/synthesis plus local 384-dim embeddings & telemetry.
                </p>
              </div>
            </div>
          </CardContent>
        </Card>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-8 pb-16 sm:px-6">
        <div className="flex items-center justify-between gap-4">
          <h2 className="font-display text-2xl font-semibold tracking-tight">
            Real-World Applications
          </h2>
          <Button asChild variant="outline" size="sm">
            <Link href="/dashboard">
              <Activity className="h-3.5 w-3.5" aria-hidden="true" />
              Open Console
            </Link>
          </Button>
        </div>
        <div className="mt-6 grid gap-4 md:grid-cols-3">
          {USE_CASES.map((uc) => (
            <Card key={uc.title}>
              <CardHeader>
                <div className="flex items-center gap-2">
                  <Database className="h-4 w-4 text-success" aria-hidden="true" />
                  <CardTitle className="text-base">{uc.title}</CardTitle>
                </div>
              </CardHeader>
              <CardContent>
                <p className="text-sm text-muted-foreground">{uc.detail}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      </section>
    </div>
  );
}
