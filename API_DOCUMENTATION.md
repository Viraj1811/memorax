# MemoraX API Documentation

All application endpoints live under `/api/v1` and speak JSON (`application/json`), with optional Server-Sent Events (`text/event-stream`) on `POST /api/v1/chat`. In non-production environments, interactive OpenAPI docs are served at `/api/v1/docs` and `/api/v1/openapi.json`.

---

## 1. Authentication & Headers

| Header / Cookie | Required For | Format / Notes |
| --- | --- | --- |
| `Authorization` | REST API clients, AI agents & CLI | `Bearer mx_<token>` |
| `memorax_session` cookie + `X-CSRF-Token` | Browser console sessions | Server-signed `HttpOnly` cookie minted via `POST /api/v1/auth/session` + CSRF header on `POST`/`PATCH`/`DELETE` |
| `X-Bootstrap-Token` | `POST /api/v1/workspaces` | Matches server `ADMIN_BOOTSTRAP_TOKEN` (16+ chars) |
| `X-Request-ID` | Optional on all requests | Propagated or auto-generated UUID returned in response header & error payloads |

Cross-workspace resource lookups return `404 Not Found` (never `403`) so unauthorized callers cannot probe foreign workspace UUIDs.

---

## 2. Standard Error Envelope

```json
{
  "error": {
    "code": "CONFLICT_NOT_FOUND",
    "message": "Conflict not found in this workspace.",
    "request_id": "2c8b0f74-8b2d-4c8a-a8e2-2986b64028d1",
    "details": {}
  }
}
```

---

## 3. Complete Endpoint Reference

### 3.1 Health & Readiness

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/health` | Public | Liveness probe for container orchestrators (`{"status": "ok"}`) |
| `GET` | `/api/v1/ready` | Public | Readiness probe verifying database connectivity and Alembic head revision (`503` when unready) |

### 3.2 Authentication Sessions, Workspaces & API Keys

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/auth/session` | Public (`api_key` in body) | Exchange an `mx_...` key for a signed `HttpOnly` session cookie + CSRF token |
| `GET` | `/api/v1/auth/session` | Bearer or Cookie | Inspect active authenticated workspace session metadata |
| `DELETE` | `/api/v1/auth/session` | Public / Cookie | Clear `memorax_session` and `memorax_csrf` cookies cleanly |
| `POST` | `/api/v1/workspaces` | `X-Bootstrap-Token` | Provision workspace and initial `admin` API key (plaintext shown once) |
| `GET` | `/api/v1/workspaces/current` | Bearer | Inspect active workspace metadata & caller role |
| `GET` | `/api/v1/workspaces/current/api-keys` | Bearer (`admin`) | List active & revoked API key prefixes in workspace |
| `POST` | `/api/v1/workspaces/current/api-keys` | Bearer (`admin`) | Issue an additional `admin` or `agent` key |
| `DELETE` | `/api/v1/workspaces/current/api-keys/{key_id}` | Bearer (`admin`) | Revoke an API key immediately |

### 3.3 Core Memory Ingestion, Extraction & Hybrid Search

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/memories` | Bearer | Direct structured memory creation (`idempotency_key` supported) |
| `GET` | `/api/v1/memories` | Bearer | Filter/paginate memories; supports `status`, `scope`, `subject`, `search`, `valid_at`, `known_at` |
| `POST` | `/api/v1/memories/extract` | Bearer | Extract Pydantic structured facts from text + preview candidate matches (read-only) |
| `POST` | `/api/v1/memories/ingest` | Bearer | Full extraction + hybrid retrieval + conflict resolution + impact propagation |
| `POST` | `/api/v1/memories/search` | Bearer | Hybrid normalized entity/predicate + 384-d cosine vector retrieval |
| `GET` | `/api/v1/memories/{memory_id}` | Bearer | Retrieve memory with latest source & version summary |
| `POST` | `/api/v1/memories/{memory_id}/versions` | Bearer | Append an immutable version (`valid_from` / `valid_to` / `change_reason`) |
| `GET` | `/api/v1/memories/{memory_id}/versions` | Bearer | List append-only version lineage |
| `GET` | `/api/v1/memories/{memory_id}/provenance` | Bearer | Retrieve linked sources, versions, and resolution audit trail |
| `POST` | `/api/v1/memories/relationships` | Bearer | Create directed memory relationship |
| `GET` | `/api/v1/memories/{memory_id}/relationships` | Bearer | List incoming and outgoing relationships for a memory |

### 3.4 Temporal Reasoning (Memory Time Machine)

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/memories/timeline` | Bearer | Chronological bitemporal event timeline (`subject`, `scope`, `start_at`, `end_at`) |
| `GET` | `/api/v1/memories/snapshot` | Bearer | Reconstruct point-in-time workspace state (`valid_at` and/or `known_at`, UTC ISO-8601) |
| `GET` | `/api/v1/memories/compare` | Bearer | Diff two bitemporal snapshots (`from_valid_at`/`to_valid_at` required; optional `from_known_at`/`to_known_at`) |
| `GET` | `/api/v1/memories/{memory_id}/history` | Bearer | Full valid-time & transaction-time evolution + sources + audit events for one memory |

### 3.5 Conflict Resolution & Audit

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/conflicts/analyze` | Bearer | Dry-run conflict analysis against workspace state without persisting writes |
| `GET` | `/api/v1/conflicts` | Bearer | List detected conflicts (`status=open|resolved|dismissed`, `severity`) |
| `GET` | `/api/v1/conflicts/{conflict_id}` | Bearer | Get conflict details including candidate values and proposed resolution |
| `POST` | `/api/v1/conflicts/{conflict_id}/resolve` | Bearer (`admin`) | Apply manual human verification (`REPLACE`, `MODIFY`, `COEXIST`, `APPROVE`, `REJECT`, `DISMISS`) |
| `GET` | `/api/v1/resolutions` | Bearer | List auditable `resolution_events` with explanations & rule traces |

### 3.6 Knowledge Graph & Dependency Impact Analysis

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/graph` | Bearer | Return workspace nodes & edges filtered by relationship type, scope, or provenance |
| `GET` | `/api/v1/graph/neighbors/{memory_id}` | Bearer | Retrieve k-hop neighborhood around a memory |
| `POST` | `/api/v1/graph/relationships` | Bearer | Create validated typed relationship (`DEPENDS_ON`, `SUPPORTS`, `CONTRADICTS`, `SUPERSEDES`, `DERIVED_FROM`, `RELATED_TO`, `BELONGS_TO_CONTEXT`) |
| `GET` | `/api/v1/graph/relationships/{relationship_id}` | Bearer | Get single relationship edge |
| `DELETE` | `/api/v1/graph/relationships/{relationship_id}` | Bearer (`admin`) | Delete relationship edge cleanly |
| `GET` | `/api/v1/graph/impact/{memory_id}` | Bearer | Compute/inspect direct & indirect dependency impact paths and priorities (`CRITICAL`/`HIGH`/`MEDIUM`/`LOW`) |
| `GET` | `/api/v1/graph/impacts` | Bearer | List persisted `impact_events` flagging `needs_revalidation` memories |

### 3.7 Context-Aware AI Agent & External Agent API

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/chat` | Bearer | Intent-routed AI conversation (`stream: true` emits SSE token/citation frames) |
| `GET` | `/api/v1/conversations` | Bearer | List workspace chat conversations |
| `GET` | `/api/v1/conversations/{conversation_id}` | Bearer | Load persisted messages, retrieved memory IDs, and decision summaries |
| `POST` | `/api/v1/agent/memory` | Bearer | Programmatic ingestion endpoint for external autonomous agents |
| `POST` | `/api/v1/agent/retrieve` | Bearer | Grounded context- and time-filtered retrieval returning citations & conflict warnings |

### 3.8 Analytics & Benchmarking

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/analytics` | Bearer | Database-backed overview metrics, conflict/decision breakdowns, inference latency, and active non-secret config |
| `POST` | `/api/v1/analytics/benchmarks/run` | Bearer | Execute offline/evaluation benchmark comparison (`memoraX` vs `baseline_append_only`) and persist `benchmark_results` |

---

## 4. Example Requests

### Ingest a Fact with Provenance

```bash
curl -X POST http://localhost:8000/api/v1/memories/ingest \
  -H "Authorization: Bearer mx_your_workspace_key" \
  -H "Content-Type: application/json" \
  -d '{
    "text": "Billing Service migrated to PostgreSQL 16 in production starting Dec 1, 2026.",
    "source_type": "deployment_log",
    "source_identifier": "deploy-419",
    "configured_reliability": 0.92,
    "scope": "production",
    "valid_from": "2026-12-01T00:00:00Z"
  }'
```

### Query Bitemporal Memory Time Machine

```bash
curl "http://localhost:8000/api/v1/memories/snapshot?valid_at=2026-12-01T12:00:00Z&known_at=2026-12-01T23:59:59Z&scope=production" \
  -H "Authorization: Bearer mx_your_workspace_key"
```
