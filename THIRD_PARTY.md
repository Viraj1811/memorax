# Third-party technology disclosure

Significant third-party software and services used by MemoraX. Updated whenever a dependency or
external service is added.

## In use (Phase 1)

| Technology | Purpose | License |
|------------|---------|---------|
| Next.js, React | Frontend framework | MIT |
| Tailwind CSS, tailwindcss postcss/autoprefixer | Styling | MIT |
| shadcn/ui pattern, Radix UI Slot, class-variance-authority, clsx, tailwind-merge | UI components (component code is in-repo) | MIT |
| lucide-react | Icons | ISC |
| next-themes | Light/dark theme | MIT |
| `@playwright/test` | Automated headless/Chrome end-to-end browser testing | Apache-2.0 |
| Vitest, Testing Library, jsdom | Frontend unit and component tests | MIT |
| FastAPI, Starlette, Uvicorn | Backend web framework and server | MIT / BSD |
| Pydantic, pydantic-settings | Validation and configuration | MIT |
| SQLAlchemy, Alembic | ORM and migrations | MIT |
| psycopg 3 | PostgreSQL driver | LGPL-3.0 |
| PostgreSQL, pgvector (`pgvector` Python package + Docker image `pgvector/pgvector`) | Database & vector storage | PostgreSQL License / MIT |
| google-genai | Google Gemini API SDK for structured fact extraction | Apache-2.0 |
| sentence-transformers, transformers, torch | Local sentence embedding generation | Apache-2.0 / BSD-3 |
| pytest, httpx, ruff | Backend testing and linting | MIT / MIT / MIT |
| NetworkX | Workspace-scoped knowledge graph and dependency impact analysis | BSD-3-Clause |
| React Flow (`@xyflow/react`) | Interactive knowledge graph visualization canvas | MIT |

## Planned / External Cloud Services

Supabase (managed PostgreSQL + pgvector) — configured for production (`render.yaml`, `DEPLOYMENT.md`), not yet provisioned live.

## AI assistance disclosure

This project is developed with the assistance of an AI coding assistant (Claude by Anthropic). All
generated code is reviewed, tested and owned by the project team. AI-generated content inside the
product (extraction, conflict proposals) will always be schema-validated and checked by deterministic
rules, and no AI output or metric is hardcoded.
