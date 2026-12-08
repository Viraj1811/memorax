# MemoraX — SNH'26 Submission & 5-Minute Live Demo Script

**Track / Problem Statement**: SNH'26 — SNH-AI-03 *MemoryMesh*  
**Project Name**: **MemoraX**

---

## 1. Hackathon Submission Copy

### Elevator Pitch (1 Sentence)
MemoraX is a conflict-aware, bitemporal long-term memory infrastructure for AI agents that resolves contradictions, isolates contexts, tracks provenance across time, and propagates dependency impact before an agent answers with stale or contradictory facts.

### Concise Project Summary (1 Paragraph)
Conventional AI agent memory appends raw text chunks into vector databases, causing silent overwrites, stale truth leakage, cross-environment pollution (`production` vs `staging`), and unverified contradictions. MemoraX solves this with a five-layer memory architecture: Pydantic-validated structured fact extraction via Gemini (`gemini-2.5-flash`), hybrid entity/predicate + local 384-d `all-MiniLM-L6-v2` pgvector retrieval, a hybrid rule + semantic Conflict Resolution Engine (`CREATE`, `MERGE`, `REPLACE`, `MODIFY`, `COEXIST`, `REJECT`, `FLAG_FOR_REVIEW`), an append-only bitemporal Memory Time Machine separating valid time from transaction time, and a NetworkX dependency impact graph that safely flags downstream memories for revalidation. On our held-out 60-scenario evaluation split, MemoraX achieved **100.0% retrieval accuracy** and **0.0% stale memory rate**, compared to **66.7% accuracy** and **33.3% stale memory rate** for an append-only semantic baseline.

### Technology Tags
`FastAPI` `Next.js 15` `PostgreSQL` `pgvector` `Google Gemini` `SentenceTransformers` `NetworkX` `React Flow` `Bitemporal Memory` `AI Agents`

---

## 2. Official SNH'26 Hackathon Presentation Outline

### Section 1: Basic Project Information
- **Project**: MemoraX (*MemoryMesh* infrastructure for reliable stateful AI agents)
- **Stack**: FastAPI + SQLAlchemy + Alembic + PostgreSQL/`pgvector` (backend), Next.js 15 + TypeScript + Tailwind CSS + React Flow (frontend)
- **Target Deployment**: Supabase PostgreSQL (`pgvector`), Render Docker backend (`render.yaml`), Vercel frontend (`frontend/vercel.json`) *(deployment configurations & guides ready; verified locally)*

### Section 2: Problem & Context
- AI agents with naive append-only vector memory suffer from four structural failures:
  1. **Silent Stale Retrieval**: Old versions (`Python 3.10`) remain embedded beside updates (`Python 3.12`) and still surface in top-k cosine results.
  2. **Context Bleed**: Environment-scoped truths (`staging` uses Redis vs `production` uses Memcached) collide without explicit context keys.
  3. **Unchecked Contradictions**: Low-reliability rumors can contradict verified ADRs or deployment logs without flagging human review.
  4. **Time Confusion & Invisible Blast Radius**: Systems cannot separate *when a fact was true* (`valid_at`) from *when the system learned it* (`known_at`), nor detect which dependent services are invalidated when a dependency changes.

### Section 3: Solution & Architecture
- **14-table bitemporal PostgreSQL + pgvector schema** (`memories`, append-only `memory_versions`, `sources`, `conflicts`, `resolution_events`, `memory_relationships`, `impact_events`, `conversations`, `messages`, `inference_metrics`, `benchmark_results`, `workspaces`, `api_keys`, `ingestion_records`).
- **Workspace isolation & browser session security** (`mx_...` HMAC-SHA256 bearer keys for external agents + `HttpOnly` signed session cookie `memorax_session` paired with `X-CSRF-Token` for browser auth, zero raw key in `localStorage`, cross-workspace `404` isolation).
- **11 interactive developer console pages**: Landing (`/`), Overview Dashboard (`/dashboard`), AI Playground (`/playground`), Memory Explorer (`/memories`), Knowledge Graph (`/graph`), Conflict Center (`/conflicts`), Memory Time Machine (`/time-machine`), Impact Analysis (`/impact`), Analytics (`/analytics`), Developer API (`/developer`), and Settings (`/settings`).
- See [ARCHITECTURE.md](ARCHITECTURE.md), [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md), and [docs/DIAGRAMS.md](docs/DIAGRAMS.md) for all technical Mermaid diagrams.

### Section 4: AI-Specific Implementation & Disclosures
- **LLM Reasoning & Extraction**: Hosted **Google Gemini (`gemini-2.5-flash`)** via `google-genai`, strictly schema-constrained with Pydantic v2 and guarded against prompt injection using `<untrusted_input>` / `<untrusted_evidence>` delimiter escaping and `sanitize_untrusted_text`.
- **Embeddings**: Local pretrained **`sentence-transformers/all-MiniLM-L6-v2`** generating normalized 384-dimensional vectors (`pgvector` HNSW cosine index in PostgreSQL).
- **Training Disclosure**: **Zero custom model training, pretraining, LoRA, or fine-tuning was performed.** All intelligence comes from pretrained models paired with MemoraX's deterministic policy validator, bitemporal query engine, and NetworkX graph engine.
- **Benchmark & Measured Results** (reported in [EVALUATION.md](EVALUATION.md), deterministic mode against local `all-MiniLM-L6-v2`):
  - **Dataset**: `150` labeled synthetic scenarios (`90` dev + `60` disjoint held-out eval across `10` categories).
  - **Held-Out `eval` (`60` scenarios)**:
    - Current Fact Accuracy: **100.0%** vs Baseline **66.7%**
    - Historical Retrieval Accuracy: **100.0%** vs Baseline **50.0%**
    - Context-Aware Accuracy: **100.0%** vs Baseline **100.0%**
    - Stale Memory Rate: **0.0%** vs Baseline **33.3%**
    - Conflict Detection Precision / Recall / F1: **1.0000 / 1.0000 / 1.0000** (`N/A` on baseline)
    - Resolution Decision Accuracy: **100.0%** | Incorrect Overwrite Rate: **0.0%**
    - Dependency Impact Precision / Recall: **1.0000 / 1.0000**
    - End-to-End Scenario Latency: **740.85 ms** avg (`259.37 ms` p50, `631.23 ms` p95) on MemoraX (`memorax-vs-baseline-eval-20261207-102544`) vs **8.61 ms** avg (`0.46 ms` p50, `39.23 ms` p95) in-memory baseline lookup.
    - Full `all` Split (`150` scenarios, `memorax-vs-baseline-all-20261207-102641`): **100.0% MemoraX accuracy** (`495.53 ms` avg) vs **66.7% baseline accuracy** (`4.67 ms` avg).
    - Tokens logged in offline deterministic run: `0 / 0 / 0` (live `GEMINI_API_KEY` runs populate real `prompt_tokens`, `completion_tokens`, and `total_tokens` in `inference_metrics`).

### Section 5: Innovation, Impact & Demonstration
- **Bitemporal Time Machine**: Reconstructs point-in-time knowledge (`valid_at` vs `known_at`) without late-recorded corrections leaking into past transaction snapshots.
- **Cycle-Safe Dependency Blast Radius**: Changing an authentication protocol or Python runtime automatically marks downstream services `needs_revalidation = true` with `HIGH`/`MEDIUM`/`LOW` review priorities—without falsely declaring downstream facts untrue.
- **Human-in-the-Loop Governance**: `Conflict Center` preserves disputed evidence side-by-side so admins audit and verify resolution trails (`resolution_events`).

### Section 6: AI Technical Checklist
- [x] Structured Pydantic outputs on all AI extractions, intent classification, conflict analysis, and grounded answers
- [x] Unknown values preserved as `null` / explicit uncertainty flags (no fabricated dates)
- [x] Hybrid entity/predicate normalization prior to vector similarity
- [x] Deterministic `PolicyValidator` guards every AI resolution proposal
- [x] Prompt injection neutralization (`<untrusted_input>`, `<untrusted_evidence>`, `sanitize_untrusted_text`)
- [x] Honest attribution & zero fabricated telemetry/metrics

---

## 3. Timed 5-Minute Live Demo Script

*Preparation before presenting:* Start backend (`uvicorn app.main:create_app --factory --port 8000`) and frontend (`npm run start -p 3000` or `npm run dev`), connect workspace in the browser via `mx_...` API key, and open `/` (Landing Page).

### 0:00 – 0:45 | Hook & Architecture Overview (`/` -> `/dashboard`)
- **Say**: "AI agents forget why they know things. When production upgrades from Python 3.10 to 3.12, standard vector RAG keeps both chunks and returns stale answers. MemoraX is a conflict-aware, bitemporal memory engine built to stop silent memory corruption."
- **Click**: **Launch Application** on Landing -> **Overview Dashboard** (`/dashboard`). Point out real workspace-isolated DB counters (active memories, open conflicts, historical versions, inference telemetry).

### 0:45 – 1:45 | New Creation, Temporal Update & Contextual Coexistence (`/playground`)
- Switch **AI Playground** to **Ingest Memory** mode:
  1. **New memory creation**: Submit *"Auth Gateway runs on Python 3.10 in production effective 2026-11-01"* (`source_type: deployment_log`, `reliability: 0.90`, `scope: production`). -> Show `CREATE` decision & v1 badge.
  2. **Contextual coexistence**: Submit *"Auth Gateway runs on Python 3.11 in staging effective 2026-11-15"* (`scope: staging`). -> Show `COEXIST`: both `production` and `staging` memories stay active side-by-side without overwriting.
  3. **Verified temporal update**: Submit *"Auth Gateway migrated to Python 3.12 in production verified by release pipeline on 2026-12-01"* (`reliability: 0.95`, `scope: production`). -> Show `REPLACE`: `3.10` is closed (`valid_to` set) and preserved as v1, while `3.12` activates as v2!

### 1:45 – 2:45 | Contradiction Detection & Human Verification (`/conflicts`)
- **Contradiction detection**: Ingest a low-reliability conflicting claim (`source_type: slack_rumor`, `reliability: 0.35`): *"Someone mentioned Auth Gateway was downgraded back to Python 3.9 in production"*.
- **Show**: MemoraX blocks the overwrite (`FLAG_FOR_REVIEW`) and preserves `Python 3.12` as active truth.
- **Human verification**: Open **Conflict Center** (`/conflicts`), click the flagged conflict, inspect existing verified memory (`Python 3.12`, reliability `0.95`) vs incoming rumor (`Python 3.9`, reliability `0.35`), and click **Resolve -> Reject Incoming** with an audit note. Point out the immutable `resolution_events` audit entry.

### 2:45 – 3:35 | Memory Time Machine (`/time-machine`)
- **Say**: "Now let's travel back in time."
- Open **Time Machine** (`/time-machine`).
- Set `valid_at = 2026-11-10` -> Shows `Python 3.10` active in `production`.
- Demonstrate **valid time vs transaction time**: compare `valid_at = 2026-12-01` & `known_at = 2026-11-20` vs `known_at = 2026-12-03` using **Compare Snapshots**, showing late-arriving evidence never leaks backward into earlier transaction-time snapshots.

### 3:35 – 4:25 | Knowledge Graph & Dependency Impact Analysis (`/graph` & `/impact`)
- Open **Knowledge Graph** (`/graph`).
- Point out typed nodes and edges (`DEPENDS_ON`, `SUPERSEDES`, `BELONGS_TO_CONTEXT`, `SUPPORTS`).
- Click the updated `Auth Gateway` memory and inspect **Impact Analysis** (or open `/impact`) -> Show downstream dependent services highlighted in amber (`needs_revalidation = true`) with explicit traversal path and `HIGH`/`MEDIUM` priority—without auto-marking them false.

### 4:25 – 5:00 | Grounded Agent Chat & Benchmark Proof (`/playground` -> `/analytics`)
- Return briefly to **AI Playground** in **Chat** mode and ask: *"What Python version does Auth Gateway use across environments, and what changed recently?"* -> Point out grounded response with explicit source citations, version badges, and zero hallucinated claims.
- Open **Analytics** (`/analytics`) -> Show live DB telemetry and click **Run Held-Out Benchmark** (or inspect stored `eval` run): **100.0% MemoraX accuracy / 0.0% stale rate** vs **66.7% baseline accuracy / 33.3% stale rate** (`EVALUATION.md`).

---

## 4. Final Release Checklist

### Verified Locally (Before Submission)
- [x] `ruff check .` passes cleanly (`All checks passed!`)
- [x] `pytest -v` passes all **155** unit, security, cookie/CSRF auth, migration DDL, conflict, temporal, graph, agent, real-world scenario (A/B/C), and benchmark tests
- [x] Production `Settings` validator tested against production PostgreSQL vs invalid SQLite/placeholder rejections
- [x] `frontend` `npm run typecheck`, `npm run lint`, `npm test` (`28` Vitest tests across `8` files), `npm run build` (`14` static routes), and Playwright Chrome E2E (`1 passed` multi-page workflow) pass with zero errors
- [x] Held-out `60`-scenario & full `150`-scenario benchmarks run cleanly and reports saved (`EVALUATION.md`, `backend/reports/benchmark_eval_20261207-102544.*`, `backend/reports/benchmark_all_20261207-102641.*`)
- [x] `.env`, `frontend/.env.local`, and `*.sqlite` excluded via `.gitignore`; clean release archive (`MemoraX_Final_Verified.zip`) verified with secret scan
- [x] Complete documentation written (`README.md`, `ARCHITECTURE.md`, `DATABASE_SCHEMA.md`, `API_DOCUMENTATION.md`, `EVALUATION.md`, `DEPLOYMENT.md`, `SECURITY.md`, `LIMITATIONS.md`, `THIRD_PARTY.md`, `THIRD_PARTY_DISCLOSURES.md`, `REQUIREMENTS_TRACEABILITY.md`, `TEST_RESULTS.md`, `SUBMISSION_CHECKLIST.md`, `FINAL_AUDIT.md`, `DEMO_SCRIPT.md`, `docs/DIAGRAMS.md`)
- [x] Cloud deployment configs created (`render.yaml`, `backend/Dockerfile`, `backend/.dockerignore`, `frontend/vercel.json`)

### Pending External Cloud Actions (Manual After Git Push)
- [ ] Create Supabase project and verify `?sslmode=require` connection string with `pgvector`
- [ ] Run `alembic upgrade head` against live Supabase PostgreSQL instance
- [ ] Provision Render web service from `render.yaml` with `APP_ENV=production`, `RATE_LIMIT_PER_MINUTE=120`, `SECRET_KEY`, `DATABASE_URL`, `ADMIN_BOOTSTRAP_TOKEN`, `GEMINI_API_KEY`, and `CORS_ORIGINS`
- [ ] Deploy `frontend/` to Vercel with `NEXT_PUBLIC_API_BASE_URL` pointing to Render URL
- [ ] Run end-to-end smoke check (`GET /api/v1/ready`, workspace creation, ingestion, chat) against live cloud URLs
