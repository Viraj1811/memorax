# Third-Party Technologies, AI Models & Disclosures

MemoraX transparently discloses every external service, pretrained AI model, open-source library, and development workflow used in the platform.

---

## 1. AI Models & Model Training Disclosure

| Component | Model / Provider | Mode | Disclosure |
| --- | --- | --- | --- |
| **LLM Reasoning, Extraction, Intent Routing & Grounded Synthesis** | **Google Gemini (`gemini-2.5-flash`)** via official `google-genai` SDK | Hosted API (server-side `GEMINI_API_KEY`) | Used for Pydantic-validated structured fact extraction, ambiguous conflict analysis fallback, natural-language intent routing, and evidence-grounded response synthesis. Automated tests use deterministic doubles unless live API testing is enabled. |
| **Semantic Vector Embeddings** | **`sentence-transformers/all-MiniLM-L6-v2`** (384 dimensions) | Pretrained open-weights model executed locally | Runs locally in-process inside the backend Python runtime via `sentence-transformers` / `transformers` / PyTorch. Requires zero external API calls at query time once cached. |
| **Custom Model Training** | **None** | N/A | **No custom model training, pretraining, LoRA adaptation, or fine-tuning was performed.** All intelligence comes from pretrained models (`gemini-2.5-flash` and `all-MiniLM-L6-v2`) combined with MemoraX's deterministic rules, bitemporal database engine, and NetworkX dependency graph. |

---

## 2. Software Dependencies & Infrastructure

### Backend (Python 3.12+)

| Library / Service | Purpose | License |
| --- | --- | --- |
| FastAPI, Starlette, Uvicorn | ASGI REST & SSE web framework | MIT / BSD-3-Clause |
| Pydantic v2, pydantic-settings | Strict schema & production env validation | MIT |
| SQLAlchemy 2.x, Alembic | ORM and versioned database schema migrations | MIT |
| `psycopg[binary]` (v3) | PostgreSQL database adapter | LGPL-3.0 |
| `pgvector` + PostgreSQL 16 (Supabase / Docker) | `VECTOR(384)` column type and HNSW cosine similarity indexing | PostgreSQL License / MIT |
| `google-genai` | Official Google Gemini Python SDK | Apache-2.0 |
| `sentence-transformers` | Local embedding inference (`all-MiniLM-L6-v2`) | Apache-2.0 |
| `networkx` | Cycle-safe directed dependency graph & impact traversal | BSD-3-Clause |
| `pytest`, `httpx`, `ruff` | Unit/integration test suite and linter | MIT |

### Frontend (Node.js 20+ / Next.js 15)

| Library / Service | Purpose | License |
| --- | --- | --- |
| Next.js 15, React, TypeScript | Web console framework and static asset build | MIT |
| Tailwind CSS, Radix UI (`@radix-ui/react-slot`), CVA, `clsx`, `tailwind-merge` | Accessible Enterprise UI styling & primitives | MIT |
| `lucide-react` | SVG iconography | ISC |
| `next-themes` | Dark / light theme switching | MIT |
| `@xyflow/react` (React Flow) | Interactive Knowledge Graph & Dependency Impact canvas | MIT |
| `@playwright/test` | Automated Chrome/Chromium end-to-end browser verification | Apache-2.0 |
| Vitest, Testing Library, `jsdom`, ESLint | Frontend unit/component tests and static analysis | MIT |

### Hosting Targets (Configured)

- **Vercel**: Next.js frontend deployment (`frontend/vercel.json`)
- **Render**: Containerized FastAPI + HuggingFace-cached backend deployment (`render.yaml`, `backend/Dockerfile`)
- **Supabase PostgreSQL**: Managed PostgreSQL 16 + `pgvector` database

---

## 3. Benchmark & Engineering Integrity Disclosure

- Every count, conflict rate, latency measurement, and benchmark metric displayed in the MemoraX UI (`Overview`, `Analytics`, `Conflicts`, `Graph`) and documented in `EVALUATION.md` is computed dynamically from real persisted PostgreSQL/SQLite records and deterministic evaluation runs — zero fake numbers or hardcoded metrics exist.
- Portions of code scaffolding and documentation were created with AI coding assistance and reviewed, edited, and verified against test suites by the project author.
