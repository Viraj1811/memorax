# MemoraX Deployment Guide

MemoraX is designed for split-service production deployment:
- **Database**: **Supabase PostgreSQL** with `pgvector` enabled (`VECTOR(384)`)
- **Backend API**: **Render** Docker web service (`render.yaml` + `backend/Dockerfile`)
- **Frontend Console**: **Vercel** Next.js 15 application (`frontend/vercel.json`)

> **Important Status Note:** Deployment configuration files (`render.yaml`, `backend/Dockerfile`, `frontend/vercel.json`) and schema migrations (`0001`–`0005`) are prepared and tested locally/offline (and verified for PostgreSQL DDL generation), while live PostgreSQL + `pgvector` runtime execution and cloud provisioning on Supabase, Render, and Vercel are **NOT DEPLOYED / BLOCKED locally** (no live Docker/pgvector instance available locally). Follow the steps below to provision and verify live hosting.

---

## 1. Provision Supabase PostgreSQL

1. Create a new Supabase project and note the PostgreSQL connection string (**Project Settings -> Database -> Connection string**, using URI format with `?sslmode=require`).
   - Example format: `postgresql://postgres.<project-ref>:<password>@<host>:5432/postgres?sslmode=require`
   - MemoraX automatically normalizes `postgres://` and `postgresql://` to `postgresql+psycopg://` for `psycopg` v3 compatibility.
2. Confirm `pgvector` support is available in the database (migration `0002_memory_data_model` executes `CREATE EXTENSION IF NOT EXISTS vector`).
3. Run Alembic migrations against the Supabase connection string before serving traffic (also automated at container startup via `backend/Dockerfile`):
   ```bash
   cd backend
   export DATABASE_URL="postgresql://postgres.<ref>:<password>@<host>:5432/postgres?sslmode=require"
   alembic upgrade head
   ```

---

## 2. Deploy the Backend to Render

1. Push this repository to GitHub/GitLab with secrets excluded (`.env` and `frontend/.env.local` are ignored by `.gitignore`).
2. In the Render dashboard, select **New -> Blueprint** (or create a Web Service pointing to `render.yaml` with `rootDir: backend` and `dockerfilePath: ./Dockerfile`).
3. Set all required secret environment variables in Render (`sync: false` keys in `render.yaml`):
   - `APP_ENV=production`
   - `LOG_JSON=true`
   - `RATE_LIMIT_PER_MINUTE=120`
   - `MAX_REQUEST_BYTES=1048576`
   - `SESSION_TTL_SECONDS=28800`
   - `DATABASE_URL=<Supabase PostgreSQL URI with ?sslmode=require>`
   - `SECRET_KEY=<64+ random urlsafe chars; generate with python -c "import secrets; print(secrets.token_urlsafe(48))">`
   - `ADMIN_BOOTSTRAP_TOKEN=<16+ random chars for workspace provisioning>`
   - `CORS_ORIGINS=https://your-app.vercel.app` (exact frontend origin(s), comma-separated; wildcards `*` are rejected at startup because credentialed `HttpOnly` cookie sessions are enabled)
   - `GEMINI_API_KEY=<your Google AI Studio / Gemini API key>`
4. Note on embeddings: `backend/Dockerfile` pre-caches `sentence-transformers/all-MiniLM-L6-v2` into `/app/.cache/huggingface` with `EMBEDDING_LOCAL_FILES_ONLY=true` so container cold starts do not hit HuggingFace Hub.
5. Verify Render health & readiness probes once deployed:
   - Liveness: `GET https://<your-render-service>.onrender.com/api/v1/health` -> `200 {"status": "ok"}`
   - Readiness: `GET https://<your-render-service>.onrender.com/api/v1/ready` -> `200` (verifies Supabase connection and Alembic revision `0005` head)

---

## 3. Deploy the Frontend to Vercel

1. Import the repository into Vercel and set **Root Directory** to `frontend`.
2. Vercel automatically detects `frontend/vercel.json` (`framework: nextjs`, `installCommand: npm ci`, `buildCommand: npm run build`).
3. Configure the required environment variable in Vercel:
   - `NEXT_PUBLIC_API_BASE_URL=https://<your-render-service>.onrender.com`
   - Never add `GEMINI_API_KEY`, `SECRET_KEY`, or `DATABASE_URL` to Vercel or `NEXT_PUBLIC_*` variables.
4. Deploy and copy the resulting Vercel origin URL (`https://your-app.vercel.app`) back into the backend `CORS_ORIGINS` setting on Render, then restart/redeploy the Render service.

---

## 4. Post-Deployment Verification & Bootstrap

1. Provision the initial workspace using `ADMIN_BOOTSTRAP_TOKEN`:
   ```bash
   curl -X POST https://<your-render-service>.onrender.com/api/v1/workspaces \
     -H "X-Bootstrap-Token: <ADMIN_BOOTSTRAP_TOKEN>" \
     -H "Content-Type: application/json" \
     -d '{"name": "Production Workspace"}'
   ```
2. Save the returned `api_key.secret` (`mx_...`) — it is displayed only once.
3. Open your Vercel frontend URL, connect the workspace using the `mx_...` key via **Connect Workspace** (which exchanges the key at `POST /api/v1/auth/session` for a `Secure`, `HttpOnly`, `SameSite=Lax` signed cookie + `X-CSRF-Token` over HTTPS; never storing raw `mx_...` secrets in `localStorage`), and confirm:
   - Overview dashboard loads real database counts.
   - `POST /api/v1/memories/ingest` resolves facts cleanly.
   - `GET /api/v1/ready` reports `ready` with applied migrations.

---

## 5. Production Guardrails & Rollback

- **Startup configuration validation**: In `APP_ENV=production`, `Settings` refuses to boot with SQLite URLs, placeholder `SECRET_KEY` values, secrets under 32 characters, or `*` wildcard CORS origins.
- **Database rollback**: Schema migrations preserve append-only version rows (`memory_versions`), and `alembic downgrade -1` reverts the latest schema revision when needed (always snapshot Supabase before downgrades).
- **App rollback**: Use Render's one-click deploy rollback and Vercel's instant deployment promotion to restore the previous release.
