# MemoraX System Architecture

MemoraX is a conflict-aware, bitemporal long-term memory infrastructure platform for AI agents. Instead of blindly appending vector chunks, MemoraX normalizes incoming statements into structured facts, resolves contradictions against existing workspace knowledge using deterministic policies plus LLM semantic reasoning, preserves append-only bitemporal version history, propagates dependency impact across a knowledge graph, and serves evidence-grounded answers through a context- and time-aware agent.

---

## 1. System Architecture Diagram

```mermaid
flowchart LR
    subgraph Clients["Client Layer (Browser & External Agents)"]
        UI["Next.js 15 Web Console (Vercel)"]
        EXT["External AI Agents (REST / SSE)"]
    end

    subgraph Security["API Gateway & Security Middleware"]
        CORS["CORS Allowlist & Security Headers"]
        REQ["RequestContextMiddleware (X-Request-ID)"]
        AUTH["Workspace API Key Auth (HMAC-SHA256)"]
    end

    subgraph Core["FastAPI Application Services (Render Docker)"]
        EXT_SVC["FactExtractionService"]
        HYB_RET["HybridMemoryRetrievalService"]
        CR_ENG["ConflictResolutionEngine"]
        TEMP_SVC["TemporalQueryService"]
        KG_SVC["KnowledgeGraphService (NetworkX)"]
        IMP_SVC["ImpactAnalysisService"]
        AGENT_SVC["MemoryChatAgentService"]
        BENCH_SVC["BenchmarkRunnerService"]
    end

    subgraph AI["AI & Embedding Providers"]
        LLM["GeminiProvider (gemini-2.5-flash via google-genai)"]
        EMB["SentenceTransformerProvider (all-MiniLM-L6-v2, 384-d)"]
    end

    subgraph Data["Persistent Storage (Supabase PostgreSQL + pgvector)"]
        PG_MEM[("memories & memory_versions (pgvector HNSW)")]
        PG_CON[("conflicts & resolution_events")]
        PG_KG[("memory_relationships & impact_events")]
        PG_OBS[("sources, conversations, messages, metrics")]
    end

    UI -->|HTTPS JSON / SSE| CORS
    EXT -->|HTTPS Bearer mx_...| CORS
    CORS --> REQ --> AUTH
    AUTH --> EXT_SVC
    AUTH --> TEMP_SVC
    AUTH --> KG_SVC
    AUTH --> AGENT_SVC
    AUTH --> BENCH_SVC

    EXT_SVC --> LLM
    EXT_SVC --> EMB
    EXT_SVC --> HYB_RET
    HYB_RET --> PG_MEM
    EXT_SVC --> CR_ENG
    CR_ENG --> LLM
    CR_ENG --> PG_MEM
    CR_ENG --> PG_CON
    CR_ENG --> IMP_SVC
    IMP_SVC --> KG_SVC
    KG_SVC --> PG_KG
    IMP_SVC --> PG_KG
    TEMP_SVC --> PG_MEM
    AGENT_SVC --> TEMP_SVC
    AGENT_SVC --> HYB_RET
    AGENT_SVC --> KG_SVC
    AGENT_SVC --> LLM
    AGENT_SVC --> PG_OBS
    BENCH_SVC --> CR_ENG
    BENCH_SVC --> TEMP_SVC
    BENCH_SVC --> PG_OBS
```

---

## 2. Use Case Diagram

```mermaid
flowchart LR
    DEV(["AI Developer"])
    REV(["Human Reviewer"])
    AGENT(["External AI Agent"])

    subgraph MemoraX["MemoraX Platform Capabilities"]
        UC1["Create & Isolate Workspaces and API Keys"]
        UC2["Ingest Natural Language or Structured Facts"]
        UC3["Query Current Valid Facts by Context Scope"]
        UC4["Reconstruct Historical Time-Machine Snapshots"]
        UC5["Inspect & Resolve Flagged Memory Conflicts"]
        UC6["Explore Knowledge Graph & Impact Propagation"]
        UC7["Chat with Evidence-Grounded AI Memory Agent"]
        UC8["Run Reproducible Baseline Comparison Benchmarks"]
    end

    DEV --> UC1
    DEV --> UC2
    DEV --> UC3
    DEV --> UC4
    DEV --> UC6
    DEV --> UC7
    DEV --> UC8

    REV --> UC5
    REV --> UC6
    REV --> UC4

    AGENT --> UC2
    AGENT --> UC3
    AGENT --> UC4
    AGENT --> UC7
```

---

## 3. Memory Ingestion Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    actor Caller as Client or AI Agent
    participant API as FastAPI /memories/ingest
    participant Idem as Idempotency & Source Store
    participant Ext as FactExtractionService
    participant LLM as GeminiProvider
    participant Emb as SentenceTransformer (384-d)
    participant Ret as HybridMemoryRetrieval
    participant Eng as ConflictResolutionEngine
    participant DB as PostgreSQL + pgvector
    participant Imp as ImpactAnalysisService

    Caller->>API: POST /api/v1/memories/ingest (statement, source, valid_from, idempotency_key)
    API->>Idem: Verify workspace key & idempotency digest
    Idem-->>API: New ingestion (or replay cached payload)
    API->>Ext: Extract structured facts (with untrusted_input isolation)
    Ext->>LLM: Request Pydantic StructuredFact extraction
    LLM-->>Ext: subject, predicate, value, scope, valid_from, valid_to, uncertainty, evidence_quote
    Ext->>Emb: Compute 384-d L2-normalized embedding
    Emb-->>Ext: embedding vector
    Ext->>Ret: Retrieve candidates (entity + predicate + pgvector cosine)
    Ret->>DB: Query candidate memories in workspace_id
    DB-->>Ret: Candidate memories + versions
    Ret-->>API: Ranked candidates
    API->>Eng: Analyze conflict & propose resolution
    Eng->>LLM: Semantic comparison (when deterministic rules do not settle)
    LLM-->>Eng: Proposed decision + explanation
    Eng->>Eng: Policy Validator (source reliability, uncertainty, context scope, temporal bounds)
    Eng->>DB: Transactionally write Memory, MemoryVersion, Conflict, ResolutionEvent
    opt Memory replaced, modified, or invalidated
        Eng->>Imp: Trigger dependency graph traversal
        Imp->>DB: Mark downstream memories needs_revalidation & log ImpactEvent
    end
    API-->>Caller: Ingestion response (decisions, memory_ids, conflict_ids, resolution_events)
```

---

## 4. Conflict Resolution Workflow

```mermaid
flowchart TD
    START["Incoming Fact + Source Provenance"] --> NORM["Canonicalize Entity, Predicate & Scope"]
    NORM --> CAND["Hybrid Candidate Retrieval (Exact Match + pgvector Top-K)"]
    CAND --> EMPTY{"Any matching existing memories?"}
    EMPTY -->|No| DEC_CREATE["CREATE New Memory + Version 1"]
    EMPTY -->|Yes| CTX_CHECK{"Same context scope? (e.g. prod vs staging)"}

    CTX_CHECK -->|No| DEC_COEXIST["COEXIST Scoped Sibling Memories"]
    CTX_CHECK -->|Yes| DUP_CHECK{"Same normalized value & overlapping interval?"}

    DUP_CHECK -->|Yes| DEC_MERGE["MERGE / Reinforce Provenance & Confidence"]
    DUP_CHECK -->|No| TEMP_CHECK{"Later valid_from & verified higher/equal reliability?"}

    TEMP_CHECK -->|Yes| DEC_REPLACE["REPLACE (Close old valid_to, append active MemoryVersion)"]
    TEMP_CHECK -->|No| PARTIAL{"Partial extension / non-contradictory detail?"}

    PARTIAL -->|Yes| DEC_MODIFY["MODIFY (Append new MemoryVersion with updated payload)"]
    PARTIAL -->|No| UNTRUSTED{"Untrusted, speculative, or low-reliability source?"}

    UNTRUSTED -->|Yes| DEC_REJECT["REJECT or FLAG_FOR_REVIEW (Protect active truth)"]
    UNTRUSTED -->|No| DEC_FLAG["FLAG_FOR_REVIEW + Open Conflict Record"]

    DEC_REPLACE --> IMPACT["Run Graph ImpactAnalysisService"]
    DEC_MODIFY --> IMPACT
    DEC_CREATE --> AUDIT["Write Auditable ResolutionEvent"]
    DEC_COEXIST --> AUDIT
    DEC_MERGE --> AUDIT
    DEC_REJECT --> AUDIT
    DEC_FLAG --> AUDIT
    IMPACT --> AUDIT
```

---

## 5. Temporal Retrieval Workflow (Memory Time Machine)

```mermaid
flowchart TD
    Q["Query (query, valid_at, known_at, scope, as_of interpretation)"] --> PARSE["TemporalQueryService.interpret_temporal_bounds"]
    PARSE --> FILTER_TX["Filter Transaction Time: version.recorded_at <= known_at (or now)"]
    FILTER_TX --> PICK_VER["Select Latest Knowledge State per memory_id as of known_at"]
    PICK_VER --> CHECK_VALID["Check Valid Time: valid_from <= valid_at AND (valid_to IS NULL OR valid_to > valid_at)"]
    CHECK_VALID --> CHECK_SUP["Guard Retroactive Edits: handle original_valid_to if closed after known_at"]
    CHECK_SUP --> RANK["Apply Scope Filter + Hybrid Semantic/Entity Scoring"]
    RANK --> SNAP["Return Point-in-Time Snapshot with Source Citations & Version IDs"]
```

---

## 6. Knowledge Graph Relationships & Dependency Impact

```mermaid
flowchart LR
    M1["Memory A (Auth Token Signing: HS256 -> RS256)"]
    M2["Memory B (API Gateway JWT Verification)"]
    M3["Memory C (SDK Token Caching Policy)"]
    M4["Memory D (Mobile Client Login Flow)"]
    M5["Context Node (production)"]
    SRC["Evidence Source (RFC-Auth-v2)"]

    M2 -->|DEPENDS_ON| M1
    M3 -->|DEPENDS_ON| M2
    M4 -->|SUPPORTS| M2
    M1 -->|SUPERSEDES| M1_OLD["Memory A v1 (HS256, expired)"]
    M1 -->|DERIVED_FROM| SRC
    M1 -->|BELONGS_TO_CONTEXT| M5
    M1_BAD["Disputed Claim (No Auth)"] -->|CONTRADICTS| M1
```

Graph implementation details:
- Persistent edge store: PostgreSQL `memory_relationships` table scoped by `workspace_id`, recording `provenance_kind` (`VERIFIED` or `AI_SUGGESTED`) and optional `evidence_quote`.
- In-memory analysis: `networkx.DiGraph` built per workspace for neighbor traversal, cycle-safe BFS/DFS propagation, depth tracking, and review priority scoring (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`).
- Safe revalidation: Updating or superseding `Memory A` marks `Memory B` and `Memory C` with `needs_revalidation = true` and emits immutable `impact_events` without automatically falsifying downstream memories.

---

## 7. Directory Structure

```text
memorax/
├── backend/
│   ├── alembic/versions/        # 0001..0005 PostgreSQL + pgvector migrations
│   ├── app/
│   │   ├── api/v1/endpoints/    # health, workspaces, memories, conflicts, resolutions, graph, agent, analytics
│   │   ├── core/                # config, logging, middleware, errors, security
│   │   ├── db/                  # SQLAlchemy Base, session builder
│   │   ├── models/              # ORM models (workspaces, memories, conflicts, graph, telemetry)
│   │   ├── schemas/             # Pydantic v2 request/response and AI extraction schemas
│   │   └── services/            # extraction, retrieval, resolution, temporal, graph, impact, agent, benchmark
│   ├── tests/                   # 149 unit, migration, API integration, agent, and benchmark tests
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/app/                 # App Router pages (/, /dashboard, /playground, /memories, /timeline, /conflicts, /graph, /analytics)
│   ├── src/components/          # Reusable UI primitives, sidebar workspace modal, React Flow graph, error states
│   ├── src/lib/                 # Typed API client, auth context, theme provider, Vitest unit specs
│   └── vercel.json
├── ARCHITECTURE.md
├── API_DOCUMENTATION.md
├── DATABASE_SCHEMA.md
├── EVALUATION.md
├── DEPLOYMENT.md
├── SECURITY.md
├── LIMITATIONS.md
├── THIRD_PARTY_DISCLOSURES.md
├── DEMO_SCRIPT.md
└── render.yaml
```
