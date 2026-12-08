"use client";

import { AlertTriangle, MessageSquarePlus, MessagesSquare, Send, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { AuthGuard } from "@/components/auth/auth-guard";
import { EmptyState } from "@/components/feedback/empty-state";
import { LoadingState } from "@/components/feedback/loading-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { CertaintyBadge, ClaimOriginBadge, MemoryStatusBadge } from "@/components/ui/status-badge";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api-client";
import type { ChatResponse, ConversationRead, MessageRead } from "@/types/api";

function PlaygroundContent({ apiKey }: { apiKey: string }) {
  const { notify } = useToast();
  const [conversations, setConversations] = useState<ConversationRead[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageRead[]>([]);
  const [latestTurn, setLatestTurn] = useState<ChatResponse | null>(null);

  const [prompt, setPrompt] = useState("");
  const [envContext, setEnvContext] = useState("");
  const [validAt, setValidAt] = useState("");
  const [knownAt, setKnownAt] = useState("");
  const [explicitStore, setExplicitStore] = useState(false);
  const [storeMode, setStoreMode] = useState<"explicit_only" | "never">("explicit_only");
  const [useLlm, setUseLlm] = useState(false);
  const [useStream, setUseStream] = useState(true);

  const [streamingDraft, setStreamingDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [loadingList, setLoadingList] = useState(true);

  const loadConversations = useCallback(async () => {
    setLoadingList(true);
    try {
      const res = await api.listConversations(apiKey, 25, 0);
      setConversations(res.items);
    } catch (err) {
      notify({
        kind: "error",
        title: "Could not load conversations",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    } finally {
      setLoadingList(false);
    }
  }, [apiKey, notify]);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  async function selectConversation(convId: string) {
    setActiveConvId(convId);
    setLatestTurn(null);
    try {
      const detail = await api.getConversation(apiKey, convId);
      setMessages(detail.messages);
    } catch (err) {
      notify({
        kind: "error",
        title: "Failed to load conversation history",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    }
  }

  function startNewConversation() {
    setActiveConvId(null);
    setMessages([]);
    setLatestTurn(null);
    setStreamingDraft("");
  }

  async function handleSend(e: FormEvent) {
    e.preventDefault();
    const trimmed = prompt.trim();
    if (!trimmed) return;

    setSending(true);
    setStreamingDraft("");
    const contextObj = envContext.trim() ? { environment: envContext.trim() } : {};

    try {
      const reqPayload = {
        message: trimmed,
        conversation_id: activeConvId ?? undefined,
        context: contextObj,
        scope: envContext.trim() || undefined,
        valid_at: validAt ? new Date(validAt).toISOString() : undefined,
        known_at: knownAt ? new Date(knownAt).toISOString() : undefined,
        store_mode: storeMode,
        explicit_store: explicitStore,
        use_llm: useLlm,
        top_k: 8,
      };

      const result = useStream
        ? await api.chatStream(apiKey, reqPayload, {
            onToken: (delta) => setStreamingDraft((prev) => prev + delta),
          })
        : await api.chat(apiKey, reqPayload);

      setLatestTurn(result);
      setActiveConvId(result.conversation_id);
      setPrompt("");
      setStreamingDraft("");

      const detail = await api.getConversation(apiKey, result.conversation_id);
      setMessages(detail.messages);
      await loadConversations();

      if (result.ingested_result?.outcomes.length) {
        notify({
          kind: "success",
          title: `Memory ingestion executed (${result.ingested_result.outcomes[0]?.decision})`,
          description: result.ingested_result.outcomes[0]?.explanation,
        });
      }
    } catch (err) {
      notify({
        kind: "error",
        title: "Chat request failed",
        description: err instanceof ApiError ? err.message : "Unknown error",
      });
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold tracking-tight">AI Playground</h1>
          <p className="text-sm text-muted-foreground">
            Context-aware agent with 9-stage retrieval, explicit ingestion controls, source
            citations, and bitemporal coordinates.
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={startNewConversation}>
          <MessageSquarePlus className="h-3.5 w-3.5" aria-hidden="true" />
          New Conversation
        </Button>
      </div>

      <div className="grid gap-4 lg:grid-cols-[240px_1fr_340px]">
        {/* Left: Conversations & Mode Controls */}
        <Card className="h-fit">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">Retrieval & Ingestion Mode</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="space-y-1">
              <label htmlFor="pg-env" className="text-muted-foreground">
                Environment / Scope Filter
              </label>
              <Input
                id="pg-env"
                placeholder="e.g. production, staging"
                value={envContext}
                onChange={(e) => setEnvContext(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="pg-valid" className="text-muted-foreground">
                Valid At (optional)
              </label>
              <Input
                id="pg-valid"
                type="datetime-local"
                value={validAt}
                onChange={(e) => setValidAt(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="pg-known" className="text-muted-foreground">
                Known At (optional)
              </label>
              <Input
                id="pg-known"
                type="datetime-local"
                value={knownAt}
                onChange={(e) => setKnownAt(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <label htmlFor="pg-store-mode" className="text-muted-foreground">
                Memory Storage Policy
              </label>
              <Select
                id="pg-store-mode"
                value={storeMode}
                onChange={(e) => setStoreMode(e.target.value as "explicit_only" | "never")}
                className="w-full"
              >
                <option value="explicit_only">Explicit Updates Only</option>
                <option value="never">Read-Only Retrieval</option>
              </Select>
            </div>
            <label className="flex items-center gap-2 pt-1">
              <input
                type="checkbox"
                checked={explicitStore}
                onChange={(e) => setExplicitStore(e.target.checked)}
              />
              <span>Explicitly ingest turn</span>
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} />
              <span>Use Gemini LLM synthesis</span>
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={useStream}
                onChange={(e) => setUseStream(e.target.checked)}
              />
              <span>Stream SSE response</span>
            </label>

            <div className="border-t pt-3">
              <p className="mb-2 font-medium text-foreground">Conversations</p>
              {loadingList ? (
                <LoadingState label="Loading..." />
              ) : conversations.length === 0 ? (
                <p className="text-muted-foreground">No saved conversations yet.</p>
              ) : (
                <ul className="max-h-56 space-y-1 overflow-y-auto">
                  {conversations.map((c) => (
                    <li key={c.id}>
                      <button
                        type="button"
                        onClick={() => void selectConversation(c.id)}
                        className={`w-full truncate rounded px-2 py-1.5 text-left transition-colors ${
                          activeConvId === c.id
                            ? "bg-primary/15 font-medium text-primary"
                            : "text-muted-foreground hover:bg-secondary"
                        }`}
                      >
                        {c.title}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Center: Conversation Thread */}
        <Card className="flex min-h-[540px] flex-col">
          <CardHeader className="border-b py-3.5">
            <div className="flex items-center justify-between gap-2">
              <CardTitle className="text-sm">Conversation Thread</CardTitle>
              {latestTurn ? (
                <div className="flex items-center gap-2">
                  <Badge variant="outline">{latestTurn.intent}</Badge>
                  <CertaintyBadge level={latestTurn.certainty_level} />
                </div>
              ) : null}
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-between p-4">
            <div className="flex-1 space-y-3 overflow-y-auto pb-4">
              {messages.length === 0 && !streamingDraft ? (
                <EmptyState
                  icon={MessagesSquare}
                  title="Ask your workspace memory"
                  description="Try asking a context-specific question, querying historical knowledge ('What did we know on December 1?'), asking about conflicts, or inspecting dependency impact."
                />
              ) : (
                messages.map((msg) => {
                  const summary = msg.decision_summary as {
                    certainty_level?: string;
                    intent?: string;
                    needs_clarification?: boolean;
                  };
                  return (
                    <div
                      key={msg.id}
                      className={`rounded-lg border p-3.5 text-sm ${
                        msg.role === "USER"
                          ? "ml-8 border-primary/30 bg-primary/10"
                          : "mr-4 bg-background"
                      }`}
                    >
                      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                        <span className="font-mono font-medium text-foreground">{msg.role}</span>
                        <div className="flex items-center gap-1.5">
                          {summary.intent ? <Badge variant="outline">{summary.intent}</Badge> : null}
                          {summary.certainty_level ? (
                            <CertaintyBadge level={summary.certainty_level} />
                          ) : null}
                        </div>
                      </div>
                      <p className="whitespace-pre-wrap leading-relaxed text-foreground">
                        {msg.content}
                      </p>
                      {msg.retrieved_memory_ids.length > 0 ? (
                        <p className="mt-2 font-mono text-[11px] text-muted-foreground">
                          Cited {msg.retrieved_memory_ids.length} memory ID(s)
                        </p>
                      ) : null}
                    </div>
                  );
                })
              )}

              {streamingDraft ? (
                <div className="mr-4 rounded-lg border bg-background p-3.5 text-sm">
                  <p className="mb-1 font-mono text-xs text-primary">ASSISTANT (streaming...)</p>
                  <p className="whitespace-pre-wrap">{streamingDraft}</p>
                </div>
              ) : null}
            </div>

            <form onSubmit={handleSend} className="flex gap-2 border-t pt-3">
              <Input
                placeholder="Ask a question, query history/conflicts, or write 'Remember that...' to ingest..."
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                disabled={sending}
              />
              <Button type="submit" disabled={sending || !prompt.trim()}>
                <Send className="h-3.5 w-3.5" aria-hidden="true" />
                {sending ? "Running..." : "Send"}
              </Button>
            </form>
          </CardContent>
        </Card>

        {/* Right: Citations, Resolution Explanations & Telemetry */}
        <Card className="h-fit">
          <CardHeader className="border-b py-3.5">
            <CardTitle className="text-sm">Citations & Pipeline Trace</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 pt-4 text-xs">
            {!latestTurn ? (
              <p className="text-muted-foreground">
                Send a message to inspect retrieved evidence citations, provenance origin tiers,
                conflict checks, and real latency/token telemetry.
              </p>
            ) : (
              <>
                {latestTurn.needs_clarification && latestTurn.clarification_question ? (
                  <div className="rounded-md border border-warning/40 bg-warning/10 p-3">
                    <div className="flex items-center gap-1.5 font-medium text-warning">
                      <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                      Clarification Needed
                    </div>
                    <p className="mt-1 text-foreground">{latestTurn.clarification_question}</p>
                  </div>
                ) : null}

                {latestTurn.ingested_result?.outcomes.length ? (
                  <div className="space-y-1.5 rounded-md border border-primary/30 bg-primary/5 p-3">
                    <div className="flex items-center gap-1.5 font-medium text-primary">
                      <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                      Resolution Explanation
                    </div>
                    {latestTurn.ingested_result.outcomes.map((o) => (
                      <p key={o.resolution_event.id} className="text-muted-foreground">
                        <strong>{o.decision}:</strong> {o.explanation}
                      </p>
                    ))}
                  </div>
                ) : null}

                <div className="rounded-md border bg-background p-3 font-mono text-[11px]">
                  <p>
                    Latency: {latestTurn.telemetry.total_latency_ms} ms (ret{" "}
                    {latestTurn.telemetry.retrieval_latency_ms} ms)
                  </p>
                  <p>
                    Tokens: {latestTurn.telemetry.total_tokens} · Retrieved:{" "}
                    {latestTurn.telemetry.retrieved_count} · Stored:{" "}
                    {latestTurn.telemetry.stored_count}
                  </p>
                  <p>
                    Prompt injections neutralized:{" "}
                    {latestTurn.pipeline_trace.prompt_injection_signals_neutralized}
                  </p>
                </div>

                <div className="space-y-2">
                  <p className="font-medium text-foreground">
                    Evidence Citations ({latestTurn.citations.length})
                  </p>
                  {latestTurn.citations.length === 0 ? (
                    <p className="text-muted-foreground">No grounded memories matched.</p>
                  ) : (
                    latestTurn.citations.map((cit) => (
                      <div key={cit.memory_id} className="space-y-1.5 rounded-md border bg-background p-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <ClaimOriginBadge origin={cit.claim_origin} />
                          <MemoryStatusBadge status={cit.status} />
                          <Badge variant="outline">v{cit.version_number}</Badge>
                        </div>
                        <p className="font-mono font-medium text-foreground">
                          {cit.subject}.{cit.predicate} ({cit.scope})
                        </p>
                        <p className="text-muted-foreground">{cit.statement}</p>
                        <p className="font-mono text-[11px] text-muted-foreground">
                          Source: {cit.source_type}:{cit.source_identifier} · Rank{" "}
                          {(cit.rank_score * 100).toFixed(0)}% · Conf{" "}
                          {(cit.confidence * 100).toFixed(0)}%
                        </p>
                      </div>
                    ))
                  )}
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function PlaygroundPage() {
  return <AuthGuard>{(session) => <PlaygroundContent apiKey={session.apiKey} />}</AuthGuard>;
}
