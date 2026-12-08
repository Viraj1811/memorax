# MemoraX Database Schema

MemoraX uses **PostgreSQL 16 + pgvector** (managed via **Supabase PostgreSQL** in production) managed through SQLAlchemy 2.x and Alembic migrations (`0001` through `0005`). Local unit/integration tests run cleanly on SQLite when `APP_ENV=test`, while production strictly requires PostgreSQL with `pgvector`.

---

## 1. Database Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    WORKSPACES ||--o{ API_KEYS : owns
    WORKSPACES ||--o{ SOURCES : collects
    WORKSPACES ||--o{ MEMORIES : isolates
    WORKSPACES ||--o{ CONFLICTS : tracks
    WORKSPACES ||--o{ CONVERSATIONS : hosts

    SOURCES ||--o{ MEMORIES : latest_source
    SOURCES ||--o{ MEMORY_VERSIONS : evidences

    MEMORIES ||--o{ MEMORY_VERSIONS : has_append_only_versions
    MEMORIES ||--o{ MEMORY_RELATIONSHIPS : source_node
    MEMORIES ||--o{ MEMORY_RELATIONSHIPS : target_node
    MEMORIES ||--o{ CONFLICTS : existing_or_incoming
    MEMORIES ||--o{ IMPACT_EVENTS : triggers_or_affected
    MEMORIES ||--o{ RESOLUTION_EVENTS : audited_for

    CONFLICTS ||--o{ RESOLUTION_EVENTS : resolved_by
    CONVERSATIONS ||--o{ MESSAGES : contains
    CONVERSATIONS ||--o{ INFERENCE_METRICS : measures
```

---

## 2. Core Tables & Columns

### 2.1 Tenant & Access Control

- **`workspaces`**
  - `id` (UUID PK), `owner_id` (String), `name` (String), `slug` (String, unique), `created_at` (DateTime TZ), `updated_at` (DateTime TZ).
- `api_keys`: `id` (UUID PK), `workspace_id` (UUID FK -> `workspaces.id`), `name` (String), `role` (String: `admin` | `agent`), `key_prefix` (String), `key_hash` (String, HMAC-SHA256 hex digest), `created_at`, `last_used_at`, `revoked_at`.

### 2.2 Provenance & Bitemporal Memory Storage

- **`sources`**
  - `id` (UUID PK), `workspace_id` (UUID FK), `source_type` (String), `source_identifier` (String), `title` (String), `original_evidence` (Text), `source_timestamp` (DateTime TZ), `configured_reliability` (Float), `content_hash` (String), `metadata_json` (JSON), `created_at` (DateTime TZ).
- **`memories`**
  - `id` (UUID PK), `workspace_id` (UUID FK), `subject` (String), `predicate` (String), `structured_value` (JSON), `statement` (Text), `scope` (String), `context` (JSON), `confidence` (Float), `status` (String: `active`, `superseded`, `disputed`, `expired`, `retracted`), `latest_source_id` (UUID FK -> `sources.id`), `current_version_number` (Integer), `row_version` (Integer, optimistic concurrency), `idempotency_key` (String), `payload_hash` (String), `valid_from` (DateTime TZ), `valid_to` (DateTime TZ nullable), `recorded_at` (DateTime TZ), `needs_revalidation` (Boolean), `revalidation_reason` (Text nullable), `revalidation_requested_at` (DateTime TZ nullable), `embedding` (`VECTOR(384)` via pgvector), `created_at`, `updated_at`.
- **`memory_versions`** *(append-only immutable ledger)*
  - `id` (UUID PK), `workspace_id` (UUID FK), `memory_id` (UUID FK -> `memories.id`), `version_number` (Integer), `subject`, `predicate`, `structured_value`, `statement`, `scope`, `context`, `confidence`, `status`, `source_id` (UUID FK -> `sources.id`), `valid_from` (DateTime TZ), `valid_to` (DateTime TZ nullable), `original_valid_to` (DateTime TZ nullable — preserves pre-supersession valid interval for accurate transaction-time reconstruction), `recorded_at` (DateTime TZ), `superseded_at` (DateTime TZ nullable), `change_reason` (String), `embedding` (`VECTOR(384)`).

### 2.3 Conflict Detection & Audit Trail

- **`conflicts`**
  - `id` (UUID PK), `workspace_id` (UUID FK), `existing_memory_id` (UUID FK), `existing_version_id` (UUID FK), `incoming_memory_id` (UUID FK nullable), `incoming_source_id` (UUID FK nullable), `incoming_statement` (Text), `incoming_value` (JSON), `conflict_type` (String), `severity` (String), `status` (String: `open`, `resolved`, `dismissed`), `reason` (Text), `similarity_score` (Float), `proposed_action` (String), `resolved_action` (String nullable), `resolution_notes` (Text nullable), `detected_at` (DateTime TZ), `resolved_at` (DateTime TZ nullable).
- **`resolution_events`**
  - `id` (UUID PK), `workspace_id` (UUID FK), `memory_id` (UUID FK nullable), `memory_version_id` (UUID FK nullable), `conflict_id` (UUID FK nullable), `source_id` (UUID FK nullable), `action` (String: `CREATE`, `MERGE`, `REPLACE`, `MODIFY`, `COEXIST`, `REJECT`, `FLAG_FOR_REVIEW`), `actor_type` (String), `actor_id` (String), `proposed_action` (String), `validator_verdict` (String), `detected_conflict_type` (String), `explanation` (Text), `incoming_fact`, `existing_memory_ids`, `affected_memory_ids`, `supporting_evidence`, `conflicting_evidence`, `applicable_rules`, `confidence_breakdown`, `input_payload`, `decision_metadata` (JSON), `confidence_before` (Float), `confidence_after` (Float), `created_at` (DateTime TZ).
- **`ingestion_records`**
  - `id` (UUID PK), `workspace_id` (UUID FK), `idempotency_key` (String), `request_hash` (String), `source_id` (UUID FK), `response_payload` (JSON), `created_at` (DateTime TZ).

### 2.4 Knowledge Graph & Impact Propagation

- **`memory_relationships`**
  - `id` (UUID PK), `workspace_id` (UUID FK), `source_memory_id` (UUID FK), `target_memory_id` (UUID FK), `relationship_type` (String: `DEPENDS_ON`, `SUPPORTS`, `CONTRADICTS`, `SUPERSEDES`, `DERIVED_FROM`, `RELATED_TO`, `BELONGS_TO_CONTEXT`), `confidence` (Float), `provenance_kind` (String: `VERIFIED`, `AI_SUGGESTED`), `evidence_quote` (Text nullable), `description` (Text nullable), `metadata_json` (JSON), `created_by_source_id` (UUID FK nullable), `created_at`, `updated_at`.
- **`impact_events`**
  - `id` (UUID PK), `workspace_id` (UUID FK), `trigger_memory_id` (UUID FK), `trigger_version_number` (Integer), `trigger_action` (String), `affected_memory_id` (UUID FK), `impact_depth` (Integer), `is_direct` (Boolean), `priority` (String: `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`), `relationship_path` (JSON), `explanation` (Text), `marked_for_revalidation` (Boolean), `status` (String), `created_at` (DateTime TZ).

### 2.5 Conversational Agent, Telemetry & Benchmarks

- **`conversations`** & **`messages`**
  - Persist AI Playground multi-turn sessions, role (`user` | `assistant`), linked `source_id`, `retrieved_memory_ids`, and `decision_summary`.
- **`inference_metrics`**
  - Captures `operation`, `provider`, `model_name`, `latency_ms`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `success`, `error_code`, and `metadata_json`.
- **`benchmark_results`**
  - Stores reproducible benchmark run summaries (`run_name`, `system_variant`, `dataset_name`, `dataset_size`, `conflict_precision`, `conflict_recall`, `stale_memory_rate`, `answer_accuracy`, `avg_latency_ms`, and rich `metrics_json`).

---

## 3. Indexes & Bitemporal Guarantees

- **Vector Search (PostgreSQL)**: Alembic migration `0002_memory_data_model` installs the `vector` extension (`CREATE EXTENSION IF NOT EXISTS vector`) and creates `pgvector` HNSW cosine distance indexes (`vector_cosine_ops`) on `memories.embedding` and `memory_versions.embedding`.
- **Workspace Isolation**: Every entity table carries a non-null indexed `workspace_id` foreign key; cross-workspace lookups return HTTP `404` to avoid existence leakage.
- **Migration Chain (`backend/alembic/versions/`)**:
  1. `0001_foundation_workspaces_and_api_keys`
  2. `0002_memory_data_model`
  3. `0003_conflict_resolution_engine`
  4. `0004_bitemporal_original_valid_to`
  5. `0005_graph_and_impact_analysis`
