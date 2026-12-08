/** TypeScript types mirroring backend Pydantic schemas in backend/app/schemas. */

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
}

export type CheckStatus = "ok" | "error" | "pending" | "not_initialized" | "skipped";

export interface CheckResult {
  status: CheckStatus;
  detail: string | null;
  latency_ms: number | null;
}

export interface MigrationCheck extends CheckResult {
  current_revision: string | null;
  head_revision: string | null;
}

export interface ReadinessResponse {
  status: "ready" | "not_ready";
  timestamp: string;
  checks: {
    database: CheckResult;
    migrations: MigrationCheck;
  };
}

export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    details?: unknown;
    request_id?: string | null;
  };
}

export type ApiKeyRole = "admin" | "agent" | "readonly";

export interface WorkspaceRead {
  id: string;
  name: string;
  slug: string;
  owner_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApiKeyRead {
  id: string;
  name: string;
  role: ApiKeyRole;
  key_prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface ApiKeyCreated extends ApiKeyRead {
  secret: string;
}

export interface WorkspaceBootstrapResponse {
  workspace: WorkspaceRead;
  api_key: ApiKeyCreated;
}

export interface AuthSessionRead {
  workspace: WorkspaceRead;
  key_prefix: string;
  key_role: ApiKeyRole;
  expires_at: string | null;
  csrf_token: string | null;
}

export type MemoryStatus =
  | "ACTIVE"
  | "HISTORICAL"
  | "DISPUTED"
  | "REJECTED"
  | "PENDING_REVIEW"
  | "INVALIDATED";

export type RelationshipType =
  | "DEPENDS_ON"
  | "SUPPORTS"
  | "CONTRADICTS"
  | "SUPERSEDES"
  | "DERIVED_FROM"
  | "RELATED_TO"
  | "BELONGS_TO_CONTEXT"
  | "RELATES_TO"
  | "REQUIRES"
  | "INVALIDATES";

export type RelationshipProvenance = "VERIFIED" | "AI_SUGGESTED";

export type ConflictStatus = "OPEN" | "RESOLVED" | "DISMISSED";
export type ConflictSeverity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type ConflictType =
  | "NONE"
  | "DIRECT_CONTRADICTION"
  | "TEMPORAL_SUPERSESSION"
  | "CONTEXTUAL_DIFFERENCE"
  | "DUPLICATE"
  | "PARTIAL_MODIFICATION"
  | "AMBIGUOUS"
  | "UNVERIFIED_SOURCE"
  | "DEPENDENCY_INCONSISTENCY"
  | "VALUE_CONTRADICTION"
  | "TEMPORAL_OVERLAP"
  | "LOW_CONFIDENCE"
  | "CONTEXT_MISMATCH"
  | "SOURCE_DISAGREEMENT";

export type ResolutionAction =
  | "CREATE"
  | "MERGE"
  | "REPLACE"
  | "MODIFY"
  | "COEXIST"
  | "REJECT"
  | "FLAG_FOR_REVIEW"
  | "KEEP_EXISTING"
  | "SUPERSEDE"
  | "APPROVE"
  | "DISMISS"
  | "INVALIDATE"
  | "MANUAL_OVERRIDE";

export type ImpactPriority = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
export type ImpactStatus = "OPEN" | "REVIEWED" | "DISMISSED";

export type AgentIntent =
  | "QUESTION"
  | "MEMORY_UPDATE"
  | "HISTORICAL_QUERY"
  | "CONFLICT_QUERY"
  | "GRAPH_QUERY";

export type ClaimOrigin =
  | "VERIFIED_EVIDENCE"
  | "USER_PROVIDED_CLAIM"
  | "DISPUTED_EVIDENCE"
  | "AI_GENERATED_INFERENCE";

export type CertaintyLevel =
  | "grounded"
  | "partial"
  | "disputed"
  | "insufficient"
  | "clarification_needed";

export interface SourceInput {
  source_type: string;
  source_identifier: string;
  title?: string | null;
  original_evidence: string;
  source_timestamp: string;
  configured_reliability?: number;
  metadata_json?: Record<string, unknown>;
}

export interface SourceRead {
  id: string;
  workspace_id: string;
  source_type: string;
  source_identifier: string;
  title: string | null;
  original_evidence: string;
  source_timestamp: string;
  configured_reliability: number;
  content_hash: string;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface MemoryVersionRead {
  id: string;
  workspace_id: string;
  memory_id: string;
  version_number: number;
  subject: string;
  predicate: string;
  structured_value: unknown;
  statement: string;
  scope: string;
  context: Record<string, unknown>;
  confidence: number;
  status: MemoryStatus;
  source_id: string | null;
  valid_from: string;
  valid_to: string | null;
  original_valid_to: string | null;
  recorded_at: string;
  superseded_at: string | null;
  change_reason: string | null;
}

export interface MemoryRead {
  id: string;
  workspace_id: string;
  subject: string;
  predicate: string;
  structured_value: unknown;
  statement: string;
  scope: string;
  context: Record<string, unknown>;
  confidence: number;
  status: MemoryStatus;
  latest_source_id: string;
  current_version_number: number;
  row_version: number;
  valid_from: string;
  valid_to: string | null;
  recorded_at: string;
  needs_revalidation: boolean;
  revalidation_reason: string | null;
  revalidation_requested_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MemoryDetailRead extends MemoryRead {
  latest_source: SourceRead | null;
  versions: MemoryVersionRead[];
}

export interface MemoryListResponse {
  items: MemoryRead[];
  total: number;
  limit: number;
  offset: number;
}

export interface ResolutionEventRead {
  id: string;
  workspace_id: string;
  action: ResolutionAction;
  actor_type: string;
  actor_id: string | null;
  memory_id: string | null;
  memory_version_id: string | null;
  conflict_id: string | null;
  source_id: string | null;
  incoming_fact: Record<string, unknown>;
  existing_memory_ids: string[];
  detected_conflict_type: string | null;
  proposed_action: string | null;
  validator_verdict: string | null;
  applicable_rules: string[];
  supporting_evidence: Record<string, unknown>[];
  conflicting_evidence: Record<string, unknown>[];
  explanation: string;
  confidence_before: number | null;
  confidence_after: number | null;
  affected_memory_ids: string[];
  input_payload: Record<string, unknown>;
  decision_metadata: Record<string, unknown>;
  created_at: string;
}

export interface MemoryProvenanceRead {
  memory_id: string;
  workspace_id: string;
  sources: SourceRead[];
  lineage: { version: MemoryVersionRead; source: SourceRead | null }[];
  resolution_events: ResolutionEventRead[];
}

export interface MemoryRelationshipRead {
  id: string;
  workspace_id: string;
  source_memory_id: string;
  target_memory_id: string;
  relationship_type: RelationshipType;
  confidence: number;
  provenance_kind: RelationshipProvenance;
  evidence_quote: string | null;
  description: string | null;
  metadata_json: Record<string, unknown>;
  created_by_source_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConflictRead {
  id: string;
  workspace_id: string;
  existing_memory_id: string;
  existing_version_id: string | null;
  incoming_memory_id: string | null;
  incoming_source_id: string | null;
  incoming_statement: string;
  incoming_value: unknown;
  conflict_type: ConflictType;
  severity: ConflictSeverity;
  status: ConflictStatus;
  reason: string;
  similarity_score: number | null;
  proposed_action: string | null;
  resolved_action: string | null;
  resolution_notes: string | null;
  detected_at: string;
  resolved_at: string | null;
}

export interface ConflictListResponse {
  items: ConflictRead[];
  total: number;
  limit: number;
  offset: number;
}

export interface ResolutionEventListResponse {
  items: ResolutionEventRead[];
  total: number;
  limit: number;
  offset: number;
}

export interface ConfidenceBreakdownRead {
  score: number;
  is_calibrated_probability: false;
  scoring_note: string;
  components: Record<string, number>;
  weights: Record<string, number>;
  supporting_factors: string[];
  penalties: string[];
}

export interface IngestedFactOutcome {
  decision: ResolutionAction;
  proposed_decision: ResolutionAction;
  validator_verdict: string;
  detected_conflict_type: ConflictType;
  applicable_rules: string[];
  confidence_estimate: ConfidenceBreakdownRead;
  explanation: string;
  memory: MemoryDetailRead | null;
  conflict: ConflictRead | null;
  resolution_event: ResolutionEventRead;
}

export interface IngestMemoriesResponse {
  workspace_id: string;
  source_id: string;
  idempotent_replay: boolean;
  outcomes: IngestedFactOutcome[];
}

export interface ConflictAnalysisItem {
  incoming_fact: Record<string, unknown>;
  existing_memory_ids: string[];
  candidate_memories: MemoryRead[];
  detected_conflict_type: ConflictType;
  severity: ConflictSeverity;
  proposed_decision: ResolutionAction;
  validated_decision: ResolutionAction;
  validator_verdict: string;
  applicable_rules: string[];
  confidence_estimate: ConfidenceBreakdownRead;
  supporting_evidence: Record<string, unknown>[];
  conflicting_evidence: Record<string, unknown>[];
  explanation: string;
}

export interface ConflictAnalyzeResponse {
  workspace_id: string;
  analyses: ConflictAnalysisItem[];
}

export interface ConflictResolveResponse {
  conflict: ConflictRead;
  resolution_event: ResolutionEventRead;
  affected_memory: MemoryDetailRead | null;
}

export interface ReactFlowNodeDTO {
  id: string;
  type: string;
  position: { x: number; y: number };
  data: Record<string, unknown>;
}

export interface ReactFlowEdgeDTO {
  id: string;
  source: string;
  target: string;
  type: string;
  label: string;
  animated: boolean;
  data: Record<string, unknown>;
}

export interface GraphSummary {
  total_nodes: number;
  total_edges: number;
  memory_nodes: number;
  entity_nodes: number;
  version_nodes: number;
  source_nodes: number;
  context_nodes: number;
  verified_edges: number;
  ai_suggested_edges: number;
  cycle_count: number;
}

export interface KnowledgeGraphResponse {
  workspace_id: string;
  nodes: ReactFlowNodeDTO[];
  edges: ReactFlowEdgeDTO[];
  summary: GraphSummary;
}

export interface ImpactedMemoryItem {
  affected_memory_id: string;
  subject: string;
  predicate: string;
  statement: string;
  status: string;
  confidence: number;
  impact_depth: number;
  is_direct: boolean;
  priority: ImpactPriority;
  needs_revalidation: boolean;
  relationship_path: Record<string, unknown>[];
  explanation: string;
}

export interface ImpactAnalysisResponse {
  workspace_id: string;
  trigger_memory_id: string;
  trigger_subject: string;
  trigger_predicate: string;
  trigger_action: string;
  cycle_detected: boolean;
  cycle_paths: string[][];
  direct_impact_count: number;
  indirect_impact_count: number;
  impacted_memories: ImpactedMemoryItem[];
  persisted_event_ids: string[];
}

export interface ImpactEventRead {
  id: string;
  workspace_id: string;
  trigger_memory_id: string;
  trigger_version_number: number;
  trigger_action: string;
  affected_memory_id: string;
  impact_depth: number;
  is_direct: boolean;
  priority: ImpactPriority;
  relationship_path: Record<string, unknown>[];
  explanation: string;
  marked_for_revalidation: boolean;
  status: ImpactStatus;
  created_at: string;
}

export interface ImpactEventListResponse {
  items: ImpactEventRead[];
  total: number;
  limit: number;
  offset: number;
}

export type TemporalState =
  | "CURRENTLY_VALID"
  | "FUTURE_EFFECTIVE"
  | "EXPIRED"
  | "HISTORICAL_SUPERSEDED";

export interface TemporalMemoryEntry {
  memory_id: string;
  memory_version_id: string;
  workspace_id: string;
  version_number: number;
  subject: string;
  predicate: string;
  structured_value: unknown;
  statement: string;
  scope: string;
  context: Record<string, unknown>;
  confidence: number;
  status: MemoryStatus;
  temporal_state: TemporalState;
  valid_from: string;
  valid_to: string | null;
  recorded_at: string;
  superseded_at: string | null;
  change_reason: string | null;
  source_id: string | null;
  source: SourceRead | null;
}

export interface InterpretedTemporalQueryRead {
  original_query: string;
  valid_at: string | null;
  known_at: string | null;
  matched_expressions: string[];
  interpretation_mode: string;
}

export interface TemporalSnapshotResponse {
  workspace_id: string;
  valid_at: string;
  known_at: string | null;
  include_future: boolean;
  include_expired: boolean;
  interpreted_query: InterpretedTemporalQueryRead | null;
  total: number;
  limit: number;
  offset: number;
  items: TemporalMemoryEntry[];
}

export interface TemporalTimelineResponse {
  workspace_id: string;
  known_at: string | null;
  total: number;
  limit: number;
  offset: number;
  entries: TemporalMemoryEntry[];
}

export interface SnapshotMemoryChange {
  memory_id: string;
  subject: string;
  predicate: string;
  changed_fields: string[];
  from_entry: TemporalMemoryEntry;
  to_entry: TemporalMemoryEntry;
}

export interface SnapshotCompareResponse {
  workspace_id: string;
  from_valid_at: string;
  from_known_at: string | null;
  to_valid_at: string;
  to_known_at: string | null;
  summary: {
    added_count: number;
    removed_count: number;
    changed_count: number;
    unchanged_count: number;
  };
  added: TemporalMemoryEntry[];
  removed: TemporalMemoryEntry[];
  changed: SnapshotMemoryChange[];
}

export interface EvidenceCitationRead {
  memory_id: string;
  memory_version_id: string | null;
  version_number: number;
  subject: string;
  predicate: string;
  structured_value: unknown;
  statement: string;
  scope: string;
  context: Record<string, unknown>;
  status: string;
  confidence: number;
  needs_revalidation: boolean;
  claim_origin: ClaimOrigin;
  valid_from: string;
  valid_to: string | null;
  recorded_at: string;
  source_id: string | null;
  source_type: string | null;
  source_identifier: string | null;
  evidence_quote: string | null;
  configured_reliability: number | null;
  rank_score: number;
  semantic_similarity: number | null;
  unresolved_conflicts: Record<string, unknown>[];
}

export interface AgentTelemetryRead {
  provider: string;
  model: string;
  total_latency_ms: number;
  llm_latency_ms: number;
  retrieval_latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  retrieved_count: number;
  stored_count: number;
}

export interface RetrievalPipelineTrace {
  intent_classification: {
    intent: AgentIntent;
    subject: string | null;
    normalized_subject: string | null;
    predicate: string | null;
    normalized_predicate: string | null;
    context: Record<string, unknown>;
    scope: string | null;
    temporal_constraint_text: string | null;
    valid_at: string | null;
    known_at: string | null;
    asks_about_provenance: boolean;
    asks_about_impact: boolean;
    is_ambiguous: boolean;
    ambiguity_reason: string | null;
    should_store_memory: boolean;
    confidence: number;
    rationale: string;
  };
  entities: string[];
  predicates: string[];
  context_filter: Record<string, unknown>;
  scope_filter: string | null;
  valid_at: string | null;
  known_at: string | null;
  candidate_count: number;
  filtered_count: number;
  conflict_count: number;
  impact_count: number;
  prompt_injection_signals_neutralized: number;
}

export interface ChatResponse {
  workspace_id: string;
  conversation_id: string;
  user_message_id: string;
  assistant_message_id: string;
  intent: AgentIntent;
  answer: string;
  certainty_level: CertaintyLevel;
  needs_clarification: boolean;
  clarification_question: string | null;
  claims_summary: Record<string, number>;
  ai_inference_notes: string | null;
  citations: EvidenceCitationRead[];
  conflicts: ConflictRead[];
  impact_analysis: ImpactAnalysisResponse | null;
  ingested_result: IngestMemoriesResponse | null;
  pipeline_trace: RetrievalPipelineTrace;
  telemetry: AgentTelemetryRead;
}

export interface ConversationRead {
  id: string;
  workspace_id: string;
  title: string;
  external_session_id: string | null;
  model_name: string | null;
  status: "ACTIVE" | "ARCHIVED";
  metadata_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface MessageRead {
  id: string;
  workspace_id: string;
  conversation_id: string;
  sequence_number: number;
  role: "USER" | "ASSISTANT" | "SYSTEM" | "TOOL";
  content: string;
  source_id: string | null;
  retrieved_memory_ids: string[];
  decision_summary: Record<string, unknown>;
  created_at: string;
}

export interface ConversationListResponse {
  items: ConversationRead[];
  total: number;
  limit: number;
  offset: number;
}

export interface ConversationDetailResponse {
  conversation: ConversationRead;
  messages: MessageRead[];
}

export interface AgentRetrieveResponse {
  workspace_id: string;
  agent_id: string;
  query: string;
  intent: AgentIntent;
  certainty_level: CertaintyLevel;
  needs_clarification: boolean;
  clarification_question: string | null;
  claims_summary: Record<string, number>;
  citations: EvidenceCitationRead[];
  conflicts: ConflictRead[];
  impact_analysis: ImpactAnalysisResponse | null;
  pipeline_trace: RetrievalPipelineTrace;
  telemetry: AgentTelemetryRead;
}

export interface InferenceMetricRead {
  id: string;
  workspace_id: string;
  conversation_id: string | null;
  message_id: string | null;
  operation: string;
  provider: string;
  model_name: string;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  success: boolean;
  error_code: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface BenchmarkResultRead {
  id: string;
  workspace_id: string;
  run_name: string;
  system_variant: string;
  dataset_name: string;
  dataset_size: number;
  conflict_precision: number | null;
  conflict_recall: number | null;
  stale_memory_rate: number | null;
  answer_accuracy: number | null;
  avg_latency_ms: number | null;
  metrics_json: Record<string, unknown>;
  notes: string | null;
  started_at: string;
  completed_at: string | null;
  created_at: string;
}

export interface WorkspaceAnalyticsResponse {
  workspace_id: string;
  memory_total: number;
  memory_counts_by_status: Record<string, number>;
  needs_revalidation_count: number;
  version_count: number;
  relationship_count: number;
  source_count: number;
  conflict_counts_by_status: Record<string, number>;
  impact_open_count: number;
  decision_distribution: Record<string, number>;
  inference_summary: {
    total_calls: number;
    success_calls: number;
    avg_latency_ms: number;
    total_prompt_tokens: number;
    total_completion_tokens: number;
    total_tokens: number;
    calls_by_operation: Record<string, number>;
  };
  recent_inference_metrics: InferenceMetricRead[];
  benchmark_results: BenchmarkResultRead[];
  runtime_config: {
    app_env: string;
    llm_provider: string;
    llm_model: string;
    llm_configured: boolean;
    embedding_model: string;
    embedding_dimension: number;
  };
}
