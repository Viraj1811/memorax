# MemoraX Known Limitations & Scope Boundaries

This document states the verified boundaries, blocked items, and trade-offs of the MemoraX codebase accurately.

---

## 1. Blocked / External Environment Dependencies

1. **Live PostgreSQL + `pgvector` Runtime Execution (`BLOCKED` Locally)**:
   - While PostgreSQL 18 is installed locally on Windows, neither `pgvector` extension binaries (`vector.dll`/`vector.control`) nor database credentials nor Docker Desktop are configured in this local sandbox.
   - Consequently, runtime automated tests (`pytest`, Playwright E2E) run against **SQLite** (`APP_ENV=test`) using in-Python cosine similarity fallback (`HybridRetrievalService`).
   - Full PostgreSQL + `pgvector` schema migrations (`0001`–`0005`, HNSW `vector_cosine_ops` indexes) are verified via offline Alembic PostgreSQL SQL compilation tests (`tests/test_migrations.py`), not against a live PostgreSQL instance yet. Follow [DEPLOYMENT.md](DEPLOYMENT.md) to run `alembic upgrade head` against Supabase PostgreSQL or `docker compose up -d db`.
2. **Cloud Hosting (`NOT DEPLOYED` Live)**:
   - Deployment configs for **Render** (`render.yaml`, `backend/Dockerfile`), **Vercel** (`frontend/vercel.json`), and **Supabase PostgreSQL** are authored and verified locally, but remote cloud services have not been provisioned from this workstation.

---

## 2. AI & Benchmark Trade-Offs

1. **Offline Deterministic Evaluation vs Live Gemini Variability**:
   - The `150`-scenario (`90` dev + `60` eval) benchmark runs deterministically (`deterministic_rules_only`, `0` LLM tokens) to measure core engine accuracy without external quota variance.
   - Live Gemini (`gemini-2.5-flash`) was verified independently across single/multi-fact extraction, contradiction analysis, temporal replacement, context-scoped retrieval, grounded chat, ambiguity handling, malformed JSON retry, and transient `HTTP 503` retry (`provider_unavailable`), adding ~1–5 s latency per request and subject to upstream Google API `503` availability.
2. **Pretrained Embeddings Without Custom Fine-Tuning**:
   - Uses local pretrained `sentence-transformers/all-MiniLM-L6-v2` (384-d) without domain fine-tuning; semantic matching pairs canonical subject/predicate normalization with vector similarity.

---

## 3. Operational & Architecture Scope

1. **In-Memory Workspace NetworkX Graph**:
   - `KnowledgeGraphService` constructs a workspace-scoped `networkx.DiGraph` per graph/impact call cleanly for hundreds to low thousands of relationships; multi-million-edge graphs would require incremental graph persistence/caching.
2. **Single-Process Rate Limiter**:
   - `RequestContextMiddleware` provides an in-memory per-IP sliding-window limiter (`RATE_LIMIT_PER_MINUTE`), which enforces limits per backend worker instance rather than a distributed Redis cluster.
3. **Cross-Origin Cookie Deployment Requirement**:
   - Because browser auth uses server-issued `HttpOnly` cookies (`SameSite=None; Secure` in `APP_ENV=production`), production Vercel frontend + Render backend deployments require HTTPS on both origins and exact origin configuration in `CORS_ORIGINS`.
