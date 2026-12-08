# MemoraX

**Conflict-aware, bitemporal long-term memory infrastructure for AI agents** *(SNH'26 — Problem Statement SNH-AI-03: MemoryMesh)*.

MemoraX replaces brittle append-only RAG chunks with a structured, provenance-tracked, time-aware memory engine:

- **Structured Fact Extraction & Hybrid Retrieval**: Extracts subject-predicate-value facts with context scope, uncertainty, valid dates, and verbatim `evidence_quote` citations using Pydantic-validated Gemini `gemini-2.5-flash` outputs + local 384-d `all-MiniLM-L6-v2` SentenceTransformer embeddings + PostgreSQL `pgvector` HNSW cosine search.
- **Hybrid Conflict Resolution Engine**: Combines deterministic context/temporal/reliability rules with LLM semantic comparison to decide `CREATE`, `MERGE`, `REPLACE`, `MODIFY`, `COEXIST`, `REJECT`, or `FLAG_FOR_REVIEW`, keeping an auditable `resolution_events` ledger.
- **Bitemporal Memory Time Machine**: Separates **valid time** (*what was true on date X*) from **transaction time** (*what the system knew on date Y*), preventing late-arriving facts from leaking into earlier knowledge snapshots.
- **Knowledge Graph & Dependency Impact Analysis**: Stores workspace-isolated typed edges (`DEPENDS_ON`, `SUPPORTS`, `CONTRADICTS`, `SUPERSEDES`, `DERIVED_FROM`, `RELATED_TO`, `BELONGS_TO_CONTEXT`) and propagates cycle-safe NetworkX impact analysis (`needs_revalidation` + priority scoring) whenever upstream facts change.
- **Context-Aware AI Memory Agent & SaaS Console**: 9-stage retrieval pipeline (`POST /api/v1/chat`, `/agent/memory`, `/agent/retrieve`) paired with an 11-page Next.js 15 developer console (`Landing`, `Overview`, `AI Playground`, `Memory Explorer`, `Knowledge Graph`, `Conflict Center`, `Memory Time Machine`, `Impact Analysis`, `Analytics`, `Developer API`, `Settings`).

---

## Documentation Index

| Document | Contents |
| --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | System architecture, use cases, ingestion sequence, conflict workflow, temporal retrieval & graph Mermaid diagrams |
| [DIAGRAMS.md](docs/DIAGRAMS.md) | Full set of 12 verified Mermaid diagrams covering workflows, sequences, auth, ER, and deployment |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | All 14 PostgreSQL/pgvector tables, bitemporal columns, Alembic migrations `0001`–`0005`, and Mermaid ER diagram |
| [API_DOCUMENTATION.md](API_DOCUMENTATION.md) | Complete `/api/v1` REST & SSE reference across all endpoints, HttpOnly cookie/CSRF & Bearer auth |
| [EVALUATION.md](EVALUATION.md) | 150-scenario benchmark methodology & MemoraX vs append-only baseline comparison |
| [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md) | Requirement-by-requirement traceability matrix (`VERIFIED` vs `BLOCKED`) |
| [TEST_RESULTS.md](TEST_RESULTS.md) | Verified backend, frontend, Playwright Chrome E2E, live Gemini, and benchmark outputs |
| [FINAL_AUDIT.md](FINAL_AUDIT.md) | Independent technical audit report and issue remediation log |
| [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md) | Final SNH'26 submission & deployment readiness checklist |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Step-by-step Supabase PostgreSQL, Render Docker backend (`render.yaml`), and Vercel frontend (`frontend/vercel.json`) setup |
| [SECURITY.md](SECURITY.md) | HttpOnly session cookies, CSRF protection, HMAC-SHA256 API keys, `404` isolation, request limits & sanitization |
| [LIMITATIONS.md](LIMITATIONS.md) | Honest scope boundaries, blocked local PostgreSQL/`pgvector`, and cloud deployment status |
| [THIRD_PARTY_DISCLOSURES.md](THIRD_PARTY_DISCLOSURES.md) | Hosted Gemini (`gemini-2.5-flash`), local pretrained `all-MiniLM-L6-v2`, zero custom training disclosure, OSS licenses |
| [DEMO_SCRIPT.md](DEMO_SCRIPT.md) | Official SNH'26 submission presentation, timed 5-minute demo script, and release checklist |
| [DEVELOPMENT_PLAN.md](DEVELOPMENT_PLAN.md) | Phase-by-phase engineering plan and completion audit |

---

## Quickstart (Windows PowerShell)

### 1. Environment Configuration

```powershell
copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"  # set SECRET_KEY in .env
```

Set `ADMIN_BOOTSTRAP_TOKEN` (16+ random chars) in `.env` to enable workspace creation, and optionally set `GEMINI_API_KEY` for live Gemini structured extraction/chat.

### 2. Database (Local Docker, Supabase, or Local SQLite)

```powershell
# Option A: Local PostgreSQL 16 + pgvector
docker compose up -d db

# Option B: Supabase PostgreSQL — paste connection string with ?sslmode=require into DATABASE_URL in .env

# Option C: Local SQLite quickstart (no Docker or Supabase required for local evaluation):
# Set APP_ENV=test and DATABASE_URL=sqlite+pysqlite:///./memorax_dev.sqlite in .env
# (Production requires PostgreSQL + pgvector; SQLite uses in-Python cosine similarity fallback.)
```

### 3. Backend (FastAPI + Alembic)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:create_app --factory --reload --port 8000
```

Interactive OpenAPI docs (when `APP_ENV!=production`): `http://localhost:8000/api/v1/docs`

### 4. Frontend (Next.js 15)

```powershell
cd frontend
copy .env.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000`.

### 5. Provision Workspace Key

```powershell
$body = @{ name = "Demo Workspace" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/workspaces `
  -Headers @{ "X-Bootstrap-Token" = "<your ADMIN_BOOTSTRAP_TOKEN>" } `
  -ContentType "application/json" -Body $body
```

Copy the returned `api_key.secret` (`mx_...`) into the web console's **Connect Workspace** dialog (which exchanges it for a server-signed `HttpOnly` cookie session with CSRF protection; raw keys are never saved to `localStorage` or `sessionStorage`).

*Linux / macOS note:* Use `python3 -m venv .venv`, `source .venv/bin/activate`, `cp .env.example .env`, and `npm ci` inside `frontend/` (never copy Windows `node_modules/`).

---

## Verification Commands

```powershell
# Backend lint + tests (155 tests on SQLite; Alembic PostgreSQL DDL verified)
cd backend
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\python.exe -m pytest -v

# Held-out benchmark evaluation (60 held-out / 150 total scenarios)
.\.venv\Scripts\python.exe -m app.evaluation.run_benchmark --split eval --output-dir reports

# Frontend typecheck, lint, Vitest unit tests, production build, and Playwright Chrome E2E
cd ..\frontend
npm run typecheck
npm run lint
npm test
npm run build
npm run test:e2e

# Package clean reproducible source archive (MemoraX_Final_Verified.zip)
cd ..
.\backend\.venv\Scripts\python.exe scripts\package_release.py
```

---

## Security & Disclosure Notes

- Never commit `.env`, `frontend/.env.local`, or `*.sqlite` files.
- Only `NEXT_PUBLIC_API_BASE_URL` is bundled for the browser; `SECRET_KEY`, `ADMIN_BOOTSTRAP_TOKEN`, `GEMINI_API_KEY`, and `DATABASE_URL` stay server-side.
- Production mode (`APP_ENV=production`) enforces PostgreSQL, non-placeholder 32+ character `SECRET_KEY`, explicit `CORS_ORIGINS` without wildcards, JSON logs, and disabled Swagger UI.
