# MemoraX Technical Diagrams (Mermaid Source)

All 12 diagrams below map directly to implemented modules, routes, and database tables in the MemoraX codebase.

---

## 1. Complete System Architecture

```mermaid
flowchart LR
    subgraph Clients["Clients"]
        UI["Next.js 15 Console (11 Pages)"]
        EXT["External AI Agents (Bearer mx_...)"]
    end

    subgraph Security["Security & Edge Middleware"]
        CORS["CORS Explicit Allowlist + Credentials"]
        MW["RequestContextMiddleware (X-Request-ID, 1 MiB Cap, Rate Limit, Security Headers)"]
        AUTH["Auth Dependency (Bearer HMAC-SHA256 or HttpOnly Cookie + X-CSRF-Token + Origin)"]
    end

    subgraph Services["FastAPI Backend Services"]
        EXT_SVC["FactExtractionService"]
        RET_SVC["HybridRetrievalService"]
        CR_SVC["ConflictResolutionEngine + PolicyValidator + ConfidenceEngine"]
        TEMP_SVC["TemporalQueryService"]
        KG_SVC["KnowledgeGraphService (NetworkX)"]
        IMP_SVC["ImpactAnalysisService"]
        AG_SVC["AgentService + IntentRouter"]
        BENCH_SVC["BenchmarkRunner + AppendOnlySemanticBaseline"]
    end

    subgraph Providers["AI & Embedding Providers"]
        GEM["GeminiLLMProvider (gemini-2.5-flash via google-genai)"]
        EMB["SentenceTransformerProvider (all-MiniLM-L6-v2, 384-d)"]
    end

    subgraph DB["Persistence Layer (PostgreSQL 16 + pgvector / SQLite Test Fallback)"]
        MEM[("memories, memory_versions, sources")]
        CONF[("conflicts, resolution_events, ingestion_records")]
        GRAPH[("memory_relationships, impact_events")]
        TELEM[("workspaces, api_keys, conversations, messages, inference_metrics, benchmark_results")]
    end

    UI -->|HTTPS Cookie + X-CSRF-Token| CORS
    EXT -->|HTTPS Bearer mx_...| CORS
    CORS --> MW --> AUTH
    AUTH --> Services
    EXT_SVC --> GEM
    EXT_SVC --> EMB
    CR_SVC --> GEM
    CR_SVC --> RET_SVC --> MEM
    CR_SVC --> CONF
    CR_SVC --> IMP_SVC --> KG_SVC --> GRAPH
    AG_SVC --> GEM
    AG_SVC --> TEMP_SVC --> MEM
    AG_SVC --> TELEM
    BENCH_SVC --> TELEM
```

---

## 2. Use Case Diagram

```mermaid
flowchart LR
    DEV(["AI Developer"])
    REV(["Human Reviewer"])
    AGENT(["External AI Agent"])

    subgraph Platform["MemoraX Capabilities"]
        U1["Provision Workspaces & Manage API Keys"]
        U2["Extract & Ingest Structured Facts"]
        U3["Resolve Contradictions & Context Isolation"]
        U4["Review Flagged Conflicts & Record Explanations"]
        U5["Query Bitemporal Time Machine Snapshots"]
        U6["Inspect Knowledge Graph & Blast Radius"]
        U7["Converse via Grounded 9-Stage Agent"]
        U8["Execute Reproducible Baseline Benchmarks"]
    end

    DEV --> U1
    DEV --> U2
    DEV --> U3
    DEV --> U5
    DEV --> U6
    DEV --> U7
    DEV --> U8

    REV --> U4
    REV --> U5
    REV --> U6

    AGENT --> U2
    AGENT --> U3
    AGENT --> U5
    AGENT --> U7
```

---

## 3. Database Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    WORKSPACES ||--o{ API_KEYS : owns
    WORKSPACES ||--o{ SOURCES : collects
    WORKSPACES ||--o{ MEMORIES : isolates
    WORKSPACES ||--o{ CONFLICTS : tracks
    WORKSPACES ||--o{ CONVERSATIONS : hosts

    SOURCES ||--o{ MEMORIES : latest_source
    SOURCES ||--o{ MEMORY_VERSIONS : evidences

    MEMORIES ||--o{ MEMORY_VERSIONS : version_ledger
    MEMORIES ||--o{ MEMORY_RELATIONSHIPS : source_node
    MEMORIES ||--o{ MEMORY_RELATIONSHIPS : target_node
    MEMORIES ||--o{ CONFLICTS : conflicting_memories
    MEMORIES ||--o{ IMPACT_EVENTS : triggers_or_affected
    MEMORIES ||--o{ RESOLUTION_EVENTS : audited_for

    CONFLICTS ||--o{ RESOLUTION_EVENTS : resolved_by
    CONVERSATIONS ||--o{ MESSAGES : contains
    CONVERSATIONS ||--o{ INFERENCE_METRICS : logs
```

---

## 4. Memory Ingestion Workflow

```mermaid
flowchart TD
    IN["Incoming Text or Structured Facts + Source Metadata"] --> IDEM{"Idempotency key replay?"}
    IDEM -->|Yes| REPLAY["Return Stored IngestionRecord"]
    IDEM -->|No| EXT["FactExtractionService (Pydantic LLMExtractionResult + Delimiter Guard)"]
    EXT --> NORM["Normalize Entity, Predicate, Context, Scope & Temporal Bounds"]
    NORM --> EMB["Embed Statement (all-MiniLM-L6-v2, 384-d)"]
    EMB --> CAND["HybridRetrievalService (Exact Canonical Match + Vector Cosine Top-K)"]
    CAND --> ENGINE["ConflictResolutionEngine + PolicyValidator"]
    ENGINE --> TX["Atomic DB Commit (Memory, MemoryVersion, Conflict, ResolutionEvent)"]
    TX --> CHECK{"Replaced, Modified, or Invalidated?"}
    CHECK -->|Yes| IMP["ImpactAnalysisService (Mark Downstream needs_revalidation + ImpactEvent)"]
    CHECK -->|No| OUT["Return IngestMemoriesResponse"]
    IMP --> OUT
```

---

## 5. Conflict Resolution Flowchart

```mermaid
flowchart TD
    START["Evaluate Incoming Fact vs Primary Existing Memory"] --> HAS{"Existing match on canonical subject + predicate?"}
    HAS -->|No| SPEC{"Impossible temporal bounds or ungrounded low-conf negation?"}
    SPEC -->|Yes| REJ["REJECT (Policy R10)"]
    SPEC -->|No| LOWNEW{"Lower reliability below review threshold?"}
    LOWNEW -->|Yes| FLAG0["FLAG_FOR_REVIEW (Pending Human Review)"]
    LOWNEW -->|No| CRE["CREATE (Version 1 ACTIVE)"]

    HAS -->|Yes| CTX{"Context & Scope Relation"}
    CTX -->|DIFFERENT| COEX["COEXIST (Keep both scopes ACTIVE)"]
    CTX -->|SAME or REFINEMENT| VAL{"Equivalent value & overlapping interval?"}
    VAL -->|Yes| MERGE["MERGE (Reinforce provenance & confidence)"]
    VAL -->|No| PARTIAL{"Partial dict extension from verified source?"}
    PARTIAL -->|Yes| MOD["MODIFY (Merge dict attributes, preserve v1)"]
    PARTIAL -->|No| SUP{"Later valid_from + verified sufficient reliability?"}
    SUP -->|Yes| REP["REPLACE (Close old valid_to, append active vN+1)"]
    SUP -->|No| FLAG1["FLAG_FOR_REVIEW (Open Conflict + CONTRADICTS Edge)"]
```

---

## 6. Memory Update Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    actor Caller as Client or Agent
    participant API as POST /memories/ingest
    participant Engine as ConflictResolutionEngine
    participant Policy as PolicyValidator
    participant Repo as MemoryRepository
    participant Impact as ImpactAnalysisService

    Caller->>API: Verified migration Python 3.10 -> 3.12 (valid_from Dec 2)
    API->>Engine: Analyze against active Python 3.10 (v1)
    Engine->>Policy: Validate proposed REPLACE decision
    Policy-->>Engine: APPROVED (R7_VERIFIED_TEMPORAL_SUPERSESSION_REPLACE)
    Engine->>Repo: Set v1 valid_to=Dec 2, superseded_at=now, original_valid_to=null
    Engine->>Repo: Append v2 ACTIVE (Python 3.12, source_id, change_reason)
    Engine->>Repo: Record ResolutionEvent (applied rules, confidence breakdown)
    Engine->>Impact: Traverse reverse DEPENDS_ON edges from memory_id
    Impact->>Repo: Set downstream needs_revalidation=true & write ImpactEvent
    API-->>Caller: 201 Created (decision=REPLACE, memory v2, audit event)
```

---

## 7. AI Retrieval Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    actor User as User or External Agent
    participant Agent as AgentService (/chat or /agent/retrieve)
    participant Router as IntentRouter
    participant Ret as Temporal / Hybrid Retrieval
    participant Guard as Safety & Certainty Evaluator
    participant LLM as GeminiLLMProvider

    User->>Agent: Query with optional context/scope, valid_at, known_at
    Agent->>Router: Classify intent + sanitize untrusted text
    Router-->>Agent: IntentClassificationRead (entities, context, constraints)
    Agent->>Ret: Fetch temporally & contextually valid candidate memories
    Ret-->>Agent: Filtered candidates + open conflicts
    Agent->>Guard: Rank evidence, classify claim_origin, detect ambiguity/disputes
    Guard-->>Agent: Certainty tier (grounded | partial | disputed | insufficient)
    opt Chat mode with grounded/disputed evidence
        Agent->>LLM: Synthesize answer from delimited untrusted_evidence blocks
        LLM-->>Agent: LLMAgentAnswerProposal (citations verified)
    end
    Agent-->>User: Grounded answer, citations, conflicts, impact, pipeline_trace
```

---

## 8. Temporal Memory Workflow

```mermaid
flowchart TD
    Q["Bitemporal Query (valid_at, known_at, NL query, include_future, include_expired)"] --> NL["interpret_temporal_query (UTC ISO parsing)"]
    NL --> KFILTER["Filter MemoryVersion rows where recorded_at <= known_at"]
    KFILTER --> LATEST["Select latest version_number per memory_id known at known_at"]
    LATEST --> RECOV["Reconstruct effective valid_to via original_valid_to if superseded after known_at"]
    RECOV --> VFILTER["Check valid_from <= valid_at AND (effective_valid_to IS NULL OR effective_valid_to > valid_at)"]
    VFILTER --> SFILTER["Apply canonical scope_matches & normalized entity/predicate filters"]
    SFILTER --> OUT["Return Snapshot / Timeline / Compare Diff with Version & Source IDs"]
```

---

## 9. Source Provenance Workflow

```mermaid
flowchart LR
    RAW["Ingested Document / Log / Claim"] --> SRC["Source Row (source_type, source_identifier, original_evidence, reliability, sha256)"]
    SRC --> VER["Append-Only MemoryVersion (source_id, embedding, change_reason)"]
    SRC --> RES["ResolutionEvent (supporting_evidence, conflicting_evidence, rules, confidence_breakdown)"]
    VER --> CIT["Agent Citation & GET /memories/{id}/provenance"]
    RES --> CIT
```

---

## 10. Dependency Impact Workflow

```mermaid
flowchart TD
    UPD["Trigger Memory Replaced, Modified, or Invalidated"] --> BUILD["Load Workspace memory_relationships into NetworkX DiGraph"]
    BUILD --> BFS["Reverse BFS Traversal along DEPENDS_ON, DERIVED_FROM, REQUIRES, SUPPORTS"]
    BFS --> CYCLE{"Cycle detected?"}
    CYCLE -->|Yes| BOUND["Record cycle_paths & stop revisiting visited nodes"]
    CYCLE -->|No| DEPTH["Compute hop depth (1 = Direct, >=2 = Indirect)"]
    BOUND --> PRIO["Assign ImpactPriority (CRITICAL, HIGH, MEDIUM, LOW)"]
    DEPTH --> PRIO
    PRIO --> MARK["Mark affected memories needs_revalidation = true (do NOT auto-falsify)"]
    MARK --> LOG["Persist auditable ImpactEvent rows with relationship_path"]
```

---

## 11. Deployment Architecture

```mermaid
flowchart LR
    USER(["Browser / AI Agent Client"]) -->|HTTPS| VERCEL["Vercel (Next.js 15 Frontend + Security Headers)"]
    USER -->|HTTPS API Bearer| RENDER["Render Docker Web Service (FastAPI + Uvicorn + Pre-cached MiniLM)"]
    VERCEL -->|HTTPS Cookie + X-CSRF-Token + CORS| RENDER
    RENDER -->|psycopg3 + SSL Pooler| SUPABASE[("Supabase PostgreSQL 16 + pgvector HNSW")]
    RENDER -->|HTTPS google-genai| GEMINI["Google Gemini API (gemini-2.5-flash)"]
```

---

## 12. Authentication Flow (HttpOnly Cookie + CSRF & Bearer Agents)

```mermaid
flowchart TD
    CALLER{"Caller Type"} -->|External Agent / CLI / Pytest| HDR["Authorization: Bearer mx_..."]
    HDR --> HASH["HMAC-SHA256 Hash Lookup (revoked_at IS NULL)"]
    HASH --> CTX["AuthContext (workspace_id, role)"]

    CALLER -->|Browser Console| LOGIN["POST /api/v1/auth/session with mx_..."]
    LOGIN --> HASH2["Verify API Key Hash in DB"]
    HASH2 --> COOKIE["Set HttpOnly Signed memorax_session Cookie + memorax_csrf Cookie"]
    COOKIE --> META["Store Non-Secret Metadata + csrf_token in sessionStorage (Zero localStorage / Zero Raw Secret)"]
    META --> BROWSER_REQ["Browser Request (credentials: include + X-CSRF-Token on POST/PATCH/DELETE)"]
    BROWSER_REQ --> VERIFY["Verify HMAC Cookie + Expiry + Origin Allowlist + Constant-Time CSRF + DB Revocation"]
    VERIFY --> CTX
```
