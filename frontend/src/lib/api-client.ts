import { API_BASE_URL, API_PREFIX } from "@/lib/env";
import type {
  AgentRetrieveResponse,
  ApiKeyCreated,
  ApiKeyRead,
  ApiKeyRole,
  AuthSessionRead,
  ChatResponse,
  ConflictAnalyzeResponse,
  ConflictListResponse,
  ConflictResolveResponse,
  ConflictSeverity,
  ConflictStatus,
  ConversationDetailResponse,
  ConversationListResponse,
  ErrorEnvelope,
  HealthResponse,
  ImpactAnalysisResponse,
  ImpactEventListResponse,
  ImpactPriority,
  ImpactStatus,
  IngestMemoriesResponse,
  KnowledgeGraphResponse,
  MemoryDetailRead,
  MemoryListResponse,
  MemoryProvenanceRead,
  MemoryRelationshipRead,
  MemoryStatus,
  MemoryVersionRead,
  ReadinessResponse,
  RelationshipProvenance,
  RelationshipType,
  ResolutionEventListResponse,
  SnapshotCompareResponse,
  SourceInput,
  TemporalSnapshotResponse,
  TemporalTimelineResponse,
  WorkspaceAnalyticsResponse,
  WorkspaceBootstrapResponse,
  WorkspaceRead,
} from "@/types/api";

const DEFAULT_TIMEOUT_MS = 15000;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: unknown;

  constructor(init: {
    status: number;
    code: string;
    message: string;
    requestId?: string | null;
    details?: unknown;
  }) {
    super(init.message);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.requestId = init.requestId ?? null;
    this.details = init.details;
  }
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  /** Workspace API key, sent as a Bearer token. */
  apiKey?: string;
  headers?: Record<string, string>;
  signal?: AbortSignal;
  timeoutMs?: number;
  /** Non-2xx statuses whose JSON body should be returned instead of thrown. */
  acceptStatuses?: number[];
}

type UnauthorizedHandler = () => void;
let unauthorizedHandler: UnauthorizedHandler | null = null;
let activeCsrfToken: string | null = null;

function readCsrfFromCookie(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split(";")
    .map((c) => c.trim())
    .find((c) => c.startsWith("memorax_csrf="));
  return match ? decodeURIComponent(match.slice("memorax_csrf=".length)) : null;
}

export function setCsrfToken(token: string | null): void {
  activeCsrfToken = token;
}

export function getCsrfToken(): string | null {
  return activeCsrfToken ?? readCsrfFromCookie();
}

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler;
}

function isErrorEnvelope(payload: unknown): payload is ErrorEnvelope {
  if (typeof payload !== "object" || payload === null) return false;
  const error = (payload as Record<string, unknown>).error;
  if (typeof error !== "object" || error === null) return false;
  const record = error as Record<string, unknown>;
  return typeof record.code === "string" && typeof record.message === "string";
}

function toApiError(status: number, payload: unknown, headerRequestId: string | null): ApiError {
  if (isErrorEnvelope(payload)) {
    return new ApiError({
      status,
      code: payload.error.code,
      message: payload.error.message,
      requestId: payload.error.request_id ?? headerRequestId,
      details: payload.error.details,
    });
  }
  return new ApiError({
    status,
    code: `http_${status}`,
    message: `The backend responded with HTTP ${status}.`,
    requestId: headerRequestId,
  });
}

function toQueryString(params: Record<string, string | number | boolean | string[] | undefined | null>): string {
  const sp = new URLSearchParams();
  for (const [key, val] of Object.entries(params)) {
    if (val === undefined || val === null || val === "") continue;
    if (Array.isArray(val)) {
      for (const entry of val) {
        if (entry) sp.append(key, entry);
      }
    } else {
      sp.set(key, String(val));
    }
  }
  const serialized = sp.toString();
  return serialized ? `?${serialized}` : "";
}

/** Single entry point for every JSON backend call. */
export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, apiKey, signal, timeoutMs = DEFAULT_TIMEOUT_MS } = options;
  const acceptStatuses = options.acceptStatuses ?? [];

  const headers: Record<string, string> = { Accept: "application/json", ...options.headers };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (apiKey) {
    headers.Authorization = `Bearer ${apiKey}`;
  } else if (method !== "GET") {
    const csrf = getCsrfToken();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }

  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const forwardAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener("abort", forwardAbort, { once: true });
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${API_PREFIX}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
      credentials: "include",
      cache: "no-store",
    });
  } catch (error) {
    if (timedOut) {
      throw new ApiError({
        status: 0,
        code: "timeout",
        message: `The backend did not respond within ${timeoutMs} ms.`,
      });
    }
    if (signal?.aborted) throw error;
    throw new ApiError({
      status: 0,
      code: "network_error",
      message:
        "Cannot reach the backend. Check that it is running and that NEXT_PUBLIC_API_BASE_URL is correct.",
    });
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", forwardAbort);
  }

  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }

  const requestId = response.headers.get("x-request-id");
  if (response.status === 401 && path !== "/auth/session" && unauthorizedHandler) {
    unauthorizedHandler();
  }
  if (!response.ok && !acceptStatuses.includes(response.status)) {
    throw toApiError(response.status, payload, requestId);
  }
  if (response.status === 204) return undefined as T;
  if (payload === null) {
    throw new ApiError({
      status: response.status,
      code: "invalid_response",
      message: "The backend returned a response that is not valid JSON.",
      requestId,
    });
  }
  return payload as T;
}

type CallOptions = Pick<RequestOptions, "signal" | "timeoutMs">;

export const api = {
  getHealth: (options: CallOptions = {}) => apiRequest<HealthResponse>("/health", options),
  getReadiness: (options: CallOptions = {}) =>
    apiRequest<ReadinessResponse>("/ready", { ...options, acceptStatuses: [503] }),

  bootstrapWorkspace: (
    payload: { name: string; slug?: string },
    bootstrapToken: string,
    options: CallOptions = {},
  ) =>
    apiRequest<WorkspaceBootstrapResponse>("/workspaces", {
      ...options,
      method: "POST",
      body: payload,
      headers: { "X-Bootstrap-Token": bootstrapToken },
    }),

  createSession: (apiKey: string, options: CallOptions = {}) =>
    apiRequest<AuthSessionRead>("/auth/session", {
      ...options,
      method: "POST",
      body: { api_key: apiKey },
    }),

  getSession: (options: CallOptions = {}) =>
    apiRequest<AuthSessionRead>("/auth/session", options),

  deleteSession: (options: CallOptions = {}) =>
    apiRequest<{ status: string }>("/auth/session", {
      ...options,
      method: "DELETE",
    }),

  getCurrentWorkspace: (apiKey: string, options: CallOptions = {}) =>
    apiRequest<WorkspaceRead>("/workspaces/current", { ...options, apiKey }),

  listApiKeys: (apiKey: string, options: CallOptions = {}) =>
    apiRequest<ApiKeyRead[]>("/workspaces/current/api-keys", { ...options, apiKey }),

  createApiKey: (
    apiKey: string,
    payload: { name: string; role: ApiKeyRole },
    options: CallOptions = {},
  ) =>
    apiRequest<ApiKeyCreated>("/workspaces/current/api-keys", {
      ...options,
      method: "POST",
      apiKey,
      body: payload,
    }),

  revokeApiKey: (apiKey: string, keyId: string, options: CallOptions = {}) =>
    apiRequest<void>(`/workspaces/current/api-keys/${keyId}`, {
      ...options,
      method: "DELETE",
      apiKey,
    }),

  getAnalytics: (apiKey: string, options: CallOptions = {}) =>
    apiRequest<WorkspaceAnalyticsResponse>("/analytics", { ...options, apiKey }),

  runBenchmark: (
    apiKey: string,
    payload: { split?: "dev" | "eval" | "all"; use_llm?: boolean } = { split: "eval" },
    options: CallOptions = {},
  ) =>
    apiRequest<{
      run_name: string;
      split: string;
      total_scenarios: number;
      memorax_accuracy: number;
      baseline_accuracy: number;
      memorax_f1: number | null;
      memorax_decision_accuracy: number | null;
    }>("/analytics/benchmarks/run", {
      ...options,
      method: "POST",
      apiKey,
      body: payload,
      timeoutMs: options.timeoutMs ?? 60000,
    }),

  listMemories: (
    apiKey: string,
    params: {
      status?: MemoryStatus;
      subject?: string;
      predicate?: string;
      scope?: string;
      search?: string;
      min_confidence?: number;
      valid_at?: string;
      recorded_at?: string;
      limit?: number;
      offset?: number;
    } = {},
    options: CallOptions = {},
  ) =>
    apiRequest<MemoryListResponse>(`/memories${toQueryString(params)}`, {
      ...options,
      apiKey,
    }),

  getMemory: (apiKey: string, memoryId: string, options: CallOptions = {}) =>
    apiRequest<MemoryDetailRead>(`/memories/${memoryId}`, { ...options, apiKey }),

  createMemory: (
    apiKey: string,
    payload: {
      subject: string;
      predicate: string;
      structured_value: unknown;
      statement: string;
      scope?: string;
      context?: Record<string, unknown>;
      confidence?: number;
      status?: MemoryStatus;
      source: SourceInput;
      valid_from?: string;
      valid_to?: string | null;
      recorded_at?: string;
      idempotency_key?: string;
    },
    options: CallOptions = {},
  ) =>
    apiRequest<MemoryDetailRead>("/memories", {
      ...options,
      method: "POST",
      apiKey,
      body: payload,
    }),

  appendMemoryVersion: (
    apiKey: string,
    memoryId: string,
    payload: {
      structured_value?: unknown;
      statement?: string;
      scope?: string;
      context?: Record<string, unknown>;
      confidence?: number;
      status?: MemoryStatus;
      source: SourceInput;
      valid_from?: string;
      valid_to?: string | null;
      expected_row_version?: number;
      change_reason: string;
      action?: string;
    },
    options: CallOptions = {},
  ) =>
    apiRequest<MemoryDetailRead>(`/memories/${memoryId}/versions`, {
      ...options,
      method: "POST",
      apiKey,
      body: payload,
    }),

  listMemoryVersions: (apiKey: string, memoryId: string, options: CallOptions = {}) =>
    apiRequest<{ memory_id: string; workspace_id: string; versions: MemoryVersionRead[] }>(
      `/memories/${memoryId}/versions`,
      { ...options, apiKey },
    ),

  getMemoryProvenance: (apiKey: string, memoryId: string, options: CallOptions = {}) =>
    apiRequest<MemoryProvenanceRead>(`/memories/${memoryId}/provenance`, {
      ...options,
      apiKey,
    }),

  listMemoryRelationships: (apiKey: string, memoryId: string, options: CallOptions = {}) =>
    apiRequest<MemoryRelationshipRead[]>(`/memories/${memoryId}/relationships`, {
      ...options,
      apiKey,
    }),

  ingestMemories: (
    apiKey: string,
    payload: {
      text?: string;
      facts?: Record<string, unknown>[];
      source: SourceInput;
      reference_date?: string;
      idempotency_key?: string;
      use_llm_analysis?: boolean;
    },
    options: CallOptions = {},
  ) =>
    apiRequest<IngestMemoriesResponse>("/memories/ingest", {
      ...options,
      method: "POST",
      apiKey,
      body: payload,
      timeoutMs: options.timeoutMs ?? 30000,
    }),

  searchMemories: (
    apiKey: string,
    payload: {
      query: string;
      subject?: string;
      predicate?: string;
      scope?: string;
      context?: Record<string, unknown>;
      min_similarity?: number;
      top_k?: number;
    },
    options: CallOptions = {},
  ) =>
    apiRequest<{ candidates: unknown[]; total: number; latency_ms: number }>("/memories/search", {
      ...options,
      method: "POST",
      apiKey,
      body: payload,
    }),

  listConflicts: (
    apiKey: string,
    params: {
      status?: ConflictStatus;
      severity?: ConflictSeverity;
      memory_id?: string;
      limit?: number;
      offset?: number;
    } = {},
    options: CallOptions = {},
  ) =>
    apiRequest<ConflictListResponse>(`/conflicts${toQueryString(params)}`, {
      ...options,
      apiKey,
    }),

  analyzeConflicts: (
    apiKey: string,
    payload: {
      text?: string;
      facts?: Record<string, unknown>[];
      source?: SourceInput;
      use_llm_analysis?: boolean;
    },
    options: CallOptions = {},
  ) =>
    apiRequest<ConflictAnalyzeResponse>("/conflicts/analyze", {
      ...options,
      method: "POST",
      apiKey,
      body: payload,
      timeoutMs: options.timeoutMs ?? 30000,
    }),

  resolveConflict: (
    apiKey: string,
    conflictId: string,
    payload: {
      resolution_action: "REPLACE" | "MODIFY" | "COEXIST" | "REJECT" | "APPROVE" | "DISMISS";
      resolution_notes: string;
      reviewer_id?: string;
      override_statement?: string;
      override_value?: unknown;
    },
    options: CallOptions = {},
  ) =>
    apiRequest<ConflictResolveResponse>(`/conflicts/${conflictId}/resolve`, {
      ...options,
      method: "POST",
      apiKey,
      body: payload,
    }),

  listResolutions: (
    apiKey: string,
    params: { limit?: number; offset?: number; memory_id?: string } = {},
    options: CallOptions = {},
  ) =>
    apiRequest<ResolutionEventListResponse>(`/resolutions${toQueryString(params)}`, {
      ...options,
      apiKey,
    }),

  getTimeline: (
    apiKey: string,
    params: {
      memory_id?: string;
      subject?: string;
      predicate?: string;
      scope?: string;
      known_at?: string;
      limit?: number;
      offset?: number;
    } = {},
    options: CallOptions = {},
  ) =>
    apiRequest<TemporalTimelineResponse>(`/memories/timeline${toQueryString(params)}`, {
      ...options,
      apiKey,
    }),

  getSnapshot: (
    apiKey: string,
    params: {
      valid_at?: string;
      known_at?: string;
      query?: string;
      subject?: string;
      predicate?: string;
      scope?: string;
      include_future?: boolean;
      include_expired?: boolean;
      limit?: number;
      offset?: number;
    } = {},
    options: CallOptions = {},
  ) =>
    apiRequest<TemporalSnapshotResponse>(`/memories/snapshot${toQueryString(params)}`, {
      ...options,
      apiKey,
    }),

  compareSnapshots: (
    apiKey: string,
    params: {
      from_valid_at?: string;
      from_known_at?: string;
      to_valid_at?: string;
      to_known_at?: string;
      subject?: string;
      predicate?: string;
      scope?: string;
    },
    options: CallOptions = {},
  ) =>
    apiRequest<SnapshotCompareResponse>(`/memories/compare${toQueryString(params)}`, {
      ...options,
      apiKey,
    }),

  getGraph: (
    apiKey: string,
    params: {
      context?: string;
      relationship_type?: RelationshipType[];
      status?: MemoryStatus[];
      valid_at?: string;
      known_at?: string;
      include_entities?: boolean;
      include_versions?: boolean;
      include_sources?: boolean;
      include_contexts?: boolean;
    } = {},
    options: CallOptions = {},
  ) =>
    apiRequest<KnowledgeGraphResponse>(`/graph${toQueryString(params)}`, {
      ...options,
      apiKey,
    }),

  createGraphRelationship: (
    apiKey: string,
    payload: {
      source_memory_id: string;
      target_memory_id: string;
      relationship_type: RelationshipType;
      provenance_kind?: RelationshipProvenance;
      confidence?: number;
      evidence_quote?: string;
      description?: string;
      created_by_source_id?: string;
    },
    options: CallOptions = {},
  ) =>
    apiRequest<MemoryRelationshipRead>("/graph/relationships", {
      ...options,
      method: "POST",
      apiKey,
      body: payload,
    }),

  deleteGraphRelationship: (apiKey: string, relationshipId: string, options: CallOptions = {}) =>
    apiRequest<void>(`/graph/relationships/${relationshipId}`, {
      ...options,
      method: "DELETE",
      apiKey,
    }),

  analyzeImpact: (
    apiKey: string,
    memoryId: string,
    params: { trigger_action?: string; max_depth?: number } = {},
    options: CallOptions = {},
  ) =>
    apiRequest<ImpactAnalysisResponse>(`/graph/impact/${memoryId}${toQueryString(params)}`, {
      ...options,
      apiKey,
    }),

  listImpactEvents: (
    apiKey: string,
    params: {
      trigger_memory_id?: string;
      affected_memory_id?: string;
      priority?: ImpactPriority;
      status?: ImpactStatus;
      limit?: number;
      offset?: number;
    } = {},
    options: CallOptions = {},
  ) =>
    apiRequest<ImpactEventListResponse>(`/graph/impacts${toQueryString(params)}`, {
      ...options,
      apiKey,
    }),

  chat: (
    apiKey: string,
    payload: {
      message: string;
      conversation_id?: string;
      context?: Record<string, unknown>;
      scope?: string;
      valid_at?: string;
      known_at?: string;
      store_mode?: "explicit_only" | "never";
      explicit_store?: boolean;
      use_llm?: boolean;
      stream?: boolean;
      top_k?: number;
    },
    options: CallOptions = {},
  ) =>
    apiRequest<ChatResponse>("/chat", {
      ...options,
      method: "POST",
      apiKey,
      body: { ...payload, stream: false },
      timeoutMs: options.timeoutMs ?? 30000,
    }),

  chatStream: async (
    apiKey: string,
    payload: {
      message: string;
      conversation_id?: string;
      context?: Record<string, unknown>;
      scope?: string;
      valid_at?: string;
      known_at?: string;
      store_mode?: "explicit_only" | "never";
      explicit_store?: boolean;
      use_llm?: boolean;
      top_k?: number;
    },
    handlers: {
      onToken?: (delta: string) => void;
      onDone?: (res: ChatResponse) => void;
    },
    options: CallOptions = {},
  ): Promise<ChatResponse> => {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    };
    if (apiKey) {
      headers.Authorization = `Bearer ${apiKey}`;
    } else {
      const csrf = getCsrfToken();
      if (csrf) headers["X-CSRF-Token"] = csrf;
    }

    const response = await fetch(`${API_BASE_URL}${API_PREFIX}/chat`, {
      method: "POST",
      headers,
      credentials: "include",
      body: JSON.stringify({ ...payload, stream: true }),
      signal: options.signal,
    });
    if (response.status === 401 && unauthorizedHandler) {
      unauthorizedHandler();
    }
    if (!response.ok || !response.body) {
      const text = await response.text();
      let parsed: unknown = null;
      try {
        parsed = text ? JSON.parse(text) : null;
      } catch {
        parsed = null;
      }
      throw toApiError(response.status, parsed, response.headers.get("x-request-id"));
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let finalResult: ChatResponse | null = null;
    let currentEvent = "message";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      for (const rawLine of lines) {
        const line = rawLine.trimEnd();
        if (line.startsWith("event: ")) {
          currentEvent = line.slice(7).trim();
        } else if (line.startsWith("data: ")) {
          const dataStr = line.slice(6);
          if (currentEvent === "token") {
            const parsed = JSON.parse(dataStr) as { delta?: string };
            if (parsed.delta) handlers.onToken?.(parsed.delta);
          } else if (currentEvent === "done") {
            finalResult = JSON.parse(dataStr) as ChatResponse;
            handlers.onDone?.(finalResult);
          }
        }
      }
    }
    if (!finalResult) {
      throw new ApiError({
        status: response.status,
        code: "stream_incomplete",
        message: "The streaming chat response ended before completion.",
      });
    }
    return finalResult;
  },

  listConversations: (apiKey: string, limit = 30, offset = 0, options: CallOptions = {}) =>
    apiRequest<ConversationListResponse>(
      `/conversations${toQueryString({ limit, offset })}`,
      { ...options, apiKey },
    ),

  getConversation: (apiKey: string, conversationId: string, options: CallOptions = {}) =>
    apiRequest<ConversationDetailResponse>(`/conversations/${conversationId}`, {
      ...options,
      apiKey,
    }),

  retrieveAgentMemory: (
    apiKey: string,
    payload: {
      agent_id?: string;
      query: string;
      subject?: string;
      predicate?: string;
      context?: Record<string, unknown>;
      scope?: string;
      valid_at?: string;
      known_at?: string;
      include_conflicts?: boolean;
      include_impact?: boolean;
      top_k?: number;
    },
    options: CallOptions = {},
  ) =>
    apiRequest<AgentRetrieveResponse>("/agent/retrieve", {
      ...options,
      method: "POST",
      apiKey,
      body: payload,
    }),

  ingestAgentMemory: (
    apiKey: string,
    payload: {
      agent_id?: string;
      text?: string;
      facts?: Record<string, unknown>[];
      source: SourceInput;
      claim_origin?: "VERIFIED_EVIDENCE" | "USER_PROVIDED_CLAIM";
      use_llm_analysis?: boolean;
    },
    options: CallOptions = {},
  ) =>
    apiRequest<unknown>("/agent/memory", {
      ...options,
      method: "POST",
      apiKey,
      body: payload,
    }),
};
