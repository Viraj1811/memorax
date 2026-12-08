# MemoraX Development Plan

Status legend: ✅ complete · 🟡 implemented, verification incomplete · ⬜ not started

## Progress summary

| Phase | Name | Status |
|------:|------|:------:|
| 0 | Project instructions, plan and architecture | ✅ |
| 1 | Project foundation | 🟡 |
| 2 | Memory data model and persistence | 🟡 |
| 3 | Structured fact extraction | ✅ |
| 4 | Embeddings and semantic matching | ✅ |
| 5 | Conflict detection and decision engine | ✅ |
| 6 | Human verification and decision audit logs | ✅ |
| 7 | Dependency tracking and impact analysis | ✅ |
| 8 | Context-aware retrieval and agent REST API | ✅ |
| 9 | Memory explorer and interactive graph | ✅ |
| 10 | Memory Time Machine | ✅ |
| 11 | Conversational playground | ✅ |
| 12 | Baseline comparison and evaluation | ✅ |
| 13 | Hardening, end-to-end tests and submission | ⬜ |

## Phase details

### Phase 0 — Instructions, plan, architecture ✅
- **Deliverables:** `CLAUDE.md`, `DEVELOPMENT_PLAN.md`, `docs/ARCHITECTURE.md`, `THIRD_PARTY.md`.
- **Acceptance:** documents exist and are consistent with the problem statement.

### Phase 1 — Project foundation 🟡
- **Depends on:** Phase 0.
- **Scope:** monorepo; Next.js shell (sidebar, top bar, light/dark theme, API client, loading/error
  components); FastAPI app (settings, SQLAlchemy, Alembic, CORS, structured logging, global error
  handling, `/api/v1` health + readiness, workspace/API-key auth foundation); Docker Compose
  PostgreSQL; README with Windows instructions; backend and frontend tests.
- **Acceptance criteria:**
  - [ ] Frontend starts — *not yet verified (see log)*
  - [ ] Backend starts — *not yet verified*
  - [ ] Frontend communicates with backend and shows real status — *not yet verified*
  - [x] Database configuration is validated (settings validators; unit tests written; readiness check)
  - [ ] Health endpoint works — *tests written, not yet executed*
  - [ ] Frontend production build succeeds — *not yet verified*
  - [ ] Basic tests pass — *not yet executed*
- **Remaining work to close the phase:** run the commands under "Verification checklist" on a
  machine with network access and tick the boxes above.

### Phase 2 — Memory data model and persistence 🟡
- **Depends on:** 1.
- **Scope:** pgvector extension migration (`0002`); tables for `sources`, `memories`,
  `memory_versions` (append-only bitemporal with `valid_from`/`valid_to` and
  `recorded_at`/`superseded_at`), `memory_relationships`, `conflicts`, `resolution_events`,
  `conversations`, `messages`, `inference_metrics`, `benchmark_results`; configurable
  `EMBEDDING_MODEL` / `EMBEDDING_DIMENSION`; workspace-scoped repository layer with optimistic
  concurrency (`row_version`), `SELECT ... FOR UPDATE`, transactional rollbacks, and idempotent
  ingestion; memory, provenance, relationship, and conflict endpoints; deterministic synthetic seed
  script (`python -m app.db.seed`).
- **Features:** 2, 6 (schema), 7 (schema).
- **Acceptance:**
  - [x] Migrations upgrade/downgrade cleanly on SQLite and generate PostgreSQL + pgvector DDL
  - [x] Every query is workspace-scoped with cross-workspace isolation tests (404)
  - [x] Versions are append-only and never mutated or deleted on updates
  - [x] Bitemporal queries, transactions, concurrency protection, and idempotent ingestion tested
  - [ ] Live execution against PostgreSQL with the `pgvector` C extension installed — *not yet run
    (local environment lacks Docker and pgvector extension binaries on PostgreSQL 18)*

### Phase 3 — Structured fact extraction ✅
- **Depends on:** 2.
- **Scope:** provider-independent `LLMProvider` interface (`app/services/llm/base.py`) with
  `GeminiLLMProvider` (`google-genai`); Pydantic extraction schemas (`app/schemas/extraction.py`)
  for multiple facts, `subject`, `predicate`, `value`, `previous_value`, `context`, `valid_from`,
  `valid_to`, `evidence_quote`, `event_type`, `negated`, `uncertainty`, `related_entities`, and
  `dependencies`; deterministic entity/predicate/temporal normalization (`app/services/normalization.py`)
  that preserves unknown values and never invents missing dates; `<untrusted_input>` prompt-injection
  delimiters; bounded retry, timeout, rate-limit, and missing-config error handling; inference
  telemetry tracking (`inference_metrics`); `POST /api/v1/memories/extract`.
- **Features:** 1.
- **Acceptance:**
  - [x] Invalid or adversarial model output is rejected / retried with bounded retries
  - [x] Injection delimiter escaping, single/multiple facts, negation, ambiguity, and date rules tested
  - [x] Provider is swappable behind `LLMProvider`; missing/failing config handled cleanly
  - [x] No API keys or unnecessary private payloads leak to logs

### Phase 4 — Embeddings and semantic matching ✅ *(delivered alongside Phase 3)*
- **Depends on:** 2, 3.
- **Scope:** local `SentenceTransformerEmbeddingProvider` (`sentence-transformers/all-MiniLM-L6-v2`,
  384-dim); `HybridRetrievalService` performing normalized entity/predicate matching before vector
  similarity search (`pgvector` `<=>` cosine distance on PostgreSQL, cosine similarity on SQLite);
  `contradiction_proven=False` guardrail so similarity alone never proves contradiction;
  `POST /api/v1/memories/search`.
- **Features:** 3.
- **Acceptance:**
  - [x] Nearest-neighbour candidates returned with similarity scores and structured match priority
  - [x] Measured latency recorded in `inference_metrics`
  - [x] Tests pass with the real local `SentenceTransformer` model and workspace isolation

### Phase 5 — Conflict detection and decision engine ✅
- **Depends on:** 3, 4.
- **Scope:** hybrid `ConflictResolutionEngine` (`app/services/conflict_engine.py`) combining LLM
  semantic proposals (`LLMResolutionProposal`) with deterministic `PolicyValidator` rules
  (`app/services/policy_validator.py`) and transparent heuristic `ConfidenceEngine`
  (`app/services/confidence.py`); supports `CREATE`, `MERGE`, `REPLACE`, `MODIFY`, `COEXIST`,
  `REJECT`, `FLAG_FOR_REVIEW`; detects all 8 conflict types (`DIRECT_CONTRADICTION`,
  `TEMPORAL_SUPERSESSION`, `CONTEXTUAL_DIFFERENCE`, `DUPLICATE_INFORMATION`,
  `PARTIAL_MODIFICATION`, `AMBIGUOUS_INFORMATION`, `UNVERIFIED_SOURCE_CONFLICT`,
  `DEPENDENCY_INCONSISTENCY`); transactional `POST /api/v1/memories/ingest` (with `ingestion_records`
  idempotency) and dry-run `POST /api/v1/conflicts/analyze`.
- **Features:** 4, 5, 6, 8.
- **Acceptance:**
  - [x] Deterministic rule tests for every policy rule and all 7 decisions (36 tests)
  - [x] Uncertain conflicts and weaker evidence never silently overwrite verified memories
  - [x] Full version history preserved; duplicate/idempotent ingestion and concurrency protected

### Phase 6 — Human verification and decision audit logs 🟡 *(backend API complete; UI pending)*
- **Depends on:** 5.
- **Scope:** authorized manual review endpoint `POST /api/v1/conflicts/{id}/resolve` (admin key
  required; agent keys receive `403`), machine-readable resolution audit log endpoint
  `GET /api/v1/resolutions` with structured `incoming_fact`, `existing_memory_ids`,
  `detected_conflict_type`, `applicable_rules`, `supporting_evidence`, `conflicting_evidence`,
  `confidence_breakdown`, `affected_memory_ids`, and `explanation` (migration `0003`).
- **Features:** 15, 16.
- **Acceptance:**
  - [x] Flagged conflicts block auto-resolution until reviewed by an authorized admin key
  - [x] Every decision writes a complete machine-readable `ResolutionEvent` audit record
  - [ ] Frontend review queue and audit export UI — *pending frontend phases*

### Phase 7 — Dependency tracking and impact analysis
- **Depends on:** 2, 5.
- **Scope:** dependency links between memories; NetworkX graph built from the database; impact
  analysis of changing a memory (transitive dependents, severity); API.
- **Features:** 11, 13.
- **Acceptance:** cycle handling; impact results verified against hand-computed fixtures.

### Phase 8 — Context-aware retrieval and agent REST API
- **Depends on:** 4, 5.
- **Scope:** retrieval that honours validity at a point in time, confidence and context; stable
  documented endpoints for agents (ingest, query, resolve); API key management UI.
- **Features:** 9, 18.
- **Acceptance:** retrieval never returns superseded memories unless asked; OpenAPI documented;
  agent-role keys cannot administer.

### Phase 9 — Memory explorer and interactive graph
- **Depends on:** 7, 8.
- **Scope:** memory browser; React Flow graph of memories, versions and dependencies; filters.
- **Features:** 10.
- **Acceptance:** graph reflects real data; Playwright test of graph interactions.

### Phase 10 — Memory Time Machine 🟡 *(backend temporal reasoning complete; UI pending)*
- **Depends on:** 5, 9.
- **Scope:** reusable `TemporalQueryService` (`app/services/temporal.py`) and UTC
  natural-language temporal query interpreter (`app/services/temporal_parser.py`); migration
  `0004_bitemporal_original_valid_to.py` preserving `original_valid_to` on `memory_versions` so
  late-arriving evidence and retroactive corrections reconstruct prior `known_at` snapshots cleanly;
  distinguishes valid time (`valid_at`) vs transaction time (`known_at`), future-effective changes,
  and expired memories; endpoints `GET /api/v1/memories/timeline`,
  `GET /api/v1/memories/snapshot`, `GET /api/v1/memories/compare`, and
  `GET /api/v1/memories/{id}/history` returning `memory_version_id` and `source` provenance.
- **Features:** 12.
- **Acceptance:**
  - [x] Results match bitemporal version history and boundary timestamps exactly
  - [x] Late evidence, retroactive corrections, future-effective, expired, and NL queries tested
  - [ ] Frontend Time Machine timeline UI — *pending frontend phases*

### Phase 11 — Conversational playground
- **Depends on:** 3, 5, 8.
- **Scope:** chat UI where an agent uses MemoraX memories and writes new ones through the real
  pipeline; shows decisions made per turn.
- **Features:** 14.
- **Acceptance:** all responses come from the configured provider; decisions displayed come from the
  audit log.

### Phase 12 — Baseline comparison and evaluation
- **Depends on:** 5, 8.
- **Scope:** naive baselines (append-only store, latest-wins, plain vector retrieval); labelled
  evaluation set; metrics (conflict precision/recall, stale-memory rate, answer accuracy);
  Recharts dashboard; reproducible runner.
- **Features:** 17.
- **Acceptance:** numbers come only from executed runs stored in the database; methodology and
  limitations documented.

### Phase 13 — Hardening, end-to-end tests and submission
- **Depends on:** all.
- **Scope:** Playwright end-to-end suite; security review (authz, isolation, prompt injection,
  secrets); rate limiting; performance pass; README, demo script, third-party disclosure review.
- **Acceptance:** all suites green in CI-equivalent run; no known high-severity issues.

## Feature traceability

| # | Feature | Phase(s) |
|--:|---------|----------|
| 1 | Structured fact extraction | 3 |
| 2 | Persistent storage | 2 |
| 3 | Semantic matching | 4 |
| 4 | Contradiction detection | 5 |
| 5 | Replace / modify / coexist / reject | 5 |
| 6 | Temporal validity and versioning | 2, 5 |
| 7 | Source provenance | 2, 5 |
| 8 | Confidence estimation | 5 |
| 9 | Context-aware retrieval | 8 |
| 10 | Interactive memory graph | 9 |
| 11 | Dependency tracking | 7 |
| 12 | Memory Time Machine | 10 |
| 13 | Memory Impact Analysis | 7 |
| 14 | Conversational playground | 11 |
| 15 | Human verification | 6 |
| 16 | Decision audit logs | 6 |
| 17 | Baseline comparison and evaluation | 12 |
| 18 | REST API for agents | 1 (foundation), 8 |

## Verification checklist (Phase 1)

Run on a machine with network access (Windows PowerShell shown):

```powershell
# Backend
cd backend
python -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest                      # unit/API tests (SQLite in memory, no Docker needed)
ruff check .
# Database + live API
cd .. ; docker compose up -d db ; cd backend
alembic upgrade head
uvicorn app.main:create_app --factory --port 8000
#   -> GET http://localhost:8000/api/v1/health and /api/v1/ready

# Frontend
cd ..\frontend
npm install
npm run typecheck ; npm run lint ; npm test ; npm run build
npm run dev                 # open http://localhost:3000 and confirm "Backend connected"
```

## Progress log

### Phase 0 — completed
Created `CLAUDE.md`, this plan, `docs/ARCHITECTURE.md` and `THIRD_PARTY.md`.

### Phase 1 — implemented; verification incomplete
Implemented in a sandbox **without network access**, so dependencies could not be installed and the
test suites, `next build` and live servers were **not executed**. What was actually run:

| Check | Result |
|-------|--------|
| `python -m compileall` on all backend code, migrations and tests | Pass |
| Stdlib-only logic (API key generation/hashing, bootstrap token compare, JSON log formatter, slug generation) executed directly | Pass |
| Crude bracket-balance check of all TypeScript files | Pass |
| `pytest`, `ruff`, `alembic upgrade head`, `uvicorn` | **Not run** |
| `tsc`, `next lint`, `vitest`, `next build`, `next dev` | **Not run** |

Known limitations: no rate limiting on the bootstrap endpoint (Phase 13); no `package-lock.json`
(generated on first `npm install`); the frontend has no UI for entering an API key yet (Phase 8);
migrations were hand-written and should be checked with `alembic check` once a database is up.

### Phase 2 — implemented; PostgreSQL + pgvector runtime check pending
Implemented persistent memory database and bitemporal data model:
- Models: `sources`, `memories`, `memory_versions`, `memory_relationships`, `conflicts`,
  `resolution_events`, `conversations`, `messages`, `inference_metrics`, `benchmark_results`, plus
  `owner_id`/`updated_at` on `workspaces`.
- Migration `0002_memory_data_model.py` enables `vector`, creates all Phase 2 tables/constraints,
  and adds HNSW cosine indexes on PostgreSQL.
- Configurable `EMBEDDING_MODEL` and `EMBEDDING_DIMENSION` validated in `Settings`.
- Repositories (`MemoryRepository`, `SourceRepository`, `ConflictRepository`,
  `ConversationRepository`, `TelemetryRepository`) and `/api/v1/memories` + `/api/v1/conflicts`
  endpoints with workspace isolation (404), bitemporal queries, append-only version preservation,
  optimistic `row_version` locking + `FOR UPDATE`, atomic transactions, and idempotency keys.
- Deterministic synthetic seed script (`app/db/seed.py`).
- Remaining verification: run `alembic upgrade head` and `python -m app.db.seed` against a live
  PostgreSQL instance with `pgvector` installed (Docker or Supabase).

### Phase 3 (with Semantic Matching / Embeddings) — completed
Implemented AI structured fact extraction and hybrid semantic retrieval:
- `LLMProvider` interface + `GeminiLLMProvider` (`google-genai`) with bounded retries, timeout
  (`504`), rate-limit (`429`), malformed output (`502`), and unconfigured key (`503`) handling.
- Deterministic normalization (`normalize_entity`, `normalize_predicate`, `normalize_context`,
  `parse_temporal_expression`, `is_quote_grounded`) preserving unknown values and never inventing
  missing dates or contexts.
- Prompt-injection delimiters (`<untrusted_input>`) and zero secret/payload logging.
- Local `SentenceTransformerEmbeddingProvider` (`sentence-transformers/all-MiniLM-L6-v2`, 384-dim)
  and `HybridRetrievalService` (normalized entity/predicate matching before semantic similarity,
  `pgvector` cosine distance on PostgreSQL, `contradiction_proven=False` guardrail).
- Endpoints `POST /api/v1/memories/extract` and `POST /api/v1/memories/search`, recording
  `inference_metrics` telemetry.
- Verified with `pytest` (86 passed) and `ruff check .` (0 errors). Live Gemini API calls were not
  executed without a user-supplied `GEMINI_API_KEY`; automated extraction tests stub only the
  Gemini client boundary while embeddings run on the real local Sentence Transformer model.

### Phase 4 (Conflict-Aware Memory Resolution Engine) — completed
Implemented hybrid conflict detection, deterministic policy validation, confidence scoring,
authorized manual review, and auditable resolution events:
- Migration `0003_conflict_resolution_engine.py` adds `MERGE` decision, Phase 4 `ConflictType`
  values, structured audit columns on `resolution_events`, and `ingestion_records` idempotency.
- `ConfidenceEngine` (`app/services/confidence.py`) computes configurable weighted heuristic scores
  (`is_calibrated_probability=False`) from source reliability, evidence grounding, context certainty,
  temporal certainty, and semantic assessment.
- `PolicyValidator` (`app/services/policy_validator.py`) + `ConflictResolutionEngine`
  (`app/services/conflict_engine.py`) enforce deterministic rules (never overwriting trusted memory
  with uncertain/weaker evidence, never treating newer info as automatically right, never rejecting
  solely for low reliability, preserving all versions, atomic rollbacks).
- Endpoints `POST /api/v1/memories/ingest`, `POST /api/v1/conflicts/analyze`,
  `GET /api/v1/conflicts`, `POST /api/v1/conflicts/{id}/resolve` (`admin` role required), and
  `GET /api/v1/resolutions`.
- Verified with `pytest` (**122 passed**, including 36 deterministic Phase 4 conflict resolution
  tests) and `ruff check .` (0 errors). Live PostgreSQL + pgvector and live Gemini API execution
  remain pending environment provisioning (`docker` / `pgvector` and `GEMINI_API_KEY`).

### Phase 5 (Temporal Reasoning and Memory Time Machine) — completed (backend)
Implemented bitemporal query engine, natural-language temporal query interpretation, and Time
Machine endpoints:
- Migration `0004_bitemporal_original_valid_to.py` preserves `original_valid_to` on
  `memory_versions` so late-arriving evidence and retroactive corrections never corrupt prior
  `known_at` transaction-time snapshots.
- `interpret_temporal_query` (`app/services/temporal_parser.py`) parses explicit ISO dates/times,
  named months, relative expressions, and compound valid/transaction-time phrasing in UTC relative
  to dynamic `reference_time`.
- `TemporalQueryService` (`app/services/temporal.py`) provides reusable current, historical,
  transaction-time, future-effective, expired, timeline, diff comparison, and single-memory history
  queries with full `memory_version_id` and `source` provenance.
- Endpoints `GET /api/v1/memories/timeline`, `GET /api/v1/memories/snapshot`,
  `GET /api/v1/memories/compare`, and `GET /api/v1/memories/{id}/history`.
- Verified with `pytest` (**132 passed**, including 10 dynamic bitemporal & Time Machine tests in
  `test_temporal_time_machine.py` and migration `0004` upgrade/downgrade) and `ruff check .`.

### Phase 6 (Memory Knowledge Graph and Dependency Impact Analysis) — completed (backend)
Implemented PostgreSQL-backed knowledge graph modeling, NetworkX traversal/cycle protection, and
automatic dependency impact analysis:
- Migration `0005_graph_and_impact_analysis.py` adds `memories.needs_revalidation`,
  `revalidation_reason`, and `revalidation_requested_at`; adds `RELATED_TO`/`BELONGS_TO_CONTEXT`
  and `provenance_kind` (`VERIFIED` vs `AI_SUGGESTED`) + `evidence_quote` to
  `memory_relationships`; and creates the `impact_events` audit table.
- `KnowledgeGraphService` (`app/services/graph.py`) builds workspace-scoped NetworkX graphs per
  request and emits React Flow-compatible nodes (`memoryNode`, `entityNode`, `versionNode`,
  `sourceNode`, `contextNode`) and edges with filters for `context`, `relationship_type`,
  `status`, `valid_at`, and `known_at`.
- `ImpactAnalysisService` (`app/services/impact_analysis.py`) detects direct and indirect impacts
  with configurable `ImpactPriorityConfig` priority scoring, terminates safely on cyclic graphs
  while reporting cycle paths, marks affected memories `needs_revalidation=True` without falsely
  declaring them invalid, and records auditable `impact_events` whenever memories are `REPLACE`d,
  `MODIFY`ed, or `INVALIDATE`d.
- Endpoints `GET /api/v1/graph`, `GET /api/v1/graph/neighbors/{id}`,
  `POST /api/v1/graph/relationships`, `GET /api/v1/graph/relationships/{id}`,
  `DELETE /api/v1/graph/relationships/{id}`, `GET /api/v1/graph/impact/{id}`, and
  `GET /api/v1/graph/impacts`.
- Verified with `pytest` (**138 passed**, including 6 tests in `test_graph_and_impact.py` covering
  typed relationships, evidence validation, React Flow nodes/filters, direct/indirect impact,
  cyclic graphs, isolated nodes, configurable priorities, and workspace isolation) and
  `ruff check .` (0 errors).

### Phase 7 (Context-Aware AI Agent and Memory Retrieval Pipeline) — completed (backend)
Implemented the structured intent router, 9-stage retrieval pipeline, prompt-injection defense,
grounded conversational AI agent with SSE streaming, and external agent REST interfaces:
- `IntentRouter` (`app/services/intent_router.py`) routes queries across `QUESTION`,
  `MEMORY_UPDATE`, `HISTORICAL_QUERY`, `CONFLICT_QUERY`, and `GRAPH_QUERY` using hybrid
  deterministic signals, `interpret_temporal_query`, workspace entity/predicate matching, and
  structured `LLMIntentProposal`, while preventing silent storage of ordinary conversational turns.
- `sanitize_untrusted_text` neutralizes embedded injection directives and escapes delimiters inside
  `<untrusted_evidence>...</untrusted_evidence>` blocks; backend certainty verification guarantees
  insufficient, disputed, or context-ambiguous queries cannot fabricate certainty.
- `AgentService` (`app/services/agent.py`) runs the 9-stage retrieval pipeline reusing existing
  `HybridRetrievalService`, `TemporalQueryService`, `ConflictResolutionEngine`,
  `KnowledgeGraphService`, and `ImpactAnalysisService`; distinguishes `VERIFIED_EVIDENCE`,
  `USER_PROVIDED_CLAIM`, `DISPUTED_EVIDENCE`, and `AI_GENERATED_INFERENCE`; persists conversation
  turns (`conversations`/`messages`); and records `inference_metrics` (latency, tokens,
  retrieval counts).
- Endpoints `POST /api/v1/chat` (including optional SSE `stream=true`),
  `GET /api/v1/conversations`, `GET /api/v1/conversations/{id}`, `POST /api/v1/agent/memory`, and
  `POST /api/v1/agent/retrieve` (`app/api/v1/endpoints/agent.py`).
- Verified with `pytest` (**144 passed**, including 6 tests in `test_agent_chat_and_retrieval.py`
  covering context separation, clarification requests, historical `known_at` queries, unsupported
  claims, no silent conversational storage, conflicting evidence, graph impact, prompt-injection
  neutralization, SSE streaming, telemetry, and workspace isolation) and `ruff check .` (0 errors).

### Phase 8 (Complete MemoraX Frontend Application) — completed
Implemented the full Next.js developer console with dark-first enterprise SaaS design, optional
light theme, typed backend API integration, protected authenticated workspace routes, and an
interactive guided demo:
- Added workspace-scoped backend analytics endpoint `GET /api/v1/analytics`
  (`backend/app/api/v1/endpoints/analytics.py`) returning real database counts by memory status,
  open conflicts, resolution decision distribution, inference telemetry summaries, benchmark rows,
  and non-secret runtime configuration.
- Implemented `AuthProvider`, `AuthGuard` (`src/components/auth/`), `ToastProvider`, semantic
  status badges (`ACTIVE` green, uncertain/pending amber, unresolved conflict red), and global 401
  expired-session handling in `src/lib/api-client.ts`.
- Built all 11 application views:
  1. Landing Page (`/`) explaining the problem, solution, innovations, architecture, and use cases
     with a Launch Application CTA.
  2. Overview Dashboard (`/dashboard`) with real database-backed counts, recent resolution events,
     inference metrics, and an interactive **Guided Demo** (`GuidedDemoPanel`) clearly labeled as a
     synthetic dataset executing live backend API calls.
  3. AI Playground (`/playground`) with persisted conversation sidebar, explicit memory ingestion
     mode, SSE streaming, citations, certainty indicators, resolution explanations, and context/time
     filters.
  4. Memory Explorer (`/memories`) with search, status/scope filters, pagination, creation form,
     and slide-over Memory Detail Drawer with version history, provenance, and optimistic
     append-version updates.
  5. Knowledge Graph (`/graph`) built with React Flow (`@xyflow/react`), zoom/pan/MiniMap, node
     selection, context/relationship/status filters, evidence-backed relationship creation/deletion,
     and downstream impact highlighting.
  6. Conflict Resolution Center (`/conflicts`) with side-by-side existing vs incoming evidence,
     proposed decisions, dry-run conflict analyzer, and authorized admin manual resolution.
  7. Memory Time Machine (`/time-machine`) with valid-time vs transaction-time modes, NL query bar,
     chronological timeline, historical snapshots, and side-by-side snapshot comparison.
  8. Impact Analysis (`/impact`) with cycle detection alerts, priority badges, dependency paths,
     and persisted impact event filters.
  9. Analytics (`/analytics`) with token usage, latency distribution, conflict/decision bars, and
     real `benchmark_results` table.
  10. Developer API (`/developer`) with endpoint reference, copyable curl snippets (secrets masked),
      and workspace-scoped live API tester.
  11. Settings (`/settings`) with non-secret workspace metadata, admin API key management, and theme
      switching.
- Verified with `tsc --noEmit` (0 errors), `next lint` (0 warnings/errors), `vitest run` (**27
  passed** across 7 files), `next build` (14 prerendered routes), backend `pytest` (**144 passed**),
  and `ruff check .` (0 errors). Note: Playwright browser E2E suite was not run as Playwright is
  not installed in `frontend/package.json`.

### Phase 9 (Comprehensive Testing, Benchmarking and Evaluation) — completed
Implemented the 150-scenario evaluation suite (`90 dev` + `60 held-out eval`), conventional
append-only semantic baseline, automated benchmark runner (JSON/CSV + DB persistence), expanded
security/E2E tests, critical embedding runtime fix, and `EVALUATION.md`:
- `backend/app/evaluation/dataset.py`: Deterministic 150-scenario benchmark covering all 10
  categories (`direct_contradiction`, `temporal_supersession`, `context_specific`,
  `duplicate_information`, `partial_modification`, `disputed_source_reliability`,
  `historical_retrieval`, `late_arriving_evidence`, `dependency_impact`, `ambiguous_information`)
  strictly separated into `dev` (90) and held-out `eval` (60).
- `backend/app/evaluation/baseline.py` (`AppendOnlySemanticBaseline`): Append-only memory store +
  cosine top-5 semantic retrieval using the identical `SentenceTransformerEmbeddingProvider`.
- `backend/app/evaluation/runner.py` & `run_benchmark.py`: Paired evaluation computing retrieval
  accuracies, conflict precision/recall/F1, decision accuracy, overwrite/stale rates, duplicate
  handling, abstention/review rates, dependency impact P/R, latency (avg/p50/p95), token counts,
  and pricing-gated cost estimates (`N/A` where baseline lacks governance or pricing is unset),
  exporting JSON/CSV reports (`backend/reports/`) and persisting `BenchmarkResult` rows via
  `POST /api/v1/analytics/benchmarks/run` (surfaced live in `/analytics`).
- Fixed `SentenceTransformerEmbeddingProvider` (`app/services/embeddings.py`) to run inside
  `torch.inference_mode()` with a bounded vector cache (`_VECTOR_CACHE`), resolving PyTorch CPU
  allocator exhaustion on long multi-suite evaluation runs.
- Authored [EVALUATION.md](EVALUATION.md) with observed metrics (`100%` MemoraX retrieval/decision
  vs `66.7%` baseline retrieval on both `eval` 60 and `all` 150 runs using real
  `sentence-transformers/all-MiniLM-L6-v2` embeddings), 3 representative AI scenario timings,
  limitations, failure cases, and reproduction steps.
- Added `tests/test_security_and_e2e.py` and `tests/test_benchmark_evaluation.py` covering auth,
  RBAC, malformed payloads, SQLi payloads, provider errors (`503`/`504`/`429`/`502`), prompt
  injection, optimistic concurrency (`409`), and full E2E lifecycle.
- Verified with backend `pytest -v` (**149 passed**), `ruff check .` (0 errors), and frontend
  `tsc --noEmit`, `next lint`, `vitest run` (**27 passed**), and `next build` (14 static routes).

### Phase 10 (Production Readiness, Deployment Prep & Hackathon Submission) — completed locally
Performed final technical audit, verified security and production startup configuration, prepared
split-service cloud deployment manifests, wrote full engineering/AI documentation with 7 Mermaid
diagrams, and compiled the SNH'26 hackathon submission & demo package:
- **Deployment Configurations**: Added `render.yaml`, `backend/Dockerfile` (non-root user,
  pre-cached `all-MiniLM-L6-v2` HuggingFace layer, `alembic upgrade head` entrypoint, `/api/v1/health`
  check), `backend/.dockerignore`, and `frontend/vercel.json`. Cloud hosting on Supabase, Render,
  and Vercel is configured and ready for external deployment (not executed live in this offline
  sandbox).
- **Security & Secret Hygiene**: Verified `.gitignore` exclusion of `.env`, `frontend/.env.local`,
  and `*.sqlite`; verified zero leaked secrets across source files; validated production `Settings`
  rejections for SQLite, placeholder `SECRET_KEY`, and wildcard `*` CORS origins while confirming
  valid PostgreSQL URI normalization (`postgresql+psycopg://`) and `docs_enabled=False`.
- **Documentation & Diagrams**: Authored/updated [ARCHITECTURE.md](ARCHITECTURE.md) (System
  Architecture, Use Case, Ingestion Sequence, Conflict Workflow, Temporal Retrieval, Knowledge Graph
  Mermaid diagrams), [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) (14 tables + Mermaid ER diagram),
  [API_DOCUMENTATION.md](API_DOCUMENTATION.md) (all 40 `/api/v1` endpoints),
  [DEPLOYMENT.md](DEPLOYMENT.md), [SECURITY.md](SECURITY.md), [LIMITATIONS.md](LIMITATIONS.md),
  [THIRD_PARTY_DISCLOSURES.md](THIRD_PARTY_DISCLOSURES.md) (disclosing `gemini-2.5-flash` hosted API,
  local pretrained `all-MiniLM-L6-v2`, and zero custom model training),
  [DEMO_SCRIPT.md](DEMO_SCRIPT.md), and [README.md](README.md).
- **Remaining External/Post-Hackathon Actions**: Execute live deployment steps in `DEPLOYMENT.md`
  against Supabase PostgreSQL, Render, and Vercel, and optionally add Playwright browser E2E tests.

### Phase 11 (Final Completion, Security Hardening, Playwright E2E, Live Gemini & Clean Archive) — completed locally
Completed independent audit remediation, security hardening, live AI verification, cross-platform
browser E2E testing, and reproducible archive packaging:
- **Security Hardening**: Replaced browser `localStorage` raw-key persistence with server-signed
  `HttpOnly` cookie sessions (`POST/GET/DELETE /api/v1/auth/session`) paired with `X-CSRF-Token`
  constant-time validation, `Origin` checks, `1 MiB` payload limit (`413`), configurable per-IP
  rate limiter (`429`), `Permissions-Policy`, and `httpx.RequestError` handling (`tests/test_cookie_auth_and_hardening.py`).
- **AI Engine & Concurrency Fixes**: Expanded canonical `_PREDICATE_ALIASES` and extraction prompt rules;
  added `scope_variants`/`scope_matches` bridging `"production"` <-> `"environment:production"`;
  added environment-predicate ambiguity detection and snapshot predicate fallback in `AgentService`;
  added transient Gemini `503` retry; enabled SQLite `WAL`, `busy_timeout=15000`, and
  `BEGIN IMMEDIATE` for file-backed SQLite concurrency.
- **Scenarios A/B/C & Playwright Chrome E2E**: Added `tests/test_real_world_scenarios.py` (3 end-to-end
  real-world suites) and `frontend/e2e/memorax.spec.ts` (`1 passed` 15-step Chrome journey).
- **Clean Archive & Traceability Docs**: Authored [docs/DIAGRAMS.md](docs/DIAGRAMS.md) (12 Mermaid
  diagrams), [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md), [TEST_RESULTS.md](TEST_RESULTS.md),
  [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md), updated [FINAL_AUDIT.md](FINAL_AUDIT.md), and
  created [scripts/package_release.py](scripts/package_release.py) producing `MemoraX_Final_Verified.zip`.
- **Blocked Externally**: Live PostgreSQL + `pgvector` runtime (`BLOCKED` — missing local `pgvector`/Docker)
  and live Render/Vercel/Supabase deployment (`NOT DEPLOYED`).
