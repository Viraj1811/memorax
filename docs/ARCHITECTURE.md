# MemoraX Architecture Decisions

Each record states the decision, the reason, and the trade-off. Status: **Accepted** unless noted.

## ADR-1 Monorepo with separate frontend and backend
`frontend/` (Next.js) and `backend/` (FastAPI) live in one repository so API types, docs and
history stay together. They communicate only over the versioned REST API, which is also the
integration surface for external agents. *Trade-off:* two toolchains to run locally.

## ADR-2 Synchronous SQLAlchemy 2 with psycopg 3
Endpoints are plain `def`, executed by FastAPI in a thread pool. This avoids async driver pitfalls on
Windows and keeps transactions simple. Embedding and LLM work will be CPU/network bound and handled
with explicit boundaries in later phases. `prepare_threshold=None` is set so the app also works
behind Supabase's transaction-mode pooler. *Trade-off:* lower peak concurrency than a fully async
stack; acceptable for this workload.

## ADR-3 PostgreSQL on Supabase, pgvector for embeddings
One database holds relational data and vectors, so a memory version and its embedding commit
atomically. Local development uses the `pgvector/pgvector` Docker image; production-like use points
`DATABASE_URL` at Supabase. Supabase is used as a managed PostgreSQL host only; its auth is not used.

## ADR-4 Workspace-scoped API keys for authentication
A workspace is the tenant boundary. Callers authenticate with `Authorization: Bearer mx_...`.
- Keys are random (256-bit); only an HMAC-SHA256 (keyed with `SECRET_KEY`) is stored; the secret is
  shown once.
- Roles: `admin` (manage keys) and `agent` (memory API only).
- Workspaces are created through a bootstrap endpoint guarded by `ADMIN_BOOTSTRAP_TOKEN`; disabled if
  unset. The last active admin key cannot be revoked.
- *Trade-off:* rotating `SECRET_KEY` invalidates all keys. No end-user login in this build; a human UI
  would use an admin key (Phase 8).

## ADR-5 Tenant isolation by construction
Every workspace-owned table carries `workspace_id`. Services take `workspace_id` from the
authenticated context, never from the request body. Foreign-workspace resources return 404.
PostgreSQL row-level security may be added in Phase 13 as defence in depth.

## ADR-6 Uniform error envelope and request correlation
All errors use `{"error": {code, message, details, request_id}}`. A request ID (generated or a safe
client-provided value) is logged on every line and returned in `X-Request-ID`. Validation errors omit
submitted input to avoid reflecting secrets. Logs are JSON-capable for machine processing.

## ADR-7 Health vs. readiness
`/health` is a liveness probe that never touches the database. `/ready` runs `SELECT 1` and compares
the `alembic_version` table to the head revision in the shipped migration scripts, returning 503 with
a full diagnostic body when not ready. The frontend reads both.

## ADR-8 Memory model (Accepted, Phase 2)
Bi-temporal and append-only: a `memory` is a stable identity (`row_version` for optimistic
concurrency, `idempotency_key` for deduplication); each `memory_version` records the fact,
`valid_from`/`valid_to` (when it was true in the world) and `recorded_at`/`superseded_at` (when the
system learned and superseded it). "Replace" and updates close the old version's validity without
mutating or deleting historical rows. Provenance (`sources` with reliability and content hash) and
audit (`resolution_events`) are attached to every change. Supporting tables cover
`memory_relationships`, `conflicts`, `conversations`, `messages`, `inference_metrics`, and
`benchmark_results`.

## ADR-9 AI proposes, rules decide (Accepted, Phases 3 and 4)
The model (`GeminiLLMProvider` behind `LLMProvider`) only *proposes* structured extractions
(`LLMExtractionResult`) and candidate conflict resolutions (`LLMResolutionProposal`) as
schema-validated JSON. `PolicyValidator` and `ConflictResolutionEngine` deterministically enforce
invariants (trusted memory is never overwritten by weaker or uncertain evidence; newer timestamps
are not treated as automatically correct; low-reliability claims are flagged rather than blindly
rejected; all versions are preserved append-only) and record complete `ResolutionEvent` audit logs.
Untrusted text is passed strictly inside `<untrusted_input>...</untrusted_input>` data blocks.
In Phase 7, `IntentRouter` and `AgentService` wrap all retrieved memories, source quotes, and
conversation history inside `<untrusted_evidence>...</untrusted_evidence>`, neutralize embedded
injection directives, enforce deterministic context/bitemporal separation, distinguish
`VERIFIED_EVIDENCE`, `USER_PROVIDED_CLAIM`, `DISPUTED_EVIDENCE`, and `AI_GENERATED_INFERENCE`, and
prevent LLM output from fabricating certainty when evidence is missing, disputed, or ambiguous.

## ADR-10 Embeddings and hybrid retrieval (Accepted, Phase 3)
`SentenceTransformerEmbeddingProvider` runs `sentence-transformers/all-MiniLM-L6-v2` (384
dimensions) locally, normalized for cosine similarity. `HybridRetrievalService` performs normalized
entity/predicate matching before vector similarity scoring (using `pgvector` `<=>` cosine distance
on PostgreSQL and exact cosine fallback on SQLite). Measured model load (~15.6s cold) and encode
latency are recorded in `inference_metrics`. Semantic similarity alone never proves contradiction.

## ADR-11 Graph and impact analysis (Accepted, Phase 6)
Dependencies (`memory_relationships` with `VERIFIED` vs `AI_SUGGESTED` provenance and required
evidence) and auditable `impact_events` live in PostgreSQL. `KnowledgeGraphService` and
`ImpactAnalysisService` build workspace-scoped NetworkX graphs per request for cycle-safe BFS
traversal, configurable review-priority scoring, and non-destructive revalidation flagging
(`memories.needs_revalidation` without falsely marking downstream memories invalid), returning React
Flow-compatible node and edge payloads; the database remains the single source of truth.

## ADR-12 Frontend
Next.js App Router with TypeScript strict, Tailwind and shadcn/ui-style components. All backend calls
go through one typed client with timeouts, cancellation and error mapping. Theme via `next-themes`.
System fonts are used (no build-time font download). Modules not yet built appear in the sidebar as
non-interactive "Phase N" entries so the UI never implies unavailable functionality.
