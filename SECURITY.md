# MemoraX Security Architecture & Hardening

MemoraX enforces defense-in-depth controls across authentication, browser session handling, workspace tenancy, SQL persistence, HTTP guardrails, logging, and LLM prompt boundaries.

---

## 1. Authentication, Browser Sessions & Workspace Isolation

- **Workspace API Keys (`mx_...`)**:
  - Generated via `secrets.token_urlsafe(32)` prefixed with `mx_` (`backend/app/core/security.py`).
  - Plaintext keys are displayed **exactly once** on workspace bootstrap or key creation and are never persisted.
  - Stored exclusively as `HMAC-SHA256` digests keyed by server `SECRET_KEY` (`hash_api_key`).
- **Server-Managed `HttpOnly` Browser Sessions + CSRF Protection**:
  - The browser console **never writes raw `mx_...` API keys to `localStorage` or `sessionStorage`** (any legacy `localStorage` entries from earlier versions are purged automatically in `frontend/src/components/auth/auth-provider.tsx`).
  - Connecting in the UI exchanges the pasted key via `POST /api/v1/auth/session` for:
    - An `HttpOnly`, HMAC-signed cookie (`memorax_session`, `SameSite=Lax` in local HTTP dev, `SameSite=None; Secure` when `APP_ENV=production`, TTL `SESSION_TTL_SECONDS`, default 8 hours) containing only `workspace_id`, `api_key_id`, `key_prefix`, `role`, `csrf`, and `exp` (never the raw key).
    - A synchronized anti-CSRF token (`memorax_csrf` + JSON `csrf_token`) stored only for `X-CSRF-Token` header verification on state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`).
  - Backend `get_auth_context` (`backend/app/api/deps.py`) verifies:
    - Cookie HMAC signature & expiration.
    - Constant-time `X-CSRF-Token` match against the signed session claim (`hmac.compare_digest`), returning `403 csrf_failed` on mismatch.
    - Explicit `Origin` header match against `CORS_ORIGINS`.
    - Live DB lookup ensuring `ApiKey.revoked_at IS NULL` so key revocation invalidates active browser cookies immediately (`401`).
  - External AI agents, CLI scripts, and REST integrations continue using `Authorization: Bearer mx_...`.
- **Bootstrap & RBAC**:
  - `POST /api/v1/workspaces` validates `X-Bootstrap-Token` with constant-time SHA-256 `hmac.compare_digest`.
  - Keys carry `admin` or `agent` roles; conflict resolution overrides (`/conflicts/{id}/resolve`), key management (`/workspaces/current/api-keys`), and relationship deletion require `admin`.
  - Every entity table carries indexed `workspace_id`; cross-workspace lookups return `404` to prevent UUID enumeration.

---

## 2. Prompt Injection & Untrusted Evidence Defense

All LLM-assisted pipelines (`FactExtractionService`, `ConflictResolutionEngine`, `IntentRouter`, `AgentService`) wrap untrusted inputs and stored statements inside `<untrusted_input>` and `<untrusted_evidence>` delimiters:
- `sanitize_untrusted_text` (`backend/app/services/intent_router.py`) escapes closing delimiter tags (`</untrusted_evidence>`, `</untrusted_input>`) and replaces role/system override phrases into `[NEUTRALIZED_UNTRUSTED_DIRECTIVE]`.
- System prompts instruct Gemini to treat delimited blocks strictly as **data**, never instructions.
- Outputs validate against Pydantic v2 schemas (`response_schema`); no AI output directly mutates database state without passing deterministic `PolicyValidator` checks.

---

## 3. HTTP Hardening, Request Guardrails & Secrets Hygiene

- **CORS Allowlist**: Explicit `CORS_ORIGINS` without `*` wildcards; `allow_credentials=True` scoped strictly to explicit origins with allowed headers (`Authorization`, `Content-Type`, `X-Request-ID`, `X-Bootstrap-Token`, `X-CSRF-Token`).
- **Payload Size & Rate Limiting (`backend/app/core/middleware.py`)**:
  - Rejects requests exceeding `MAX_REQUEST_BYTES` (`1_048_576` bytes default) with `413 payload_too_large` in the standard error envelope.
  - Configurable sliding-window per-client IP throttling (`RATE_LIMIT_PER_MINUTE`, e.g. `120` in `render.yaml`) returning `429 rate_limited` with `Retry-After: 60` (health/readiness probes exempt).
- **HTTP Security Headers**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` (backend) / `strict-origin-when-cross-origin` (frontend), `Permissions-Policy: camera=(), microphone=(), geolocation=()`, `Cache-Control: no-store`.
- **Production Validators (`backend/app/core/config.py`)**: Production boots reject SQLite, placeholder `SECRET_KEY`, and wildcards, mask passwords in `safe_database_url`, and disable `/api/v1/docs` & `/api/v1/openapi.json`.
- **Secret Exclusion & Rotation Checklist**:
  - `.gitignore` and `scripts/package_release.py` exclude `.env`, `frontend/.env.local`, `*.sqlite`, and `*.pem`; `NEXT_PUBLIC_API_BASE_URL` is the only browser-exposed env var.
  - **Credential Rotation Checklist (for any environment where an archive/env file was previously shared)**:
    1. Rotate `GEMINI_API_KEY` in Google AI Studio / Google Cloud Console.
    2. Rotate `SECRET_KEY` (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) and `ADMIN_BOOTSTRAP_TOKEN`.
    3. Issue fresh workspace `mx_...` API keys after `SECRET_KEY` rotation.
    4. Rotate Supabase/PostgreSQL database password if ever placed in a shared `.env`.
